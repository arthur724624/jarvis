"""Offline regressions. Use synthetic samples, temporary data and no system controls."""
from contextlib import closing
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import Mock,patch

import agents
import awareness
import dialogue
import local_ai
import pulse
import server
import speech_bridge


class Integration(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        db=patch.object(server,'DB',Path(folder.name)/'db')
        db.start()
        self.addCleanup(db.stop)
        server.setup()

    def test_age(self):
        server.modify({'op':'add','items':[dict(kind='memory',title='Test',owner='friday')]})
        row=server.entries()[0]
        self.assertGreater(row['reviewed'],0)
        with closing(server.connect()) as db,db:
            db.execute('UPDATE entries SET reviewed=0')
        server.setup()
        self.assertEqual(server.entries()[0]['reviewed'],0)
        server.modify(dict(op='edit',id=row['id'],kind='memory',title='Reviewed',owner='friday'))
        self.assertGreater(server.entries()[0]['reviewed'],0)

    def test_scope(self):
        calls=[]
        def chat(data):
            calls.append(data)
            yield dict(text='Sample reply')
        session=dialogue.Session(chat,Mock(),Mock(),Mock(),Mock())
        session.cancel(1,role='friday')
        session.reply('Tell me a story',1)
        self.assertEqual(calls[0]['assistant'],'friday')
        session.reply('打开计算器',1)
        session.cancel(2,True,'jarvis')
        session.reply('确认执行',2)
        session.action.assert_not_called()
        self.assertEqual(session.history,[])
        session.read_only=True
        self.assertIn('只读',session.reply('打开计算器',2)['text'])
        self.assertIsNone(session.pending)

    def test_team(self):
        calls=[]
        def chat(data):
            calls.append(data)
            self.assertFalse(data['tools'] or data['share'])
            self.assertLessEqual(len(data['text']),2200)
            yield dict(text='一致'+'x'*900)
        report=Mock(return_value='CPU=47 '+'s'*640)
        job=dict(role='friday',text='分析电脑状态'+'a'*1100,mode='fast',status='running',resources=True)
        result=agents.collaborate(job,chat,report=report)
        self.assertEqual(len(calls),3)
        self.assertTrue(all('CPU=47' in d['text'] for d in calls))
        self.assertIn('CPU=47',result)
        job['checks']['sample']['at']-=3600
        agents.collaborate(job,chat,report=report)
        self.assertEqual(len(calls),6)
        report.assert_called_with('health')

    def test_focus(self):
        a=awareness.Advisor(server.connect,lambda:[],lambda:{})
        t=1800000000
        with patch.object(awareness,'foreground',return_value=dict(state='编程')) as fg:
            self.assertFalse(a.advise({},t,False,[]))
            fg.assert_not_called()
            self.assertFalse(a.advise({},t,True,[]))
            self.assertTrue(a.advise({},t+601,True,[]))
            self.assertFalse(a.advise({},t+602,True,[]))
            fg.return_value=dict(state='游戏')
            self.assertFalse(a.advise({},t+603,True,[]))

    def test_plan(self):
        def item(id,due,**more):
            return dict(kind='task',title=str(id),done=False,due=due*60,id=id,**more)
        rows=[item(1,120,effort=180,progress=50),item(2,45,travel=15),item(3,60,travel=20),
              item(4,150),item(5,1500,effort=500)]
        plan=awareness.day_plan(rows,0)
        self.assertEqual([(x['start']//60,x['end']//60) for x in plan['slots']],[(0,30),(60,120)])
        self.assertEqual(plan['missing'],1)
        self.assertIn('重叠',plan['warnings'][0])
        rows[0]['effort']=200
        self.assertIn('10 分钟',awareness.day_plan(rows,0)['warnings'][-1])

    def test_speech_limits(self):
        for data in [dict(op='decode',pcm='abc!'),dict(op='decode',pcm='QQ=='),dict(op='exec')]:
            with self.assertRaises(ValueError):
                speech_bridge.request(data)

    def test_stream(self):
        def fake(body):
            yield dict(text='private')
            yield dict(done=True,_timing={'rate':7})
        self.addCleanup(pulse.samples.clear)
        data=list(pulse.track(dict(model=local_ai.MODEL),fake,True))
        self.assertEqual(data[-1],dict(done=True))
        result=pulse.report(dict(ram=90),1)
        self.assertTrue(result['tips'])
        self.assertNotIn('private',str(result))
        self.assertTrue(result['recent'][-1]['voice'])
        stream=pulse.track(dict(model=local_ai.MODEL),fake)
        next(stream)
        stream.close()
        self.assertFalse(pulse.running)

    def timed(self,**fields):
        pulse.samples.append(dict(dict(model=local_ai.DEEP_MODEL,first=900,queue=0),**fields))

    def test_the_report_names_what_slows_the_answer(self):
        def tips(**stats):
            return ''.join(pulse.report(dict(dict(ram=84,cpu=84),**stats),0)['tips'])
        with patch.object(pulse,'samples',[]),patch.dict(pulse.failures,clear=True),patch.object(pulse,'waiting',[]):
            self.assertIn('还没有本地回答计时',pulse.spoken_report({}))
            for fields in (dict(queue=800,load=1500,rate=5),{},dict(rate=0)):
                self.timed(**fields)
                self.assertEqual(tips(),'')
            self.assertEqual(tips(ram=85),'内存紧张，先暂停大型构建或关闭闲置应用。')
            self.assertIn('处理器负载较高',tips(cpu=85))
            for change,text in ((dict(queue=801),'有推理排队'),(dict(load=1501),'加载超过 1.5 秒'),(dict(rate=4.9),'低于每秒 5 个')):
                with self.subTest(change=change):
                    self.timed(**change)
                    self.assertIn(text,tips())
            self.assertIn('首字约 0.9 秒',pulse.spoken_report(dict(cpu=3,ram=4)))
            self.assertNotIn('冷却',tips())
            for reason,text in (('access','清单访问被拒'),('timeout','请求超时'),('http500','服务 HTTP 500'),('other','请求失败')):
                pulse.failures[local_ai.MODEL]=(3,time.monotonic()+30,reason)
                self.assertIn(local_ai.MODEL+' · '+text,tips())
            pulse.failures[local_ai.MODEL]=(3,time.monotonic()-1,'timeout')
            self.assertNotIn('请求超时',tips())

    def test_three_slow_answers_count_as_constrained(self):
        with patch.object(pulse,'samples',[]),patch.object(pulse,'waiting',[]):
            for first in (5001,5001):
                self.timed(first=first)
            self.timed(model=local_ai.MODEL,first=9000)
            self.timed(first=None)
            self.assertFalse(pulse.constrained(local_ai.DEEP_MODEL))
            self.timed(first=5001)
            self.assertTrue(pulse.constrained(local_ai.DEEP_MODEL))
            self.timed(first=5000)
            self.assertFalse(pulse.constrained(local_ai.DEEP_MODEL))
            pulse.waiting.append(1)
            self.assertTrue(pulse.constrained(local_ai.DEEP_MODEL))

    def test_priority(self):
        order=[]
        def run(voice):
            with pulse.slot(local_ai.MODEL,voice):
                order.append(voice)
        with pulse.slot(local_ai.MODEL):
            jobs=[threading.Thread(target=run,args=(flag,)) for flag in (False,True)]
            for j in jobs:
                j.start()
            for _ in range(100):
                if len(pulse.waiting)==2:
                    break
                time.sleep(.01)
        for j in jobs:
            j.join(2)
        self.assertEqual(order,[True,False])
