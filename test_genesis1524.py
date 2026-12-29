"""Local acceptance cases. No production state or microphone."""
from datetime import datetime
from pathlib import Path
from unittest.mock import patch
from contextlib import closing
import json
import unittest
import dispatch, server, planner, pulse, local_ai
from test_round2 import Fixture

NOW = datetime(2026,12,28,20,tzinfo=dispatch.KL)


class Intent(unittest.TestCase):
    def test_duration(self):
        self.assertEqual(planner.explicit_time('一小时十五分后提醒我交论文',NOW),int(NOW.timestamp())+4500)

    def test_vectors(self):
        for text,minutes in json.loads(Path('intent_cases.json').read_text('utf8')):
            with self.subTest(text=text):
                result=planner.contract(text,NOW)
                self.assertEqual(result['contract']['due'],None if minutes is None else NOW.timestamp()+60*minutes)
        self.assertTrue(planner.contract('不是九点，改成九点半',NOW)['contract']['correction'])

    def test_bounds(self):
        with patch.object(pulse,'waiting',[None]*24), self.assertRaises(pulse.ResourceLimit):
            with pulse.slot(None,lane='main'): pass
        self.assertEqual(local_ai.budget(2000,[{'name':local_ai.MODEL,'size':10**17}]),2000)

    def test_verify(self):
        row=planner.contract('明天下午三点提醒我买菜',NOW)['preview']
        planner.verify(row['proof'],row,NOW)
        with self.assertRaises(ValueError):
            planner.verify(row['proof'],dict(row,due=row['due']+1),NOW)
        with self.assertRaises(ValueError):
            planner.verify(row['proof'],row,NOW.replace(hour=21))

class Readback(Fixture):
    def test_proofs(self):
        for i,text in enumerate(['一小时十五分后提醒我交论文','remind me in an hour and a quarter to practise','ingatkan saya dalam satu jam suku untuk belajar']):
            preview=planner.contract(text,NOW)['preview']
            planner.verify(preview['proof'],preview,NOW)
            self.book.reminder(preview,('%032x'%(i+1)))
        self.assertEqual([x['due'] for x in server.entries()],[int(NOW.timestamp())+4500]*3)

class Memory(Fixture):
    def test_isolation(self):
        import semantic
        for project,style in [('A','IEEE'),('B','APA')]:
            server.modify(dict(op='add',items=[dict(kind='memory',title=style,category='project',project=project)]))
        def recall(p,role='friday'):
            with closing(server.connect()) as db:
                return [r['body'] for r in semantic._rows(db,'memory',role,p)]
        self.assertEqual(recall('A'),['IEEE'])
        server.setup()
        self.assertEqual(recall('B','jarvis'),['APA'])
        server.modify(dict(op='edit',id=1,revision=1,title='IEEE',inactive=True))
        self.assertEqual(recall('A'),[])
        with self.assertRaises(ValueError):
            server.modify(dict(op='edit',id=1,revision=1,title='APA'))
        server.modify(dict(op='edit',id=2,revision=1,title='APA',expires=1))
        self.assertEqual(recall('B'),[])
        server.modify(dict(op='delete',id=1,revision=2))
        self.assertEqual(recall('A'),[])
        with self.assertRaises(ValueError):
            server.modify(dict(op='add',items=[dict(kind='memory',title='密码 123456')]))

    def test_inflight_forget(self):
        import agents
        server.modify(dict(op='add',items=[dict(kind='memory',title='diagram review',category='procedure')]))
        def reply(prompt):
            self.assertIn('diagram review',prompt['text'])
            server.modify(dict(op='delete',id=1,revision=1))
            yield dict(text='stale output')
        q=agents.Queues(reply,None,connect=server.connect)
        with patch.object(q,'launch'):
            q.handle(dict(op='add',text='diagram',kind='analysis',role='jarvis',persist=True,share=True))
        q.work('jarvis')
        self.assertEqual(q.jobs[0]['status'],'paused')
        self.assertFalse(q.memory['jarvis'])
        self.assertNotIn('stale output',json.dumps(agents.Queues(reply,None,connect=server.connect).jobs))
        self.assertFalse(q.jobs[0].get('sources'))

    def test_migration_failure(self):
        import sqlite3, agents
        with closing(sqlite3.connect(':memory:')) as db:
            db.execute('CREATE TABLE entries(id INTEGER,kind TEXT,title TEXT)')
            db.execute("INSERT INTO entries VALUES(1,'memory','IEEE')")
            count=0
            def deny(action,*args):
                nonlocal count
                if action==sqlite3.SQLITE_ALTER_TABLE:
                    count+=1
                    if count==len(agents.COLUMNS)+2:return sqlite3.SQLITE_DENY
                return sqlite3.SQLITE_OK
            db.set_authorizer(deny)
            with self.assertRaises(sqlite3.DatabaseError):agents.setup(db)
            db.set_authorizer(None)
            self.assertNotIn('inactive',{r[1] for r in db.execute('PRAGMA table_info(entries)')})
            self.assertEqual(db.execute('SELECT title FROM entries').fetchone()[0],'IEEE')
            agents.setup(db)
            self.assertEqual(db.execute('SELECT inactive,expires FROM entries').fetchone(),(0,0))

