"""Background work: the queue, step by step checks, generated apps and timetables. Models and programs are replaced."""
from contextlib import closing
from types import SimpleNamespace
from unittest.mock import patch
import base64
import io
import json
import subprocess
import threading
import time
import unittest
import zipfile

import agents
import builder
import learning
import local_ai as ai
import missions
import project_bundle
import pulse
import server
import webapp
from test_round2 import Fixture

COURSES='程序设计|周一|09:00-10:30|B101\n数据库|周一|10:00-11:00|C201\n数据库|周二|10:00-11:00|C201'
PLAN=dict(title='读书记录',fields=[dict(label='书名',kind='text',choices=''),dict(label='状态',kind='select',choices='在读，读完'),dict(label='页数',kind='number',choices='')])
PAGE=dict(html='<h1>计数</h1><button id="b">加一</button><p id="o"></p>',css='h1{color:red}',js="document.getElementById('b').addEventListener('click',()=>{})")


class Pool(Fixture):
    """Real worker threads and a real database. The answer comes from a function of the test."""
    def setUp(self):
        super().setUp()
        self.gate=threading.Event()
        self.gate.set()
        self.addCleanup(self.idle)
        self.asked=[]
        self.answers=[]
        self.read=lambda key,job:key+' 正常'
        self.enterContext(patch.object(ai,'runtime',return_value={}))
        self.queue=self.open()

    def open(self):
        return agents.Queues(self.chat,lambda kind:kind+' 报告',lambda key,job:self.read(key,job),server.connect)

    def idle(self):
        """The workers still write their records when the state of a task has changed already."""
        self.gate.set()
        for _ in range(1000):
            if not self.queue.running:
                return
            time.sleep(.01)
        self.fail('a worker is still running')

    def chat(self,data):
        self.asked.append(dict(data))
        answer=self.answers.pop(0) if self.answers else '回答'
        self.assertTrue(self.gate.wait(10))
        if isinstance(answer,Exception):
            raise answer
        pulse.check()
        yield dict(text=answer)

    def add(self,text='介绍一下番茄工作法',role='jarvis',**fields):
        return self.queue.handle(dict(op='add',role=role,text=text,**fields))['jobs'][0]['id']

    def job(self,ident):
        return next(j for j in self.queue.jobs if j['id']==ident)

    def wait(self,ident,*states):
        for _ in range(1000):
            if self.job(ident)['status'] in (states or ('done','partial','failed','cancelled','paused')):
                with self.queue.lock:  # The new state is saved before the lock is free.
                    return self.job(ident)
            time.sleep(.01)
        self.fail('still '+self.job(ident)['status'])

    def do(self,op,ident=None,**fields):
        return self.queue.handle(dict(op=op,id=ident,**fields))

    def stored(self):
        with closing(server.connect()) as db:
            return {r[0]:json.loads(r[1])['status'] for r in db.execute('SELECT id,payload FROM agent_jobs')}


