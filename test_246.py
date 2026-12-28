import unittest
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
        import tempfile
        from pathlib import Path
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
        for backend in ('auto','gpu','cpu'):
            env={}
            backend_env(backend,env,{'CUDA_VISIBLE_DEVICES':'-1'})
            self.assertEqual(env['CUDA_VISIBLE_DEVICES'],'-1')
            self.assertNotIn('OLLAMA_API_KEY',env)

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
        from pathlib import Path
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
