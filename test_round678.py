"""Isolated scenarios for research and device workflows."""
from unittest.mock import patch,Mock
import unittest
import personal,research,test_round2,server


class Research(unittest.TestCase):
    def test_all_records_and_resume(self):
        job=dict(text='solar',status='running',kind='research',log=[],checks={})
        rows=[dict(title='solar '+str(i),provider='Crossref',body='出版年 2025',doi=f'10.1000/{i}',url=f'https://doi.org/10.1000/{i}') for i in range(3)]
        def search(k,q):
            return rows if k=='crossref' else [dict(title='solar',provider='Wikipedia',body='solar',url='https://en.wikipedia.org/wiki/Solar')]
        with patch.object(research,'search',search),patch.object(research,'check_record',side_effect=[True,False,True,True]) as verify:
            result=research.run(job,lambda _:None)
            self.assertEqual(verify.call_count,3)
            self.assertIn('与详情不符',result)
            self.assertTrue(job['missing'])
            research.run(job,lambda _:None)
            self.assertEqual(verify.call_count,4)
            self.assertEqual(verify.call_args.args[0]['doi'],'10.1000/1')
            self.assertFalse(job['missing'])
            self.assertEqual(job['bibliography']['verified'],3)

    def test_same_paper_is_not_corroboration(self):
        paper=dict(title='solar',provider='Crossref',doi='10.1000/A',body='出版年 2020',url='https://doi.org/10.1000/A')
        second=dict(paper,provider='Europe PMC',doi='10.1000/a',body='solar study',url='https://europepmc.org/article/MED/42')
        report=research.compare('solar',[paper,second])
        self.assertFalse(report['matched'])
        self.assertIn('solar study',report['text'])
        self.assertIn('同一 DOI',report['text'])
        self.assertEqual(len(report['links']),2)
        conflict=research.compare('solar',[dict(paper,published=2020),dict(second,published='2019-12-10')])
        self.assertEqual(len(conflict['discrepancies']),1)
        self.assertIn('年份待核对',conflict['text'])

    def test_misleading_citation(self):
        report=dict(text='solar test',evidence=['solar study'])
        for point in ['invented [42]','guess\n[2]','https://example.org/','']:
            result=dict(observations=[dict(source=1,quote='solar study',point=point)])
            with patch.object(research.local_ai,'structured',return_value=(result,'mock')),self.assertRaises(ValueError):
                research.summarize('solar',report)
class Station(unittest.TestCase):
    def test_window_and_fallback(self):
        address='http://127.0.0.1:8765/'
        with patch.dict(server.os.environ,{'ProgramFiles':str(server.ROOT)}),patch.object(server.Path,'is_file',return_value=True),patch.object(server.subprocess,'Popen') as spawn,patch.object(server.webbrowser,'open') as browser:
            with self.assertRaises(ValueError):
                server.open_console('https://example.org/',True)
            server.open_console(address)
            browser.assert_called_once_with(address)
            spawn.assert_not_called()
            server.open_console(address,True)
            self.assertEqual(spawn.call_args.args[0][1],'--app='+address+'#command')
            spawn.side_effect=OSError
            server.open_console(address,True)
            browser.assert_called_with(address+'#command')

    def test_summary(self):
        import agents
        q=agents.Queues(None,None)
        q.jobs=[dict(role='friday',kind='workflow',status='running',text='private',result='private',
                     graph=dict(memory=dict(state='blocked',evidence='private')),missing=['private'])]
        q.jobs.extend(dict(role='jarvis',kind='analysis',status='done') for _ in range(8))
        info=q.handle(dict(op='station'))
        self.assertNotIn('private',str(info))
        self.assertEqual(info['roles'],dict(friday='running',jarvis='idle'))
        self.assertEqual(len(info['items']),6)
        self.assertEqual(info['items'][0]['steps'],['blocked'])


class Devices(test_round2.Fixture):
    def test_progress(self):
        def apply(change):
            return personal.merge(server.connect,dict(changes=[change],confirmed=True))
        new=dict(cid='e'*32,id=None,due=None,title='Study',done=False,base=None,progress=15)
        ident=apply(new)['created'][0]
        def read():
            return personal.snapshot(server.connect,[ident],True)[0]
        r=read()
        self.assertEqual(r['progress'],15)
        revision=r['revision']
        base=[r['title'],None,False,revision,15]
        change=dict(new,cid='b'*32,id=ident,progress=70,base=base)
        for wrong in [True,101,-1,3.1,'50',None]:
            with self.assertRaises(ValueError):
                apply(dict(change,progress=wrong))
        with self.assertRaises(ValueError):
            apply(dict(change,base=base[:-1]))
        apply(change)
        self.assertEqual(read()['progress'],70)
        self.assertGreater(read()['revision'],revision)
        for cid in ['b'*32,'c'*32]:
            with self.assertRaises(ValueError):
                apply(dict(change,cid=cid,progress=90))
        legacy=dict(change,cid='a'*32,title='Later',base=['Study',None,False])
        legacy.pop('progress')
        apply(legacy)
        self.assertEqual(read()['progress'],70)

    def test_scene(self):
        import dispatch
        home=personal.Home('http://test','mock',['light.desk','fan.desk','sensor.room'])
        states={'light.desk':'on','fan.desk':'on','sensor.room':'21'}
        writes=[]
        def device(path,body=None):
            if body:
                writes.append(path)
                states[body['entity_id']]='off'
                return {}
            ident=path.split('/')[1]
            return dict(entity_id=ident,state=states[ident])
        home.request=device
        with self.assertRaises(ValueError):
            home.study(dict(op='study',scene='unknown'))
        preview=home.study(dict(op='study',scene='away'))
        self.assertEqual([x['target'] for x in preview['items']],['off','off',None])
        self.assertEqual(writes,[])
        states['fan.desk']='off'
        data=dict(op='apply-study',ticket=preview['ticket'],confirmed=True,scene='away')
        out=home.study(data,lambda d,expiry,fn:dispatch.study_write(server.connect,d,expiry,fn))
        self.assertEqual([x['result'] for x in out['items']],['verified','changed','read-only'])
        with self.assertRaises(ValueError):
            home.study(data)
        other=home.study(dict(op='study',scene='night'))
        self.assertEqual([x['target'] for x in other['items']],['off',None,None])
        with self.assertRaises(ValueError):
            home.study(dict(data,ticket=other['ticket']))
        self.assertEqual(writes,['services/light/turn_off'])

    def test_cancel_scene_in_flight(self):
        home=personal.Home('http://test','mock',['light.first','light.second'])
        home.state=Mock(return_value={'state':'off'})
        ticket=home.study(dict(op='study'))['ticket']
        writes=[]
        def send(d,expiry,fn):
            writes.append(d['device'])
            self.assertTrue(home.study(dict(op='cancel-study',ticket=ticket))['cancelled'])
            return {'verified':True}
        out=home.study(dict(op='apply-study',ticket=ticket,confirmed=True),send)
        self.assertEqual(writes,['light.first'])
        self.assertEqual([i['result'] for i in out['items']],['verified','cancelled'])
        with self.assertRaises(ValueError):
            home.study(dict(op='apply-study',ticket=ticket,confirmed=True),send)