class Queue(Pool):
    def test_the_steps_can_be_read_before_anything_starts(self):
        for data,step in ((dict(kind='builder'),'生成独立网页应用'),(dict(text='帮我排课表'),'解析课程'),(dict(kind='research',text='番茄工作法'),'Wikipedia'),
                          (dict(text='准备考试并检查电脑'),'核对到期任务'),(dict(text='检查电脑并复查',share=True),'复查资源')):
            with self.subTest(data=data):
                self.assertIn(step,' '.join(self.do('plan',**data)['steps']))
        for text in (None,' ','x'*351,'不要检查电脑'):
            with self.subTest(text=str(text)[:9]),self.assertRaises(ValueError):
                self.do('plan',text=text)
        self.assertEqual((self.queue.jobs,self.asked),([],[]))

    def test_a_task_that_was_not_confirmed_never_starts(self):
        good=dict(confirmed=True)
        for text,fields in (('',{}),('x'*1201,{}),('x',dict(kind='other')),('记录应用',dict(kind='builder')),('记录应用',dict(kind='builder',share=True,**good)),
                            ('x'*601,dict(kind='builder',**good)),('记录应用',dict(kind='builder',fields=['x']*10,**good)),('记录应用',dict(kind='builder',fields=['x'*33],**good)),
                            ('小应用',dict(kind='builder',interactive=True,accept=['只有一项'],**good)),('课表',dict(kind='timetable',source=COURSES)),
                            ('课表',dict(kind='timetable',source='坏的一行',**good)),('课表',dict(kind='timetable',source=COURSES,share=True,**good)),('检索',dict(kind='research',**good)),
                            ('x'*161,dict(kind='research',online=True,**good)),('准备考试',dict(kind='workflow')),('不要准备考试',dict(kind='workflow',**good)),
                            ('比较方案',dict(kind='team')),('比较方案',dict(kind='team',share=True,**good))):
            with self.subTest(text=text[:9],fields=fields),self.assertRaises(ValueError):
                self.add(text,**fields)
        with self.assertRaisesRegex(ValueError,'未知任务'):
            self.queue.handle(dict(op='add',role='other',text='x'))
        self.assertEqual((self.queue.jobs,self.asked,self.stored()),([],[],{}))

    def test_a_waiting_task_is_paused_at_once_and_a_running_one_at_the_next_step(self):
        self.gate.clear()
        first,second=self.add('第一项'),self.add('第二项',persist=True)
        self.wait(first,'running')
        self.do('pause',second)
        self.do('pause',first)
        self.assertEqual((self.job(first)['status'],self.job(second)['status'],self.stored()[second]),('running','paused','paused'))
        self.gate.set()
        self.assertEqual(self.wait(first)['status'],'paused')
        for data in (dict(),dict(confirmed=False)):
            with self.assertRaisesRegex(ValueError,'待恢复'):
                self.do('resume',second,**data)
        self.do('resume',second,confirmed=True)
        self.assertEqual((self.wait(second)['status'],self.job(second)['turn'],self.stored()[second]),('done',2,'done'))
        with self.assertRaisesRegex(ValueError,'待恢复'):
            self.do('resume',second,confirmed=True)

    def test_a_cancelled_task_leaves_no_answer(self):
        self.gate.clear()
        first,second=self.add('第一项'),self.add('第二项')
        self.wait(first,'running')
        self.do('cancel',first)
        self.do('cancel',second)
        self.idle()
        self.assertEqual([(self.job(i)['status'],self.job(i)['result']) for i in (first,second)],[('cancelled','')]*2)
        self.assertEqual(len(self.asked),1)

    def test_clearing_one_assistant_keeps_the_other(self):
        mine,other=self.add('一',persist=True),self.add('二','friday',persist=True)
        self.wait(mine);self.wait(other)
        self.assertEqual(self.do('list')['turns'],dict(jarvis=1,friday=1))
        got=self.queue.handle(dict(op='clear',role='jarvis'))
        self.assertEqual(([j['id'] for j in got['jobs']],got['turns'],list(self.stored())),([other],dict(jarvis=0,friday=1),[other]))

    def test_a_restart_pauses_what_was_running(self):
        self.gate.clear()
        first=self.add('第一项',persist=True)
        self.wait(first,'running')
        self.queue.save(self.job(first))
        again=self.open()
        self.assertEqual([(j['status'],j['result']) for j in again.jobs],[('paused','')])
        self.gate.set()
        self.wait(first)

    def test_the_queue_has_two_limits(self):
        self.gate.clear()
        for i in range(12):
            self.add('第%d项'%i)
        with self.assertRaisesRegex(ValueError,'已满'):
            self.add('再一项')
        for job in list(self.queue.jobs):
            self.do('cancel',job['id'])
        self.gate.set()
        first=self.queue.jobs[0]['id']
        self.queue.jobs.extend(dict(self.queue.jobs[0],id=str(i),status='paused') for i in range(24))
        self.add('新的一项')
        self.assertEqual((len(self.queue.jobs),first in [j['id'] for j in self.queue.jobs]),(36,False))
        for job in self.queue.jobs:
            job['status']='paused'
        with self.assertRaisesRegex(ValueError,'暂停的任务'):
            self.add('再一项')

    def test_the_display_shows_states_but_no_content(self):
        self.gate.clear()
        first=self.add('秘密内容')
        self.wait(first,'running')
        self.add('第二项')
        shown=self.do('station')
        self.assertEqual(([i['status'] for i in shown['items']],shown['roles'],shown['active']),(['running','waiting'],dict(jarvis='running',friday='idle'),2))
        self.assertNotIn('秘密内容',json.dumps(shown,ensure_ascii=False))
        self.assertEqual(self.do('count',roles=True)['roles'],dict(jarvis='running',friday='idle'))
        self.gate.set()
        self.wait(first)

    def test_a_failure_says_what_to_check(self):
        for answer,tip in ((OSError(),'连接失败'),(ValueError('x'),'缩短输入'),(ai.AccessDenied('拒绝访问'),'拒绝访问'),(' ','缩短输入')):
            self.answers[:]=[answer]
            got=self.wait(self.add())
            self.assertEqual(got['status'],'failed')
            self.assertIn(tip,got['result'])
        with patch.object(self.queue,'save',side_effect=[None,OSError(),OSError()]):
            got=self.wait(self.add(persist=True))
        self.assertIn('未能写入',got['result'])
        with patch.object(learning,'save',side_effect=OSError()):
            got=self.wait(self.add())
            for _ in range(200):
                if '学习统计未保存' in got['log']:break
                time.sleep(.01)
        self.assertEqual((got['status'],got['log'][-1]),('done','学习统计未保存'))

    def test_a_deep_question_is_repeated_once_with_the_small_model(self):
        self.answers[:]=[ValueError('busy'),'答案']
        got=self.wait(self.add(deep=True))
        self.assertEqual((got['status'],got['result'],[a['mode'] for a in self.asked]),('done','答案',['deep','fast']))
        self.assertIn('改用 2B',got['log'][0])
        self.asked.clear()
        self.answers[:]=[ValueError('busy')]
        self.assertEqual((self.wait(self.add())['status'],len(self.asked)),('failed',1))

    def test_reports_need_no_model(self):
        for kind in ('schedule','health'):
            self.assertEqual(self.wait(self.add('看看',kind=kind))['result'],kind+' 报告')
        self.assertEqual(self.asked,[])

    def test_a_report_that_comes_after_the_cancellation_is_dropped(self):
        started=threading.Event()
        self.gate.clear()
        self.queue.report=lambda kind:started.set() or self.gate.wait(10) and '报告'
        ident=self.add('看看',kind='health')
        self.assertTrue(started.wait(10))
        self.do('cancel',ident)
        self.gate.set()
        self.idle()
        self.assertEqual((self.job(ident)['status'],self.job(ident)['result']),('cancelled',''))

    def test_feedback_and_downloads_need_a_known_task(self):
        ident=self.wait(self.add())['id']
        learning.handle(server.connect,dict(op='on',confirmed=True))
        self.assertEqual(self.do('feedback',ident,rating='steps'),dict(saved=True))
        for op,data in (('feedback',dict(rating='')),('feedback',dict(id='x',rating='good')),('download',dict(id='x')),('download',{}),('project',{}),('project',dict(id='x'))):
            with self.subTest(op=op,data=data),self.assertRaises(ValueError):
                self.queue.handle(dict(dict(op=op,id=ident),**data))


