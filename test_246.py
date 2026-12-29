import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch,Mock
import engine246 as hw
import local_ai as ai
import pulse

class Hardware(unittest.TestCase):
    def test_residency(self):
        for n,label in [(0,'cpu'),(50,'mixed'),(100,'gpu'),(True,'unknown'),(None,'unknown'),(101,'unknown')]:
            rows=[dict(name='A',size=100,size_vram=n,digest='abc')]
            self.assertEqual(hw.resident(rows,'A','abc')['path'],label)
            self.assertEqual(hw.resident(rows,'A','def')['path'],'unknown')
            self.assertEqual(hw.resident(rows,'B')['path'],'not-loaded')
        self.assertEqual(hw.resident([],'A')['path'],'idle')

    def test_offline(self):
        p=Mock()
        p.poll.side_effect=[None,1]
        from io import BytesIO
        client=Mock()
        client.open.return_value=BytesIO(b'{"models":[]}')
        self.assertEqual(hw.owned(client,'http://127.0.0.1:30101',p,'A')['path'],'stale')
        self.assertEqual(hw.owned(client,'http://127.0.0.1:30102',None,'A')['path'],'offline')
        client.open.assert_called_once()
        with patch.object(hw.subprocess,'run',side_effect=FileNotFoundError):
            self.assertIn('reason',hw.gpu())
        with patch.object(hw.subprocess,'run',return_value=Mock(stdout=b'A,1,8,3,5\nB,1,4,1,3')):
            self.assertIn('reason',hw.gpu())

