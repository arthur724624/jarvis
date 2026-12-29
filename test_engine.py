"""The two model services as real child processes. A small stand-in speaks the same HTTP interface, so no model is loaded."""
from pathlib import Path
from unittest.mock import Mock,patch
import base64
import io
import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest

import engine246
import local_ai as ai
import pulse
import semantic
import vision

# `python serve` in the folder of the engine, as `ollama serve` would run. plan.json holds the answers.
PROGRAM='''
import http.server,json,os,sys,threading,time
limit=threading.Timer(60,os._exit,(0,));limit.daemon=True;limit.start()  # Even if the test is killed, nothing stays behind.
port=int(os.environ["OLLAMA_HOST"].rsplit(":",1)[1])
role="card" if "CUDA_CACHE_PATH" in os.environ else "main"
with open(role+".env","w") as f:json.dump(dict(os.environ),f)
def plan():
    with open("plan.json") as f:return json.load(f)
if plan().get(role+"-crash"):sys.exit(3)
class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self,*args):pass
    def do_GET(self):
        body=self.rfile.read(int(self.headers.get("Content-Length",0)))
        with open("seen.jsonl","a") as f:f.write(json.dumps([role,self.path,json.loads(body) if body else None])+"\\n")
        reply=plan().get(role+self.path) or plan().get(self.path) or {}
        if isinstance(reply,list):reply=reply[min(len(reply)-1,sum(1 for l in open("seen.jsonl") if json.loads(l)[1]==self.path)-1)]
        time.sleep(reply.get("wait",0))
        raw=reply["raw"].encode() if "raw" in reply else json.dumps(reply.get("json",{})).encode()
        self.send_response(reply.get("status",200))
        self.send_header("Content-Length",str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)
    do_POST=do_GET
http.server.ThreadingHTTPServer(("127.0.0.1",port),Handler).serve_forever()
'''


def said(text,**fields):
    return dict(json=dict(dict(message=dict(content=text),done=True),**fields))