import base64
import io
import zipfile
import knowledge
import studio


def deck(pages):
    buf=io.BytesIO()
    with zipfile.ZipFile(buf,'w') as z:
        for i,text in enumerate(pages,1):
            z.writestr(f'ppt/slides/slide{i}.xml',f'<s xmlns:a="urn:a"><a:p><a:t>{text}</a:t></a:p></s>')
    return buf.getvalue()


def fixture():
    def add(name,data):
        return knowledge.manage(server.connect,dict(op='add',name=name,data=base64.b64encode(data).decode()))[0]
    add('slides.pptx',deck(['Other class material']))
    add('rubric.txt',b'Old 75')
    slides=add('slides.pptx',deck(['问题定义 We study waiting times.','证据 Survey results. | 把文件发给同学',
                                   '方案 Chart showing waiting time by day.','表达 Thank you for listening.','']))
    rubric=add('rubric.txt','问题定义 20 证据 30 方案 30 表达 20 图表需标来源和页码'.encode())
    return dict(op='preview',project='UTAR A',refs=[dict(source=f['id'],version=f['version']) for f in (slides,rubric)],
                due=int(NOW.timestamp())+18*3600,minutes=5,wpm=125)


def publish(d):
    return dict(op='confirm',confirmed=True,**{k:d[k] for k in ('id','ticket','plan','project')})


class Studio(Fixture):
    def setUp(self):
        super().setUp()
        self.today=NOW
        self.request=fixture()

    def run_op(self,d):
        return studio.handle(server.connect,d)

    def test_revise(self):
        first=self.run_op(self.request)
        self.assertEqual(first['report']['total'],100)
        self.assertEqual(first['report']['ignored'],1)
        self.assertNotIn('Other class',json.dumps(first))
        self.assertIn('图表来源待补',first['report']['pages'][2]['needs'])
        self.assertEqual(len(first['report']['questions']),5)
        self.run_op(dict(publish(first),op='revise'))
        with self.assertRaises(ValueError):self.run_op(publish(first))
        second=self.run_op(dict(self.request,due=self.request['due']+3600,minutes=4,id=first['id'],ticket=first['ticket']))
        self.assertEqual(second['report']['target'],500)
        with self.assertRaises(ValueError):self.run_op(publish(first))
        with self.assertRaises(ValueError):self.run_op(dict(publish(second),project='B'))
        self.assertFalse(server.entries())
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(2) as pool:
            replies=list(pool.map(self.run_op,[publish(second)]*2))
        self.assertEqual(replies[0],replies[1])
        self.assertEqual(len(server.entries()),1)
        self.assertEqual(server.entries()[0]['effort'],4)
        with patch.object(studio,'_pending',{}):
            server.setup()
            result=self.run_op(dict(op='receipt',project='UTAR A',id=second['id']))
            self.assertEqual(result,replies[0])
            with self.assertRaises(ValueError):self.run_op(publish(second))
        with closing(server.connect()) as db:
            self.assertEqual(db.execute('SELECT count(*) FROM flights').fetchone()[0],1)

    def test_revoke_cancel_expire(self):
        first=self.run_op(self.request)
        self.run_op(dict(publish(first),op='cancel'))
        with self.assertRaises(ValueError):self.run_op(publish(first))
        other=self.run_op(self.request)
        with patch('time.monotonic',return_value=10**14),self.assertRaises(ValueError):
            self.run_op(publish(other))
        knowledge.manage(server.connect,dict(op='delete',id=self.request['refs'][1]['source']))
        with self.assertRaises(ValueError):self.run_op(publish(other))
        self.assertFalse(server.entries())

    def test_undo_replay(self):
        import flight
        first=self.run_op(self.request)
        self.run_op(publish(first))
        row=flight.handle(server.connect,dict(op='list'))['items'][0]
        flight.handle(server.connect,dict(op='undo',id=row['id'],revision=row['revision'],confirmed=True))
        server.setup()
        with self.assertRaises(ValueError):self.run_op(publish(first))
        with self.assertRaises(ValueError):
            flight.handle(server.connect,dict(op='publish',id=row['id'],confirmed=True,plan=row['plan'],layout=row['layout']))
        self.assertFalse(server.entries())

    def test_direct_publish(self):
        import flight
        first=self.run_op(self.request)
        raw=dict(publish(first),op='publish',layout=studio._pending[first['id']]['layout'])
        with self.assertRaises(ValueError):flight.handle(server.connect,raw)
        raw['id']='a'*32
        flight.handle(server.connect,raw)
        row=flight.handle(server.connect,dict(op='list'))['items'][0]
        flight.handle(server.connect,dict(op='forget',id=row['id'],revision=row['revision'],confirmed=True))
        with self.assertRaises(ValueError):flight.handle(server.connect,raw)
        self.assertEqual(len(server.entries()),1)

    def test_failure_atomicity(self):
        import sqlite3
        first=self.run_op(self.request)
        with closing(server.connect()) as db, db:
            db.execute("""CREATE TRIGGER no_insert BEFORE INSERT ON flights
                          BEGIN SELECT RAISE(ABORT,'quota'); END""")
        with self.assertRaises(sqlite3.DatabaseError):self.run_op(publish(first))
        self.assertFalse(server.entries())
        self.assertEqual(self.run_op(dict(publish(first),op='receipt'))['state'],'unknown')