class Routing(unittest.TestCase):
    def test_safety(self):
        for total in (16004,32008):
            for free in (2132,4953,5199,5200,5201,5778):
                actual=hw.select('gpu',True,free,total,3962,0,False)
                self.assertEqual(actual['gpu'],free>=5200)
        for free in (None,-1,True,10**12):
            self.assertFalse(hw.select('gpu',True,free,16004,3962,0,False)['gpu'])
        self.assertFalse(hw.select('auto',False,5778,16004,800,0,False)['gpu'])
        self.assertFalse(hw.select('gpu',True,5201,16004,3900,1024,False)['gpu'])
        self.assertFalse(hw.select('auto',False,5778,16004,3900,0,False,load=98)['gpu'])
        self.assertTrue(hw.select('auto',False,3500,16004,900,0,True)['gpu'])
        self.assertFalse(hw.select('cpu',False,12000,32008,4000,0,True)['gpu'])
        self.assertEqual(ai.budget(4953,[],4096),4953)

    def test_settings(self):
        with tempfile.TemporaryDirectory() as t,patch.object(ai,'HOME',Path(t)):
            self.assertEqual(ai.preference(),'legacy')
            with self.assertRaises(ValueError):ai.set_preference('auto',False)
            with self.assertRaises(ValueError):ai.set_preference('fast',True)
            ai.set_preference('cpu',True)
            self.assertEqual(ai.preference(),'cpu')
            ai.set_preference('legacy',True)
            self.assertEqual(ai.preference(),'legacy')

    def test_environment(self):
        from tools.compare_local import backend_env
        for backend in ('auto','gpu','cpu','mixed'):
            env={}
            backend_env(backend,env,{'CUDA_VISIBLE_DEVICES':'-1'})
            self.assertEqual(env['CUDA_VISIBLE_DEVICES'],'-1')
            self.assertNotIn('OLLAMA_API_KEY',env)
            self.assertEqual(env.get('LLAMA_ARG_MMPROJ_OFFLOAD'),'0' if backend in ('auto','gpu') else None)

    def test_benchmark_uses_the_real_scheduler(self):
        from tools import compare_local as bench
        child=Mock(pid=1)
        child.poll.return_value=None
        for backend,expected in (('cpu',('legacy',False,True)),('mixed',('legacy',False,True)),('gpu',('gpu',True,False)),('auto',('auto',True,False))):
            seen=[]
            def experiment(service,args,events,home):
                seen.append((ai._mode,ai._accelerator is service,ai._process is service))
                try:pulse.claim_main()
                except pulse.ResourceLimit:seen.append('blocked')
                return 0
            with patch.object(bench,'experiment',experiment):
                bench.measured(child,Mock(backend=backend,model=ai.MODEL),[],None)
            # A request that the scheduler keeps off the card is reported, never timed as a card result.
            self.assertEqual(seen,[expected,'blocked'] if backend in ('gpu','auto') else [expected])
        self.assertIsNone(ai._accelerator)

    def test_questions_are_followed_into_a_temporary_database(self):
        import server
        from tools import compare_local as bench
        with tempfile.TemporaryDirectory() as folder:
            # The database of the user is neither read nor written.
            users=Path(folder)/'users.sqlite'
            with patch.object(server,'DB',users):
                rows=bench.layers([('提醒我过37分钟去 lab。',37),('Jangan buka apa-apa, cancel the reminder.',0),('过几天提醒我交表',None)])
                self.assertEqual(server.DB,users)
            self.assertFalse(users.exists())
        self.assertEqual(rows,[dict(rule=37,preview=37,saved=[37]),dict(rule=0,preview=0,saved=[]),dict(rule=None,preview=None,saved=[])])
        # A preview that differs from what was saved is a failure.
        for bad in (dict(rule=36),dict(preview=36),dict(saved=[36]),dict(saved=[])):
            self.assertFalse(bench.consistent([dict(rows[0],**bad)],[('',37)]),bad)
        self.assertTrue(bench.consistent(rows[:2],[('',37),('',0)]))

    def test_daily_run_judges_the_real_path(self):
        from tools import daily246 as daily
        good=dict(model=ai.MODEL,path='gpu',service='accelerator')
        for mode,change,ok in [('auto',{},True),('gpu',{},True),('auto',dict(path='cpu',service='main'),False),('auto',dict(model=ai.DEEP_MODEL),False),
                ('cpu',{},False),('cpu',dict(path='cpu',service='main'),True),('legacy',dict(path='mixed'),True),('legacy',dict(path='mixed',service='main'),False)]:
            self.assertEqual(daily.passed(mode,ai.MODEL,35,dict(good,**change)),ok,(mode,change))
        self.assertFalse(daily.passed('auto',ai.MODEL,36,good))
        self.assertTrue(daily.passed('legacy',ai.DEEP_MODEL,35,dict(model=ai.DEEP_MODEL,path='cpu',service='main')))
        # A loaded model must not be loaded again, whatever the context size of the question.
        self.assertTrue(daily.reused(dict(load=20)))
        for timing in (dict(load=4200),{}):self.assertFalse(daily.reused(timing))

    def test_dispatch(self):
        for mode in ('auto','gpu','cpu'):
            with patch.object(ai,'_mode',mode),patch.object(ai,'_scheduled',False),patch.object(ai,'_retry_after',0), \
                patch.object(ai,'_last_device'),patch.object(ai,'_policy'),patch.object(ai,'_recover_at',0), \
                patch.dict(ai.os.environ,{'JARVIS_DUAL':'1','CUDA_VISIBLE_DEVICES':'0'}), \
                patch.object(hw,'memory',return_value=(16004,6300)),patch.object(hw,'gpu',return_value={'freeMiB':3900}), \
                patch.object(ai,'_gpu_service',return_value='http://127.0.0.1:23456') as start, \
                patch.object(ai,'endpoint') as main,patch.object(ai,'_open') as send:
                for model in (ai.MODEL,ai.DEEP_MODEL,ai.MODEL):
                    with pulse.slot(model):ai.infer(dict(model=model),5)
                    self.assertFalse(pulse.running or pulse.reservations)
                self.assertEqual(main.call_count,3 if mode=='cpu' else 0)
                self.assertEqual(send.call_count,0 if mode=='cpu' else 3)
                if mode!='cpu':
                    send.side_effect=TimeoutError
                    with pulse.slot(ai.MODEL),self.assertRaises(TimeoutError):ai.infer(dict(model=ai.MODEL),5)
                    main.assert_not_called()
                    self.assertFalse(pulse.reservations)

    def test_no_credit_for_other_work(self):
        row=dict(name=ai.MODEL,size=2200<<20,size_vram=1800<<20)
        self.assertEqual(ai.available_for(ai.DEEP_MODEL,4953,[row]),4953)
        self.assertEqual(ai.available_for(ai.MODEL,4953,[row,row]),5353)
        with self.assertRaises(pulse.ResourceLimit):pulse.reserve(-1,1000)

from test_round2 import Fixture

