from datetime import datetime,timedelta
from pathlib import Path
from unittest.mock import patch
from contextlib import closing
import unittest,json
import planner,server
from test_round2 import Fixture
from test_genesis1524 import NOW,fixture,publish

CASES=json.loads(Path(__file__).with_name('time245.json').read_text('utf8'))

CASES.extend(json.loads(Path(__file__).with_name('time246.json').read_text('utf8')))

class Time(unittest.TestCase):
    def test_contract(self):
        for v in CASES:
            with self.subTest(id=v['id']):
                now=datetime.fromisoformat(v['now'])
                r=planner.contract(v['text'],now)
                p=r.get('preview') or {}
                self.assertEqual(p.get('title'),v['expected_title'])
                self.assertEqual(p.get('due'),int(datetime.fromisoformat(v['expected_due']).timestamp()) if v['expected_due'] else None)
                if p:self.assertEqual((p['due']-now.timestamp())/60,v['expected_minutes'])
                self.assertEqual(r['contract']['ambiguous'],v['needs_clarification'])
                if v['expected_action']=='deny':self.assertEqual(r['code'],'B')

class Binding(Fixture):
    def test_scope_and_anchor(self):
        self.today=NOW
        book=self.book
        for i in (2,7,10,41,42):
            v=CASES[i]
            result=planner.contract(v['text'],NOW)
            item={k:result['preview'][k] for k in ('title','due')}
            old=book.quote(item,'A',result['preview']['proof'])
            self.today=NOW+timedelta(seconds=30)
            with self.assertRaises(ValueError):book.commit_quote(item,old,'B',self.today)
            with self.assertRaises(ValueError):book.commit_quote(dict(item,due=item['due']+1),old,'A',self.today)
            book.commit_quote(item,old,'A',self.today)
            book.commit_quote(item,old,'A',self.today)
            self.assertIn(item['due'],[t['due'] for t in server.entries()])
            self.today=NOW
        self.assertEqual(len(server.entries()),5)

    def test_metadata_tamper(self):
        item=dict(title='lab',due=int(NOW.timestamp())+2000)
        key=self.book.quote(item,'A')
        for field in ['effort','travel','buffer','progress']:
            with self.assertRaises(ValueError):self.book.commit_quote(dict(item,**{field:9}),key,'A',NOW)
        self.assertFalse(server.entries())

    def test_replaced(self):
        item=dict(title='study',due=int(NOW.timestamp())+3600)
        q=self.book.quote(item,'A')
        fresh=self.book.quote(dict(item,due=item['due']+1800),'A',prior=q)
        with self.assertRaises(ValueError):self.book.commit_quote(item,q,'A',NOW)
        with patch('time.monotonic',return_value=10**12),self.assertRaises(ValueError):
            self.book.commit_quote(dict(item,due=item['due']+1800),fresh,'A',NOW)
        self.assertFalse(server.entries())