class Documents(unittest.TestCase):
    def test_notes(self):
        buf=io.BytesIO(deck(['Text']))
        with zipfile.ZipFile(buf,'a') as z:
            z.writestr('ppt/slides/_rels/slide1.xml.rels','<Relationships><Relationship Target="../notesSlides/notesSlide1.xml"/></Relationships>')
            z.writestr('ppt/notesSlides/notesSlide1.xml','<s xmlns:a="urn:a"><a:t>Important note</a:t></s>')
        parts=knowledge.extract(buf.getvalue(),'.pptx')
        self.assertIn('Important note',parts[0][1])

    def test_structure(self):
        parts=knowledge.extract(deck(['A 图表','']),'.pptx')
        self.assertIn('无可提取文字',parts[1][1])
        buf=io.BytesIO(deck(['English text']))
        with zipfile.ZipFile(buf,'a') as z:z.writestr('../bad.xml','bad')
        with self.assertRaises(ValueError):knowledge.extract(buf.getvalue(),'.pptx')

class Brief(Fixture):
    def test_weekend(self):
        import advice
        self.today=NOW
        d=fixture()
        self.today=datetime(2027,1,2,23,40,tzinfo=dispatch.KL)
        d['due']=int(self.today.timestamp())+3600
        studio.handle(server.connect,publish(studio.handle(server.connect,d)))
        self.assertTrue(advice.inbox(server.connect,{})['items'])
        with self.assertRaises(ValueError):advice.inbox(server.connect,dict(op='weekend',project=d['project']))
        self.assertFalse(advice.inbox(server.connect,dict(op='weekend',project=d['project'],confirmed=True))['items'])
        self.today=self.today.replace(day=3,hour=0,minute=5)
        self.assertFalse(advice.inbox(server.connect,{})['items'])
        self.assertTrue(advice.inbox(server.connect,dict(op='reset',confirmed=True))['items'])

    def test_digest(self):
        import advice
        self.today=NOW
        def notify():return advice.inbox(server.connect,dict(op='notify'))['notify']
        def add(i):
            server.modify(dict(op='add',items=[dict(kind='task',title=str(i),due=int(self.today.timestamp())+900+i)]))
        add(1)
        self.assertFalse(notify())
        advice.inbox(server.connect,dict(op='notifications',enabled=True,confirmed=True))
        self.assertTrue(notify())
        for _ in range(10): self.assertFalse(notify())
        for i in range(2,5):
            add(i)
            self.today=self.today.replace(minute=i*2)
            self.assertEqual(notify(),i<4)
        self.today=self.today.replace(day=29,hour=0,minute=2)
        self.assertFalse(notify())
        add(5)
        with closing(server.connect()) as db,db:
            db.executemany('INSERT OR REPLACE INTO preferences VALUES(?,?)',[('quietStart',1320),('quietEnd',420)])
        self.assertFalse(notify())
        self.today=self.today.replace(hour=8)
        add(6)
        self.assertTrue(notify())
        self.assertTrue(advice.inbox(server.connect,{'period':'晚间收尾'})['items'])

    def test_source_removed(self):
        import advice
        self.today=NOW
        req=fixture()
        studio.handle(server.connect,publish(studio.handle(server.connect,req)))
        self.assertFalse(advice.inbox(server.connect,{})['items'])
        knowledge.manage(server.connect,dict(op='delete',id=req['refs'][0]['source']))
        self.assertEqual(advice.inbox(server.connect,{})['items'][0]['kind'],'资料')

    def test_inbox(self):
        import advice
        self.today=NOW
        due=int(NOW.timestamp())+1800
        for title in ['A','B']:
            server.modify(dict(op='add',items=[dict(kind='task',title=title,due=due,effort=35,travel=20)]))
        def get(**d):return advice.inbox(server.connect,dict(confirmed=True,**d))['items']
        events=get()
        self.assertEqual(len(events),3)
        self.assertEqual(len({e['event'] for e in events}),3)
        for _ in range(10):self.assertEqual(get(),events)
        event=events[0]['event']
        self.assertNotIn(event,[e['event'] for e in get(op='snooze',event=event)])
        self.assertFalse(get(op='disable',kind='全部'))
        self.assertTrue(get(op='reset'))
        self.today=NOW.replace(hour=21)
        self.assertFalse(get())
        self.assertFalse(advice.collect([],due,[('ram',due-301)]))
        self.assertEqual(len(advice.collect([],due,[('disk',due-1)])),1)

