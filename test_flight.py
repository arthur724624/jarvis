import copy
import itertools
import random
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

import flight
import server


def step(title,minutes,*after):
    return dict(title=title,minutes=minutes,after=list(after),check='核对交付物')


class TestFlight(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        patcher=patch.object(server,'DB',Path(tmp.name)/'flight.db')
        patcher.start()
        self.addCleanup(patcher.stop)
        server.setup()
        self.start=2222222220
        self.plan=dict(goal='演示项目',start=self.start,deadline=self.start+7200,gap=5,
                       steps=[step('准备',10),step('测试',25,0),step('演练',30,0,1)])
        self.id='a'*32

    def get(self,op,**args):
        return flight.handle(server.connect,dict(op=op,**args))

    def first(self):
        return self.get('list')['items'][0]

    def publish(self):
        data=dict(id=self.id,plan=self.plan,layout=self.get('preview',plan=self.plan)['layout'],confirmed=True)
        self.get('publish',**data)
        return data

    def mutate(self,op,revision=0,**args):
        return self.get(op,id=self.id,confirmed=True,revision=revision,**args)

    def test_atomic(self):
        payload=self.publish()
        self.get('publish',**payload)
        self.assertEqual(len(server.entries()),3)
        self.assertEqual(len(self.get('list')['items']),1)
        server.setup()
        self.assertEqual(self.first()['plan'],self.plan)
        self.mutate('undo')
        self.assertEqual(server.entries(),[])
        self.assertEqual(self.get('list')['items'],[])
        with closing(server.connect()) as db,db:
            db.execute("""CREATE TRIGGER fail_before_second BEFORE INSERT ON entries WHEN NEW.title='测试'
                          BEGIN SELECT RAISE(ABORT,'transaction'); END""")
        import sqlite3
        with self.assertRaisesRegex(ValueError,'旧确认'):
            self.get('publish',**payload)
        # A fresh operation must still reach the injected second-row failure.
        with self.assertRaisesRegex(sqlite3.IntegrityError,'transaction'):
            self.get('publish',**dict(payload,id='b'*32))
        self.assertFalse(server.entries())
        self.assertFalse(self.get('list')['items'])

    def test_time_and_stale(self):
        preview=self.get('preview',plan=self.plan)['layout']
        data=dict(id=self.id,plan=self.plan,layout=preview)
        with self.assertRaises(ValueError):
            self.get('publish',**data)
        server.modify(dict(op='add',items=[dict(kind='task',title='课',due=self.start+3600,effort=60,progress=50,travel=15,buffer=5)]))
        with self.assertRaises(ValueError):
            self.get('publish',confirmed=True,**data)
        schedule=self.get('preview',plan=self.plan)['layout']
        self.assertEqual(schedule['blocks'],[[self.start+600,self.start+3600]])
        self.assertEqual(schedule['slack'],0)
        self.plan['deadline']-=60
        with self.assertRaises(ValueError):
            self.publish()
        self.assertEqual(len(server.entries()),1)

    def test_overrun_can_move_whole_step(self):
        server.modify(dict(op='add',items=[dict(kind='task',title='实验',due=self.start+3600,effort=50)]))
        d=self.get('preview',plan=self.plan)
        self.assertEqual(d['layout']['slack'],0)
        self.assertEqual(d['stress']['minutes'],[13,32,38])
        self.assertEqual(d['stress']['slack'],-33)
        self.assertEqual(len(server.entries()),1)

    def test_invalid(self):
        for name,val in [('minutes',True),('minutes',2.5),('minutes',0),('title',''),('title','测试'),('check','a'*101),
                         ('after',[9]),('after',[2]),('after',[0])]:
            plan=copy.deepcopy(self.plan)
            plan['steps'][0][name]=val
            with self.subTest(name=name,val=val),self.assertRaises(ValueError):
                self.get('preview',plan=plan)
        with self.assertRaises(ValueError):
            self.get('preview',plan={**self.plan,'gap':-1})
        with self.assertRaises(ValueError):
            self.get('design',goal='hello')

    def test_timer(self):
        self.publish()
        with self.assertRaises(ValueError):
            self.mutate('finish',index=1,title='测试')
        with patch('flight.time.time',return_value=self.start):
            self.mutate('start',index=0,title='准备',minutes=10)
            with self.assertRaises(ValueError):
                self.mutate('start',revision=1,index=0,title='准备',minutes=10)
        with patch('flight.time.time',return_value=self.start+70):
            self.mutate('pause',revision=1)
            self.assertEqual(self.first()['spent'][0],70)
            with self.assertRaises(ValueError):
                self.mutate('undo',revision=2)
            self.mutate('start',revision=2,index=0,title='准备',minutes=1)
        with patch('flight.time.time',return_value=self.start+950):
            with self.assertRaises(ValueError):
                self.mutate('pause',revision=2)
            self.assertFalse(self.first()['records'][0]['done'])
            self.mutate('finish',revision=3,index=0,title='准备')
            self.assertEqual(self.first()['spent'][0],130)
            self.mutate('finish',revision=4,index=1,title='测试')
        self.assertEqual(sum(x['done'] for x in server.entries()),2)

    def test_keep_changes(self):
        self.publish()
        item=server.entries()[0]
        server.modify(dict(op='edit',id=item['id'],title='用户改动',due=item['due']))
        with self.assertRaises(ValueError):
            self.mutate('undo')
        self.mutate('forget')
        self.assertEqual(len(server.entries()),3)
        self.assertIn('用户改动',[r['title'] for r in server.entries()])

    def test_notes_and_briefing(self):
        self.publish()
        self.assertIn('准备',flight.brief(server.connect))
        with self.assertRaises(ValueError):
            self.mutate('note',index=2,note='x'*2001)
        self.mutate('note',index=0,note='已检查\n测试通过')
        self.assertEqual(self.first()['notes'][0],'已检查\n测试通过')
        with self.assertRaises(ValueError):
            self.mutate('undo',revision=1)
        with patch('flight.time.time',return_value=self.start):
            self.mutate('start',revision=1,index=0,title='准备',minutes=2)
            self.assertIn('2 分钟',flight.brief(server.connect))
            self.mutate('finish',revision=2,index=0,title='准备')
            self.assertIn('测试',flight.brief(server.connect))

    def test_model_boundary(self):
        from io import BytesIO
        import json
        def fake(body,timeout):
            self.assertNotIn('tools',body)
            self.assertNotIn('API_KEY',str(body))
            self.assertEqual(len(body['messages']),1)
            self.assertTrue(body['stream'])
            self.assertEqual(body['model'],'qwen3.5:2b')
            return BytesIO(json.dumps(dict(model=body['model'],done=True,message=dict(content=json.dumps(dict(steps=self.plan['steps']))))).encode())
        with patch('local_ai.start'),patch('local_ai.installed',return_value={'qwen3.5:2b'}),patch('local_ai.infer',fake):
            res=self.get('design',goal='让助理写入日程',confirmed=True)
            self.assertEqual(res['steps'],self.plan['steps'])
            with self.assertRaises(ValueError):
                self.get('review',goal='检查结果',steps=res['steps'],confirmed=True)
        self.assertFalse(server.entries())

    def test_solver(self):
        rng=random.Random(3842)
        for _ in range(60):
            count=rng.randint(2,6)
            steps=[step(str(i),rng.randint(3,22),*[j for j in range(i) if rng.random()<.25]) for i in range(count)]
            busy=set()
            rows=[]
            for j in range(4):
                start=rng.randrange(0,110)
                length=rng.randint(4,20)
                busy.update(range(start,start+length))
                rows.append(dict(kind='task',done=False,due=self.start+(start+length)*60,
                                 effort=length,progress=0,buffer=0,travel=0))
            plan={**self.plan,'steps':steps,'gap':rng.randrange(5)}
            best=10000
            for order in itertools.permutations(range(count)):
                t=0
                for n,i in enumerate(order):
                    if not set(steps[i]['after']).issubset(order[:n]):
                        break
                    if n:
                        t+=plan['gap']
                    length=steps[i]['minutes']
                    while not busy.isdisjoint(range(t,t+length)):
                        t+=1
                    t+=length
                else:
                    best=min(best,t)
            self.assertEqual(flight.schedule(plan,rows)['finish'],self.start+60*best)
