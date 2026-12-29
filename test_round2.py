"""Round two. Synthetic data, fixed dates, no model or device required."""
import json, sqlite3, tempfile, unittest
from datetime import datetime
from contextlib import closing
from pathlib import Path
from unittest.mock import Mock,patch
import dispatch, dialogue, flight, server, studio

Q='明天下午三点前要交报告，还要做45分钟，帮我安排并提醒'
def ts(h,m=0):
    return int(datetime(2026,12,28,h,m,tzinfo=dispatch.KL).timestamp())


class Fixture(unittest.TestCase):
    def setUp(self):
        folder=self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.object(server,'DB',Path(folder)/'fixture.db'))
        sqlite3.connect(server.DB).close()
        server.setup()
        self.book=dispatch.Book(server.connect)
        self.today=datetime(2026,12,27,18,tzinfo=dispatch.KL)
        self.enterContext(patch.object(dispatch,'datetime',wraps=datetime)).now.side_effect=lambda zone:self.today
        self.enterContext(patch('time.time',side_effect=lambda:self.today.timestamp()))
        # At most 32 course previews may wait. Those of one test must not use up the places of the next.
        self.enterContext(patch.object(studio,'_pending',{}))

    def add(self,h=15,m=30,**fields):
        server.modify(dict(op='add',items=[dict(kind='task',title='实验报告',due=ts(h,m),**fields)]))


class Deadlines(Fixture):
    def test_overlap(self):
        self.add(effort=60)
        before=server.DB.read_bytes()
        p=self.book.preview(Q)
        self.assertIn('13:45',p['text'])
        self.assertIn('14:30',p['text'])
        self.assertEqual(before,server.DB.read_bytes())
        layout=flight.schedule(dict(start=ts(14,15),deadline=ts(15),gap=0,steps=[dict(minutes=45,after=[])]),server.entries())
        self.assertEqual((layout['finish'],layout['slack']),(ts(16,15),-75))
        self.book.approve(p['id'])
        self.assertIn(ts(13,45),[r['due'] for r in server.entries()])
        self.assertNotIn('id',self.book.preview(Q))

    def test_race(self):
        p=self.book.preview(Q)
        self.assertIn('14:15',p['text'])
        self.add(effort=59,progress=50,travel=20,buffer=10)
        with self.assertRaises(ValueError):
            self.book.approve(p['id'])
        self.assertEqual(len(server.entries()),1)

    def test_fields(self):
        for when,duration,start in [('上午十一点','四十五分钟','10:15'),('上午 11 点','45分钟','10:15'),
                ('中午十二点','45分钟','11:15'),('下午两点半','半小时','14:00'),('下午两点半','30分钟','14:00'),
                ('凌晨一点','两小时','23:00'),('午夜十二点','一刻钟','23:45')]:
            with self.subTest(when=when):
                p=self.book.preview(f'明天{when}前交CS 102 报告，需要{duration}，帮我安排并提醒。')
                self.assertIn('CS 102 报告',p['text'])
                self.assertIn(start,p['text'])
        self.today=datetime(2026,12,31,18,tzinfo=dispatch.KL)
        self.assertIn('2027-01-01',self.book.preview(Q)['text'])

    def test_point(self):
        self.add(15)
        self.assertIn('14:15',self.book.preview(Q)['text'])
        self.add(14,40)
        self.assertIn('13:55',self.book.preview(Q)['text'])

    def test_no_room(self):
        self.add(15,0,effort=1500)
        with self.assertRaises(ValueError):
            self.book.preview(Q)
        server.modify(dict(op='toggle',id=server.entries()[0]['id']))
        self.assertIn('14:15',self.book.preview(Q)['text'])

    def test_voice(self):
        s=dialogue.Session(Mock(),server.entries,server.modify,Mock(),Mock(),deadlines=self.book)
        p=s.reply('明天上午十一点前交Report 2，需要45分钟，帮我安排并提醒',0)
        self.assertIn('10:15',p['text'])
        self.assertFalse(server.entries())

        self.assertIn('Report 2',s.reply('确认设置',0)['text'])
        s.reply('确认设置',0)
        self.assertEqual([r['due'] for r in server.entries()],[ts(10,15)])

    def test_invalid(self):
        for q in ['不要'+Q,'“'+Q+'”',Q.replace('下午',''),Q.replace('三点','十三点'),Q.replace('45','0'),Q[:-2],Q+'，算了']:
            token=self.book.preview(Q)['id']
            with self.assertRaises(ValueError):
                self.book.preview(q)
            with self.assertRaises(ValueError):
                self.book.approve(token)
        self.assertFalse(server.entries())

