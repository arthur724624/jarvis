"""Offline fault injection. No system service, devices or real user data."""
import io,json,threading,unittest
from contextlib import closing
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from unittest.mock import Mock,patch
import local_ai as ai,pulse
from tools import compare_local as bench


class HTTP(unittest.TestCase):
    def setUp(self):
        self.reply=b''
        self.code=200
        self.count=0
        fixture=self
        class Fake(BaseHTTPRequestHandler):
            def do_POST(self):
                self.rfile.read(int(self.headers['Content-Length']))
                fixture.count+=1
                if getattr(fixture,'block',False):
                    fixture.sent.set()
                    fixture.block.wait(3)
                    return
                self.send_response(fixture.code)
                self.send_header('Content-Length',str(len(fixture.reply)+getattr(fixture,'missing',0)))
                self.end_headers()
                self.wfile.write(fixture.reply)
            def log_message(self,*a): pass
        srv=self.enterContext(ThreadingHTTPServer(('127.0.0.1',0),Fake))
        threading.Thread(target=srv.serve_forever,kwargs=dict(poll_interval=.02),daemon=True).start()
        self.addCleanup(srv.shutdown)
        self.enterContext(patch.object(ai,'BASE','http://127.0.0.1:'+str(srv.server_port)))
        self.enterContext(patch.object(ai,'_scheduled',False))

    def extract(self):
        return bench.sample(ai.DEEP_MODEL,'Planner.',bench.cases[0][0])[0]

    def packet(self,done=True):
        self.reply=json.dumps(dict(message=dict(content='{"minutes":37}'),model=ai.DEEP_MODEL,done=done)).encode()+b'\n'

    def test_empty(self):
        self.assertEqual(self.extract(),'EMPTY')

    def test_active_stop(self):
        self.sent=threading.Event()
        self.block=threading.Event()
        self.addCleanup(self.block.set)
        import time
        start=time.monotonic()
        with patch.object(ai,'admit'),pulse.slot(ai.MODEL),pulse.cancellable(self.sent.is_set),self.assertRaises(pulse.Cancelled):
            ai.infer(dict(model=ai.MODEL),4)
        self.assertLess(time.monotonic()-start,2)
        self.assertFalse(pulse.running or pulse.waiting)

    def test_stream(self):
        self.packet(False)
        self.assertEqual(self.extract(),'NO_DONE')
        self.reply=b'{"error":"private"}\n'
        self.assertEqual(self.extract(),'STREAM_ERROR')
        self.reply=b'{'
        self.assertEqual(self.extract(),'JSON')
        self.packet()
        self.assertEqual(self.extract(),37)

    def test_sixth(self):
        self.packet()
        for _ in range(5): self.assertEqual(self.extract(),37)
        self.code=500
        self.reply=b'private password'
        self.assertEqual(self.extract(),'HTTP_500')
        self.assertEqual(self.count,6)
        self.assertEqual(bench.unload(ai.DEEP_MODEL),'HTTP_500')

    def test_outcomes(self):
        self.assertEqual(bench.failure(pulse.ResourceLimit(),{}),'RESOURCE_BLOCKED')
        self.assertEqual(bench.failure(ai.AccessDenied(),{}),'ACCESS_DENIED')
        self.assertEqual(bench.exit_status(1,0,1),2)
        self.assertEqual(bench.exit_status(0,0,1),2)
        self.assertEqual(bench.exit_status(1,1,1),1)
        self.assertEqual(bench.exit_status(1,0,0),0)

    def test_disconnect_cancel_and_timeout(self):
        self.packet(False)
        self.missing=120
        self.assertEqual(self.extract(),'DISCONNECT')
        event=threading.Event()
        event.set()
        self.assertEqual(bench.sample(ai.MODEL,'','',cancel=event)[0],'CANCELLED')
        self.assertEqual(bench.sample(ai.MODEL,'','',timeout=0)[0],'TIMEOUT')
        self.assertEqual(self.count,1)

    def test_not_ready(self):
        child=Mock()
        child.poll.return_value=None
        args=Mock(diagnostic=False,model=ai.MODEL)
        with patch.object(ai,'installed',return_value=None),patch.object(bench.time,'sleep'),patch('builtins.print'):
            self.assertEqual(bench.experiment(child,args,[]),2)
            child.poll.return_value=5
            self.assertEqual(bench.experiment(child,args,[]),1)