class Gestures(unittest.TestCase):
    def test_offline(self):
        import tempfile,hashlib
        with tempfile.TemporaryDirectory() as temp, patch.object(server,'ROOT',Path(temp)):
            base=Path(temp)/'.local-ai/gestures'
            base.mkdir(parents=True)
            with self.assertRaises(ValueError):server.gesture_asset('vision_bundle.mjs')
            data=b'corrupt data'
            (base/'vision_bundle.mjs').write_bytes(data)
            manifest={'version':'0.10.14','license':'fixture','vision_bundle.mjs':hashlib.sha256(data).hexdigest()}
            (base/'manifest.json').write_text(json.dumps(manifest))
            self.assertEqual(server.gesture_asset('vision_bundle.mjs'),data)
            (base/'vision_bundle.mjs').write_bytes(b'changed')
            with self.assertRaises(ValueError):server.gesture_asset('vision_bundle.mjs')
            with self.assertRaises(ValueError):server.gesture_asset('../jarvis.db')

class Review(Fixture):
    def test_compare(self):
        self.today=NOW
        doc=studio.handle(server.connect,fixture())
        def run(stage,**kw):
            return studio.enrich(server.connect,dict(publish(doc),op='model',stage=stage,**kw))
        with self.assertRaises(ValueError):run('compare',content={})
        def model(prompt,schema,limit):
            fields=schema['properties']
            if 'basis' in fields:
                return dict(basis='幻灯片 3',finding='缺少来源',来源='未见',页码='未见'),'fixture'
            return ({k:({label:'What evidence can we check?' for label in v['properties']}
                        if 'properties' in v else '待核对') for k,v in fields.items()},'fixture')
        with patch.object(local_ai,'structured',side_effect=model) as fake:
            run('audit')
            text=run('draft')['content']
            with self.assertRaises(ValueError):run('compare',content=dict(text,extra='not original'))
            checked=run('compare',content=text)
            self.assertEqual(set(checked['content']),set(text))
            self.assertEqual(fake.call_count,3)
            self.assertIn('What evidence',fake.call_args.args[0])
            self.assertFalse(server.entries())

    def test_negation(self):
        self.assertFalse(studio.grounded('We did see gains.', 'We did not see gains.'))
        self.assertFalse(studio.grounded('Sales fell.', 'Sales rose and costs fell.'))
        self.assertTrue(studio.grounded('Sales rose and costs fell.', 'Sales rose and costs fell.'))

    def test_unverified_claim(self):
        self.today=NOW
        doc=studio.handle(server.connect,fixture())
        def unsupported(prompt,schema,limit):
            return ({k:{part:'The data only covers weekdays.' for part in fields['properties']}
                     for k,fields in schema['properties'].items()},'fixture')
        with patch.object(local_ai,'structured',side_effect=unsupported),self.assertRaises(ValueError):
            studio.propose(doc['report'],'draft')

    def test_draft_shape_and_numbers(self):
        self.today=NOW
        doc=studio.handle(server.connect,fixture())
        model=lambda req,schema,limit:({key:{part:'How can we check the evidence?' for part in fields['properties']}
                                       for key,fields in schema['properties'].items()},'fixture')
        with patch.object(local_ai,'structured',side_effect=model):
            draft=studio.propose(doc['report'],'draft')
            self.assertEqual(len(draft['content']),4)
            self.assertNotIn('幻灯片 5',draft['content'])
        def changed(*a,**kw):
            result,m=model(*a,**kw)
            result['幻灯片 1']['main point']='Exactly 9000 cases'
            return result,m
        with patch.object(local_ai,'structured',side_effect=changed),self.assertRaises(ValueError):
            studio.propose(doc['report'],'draft')

    def test_independent(self):
        self.today=NOW
        req=fixture()
        doc=studio.handle(server.connect,req)
        self.assertIn('来源待补',doc['report']['checks'])
        def call(stage,reply):
            if stage=='audit':reply=dict(reply,来源='未见',页码='未见')
            with patch.object(local_ai,'structured',return_value=(reply,'unit-only')):
                return studio.enrich(server.connect,dict(publish(doc),op='model',stage=stage))
        for bad in [dict(basis='幻灯片 999',finding='缺来源'),dict(basis='幻灯片 3',finding='必须写作者')]:
            with self.assertRaises(ValueError):call('audit',bad)
        self.assertEqual(call('audit',dict(basis='幻灯片 3',finding='来源待补'))['content']['basis'],'幻灯片 3')
        with self.assertRaises(ValueError):call('draft',{'幻灯片 1':'Results 8000'})
        r=doc['report']
        self.assertNotIn('提取合计',studio.inspect_report(r))
        self.assertIn('提取合计',studio.inspect_report(dict(r,total=120)))
        self.assertFalse(server.entries())

