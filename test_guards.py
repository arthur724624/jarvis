"""Limits and refusals: data, time or files that are not what was confirmed. Nothing outside the temporary folder is used."""
from contextlib import closing
from datetime import datetime,timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock,patch
import io
import json
import sqlite3
import tempfile
import threading
import time
import unittest

import companion
import dispatch
import flight
import knowledge
import learning
import local_ai as ai
import personal
import planner
import pulse
import semantic
import server
import vault
from test_round2 import Fixture,ts


class Folder(unittest.TestCase):
    def setUp(self):
        self.folder=Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.db=self.folder/'a.db'

    def plain(self,path=None,*sql):
        with closing(sqlite3.connect(path or self.db)) as db,db:
            db.execute('CREATE TABLE entries(id INTEGER PRIMARY KEY,kind TEXT,title TEXT)')
            db.execute("INSERT INTO entries(kind,title) VALUES('memory','a'),('task','b')")
            for line in sql:
                db.execute(line)
        return path or self.db

    def rows(self,path,sql):
        with closing(vault.connect(path)) as db:
            return [tuple(r) for r in db.execute(sql)]


class Encryption(Folder):
    def test_a_database_is_encrypted_once_and_keeps_a_copy(self):
        self.plain()
        before=self.db.read_bytes()
        self.assertTrue(vault.migrate(self.db)['encrypted'])
        self.assertNotIn(b'SQLite format 3',self.db.read_bytes())
        self.assertEqual(vault._dpapi(Path(str(self.db)+'.pre-encryption.dpapi').read_bytes()[len(vault.HEADER):],False),before)
        stamp=self.db.read_bytes()
        self.assertTrue(vault.migrate(self.db)['encrypted'])
        self.assertEqual((self.db.read_bytes(),self.rows(self.db,'SELECT title FROM entries')),(stamp,[('a',),('b',)]))

    def test_an_unsafe_state_is_left_as_it_is(self):
        self.plain()
        original=self.db.read_bytes()
        log=Path(str(self.db)+'-wal')
        log.write_bytes(b'x')
        with self.assertRaisesRegex(ValueError,'日志'):
            vault.migrate(self.db)
        with self.assertRaisesRegex(ValueError,'日志'):
            vault.snapshot_copy(self.db,self.folder/'copy.db')
        log.unlink()
        # An older recovery copy of other data is never replaced.
        old=Path(str(self.db)+'.pre-encryption.dpapi')
        old.write_bytes(vault.HEADER+vault._dpapi(b'other',True))
        kept=old.read_bytes()
        with self.assertRaisesRegex(ValueError,'已有备份'):
            vault.migrate(self.db)
        self.assertEqual((self.db.read_bytes(),old.read_bytes()),(original,kept))
        broken=self.folder/'broken.db'
        broken.write_bytes(original[:100]+b'\xff'*(len(original)-100))
        with self.assertRaises((ValueError,sqlite3.DatabaseError)):
            vault.migrate(broken)
        for path,data in ((self.folder/'text.db',b'hello world, not a database'),(self.folder/'none.db',None)):
            if data:
                path.write_bytes(data)
            with self.assertRaises(ValueError):
                vault.migrate(path)
        with patch.object(vault,'SUPPORTED',False),self.assertRaisesRegex(ValueError,'需要'):
            vault.migrate(self.db)

    def test_a_database_with_a_damaged_index_is_neither_replaced_nor_copied(self):
        with closing(sqlite3.connect(self.db)) as db,db:
            db.execute('CREATE TABLE notes(text)')
            db.execute('CREATE INDEX byText ON notes(text)')
            db.execute("INSERT INTO notes VALUES('important note')")
        raw=self.db.read_bytes()
        place=raw.rindex(b'important note')
        damaged=raw[:place]+b'Important'+raw[place+9:]
        self.db.write_bytes(damaged)
        for act,reason in ((lambda:vault.migrate(self.db),'完整性检查失败'),(lambda:vault.snapshot_copy(self.db,self.folder/'copy.db'),'校验失败')):
            with self.assertRaisesRegex(ValueError,reason):
                act()
        self.assertEqual(self.db.read_bytes(),damaged)
        self.assertEqual([p.name for p in self.folder.iterdir() if 'dpapi' in p.name or p.name=='copy.db'],[])

    def test_damaged_protected_data_releases_the_lock(self):
        bad=self.folder/'bad.db'
        bad.write_bytes(vault.HEADER+b'not protected data')
        done=[]
        def again():
            with closing(vault.connect(self.folder/'new.db')) as db,db:
                db.execute('CREATE TABLE a(b)')
            done.append(1)
        try:
            vault.connect(bad)
        except ValueError as error:
            # While the error is still being handled, others can work.
            self.assertIn('无法处理加密数据',str(error))
            worker=threading.Thread(target=again,daemon=True)
            worker.start()
            worker.join(3)
        self.assertEqual(done,[1])
        with patch.object(vault,'SUPPORTED',False),self.assertRaisesRegex(ValueError,'需要 Windows'):
            vault._dpapi(b'x',True)

    def test_a_copy_never_replaces_a_file(self):
        self.plain()
        target=self.folder/'copy.db'
        vault.snapshot_copy(self.db,target)
        self.assertEqual(self.rows(target,'SELECT count(*) FROM entries'),[(2,)])
        before=target.read_bytes()
        with self.assertRaises(OSError):
            vault.snapshot_copy(self.db,target)
        self.assertEqual(target.read_bytes(),before)
        text=self.folder/'text.db'
        text.write_bytes(b'hello world, not a database')
        for source in (text,self.folder/'none.db'):
            with self.assertRaises(ValueError):
                vault.snapshot_copy(source,self.folder/'other.db')
        self.assertFalse((self.folder/'other.db').exists())

    def test_restored_notes_wait_for_a_review(self):
        shared=dict(status='running',share=True,result='r',checks=dict(a=1),sources=[1],lesson='x',memoryVersion='v',text='t')
        own=dict(status='done',share=False,result='r')
        self.plain(None,'CREATE TABLE vectors(kind TEXT,item INTEGER)',"INSERT INTO vectors VALUES('memory',1),('passage',2)",'CREATE TABLE agent_jobs(id TEXT,payload TEXT)',
                   *(f"INSERT INTO agent_jobs VALUES('{k}','{json.dumps(v)}')" for k,v in (('s',shared),('o',own))))
        target=self.folder/'copy.db'
        vault.snapshot_copy(self.db,target,restore_review=True)
        self.assertEqual(self.rows(target,'SELECT title,inactive FROM entries'),[('a',1),('b',0)])
        self.assertEqual(self.rows(target,'SELECT kind FROM vectors'),[('passage',)])
        jobs={k:json.loads(v) for k,v in self.rows(target,'SELECT id,payload FROM agent_jobs')}
        self.assertEqual(jobs['o'],own)
        self.assertEqual(jobs['s'],dict(status='paused',share=True,result='',phase='',checks={},missing=[],pause=False,text='t'))
        with closing(sqlite3.connect(self.folder/'empty.db')) as db,db:
            db.execute('CREATE TABLE other(a)')
        with self.assertRaisesRegex(ValueError,'缺少任务表'):
            vault.snapshot_copy(self.folder/'empty.db',self.folder/'other.db',restore_review=True)