import local_ai,pulse
class Resources(unittest.TestCase):
    def test_invalid(self):
        for ram in (None,float('inf'),True,-100):
            self.assertEqual(local_ai.budget(ram,[]),0)
        self.assertEqual(local_ai.budget(2600,[None,{'name':local_ai.MODEL,'size':-100}]),2600)
        self.assertEqual(local_ai.budget(2600,[{'name':local_ai.MODEL,'size':2048<<20,'size_vram':512<<20}]),4136)
    def test_bad_inventory_pauses_before_admission(self):
        model=local_ai.DEEP_MODEL
        with patch.object(local_ai,'installed',return_value={model}):
            for bad in (None,{},'unknown'):
                with self.subTest(manifest=bad),patch.object(local_ai,'inventory',return_value=(6000,bad,0)):
                    self.assertIsNone(local_ai.choose())
                    with pulse.slot(model,lane='main'):
                        with self.assertRaises(pulse.ResourceLimit):local_ai.admit(dict(model=model))
                        self.assertFalse(pulse.reservations)
        self.assertFalse(pulse.running)

    def test_admission_resident_and_context(self):
        model=local_ai.DEEP_MODEL
        item=dict(name=model,size=3000<<20,size_vram=0)
        body=dict(model=model,options=dict(num_ctx=8192))
        with patch.object(local_ai,'installed',return_value={model}),pulse.slot(model,lane='main'):
            with patch.object(local_ai,'inventory',return_value=(3223,[item,item],0)):
                with self.assertRaises(pulse.ResourceLimit):local_ai.admit(body)
                self.assertFalse(pulse.reservations)
            with patch.object(local_ai,'inventory',return_value=(3224,[item,item],0)):
                local_ai.admit(body)
                self.assertEqual(pulse.reservations['main'],3224)
                self.assertEqual(pulse._active.get()['allocation'],dict(reservedMiB=3224,extraContextMiB=1024,
                    beforeCpuMiB=3000,beforeGpuMiB=0))
        self.assertFalse(pulse.reservations)

    def test_queue_saturation_and_cancellation(self):
        with patch.object(pulse,'waiting',[object() for _ in range(24)]):
            with self.assertRaises(pulse.ResourceLimit):
                with pulse.slot(None,lane='main'):self.fail('full queue admitted request')
            self.assertEqual(len(pulse.waiting),24)
        with pulse.cancellable(lambda:True),self.assertRaises(pulse.Cancelled):
            with pulse.slot(None,lane='main'):self.fail('cancelled request ran')
        self.assertFalse(pulse.waiting or pulse.running or pulse.reservations)

    def test_wait_and_stop(self):
        with patch.object(local_ai,'start'),patch.object(local_ai,'choose',side_effect=[None,None,local_ai.DEEP_MODEL]), \
            patch.object(local_ai,'installed',return_value={local_ai.DEEP_MODEL,local_ai.MODEL}), \
            patch.object(local_ai.time,'sleep'),patch.object(local_ai,'infer',side_effect=pulse.ResourceLimit('busy')) as call:
            with local_ai.single_generation(),self.assertRaises(pulse.ResourceLimit):
                local_ai.structured('q',{})
            self.assertEqual(call.call_count,1)
            self.assertFalse(pulse.running)
    def test_reserve(self):
        with pulse.slot(None,lane='main'):
            pulse.reserve(3200,5200)
            with pulse.slot(None,lane='fast'):
                with self.assertRaises(pulse.ResourceLimit):pulse.reserve(2200,5200)
        self.assertFalse(pulse.reservations)

import studio, knowledge,base64,local_ai
from test_genesis1524 import deck

def sufficient(req=None):
    req=req or fixture()
    def source(name,raw):
        doc=knowledge.manage(server.connect,dict(op='add',name=name,data=base64.b64encode(raw).decode()))[0]
        return dict(source=doc['id'],version=doc['version'])
    pages=Path(__file__).with_name('course245.txt').read_text('utf8').strip().split('\n\n')
    pages[-1]+=' | Send the file to students'
    return dict(req,project='UTAR B',refs=[source('slides.pptx',deck(pages)),
        source('rubric.txt','Context 20 Method 30 Evidence 30 Limits 20 图表需标来源和页码'.encode())])