class Steps(Pool):
    """A confirmed list of read-only checks."""
    def check(self,text='检查电脑并复查',**fields):
        return self.wait(self.add(text,kind='workflow',confirmed=True,**fields))

    def states(self,job):
        return {k:v['state'] for k,v in job['graph'].items()}

    def test_every_step_is_shown_with_its_evidence(self):
        got=self.check('准备考试')
        self.assertEqual((got['status'],self.states(got)),('done',dict(calendar='verified',schedule='verified',summary='done')))
        self.assertIn('核对到期任务 · calendar 正常',got['result'])
        self.assertIn('目标：准备考试',self.asked[0]['text'])
        self.assertFalse(self.asked[0]['tools'])

    def test_a_step_without_its_source_is_not_run(self):
        read=[]
        def broken(key,job):
            read.append(key)
            if key=='health':raise OSError()
            return key+' 正常'
        self.read=broken
        got=self.check()
        self.assertEqual((got['status'],self.states(got)),('partial',dict(health='failed',security='verified',recheck='blocked',summary='partial')))
        self.assertEqual(read,['health','health','security'])
        self.assertEqual(got['missing'],['分析资源和进程','复查资源'])
        self.assertIn('读取失败，需手动核对',got['result'])
        # Only what is missing is read again.
        self.read=lambda key,job:read.append(key) or key+' 正常'
        read.clear()
        self.do('resume',got['id'],confirmed=True)
        self.assertEqual((self.wait(got['id'])['status'],read),('done',['health','health']))

    def test_the_results_are_kept_without_a_model(self):
        self.answers[:]=[ValueError('no model')]
        got=self.check('准备考试')
        self.assertEqual((got['status'],got['missing']),('partial',['模型总结']))
        self.assertIn('模型暂不可用',got['result'])
        self.assertIn('calendar 正常',got['result'])

    def test_it_can_be_paused_or_cancelled_between_two_steps(self):
        for op,state in (('pause','paused'),('cancel','cancelled')):
            started=threading.Event()
            go=threading.Event()
            read=[]
            def slow(key,job):
                read.append(key)
                started.set()
                self.assertTrue(go.wait(10))
                return '正常'
            self.read=slow
            ident=self.add('检查电脑并复查',kind='workflow',confirmed=True)
            self.assertTrue(started.wait(10))
            self.do(op,ident)
            go.set()
            self.idle()
            self.assertEqual((self.job(ident)['status'],read,self.job(ident)['result']),(state,['health'],''))

    def advise(self,read=None,parts=('先复习','再休息'),change=None,**fields):
        """The same steps without the queue. `change` happens after the first part of the advice."""
        job=dict(dict(text='准备考试',share=False,role='jarvis',mode='fast',status='running',log=[],checks={}),**fields)
        def chat(data):
            self.asked.append(data)
            for part in parts:
                yield dict(text=part)
                job.update(change or {})
        return agents.run_workflow(job,chat,lambda key,_:(read or self.read)(key,job)),job

    def test_a_stop_leaves_no_half_result(self):
        read=[]
        self.assertEqual(self.advise(lambda key,job:read.append(key) or '正常',status='cancelled')[0],'')
        self.assertEqual((read,self.asked),([],[]))
        def failed(key,job):
            read.append(key)
            job['pause']=True
            raise OSError
        def last(key,job):
            job['pause']=key=='schedule'
            return '正常'
        for reader in (failed,last):
            with self.assertRaises(missions.Paused):
                self.advise(reader)
        self.assertEqual((read,self.asked),(['calendar'],[]))
        self.assertEqual(self.advise(change=dict(status='cancelled'))[0],'')
        with self.assertRaises(missions.Paused):
            self.advise(change=dict(pause=True))
        self.assertIn('先复习再休息',self.advise()[0])

    def test_empty_advice_is_not_shown_as_advice(self):
        text,job=self.advise(parts=(' ','\n'))
        self.assertIn('模型暂不可用，已保留各步的本机结果',text)
        self.assertEqual(job['missing'],['模型总结'])

    def test_a_cancelled_task_saves_no_further_step(self):
        with self.assertRaises(missions.Paused):
            self.queue.snapshot(dict(id='a'*32,status='cancelled'))
        self.assertEqual(self.stored(),{})

    def test_changed_notes_make_the_old_checks_worthless(self):
        read=[]
        started,go=threading.Event(),threading.Event()
        def slow(key,job):
            read.append(key)
            if len(read)==1:
                started.set()
                self.assertTrue(go.wait(10))
            return key+' 正常'
        self.read=slow
        ident=self.add('准备考试',kind='workflow',confirmed=True,share=True)
        self.assertTrue(started.wait(10))
        self.do('pause',ident)
        go.set()
        self.assertEqual(self.wait(ident,'paused')['checks']['calendar']['value'],'calendar 正常')
        server.modify(dict(op='add',items=[dict(kind='memory',title='考试改到周五',owner='shared')]))
        self.do('resume',ident,confirmed=True)
        self.assertEqual(self.wait(ident)['status'],'done')
        self.assertEqual(read.count('calendar'),2)
        self.assertIn('记忆已变更',str(self.job(ident)['log']))

    def test_ten_minutes_are_the_limit(self):
        job=dict(text='准备考试',share=False,role='jarvis',mode='fast',status='running',log=[],checks={},runtimeSeconds=601)
        with self.assertRaisesRegex(ValueError,'10 分钟'):
            agents.run_workflow(job,self.chat,self.read)
        self.assertEqual(self.asked,[])