class Permission(Fixture):
    ORDER=dict(name='calculator',confirmed=True)

    def setUp(self):
        super().setUp()
        self.permits=dispatch.Permits()

    def run_it(self,data=None,fn=None):
        data=data or self.ORDER
        ticket=self.permits.issue('action',data)
        return dispatch.execute(server.connect,self.permits,'action',dict(data,ticket=ticket),fn or (lambda d:dict(text='ok')))

    def states(self):
        with closing(server.connect()) as db:
            return [r[0] for r in db.execute('SELECT state FROM operations_v1 ORDER BY rowid')]

    def test_a_ticket_ends_with_its_time(self):
        ran=[]
        real=time.monotonic
        # The time is over while the first record is written.
        late=iter([real(),real(),real()])
        with patch.object(dispatch.time,'monotonic',side_effect=lambda:next(late,real()+61)),self.assertRaisesRegex(ValueError,'过期'):
            self.run_it(fn=ran.append)
        self.assertEqual(ran,[])
        self.assertNotIn('unknown',self.states())

    def test_a_stopped_task_runs_no_further_step(self):
        task='a'*32
        self.assertEqual(self.run_it(dict(self.ORDER,task=task,position=0)),dict(text='ok'))
        with closing(server.connect()) as db,db:
            db.execute('INSERT INTO stopped_v1 VALUES(?,1)',(dispatch.task_key(task),))
        with self.assertRaisesRegex(ValueError,'已停止'):
            self.run_it(dict(self.ORDER,task=task,position=1))
        self.assertEqual(self.states(),['sent'])
        for task,position in (('x',0),(task,-1),(task,'1'),(task,200)):
            with self.assertRaises(ValueError):
                self.run_it(dict(self.ORDER,task=task,position=position))

    def test_a_task_that_is_stopped_between_record_and_action(self):
        task='b'*32
        real=dispatch.link
        def link(db,name,position,key):
            real(db,name,position,key)
            db.execute('INSERT INTO stopped_v1 VALUES(?,1)',(dispatch.task_key(name),))
        with patch.object(dispatch,'link',link),self.assertRaisesRegex(ValueError,'已停止'):
            self.run_it(dict(self.ORDER,task=task,position=0),fn=lambda d:self.fail('ran'))
        self.assertEqual(self.states(),['cancelled'])

    def test_requests_are_limited(self):
        for payload in (dict(name='calculator'),dict(self.ORDER,ticket='x'),dict(confirmed=True),5):
            with self.assertRaises(ValueError):
                self.permits.issue('action',payload)
        with self.assertRaisesRegex(ValueError,'过长'):
            self.permits.issue('action',dict(self.ORDER,name='x'*64001))
        for _ in range(64):
            self.permits.issue('action',self.ORDER)
        with self.assertRaisesRegex(ValueError,'过多'):
            self.permits.issue('action',self.ORDER)
        with self.assertRaises(ValueError):
            dispatch.unresolved(server.connect,'action',5)

    def test_an_action_that_is_still_running_cannot_be_reviewed(self):
        started,go=threading.Event(),threading.Event()
        def slow(data):
            started.set()
            go.wait(5)
            return dict(text='ok')
        worker=threading.Thread(target=self.run_it,kwargs=dict(fn=slow),daemon=True)
        worker.start()
        self.assertTrue(started.wait(5))
        key=dispatch.unresolved(server.connect,'action',self.ORDER)
        try:
            with self.assertRaisesRegex(ValueError,'仍在执行'):
                dispatch.unresolved(server.connect,'action',self.ORDER,key)
            self.assertEqual(dispatch.review(server.connect,{})['items'],[])
        finally:
            go.set()
            worker.join(5)
        self.assertEqual(self.states(),['sent'])

    def test_a_reminder_with_wrong_values_is_not_written(self):
        good=dict(title='喝水',due=int(self.today.timestamp())+600)
        key='c'*32
        for item,operation in ((dict(good,title=''),key),(dict(good,due='x'),key),(good,'short'),(dict(good,progress=101),key),(dict(good,effort=-1),key),(dict(good,repeat='yearly'),key),
                               (dict(good,due=5),key)):
            with self.subTest(item=item),self.assertRaises(ValueError):
                self.book.reminder(item,operation)
        with self.assertRaisesRegex(ValueError,'已过'):
            self.book.reminder(good,key,expiry=time.monotonic()-1)
        self.assertEqual((server.entries(),self.states()),([],[]))
        self.book.reminder(good,key)
        self.book.reminder(good,key)
        with self.assertRaisesRegex(ValueError,'不同提醒'):
            self.book.reminder(dict(good,title='其他'),key)
        with self.assertRaisesRegex(ValueError,'安排不同'):
            self.book.reminder(dict(good,effort=5),'d'*32)
        self.assertEqual(len(server.entries()),1)

    def test_a_deadline_must_be_clear(self):
        text='明天{}前交报告，还要做{}，帮我安排并提醒'
        self.assertTrue(self.book.preview(text.format('下午三点','45分钟'))['id'])
        for when,length in (('三点','45分钟'),('中午三点','45分钟'),('上午十二点','45分钟'),('下午三点','十三小时'),('下午三点','十秒'),('百百点','45分钟')):
            with self.subTest(when=when,length=length),self.assertRaisesRegex(ValueError,'请明确'):
                self.book.preview(text.format(when,length))

    def test_a_late_or_changed_deadline_is_not_saved(self):
        plan='明天下午三点前交报告，还要做45分钟，帮我安排并提醒'
        got=self.book.preview(plan)
        with patch.object(dispatch.time,'monotonic',return_value=time.monotonic()+61),self.assertRaisesRegex(ValueError,'过期'):
            self.book.approve(got['id'])
        got=self.book.preview(plan)
        real=self.book.verify
        def changed(*args):
            with closing(server.connect()) as db,db:
                db.execute("UPDATE entries SET title='别的'")
            return real(*args)
        with patch.object(self.book,'verify',changed),self.assertRaisesRegex(ValueError,'结果未知'):
            self.book.approve(got['id'])
        # The earlier result is open, so the same plan is not written twice.
        with self.assertRaisesRegex(ValueError,'未核实'):
            self.book.approve(self.book.preview(plan)['id'])
        self.assertEqual((len(server.entries()),len(dispatch.review(server.connect,{})['items'])),(1,1))

    def test_a_reminder_that_reads_back_differently_stays_open(self):
        item=dict(title='喝水',due=int(self.today.timestamp())+600)
        self.book.reminder(item,'a'*32)
        with patch.object(self.book,'verify',side_effect=ValueError('结果未知')),self.assertRaisesRegex(ValueError,'结果未知'):
            self.book.reminder(dict(item,title='吃药'),'b'*32)
        with self.assertRaisesRegex(ValueError,'未核实'):
            self.book.reminder(dict(item,title='吃药'),'c'*32)
        self.assertEqual((len(server.entries()),self.states()),(2,['verified','unknown']))
        # A later edit by the user does not reopen a result that was verified.
        with closing(server.connect()) as db,db:
            db.execute("UPDATE entries SET title='多喝水' WHERE title='喝水'")
        with self.assertRaisesRegex(ValueError,'结果未知'):
            self.book.reminder(item,'a'*32)
        self.assertEqual(self.states(),['verified','unknown'])