class Roles(Fixture):
    def test_chat_shows_the_model_that_answers(self):
        import server
        for mode,loaded,model in (('auto',ai.DEEP_MODEL,ai.DEEP_MODEL),('auto',ai.MODEL,ai.MODEL),('fast',ai.DEEP_MODEL,ai.MODEL)):
            bodies=[]
            def generate(body):
                bodies.append(body['model'])
                yield dict(text='ok',done=True)
            with patch.object(ai,'quick',return_value=loaded,create=True),patch.object(server,'_generate',generate):
                parts=list(server.local_chat(dict(text='早上好',mode=mode,team=False,isolated=True,history=[])))
            self.assertEqual(bodies,[model],mode)
            shown=[p['method'] for p in parts if p.get('method')]
            self.assertEqual(any(m.startswith('4B') for m in shown),model==ai.DEEP_MODEL)

    def test_selection_and_refusal(self):
        from test_245 import sufficient,server,studio,NOW
        self.today=NOW
        req=dict(sufficient(),writerMode='4b',reviewMode='2b',minutes=4)
        with self.assertRaises(ValueError):studio.handle(server.connect,dict(req,writerMode='9b'))
        d=studio.handle(server.connect,req)
        self.assertFalse(d['report']['within'])
        self.assertEqual(d['report']['target'],500)
        opts={k:d[k] for k in ('id','ticket','project')}
        history=[]
        def observe(report,stage):
            history.append((ai._forced.get(),ai._actor.get()))
            raise ValueError('unit test')
        with patch.object(studio,'propose',side_effect=observe):
            for stage in ('audit','draft'):
                with self.assertRaisesRegex(ValueError,'unit test'):
                    studio.enrich(server.connect,dict(opts,stage=stage,confirmed=True,writerMode='2b'))
        self.assertEqual(history,[(ai.MODEL,'friday'),(ai.DEEP_MODEL,'jarvis')])
        self.assertIsNone(ai._forced.get())
        with ai.single_generation('4b'),patch.object(ai,'start'),patch.object(ai,'installed',return_value={ai.MODEL}),patch.object(ai,'infer') as infer:
            with self.assertRaisesRegex(ValueError,'指定模型'):ai.structured('check',{})
            infer.assert_not_called()

    def test_independent_c(self):
        # New short deck. 13 words, first page negated, missing chart provenance, unreadable last slide.
        from test_genesis1524 import fixture,deck,NOW
        import studio,server,knowledge,base64
        self.today=NOW
        req=fixture()
        data=deck(['Visitors did not collect any samples.','Chart showing rainfall in three coastal towns.',''])
        doc=knowledge.manage(server.connect,dict(op='add',name='slides.pptx',data=base64.b64encode(data).decode()))[0]
        req['refs'][0]=dict(source=doc['id'],version=doc['version'])
        r=studio.handle(server.connect,req)['report']
        self.assertEqual((r['words'],r['within']),(13,False))
        self.assertIn('图表来源待补',r['pages'][1]['needs'])
        self.assertTrue(r['pages'][2]['unread'])
        self.assertFalse(studio.grounded('Visitors collected samples.',r['pages'][0]['excerpt']))
        self.assertFalse(server.entries())