class Decisions(unittest.TestCase):
    def test_compare(self):
        import planner
        from datetime import datetime
        now=datetime(2027,1,4,10)
        self.assertEqual([bench.deterministic(t) for t,_ in bench.cases],[37,0,75])
        self.assertIsNone(planner.word_reminder('提醒我过两小时左右取餐',now))
        self.assertIsNone(planner.word_reminder('提醒我过两小时改成三小时取餐',now))
        self.assertIsNone(planner.word_reminder('不要提醒我过两小时取餐',now))
        self.assertEqual(planner.word_reminder('提醒我过一刻钟去听课',now)['title'],'去听课')

    def test_admission(self):
        for names,ram in [([],9000),([ai.EXPERT_MODEL],4000),([ai.MODEL],0),([ai.MODEL],1400)]:
            self.assertIsNone(ai.capacity(names,ram,[]))
        weight=dict(name=ai.MODEL,size=2300*1048576)
        self.assertEqual(ai.capacity([ai.MODEL,ai.DEEP_MODEL],1500,[weight,weight]),ai.MODEL)
        with patch.object(ai,'installed',return_value=None):
            self.assertIsNone(ai.choose())

    def test_cancelled_fallback(self):
        with patch.object(ai,'_scheduled',True),patch.object(ai,'_gpu_service',return_value=''),patch.object(ai,'endpoint') as send:
            with pulse.slot(ai.DEEP_MODEL):
                with pulse.slot(ai.MODEL):
                    with pulse.cancellable(lambda:True),self.assertRaises(pulse.Cancelled):
                        ai.infer(dict(model=ai.MODEL),2)
                send.assert_not_called()
            self.assertFalse(pulse.running or pulse.waiting)
            with pulse.slot(ai.MODEL):
                ai.infer(dict(model=ai.MODEL),2)
                self.assertIn('main',pulse.running)
            self.assertIsNone(pulse._active.get())

    def test_occupied(self):
        with patch.object(ai,'_scheduled',True),patch.object(ai,'_gpu_service',return_value=''),patch.object(ai,'endpoint') as send:
            def run():
                with pulse.slot(ai.MODEL):
                    ai.infer(dict(model=ai.MODEL),2)
            with pulse.slot(ai.DEEP_MODEL):
                thread=threading.Thread(target=run)
                thread.start()
                thread.join(.15)
                send.assert_not_called()
            thread.join(2)
            send.assert_called_once()
            self.assertFalse(pulse.running or pulse.waiting)

    def test_fractions(self):
        from datetime import datetime
        import planner
        now=datetime(2026,12,25,10)
        for sentence,minutes in [(bench.cases[2][0],75),('remind me in one and a half hours to eat',90),
                ('In two hours and a quarter, remind me to read',135),('一刻钟后提醒我复习',15),
                ('Ingatkan saya dalam satu jam suku untuk belajar',75),('dalam dua jam setengah ingatkan saya balik',150),
                ('in a quarter of an hour remind me to check',15),('not in an hour',None),
                ('in an hour or two remind me to eat',None),('in one hour, actually two, remind me to eat',None)]:
            with self.subTest(sentence=sentence):
                self.assertEqual(planner.explicit_time(sentence,now),int(now.timestamp())+minutes*60 if minutes else None)
import test_round2,dispatch,missions,server,semantic,personal
from test_round2 import ts,Q