class Plans(Fixture):
    def setUp(self):
        super().setUp()
        self.now=int(self.today.timestamp())
        self.plan=dict(goal='写报告',start=self.now+3600,deadline=self.now+36000,gap=5,
                       steps=[dict(title='提纲',minutes=30,check='有三点',after=[]),dict(title='正文',minutes=60,check='写完',after=[0])])

    def do(self,op,**fields):
        return flight.handle(server.connect,dict(dict(op=op,confirmed=True),**fields))

    def publish(self,key='a'*32,**change):
        plan=dict(self.plan,**change)
        return self.do('publish',id=key,plan=plan,layout=self.do('preview',plan=plan)['layout'])

    def view(self):
        return self.do('list')['items'][0]

    def test_a_plan_with_wrong_values_is_refused(self):
        step=self.plan['steps'][0]
        for change in (dict(steps=[]),dict(steps=[step]*9),dict(steps=[dict(step,after=5)]),dict(steps=[dict(step,after=[0])]),dict(start=self.plan['start']+1),
                       dict(deadline=self.plan['start']+90000),dict(goal=''),dict(gap=61)):
            with self.subTest(change=str(change)[:60]),self.assertRaises(ValueError):
                self.do('preview',plan=dict(self.plan,**change))
        for wrong in (5,None):
            with self.assertRaises(ValueError):
                self.do('preview',plan=wrong)

    def test_a_published_plan_is_changed_only_as_shown(self):
        layout=self.do('preview',plan=self.plan)['layout']
        for change in (dict(confirmed=False),dict(id='x'),dict(id='s'+'a'*31),dict(layout=dict(layout,finish=1))):
            with self.subTest(change=str(change)[:40]),self.assertRaises(ValueError):
                self.do('publish',**dict(dict(id='a'*32,plan=self.plan,layout=layout),**change))
        self.publish()
        self.publish()
        self.assertEqual(len(server.entries()),2)
        with self.assertRaisesRegex(ValueError,'已经发布'):
            self.publish(goal='别的目标')
        shown=self.view()
        for op,fields,reason in (('start',dict(index=1,title='正文',minutes=5),'前置步骤'),('start',dict(index=0,title='x',minutes=5),'已变化'),('note',dict(index=0,note='x'*2001),'2000'),
                                 ('other',{},'未知'),('pause',dict(revision=99),'刚被更新'),('pause',dict(id='b'*32),'找不到')):
            with self.subTest(op=op,fields=str(fields)[:30]),self.assertRaisesRegex(ValueError,reason):
                self.do(op,**dict(dict(id=shown['id'],revision=shown['revision']),**fields))
        self.assertEqual(self.view()['revision'],shown['revision'])

    def test_a_step_made_repeating_is_neither_ticked_off_nor_removed(self):
        self.publish()
        row=next(e for e in server.entries() if e['title']=='提纲')
        change=dict(op='edit',id=row['id'],title='提纲',due=row['due'])
        server.modify(dict(change,repeat='daily'))
        shown=self.view()
        step=dict(id=shown['id'],revision=shown['revision'],index=0,title='提纲')
        with self.assertRaisesRegex(ValueError,'重复'):
            self.do('finish',**step)
        with self.assertRaisesRegex(ValueError,'不能整批撤销'):
            self.do('undo',id=shown['id'],revision=shown['revision'])
        self.assertEqual([(e['title'],e['done']) for e in server.entries() if e['repeat']],[('提纲',0)])
        server.modify(dict(change,repeat=''))
        self.do('finish',**step)
        self.assertEqual({e['title']:e['done'] for e in server.entries()},{'提纲':1,'正文':0})

    def test_a_plan_makes_way_for_every_repeat(self):
        # Today and every day after it, from 19:00 to 20:00.
        server.modify(dict(op='add',items=[dict(kind='task',title='复习',due=self.now+7200,effort=60,repeat='daily')]))
        for days in (0,1,2):
            with self.subTest(days=days):
                start=self.now+3600+days*86400
                layout=self.do('preview',plan=dict(self.plan,start=start,deadline=start+18000))['layout']
                self.assertEqual([s['start']-start for s in layout['slots']],[3600,5700])
        weekly=server.entries()[0]
        server.modify(dict(op='edit',id=weekly['id'],title='复习',due=weekly['due'],repeat='weekly'))
        for days,first in ((1,0),(6,0),(7,3600),(8,0),(14,3600)):
            with self.subTest(weekly=days):
                start=self.now+3600+days*86400
                self.assertEqual(self.do('preview',plan=dict(self.plan,start=start,deadline=start+18000))['layout']['slots'][0]['start']-start,first)
        # Without working time it takes only its minute.
        server.modify(dict(op='edit',id=weekly['id'],title='复习',due=self.now+3600,effort=0,repeat='daily'))
        start=self.now+3600+2*86400
        layout=self.do('preview',plan=dict(self.plan,start=start,deadline=start+18000))['layout']
        self.assertEqual((layout['slots'][0]['start']-start,layout['unestimated']),(60,1))

    def test_a_deadline_makes_way_for_every_repeat(self):
        # Now it is 18:00. Every day there is a study hour that ends at 21:30, or at 22:30, after the deadline.
        tomorrow=self.now+86400
        for due,start in ((12600,6300),(16200,9900)):
            with self.subTest(due=due):
                server.modify(dict(op='add',items=[dict(kind='task',title='复习',due=self.now+due,effort=60,repeat='daily')]))
                shown=self.book.preview('明天晚上十点前要交报告，还要做45分钟，帮我安排并提醒')
                self.assertEqual((shown['due'],shown['end']),(tomorrow+start,tomorrow+start+2700))
                self.assertIn('有冲突',shown['text'])
                server.modify(dict(op='delete',id=server.entries()[0]['id']))

    def test_only_one_clock_runs_and_work_is_not_undone(self):
        self.publish()
        self.publish('b'*32,goal='第二个目标')
        first,second=[next(i for i in self.do('list')['items'] if i['id']==k) for k in ('a'*32,'b'*32)]
        self.do('start',id=first['id'],revision=first['revision'],index=0,title='提纲',minutes=10)
        with self.assertRaisesRegex(ValueError,'已有专注计时'):
            self.do('start',id=second['id'],revision=second['revision'],index=0,title='提纲',minutes=10)
        first=next(i for i in self.do('list')['items'] if i['id']=='a'*32)
        with self.assertRaisesRegex(ValueError,'不能整批撤销'):
            self.do('undo',id=first['id'],revision=first['revision'])
        self.do('undo',id=second['id'],revision=second['revision'])
        self.assertEqual(len(server.entries()),2)
        with self.assertRaisesRegex(ValueError,'旧确认已失效'):
            self.publish('b'*32,goal='第二个目标')

    def test_a_full_calendar_and_a_full_list_are_named(self):
        for day in range(5):
            server.modify(dict(op='add',items=[dict(kind='task',title='忙%d'%day,due=self.now+3600+86400*(day+1),effort=1440)]))
        with self.assertRaisesRegex(ValueError,'四天'):
            self.do('preview',plan=self.plan)
        with closing(server.connect()) as db,db:
            db.execute('DELETE FROM entries')
            db.executemany('INSERT INTO flights(id,created,payload) VALUES(?,1,?)',[('%032x'%i,'{}') for i in range(60)])
        layout=flight.schedule(self.plan,[])
        with self.assertRaisesRegex(ValueError,'60 份'):
            self.do('publish',id='a'*32,plan=self.plan,layout=layout)

    def test_the_model_for_a_plan_follows_the_choice_and_the_memory(self):
        small,middle,large=ai.MODEL,ai.DEEP_MODEL,ai.EXPERT_MODEL
        with patch.object(ai,'installed',return_value={small,middle,large}) as have,patch.object(ai,'choose') as choose,patch.object(pulse,'constrained',return_value=False) as slow:
            for mode,fits,wanted in (('fast',large,small),('deep',middle,middle),('auto',large,large),('expert',middle,middle)):
                choose.return_value=fits
                self.assertEqual(flight.route(mode)[0],wanted,mode)
            slow.return_value=True
            choose.return_value=large
            self.assertEqual(flight.route('auto')[0],middle)
            self.assertIn('首段延迟过高',flight.route('auto')[1])
            for value in (None,'other'):
                choose.return_value=value
                with self.assertRaisesRegex(ValueError,'无法确认'):
                    flight.route('auto')
            have.return_value={large}
            choose.return_value=middle
            with self.assertRaisesRegex(ValueError,'无满足'):
                flight.route('auto')
            with self.assertRaises(ValueError):
                flight.route('other')

    def test_a_field_that_the_rubric_does_not_ask_for_is_corrected_once(self):
        def said(**data):
            packet=dict(model=ai.MODEL,message=dict(content=json.dumps(data,ensure_ascii=False)),done=True)
            return io.BytesIO(json.dumps(packet).encode()+b'\n')
        evidence=dict(quotes=[dict(location='第 1 页',body='列出三个来源')])
        extra=dict(basis='列出三个来源',risk='缺少作者信息',test='逐项核对来源')
        good=dict(extra,risk='来源数量不足')
        with patch.object(ai,'start'),patch.object(ai,'release_after_stage'),patch.object(flight,'route',return_value=(ai.MODEL,'手动选型')),patch.object(ai,'infer') as infer:
            infer.side_effect=[said(**extra),said(**good)]
            got=flight.design('准备报告',self.plan['steps'],'fast',evidence)
            self.assertEqual((got['risk'],infer.call_count),('来源数量不足',2))
            self.assertIn('priorMs',got)
            self.assertIn('请删去任何额外字段',infer.call_args.args[0]['messages'][0]['content'])
            infer.side_effect=[said(**extra),said(**extra)]
            with self.assertRaisesRegex(ValueError,'评分表未要求'):
                flight.design('准备报告',self.plan['steps'],'fast',evidence)
            steps=json.dumps(dict(steps=self.plan['steps']),ensure_ascii=False)
            infer.side_effect=[io.BytesIO(json.dumps(dict(model=ai.MODEL,message=dict(content=steps),done=True)).encode())]
            self.assertEqual([s['title'] for s in flight.design('准备报告',mode='fast')['steps']],['提纲','正文'])
            for stream in (io.BytesIO(json.dumps(dict(model='other',message=dict(content=steps),done=True)).encode()),io.BytesIO(b''),io.BytesIO(b'{broken')):
                infer.side_effect=[stream]
                with self.assertRaisesRegex(ValueError,'未返回合格方案'):
                    flight.design('准备报告',mode='fast')
            infer.side_effect=pulse.Cancelled('停止')
            with self.assertRaises(pulse.Cancelled):
                flight.design('准备报告',mode='fast')