class Services(unittest.TestCase):
    def setUp(self):
        self.home=Path(self.enterContext(tempfile.TemporaryDirectory(ignore_cleanup_errors=True)))
        (self.home/'serve').write_text(PROGRAM,encoding='utf8')
        with socket.socket() as probe:
            probe.bind(('127.0.0.1',0))
            host='127.0.0.1:'+str(probe.getsockname()[1])
        for name,value in dict(HOME=self.home,EXE=Path(sys.executable),_MODEL_DIR=self.home/'models',HOST=host,BASE='http://'+host,_process=None,_accelerator=None,
                               _accelerator_url='',_retry_after=0,_policy='',_mode='legacy',_scheduled=False,_stopped=threading.Event(),_last_device=None,
                               _last_denial='',_recover_at=0,_recover_model='',_whole_after=0,_seen=set(),_last_choice=(None,0)).items():
            self.enterContext(patch.object(ai,name,value))
        for name in ('failures','reservations'):
            self.enterContext(patch.dict(getattr(pulse,name),clear=True))
        self.enterContext(patch.object(engine246,'memory',return_value=(16004,9000)))
        self.enterContext(patch.object(engine246,'gpu',return_value=dict(totalMiB=4096,freeMiB=3962,load=0)))
        self.enterContext(patch.object(vision,'gpu',return_value=dict(vramFree=3962)))
        env={k:v for k,v in os.environ.items() if not k.startswith(('CUDA_','NVIDIA_','GPU_','JARVIS_','OLLAMA_'))}
        self.enterContext(patch.dict(os.environ,dict(env,ANTHROPIC_API_KEY='k',JARVIS_HA_TOKEN='t',OLLAMA_API_KEY='o',GOOGLE_ROUTES_API_KEY='g'),clear=True))
        self.addCleanup(ai.stop)
        self.answers={'/api/tags':dict(json=dict(models=[dict(name=ai.MODEL),dict(name=ai.DEEP_MODEL)])),'/api/ps':dict(json=dict(models=[])),
                      '/api/version':dict(json=dict(version='9.9'))}
        self.plan()

    def plan(self,**changes):
        """Set the answers. `card` before the path answers only on the card service."""
        self.answers.update({k.replace('__','/'):v for k,v in changes.items()})
        (self.home/'plan.json').write_text(json.dumps(self.answers))

    def seen(self,path):
        file=self.home/'seen.jsonl'
        return [(role,body) for role,p,body in map(json.loads,file.read_text().splitlines()) if p==path] if file.exists() else []

    def ask(self,model=None,timeout=10,**fields):
        model=model or ai.MODEL
        with pulse.slot(model):
            with ai.infer(dict(model=model,stream=False,messages=[dict(role='user',content='1+1')],**fields),timeout=timeout) as reply:
                return json.load(reply)

    def test_the_main_service_starts_once_and_gets_no_keys(self):
        self.assertEqual(ai.status(),'offline')
        ai.start()
        child=ai._process
        self.assertEqual((ai.status(),ai.status('other')),('ready','missing'))
        ai.start()
        self.assertIs(ai._process,child)
        env=json.loads((self.home/'main.env').read_text())
        self.assertFalse({'ANTHROPIC_API_KEY','JARVIS_HA_TOKEN','OLLAMA_API_KEY','GOOGLE_ROUTES_API_KEY'}&set(env))
        self.assertEqual((env['CUDA_VISIBLE_DEVICES'],env['OLLAMA_HOST'],env['USERPROFILE'],env['OLLAMA_NO_CLOUD']),('-1',ai.HOST,str(self.home),'1'))
        ai.stop()
        self.assertIsNotNone(child.poll())
        with self.assertRaises(pulse.Cancelled):
            ai.start()

    def test_a_free_port_is_not_asked_first(self):
        # Windows needs 1.5 seconds to give up on a closed port.
        order=[]
        child=Mock(poll=lambda:None)
        with patch.object(ai,'installed',side_effect=lambda:order.append('ask') or {ai.MODEL}), \
             patch.object(ai.subprocess,'Popen',side_effect=lambda *args,**options:order.append('start') or child):
            ai.start()
            self.assertEqual(order,['start','ask'])
            # A service of another window of this app is used, not replaced.
            with socket.socket() as other:
                other.bind(('127.0.0.1',int(ai.HOST.rsplit(':',1)[1])))
                other.listen()
                ai.start()
        self.assertEqual(order,['start','ask','ask'])

    def test_a_service_that_ends_at_once_is_reported(self):
        self.plan(**{'main-crash':True})
        start=time.monotonic()
        with self.assertRaisesRegex(ValueError,'runtime.log'):
            ai.start()
        self.assertLess(time.monotonic()-start,8)
        with patch.object(ai,'EXE',self.home/'gone.exe'),self.assertRaisesRegex(ValueError,'未找到'):
            ai.start()

    def test_the_card_service_answers_and_the_page_can_prove_it(self):
        ai._mode='auto'
        ai.prepare()
        main,card=(json.loads((self.home/(role+'.env')).read_text()) for role in ('main','card'))
        self.assertEqual((main['CUDA_VISIBLE_DEVICES'],'CUDA_VISIBLE_DEVICES' in card,card['LLAMA_ARG_MMPROJ_OFFLOAD']),('-1',False,'0'))
        self.assertTrue(Path(card['CUDA_CACHE_PATH']).is_relative_to(self.home))
        self.assertFalse({'ANTHROPIC_API_KEY','JARVIS_HA_TOKEN'}&set(card))
        self.assertEqual(ai.diagnostics()['path'],'idle')
        self.plan(__api__chat=said('2'))
        self.assertEqual(self.ask(ai.DEEP_MODEL)['message']['content'],'2')
        (role,body),=self.seen('/api/chat')
        self.assertEqual((role,body['options']['num_gpu']),('card',99))
        size=2766<<20
        self.plan(card__api__ps=dict(json=dict(models=[dict(name=ai.DEEP_MODEL,size=size,size_vram=size,context_length=4096)])))
        report=ai.diagnostics()
        self.assertEqual((report['path'],report['service'],report['lastModel'],report['vramBytes'],report['version']),('gpu','accelerator',ai.DEEP_MODEL,size,'9.9'))
        # The service was replaced after that answer, so its numbers prove nothing any more.
        with patch.object(ai,'_accelerator',None):
            self.assertEqual((ai.diagnostics()['path'],ai.diagnostics()['vramBytes']),('stale',None))

    def test_a_card_service_without_the_model_is_given_up_for_a_minute(self):
        ai._mode='auto'
        self.plan(card__api__tags=dict(json=dict(models=[])),__api__chat=said('2'))
        ai.start()
        real=time.sleep
        with patch.object(ai.time,'sleep',lambda seconds:real(seconds/20)):
            self.assertEqual(ai._gpu_service(ai.MODEL,True),'')
        ai._accelerator.wait(5)
        with patch.object(ai.subprocess,'Popen') as spawn:
            self.assertEqual(self.ask()['message']['content'],'2')
            spawn.assert_not_called()
        self.assertEqual([role for role,_ in self.seen('/api/chat')],['main'])

    def test_a_card_service_that_crashes_is_given_up_at_once(self):
        ai._mode='auto'
        self.plan(**{'card-crash':True,'/api/chat':said('2')})
        ai.start()
        start=time.monotonic()
        self.assertEqual(self.ask()['message']['content'],'2')
        self.assertLess(time.monotonic()-start,5)
        self.assertIn('未就绪',ai._last_denial)
        self.assertEqual([role for role,_ in self.seen('/api/chat')],['main'])

    def test_closing_the_program_ends_a_running_answer(self):
        ai.start()
        self.plan(__api__chat=dict(said('late'),wait=5))
        threading.Timer(.3,ai._stopped.set).start()
        start=time.monotonic()
        with self.assertRaisesRegex(pulse.Cancelled,'服务已停止'):
            self.ask()
        self.assertLess(time.monotonic()-start,2)

    def test_a_service_that_does_not_end_is_reported_and_the_other_one_still_ends(self):
        stuck,normal=Mock(poll=lambda:None,terminate=Mock(side_effect=OSError)),Mock(poll=lambda:None)
        with patch.object(ai,'_accelerator',stuck),patch.object(ai,'_process',normal),patch('builtins.print') as said:
            ai.stop()
        said.assert_called_once_with('Local AI child shutdown incomplete.')
        normal.terminate.assert_called_once_with()

    def test_a_failed_unload_keeps_the_finished_draft(self):
        ai.start()
        self.plan(__api__chat=said('{"a":1}',model=ai.DEEP_MODEL),__api__generate=dict(status=500),
                  __api__ps=dict(json=dict(models=[dict(name=ai.DEEP_MODEL,size=3000<<20,size_vram=0,context_length=4096)])))
        with ai.single_generation('4b'),patch.object(engine246,'footprint',return_value=1000),patch.object(engine246,'memory',return_value=(16004,4300)),patch.object(pulse,'fault') as fault:
            self.assertEqual(ai.structured('q',dict(type='object')),(dict(a=1),ai.DEEP_MODEL))
        fault.assert_called_once_with('MODEL')
        self.assertEqual((len(self.seen('/api/generate')),len(self.seen('/api/chat'))),(1,1))

    def test_without_room_for_any_model_nothing_is_asked(self):
        ai.start()
        with patch.object(engine246,'memory',return_value=(16004,1000)),self.assertRaisesRegex(ValueError,'无可用模型'):
            ai.structured('q',dict(type='object'))
        # A refused model folder is a problem of the computer. Another model would not help.
        self.plan(__api__chat=dict(status=500,raw='open C:/models: Access is denied.'))
        with self.assertRaisesRegex(ai.AccessDenied,'权限'):
            ai.structured('q',dict(type='object'))
        self.assertEqual(len(self.seen('/api/chat')),1)

    def test_an_answer_can_be_stopped_and_has_a_time_limit(self):
        ai.start()
        self.plan(__api__chat=dict(said('late'),wait=5))
        stop=threading.Event()
        threading.Timer(.3,stop.set).start()
        start=time.monotonic()
        with self.assertRaises(pulse.Cancelled),pulse.cancellable(stop.is_set):
            self.ask()
        self.assertLess(time.monotonic()-start,2)
        with self.assertRaises(TimeoutError):
            self.ask(timeout=.5)
        self.assertLess(time.monotonic()-start,4)

    def test_a_refused_model_folder_is_named(self):
        ai.start()
        self.plan(__api__chat=dict(status=500,raw='open C:/models: Access is denied.'))
        with self.assertRaisesRegex(ai.AccessDenied,'权限'):
            self.ask()
        self.plan(__api__chat=dict(status=500,raw='out of memory'))
        with self.assertRaises(OSError) as error:
            self.ask()
        self.assertEqual(error.exception.code,500)
        error.exception.close()

    def test_a_redirect_is_not_followed(self):
        ai.start()
        self.plan(__api__tags=dict(status=302))
        self.assertIsNone(ai.installed())

    def test_a_broken_structure_is_asked_once_from_the_smaller_model(self):
        self.plan(__api__chat=[said('{broken'),said('{"a":1}')])
        self.assertEqual(ai.structured('q',dict(type='object')),(dict(a=1),ai.MODEL))
        self.assertEqual([body['model'] for _,body in self.seen('/api/chat')],[ai.DEEP_MODEL,ai.MODEL])
        self.plan(__api__chat=said('{broken'))
        with self.assertRaisesRegex(ValueError,'有效结构'):
            ai.structured('q',dict(type='object'))

    def test_a_single_generation_never_changes_the_model(self):
        self.plan(__api__chat=said('{broken',model=ai.DEEP_MODEL))
        with ai.single_generation('4b'),self.assertRaises(ValueError):
            ai.structured('q',dict(type='object'))
        self.assertEqual(len(self.seen('/api/chat')),1)
        self.plan(__api__chat=said('{"a":1}',model=ai.MODEL))
        with ai.single_generation('4b'),self.assertRaises(ValueError):
            ai.structured('q',dict(type='object'))
        self.plan(__api__tags=dict(json=dict(models=[dict(name=ai.MODEL)])))
        with ai.single_generation('4b'),self.assertRaisesRegex(ValueError,'不会换档'):
            ai.structured('q',dict(type='object'))
        self.plan(__api__tags=dict(json=dict(models=[dict(name=ai.MODEL),dict(name=ai.DEEP_MODEL)])),__api__chat=said('{broken',model=ai.DEEP_MODEL))
        with ai.single_generation(),self.assertRaises(ValueError):
            ai.structured('q',dict(type='object'))
        self.assertEqual(len(self.seen('/api/chat')),3)
        with patch.object(ai.time,'sleep') as wait,patch.object(engine246,'memory',return_value=(16004,900)),ai.single_generation(),self.assertRaises(pulse.ResourceLimit):
            ai.structured('q',dict(type='object'))
        self.assertEqual(wait.call_count,4)
        self.assertEqual(len(self.seen('/api/chat')),3)

    def test_the_old_two_service_mode_can_use_the_card(self):
        # JARVIS_GPU=1 without a compute mode: the main service sees the card and keeps its own compile cache.
        with patch.dict(os.environ,JARVIS_GPU='1'):
            ai.start()
        env=json.loads((self.home/'card.env').read_text())
        self.assertEqual((env['CUDA_CACHE_PATH'],'CUDA_VISIBLE_DEVICES' in env),(str(self.home/'cuda-cache'),False))

    def test_the_second_service_is_used_while_there_is_room(self):
        with patch.object(ai,'_scheduled',True):
            url=ai._gpu_service()
            self.assertTrue(url)
            self.plan(card__api__ps=dict(json=dict(models=[dict(name=ai.MODEL)])))
            with patch.object(ai,'resources',side_effect=AssertionError('not needed')):
                self.assertEqual(ai._gpu_service(),url)
            self.plan(card__api__ps=dict(json=dict(models=[])))
            for room,wanted in (((2800,3000),url),((2799,3000),''),((2800,2999),'')):
                with patch.object(ai,'resources',return_value=room):
                    self.assertEqual(ai._gpu_service(),wanted)
            self.assertIn('主服务接管',ai._policy)
            self.plan(card__api__ps=dict(raw='{broken'))
            self.assertEqual(ai._gpu_service(),'')
            # After a wrong answer it is left alone for half a minute.
            self.plan(card__api__ps=dict(json=dict(models=[dict(name=ai.MODEL)])))
            self.assertEqual(ai._gpu_service(),'')
            with patch.object(ai,'_retry_after',0):
                self.assertEqual(ai._gpu_service(),url)

    def test_a_card_that_cannot_be_judged_leaves_the_answer_to_the_main_service(self):
        self.plan(__api__chat=said('2',model=ai.MODEL))
        ai.start()
        with patch.object(ai,'_mode','auto'):
            for name,value,reason in (('accelerator_allowed',Mock(return_value=False),'外部设备限制'),('adaptive',Mock(side_effect=OSError()),'转入主服务队列')):
                with patch.object(ai,name,value):
                    self.assertEqual(self.ask()['message']['content'],'2')
                self.assertIn(reason,ai._last_denial)
            with patch.object(ai,'_retry_after',0),patch.object(ai,'_recover_model',ai.MODEL),patch.object(ai,'_recover_at',time.monotonic()+9):
                self.ask()
            self.assertIn('等待资源稳定',ai._last_denial)
        self.assertEqual([role for role,_ in self.seen('/api/chat')],['main']*3)

    def test_the_choice_does_not_jump_and_needs_readable_memory(self):
        ai.start()
        self.assertEqual(ai.choose(),ai.DEEP_MODEL)
        # Shortly after the small model was chosen, the large one waits until the memory is stable.
        for age,wanted in ((5,ai.MODEL),(25,ai.DEEP_MODEL)):
            with patch.object(ai,'_last_choice',(ai.MODEL,time.monotonic()-age)):
                self.assertEqual(ai.choose(),wanted)
        with patch.object(engine246,'memory',return_value=(16004,3500)),patch.object(ai,'_last_choice',(None,0)):
            self.assertEqual(ai.choose(),ai.MODEL)
        with patch.object(ai,'inventory',side_effect=OSError()):
            self.assertIsNone(ai.choose())
            with self.assertRaisesRegex(pulse.ResourceLimit,'无法读取'):
                self.ask()
        self.assertEqual(self.seen('/api/chat'),[])
        with patch.object(engine246,'memory',return_value=(None,None)):
            self.assertEqual(ai.resources(),(0,0))

    def test_an_idle_model_is_unloaded_on_request(self):
        ai.start()
        row=dict(name=ai.MODEL,size=5,size_vram=0)
        self.plan(__api__ps=dict(json=dict(models=[row])),__api__generate=dict(json=dict(done=True)))
        ai._unload(ai.BASE,ai._process)
        self.assertEqual(self.seen('/api/generate'),[('main',dict(model=ai.MODEL,keep_alive=0))])
        for reply in (dict(json=dict(done=False)),dict(status=500),dict(raw='x')):
            self.plan(__api__generate=reply)
            ai._unload(ai.BASE,ai._process)
        with self.assertRaises(pulse.Cancelled),pulse.cancellable(lambda:True):
            self.plan(__api__generate=dict(json=dict(done=True)))
            ai._unload(ai.BASE,ai._process)

    def test_a_download_reports_progress_and_the_end(self):
        lines=[dict(status='pulling manifest'),*[dict(status='pulling',total=20000000,completed=n*1000000) for n in range(0,21)],dict(status='success')]
        self.plan(__api__pull=dict(raw='\n'.join(map(json.dumps,lines))))
        out=io.StringIO()
        with patch('sys.stdout',out):
            ai.pull(ai.MODEL)
        self.assertEqual((out.getvalue().count('Download:'),out.getvalue().splitlines()[0],out.getvalue().splitlines()[-1]),(11,'pulling manifest','success'))
        with patch('sys.stdout',out),self.assertRaisesRegex(ValueError,'尚未就绪'):
            ai.pull(ai.EXPERT_MODEL)
        self.plan(__api__pull=dict(raw=json.dumps(dict(error='no space'))))
        with self.assertRaisesRegex(ValueError,'no space'):
            ai.pull(ai.MODEL)

    def test_vectors_have_length_one(self):
        ai.start()
        self.plan(__api__tags=dict(json=dict(models=[dict(name=ai.EMBED_MODEL)])),__api__embed=dict(json=dict(embeddings=[[3,4],[0,-2]])))
        a,b=semantic.embed(['a','b'])
        self.assertEqual(([round(v,3) for v in a],list(b)),([.6,.8],[0,-1]))
        self.assertEqual(self.seen('/api/embed')[0][1]['input'],['a','b'])
        for broken in ([[1,2]],[[0,0],[1,1]]):
            self.plan(__api__embed=dict(json=dict(embeddings=broken)))
            with self.assertRaises(ValueError):
                semantic.embed(['a','b'])

    def test_warming_up_loads_the_model_and_asks_nothing(self):
        self.plan(__api__chat=dict(json=dict(done=True)))
        self.assertGreaterEqual(pulse.warm()['ms'],0)
        self.assertEqual(self.seen('/api/chat')[0][1]['messages'],[])
        with patch.object(engine246,'memory',return_value=(16004,2900)),self.assertRaisesRegex(ValueError,'3 GB'):
            pulse.warm()
        with pulse.slot(ai.MODEL),self.assertRaisesRegex(ValueError,'正在推理'):
            pulse.warm()
        self.plan(__api__chat=dict(json=dict(done=False)))
        with self.assertRaisesRegex(ValueError,'未完成'):
            pulse.warm()

    def test_the_large_model_of_a_finished_stage_leaves_if_memory_is_short(self):
        ai.start()
        size=3000<<20
        self.plan(__api__chat=said('{"a":1}',model=ai.DEEP_MODEL),__api__generate=dict(json=dict(done=True)),
                  __api__ps=dict(json=dict(models=[dict(name=ai.DEEP_MODEL,size=size,size_vram=0,context_length=4096)])))
        with ai.single_generation('4b'):
            ai.structured('q',dict(type='object'))
            self.assertEqual(self.seen('/api/generate'),[])
            with patch.object(engine246,'footprint',return_value=1000),patch.object(engine246,'memory',side_effect=[(16004,4300)]*3+[(16004,4300),(16004,7000)]) as memory:
                ai.structured('q',dict(type='object'))
        self.assertEqual(self.seen('/api/generate'),[('main',dict(model=ai.DEEP_MODEL,keep_alive=0))])