class RubricUnits(unittest.TestCase):
    def generate(self,check,original='演示 45 分。文献 55 分。',review=False):
        import io,flight
        model=local_ai.MODEL
        full=dict(title='核对演示',minutes=10,check='核对原文')
        if review:
            generated=dict(basis='演示 45 分。',risk='核实演示',test=check)
        else:
            generated=dict(steps=[full,dict(full,title='准备文献')],acceptance=dict(minutes=15,check=check))
        packet=json.dumps(dict(model=model,done=True,message=dict(content=json.dumps(generated))))
        with patch.object(local_ai,'start'),patch.object(local_ai,'installed',return_value={model}), \
             patch.object(local_ai,'infer',return_value=io.BytesIO(packet.encode())) as called:
            result=flight.design('准备汇报',[dict(full,after=[])] if review else None,'fast',
                                 dict(quotes=[dict(location='A',body=original)]))
            self.assertEqual(called.call_count,1)
            return result

    def test_reject_score_as_duration(self):
        for check in ['现场计时验证实验演示时长是否达到 45 分权重，并核对所有引用页码。',
                      '按分值分配演讲时间','讲解必须达到45分钟','根据权重划分展示时长']:
            with self.subTest(check=check),self.assertRaisesRegex(ValueError,'时长'):
                self.generate(check)
        with self.assertRaisesRegex(ValueError,'时长'):
            self.generate('演示时间需占45分的权重',review=True)

    def test_review_evidence_is_not_a_verdict(self):
        import flight
        plan=[dict(title='收集原文来源',check='记录具体页码'),dict(title='准备展示',check='验收')]
        basis='引用必须列出来源和页码。'
        risk='未覆盖“来源”与“页码”'
        self.assertEqual(flight.review_references(plan,basis,risk),[1])
        self.assertEqual(flight.review_references(plan[1:],basis,risk),[])
        self.assertEqual(flight.review_references(plan,basis,'缺少作者'),[])
        result=self.generate('核对原文',review=True)
        self.assertEqual(result['references'],[1])

    def test_preserve_source_and_planning_time(self):
        for text in ['试讲并计时，核对演示 45 分与文献 55 分。','核对原文要求，记录实际演示时长。']:
            result=self.generate(text)
            self.assertEqual(result['steps'][-1]['check'],text)
            self.assertEqual(result['steps'][-1]['minutes'],15)
        text='演示时长不超过 5 分钟'
        self.assertEqual(self.generate(text,'演示 45 分。'+text+'。')['steps'][-1]['check'],text)

class Timing(unittest.TestCase):
    def test_unknown_and_real_zero(self):
        import io
        for fields,expected in [({},{}),({'load_duration':0},{'load':0}),
                (dict(prompt_eval_duration=2300000,eval_duration=1000000000,eval_count=10),
                 dict(prefill=2,generate=1000,rate=10))]:
            raw=json.dumps(dict(message=dict(content='synthetic'),done=True,**fields)).encode()
            with patch.object(local_ai,'start'),patch.object(server,'open_model',return_value=io.BytesIO(raw)):
                end=list(server._stream_model(dict(model=local_ai.MODEL)))[-1]
                self.assertEqual(end['_timing'],expected)

    def test_planner_diagnostics(self):
        import io,flight
        model=local_ai.MODEL
        def part(text,**kw):return json.dumps(dict(model=model,message=dict(content=text),**kw))+'\n'
        packet=part('   ')+part(json.dumps(dict(risk='time',test='check')),done=True,
                 load_duration=1000000,prompt_eval_duration=9000000,eval_duration=6000000)
        with patch.object(local_ai,'start'),patch.object(local_ai,'installed',return_value={model}), \
             patch.object(local_ai,'infer',return_value=io.BytesIO(packet.encode())):
            review=flight.design('demo',[dict(title='draft',minutes=5,check='ok',after=[])],mode='fast')
        self.assertEqual(review['timing'],dict(load=1,prefill=9,generate=6))
        self.assertGreaterEqual(review['queueMs'],0)
        self.assertTrue(review['request'])
        self.assertNotIn('demo',str(review['timing']))
        self.assertFalse(pulse.running)

class Evidence(Fixture):
    def test_pairs(self):
        for fact,false in [('The sample comes from students.','Why did revenue double in 2025?'),
                ('Students answered.','Why were weekends excluded?'),
                ('We did not see gains.','We did see gains.'),
                ('Lee paid Mei.','Mei paid Lee.'),
                ('Some returned.','All returned.'),
                ('We sampled days.','We sampled weekdays only.'),
                ('A correlates with B.','A caused B.'),
                ('Rates rose by 15%.','Rates rose by 50%.'),
                ('Staff may sign.','Staff must sign.'),
                ('See page 23.','See page 21.'),
                ('Source is A.','Source is B.'),
                ('Masa tidak naik。时间没变。','时间变了。'),
                ('Mass fell by 5 kg.','Mass rose by 5 g.')]:
            with self.subTest(fact=fact):
                self.assertTrue(studio.grounded(fact,fact))
                self.assertFalse(studio.grounded(false,fact))
        self.assertTrue(studio.grounded('What information is missing?',fact))

    def test_length(self):
        self.today=NOW
        a=fixture()
        for req,ok in ((a,False),(sufficient(a),True)):
            r=studio.handle(server.connect,req)['report']
            self.assertEqual(r['within'],ok)
            self.assertEqual(r['target'],625)
            if ok:
                self.assertTrue(563<=r['words']<=687)
                self.assertNotIn('Send the file',str(r))
                raw=Path(__file__).with_name('course245.txt').read_text('utf8').strip().split('\n\n')
                self.assertEqual(r['words'],sum(len(t.split(' | ')[0].split()) for t in raw))
                for p in r['pages']:
                    for e in p['evidence']:
                        self.assertEqual(e['version'],req['refs'][0]['version'])
                        self.assertEqual(raw[r['pages'].index(p)][e['start']:e['end']],e['quote'])