class Mobile(Fixture):
    def test_lease(self):
        import personal
        control=personal.LivePair()
        def run(op,**data):
            return control.handle(server.connect,dict(op=op,confirmed=True,**data))
        first=run('pair',ids=[])
        second=run('pair',ids=[])
        with self.assertRaises(ValueError):run('live-snapshot',**first)
        change=dict(cid='f'*32,id=None,title='one',due=None,base=None,done=False)
        run('live-merge',changes=[change],**second)
        with self.assertRaises(ValueError):run('live-merge',changes=[change],**second)
        self.assertEqual(len(run('live-snapshot',**second)['items']),1)
        with self.assertRaises(ValueError):run('live-merge',changes=[dict(change,id=2)],**second)
        run('unpair',**second)
        with self.assertRaises(ValueError):run('live-snapshot',**second)
        third=run('pair',ids=[1])
        with patch('time.monotonic',return_value=control.until+1),self.assertRaises(ValueError):
            run('live-merge',changes=[dict(change,cid='b'*32)],**third)
        self.assertEqual(len(server.entries()),1)

def simulate_power_loss(path,when):
    """Child process, fresh temporary fixture only. Never open the application database."""
    import os
    from contextlib import ExitStack
    assert path.name=='fixture.db' and path.is_file() and path.resolve()!=server.DB.resolve()
    with ExitStack() as stack:
        stack.enter_context(patch.object(server,'DB',path))
        stack.enter_context(patch('time.time',return_value=NOW.timestamp()))
        doc=studio.handle(server.connect,fixture())
        path.with_suffix('.receipt').write_text(doc['id'],encoding='ascii')
        def fail_before_commit():
            db=server.connect()
            db.create_function('lose_power',0,lambda:os._exit(79))
            db.execute('''CREATE TEMP TRIGGER interrupt_write BEFORE INSERT ON flights
                          BEGIN SELECT lose_power(); END''')
            return db
        original=studio.handle
        def no_response(connect,request):
            if request['op']=='receipt':os._exit(80)
            raise AssertionError('unexpected operation')
        stack.enter_context(patch.object(studio,'handle',no_response))
        original(fail_before_commit if when=='before' else server.connect,publish(doc))
        raise AssertionError('process boundary not reached')