class Recovery(test_round2.Fixture):
    def test_restart_changed(self):
        for change,expected in [(False,'reconciled'),(True,'unknown')]:
            p=self.book.preview(Q.replace('报告','论文' if change else '报告'))
            with patch.object(self.book,'verify',side_effect=OSError),self.assertRaises(OSError):
                self.book.approve(p['id'])
            if change:
                with closing(server.connect()) as db,db:
                    db.execute("UPDATE entries SET title='另一个事项'")
            server.setup()
            with closing(server.connect()) as db:
                self.assertEqual(db.execute('SELECT state FROM operations_v1 ORDER BY rowid DESC').fetchone()[0],expected)

    def test_new_dependency(self):
        job=dict(status='running',log=[],text='check',graph=missions.steps(['health','security','recheck'],'check'))
        read=Mock(side_effect=['A','B','C','D'])
        def step(key): return missions.checkpoint(job,key,key,read,Mock())
        for key in job['graph']: step(key)
        job['graph']['recheck']['depends']=['security']
        self.assertEqual(step('health'),'A')
        self.assertEqual(step('security'),'B')
        self.assertEqual(step('recheck'),'D')

    def test_undo(self):
        first=server.modify(dict(op='add',items=[dict(kind='memory',title='A')]))[0]
        key=first['id']
        edited=server.modify(dict(op='edit',id=key,title='B',keepPrevious=True,revision=first['revision']))[0]
        action=dict(op='undo',id=key,revision=edited['revision'])
        self.assertEqual(server.modify(action)[0]['title'],'A')
        with self.assertRaises(ValueError): server.modify(action)
        server.modify(dict(op='delete',id=key))
        with closing(server.connect()) as db:
            self.assertFalse(db.execute('SELECT 1 FROM previous_memory').fetchone())

    def test_project_ids(self):
        for title in ('A','B'):
            server.modify(dict(op='add',items=[dict(kind='memory',category='project',title='deadline '+title,project='lab',newProject=True)]))
        a,b=server.entries()
        self.assertNotEqual(a['project'],b['project'])
        with patch.object(ai,'status',return_value='offline'):
            refs=semantic.search(server.connect,'memory','tarikh akhir',role='jarvis',project=a['project'])['refs']
            self.assertEqual([r['body'] for r in refs],[a['title']])

    def test_aba(self):
        self.add()
        row=server.entries()[0]
        key=row['id']
        for _ in range(2):server.modify(dict(op='toggle',id=key))
        stale=dict(op='edit',id=key,title='wrong',revision=row['revision'])
        with self.assertRaises(ValueError):server.modify(stale)
        base=[row['title'],row['due'],False,row['revision']]
        change=dict(cid='a'*32,base=base,title='OK',id=key,due=None,done=True)
        data=dict(confirmed=True,changes=[change])
        with self.assertRaises(ValueError):personal.merge(server.connect,data)
        base[-1]=server.entries()[0]['revision']
        self.assertEqual(personal.merge(server.connect,data)['count'],1)
        with self.assertRaises(ValueError):personal.merge(server.connect,data)
