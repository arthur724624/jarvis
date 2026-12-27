"""Round 4/5 regressions. No live model, devices or personal data."""
from unittest.mock import Mock,patch
import unittest
import agents,local_ai as ai,server,pulse,missions
import test_round2


class Inference(unittest.TestCase):
    def test_access_breaker(self):
        with patch.object(pulse,'failures',{}),patch.object(pulse.time,'monotonic',return_value=100) as tick,patch.object(server,'_stream_model',side_effect=ai.AccessDenied) as send:
            body=dict(model=ai.DEEP_MODEL)
            for _ in range(2):
                with self.assertRaises(ai.AccessDenied):
                    list(server._generate(body))
            self.assertEqual(send.call_count,1)
            pulse.ready(ai.MODEL)
            with patch.object(ai,'installed',return_value={ai.MODEL,ai.DEEP_MODEL}),patch.object(ai,'inventory',return_value=(6500,[],0)),patch.object(ai,'_last_choice',(None,0)):
                self.assertEqual(ai.choose(),ai.MODEL)
            tick.return_value+=61
            pulse.ready(ai.DEEP_MODEL)

    def test_cancel_review(self):
        with patch.object(ai,'choose',return_value=ai.DEEP_MODEL),patch.object(server,'generate',side_effect=[[dict(text='draft')],pulse.Cancelled()]):
            with self.assertRaises(pulse.Cancelled):
                list(server.local_chat(dict(text='review',isolated=True,mode='deep')))

    def test_owner_before_route(self):
        with patch.object(server.semantic,'search',return_value=dict(refs=[dict(title='title',body='note')],mode='关键词')) as search,patch.object(server,'generate',return_value=[dict(text='result')]):
            list(server.local_chat(dict(text='debug python',assistant='jarvis',share=True,team=True,mode='fast',isolated=True)))
            self.assertEqual(search.call_args.kwargs['role'],'jarvis')

    def test_stale_dependency(self):
        job=dict(text='复查电脑性能',status='running',share=False,log=[],role='friday',mode='fast')
        chat=lambda _: iter([dict(text='summary')])
        agents.run_workflow(job,chat,lambda k,j:'good')
        job['checks']['health']['at']-=80
        collect=Mock(side_effect=OSError)
        agents.run_workflow(job,chat,collect)
        self.assertNotIn('health',job['checks'])
        self.assertNotIn('recheck',job['checks'])
        self.assertEqual(job['graph']['recheck']['state'],'blocked')
        self.assertIn('复查资源',job['missing'])
        self.assertEqual(collect.call_count,2)
        agents.run_workflow(job,chat,lambda k,j:'recovered')
        self.assertFalse(job['missing'])

    def test_truncated_stream(self):
        import io
        for frame in [b'{"done":true}\n',b'{"message":{"content":"x"},"done":true,"eval_duration":"bad"}\n']:
            with patch.object(ai,'start'),patch.object(server,'open_model',return_value=io.BytesIO(frame)),self.assertRaises(ValueError):
                list(server._stream_model(dict(model=ai.MODEL)))

    def test_voice_stream_before_completion(self):
        seen=[]
        def stream(body):
            seen.append(body['model'])
            yield dict(text='第一句。')
            seen.append('next')
            raise ValueError('interrupted')
        with patch.object(ai,'choose',return_value=ai.DEEP_MODEL),patch.object(server,'generate',stream),patch.object(server,'_generate',stream):
            reply=server.local_chat(dict(text='分析这个项目',mode='deep',review=False,isolated=True,voice=True))
            token=next(p for p in reply if p.get('text'))
            self.assertEqual(token['text'],'第一句。')
            self.assertEqual(seen,[ai.DEEP_MODEL])
            with self.assertRaises(ValueError):
                list(reply)
            self.assertEqual(seen,[ai.DEEP_MODEL,'next'])
            self.assertFalse(pulse.running)

    def test_refresh_sensitive_steps(self):
        job=dict(text='准备课程',status='running',share=True,log=[],role='jarvis',mode='fast')
        chat=lambda _: iter([dict(text='summary')])
        agents.run_workflow(job,chat,lambda k,j:'已删除的旧记录' if k in ('knowledge','memory') else 'ok')
        collect=Mock(return_value='')
        result=agents.run_workflow(job,chat,collect)
        self.assertNotIn('已删除的旧记录',result)
        self.assertEqual([c.args[0] for c in collect.call_args_list],['memory','knowledge'])