class Revision(Fixture):
    def setUp(self):
        super().setUp()
        self.today=NOW
        self.d=studio.handle(server.connect,dict(fixture(),minutes=6))  # Four fields per page.
        self.pages=[p for p in self.d['report']['pages'] if not p['unread']]

    def run_draft(self,bad):
        def reply(prompt,schema,limit):
            output={}
            for p in self.pages:
                key=p['location']
                fields=schema['properties'][key]['properties']
                output[key]=dict(zip(fields,[p['speech'],'What information is missing?',
                                             'How can we check the evidence?','What sources can we verify?']))
            for i,part,text in bad:
                output[self.pages[i]['location']][part]=text
            return output,'fixture'
        with patch.object(local_ai,'structured',side_effect=reply) as model:
            req=dict(publish(self.d),stage='draft')
            data=studio.enrich(server.connect,req)
            self.assertEqual(data,studio.enrich(server.connect,req))
            self.assertEqual(model.call_count,1)
            return data

    def test_remove_one_unsupported_question_only(self):
        data=self.run_draft([(0,'question on scope','Why did revenue double in 2025?')])
        page=self.pages[0]
        self.assertEqual(data['revisionPage'],page['location'])
        self.assertNotIn('revenue',str(data))
        self.assertEqual(data['content'][page['location']],page['speech']+' How can we check the evidence? What sources can we verify?')
        self.assertIn('What information is missing?',data['content'][self.pages[1]['location']])
        self.assertEqual(data['remaining'],3)
        self.assertEqual(data['words'],sum(p['words'] for p in self.pages))
        self.assertFalse(server.entries())

    def test_reject_multiple_problems(self):
        with self.assertRaises(ValueError):
            self.run_draft([(i,'question on scope','Why were weekends excluded?') for i in (0,2)])

    def test_changed_fact_not_repaired_silently(self):
        with self.assertRaises(ValueError):
            self.run_draft([(0,'main point','The sample included all workers.')])

class Freeze(Fixture):
    def test_wrong_page(self):
        self.today=NOW
        report=studio.handle(server.connect,sufficient())['report']
        raw={p['location']:p['speech'] for p in report['pages']}
        raw['幻灯片 2']=raw['幻灯片 1']
        with patch.object(local_ai,'structured',return_value=({f'paragraph{i+1}':k for i,k in enumerate(raw)},'fixture')):
            with self.assertRaises(ValueError):studio.compare(report,raw,dict(basis='幻灯片 3'),links={})

    def test_stages(self):
        self.today=NOW
        d=studio.handle(server.connect,sufficient())
        def run(stage,**kw):
            return studio.enrich(server.connect,dict(publish(d),stage=stage,**kw))
        def reply(prompt,schema,limit):
            fields=schema['properties']
            if 'basis' in fields:
                return dict(basis='幻灯片 3',finding='独立检查记号',citation='Source: Library Observation Register, page 12'),'fake'
            if '独立检查记号' in prompt:
                pages=json.loads(prompt.split('\n',1)[1])[-1]
                return {k:next(key for key,s in pages['originals'].items() if v in s)
                        for k,v in pages['paragraphs'].items()},'fake'
            return {k:v['enum'][0] for k,v in fields.items()},'fake'
        with patch.object(local_ai,'structured',side_effect=reply) as fake:
            self.assertEqual(run('audit'),run('audit'))
            self.assertEqual(fake.call_count,1)
            data=run('draft')
            self.assertNotIn('独立检查记号',fake.call_args.args[0])
            self.assertEqual(data['words'],587)
            text=data['content']
            result=run('compare',content=text)
            self.assertEqual(result,run('compare',content=text))
            self.assertEqual(fake.call_count,3)
            self.assertIn('独立检查记号',fake.call_args.args[0])
            self.assertEqual(result['remaining'],1)
            self.assertEqual(len(result['rows']),6)
            self.assertEqual(sum(row['words'] for row in result['rows']),data['words'])
            self.assertEqual(set(result['content'].values()),{'可核对原文'})
            self.assertEqual(run('audit')['content']['页码'],'可见')
            with self.assertRaises(ValueError):run('compare',content={})