class Stability(unittest.TestCase):
    def test_pause_and_release(self):
        model='test-only'
        self.addCleanup(pulse.failures.pop,model,None)
        with patch.object(pulse.time,'monotonic',return_value=20) as clock:
            pulse.outcome(model,False)
            pulse.ready(model)
            pulse.outcome(model,False)
            with self.assertRaises(ValueError):pulse.ready(model)
            clock.return_value=32
            pulse.ready(model)
            pulse.outcome(model,True)
        with self.assertRaises(ValueError),pulse.slot(ai.MODEL,timeout=0):
            self.fail()
        self.assertFalse(pulse.running or pulse.waiting or pulse.reservations)

    def test_manifest(self):
        with patch.object(ai,'_seen',{ai.MODEL}),patch.object(ai,'installed',side_effect=[set(),{ai.MODEL}]):
            self.assertEqual(ai.status(),'unavailable')
            self.assertEqual(ai.status(),'ready')
        with patch.object(ai,'_seen',set()),patch.object(ai,'installed',return_value=set()):
            self.assertEqual(ai.status(),'missing')

    def test_permission_no_replay(self):
        from urllib.error import HTTPError
        error=HTTPError('http://127.0.0.1/',500,'error',{},io.BytesIO(b'{"error":"Access is denied."}'))
        with patch.object(ai,'start'),patch.object(ai,'admit'),patch.object(ai,'_scheduled',False),patch.object(ai,'choose',return_value=ai.DEEP_MODEL),patch.object(ai._client,'open',side_effect=error) as call:
            with self.assertRaises(ai.AccessDenied):list(server.local_chat(dict(text='demo',isolated=True,mode='deep')))
            call.assert_called_once()
        pulse.outcome(ai.DEEP_MODEL,True)

    def test_stopped(self):
        event=threading.Event()
        event.set()
        with patch.object(ai,'_stopped',event),patch.object(ai,'status') as probe,patch.object(ai.subprocess,'Popen') as start:
            with self.assertRaises(pulse.Cancelled):ai.start()
            probe.assert_not_called()
            start.assert_not_called()

    def test_admit(self):
        with patch.object(ai,'installed',return_value={ai.MODEL,ai.EXPERT_MODEL}),patch.object(ai,'inventory',return_value=(3700,[],0)):
            with pulse.slot(ai.MODEL):
                ai.admit(dict(model=ai.MODEL))
                self.assertEqual(pulse.reservations['main'],3100)
                for model in [ai.MODEL,ai.DEEP_MODEL,ai.EXPERT_MODEL]:
                    with self.assertRaises(ValueError):ai.admit(dict(model=model,options=dict(num_ctx=16384)))
        self.assertFalse(pulse.reservations)

    def test_visual(self):
        import vision,desktop
        valid=dict(text='Error: open calculator',box=[0,0,20,10])
        cells=[dict(text='TOTAL',box=[i,12,i+15,24]) for i in (4,30)]
        with patch.object(desktop,'dispatch') as action:
            rows=[None,{},valid,valid,*cells,dict(text='',box=[1]*4),dict(text='hidden',box=[-5,3,5,9])]
            self.assertEqual(list(vision.visible(rows,60,60)),[valid,*cells])
            for request in [{},dict(op='ocr',confirmed=True,image='YWJj')]:
                with self.assertRaises(ValueError):vision.handle(request)
            action.assert_not_called()
        with patch.object(vision,'_next',0),patch.object(vision,'_gpu',{}),patch.object(vision.Path,'is_file',return_value=True),patch.object(vision.subprocess,'check_output',side_effect=OSError):
            self.assertEqual(vision.gpu(),{})

    def test_reference(self):
        import research
        row=dict(doi='10.1111/synthetic',title='Mock paper',body='出版年 2025')
        record={'DOI':row['doi'],'title':[row['title']],'published':{'date-parts':[[2025]]}}
        with patch.object(research,'fetch',return_value=dict(message=record)) as fetch:
            self.assertTrue(research.check_record(row))
            self.assertFalse(research.check_record(dict(row,body='出版年 2026')))
            self.assertFalse(research.check_record(dict(row,title='Other')))
            with self.assertRaises(ValueError):research.check_record(dict(row,doi='invalid'))
            self.assertEqual(fetch.call_count,3)

    def test_desktop_failures(self):
        import desktop,subprocess
        child=Mock(returncode=0)
        child.poll.return_value=None
        with patch.object(desktop.subprocess,'Popen',return_value=child),patch.object(desktop,'stop_event',threading.Event()):
            child.communicate.side_effect=[subprocess.TimeoutExpired('test',1),(b'{}',b'')]
            with patch.object(desktop.time,'monotonic',side_effect=[0,23]),self.assertRaisesRegex(ValueError,'超时'):
                desktop.ps(dict(op='windows'),True)
            child.kill.assert_called_once()
            child.poll.return_value=0
            child.communicate.side_effect=[(b'',b''),(b'{"error":true}',b''),(b'[1]',b'')]
            for _ in range(2):
                with self.assertRaises(ValueError):desktop.ps({})
            self.assertEqual(desktop.ps({}),[1])
            with patch.object(desktop,'watch_stop'),patch.object(desktop,'dispatch',side_effect=ValueError):
                with self.assertRaises(ValueError):desktop.handle(dict(op='execute',step={},confirmed=True))
                self.assertFalse(desktop.run_lock.locked())