class Collaboration(test_round2.Fixture):
    def test_recover_peer(self):
        from test_upgrade import wait
        calls=[]
        def chat(d):
            role=d['assistant']
            step='review' if '交叉核对' in d['text'] else role
            calls.append(step)
            if step=='jarvis' and calls.count(step)==1:
                raise OSError('offline')
            yield dict(text='分歧' if step=='review' else role+' input')
        pool=agents.Queues(chat,None,connect=server.connect)
        pool.handle(dict(op='add',role='jarvis',text='比较方案',kind='team',confirmed=True,persist=True))
        job=wait(pool)
        self.assertEqual(job['status'],'partial')
        self.assertIn('friday input',job['result'])
        self.assertNotIn('review',calls)
        pool=agents.Queues(chat,None,connect=server.connect)
        pool.handle(dict(op='resume',id=job['id'],confirmed=True))
        job=wait(pool)
        self.assertEqual(job['status'],'done')
        self.assertEqual(job['review'],'分歧')
        self.assertEqual(calls.count('friday'),1)
        self.assertEqual(calls.count('jarvis'),2)
        self.assertEqual(calls.count('review'),1)
        self.assertEqual(job['handoff']['review'],'分歧')

    def test_recover_review_only(self):
        job=dict(role='friday',mode='fast',text='review project',status='running')
        def chat(d):
            if '交叉核对' in d['text']:
                raise ValueError()
            yield dict(text='意见')
        agents.collaborate(job,chat)
        self.assertEqual(job['missing'],['交叉复核'])
        resume=Mock(return_value=iter([dict(text='一致')]))
        agents.collaborate(job,resume)
        resume.assert_called_once()
        self.assertFalse(job['missing'])
        self.assertEqual(job['review'],'待核实')

    def test_feedback_decay_and_scope(self):
        import learning
        learning.handle(server.connect,dict(op='on',confirmed=True))
        for role in agents.ROLES:
            for n in range(2):
                learning.save(server.connect,dict(id=role+str(n),role=role,text='Python',kind='analysis',status='done',mode='fast'),'bad')
        groups=learning.handle(server.connect,{})['groups']
        target=next(g for g in groups if g['role']=='friday')
        change=dict(op='forget',confirmed=True,role='friday',topic=target['topic'],version=target['version'])
        with self.assertRaises(ValueError):
            learning.handle(server.connect,dict(change,version='old'))
        learning.handle(server.connect,change)
        self.assertFalse(learning.advice(server.connect,'friday','Python')['deepen'])
        self.assertTrue(learning.advice(server.connect,'jarvis','Python')['deepen'])
        from unittest.mock import patch
        with patch('time.time',return_value=self.today.timestamp()+91*86400):
            self.assertFalse(learning.advice(server.connect,'jarvis','Python')['deepen'])

    def test_memory_signals(self):
        import learning
        from contextlib import closing
        learning.handle(server.connect,dict(op='on',confirmed=True))
        queue=agents.Queues(None,None,connect=server.connect)
        for title in ['Python 转换旧方法','Python 转换新方法']:
            server.modify(dict(op='add',items=[dict(title=title,kind='memory',owner='shared',category='procedure')]))
        job=dict(id='job1',role='jarvis',text='Python 转换',share=True,project='',log=[],kind='analysis',mode='fast',status='done')
        before=queue.recall(job)
        self.assertIn('新方法',before.splitlines()[0])
        self.assertEqual(len(job['sources']),2)
        learning.save(server.connect,job,'bad')
        self.assertEqual(queue.recall(job),before)
        single=dict(job,id='single',text='Python 转换新方法',sources=job['sources'][:1])
        learning.save(server.connect,single,'bad')
        self.assertIn('旧方法',queue.recall(job).splitlines()[0])
        self.assertEqual(queue.recall(dict(job,role='friday')),before)
        state=learning.handle(server.connect,{})
        learning.handle(server.connect,dict(op='undo',confirmed=True,version=state['undo']['seq']))
        self.assertEqual(queue.recall(job),before)
        learning.save(server.connect,single,'bad')
        server.modify(dict(op='delete',id=single['sources'][0]['id']))
        with closing(server.connect()) as db:
            self.assertEqual(db.execute('SELECT count(*) FROM method_sources').fetchone()[0],0)