class Lifecycle(Fixture):
    def test_no_models(self):
        import local_ai,io
        with patch.object(local_ai,'endpoint',return_value=io.BytesIO(b'{"models":[]}')),patch('time.sleep') as wait:
            self.assertEqual(local_ai.installed(),set())
            wait.assert_not_called()
        with patch.object(local_ai,'endpoint',side_effect=OSError):
            self.assertEqual(local_ai.status(),'offline')

    def test_reap(self):
        import companion,subprocess
        c=companion.Companion(server.connect,'')
        child=c.listener=Mock()
        child.poll.return_value=None
        child.wait.side_effect=[subprocess.TimeoutExpired('worker',2),0]
        c.heartbeat()
        c.stop_listener()
        child.kill.assert_called_once()
        self.assertEqual(child.wait.call_count,2)
        self.assertIsNone(c.listener)

class Effects(Fixture):
    def test_cancel_restart(self):
        import time
        task='a'*32
        def execute(index):
            permits=dispatch.Permits()
            body=dict(task=task,position=index,confirmed=True,name='calculator')
            return dispatch.execute(server.connect,permits,'action',dict(body,ticket=permits.issue('action',body)),perform)
        perform=Mock(return_value=dict(verified=True))
        execute(0)
        server.setup()
        with self.assertRaises(ValueError): execute(0)
        dispatch.stop_task(server.connect,task)
        server.setup()
        with self.assertRaises(ValueError): execute(1)
        perform.assert_called_once()

    def test_simple(self):
        key='a'*32
        task=dict(title='fixture',due=ts(9))
        self.book.reminder(task,key)
        dispatch.Book(server.connect).reminder(task,key)
        self.assertEqual(len(server.entries()),1)
        with self.assertRaises(ValueError):
            self.book.reminder(dict(task,due=ts(10)),key)
        action=Mock(side_effect=OSError)
        import time
        with self.assertRaises(OSError):
            self.book.voice_action('calculator',action,time.monotonic()+25)
        with self.assertRaises(ValueError):
            self.book.voice_action('calculator',action,time.monotonic()+25)
        action.assert_called_once()

    def test_unknown(self):
        route='home'
        data=dict(op='turn_on',device='fixture',confirmed=True)
        run=Mock(side_effect=OSError)
        def perform():
            permits=dispatch.Permits()
            return dispatch.execute(server.connect,permits,route,dict(data,ticket=permits.issue(route,data)),run)
        with self.assertRaises(OSError):
            perform()
        with self.assertRaises(ValueError):
            perform()
        run.assert_called_once()
        with closing(server.connect()) as db:
            self.assertEqual(db.execute('SELECT state FROM operations_v1').fetchone()[0],'unknown')

        key=dispatch.unresolved(server.connect,route,data)
        self.assertEqual(dispatch.unresolved(server.connect,route,data,key),'reviewed')
        self.assertIsNone(dispatch.unresolved(server.connect,route,data))
        run.assert_called_once()

    def test_resume(self):
        p=self.book.preview(Q)
        with patch.object(self.book,'verify',side_effect=OSError):
            with self.assertRaises(OSError):
                self.book.approve(p['id'])
        self.add(effort=60)
        self.assertNotIn('id',dispatch.Book(server.connect).preview(Q))
        self.assertEqual(len(server.entries()),2)

    def test_dag(self):
        import missions
        job=dict(status='running',log=[],graph=missions.steps(['health','memory','recheck'],'test',{'recheck':['health']}),
                 checks=dict(memory={},recheck={}))
        missions.checkpoint(job,'health','h',lambda:'ok',Mock())
        self.assertEqual(set(job['checks']),{'memory','health'})
        for deps in ([{}],['health','health']):
            with self.assertRaises(ValueError):
                missions.steps(['health','recheck'],'test',{'recheck':deps})