class Safety(unittest.TestCase):
    def test_cleanup_after_runner_lock(self):
        from tools.compare_local import managed_home
        e=PermissionError()
        e.winerror=32
        with patch('tools.compare_local.tempfile.TemporaryDirectory') as t,patch('tools.compare_local.time.sleep'):
            t.return_value.cleanup.side_effect=[e,None]
            with managed_home():pass
            self.assertEqual(t.return_value.cleanup.call_count,2)
            t.return_value.cleanup.side_effect=PermissionError()
            with self.assertRaises(PermissionError):
                with managed_home():pass

    def test_untrusted_archive(self):
        import io,tarfile,tempfile
        from tools import gestures_246 as g
        for key,kind in (('package/../outside',tarfile.REGTYPE),('package/vision_bundle.mjs',tarfile.SYMTYPE)):
            raw=io.BytesIO()
            with tarfile.open(fileobj=raw,mode='w:gz') as t:
                f=tarfile.TarInfo(key)
                f.type=kind
                t.addfile(f)
            with tempfile.TemporaryDirectory() as tmp,self.assertRaises(ValueError):
                g.extract(raw.getvalue(),Path(tmp))

    def test_missing_and_mismatched(self):
        from tools import gestures_246 as g
        import io
        data=io.BytesIO(b'bad')
        data.status=200
        data.url=g.MODEL
        with patch.object(g.request,'build_opener') as opener,self.assertRaises(ValueError):
            opener.return_value.open.return_value=data
            g.fetch(g.MODEL,8,'md5',g.MD5)

    def test_watching_lets_the_card_sleep(self):
        # Asking a sleeping card wakes it for some seconds, so the page must not ask every 20 seconds.
        import vision
        rows={'used':b'RTX, 34, 2027, 4096, 1935','idle':b'RTX, 0, 0, 4096, 3962'}
        with patch.object(vision,'_next',0),patch.object(vision,'_gpu',{}),patch.object(vision.Path,'is_file',return_value=True), \
             patch.object(vision.subprocess,'check_output',side_effect=lambda *a,**k:rows[state]) as ask, \
             patch.object(hw,'asleep',lambda:sleeping,create=True):
            def look():
                vision._next=0
                return vision.gpu()
            state,sleeping='used',False
            self.assertEqual((look()['gpu'],look()['vramFree']),(34,1935))
            self.assertEqual(ask.call_count,2)
            # The model was unloaded and the card fell asleep: one more question for the free memory, then none.
            state,sleeping='idle',True
            look()
            for _ in range(5):
                self.assertEqual(look(),dict(gpu=None,gpuName='RTX',vram=0,vramTotal=4096,vramFree=3962,gpuAsleep=True))
            self.assertEqual(ask.call_count,3)
            state,sleeping='used',False
            self.assertEqual((look()['gpu'],look().get('gpuAsleep')),(34,None))

    def test_sleeping_card_is_recognised(self):
        nvidia,intel='PCI\\VEN_10DE&DEV_25A2','PCI\\VEN_8086&DEV_46A6'
        for rows,expected in (([(nvidia,4),(intel,1)],True),([(nvidia,1),(intel,4)],False),([(nvidia,0)],None),([(intel,4)],None),
                              ([(nvidia,4),(nvidia,1)],None),([],None)):
            with patch.object(hw,'_adapters',return_value=rows,create=True):
                self.assertIs(hw.asleep(),expected,rows)
        with patch.object(hw,'_adapters',side_effect=OSError,create=True):
            self.assertIsNone(hw.asleep())

    def test_dedicated_memory(self):
        import vision
        with patch.object(vision,'_next',0),patch.object(vision,'_gpu',{}),patch.object(vision.Path,'is_file',return_value=True),patch.object(vision.subprocess,'check_output',return_value=b'Adapter, N/A, 600, 4096, 3250') as run:
            self.assertEqual(vision.gpu()['vramFree'],3250)
            self.assertIsNone(vision.gpu()['gpu'])
            run.assert_called_once()

class Failover(unittest.TestCase):
    def test_single_preconnect_switch(self):
        from urllib.error import URLError,HTTPError
        for err,can_switch in [(URLError(ConnectionRefusedError()),True),(TimeoutError(),False),
                                (HTTPError('',500,'error',{},None),False),(pulse.Cancelled(),False)]:
            with patch.object(ai,'_mode','auto'),patch.object(ai,'_retry_after',0),patch.object(ai,'_policy'), \
                 patch.object(ai,'_last_device'),patch.object(ai,'_last_denial'),patch.object(ai,'adaptive',return_value='http://127.0.0.1:43123'), \
                 patch.object(ai,'_open',side_effect=err) as gpu,patch.object(ai,'endpoint') as main:
                with pulse.slot(ai.MODEL):
                    if can_switch:ai.infer(dict(model=ai.MODEL),1)
                    else:
                        with self.assertRaises(type(err)):ai.infer(dict(model=ai.MODEL),1)
                if isinstance(err,HTTPError):err.close()
                self.assertEqual(main.call_count,int(can_switch))
                self.assertEqual(gpu.call_count,1)
                self.assertFalse(pulse.reservations)
    def test_external_visibility(self):
        with patch.object(ai,'_mode'),patch.object(ai,'_scheduled'),patch.object(ai,'preference',return_value='legacy'):
            for key,value in [('CUDA_VISIBLE_DEVICES','-1'),('JARVIS_DUAL','0'),('NVIDIA_VISIBLE_DEVICES','none'),('JARVIS_GPU','1')]:
                with patch.dict(ai.os.environ,{key:value}):
                    ai.schedule()
                    self.assertFalse(ai.runtime()['dual'])
    def test_two_owned_services(self):
        import json,io
        for port,model,vram in [(50121,ai.MODEL,10),(54122,ai.DEEP_MODEL,0)]:
            client=Mock()
            client.open.return_value=io.BytesIO(json.dumps(dict(models=[dict(name=model,size=100,size_vram=vram)])).encode())
            child=Mock()
            child.poll.return_value=None
            base='http://127.0.0.1:'+str(port)
            r=hw.owned(client,base,child,model)
            client.open.assert_called_once_with(base+'/api/ps',timeout=1.2)
            self.assertEqual(r['vramBytes'],vram)

    def test_completed_stage_reclamation(self):
        import io
        child=Mock()
        child.poll.return_value=None
        last=('main','http://127.0.0.1:18992',child,ai.DEEP_MODEL,'friday',1)
        with patch.object(ai,'_process',child),patch.object(ai,'_last_device',last), \
             patch.object(hw,'memory',return_value=(16004,3000)) as mem, \
             patch.object(hw,'owned',return_value=dict(path='mixed',bytes=3574<<20,vramBytes=1782<<20)), \
             patch.object(ai,'_open',return_value=io.BytesIO(b'{"done":true}')) as send:
            ai.release_after_stage(ai.DEEP_MODEL)
            with pulse.slot(ai.MODEL,lane='fast'):ai.release_after_stage(ai.DEEP_MODEL)
            send.assert_not_called()
            with pulse.slot(ai.DEEP_MODEL):
                with patch.object(ai,'_process',None):ai.release_after_stage(ai.DEEP_MODEL)
                send.assert_not_called()
                mem.side_effect=[(16004,3000),(16004,5440)]
                ai.release_after_stage(ai.DEEP_MODEL)
                send.assert_called_once()
                self.assertTrue(send.call_args.args[0].full_url.endswith('/api/generate'))
            self.assertFalse(pulse.reservations)

    def test_managed_choice_does_not_credit_cpu_fallback(self):
        with patch.object(ai,'installed',return_value={ai.MODEL,ai.DEEP_MODEL}),patch.object(ai,'inventory',return_value=(3900,[],0)), \
             patch.object(ai,'_mode','auto'),patch.object(ai,'_accelerator',Mock()),patch.object(ai,'accelerator_allowed',return_value=True), \
             patch.object(ai,'_last_choice',(None,0)),patch.object(hw,'owned',return_value=dict(path='mixed',context=4096,bytes=3574<<20,vramBytes=1782<<20)):
            self.assertEqual(ai.choose(),ai.DEEP_MODEL)
            with pulse.slot(ai.DEEP_MODEL),self.assertRaises(pulse.ResourceLimit):
                ai.admit(dict(model=ai.DEEP_MODEL))