class Device(unittest.TestCase):
    """Read-only questions to this computer. None of them wakes the graphics card."""
    @unittest.skipUnless(os.name=='nt','Windows only')
    def test_memory_and_processor_are_read(self):
        total,free=engine246.memory()
        self.assertTrue(0<free<=total<2**24)
        with patch.object(engine246,'gpu',return_value=dict(reason='x')):
            report=engine246.inspect()
        self.assertEqual(report['totalMiB'],total)
        self.assertTrue(report['cpu'])
        self.assertLess(abs(report['at']-time.time()),5)

    @unittest.skipUnless(os.name=='nt','Windows only')
    def test_the_power_state_of_real_adapters(self):
        for name,state in engine246._adapters():
            self.assertRegex(name,r'^[A-Z]+\\')
            self.assertIn(state,range(5))
        self.assertIn(engine246.asleep(),(True,False,None))

    def test_a_card_report_must_be_complete(self):
        def report(text):
            with patch.object(engine246.subprocess,'run') as run:
                run.return_value.stdout=text.encode()
                return engine246.gpu()
        self.assertEqual(report('Card, 616.56, 4096, 3962, 0, [N/A]\n'),dict(name='Card',driver='616.56',totalMiB=4096,freeMiB=3962,usedMiB=0,load=None))
        self.assertEqual(report('a,1,2,1,0,3\nb,1,2,1,0,3'),dict(reason='no unique NVIDIA device'))
        for broken in ('Card, 1, 4096, 5000, 0, 3','Card, 1, 4096','Card, 1, x, 1, 1, 1'):
            self.assertEqual(set(report(broken)),{'reason'})
        with patch.object(engine246.subprocess,'run',side_effect=subprocess.TimeoutExpired('nvidia-smi',2)):
            self.assertEqual(engine246.gpu(),dict(reason='TimeoutExpired'))

    def test_only_an_own_local_service_is_asked(self):
        running=type('P',(),dict(poll=lambda self:None))()
        for url in ('http://example.com','http://127.0.0.1:1/x','http://localhost:11434'):
            self.assertEqual((engine246.owned(None,url,running,'m'),engine246.loaded(None,url,running)),(dict(path='unknown'),[]))
        self.assertEqual((engine246.owned(None,'',None,'m'),engine246.loaded(None,'',None)),(dict(path='offline'),[]))