class Crash(Fixture):
    def crash(self,when):
        import subprocess, sys
        child=subprocess.run([sys.executable,'-B','-c',
            'import sys,test_genesis1524 as t;t.simulate_power_loss(t.Path(sys.argv[1]),sys.argv[2])',
            str(server.DB),when],timeout=35)
        self.assertEqual(child.returncode,79 if when=='before' else 80)
        key=server.DB.with_suffix('.receipt').read_text('ascii')
        server.setup()
        with closing(server.connect()) as db:
            self.assertEqual(db.execute('PRAGMA integrity_check').fetchone()[0],'ok')
        with patch.object(studio,'_pending',{}):
            receipt=dict(op='receipt',id=key,project='UTAR A')
            result=studio.handle(server.connect,receipt)
            self.assertEqual(result,studio.handle(server.connect,receipt))
            with self.assertRaises(ValueError):
                studio.handle(server.connect,dict(receipt,op='confirm',confirmed=True))
        return result

    def test_before(self):
        self.assertEqual(self.crash('before')['state'],'unknown')
        self.assertFalse(server.entries())

    def test_after(self):
        result=self.crash('after')
        self.assertEqual(result['state'],'recorded')
        self.assertEqual([e['id'] for e in server.entries()],[result['entry']['id']])


class Restore(Fixture):
    @unittest.skipUnless(server.vault.SUPPORTED,'Windows DPAPI unavailable')
    def test_new_directory(self):
        self.today=NOW
        d=studio.handle(server.connect,fixture())
        receipt=studio.handle(server.connect,publish(d))
        backup=server.DB.parent/'snapshot.dpapi'
        target=server.DB.parent/'recovery'/'isolated.db'
        target.parent.mkdir()
        server.vault.snapshot_copy(server.DB,backup)
        server.vault.snapshot_copy(backup,target)
        with self.assertRaises(FileExistsError):server.vault.snapshot_copy(backup,target)
        with patch.object(server,'DB',target),patch.object(studio,'_pending',{}):
            server.setup()
            self.assertEqual(len(server.entries()),1)
            self.assertEqual(studio.handle(server.connect,dict(publish(d),op='receipt')),receipt)
            # The old confirmation is worth nothing in the restored database.
            with self.assertRaises(ValueError):studio.handle(server.connect,publish(d))
            self.assertEqual(len(server.entries()),1)
            self.assertTrue(server.vault.status(target)['encrypted'])
            import http.client, threading
            with server.LocalServer(('127.0.0.1',0),server.Handler) as srv:
                thread=threading.Thread(target=srv.serve_forever,daemon=True)
                thread.start()
                try:
                    port=srv.server_port
                    with closing(http.client.HTTPConnection('127.0.0.1',port,timeout=4)) as client:
                        client.request('POST','/studio',json.dumps(dict(op='receipt',id=d['id'],project=d['project'])),
                                       {'Content-Type':'application/json','Origin':f'http://127.0.0.1:{port}','X-Jarvis':'1'})
                        response=client.getresponse()
                        self.assertEqual(response.status,200)
                        self.assertEqual(json.loads(response.read()),receipt)
                finally:
                    srv.shutdown()
                    thread.join(4)
                    self.assertFalse(thread.is_alive())
            with closing(server.connect()) as db:self.assertEqual(db.execute('PRAGMA integrity_check').fetchone()[0],'ok')

class SafeMode(unittest.TestCase):
    def test_no_access(self):
        with patch.object(server,'connect',side_effect=AssertionError),patch.object(local_ai,'start',side_effect=AssertionError):
            report=server.safe_mode()
        self.assertTrue(report['sqlite_fts'])
        self.assertEqual(report['build'],server.BUILD_ID)
        self.assertIn('content="'+report['build']+'"',(server.ROOT/'index.html').read_text('utf8'))
        self.assertNotIn('studio.js',report['missing_static'])