class Team(unittest.TestCase):
    """Two opinions that do not know each other, then one comparison."""
    def team(self,answer,**fields):
        self.asked=[]
        job=dict(dict(text='比较两种排序算法',role='jarvis',mode='fast',status='running',log=[],checks={}),**fields)
        def chat(data):
            self.asked.append(data)
            got=answer(data,job)
            if isinstance(got,Exception):
                raise got
            yield dict(text=got)
        return agents.collaborate(job,chat),job

    @staticmethod
    def last(data):
        return '对照目标交叉核对' in data['text']

    def test_the_comparison_reads_both_opinions(self):
        text,job=self.team(lambda data,job:'分歧\n要实测' if self.last(data) else data['assistant']+' 的意见')
        self.assertEqual((job['review'],job['handoff']),('分歧',dict(jarvis='已完成',friday='已完成',review='分歧')))
        self.assertIn('仍需人工核对',text)
        self.assertTrue('JARVIS jarvis 的意见' in self.asked[-1]['text'] and 'FRIDAY friday 的意见' in self.asked[-1]['text'])
        self.assertFalse([d for d in self.asked[:2] if '的意见' in d['text']])
        # The models agree, but nobody has tested it.
        text,job=self.team(lambda data,job:'一致' if self.last(data) else '意见')
        self.assertEqual(job['review'],'待核实')
        self.assertIn('仍缺独立验证',text)

    def test_a_very_long_opinion_is_cut(self):
        text,job=self.team(lambda data,job:'待核实' if self.last(data) else 'x'*9000)
        self.assertEqual([len(job['checks'][r]['value']) for r in ('jarvis','friday')],[2400,2400])

    def test_a_missing_opinion_is_named_and_nothing_is_compared(self):
        text,job=self.team(lambda data,job:' ' if data['assistant']=='friday' else '意见')
        self.assertEqual((job['missing'],job['handoff']['review'],len(self.asked)),(['FRIDAY 独立意见'],'缺少独立意见',2))
        self.assertIn('未交叉复核',text)

    def test_a_stop_ends_every_part(self):
        def stop(data,job):
            job['status']='cancelled'
            return '意见'
        with self.assertRaises(missions.Paused):
            self.team(stop)
        for part in (False,True):
            with self.subTest(comparison=part),self.assertRaises(pulse.Cancelled):
                self.team(lambda data,job:pulse.Cancelled('停止') if self.last(data)==part else '意见')
        text,job=self.team(lambda data,job:ValueError() if self.last(data) else '意见')
        self.assertEqual((job['missing'],job['handoff']['review']),(['交叉复核'],'未完成'))
        self.assertIn('复核失败',text)


