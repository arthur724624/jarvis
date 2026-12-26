"""Offline P0-P2 checks. Uses a temporary SQLite database and synthetic fixtures."""
from pathlib import Path
import tempfile
import time
import threading
import unittest
from unittest.mock import Mock,patch
from datetime import datetime

import agents
import missions
import personal
import planner
import research
import reasoning
import server
import builder
import webapp
import learning
import local_ai


def wait(queue):
    for _ in range(500):
        if not queue.handle({'op':'count'})['active']:
            return queue.handle({})['jobs'][0]
        time.sleep(.02)
    raise AssertionError('worker timed out')


class LocalFeatures(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        db=patch.object(server,'DB',Path(tmp.name)/'test.db')
        db.start()
        self.addCleanup(db.stop)
        server.setup()

    def test_pause_restart_correct_download(self):
        queue=agents.Queues(None,None,connect=server.connect)
        started,release=threading.Event(),threading.Event()
        solve=missions.solve
        def slow(rows):
            started.set()
            release.wait(5)
            return solve(rows)
        task=dict(op='add',kind='timetable',role='jarvis',text='UTAR 课表',source=missions.EXAMPLE,persist=True)
        with self.assertRaises(ValueError):
            queue.handle(task)
        with patch.object(missions,'solve',slow):
            job=queue.handle(dict(task,confirmed=True))['jobs'][0]
            self.assertTrue(started.wait(5))
            queue.handle(dict(op='pause',id=job['id']))
            release.set()
            paused=wait(queue)
        self.assertEqual(paused['status'],'paused')
        self.assertEqual(paused['completed'],['courses','candidate','solution'])
        q=agents.Queues(None,None,connect=server.connect)
        with patch.object(missions,'solve',side_effect=AssertionError),patch.object(missions,'parse',side_effect=AssertionError):
            q.handle(dict(op='resume',id=job['id'],confirmed=True))
            done=wait(q)
        self.assertEqual(done['status'],'done')
        self.assertIn('周二',done['result'])
        self.assertIn('回溯',done['lesson'])
        self.assertFalse(server.entries())
        self.assertIn('我的周课表',q.handle(dict(op='download',id=job['id']))['html'])
        q.jobs[0]['checks']['verify']['value']='modified'
        with self.assertRaises(missions.Invalid):
            q.handle(dict(op='download',id=job['id']))

    def test_unexpected_shutdown(self):
        queue=agents.Queues(None,None,connect=server.connect)
        job=dict(id='demo',role='friday',status='running',persist=True,log=[],kind='timetable',source=missions.EXAMPLE)
        missions.checkpoint(job,'courses','步骤',lambda:missions.parse(job['source']),queue.snapshot)
        restored=agents.Queues(None,None,connect=server.connect).handle({})['jobs'][0]
        self.assertEqual((restored['status'],restored['completed']),('paused',['courses']))

    def test_pause_at_initial_review(self):
        q=agents.Queues(None,None,connect=server.connect)
        q.handle(dict(op='add',role='jarvis',kind='timetable',text='课表',source=missions.EXAMPLE,
                      confirmed=True,reviewFirst=True,persist=True))
        paused=wait(q)
        self.assertEqual(paused['status'],'paused')
        self.assertIn('冲突',paused['preview'])
        q=agents.Queues(None,None,connect=server.connect)
        q.handle(dict(op='resume',id=paused['id'],confirmed=True))
        self.assertEqual(wait(q)['status'],'done')

    def test_impossible_and_invalid(self):
        queue=agents.Queues(None,None)
        queue.handle(dict(op='add',kind='timetable',role='friday',text='课表',
                          source='\n'.join(missions.EXAMPLE.splitlines()[:2]),confirmed=True))
        job=wait(queue)
        self.assertEqual(job['status'],'failed')
        self.assertIn('无解',job['lesson'])
        self.assertNotIn('verify',job['completed'])
        with self.assertRaises(missions.Invalid):
            missions.parse('课程|1|22:30-25:15|A')
        html=missions.generate(missions.parse('</script>|周一|10:00-11:00|教室'))
        self.assertEqual(html.count('</script>'),1)

    def test_retry_resume_missing_only(self):
        reads=[]
        def read(key,_):
            reads.append(key)
            if key=='calendar' and reads.count(key)<3:
                raise OSError()
            return '已核对'
        queue=agents.Queues(lambda data:[dict(text='建议')],None,read)
        queue.handle(dict(op='add',role='jarvis',kind='workflow',text='准备考试',confirmed=True))
        job=wait(queue)
        self.assertEqual(job['status'],'partial')
        queue.handle(dict(op='resume',id=job['id'],confirmed=True))
        self.assertEqual(wait(queue)['status'],'done')
        self.assertEqual(reads,['calendar','calendar','schedule','calendar'])

    def test_sequence(self):
        self.assertEqual(planner.screen('帮我开发一个 UTAR 学生时间表系统')['code'],'N')
        self.assertEqual(planner.screen('明早九点提醒我打开课表')['code'],'R')
        self.assertEqual(planner.screen('帮我开记事本')['code'],'A')
        self.assertIn('前一天 23:15',reasoning.solve('依次车程40分钟、停车10分钟、步行5分钟，截止00:10，最晚几点出发')[1])
        self.assertIsNone(reasoning.sequence('依次车程约40分钟、停车10分钟，截止00:10，最晚几点出发'))

    def test_sources_partial_and_resume(self):
        data=dict(op='add',kind='research',text='solar',confirmed=True,role='jarvis')
        queue=agents.Queues(None,None)
        a=dict(title='Solar',body='solar',url='https://en.wikipedia.org/wiki/Solar',provider='Wikipedia')
        b=dict(title='Solar energy',body='2026',url='https://doi.org/10.1234/example',provider='Crossref')
        with self.assertRaises(ValueError):
            queue.handle(data)
        with patch.object(research,'search',side_effect=[[a,a],OSError(),[b]]) as search:
            queue.handle(dict(data,online=True))
            job=wait(queue)
            self.assertEqual(job['status'],'partial')
            resume=dict(op='resume',id=job['id'],confirmed=True)
            with self.assertRaises(ValueError):
                queue.handle(resume)
            queue.handle(dict(resume,online=True))
            result=wait(queue)
        self.assertEqual([c.args[0] for c in search.call_args_list],['wiki','crossref','crossref'])
        self.assertEqual(result['links'],[a['url'],b['url']])
        self.assertEqual(result['status'],'done')

    def test_crossref_detail(self):
        row=dict(doi='10.1234/1234',title='Solar',body='出版年 2026')
        detail=dict(DOI=row['doi'],title=['Solar'],published={'date-parts':[[2026]]})
        with patch.object(research,'fetch',return_value=dict(message=detail)):
            self.assertTrue(research.check_record(row))
            self.assertFalse(research.check_record(dict(row,title='Other')))

    def test_reviewed_experience(self):
        queue=agents.Queues(None,None,connect=server.connect)
        data=dict(role='jarvis',text='数据库课程',share=True,project='',log=[])
        self.assertFalse(queue.recall(data))
        server.modify(dict(op='add',items=[dict(title='经验 · 数据库课程回溯',kind='memory',category='procedure',owner='jarvis')]))
        self.assertTrue(queue.recall(data))
        self.assertFalse(queue.recall(dict(data,role='friday')))
        self.assertFalse(queue.recall(dict(data,share=False)))

    def test_prediction(self):
        now=int(datetime(2026,12,23,9,30).timestamp())
        for gap in (1,7):
            rows=[dict(kind='task',done=True,title='实验',due=now+1800-i*gap*86400) for i in (1,2,3)]
            self.assertFalse(personal.predict(rows[:2],now))
            self.assertEqual(personal.predict(rows,now)[0]['due'],now+1800)
            rows.append(dict(kind='task',done=False,title='实验',due=now+2100))
            self.assertFalse(personal.predict(rows,now))

    def test_mobile_transaction(self):
        new=dict(id=None,base=None,title='课本',due=None,done=False,cid='a'*32)
        def submit(*changes):
            return personal.merge(server.connect,dict(confirmed=True,changes=list(changes)))
        self.assertEqual(submit(new)['count'],1)
        with self.assertRaises(ValueError):
            submit(new)
        change=dict(new,id=server.entries()[0]['id'],base=['已修改',None,False],done=True,cid='b'*32)
        with self.assertRaises(ValueError):
            submit(dict(new,cid='c'*32),change)
        self.assertEqual(len(server.entries()),1)
        self.assertEqual(submit(dict(change,base=['课本',None,False]))['count'],1)
        self.assertTrue(server.entries()[0]['done'])
        with self.assertRaises(ValueError):
            submit(dict(new,cid='d'*32,command='not a task'))

    def test_home_allowlist_readback(self):
        hub=personal.Home('http://test','mock',['light.desk','fan.study','sensor.temp','lock.door'])
        hub.request=Mock()
        for device in ('lock.door','sensor.temp','light.unknown'):
            with self.assertRaises(ValueError):
                hub.handle(dict(device=device,op='turn_on',confirmed=True))
        with self.assertRaises(ValueError):
            hub.handle(dict(device='light.desk',op='turn_on'))
        hub.request.assert_not_called()
        hub.request.side_effect=[[],dict(entity_id='light.desk',state='on',attributes={'brightness':128})]
        self.assertTrue(hub.handle(dict(device='light.desk',op='turn_on',level=50,confirmed=True))['verified'])
        hub.request.side_effect=[[]]+[dict(entity_id='fan.study',state='on')]*3
        with patch.object(personal.time,'sleep'):
            self.assertFalse(hub.handle(dict(device='fan.study',op='turn_off',confirmed=True))['verified'])

    def test_adaptive_models(self):
        names={local_ai.MODEL,local_ai.DEEP_MODEL,local_ai.EXPERT_MODEL}
        self.assertEqual(local_ai.capacity(names,2400,[]),local_ai.MODEL)
        self.assertEqual(local_ai.capacity(names,5800,[]),local_ai.DEEP_MODEL)
        self.assertEqual(local_ai.capacity(names,9300,[]),local_ai.EXPERT_MODEL)
        self.assertEqual(local_ai.capacity(names,6000,[],4096),local_ai.EXPERT_MODEL)
        self.assertEqual(local_ai.capacity(names-{local_ai.EXPERT_MODEL},11900,[]),local_ai.DEEP_MODEL)
        seen=[]
        def model(body):
            seen.append(body['model'])
            if body['model']==local_ai.EXPERT_MODEL:
                raise ValueError()
            yield dict(text='4B response')
        with patch.object(server,'generate',model),patch.object(local_ai,'choose',return_value=local_ai.EXPERT_MODEL):
            result=list(server.chat(dict(text='Explain a project',mode='deep',review=False)))
            self.assertEqual(seen,[local_ai.EXPERT_MODEL,local_ai.DEEP_MODEL])
            self.assertEqual(result[-1]['text'],'4B response')

    def test_adaptation_boundaries(self):
        job=dict(id='id',kind='analysis',role='friday',mode='fast',text='测试代码',status='done')
        learning.save(server.connect,job)
        self.assertFalse(learning.handle(server.connect,{})['groups'])
        learning.handle(server.connect,dict(op='on',confirmed=True))
        for i in range(2):
            learning.save(server.connect,dict(job,id=str(i)),'bad')
        learning.save(server.connect,job,'steps')
        learning.save(server.connect,job)
        hints=learning.advice(server.connect,'friday','程序代码')
        self.assertTrue(hints['deepen'])
        self.assertIn('步骤',hints['style'])
        self.assertEqual(hints['verified'],0)
        self.assertFalse(learning.advice(server.connect,'jarvis','程序代码')['style'])
        learning.handle(server.connect,dict(op='off',confirmed=True))
        self.assertEqual(learning.advice(server.connect,'friday','程序代码'),{})
        self.assertFalse(learning.handle(server.connect,dict(op='clear',confirmed=True))['groups'])

    def test_scoped_phone(self):
        server.modify(dict(op='add',items=[dict(kind='memory',title='private'),dict(kind='task',title='A'),dict(kind='task',title='B')]))
        rows=personal.snapshot(server.connect,[1,2])
        self.assertEqual(rows,[dict(id=2,title='A',done=False,due=None)])
        with self.assertRaises(ValueError):
            personal.snapshot(server.connect,list(range(1,60)))

    def test_evidence(self):
        papers=dict(resultList=dict(result=[dict(source='MED',id='123',title='Energy',abstractText='Solar cells convert light. Introduction.')]))
        with patch.object(research,'fetch',return_value=papers):
            items=research.search('papers','solar')
        report=research.compare('solar',items)
        evidence=[dict(source=1,quote='Solar cells',point='useful'),dict(source=2,quote='Invented',point='not cited')]
        with patch.object(local_ai,'structured',return_value=({'observations':evidence},'test')):
            self.assertNotIn('not cited',research.summarize('solar',report))
            evidence[0]['quote']='Invented'
            with self.assertRaises(ValueError):
                research.summarize('solar',report)

    def test_builder_repairs(self):
        plan=dict(title='表单',fields=[dict(label='标题',kind='text'),dict(label='金额',kind='number')])
        job=dict(status='running',text='记账',fields=['金额'],log=[])
        with patch.object(local_ai,'structured',side_effect=[({},'model'),(plan,'model'),(plan,'model')]) as llm,\
                patch.object(builder,'check',side_effect=[missions.Invalid('layout'),missions.digest(builder.render(builder.spec(plan,[])))]):
            self.assertIn('第 3 版',builder.run(job,lambda j:None))
            self.assertIn('layout',llm.call_args.args[0])
        job['status']='done'
        self.assertIn('localStorage',builder.artifact(job))

    def test_generated_code_boundaries(self):
        for html,js in [('<iframe></iframe>',''),('<button onclick="foo()">X</button>',''),('<p>Test</p>','fetch("external")')]:
            with self.assertRaises(missions.Invalid):
                webapp.render(dict(html=html,css='',js=js))
        self.assertIn('sandbox="allow-scripts"',webapp.render(dict(html='<p>test</p>',css='',js='')))
        self.assertIn('function add',webapp.render(dict(html='<p>test</p>',css='',js='function add(x){return x+1}')))
        with self.assertRaises(missions.Invalid):
            webapp.render(dict(html='<p>test</p>',css='',js='new Function("return 1")()'))

    def test_web_repair_after_bad_click(self):
        job=dict(status='running',interactive=True,accept=['Click','ok'],log=[],text='clicker')
        draft=dict(html='<button>Click</button>',css='',js='')
        good=dict(draft,js="document.querySelector('button').onclick=function(){this.textContent='ok'}")
        with patch.object(local_ai,'structured',side_effect=[(draft,'mock'),(good,'mock')]) as llm,\
             patch.object(builder,'check',side_effect=[missions.Invalid('output'),missions.digest(webapp.render(good))]):
            self.assertIn('第 2 版',builder.run(job,lambda j:None))
            self.assertIn('output',llm.call_args.args[0])
            self.assertEqual(job['revisions']['1']['reason'],'output')
            self.assertTrue(job['revisions']['2']['passed'])
        job['status']='done'
        self.assertEqual(builder.artifact(job),webapp.render(good))


if __name__=='__main__':
    unittest.main()