class Sharing(Fixture):
    def test_a_habit_needs_three_equal_steps(self):
        base=ts(9,0)-86400*4
        def rows(*days,**change):
            return [dict(dict(kind='task',title='晨跑',due=base+86400*d,done=1),**change) for d in days]
        now=base+86400*3
        got=personal.predict(rows(0,1,2),now)
        self.assertEqual([(g['title'],g['due']) for g in got],[('晨跑',base+86400*3)] if base+86400*3>now else [])
        now-=60
        self.assertEqual(personal.predict(rows(0,1,2),now)[0]['due'],base+86400*3)
        for other in (rows(0,1),rows(-2,0,2),rows(-1,0,2),rows(0,1,2,done=0),rows(0,1,2,due=None),rows(0,1)+[dict(kind='task',title='晨跑',due=base+86400*2+7200,done=1)],
                      rows(0,1,2)+[dict(kind='task',title='晨跑',due=base+86400*3,done=0)]):
            self.assertEqual(personal.predict(other,now),[])

    def test_a_phone_changes_only_what_was_shared(self):
        self.add()
        row=server.entries()[0]
        change=dict(cid='a'*32,id=row['id'],title='新标题',due=row['due'],done=False,base=[row['title'],row['due'],False,row['revision'],row['progress']],progress=5)
        merge=lambda *changes,confirmed=True:personal.merge(server.connect,dict(confirmed=confirmed,changes=list(changes)))
        for wrong in ((),(dict(change,cid='x'),),(dict(change,title=''),),(dict(change,done=1),),(dict(change,due=5),),(dict(change,progress=101),),(dict(change,extra=1),),
                      (dict(change,base=[1]),),(dict(change,base=['别的',row['due'],False,row['revision'],0]),),(dict(change,id='1'),),(change,dict(change))):
            with self.subTest(wrong=str(wrong)[:70]),self.assertRaises(ValueError):
                merge(*wrong)
        with self.assertRaises(ValueError):
            merge(change,confirmed=False)
        self.assertEqual(server.entries()[0]['title'],'实验报告')
        merge(change)
        self.assertEqual(server.entries()[0]['title'],'新标题')
        with self.assertRaisesRegex(ValueError,'已处理'):
            merge(dict(change,title='再改'))

    def test_a_phone_session_has_one_task_at_a_time(self):
        self.add()
        ident=server.entries()[0]['id']
        pair=personal.LivePair()
        do=lambda op,**d:pair.handle(server.connect,dict(d,op=op))
        with self.assertRaises(ValueError):
            do('pair',ids=[ident])
        lease=do('pair',ids=[ident],confirmed=True)['lease']
        for changes in (None,[],[1],[{},{}],[dict(id=99)],[dict(id=ident,base=[1])]):
            with self.assertRaises(ValueError):
                do('live-merge',lease=lease,changes=changes)
        # Another entry exists and its version is right, but it was not shared.
        server.modify(dict(op='add',items=[dict(kind='task',title='私人待办',due=ts(16,0))]))
        other=next(e for e in server.entries() if e['title']=='私人待办')
        with self.assertRaisesRegex(ValueError,'未授权'):
            do('live-merge',lease=lease,confirmed=True,changes=[dict(cid='c'*32,id=other['id'],title='改',due=other['due'],done=False,progress=0,
                                                                     base=[other['title'],other['due'],False,other['revision'],other['progress']])])
        self.assertIn('私人待办',[e['title'] for e in server.entries()])
        with self.assertRaisesRegex(ValueError,'未知手机'):
            do('other',lease=lease)
        with patch.object(personal.time,'monotonic',return_value=time.monotonic()+26),self.assertRaisesRegex(ValueError,'过期'):
            do('live-snapshot',lease=lease)
        do('unpair',lease=lease)
        with self.assertRaises(ValueError):
            do('live-snapshot',lease=lease)

    def test_a_scene_stops_between_two_devices(self):
        home=personal.Home('http://homeassistant.local:8123','t',['light.a','light.b','sensor.c'])
        states=dict.fromkeys(home.allowed,'off')
        read=[]
        # No request may leave this test, whatever the code does.
        with patch.object(home,'request',side_effect=AssertionError('asked a device')),patch.object(home,'state',side_effect=lambda d:read.append(d) or dict(id=d,state=states[d],level=None)):
            shown=home.handle(dict(op='study'))
            self.assertEqual([i['target'] for i in shown['items']],['on','on',None])
            def write(body,expiry,fn):
                with self.assertRaisesRegex(ValueError,'正在核实'):
                    home.handle(dict(op='study'))
                self.assertTrue(home.handle(dict(op='cancel-study',ticket=shown['ticket']))['cancelled'])
                states[body['device']]='on'
                read.clear()
                return dict(verified=True)
            got=home.study(dict(op='apply-study',ticket=shown['ticket'],confirmed=True),write)
            self.assertEqual([i['result'] for i in got['items']],['verified','cancelled','read-only'])
            self.assertEqual(read,[])
            with self.assertRaisesRegex(ValueError,'预览失效'):
                home.study(dict(op='apply-study',ticket=shown['ticket'],confirmed=True),write)
            with self.assertRaisesRegex(ValueError,'场景'):
                home.handle(dict(op='study',scene='party'))
            self.assertEqual(home.handle(dict(op='list'))['devices'],home.allowed)
            for wrong,reason in ((dict(op='turn_on',device='light.x',confirmed=True),'未授权'),(dict(op='turn_on',device='light.a'),'明确确认'),(dict(op='turn_off',device='light.a',confirmed=True,level=5),'1 至 100'),
                                 (dict(op='turn_on',device='light.a',confirmed=True,level=101),'1 至 100'),(dict(op='turn_on',device='sensor.c',confirmed=True),'明确确认')):
                with self.subTest(wrong=wrong),self.assertRaisesRegex(ValueError,reason):
                    home.handle(wrong)

    def test_what_was_done_can_be_read_again(self):
        now=datetime.fromtimestamp(self.today.timestamp())
        def job(key,at,**change):
            return (key,json.dumps(dict(dict(role='jarvis',project='甲',status='done',checks=dict(初排=dict(at=int(at.timestamp())))),**change)))
        with closing(server.connect()) as db,db:
            db.executemany('INSERT INTO agent_jobs VALUES(?,?)',[job('a',now-timedelta(minutes=5)),job('b',now-timedelta(minutes=5),role='friday'),job('c',now-timedelta(minutes=5),project='乙'),
                                                                job('d',now-timedelta(minutes=5),status='cancelled'),job('e',now-timedelta(days=1))])
        read=lambda period,role='jarvis',project='甲':semantic.resume(server.connect,role,project,period,now)
        self.assertEqual(read('刚刚').count('检查点'),1)
        self.assertIn('初排 · done',read('刚刚'))
        self.assertEqual(read('昨天').count('检查点'),1)
        self.assertEqual(read((now-timedelta(days=1)).strftime('%Y-%m-%d')).count('检查点'),1)
        self.assertNotIn('检查点',read('2020-01-01'))
        self.assertIn('请选择',read('刚刚',project=' '))
        for wrong in (dict(role='root'),dict(project=5),dict(project='x'*65)):
            with self.assertRaises(ValueError):
                read('刚刚',**wrong)

    def test_learning_changes_only_with_a_confirmation(self):
        job=dict(id='j',role='jarvis',kind='analysis',text='随便聊聊',status='done',mode='fast')
        with self.assertRaisesRegex(ValueError,'开启本机学习'):
            learning.save(server.connect,job,'good')
        for data in (dict(op='on'),dict(op='clear',confirmed=False),dict(op='other')):
            with self.assertRaises(ValueError):
                learning.handle(server.connect,data)
        learning.handle(server.connect,dict(op='on',confirmed=True))
        with self.assertRaisesRegex(ValueError,'反馈类型'):
            learning.save(server.connect,job,'great')
        learning.save(server.connect,job,'good')
        self.assertEqual([g['topic'] for g in learning.handle(server.connect,dict(op='status'))['groups']],['通用'])