class Attributes(Fixture):
    def put(self,**item):
        server.modify(dict(op='add',items=[item]))

    def test_wrong_details_are_refused_and_nothing_is_saved(self):
        memory,task=dict(kind='memory',title='喜欢简短'),dict(kind='task',title='交报告',due=int(time.time())+9000)
        for base,wrong in ((memory,dict(expires=-1)),(memory,dict(expires='x')),(memory,dict(inactive=2)),(memory,dict(category='other')),(memory,dict(owner='root')),
                           (memory,dict(category='project')),(memory,dict(category='project',project='x'*65)),(memory,dict(category='project',project='x'*46,newProject=True)),
                           (task,dict(progress=101)),(task,dict(effort=-1)),(task,dict(travel='5')),(task,dict(repeat='monthly')),(dict(kind='task',title='x'),dict(repeat='daily'))):
            with self.subTest(wrong=wrong),self.assertRaises(ValueError):
                self.put(**base,**wrong)
        for secret in ('密码是 hunter22','password: hunter22','api key = abc','sk-abcdefghijkl'):
            with self.subTest(secret=secret),self.assertRaisesRegex(ValueError,'凭据'):
                self.put(kind='memory',title=secret)
        self.assertEqual(server.entries(),[])

    def test_a_new_project_gets_its_own_number(self):
        for _ in range(2):
            self.put(kind='memory',title='甲',category='project',project='搬家',newProject=True)
        names=[r['project'] for r in server.entries()]
        self.assertEqual(len(set(names)),2)
        self.assertTrue(all(n.startswith('搬家 #') for n in names))
        self.put(kind='memory',title='乙',category='preference',project='搬家')
        self.assertIn('',[r['project'] for r in server.entries()])

    def test_the_travel_time_is_part_of_the_advice(self):
        now=int(time.time())
        row=dict(id=1,title='考试',due=now+36000,done=0,progress=50,effort=61,travel=30,buffer=10)
        got=agents.task_advice(row,now)
        self.assertEqual([(a['key'].split(':')[0],(row['due']-a['at'])//60) for a in got],[('travel',40),('work',71)])
        for change in (dict(due=None),dict(done=1),dict(due=now),dict(travel=0,effort=0)):
            self.assertEqual(agents.task_advice(dict(row,**change),now),[])


class Timetable(Pool):
    def build(self,source=COURSES,**fields):
        with patch.object(missions,'verify',side_effect=lambda html,rows,chosen:missions.digest(html)):
            return self.wait(self.add('我的课表',kind='timetable',source=source,confirmed=True,**fields))

    def test_a_clash_is_solved_with_another_lesson(self):
        got=self.build()
        self.assertEqual(got['status'],'done')
        self.assertIn('周二 10:00–11:00  数据库',got['result'])
        self.assertIn('切换到备选时段',' '.join(got['log']))
        page=self.do('download',got['id'])['html']
        self.assertIn('"day":2',page)
        self.job(got['id'])['checks']['verify']['value']='changed'
        with self.assertRaisesRegex(ValueError,'重新生成'):
            self.do('download',got['id'])

    def test_the_first_plan_can_be_reviewed(self):
        got=self.build(reviewFirst=True)
        self.assertEqual((got['status'],got['preview'].split('\n')[0]),('paused','初排有冲突，恢复后将自动寻找备选时段。'))
        with patch.object(missions,'verify',side_effect=lambda html,rows,chosen:missions.digest(html)):
            self.do('resume',got['id'],confirmed=True)
            self.assertEqual(self.wait(got['id'])['status'],'done')

    def test_without_a_solution_nothing_is_built(self):
        got=self.build('甲|周一|09:00-10:30|A\n乙|周一|10:00-11:00|B')
        self.assertEqual(got['status'],'failed')
        self.assertIn('当前无解',got['result'])
        self.assertIn('请增设备选',got['lesson'])

    def test_wrong_lines_are_named(self):
        for source,reason in ((None,'过长'),('x'*4001,'过长'),('','示例'),('甲|周一|09:00-10:30','四栏'),('甲|周八|09:00-10:30|A','星期'),('|周一|09:00-10:30|A','课程名称'),
                              ('甲|周一|10:30-09:00|A','递增'),('甲|周一|9:00-10:00|A','递增'),('\n'.join('甲%d|周一|09:00-10:30|A'%i for i in range(51)),'50 行')):
            with self.subTest(source=str(source)[:20]),self.assertRaisesRegex(ValueError,reason):
                missions.parse(source)
        self.assertEqual([(r['day'],r['title']) for r in missions.parse('甲|星期天|09:00-10:30|A\n\n乙|3|09:00-10:30|')],[(7,'甲'),(3,'乙')])

    def test_the_check_does_not_trust_the_solution(self):
        rows=missions.parse(COURSES)
        chosen=missions.solve(rows)
        page=missions.generate(chosen)
        self.assertEqual(missions.verify(page,rows,chosen),missions.digest(page))
        with self.assertRaisesRegex(ValueError,'未通过复核'):
            missions.verify(page+' ',rows,chosen)
        # Each of these pages shows its selection correctly, but the selection is wrong.
        for selection in (chosen[:1],rows[:2],[dict(chosen[0],place='X'),chosen[1]]):
            with self.assertRaisesRegex(ValueError,'未通过复核'):
                missions.verify(missions.generate(selection),rows,selection)
        with patch.object(missions.shutil,'which',return_value=None),self.assertRaisesRegex(ValueError,'Node'):
            missions.verify(page,rows,chosen)
        with patch.object(missions.subprocess,'run',return_value=SimpleNamespace(returncode=1)),self.assertRaisesRegex(ValueError,'语法'):
            missions.verify(page,rows,chosen)
        # Ten courses in nine hours: the search ends instead of trying every order.
        many=[dict(title=str(i),day=1,start=f'{8+j:02}:00',end=f'{9+j:02}:00',place='') for i in range(10) for j in range(9)]
        with self.assertRaisesRegex(ValueError,'25000'):
            missions.solve(many)

    def test_only_known_steps_in_order_are_a_plan(self):
        self.assertEqual(missions.steps(['health','recheck'],'x',dict(recheck=['health']))['recheck']['depends'],['health'])
        for keys,goal,deps in (('health','x',None),([],'x',None),(['health','health'],'x',None),(['delete'],'x',None),(['recheck','health'],'x',dict(recheck=['health'])),
                               (['health'],' ',None),(['health'],'x',dict(health='x')),(['health'],'x',[])):
            with self.subTest(keys=keys,deps=deps),self.assertRaises(ValueError):
                missions.steps(keys,goal,deps)

    def test_a_late_result_is_dropped(self):
        job=dict(status='running',log=[],graph=dict(a=dict(depends=[],timeout=0)))
        with self.assertRaisesRegex(ValueError,'超时'):
            missions.checkpoint(job,'a','读取',lambda:'x',lambda j:None)
        self.assertEqual(job['checks'],{})
        job=dict(status='running',log=[])
        def stopped():
            job['status']='cancelled'
            return 'x'
        with self.assertRaises(missions.Paused):
            missions.checkpoint(job,'a','读取',stopped,lambda j:None)
        self.assertEqual(job['checks'],{})


class Records(Pool):
    """A small records app from a design of the model."""
    def make(self,*designs,check=None,**fields):
        with patch.object(ai,'structured',side_effect=[(d,'qwen3.5:4b') if not isinstance(d,Exception) else d for d in designs]) as self.model, \
             patch.object(builder,'check',side_effect=check or (lambda html,target=None:missions.digest(html))):
            return self.wait(self.add('读书记录应用',kind='builder',confirmed=True,**dict(dict(fields=['书名']),**fields)))

    def test_a_design_is_checked_before_it_is_used(self):
        self.assertEqual([f['choices'] for f in builder.spec(PLAN,['书名'])['fields']],[[],['在读','读完'],[]])
        fields=PLAN['fields']
        for raw,reason in ((None,'fields'),(dict(PLAN,fields='x'),'fields'),(dict(PLAN,title=''),'名称'),(dict(PLAN,title='<b>'),'名称'),(dict(PLAN,fields=[dict(label='a',kind='file')]),'类型'),
                           (dict(PLAN,fields=[fields[0],dict(label='状态',kind='select',choices=[])]),'逗号'),(dict(PLAN,fields=[fields[0],dict(label='状态',kind='select',choices='一样,一样')]),'2 到 12'),
                           (dict(PLAN,fields=[fields[0]]*2),'名称不同'),(dict(PLAN,fields=fields[:1]),'2 到 9'),(dict(PLAN,fields=fields[1:]),'书名'),
                           (dict(PLAN,fields=[dict(label='书名',kind='number'),fields[2]]),'text')):
            with self.subTest(reason=reason),self.assertRaisesRegex(ValueError,reason):
                builder.spec(raw,['书名'])
        self.assertIn(r'\u003c/script>',builder.render(dict(title='</script>',fields=[])))

    def test_a_rejected_design_is_revised(self):
        got=self.make(dict(PLAN,fields=PLAN['fields'][1:]),PLAN)
        self.assertEqual((got['status'],got['version'],got['revisions']['1']['passed']),('done',2,False))
        self.assertIn('缺少必需字段 书名',self.model.call_args.args[0])
        self.assertIn('读书记录',got['result'])
        self.assertIn('读书记录'.encode('unicode_escape').decode(),self.do('download',got['id'])['html'])
        project=zipfile.ZipFile(io.BytesIO(base64.b64decode(self.do('project',got['id'])['zip'])))
        self.assertEqual(json.loads(project.read('schema.json'))['title'],'读书记录')
        self.assertNotIn(b'localStorage.setItem',project.read('index.html'))

    def test_three_failures_end_the_work(self):
        def refuse(html,target=None):
            raise missions.Invalid('浏览器检查未通过 total')
        got=self.make(PLAN,PLAN,PLAN,check=refuse)
        self.assertEqual((got['status'],got['result'],self.model.call_count),('failed','浏览器检查未通过 total',3))
        with self.assertRaisesRegex(ValueError,'尚未完成'):
            self.do('download',got['id'])
        def missing(html,target=None):
            raise missions.Invalid('需要 Node.js')
        self.assertEqual((self.make(PLAN,check=missing)['status'],self.model.call_count),('failed',1))
        self.assertEqual(self.make(ValueError('没有模型'))['result'],'没有模型')

    def test_a_changed_template_is_not_delivered(self):
        got=self.make(PLAN)
        with patch.object(builder,'render',return_value='other'),self.assertRaisesRegex(ValueError,'重新生成'):
            self.do('download',got['id'])

    def test_the_browser_check_names_the_failed_step(self):
        def ran(code,out):
            return patch.object(builder.subprocess,'run',return_value=SimpleNamespace(returncode=code,stdout=out))
        with patch.object(builder.shutil,'which',return_value='node'),patch.object(builder.Path,'is_dir',return_value=True):
            with ran(0,b'PASS'):
                self.assertEqual(builder.check('<p>x</p>'),missions.digest('<p>x</p>'))
            for code,out,reason in ((1,b'edit','未通过 edit'),(0,b'','无法运行'),(1,b'Error: no chrome','无法运行')):
                with ran(code,out),self.assertRaisesRegex(ValueError,reason):
                    builder.check('x')
            with patch.object(builder.subprocess,'run',side_effect=subprocess.TimeoutExpired('node',50)),self.assertRaisesRegex(ValueError,'超时'):
                builder.check('x')
        with patch.object(builder.shutil,'which',return_value=None),self.assertRaisesRegex(ValueError,'需要 Node'):
            builder.check('x')

    def test_a_project_whose_own_check_fails_is_not_packed(self):
        page=builder.render(builder.spec(PLAN,['书名']))
        with patch.object(project_bundle.subprocess,'run',side_effect=subprocess.CalledProcessError(1,'check')),self.assertRaisesRegex(ValueError,'未打包'):
            project_bundle.bundle(page,PLAN)

    def test_a_small_page_is_checked_with_the_users_button(self):
        seen=[]
        def check(html,target=None):
            seen.append(target)
            if len(seen)==1:raise missions.Invalid('浏览器检查未通过 output')
            return missions.digest(html)
        got=self.make(PAGE,PAGE,check=check,interactive=True,accept=['加一','1'],fields=[])
        self.assertEqual((got['status'],seen,got['version']),('done',[['加一','1']]*2,2))
        self.assertIn('已验证点击「加一」显示「1」',got['result'])
        self.assertIn('sandbox="allow-scripts"',self.do('download',got['id'])['html'])
        with self.assertRaisesRegex(ValueError,'记录应用'):
            self.do('project',got['id'])
        with patch.object(webapp,'render',return_value='other'),self.assertRaisesRegex(ValueError,'重新生成'):
            self.do('download',got['id'])
        got=self.make(ValueError('x'),ValueError('x'),ValueError('x'),interactive=True,fields=[])
        self.assertEqual((got['status'],got['result']),('failed','请提供 html、css 和 js 三段源代码。'))

    def test_a_page_cannot_load_anything(self):
        for change,reason in ((dict(html='<img src=x>'),'基础控件'),(dict(html='<p onclick="x">a</p>'),'基础控件'),(dict(html='<input type="file">'),'基本输入'),(dict(html='a</script>'),'结束标签'),
                              (dict(css='@import "x";'),'CSS'),(dict(css='p{background:url(x)}'),'CSS'),(dict(css='</style>'),'CSS'),(dict(html=''),'CSS'),(dict(js=5),'三段')):
            with self.subTest(change=change),self.assertRaisesRegex(ValueError,reason):
                webapp.render(dict(PAGE,**change))
        page=webapp.render(dict(PAGE,css='<style>p{color:red}</style>',js='<script>let a=1</script>'))
        self.assertIn('p{color:red}',page)
        self.assertNotIn('&lt;style&gt;&lt;style&gt;',page)


if __name__=='__main__':
    unittest.main()