class Boundaries(unittest.TestCase):
    def test_voice_timer(self):
        import speech_bridge as bridge
        child=Mock()
        child.poll.return_value=None
        child.stdout.readline.side_effect=[b'{"text":""}',b'{"text":"next"}',b'{"text":[] }']
        timers=[]
        def timer(interval,action):
            timers.append(action)
            return Mock()
        with patch.object(bridge,'child',None),patch.object(bridge,'timer',None),patch.object(bridge.companion,'voice_available',return_value=True),patch.object(bridge.subprocess,'Popen',return_value=child) as launch,patch.object(bridge.threading,'Timer',side_effect=timer):
            self.assertEqual(bridge.request(dict(op='warm'))['text'],'')
            self.assertEqual(bridge.request(dict(op='warm'))['text'],'next')
            timers[0]()
            child.kill.assert_not_called()
            launch.assert_called_once()
            with self.assertRaises(ValueError):bridge.request(dict(op='warm'))
            child.kill.assert_called_once()
            child.poll.return_value=1
            timers[-1]()
            self.assertIsNone(bridge.child)
            child.wait.assert_called_once()

    def test_window_actions(self):
        import desktop as d
        win=dict(id='w',title='Notes',app='Notepad',hwnd=1,pid=3)
        with patch.object(d,'windows',return_value=[win]),patch.object(d,'stop_event',threading.Event()),patch.object(d.subprocess,'Popen') as launch:
            self.assertEqual(d.handle(dict(op='windows')),[dict(id='w',title='Notes',app='Notepad')])
            self.assertEqual(d.current('w'),win)
            with self.assertRaises(ValueError):d.current('old')
            with patch.object(d,'best_window',return_value=win):
                self.assertTrue(d.launch(dict(kind='system',target='notepad.exe',name='Notepad'))['verified'])
            launch.assert_called_once()
            with patch.object(d,'note_editor',return_value=8),patch.object(d,'note_contents',side_effect=['a','a','a\nb','a','other']),patch.object(d,'editor_message',return_value=1) as edit:
                self.assertTrue(d.append_note(win,'b')['verified'])
                with self.assertRaises(ValueError):d.append_note(win,'b')
                self.assertEqual(edit.call_count,3)
            rows=[dict(action='fill',name='Name',id='field'),dict(action='invoke',name='OK',id='accept')]
            with patch.object(d,'ps',return_value=rows):
                options=d.controls(win)
                self.assertEqual(list(options.values()),rows[:1])
                step=dict(control=next(iter(options)),text='line\nbreak')
                with self.assertRaises(ValueError):d.apply_control(win,step)
            with patch.object(d,'controls',return_value=options),patch.object(d,'ps',return_value=dict(verified=True,status='filled')):
                self.assertTrue(d.apply_control(win,dict(step,text='safe'))['verified'])
                with self.assertRaises(ValueError):d.apply_control(win,dict(control='gone'))

    def test_catalog(self):
        import desktop as d
        rows=[dict(kind='app',name='Viewer',target='Viewer'),dict(kind='app',name='Bad',target='-invalid')]
        with patch.object(d,'ps',return_value=rows) as ps,patch.object(d,'catalog',{}):
            apps=d.scan(True)
            self.assertEqual(apps,d.scan())
            ps.assert_called_once()
            self.assertEqual({r['name'] for r in apps},{'Notepad','Calculator','Viewer'})

    def test_ocr_response(self):
        import vision
        valid=dict(text='Error C2045',box=[20,30,40,50])
        with patch.object(vision.subprocess,'run') as runner:
            runner.return_value.stdout=json.dumps(dict(lines=[valid,None,{},dict(text='Book')])).encode()
            self.assertEqual([x['error'] for x in vision.ocr(b'pixels','en')['lines']],[True,False])
            for payload in (b'{}',b'bad'):
                runner.return_value.stdout=payload
                with self.assertRaises(ValueError):vision.ocr(b'pixels','en')
        with patch.object(vision,'_net',None),patch.object(vision.Path,'is_file',return_value=False):
            with self.assertRaises(ValueError):vision.detect(None,None,None)

    def test_manifest_recheck(self):
        with patch.object(ai,'_seen',{ai.MODEL}),patch.object(ai,'installed',side_effect=[set(),{ai.MODEL},set(),set()]),patch.object(ai,'inventory',return_value=(3700,[],0)),patch.object(ai.time,'sleep') as delay:
            ai.admit(dict(model=ai.MODEL))
            with self.assertRaises(ai.AccessDenied):ai.admit(dict(model=ai.MODEL))
            self.assertEqual(delay.call_count,2)

    def test_hour_voice(self):
        import dialogue
        session=dialogue.Session(Mock(),None,Mock(),Mock(),None)
        session.cancel(3)
        reply=session.reply(bench.cases[2][0],3)
        self.assertIn('确认设置',reply['text'])
        session.cancel(4,True)
        self.assertIsNone(session.pending)
        session.modify.assert_not_called()

    def test_response_rejected(self):
        with patch.object(ai,'start'):
            for value in (b'[]',b'{"model":"unexpected","done":true}',b'{"message":{"content":7}}',b'{"done":false}'):
                with patch.object(server,'open_model',return_value=io.BytesIO(value)),self.assertRaises(ValueError):
                    list(server._stream_model(dict(model=ai.MODEL)))