try:
    import cv2,numpy
except ImportError:
    cv2=None


@unittest.skipUnless(cv2,'OpenCV needed')
class Pictures(unittest.TestCase):
    def picture(self,width=320,height=160,shade=255):
        return base64.b64encode(cv2.imencode('.png',numpy.full((height,width,3),shade,numpy.uint8))[1].tobytes()).decode()

    def look(self,op='ocr',**fields):
        return vision.handle(dict(dict(op=op,image=self.picture(),confirmed=True),**fields))

    def test_only_confirmed_pictures_are_read(self):
        with patch.object(vision,'ocr') as read:
            for wrong in (dict(confirmed=False),dict(op='erase'),dict(language='fr'),dict(image='x'*7000001),dict(image=5),dict(image=base64.b64encode(b'GIF89a').decode()),
                          dict(image=base64.b64encode(b'\x89PNG\r\n\x1a\nbroken').decode()),dict(image=self.picture(4200,10))):
                with self.subTest(wrong=str(wrong)[:40]),self.assertRaises(ValueError):
                    self.look(**wrong)
            with vision._lock,self.assertRaisesRegex(ValueError,'稍后'):
                self.look()
            read.assert_not_called()
        self.assertFalse(vision._lock.locked())

    def test_dark_screens_are_inverted_for_the_reader(self):
        lines=[dict(text=' Build failed ',box=[0,0,10,10]),dict(text='outside',box=[0,0,999,10]),dict(text='x',box=[1,2]),dict(text=' Build failed ',box=[0,0,10,10])]
        with patch.object(vision,'ocr',side_effect=lambda raw,lang:dict(lines=list(lines),language=lang)) as read:
            for shade in (20,230):
                answer=self.look(image=self.picture(shade=shade),language='zh')
                self.assertEqual((answer['width'],answer['height'],[r['text'] for r in answer['lines']]),(320,160,[' Build failed ']))
                sent=cv2.imdecode(numpy.frombuffer(read.call_args.args[0],numpy.uint8),0)
                self.assertGreater(sent.mean(),200)

    def test_boxes_are_scaled_back_to_the_picture(self):
        # One cell of the 8-pixel grid sees a keyboard, a second one the same thing weaker, a third one is below the limit.
        rows=numpy.zeros((8400,85),numpy.float32)
        size=numpy.log(80/8)
        for index,score in ((20*80+40,.9),(20*80+41,.8),(50*80+5,.3)):
            rows[index,2:5]=size,size,1
            rows[index,5+vision.LABELS.index('键盘')]=score
        class Net:
            def setInput(self,blob):
                self.shape=blob.shape
            def forward(self):
                return rows[None]
        net=Net()
        with patch.object(vision,'_net',net):
            answer=self.look('detect')
        self.assertEqual(net.shape,(1,3,640,640))
        found,=answer['objects']
        self.assertEqual((found['label'],found['score']),('键盘',90))
        for value,expected in zip(found['box'],(140,60,180,100),strict=True):
            self.assertAlmostEqual(value,expected,delta=1)
        with patch.object(vision,'_net',None),patch.object(vision,'MODEL',Path('gone')),self.assertRaisesRegex(ValueError,'YOLOX'):
            self.look('detect')


if __name__=='__main__':
    unittest.main()