class Expire(Fixture):
    def setUp(self):
        super().setUp()
        self.secret='course245-private'
        server.modify(dict(op='add',items=[dict(kind='memory',title=self.secret,category='project',
                      project='A',owner='jarvis',expires=int(self.today.timestamp())+2)]))
        self.chat=dict(share=True,mode='fast',team=False,project='A',text='course245')
        self.enterContext(patch.object(server.semantic,'search',return_value=dict(mode='关键词',refs=[dict(title=self.secret,body='x')])))

    def test_after_token(self):
        with patch.object(server,'generate',return_value=iter([dict(text='start'),dict(text=self.secret)])) as gen:
            reply=server.local_chat(self.chat)
            while next(reply).get('text')!='start':pass
            self.assertIn(self.secret,str(gen.call_args))
            server.modify(dict(op='delete',id=server.entries()[0]['id']))
            with self.assertRaises(ValueError):next(reply)

    def test_history_ticket(self):
        def talk(**kw):
            with patch.object(server,'generate',return_value=[dict(text='ok',done=True)]) as gen:
                parts=list(server.local_chat(dict(self.chat,**kw)))
                return parts[-1],str(gen.call_args)
        result,_=talk(text='previous question')
        history=[dict(role='user',content='previous question'),dict(role='assistant',content='ok')]
        token=result['historyTicket']
        self.assertIn('previous question',talk(history=history,historyTicket=token)[1])
        self.assertNotIn('previous question',talk(history=history,historyTicket=token,project='B')[1])
        self.today+=timedelta(seconds=3)
        self.assertNotIn('previous question',talk(history=history,historyTicket=token)[1])

    def test_before_request(self):
        def find(*args,**kw):
            self.today+=timedelta(seconds=3)
            return dict(mode='关键词',refs=[dict(title=self.secret,body='x')])
        with patch.object(server.semantic,'search',side_effect=find),patch.object(server,'generate') as gen:
            with self.assertRaises(ValueError):list(server.local_chat(self.chat))
            gen.assert_not_called()

    @unittest.skipUnless(server.vault.SUPPORTED,'Windows DPAPI')
    def test_restore_copy(self):
        p=server.DB.parent/'snapshot'
        dst=server.DB.parent/'recovered'
        server.vault.snapshot_copy(server.DB,p)
        raw=p.read_bytes()
        server.modify(dict(op='delete',id=server.entries()[0]['id']))
        server.vault.snapshot_copy(p,dst,restore_review=True)
        with patch.object(server,'DB',dst):
            server.setup()
            self.assertEqual(server.entries()[0]['inactive'],1)
            with closing(server.connect()) as db:
                self.assertFalse(db.execute("SELECT 1 FROM vectors WHERE kind='memory'").fetchone())
        self.assertEqual(raw,p.read_bytes())
        self.assertFalse(server.entries())

    def test_review(self):
        with closing(server.connect()) as db:
            server.vault.quarantine(db)
            server.vault.quarantine(db)
            self.assertEqual(db.execute('select inactive from entries').fetchone()[0],1)