class Reasoning(unittest.TestCase):
    def test_route_stream(self):
        import local_ai,io
        models=[local_ai.MODEL,local_ai.DEEP_MODEL,local_ai.EXPERT_MODEL]
        with patch.object(local_ai,'installed',return_value=set(models)),patch.object(local_ai,'choose',return_value=models[1]):
            self.assertEqual(flight.route('auto')[0],models[1])
            self.assertIn('降级',flight.route('expert')[1])
            self.assertEqual(flight.route('fast')[0],models[0])
            with self.assertRaises(ValueError): flight.route('other')
            payload=json.dumps(dict(model=models[1],message=dict(content=json.dumps(dict(risk='时长',test='计时'))),done=True))
            with patch.object(local_ai,'start'),patch.object(local_ai,'infer',return_value=io.BytesIO(payload.encode())):
                review=flight.design('demo',[dict(title='demo',minutes=15,check='ok',after=[])])
                self.assertEqual(review['model'],models[1])
                self.assertIsInstance(review['firstMs'],int)

class Voice(Fixture):
    def test_stale(self):
        import companion
        service=companion.Companion(server.connect,'')
        child=service.listener=Mock()
        child.stdout=[json.dumps(e) for e in [dict(cancel=True,serial=2),dict(cancel=True,serial=1),
                      dict(text='确认设置',serial=1),dict(text=Q,partial=True,serial=2)]]
        s=dialogue.Session(Mock(),server.entries,server.modify,Mock(),Mock(),deadlines=self.book)
        s.reply(Q,0)
        with patch('threading.Thread') as spawn:
            service.serve_voice(child,s)
            spawn.assert_not_called()
        self.assertIsNone(s.pending)
        self.assertIsNone(self.book.pending)

class Memory(Fixture):
    def test_quiet(self):
        import companion
        with closing(server.connect()) as db,db:
            db.executemany('INSERT OR REPLACE INTO preferences VALUES(?,?)',[('quietStart',1320),('quietEnd',420)])
        s=companion.Companion(server.connect,'')
        s.monitor=Mock()
        s.monitor.check.return_value=[]
        for hour in (22,23,0,6):
            s.check({},int(datetime(2026,12,27,hour,0).timestamp()))
        s.monitor.check.assert_not_called()
        s.check({},int(datetime(2026,12,27,7,0).timestamp()))
        s.monitor.check.assert_called_once()

    def test_correction(self):
        import semantic
        base=dict(kind='memory',project='JM HomeVerse',category='project',owner='jarvis')
        items=[dict(base,title='教育费每月 RM10,000'),dict(base,owner='friday',title='教育费 private')]
        server.modify(dict(op='add',items=items))
        ident=next(e['id'] for e in server.entries() if e['owner']=='jarvis')
        with patch.object(semantic.local_ai,'status',return_value='offline'):
            def lookup():
                return [x['body'] for x in semantic.search(server.connect,'memory','tuition',role='jarvis',project=base['project'])['refs']]
            self.assertEqual(lookup(),[items[0]['title']])
            server.modify(dict(op='edit',id=ident,title='教育费每年 RM10,000',revision=1))
            self.assertEqual(lookup(),['教育费每年 RM10,000'])
            with self.assertRaises(ValueError):
                server.modify(dict(op='delete',id=ident,revision=1))
            server.modify(dict(op='delete',id=ident,revision=2))
            self.assertFalse(lookup())

    def test_reschedule(self):
        self.add()
        row=server.entries()[0]
        server.modify(dict(op='edit',title='changed',id=row['id'],due=int(self.today.timestamp())-1))
        self.assertEqual(server.due_now(),['changed'])
        server.setup()
        self.assertEqual(server.due_now(),[])

