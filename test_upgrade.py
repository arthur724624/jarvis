"""Regression tests use synthetic entries and never invoke external services."""
from contextlib import closing
from pathlib import Path
from unittest.mock import patch,Mock
import unittest
import threading
import tempfile
import json
import time

import agents
import server
import local_ai
import dialogue
import planner
import traffic
import reasoning


def wait(pool):
    for _ in range(500):
        if pool.handle({'op':'count'})['active']==0:
            return pool.handle({})['jobs'][0]
        time.sleep(.01)
    raise AssertionError('worker did not finish')


class Upgrade(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        db=patch.object(server,'DB',Path(tmp.name)/'unit.db')
        db.start()
        self.addCleanup(db.stop)
        server.setup()

    def test_tier(self):
        for text in ('等我说可以了再打开计算器','帮我打开之前用的那个','我只是想知道打开记事本会怎么样',
                     'Open Word only after I confirm','Buka yang saya guna semalam','Tunggu saya buka Teams'):
            with self.subTest(text=text):
                self.assertFalse(planner.candidates(text))
        self.assertEqual(planner.tier('查内存'),'rules')
        self.assertEqual(planner.tier('检查内存，然后打开画图'),'deep')
        self.assertEqual(planner.tier('打开画图'),'fast')
        self.assertEqual(planner.tier('不要打开画图'),'guard')

    def test_service_fallback(self):
        with patch.object(local_ai,'_scheduled',True),patch.object(local_ai,'_accelerator',None),\
                patch.object(local_ai,'resources',return_value=(512,37)),patch.object(local_ai,'endpoint') as basic,\
                patch.object(local_ai.subprocess,'Popen') as spawn:
            local_ai.infer({'model':local_ai.MODEL},5)
            local_ai.infer({'model':local_ai.DEEP_MODEL},5)
            self.assertEqual(basic.call_count,2)
            spawn.assert_not_called()

    def test_shared_review(self):
        calls=[]
        both=threading.Barrier(2)
        def chat(data):
            calls.append(data)
            self.assertTrue(data['document'])
            self.assertFalse(data['tools'] or data['history'] or data['share'])
            if '交叉核对' in data['text']:
                self.assertIn('技术建议',data['text'])
                self.assertIn('用户体验建议',data['text'])
                yield dict(text='分歧，请验证')
            else:
                both.wait(2)
                yield dict(text='技术建议' if data['assistant']=='friday' else '用户体验建议')
        pool=agents.Queues(chat,None,connect=server.connect)
        item=dict(op='add',role='jarvis',kind='team',text='分析方案',confirmed=True,persist=True)
        with self.assertRaises(ValueError):
            pool.handle(dict(item,share=True))
        pool.handle(item)
        job=wait(pool)
        self.assertEqual(job['status'],'done')
        self.assertEqual(job['review'],'分歧')
        self.assertEqual(len(calls),3)
        again=agents.Queues(chat,None,connect=server.connect)
        self.assertEqual(again.handle({})['jobs'][0]['result'],job['result'])
        again.handle(dict(op='clear',role='jarvis'))
        self.assertEqual(agents.Queues(chat,None,connect=server.connect).jobs,[])

    def test_resume_requires_confirmation(self):
        job=dict(id='example',text='check',role='friday',status='running',kind='health',persist=True,
                 project='',share=False,log=[],mode='fast')
        with closing(server.connect()) as db,db:
            db.execute('INSERT INTO agent_jobs VALUES(?,?)',(job['id'],json.dumps(job)))
        report=Mock(return_value='OK')
        pool=agents.Queues(None,report,connect=server.connect)
        self.assertEqual(pool.jobs[0]['status'],'paused')
        with self.assertRaises(ValueError):
            pool.handle(dict(op='resume',id='example'))
        report.assert_not_called()
        pool.handle(dict(op='resume',id='example',confirmed=True))
        self.assertEqual(wait(pool)['result'],'OK')
        report.assert_called_once()

    def test_lesson_retry(self):
        server.modify(dict(op='add',items=[dict(kind='memory',category='procedure',owner=r,title='检查日志 '+r)
                                           for r in agents.ROLES]))
        calls=[]
        def chat(d):
            calls.append(d.copy())
            if d['mode']=='deep':
                raise OSError('offline')
            yield dict(text='done')
        pool=agents.Queues(chat,None,connect=server.connect)
        pool.handle(dict(op='add',text='检查日志',role='friday',deep=True,share=True))
        result=wait(pool)
        self.assertEqual([r['mode'] for r in calls],['deep','fast'])
        self.assertIn('检查日志 friday',calls[-1]['text'])
        self.assertNotIn('检查日志 jarvis',calls[-1]['text'])
        self.assertEqual(result['result'],'done')
        self.assertFalse(agents.Queues(None,None,connect=server.connect).jobs)

    def test_stream(self):
        session=dialogue.Session(lambda _:iter([{'text':'好。'},{'text':'第二句'}]),None,None,Mock(),None)
        session.cancel(1)
        output=[]
        self.assertEqual(session.reply('你好',1,output.append)['text'],'第二句')
        self.assertEqual(output,['好。'])
        session.reply('打开计算器',1)
        session.cancel(2,True)
        session.reply('确认执行',2)
        self.assertTrue(session.history)
        session.action.assert_not_called()

    def test_deadline(self):
        text='已知任务需45分钟，截止是下午3点。最迟几点开始？只用一句话。'
        self.assertIn('14:15',reasoning.solve(text)[1])
        self.assertIn('14:15',reasoning.solve('截止下午三点半，任务需一小时十五分钟，最晚几点开始')[1])
        self.assertIn('前一天 23:25',reasoning.solve('截止00:10，任务需45分钟，最晚何时开始')[1])
        self.assertIsNone(reasoning.latest_start('任务需30分钟，还要等20分钟，截止下午3点，最迟几点开始'))
        self.assertIsNone(reasoning.latest_start('任务需30分钟，截止3点，最迟几点开始'))
        pool=agents.Queues(lambda _:iter([dict(text='17:15')]),None)
        pool.handle(dict(op='add',kind='team',text=text,role='jarvis',confirmed=True))
        self.assertTrue(wait(pool)['result'].startswith('最迟 14:15'))

    def test_trips(self):
        now=int(time.time())
        row=dict(id=1,kind='task',due=now+3600,done=False,buffer=5,title='class')
        watcher=traffic.Trips(lambda:[row])
        request=dict(op='query',origin='start',destination='end',id=1,parking=3,walk=2,rain=15,
                     key='x'*24,watch=True)
        with patch.object(traffic,'drive',return_value=(25,20)) as lookup:
            with self.assertRaises(ValueError):
                watcher.handle(request)
            lookup.assert_not_called()
            result=watcher.handle(dict(request,confirmed=True))
            self.assertEqual(result['leave'],now+600)
            self.assertNotIn('start',str(result))
            self.assertNotIn(request['key'],str(result))
            inform=Mock()
            watcher.watches[1]['next']=now
            lookup.return_value=(35,20)
            watcher.tick(inform)
            watcher.tick(inform)
            inform.assert_called_once()
            self.assertFalse(watcher.watches)
            self.assertEqual(traffic.minutes('60.05s'),2)

    def test_multistep_arguments(self):
        from datetime import datetime
        def app(value):
            return dict(function=dict(name='open_app',arguments={'app':value}))
        text='打开 Word，然后检查内存，提醒我打开 Excel'
        calls=[app('Excel'),dict(function=dict(name='check_performance',arguments={})),
               dict(function=dict(name='set_reminder',arguments={'title':'打开 Excel'}))]
        self.assertEqual(planner.assemble(text,planner.candidates(text),datetime.now(),calls,None)['tool'],'incomplete')

    def test_incomplete_malay(self):
        from datetime import datetime
        now=datetime(2026,12,25,10)
        text='Ingatkan saya dalam dua jam kemudian buka Outlook'
        calls=[dict(function=dict(name='set_reminder',arguments={'title':'Buka Outlook'}))]
        extra=dict(function=dict(name='open_app',arguments={'app':'Outlook'}))
        result=planner.assemble(text,planner.candidates(text),now,calls,lambda *args:[extra])
        self.assertEqual(result['steps'][0]['title'],'')
        self.assertEqual(result['steps'][0]['due'],int(now.timestamp())+7200)
        self.assertEqual(result['steps'][1]['query'],'Outlook')
        self.assertEqual(planner.scoped_title('五分钟后通知我保存','打开记事本'),'保存')