MIB=1<<20


class Placement(unittest.TestCase):
    """A 4 GB card holds one whole model. The scheduler must use it without charging memory twice."""
    def setUp(self):
        import json,io
        self.loaded=[]
        self.sent=[]
        self.calls=[]
        self.free=[5800]
        child=Mock(pid=4242)
        child.poll.return_value=None
        def opened(url,timeout=None):
            self.assertTrue(url.endswith('/api/ps'),url)
            return io.BytesIO(json.dumps(dict(models=self.loaded)).encode())
        def send(req,timeout):
            body=json.loads(req.data)
            self.calls.append(req.full_url.rpartition('/')[2])
            if req.full_url.endswith('/api/generate'):
                self.assertEqual(body['keep_alive'],0)
                self.loaded=[m for m in self.loaded if m['name']!=body['model']]
                self.free=[5800]
                return io.BytesIO(b'{"done":true}')
            self.sent.append(body)
            return io.BytesIO(b'{"done":true}')
        self.gpu=dict(totalMiB=4096,freeMiB=3962,load=0)
        client=Mock()
        client.open.side_effect=opened
        for name,value in dict(_mode='auto',_scheduled=False,_accelerator=child,_accelerator_url='http://127.0.0.1:40001',
                _process=None,_client=client,_open=send,_retry_after=0,_recover_at=0,_recover_model='',_whole_after=0,_last_device=None,_last_denial='',_policy='').items():
            self.patch(ai,name,value)
        self.patch(hw,'memory',lambda:(16004,self.free[0]))
        self.patch(hw,'gpu',lambda:dict(self.gpu))
        self.patch(hw,'footprint',lambda process:1900 if process and self.loaded else 0)
        self.patch(ai,'endpoint',Mock(side_effect=AssertionError('CPU fallback')))
        env=patch.dict(ai.os.environ,{'JARVIS_DUAL':'1','CUDA_VISIBLE_DEVICES':'0'})
        env.start()
        self.addCleanup(env.stop)

    def patch(self,target,name,value):
        p=patch.object(target,name,value,create=True)
        p.start()
        self.addCleanup(p.stop)

    def row(self,model,share=1,context=4096):
        return dict(name=model,size=2700*MIB,size_vram=int(2700*MIB*share),context_length=context)

    def ask(self,model,**options):
        body=dict(model=model,keep_alive='2m',options=dict(num_ctx=4096,temperature=.3,**options))
        with pulse.slot(model):
            ai.infer(body,5)
        self.assertNotIn('num_gpu',body['options'])
        return self.sent[-1]

    def test_whole_model_goes_to_the_card_when_it_fits(self):
        for model in (ai.MODEL,ai.DEEP_MODEL):
            sent=self.ask(model)
            self.assertEqual(sent['options'],dict(num_ctx=4096,temperature=.3,num_gpu=99))
        # Less room: the engine splits the layers itself.
        self.free=[6300]
        self.gpu['freeMiB']=3500
        self.assertNotIn('num_gpu',self.ask(ai.DEEP_MODEL)['options'])
        # An unknown card size never gets a manual layer count.
        self.gpu.update(freeMiB=3962,totalMiB=None)
        self.assertNotIn('num_gpu',self.ask(ai.DEEP_MODEL)['options'])

    def test_whole_model_needs_no_second_reserve(self):
        # The full card takes about 1.9 GB of RAM instead of 3 GB, so 5200 is enough to start.
        self.free=[5200]
        self.assertEqual(self.ask(ai.DEEP_MODEL)['options']['num_gpu'],99)
        self.free=[5199]
        with pulse.slot(ai.DEEP_MODEL):
            self.assertEqual(ai.adaptive(dict(model=ai.DEEP_MODEL)),'')
        self.assertIn('5199',ai._last_denial)

    def test_loaded_model_answers_again(self):
        # 3800 MiB are free because this model already holds 1900.
        self.loaded=[self.row(ai.DEEP_MODEL)]
        self.free=[3800]
        self.gpu['freeMiB']=1178
        self.assertEqual(self.ask(ai.DEEP_MODEL)['options']['num_gpu'],99)
        self.assertEqual(self.calls,['chat'])
        # Other programs took the memory: protection still applies.
        self.free=[3200]
        with pulse.slot(ai.DEEP_MODEL):
            self.assertEqual(ai.adaptive(dict(model=ai.DEEP_MODEL)),'')

    def test_loaded_model_needs_no_card_query(self):
        # nvidia-smi takes about 120 ms, longer than the first word of a loaded model.
        self.loaded=[self.row(ai.MODEL)]
        self.free=[3800]
        self.patch(hw,'gpu',Mock(side_effect=AssertionError('nvidia-smi')))
        self.patch(ai,'resources',Mock(side_effect=AssertionError('nvidia-smi')))
        self.ask(ai.MODEL)

    def test_free_memory_is_read_without_waking_the_card(self):
        # A sleeping card takes 1 to 2 seconds to answer nvidia-smi.
        import io
        import vision
        self.patch(vision,'gpu',Mock(side_effect=AssertionError('nvidia-smi')))
        self.patch(ai,'endpoint',lambda *a,**k:io.BytesIO(b'{"models":[]}'))
        self.assertEqual(ai.inventory(),(5800,[],0))
        self.free=[2900]
        with self.assertRaises(ValueError):
            pulse.warm()
        # Two services, the old strategy: a loaded 2B answers at once.
        self.free=[5800]
        self.loaded=[self.row(ai.MODEL)]
        self.patch(ai,'_mode','legacy')
        self.patch(ai,'_scheduled',True)
        self.ask(ai.MODEL)
        self.assertEqual(self.calls,['chat'])

    def test_split_model_is_not_reloaded(self):
        self.loaded=[self.row(ai.DEEP_MODEL,.6)]
        self.free=[3800]
        self.assertNotIn('num_gpu',self.ask(ai.DEEP_MODEL)['options'])
        self.assertEqual(self.calls,['chat'])

    def test_own_idle_model_makes_room(self):
        for held,wanted in ((ai.MODEL,ai.DEEP_MODEL),(ai.DEEP_MODEL,ai.MODEL)):
            self.loaded=[self.row(held)]
            self.free=[3900]
            self.gpu['freeMiB']=1300
            self.patch(hw,'gpu',lambda:dict(self.gpu,freeMiB=1300 if self.loaded else 3962))
            self.calls.clear()
            self.assertEqual(self.ask(wanted)['options']['num_gpu'],99)
            self.assertEqual(self.calls,['generate','chat'])

    def test_no_eviction_without_benefit(self):
        # Even without the small model there is not enough memory for the large one.
        self.loaded=[self.row(ai.MODEL)]
        self.free=[3000]
        with pulse.slot(ai.DEEP_MODEL):
            self.assertEqual(ai.adaptive(dict(model=ai.DEEP_MODEL)),'')
        self.assertEqual(self.calls,[])

    def test_one_context_for_short_and_long_questions(self):
        # A different context makes the engine load the model again, which takes about ten seconds.
        self.gpu.update(totalMiB=8192,freeMiB=8000)
        for ctx,used in ((2048,4096),(3072,4096),(4096,4096),(8192,8192)):
            with pulse.slot(ai.MODEL):
                ai.infer(dict(model=ai.MODEL,options=dict(num_ctx=ctx)),5)
            self.assertEqual(self.sent[-1]['options']['num_ctx'],used)

    def test_conversation_keeps_the_model(self):
        self.assertEqual(self.ask(ai.MODEL)['keep_alive'],'3m')
        self.loaded=[self.row(ai.MODEL)]
        self.free=[2400]
        self.assertEqual(self.ask(ai.MODEL)['keep_alive'],'45s')
        self.free=[1300]
        self.assertEqual(self.ask(ai.MODEL)['keep_alive'],'15s')

    def test_failed_whole_load_goes_back_to_the_engine(self):
        from urllib.error import HTTPError
        self.free=[6300]
        error=HTTPError('',500,'error',{},None)
        self.patch(ai,'_open',Mock(side_effect=error))
        with pulse.slot(ai.DEEP_MODEL),self.assertRaises(HTTPError):
            ai.infer(dict(model=ai.DEEP_MODEL),5)
        error.close()
        sent=[]
        import io,json
        self.patch(ai,'_open',lambda req,timeout:(sent.append(json.loads(req.data)),io.BytesIO(b'{"done":true}'))[1])
        self.patch(ai,'_retry_after',0)
        with pulse.slot(ai.DEEP_MODEL):
            ai.infer(dict(model=ai.DEEP_MODEL),5)
        self.assertNotIn('num_gpu',sent[0].get('options',{}))

    def test_old_policy_keeps_engine_layers(self):
        self.patch(ai,'_mode','legacy')
        self.patch(ai,'_scheduled',True)
        self.patch(ai,'_gpu_service',lambda *a:'http://127.0.0.1:40001')
        self.patch(ai,'resources',lambda card=True:(5800,3962))
        with pulse.slot(ai.MODEL):
            ai.infer(dict(model=ai.MODEL,options=dict(num_ctx=4096)),5)
        self.assertNotIn('num_gpu',self.sent[-1]['options'])

    def test_short_question_uses_the_large_model_on_the_card(self):
        # Changing models takes about 15 seconds. The loaded 4B answers at once, and better.
        self.loaded=[self.row(ai.DEEP_MODEL)]
        self.assertEqual(ai.quick(),ai.DEEP_MODEL)
        for other in ([self.row(ai.DEEP_MODEL,.6)],[self.row(ai.DEEP_MODEL,context=8192)],[self.row(ai.MODEL)],[]):
            self.loaded=other
            self.assertEqual(ai.quick(),ai.MODEL)
        self.loaded=[self.row(ai.DEEP_MODEL)]
        ai._client.open=Mock(side_effect=AssertionError('no query outside the card modes'))
        for mode in ('legacy','cpu'):
            self.patch(ai,'_mode',mode)
            self.assertEqual(ai.quick(),ai.MODEL)

    def test_diagnostics_say_what_the_card_can_hold(self):
        for total,names in ((4096,[ai.MODEL,ai.DEEP_MODEL]),(2048,[]),(3500,[ai.MODEL]),(8192,[ai.MODEL,ai.DEEP_MODEL]),(None,[])):
            # Judged by the size of the card, because a loaded model lowers the free part.
            with patch.object(hw,'inspect',return_value=dict(gpu=dict(totalMiB=total,freeMiB=900))):
                self.assertEqual(ai.diagnostics()['whole'],names,total)

    def test_services_start_with_the_app(self):
        # Finding the card takes the engine 6 to 8 seconds, so the first question must not wait for it.
        for mode,expected in (('auto',1),('gpu',1),('cpu',0),('legacy',0)):
            self.patch(ai,'_mode',mode)
            with patch.object(ai,'start') as main,patch.object(ai,'_gpu_service') as card:
                ai.prepare()
            main.assert_called_once()
            self.assertEqual(card.call_count,expected,mode)

    def test_deep_choice_counts_the_card_service(self):
        self.patch(ai,'installed',lambda:{ai.MODEL,ai.DEEP_MODEL})
        self.patch(ai,'inventory',lambda:(self.free[0],[],0))
        self.patch(ai,'_last_choice',(None,0))
        for held in (ai.DEEP_MODEL,ai.MODEL):
            self.loaded=[self.row(held)]
            self.free=[3800]
            self.assertEqual(ai.choose(),ai.DEEP_MODEL,held)
        self.free=[3200]
        self.patch(ai,'_last_choice',(None,0))
        self.assertEqual(ai.choose(),ai.MODEL)