def call(name,**arguments):
    return dict(function=dict(name=name,arguments=arguments))


class Words(unittest.TestCase):
    """What the model proposes is compared with the words of the user."""
    NOW=datetime(2026,12,29,10,tzinfo=dispatch.KL)

    def test_unusual_times(self):
        for text,due in (('2027-03-05 上午9点提醒我体检','2027-03-05 09:00'),('3天后上午9点提醒我体检','2027-01-01 09:00'),('ingatkan saya dalam dua puluh lima minit untuk minum air','2026-12-29 10:25'),
                         ('ingatkan saya dalam dua belas minit untuk minum air','2026-12-29 10:12'),('remind me at 7 in the evening to call mom','2026-12-29 19:00'),
                         ('remind me on 5 March at 9 am to pay rent','2027-03-05 09:00'),('remind me on March 5 at 9 am to pay rent','2027-03-05 09:00'),
                         ('remind me on the 5th at 9 am to pay rent','2027-01-05 09:00'),('remind me at half past 8 tonight to call mom','2026-12-29 20:30')):
            with self.subTest(text=text):
                self.assertEqual(datetime.fromtimestamp(planner.contract(text,self.NOW)['preview']['due'],dispatch.KL).strftime('%Y-%m-%d %H:%M'),due)

    def test_impossible_or_double_times_are_asked_for(self):
        for text in ('2150年3月5日上午9点提醒我体检','400天后上午9点提醒我体检','明天九点半小时后提醒我喝水','90分钟半后提醒我喝水','remind me at quarter to 14 to call mom',
                     'remind me every day every Monday at 9 am to stretch','remind me at 9 am at 10 am to stretch','remind me at 15 pm to pay rent',
                     'remind me tomorrow morning in the evening at 9 to call mom','remind me that tomorrow at 9 am is a holiday'):
            with self.subTest(text=text):
                got=planner.contract(text,self.NOW)
                self.assertNotIn('preview',got)
                self.assertIsNone(got['draft']['due'])
        self.assertNotIn('draft',planner.contract('提醒我\n明天九点交作业',self.NOW))

    def test_only_a_complete_proposal_is_used(self):
        every={'launch','reminder','performance'}
        now=self.NOW.replace(tzinfo=None)
        self.assertEqual(planner.validate(dict(tool='performance'),every,now),dict(tool='performance'))
        for wrong in (None,5,dict(tool=5),dict(tool='erase'),dict(tool='launch'),dict(tool='launch',argument=''),dict(tool='launch',argument='a\nb'),dict(tool='launch',argument='x'*181),
                      dict(tool='launch',argument='powershell'),dict(tool='reminder',argument='a',minutes=0,when='tomorrow'),dict(tool='reminder',argument='a',minutes=0,when='2020-01-01 10:00')):
            with self.subTest(wrong=str(wrong)[:60]):
                self.assertIsNone(planner.validate(wrong,every,now))
        self.assertIsNone(planner.validate(dict(tool='performance'),{'launch'},now))
        self.assertEqual(planner.validated_calls([call('set_reminder',title='喝水',minutes='30')],every,now)[0]['due'],int(now.timestamp())+1800)
        self.assertFalse(planner.named_app('...','打开 ...'))
        for proof in (5,{},dict(base='1',text='x'),dict(base=1,text='x'*221)):
            with self.assertRaisesRegex(ValueError,'重新预览'):
                planner.verify(proof,{},self.NOW)

    def plan(self,text,*calls,retry=None):
        return planner.assemble(text,planner.candidates(text),self.NOW,list(calls),retry or (lambda clause,now:self.fail('asked again')))

    def test_a_plan_keeps_the_order_and_the_words(self):
        text='检查内存，然后打开计算器'
        check,calc=call('check_performance'),call('open_app',app='计算器')
        self.assertEqual([s['tool'] for s in self.plan(text,check,calc)['steps']],['performance','launch'])
        self.assertEqual([s['tool'] for s in self.plan(text,check,retry=lambda clause,now:[calc])['steps']],['performance','launch'])
        self.assertIsNone(self.plan('打开计算器'))
        self.assertEqual(self.plan(text),dict(tool='incomplete'))
        self.assertEqual(self.plan('打开计算器和记事本',calc,call('open_app',app='记事本'))['tool'],'plan')
        def broken(clause,now):
            raise ValueError
        for text,calls,retry in ((text,[calc,check],None),(text,[check],broken),(text,[check],lambda clause,now:[]),(text,[check,call('open_app',app='微信')],None),(text,[call('erase')],None),
                                 ('打开计算器',[calc,call('open_app',app='记事本')],None),('检查内存，打开计算器，打开记事本，打开画图，打开微信，检查磁盘',[check,calc],None)):
            with self.subTest(text=text,calls=str(calls)[:80]):
                self.assertEqual(self.plan(text,*calls,retry=retry),dict(tool='incomplete'))

    def test_a_clear_reminder_needs_no_model(self):
        with patch.object(planner,'native_calls',side_effect=AssertionError('asked the model')):
            self.assertEqual(planner.propose('十分钟后提醒我喝水',{'reminder'})['title'],'喝水')
            self.assertIsNone(planner.propose('今天天气如何',{'reminder'}))
        for error in (ai.AccessDenied('no'),pulse.Cancelled('no')):
            with patch.object(planner,'native_calls',side_effect=error),self.assertRaises(type(error)):
                planner.propose('打开计算器',{'launch'})

    def test_a_cut_tool_answer_is_not_used(self):
        def said(**data):
            return io.BytesIO(json.dumps(data).encode())
        with patch.object(ai,'start'),patch.object(ai,'infer') as infer:
            infer.return_value=said(message=dict(tool_calls=[call('open_app',app='计算器')]),done_reason='length')
            with self.assertRaisesRegex(ValueError,'未完成'):
                planner.native_calls('打开计算器',self.NOW)
            infer.return_value=said(message=dict(content='好的'))
            self.assertEqual(planner.native_calls('打开计算器',self.NOW),[])