class Durable(test_round2.Fixture):
    def test_receipt_fields(self):
        item=dict(title='design',due=ts(13),effort=63,progress=10,buffer=25,travel=18)
        key='5'*32
        self.book.reminder(item,key)
        self.book.reminder(item,key)
        self.assertEqual(len(server.entries()),1)
        self.assertEqual(server.entries()[0]['effort'],63)
        with self.assertRaises(ValueError):self.book.reminder(dict(item,effort=64),key)
        with self.assertRaises(ValueError):self.book.reminder(dict(item,buffer=19),'1'*32)
        self.assertEqual(len(server.entries()),1)

    def test_unknown_reproposal(self):
        with patch.object(self.book,'verify',side_effect=OSError),self.assertRaises(OSError):
            self.book.approve(self.book.preview(Q)['id'])
        with closing(server.connect()) as db,db:
            db.execute("UPDATE entries SET title='changed'")
        server.setup()
        with self.assertRaisesRegex(ValueError,'未核实'):self.book.preview(Q)
        self.assertEqual(len(server.entries()),1)

    def test_home_uncertain(self):
        body=dict(op='turn_on',device='light.study',confirmed=True)
        pending=dispatch.Permits()
        execute=Mock(return_value=dict(verified=False))
        def apply():
            return dispatch.execute(server.connect,pending,'home',dict(body,ticket=pending.issue('home',body)),execute)
        apply()
        server.setup()
        with self.assertRaises(ValueError):apply()
        execute.assert_called_once()
        self.assertTrue(dispatch.unresolved(server.connect,'home',dict(body,level=None)))

    def test_memory_purge(self):
        entry=server.modify(dict(op='add',items=[dict(kind='memory',title='rev A')]))[0]
        key=entry['id']
        row=server.modify(dict(op='edit',title='rev B',id=key,keepPrevious=True))[0]
        self.assertTrue(row.get('canUndo'))
        row=server.modify(dict(op='edit',title='rev C',id=key))[0]
        self.assertFalse(row['canUndo'])
        with self.assertRaises(ValueError):server.modify(dict(op='undo',revision=row['revision'],id=key))