class Mobile(Fixture):
    def test_version(self):
        import personal
        self.add()
        row=server.entries()[0]
        item=dict(cid='a'*32,id=row['id'],base=[row['title'],row['due'],False],
                  title=row['title'],due=row['due']+600,done=False)
        def send(one):
            return personal.merge(server.connect,dict(confirmed=True,changes=[one]))
        with self.assertRaises(ValueError):
            send(dict(item,base=[row['title'],row['due'],0]))
        self.assertEqual(send(item)['count'],1)
        for cid in ['a','b']:
            with self.assertRaises(ValueError):
                send(dict(item,cid=cid*32))
        self.assertEqual([r['due'] for r in server.entries()],[row['due']+600])


class Recovery(Fixture):
    def test_watchdog(self):
        from tools.watch_service import supervise
        from contextlib import nullcontext
        def child(code):
            p=Mock()
            p.wait.return_value=code
            return nullcontext(p)
        delay=Mock()
        with patch('builtins.print'):
            start=Mock(side_effect=[child(1),child(1),child(130)])
            self.assertEqual(supervise(start,delay),0)
            self.assertEqual(start.call_count,3)
            delay.reset_mock()
            self.assertEqual(supervise(lambda:child(1),delay),1)
            self.assertEqual([v.args[0] for v in delay.call_args_list],[4,8,16])

    def test_feedback(self):
        import learning
        def request(op='status',version=None):
            return learning.handle(server.connect,dict(op=op,confirmed=True,version=version))
        request('on')
        job=dict(id='demo',text='Python',role='friday',kind='analysis',mode='fast',status='done')
        for choice in ['short','steps']:
            learning.save(server.connect,job,choice)
        token=request()['undo']['seq']
        self.assertEqual(request('undo',token)['groups'][0]['style'],learning.STYLES['short'])
        with self.assertRaises(ValueError):
            request('undo',token)
        self.assertIsNone(request('clear')['undo'])

    def test_storage(self):
        import vault
        original=server.DB.read_bytes()
        with patch.object(vault,'_dpapi',side_effect=lambda raw,_:raw),patch.object(vault.os,'fsync',side_effect=OSError('full')):
            with self.assertRaises(OSError):
                vault._save(server.DB,original)
        self.assertEqual(server.DB.read_bytes(),original)
        with closing(server.connect()) as db:
            self.assertEqual(db.execute('PRAGMA quick_check').fetchone()[0],'ok')

    def test_desktop(self):
        import desktop
        with patch.object(desktop,'catalog',{}),patch.object(desktop,'launch') as launch:
            with self.assertRaises(ValueError):
                desktop.dispatch(dict(op='launch',app='missing'))
            with self.assertRaises(ValueError):
                desktop.handle(dict(op='execute',step=dict(op='launch')))
            launch.assert_not_called()
        with patch.object(desktop,'stop_event') as stopped:
            stopped.is_set.return_value=True
            with self.assertRaises(ValueError): desktop.check()

    def test_export(self):
        import project_bundle,builder,subprocess
        plan=builder.spec(dict(title='Example',fields=[dict(label='Name',kind='text',choices=''),
            dict(label='Hours',kind='number',choices='')]),[])
        html=builder.render(plan)
        with patch.object(project_bundle.subprocess,'run',side_effect=subprocess.TimeoutExpired('check',15)):
            with self.assertRaisesRegex(ValueError,'未打包'):
                project_bundle.bundle(html,plan)


class Visual(unittest.TestCase):
    def test_cancel(self):
        import socket
        a,b=socket.socketpair()
        with a,b,patch.object(server,'_generate') as gen:
            b.close()
            with self.assertRaises(ConnectionAbortedError):
                server.scene_text(dict(model='local'),a)
            gen.assert_not_called()
    def test_regions(self):
        import vision
        for title in ('VS Code Error','Excel RM','360 CSS','PDF','name: private'):
            row=dict(text=title,box=[2,4,99,24])
            self.assertEqual(list(vision.visible([row,row,dict(row,box=[0,0,201,4]),dict(row,text=' ')],200,80)),[row])