class Listener(unittest.TestCase):
    def test_the_listener_is_built_with_the_windows_compiler_and_tested(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            net=root/'Microsoft.NET'
            target=root/'out/JarvisWake.exe'
            with patch.dict(companion.os.environ,SystemRoot=str(root)),patch.object(companion,'LISTENER',target),patch.object(companion.subprocess,'run') as run:
                with self.assertRaisesRegex(ValueError,'.NET'):
                    companion.build_listener()
                run.assert_not_called()
                for part in ('Framework64/v4.0.30319/csc.exe','assembly/GAC_MSIL/System.Speech/v4.0/System.Speech.dll'):
                    (net/part).parent.mkdir(parents=True)
                    (net/part).write_bytes(b'x')
                companion.build_listener()
            build,test=[c.args[0] for c in run.call_args_list]
            self.assertEqual((build[0],'/out:'+str(target) in build),(str(net/'Framework64/v4.0.30319/csc.exe'),True))
            self.assertEqual(test,[str(target),'test'])
            self.assertTrue(all(c.kwargs['check'] and c.kwargs['timeout'] for c in run.call_args_list))

    def test_a_start_with_windows_needs_the_windowless_program(self):
        with tempfile.TemporaryDirectory() as folder,patch.object(companion,'shortcut',return_value=Path(folder)/'a.lnk'),patch.object(companion.subprocess,'run') as run:
            with patch.object(companion.sys,'executable',str(Path(folder)/'python.exe')),self.assertRaisesRegex(ValueError,'pythonw'):
                companion.startup(True)
            companion.startup(False)
            run.assert_not_called()


if __name__=='__main__':
    unittest.main()