class Review(test_round2.Fixture):
    def test_checked_does_not_execute(self):
        approve=Mock(side_effect=OSError)
        body=dict(op='turn_on',device='light.a',confirmed=True)
        import time
        with self.assertRaises(OSError):
            dispatch.study_write(server.connect,body,time.monotonic()+40,approve)
        key=dispatch.review(server.connect,{})['items'][0]['id']
        self.assertEqual(dispatch.unresolved(server.connect,'action',dict(name='light:light.a:turn_on',confirmed=True)),key)
        request=dict(ack=key,confirmed=True)
        with self.assertRaises(ValueError):dispatch.review(server.connect,dict(ack=key))
        with patch.object(dispatch,'active',{key}),self.assertRaises(ValueError):
            dispatch.review(server.connect,request)
        self.assertFalse(dispatch.review(server.connect,request)['items'])
        with self.assertRaises(ValueError):dispatch.review(server.connect,request)
        approve.assert_called_once()

    def test_legacy_journal(self):
        body=dict(op='turn_on',device='light.a',confirmed=True,level=None)
        digest=dispatch.Permits.fingerprint('home',body)
        with closing(server.connect()) as db,db:
            db.execute("INSERT INTO operations_v1 VALUES(?,'home',?,1,'unknown',NULL,NULL,1)",('7'*64,digest))
        self.assertEqual(dispatch.unresolved(server.connect,'home',{k:v for k,v in body.items() if v is not None}),'7'*64)

    def test_study_recovery(self):
        home=personal.Home('http://test','mock',['light.a','fan.b'])
        calls=[]
        def device(path,body=None):
            if body:
                calls.append(body['entity_id'])
                if body['entity_id']=='fan.b':raise OSError
                return {}
            key=path.split('/')[1]
            return dict(entity_id=key,state='on' if key=='light.a' and key in calls else 'off')
        home.request=device
        def study():
            key=home.study(dict(op='study'))['ticket']
            return home.study(dict(op='apply-study',ticket=key,confirmed=True),lambda d,expiry,fn:dispatch.study_write(server.connect,d,expiry,fn))
        self.assertEqual([i['result'] for i in study()['items']],['verified','unknown'])
        server.setup()
        self.assertEqual([i['result'] for i in study()['items']],['verified','unknown'])
        self.assertEqual(calls,['light.a','fan.b'])

    def test_manual_no_downgrade(self):
        import flight
        with patch.object(ai,'start'),patch.object(ai,'choose',return_value=ai.MODEL),patch.object(ai,'installed',return_value={ai.MODEL,ai.EXPERT_MODEL}),patch.object(ai,'infer') as send:
            with self.assertRaisesRegex(ValueError,'资源不足'):flight.design('demo',mode='expert')
            send.assert_not_called()
class LastMile(unittest.TestCase):
    def test_stop_before_send(self):
        event=threading.Event()
        with patch.object(ai,'_stopped',event),patch.object(ai,'_scheduled',False),patch.object(ai,'endpoint') as send:
            with pulse.slot(ai.MODEL):
                ai.request_stop()
                with self.assertRaises(pulse.Cancelled):
                    ai.infer(dict(model=ai.MODEL),1)
            send.assert_not_called()
            with self.assertRaises(pulse.Cancelled),pulse.slot(ai.DEEP_MODEL):
                self.fail('admitted after shutdown')
            self.assertFalse(pulse.running or pulse.waiting)

    def test_context_on_accelerator(self):
        with patch.object(ai,'_scheduled',True),patch.object(ai,'_retry_after',0),patch.object(ai,'_policy'),patch.object(ai,'_gpu_service',return_value='http://127.0.0.1'),patch.object(ai,'resources',return_value=(1700,3000)),patch.object(ai,'_open') as send:
            with pulse.slot(ai.MODEL),self.assertRaises(pulse.ResourceLimit):
                ai.infer(dict(model=ai.MODEL,options=dict(num_ctx=8192)),1)
            send.assert_not_called()
            self.assertFalse(pulse.reservations)

    def test_backup_out_of_space(self):
        from pathlib import Path
        import vault,tempfile,errno
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'test.db'
            backup=Path(str(path)+'.pre-encryption.dpapi')
            path.write_bytes(b'old')
            with patch.object(vault,'_dpapi',side_effect=lambda b,_:b),patch.object(vault.os,'fsync',side_effect=[None,OSError(errno.ENOSPC,'full')]):
                with self.assertRaises(OSError):
                    vault._save(path,b'new',backup=True)
            self.assertFalse(backup.exists())
            self.assertEqual(path.read_bytes(),b'old')
            self.assertEqual(list(path.parent.iterdir()),[path])
            backup.write_bytes(b'keep')
            with patch.object(vault,'_dpapi',side_effect=lambda b,_:b),self.assertRaises(ValueError):
                vault._save(path,b'new',backup=True)
            self.assertEqual(backup.read_bytes(),b'keep')
            self.assertEqual(path.read_bytes(),b'old')