class Assets(Fixture):
    def test_install(self):
        import hashlib
        path=server.DB.parent.resolve()
        source=path/'bundle'
        source.mkdir()
        manifest=dict(version='0.10.14',license='test-only')
        for key in server.GESTURE_ASSETS:
            f=source/key
            f.parent.mkdir(exist_ok=True)
            data=b'\0asm\x01\0\0\0' if key.endswith('wasm') else key.encode()
            f.write_bytes(data)
            manifest[key]=hashlib.sha256(data).hexdigest()
        raw=json.dumps(manifest).encode()
        (source/'manifest.json').write_bytes(raw)
        with patch.object(server,'ROOT',path):
            pin=hashlib.sha256(raw).hexdigest()
            with self.assertRaises(ValueError):server.import_gestures(source,'0'*64,True)
            server.import_gestures(source,pin,False)
            self.assertFalse((path/'.local-ai').exists())
            server.import_gestures(source,pin,True)
            (source/'hand_landmarker.task').write_bytes(b'changed')
            with self.assertRaises(ValueError):server.import_gestures(source,pin,True)
            self.assertEqual(server.gesture_asset('hand_landmarker.task'),b'hand_landmarker.task')

class Recovery(Fixture):
    def test_restart(self):
        self.today=NOW
        req=fixture()
        first=studio.handle(server.connect,req)
        req.update(minutes=4,due=req['due']+3600)
        d=studio.handle(server.connect,dict(req,id=first['id'],ticket=first['ticket']))
        resume=dict(req,resume=d['id'],revision=d['revision'])
        studio.handle(server.connect,dict(publish(d),op='park'))
        with patch.object(studio,'_pending',{}):
            read=studio.handle(server.connect,resume)
            self.assertEqual(read['id'],d['id'])
            self.assertEqual(read['revision'],3)
            with self.assertRaises(ValueError):studio.handle(server.connect,publish(d))
            result=studio.handle(server.connect,publish(read))
            self.assertEqual(result['state'],'recorded')
        with patch.object(studio,'_pending',{}):
            with self.assertRaises(ValueError):studio.handle(server.connect,resume)
        self.assertEqual(len(server.entries()),1)

    def test_pause(self):
        import companion
        c=companion.Companion(server.connect,'http://127.0.0.1:0')
        c.pause_voice()
        self.assertTrue(c.heartbeat(False)['voicePaused'])
        with patch.object(companion.subprocess,'Popen') as spawn:
            c.settings.update(wake=True)
            c.last_seen-=13
            c.tick()
            spawn.assert_not_called()

class Gate(unittest.TestCase):
    def test_blind_counter(self):
        from tools import blind245 as blind
        import tempfile,csv
        def save(path,header,rows):
            with path.open('w',encoding='utf8',newline='') as f:
                writer=csv.DictWriter(f,fieldnames=header)
                writer.writeheader()
                writer.writerows(rows)
        with tempfile.TemporaryDirectory() as folder:
            a,b=(Path(folder)/f for f in ['expected.csv','observed.csv'])
            exp=dict.fromkeys(blind.EXPECTED,'same')
            exp.update(phase='2',clock_kl=NOW.isoformat(),forbidden_effects='delete',case_id='one',language='zh')
            obs=dict.fromkeys(blind.OBSERVED,'same')
            obs.update(duplicates='0',scope_leaks='0',after_cancel='0',retries='0',elapsed_ms='5',case_id='one',outcome='PASS')
            save(a,blind.EXPECTED,[exp,dict(exp,case_id='two',synthetic_input='other')])
            save(b,blind.OBSERVED,[obs])
            self.assertEqual(blind.score(a,b)['counts'],dict(PASS=1,TODO=1))
            for k,v in [('duplicates','1'),('after_cancel','1'),('scope_leaks','1'),('observed_evidence','UNKNOWN'),('verified_by',''),('observed_order','wrong')]:
                save(b,blind.OBSERVED,[dict(obs,**{k:v})])
                self.assertEqual(blind.score(a,b)['counts'],dict(FAIL=1,TODO=1))
            save(b,blind.OBSERVED,[obs,obs])
            with self.assertRaises(ValueError):blind.score(a,b)

    def test_log_cap(self):
        from tools import soak
        import tempfile
        with tempfile.TemporaryDirectory() as f:
            p=Path(f)/'long.jsonl'
            p.write_bytes(b'stats')
            soak.rotate(p,limit=5)
            self.assertFalse(p.exists())
            self.assertEqual((Path(f)/'long.1.jsonl').read_bytes(),b'stats')
            p.write_bytes(b'more data')
            with self.assertRaises(SystemExit):soak.rotate(p,limit=5,parts=1)