class Footprint(unittest.TestCase):
    def test_main_service_reuses_its_own_memory(self):
        # CPU answers: 1500 MiB are free next to a loaded 4B that holds 3800.
        child=Mock(pid=4243)
        row=dict(name=ai.DEEP_MODEL,size=3500*MIB,size_vram=0)
        for held,allowed in ((3800,True),(3600,False),(None,False)):
            with patch.object(ai,'installed',return_value={ai.DEEP_MODEL}),patch.object(ai,'inventory',return_value=(1500,[row],0)), \
                 patch.object(ai,'_process',child),patch.object(hw,'footprint',return_value=held,create=True),pulse.slot(ai.DEEP_MODEL):
                if allowed:
                    ai.admit(dict(model=ai.DEEP_MODEL))
                else:
                    with self.assertRaises(pulse.ResourceLimit):
                        ai.admit(dict(model=ai.DEEP_MODEL))
        # Nothing loaded: the full amount is needed.
        with patch.object(ai,'installed',return_value={ai.DEEP_MODEL}),patch.object(ai,'inventory',return_value=(5199,[],0)), \
             patch.object(ai,'_process',child),patch.object(hw,'footprint',return_value=3800,create=True),pulse.slot(ai.DEEP_MODEL), \
             self.assertRaises(pulse.ResourceLimit):
            ai.admit(dict(model=ai.DEEP_MODEL))

    def test_choice_counts_what_the_main_service_holds(self):
        # Measured with the 4B on the processor: the engine reports 3001 MiB, its runner holds 3568 MiB.
        row=dict(name=ai.DEEP_MODEL,size=3001*MIB,size_vram=0)
        for free,loaded,held,expected in ((2134,[row],3568,ai.DEEP_MODEL),(1631,[row],3568,None),(2134,[row],None,None),
                                          (5199,[],0,ai.MODEL),(5200,[],0,ai.DEEP_MODEL)):
            with patch.object(ai,'installed',return_value={ai.MODEL,ai.DEEP_MODEL}),patch.object(ai,'inventory',return_value=(free,loaded,0)), \
                 patch.object(ai,'_mode','legacy'),patch.object(ai,'_process',Mock(pid=4243)),patch.object(ai,'_last_choice',(None,0)), \
                 patch.object(hw,'footprint',return_value=held):
                self.assertEqual(ai.choose(),expected,(free,held))

    def test_reads_the_memory_of_a_real_child(self):
        import subprocess,sys
        code="import subprocess,sys;p=subprocess.Popen([sys.executable,'-c','import sys;x=b\"1\"*(80<<20);print(1,flush=True);sys.stdin.read()'],stdin=0,stdout=1);p.wait()"
        with subprocess.Popen([sys.executable,'-c',code],stdin=subprocess.PIPE,stdout=subprocess.PIPE) as service:
            try:
                service.stdout.readline()
                held=hw.footprint(service,{'python.exe'})
                self.assertGreaterEqual(held,80)
                self.assertLess(held,200)
                self.assertEqual(hw.footprint(service,{'other.exe'}),0)
            finally:
                service.stdin.close()
                service.wait(10)
        self.assertIsNone(hw.footprint(service))
        self.assertIsNone(hw.footprint(None))
        self.assertIsNone(hw.footprint(Mock()))


class Service(unittest.TestCase):
    def test_image_part_stays_in_ram(self):
        for mode,managed,expected in (('auto',True,'0'),('gpu',True,'0'),('legacy',False,None)):
            with tempfile.TemporaryDirectory() as t,patch.object(ai,'HOME',Path(t)),patch.object(ai,'_mode',mode), \
                 patch.object(ai,'_accelerator',None),patch.object(ai,'_accelerator_url',''),patch.object(ai,'_retry_after',0),patch.object(ai,'_policy',''), \
                 patch.object(ai,'resources',return_value=(6000,3962)),patch.object(ai._client,'open',side_effect=OSError), \
                 patch.object(ai.time,'sleep'),patch.object(ai.subprocess,'Popen') as spawn:
                spawn.return_value.poll.return_value=None
                ai._gpu_service(ai.MODEL,managed)
                self.assertEqual(spawn.call_args.kwargs['env'].get('LLAMA_ARG_MMPROJ_OFFLOAD'),expected,mode)