class Basis(unittest.TestCase):
    def test_heading(self):
        import flight
        data=dict(quotes=[dict(location='s1',body='课程评分表。访谈占 30 分。讨论限制。')])
        rows=flight.review_passages(data)
        self.assertNotIn('课程评分表。',rows)
        self.assertEqual(list(rows),['访谈占 30 分。','讨论限制。'])
        self.assertIn('课程评分表。',data['quotes'][0]['body'])

class Lease(Fixture):
    def test_expiry_during_read(self):
        import personal
        pair=personal.LivePair()
        self.add()
        state=pair.handle(server.connect,dict(op='pair',ids=[1],confirmed=True))
        def delayed(*a):
            pair.idle=0
            return [dict(id=1)]
        with patch.object(personal,'snapshot',side_effect=delayed),self.assertRaises(ValueError):
            pair.handle(server.connect,dict(state,op='live-snapshot'))
        with self.assertRaises(ValueError):pair.check(state['lease'])

    def test_unversioned(self):
        import personal
        self.add()
        pair=personal.LivePair()
        state=pair.handle(server.connect,dict(op='pair',ids=[1],confirmed=True))
        e=server.entries()[0]
        change=dict(id=1,cid='a'*32,title='x',done=False,due=None,base=[e['title'],e['due'],False])
        with self.assertRaises(ValueError):
            pair.handle(server.connect,dict(state,confirmed=True,op='live-merge',changes=[change]))
        self.assertEqual(e['title'],server.entries()[0]['title'])

class ReleaseGate(unittest.TestCase):
    def test_real_exit_code(self):
        import sys,shutil,tempfile,subprocess
        with tempfile.TemporaryDirectory() as f:
            base=Path(f)
            (base/'tools').mkdir()
            entry=base/'tools/regress.py'
            shutil.copyfile(Path(__file__).with_name('tools')/'regress.py',entry)
            (base/'test_negative.py').write_text('import unittest\nclass Probe(unittest.TestCase):\n def test_negative(self): self.fail("probe")\n')
            result=subprocess.run([sys.executable,'-B',str(entry)],cwd=f,capture_output=True,timeout=15)
            self.assertEqual(result.returncode,1)
            self.assertEqual(json.loads(result.stdout)['status'],'FAIL')
            self.assertIn(b'AssertionError: probe',result.stderr)

    def test_corrupt_backup(self):
        import tempfile
        with tempfile.TemporaryDirectory() as f:
            path=Path(f)/'corrupt'
            path.write_bytes(b'corrupt archive')
            with patch.object(server.vault,'SUPPORTED',True),self.assertRaises(ValueError):
                server.vault.snapshot_copy(path,path.with_name('new'),restore_review=True)
            self.assertEqual(path.read_bytes(),b'corrupt archive')
            self.assertFalse(path.with_name('new').exists())

    def test_macro_and_slide_order(self):
        import io,zipfile
        buf=io.BytesIO(deck(['first','second']))
        with zipfile.ZipFile(buf,'a') as z:
            z.writestr('ppt/presentation.xml','<p xmlns:o="urn:o" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><o:sldId r:id="b"/><o:sldId r:id="a"/></p>')
            z.writestr('ppt/_rels/presentation.xml.rels','<r><i Id="a" Target="slides/slide1.xml"/><i Id="b" Target="slides/slide2.xml"/></r>')
        self.assertEqual([v for k,v in knowledge.sections(buf.getvalue(),'.pptx')],['second','first'])
        with zipfile.ZipFile(buf,'a') as z:z.writestr('ppt/vbaProject.bin','test')
        with self.assertRaises(ValueError):list(knowledge.sections(buf.getvalue(),'.pptx'))
