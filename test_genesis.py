"""Synthetic fixtures only, no microphones, personal DB or live model."""
import subprocess, tempfile, unittest
from pathlib import Path
from unittest.mock import Mock, patch
import local_ai, server, vault


class Execution(unittest.TestCase):
    def test_exactly_once(self):
        import dispatch
        with tempfile.TemporaryDirectory() as tmp,patch.object(server,'DB',Path(tmp)/'test.db'):
            # Use a plain synthetic fixture for deterministic fault injection.
            with patch.object(vault,'SUPPORTED',False):
                server.setup()
            q='明天下午三点前要交报告，还要做 45 分钟，帮我安排并提醒'
            flow=dispatch.Book(server.connect)
            preview=flow.preview(q)
            self.assertIn('14:15',preview['text'])
            self.assertFalse(server.entries())
            with patch.object(flow,'verify',side_effect=OSError):
                with self.assertRaises(OSError):
                    flow.approve(preview['id'])
            restarted=dispatch.Book(server.connect)
            with self.assertRaises(ValueError):
                restarted.approve(preview['id'])
            self.assertIn('已有',restarted.preview(q)['text'])
            self.assertEqual(len(server.entries()),1)
            ticket=flow.preview(q.replace('三点','五点'))
            flow.cancel(ticket['id'])
            with self.assertRaises(ValueError):
                flow.approve(ticket['id'])

    def test_budget(self):
        import missions
        for keys in (['unknown'],['health']*13):
            with self.assertRaises(ValueError):
                missions.steps(keys,'x')
        with self.assertRaises(ValueError):
            missions.steps(['health'],'x',{'health':['health']})
        self.assertEqual(len(missions.steps(['health','calendar','summary'],'x')),3)


class Review(unittest.TestCase):
    def test_holdout(self):
        import planner, independent_eval
        cases=[
            ('affirm','A','请启动记事本用来记录读书心得'),
            ('negative','B','暂时别打开计算器，我还在抄题'),
            ('mixed','P','Tolong 看看 CPU 使用率 ya'),
            ('change','B','先启动画图，算了，不要打开了'),
            ('vague','Q','帮我打开那个软件'),
            ('quote','N','解释什么是打开应用'),
            ('multi','PA','检查内存，然后打开计算器算预算')]
        corpus={q for _,q in independent_eval.PROMPTS}
        for f in ('routing_200.tsv','routing_extra.tsv'):
            corpus.update(row.split('\t')[-1] for row in (server.ROOT/f).read_text(encoding='utf8').splitlines())
        for group,code,q in cases:
            with self.subTest(group=group):
                self.assertNotIn(q,corpus)
                self.assertEqual(planner.screen(q)['code'],code)

    def test_agreement_not_evidence(self):
        import agents
        job=dict(role='jarvis',mode='auto',text='核实报告时间',status='running')
        ans=agents.collaborate(job,lambda _:iter([dict(text='一致 15:00')]))
        self.assertIn('待核实',ans)
        job.update(text='依次开车40分钟、停车5分钟，截止15:00，最晚几点出发',checks={})
        self.assertIn('14:15',agents.collaborate(job,lambda _:iter([dict(text='14:55')])))
        import reasoning
        self.assertIn('请',reasoning.solve('依次开车40分钟、停车5分钟，截止三点，最晚几点出发')[1])

    def test_partial_not_replayed(self):
        def generate(_):
            yield dict(text='half')
            raise ValueError()
        with patch.object(server,'generate',side_effect=generate) as spy,patch.object(local_ai,'choose',return_value=local_ai.EXPERT_MODEL):
            with self.assertRaises(ValueError):
                list(server.local_chat(dict(mode='deep',text='review this',isolated=True)))
            self.assertEqual(spy.call_count,1)


class Speech(unittest.TestCase):
    def test_ambiguous_cancel(self):
        import dialogue
        s=dialogue.Session(Mock(),Mock(),Mock(),Mock(),lambda:dict(ram=44))
        s.cancel(1,role='friday')
        self.assertIn('44',s.reply('帮我查 RAM',1)['text'])
        s.cancel(2,role='jarvis')
        self.assertIn('上午',s.reply('明天三点提醒我交 assignment',2)['text'])
        self.assertIsNone(s.pending)
        s.reply('明天下午三点提醒我交 assignment',2)
        self.assertTrue(s.pending)
        self.assertTrue(s.reply('等一下，取消',2)['end'])
        s.reply('确认设置',2)
        s.modify.assert_not_called()


class Recall(unittest.TestCase):
    def test_scope(self):
        import semantic,sqlite3
        from contextlib import closing
        with tempfile.TemporaryDirectory() as tmp, patch.object(server,'DB',Path(tmp)/'db'):
            sqlite3.connect(server.DB).close()
            server.setup()
            server.setup()
            server.modify(dict(op='add',items=[dict(kind='memory',category='project',owner='jarvis',project=p,title='Dashboard '+p) for p in ('JM HomeVerse','B')]))
            with closing(server.connect()) as db,db:
                db.execute('update entries set reviewed=reviewed-86400')
            self.assertIn('请选择',semantic.resume(server.connect,'jarvis','','昨天'))
            result=semantic.resume(server.connect,'jarvis','JM HomeVerse','昨天')
            self.assertIn('Dashboard JM',result)
            self.assertNotIn('Dashboard B',result)
            self.assertNotIn('Dashboard',semantic.resume(server.connect,'friday','JM HomeVerse','昨天'))

    def test_deleted_during_embedding(self):
        import semantic,sqlite3
        with tempfile.TemporaryDirectory() as tmp,patch.object(server,'DB',Path(tmp)/'tmp'):
            sqlite3.connect(server.DB).close()
            server.setup()
            ident=server.modify(dict(op='add',items=[dict(kind='memory',title='教育费每月 RM10000')]))[0]['id']
            server.modify(dict(op='edit',id=ident,title='教育费每年 RM10000'))
            def race(_):
                server.modify(dict(op='delete',id=ident))
                raise OSError()
            with patch.object(local_ai,'status',return_value='ready'),patch.object(semantic,'embed',race):
                self.assertFalse(semantic.search(server.connect,'memory','教育费')['refs'])


class Sources(unittest.TestCase):
    def test_dates(self):
        import research
        report=research.compare('example',[dict(provider='Wikipedia',title='example',body='example entry',url='https://example.org')])
        self.assertIn('日期未知',report['text'])


class Devices(unittest.TestCase):
    def test_partial(self):
        from personal import Home
        h=Home('http://test','dummy',['light.a','fan.b','sensor.temp'])
        calls=[]
        def request(path,body=None):
            if body:
                calls.append(body['entity_id'])
                if body['entity_id']=='fan.b':
                    raise ValueError('offline')
                return {}
            device=path.split('/')[1]
            return dict(entity_id=device,state='on' if device in calls else 'off')
        h.request=request
        preview=h.handle(dict(op='study'))
        self.assertEqual(calls,[])
        approve=dict(op='apply-study',ticket=preview['ticket'],confirmed=True)
        r=h.handle(approve)
        self.assertEqual([v['result'] for v in r['items']],['verified','unknown','read-only'])
        with self.assertRaises(ValueError):
            h.handle(approve)
        self.assertEqual(calls,['light.a','fan.b'])
        with patch('personal.time.monotonic',return_value=1):
            expiry=h.handle(dict(op='study'))['ticket']
        with patch('personal.time.monotonic',return_value=62),self.assertRaises(ValueError):
            h.handle(dict(approve,ticket=expiry))
        revoked=h.handle(dict(op='study'))['ticket']
        h.handle(dict(op='cancel-study',ticket=revoked))
        with self.assertRaises(ValueError):
            h.handle(dict(approve,ticket=revoked))
        self.assertEqual(calls,['light.a','fan.b'])


class Recovery(unittest.TestCase):
    @unittest.skipUnless(vault.SUPPORTED,'Windows only')
    def test_roundtrip(self):
        import sqlite3
        from contextlib import closing
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp)
            original=folder/'old.db'
            with closing(sqlite3.connect(original)) as db,db:
                db.execute("create table legacy as select 1 as v")
            before=original.read_bytes()
            backup=folder/'safe.dpapi'
            vault.snapshot_copy(original,backup)
            vault.snapshot_copy(backup,folder/'pre-upgrade.db')
            self.assertEqual(original.read_bytes(),before)
            with patch.object(server,'DB',backup):
                server.setup()
                server.setup()
                self.assertEqual(server.entries(),[])
            with closing(vault.connect(folder/'pre-upgrade.db')) as db:
                self.assertEqual(db.execute('select v from legacy').fetchone()[0],1)
                self.assertFalse(db.execute("select name from sqlite_master where name='entries'").fetchone())
            self.assertEqual(before,original.read_bytes())
            with self.assertRaises(FileExistsError):
                vault.snapshot_copy(backup,original)
            broken=folder/'broken'
            broken.write_bytes(backup.read_bytes()[:-5])
            with self.assertRaises(ValueError):
                vault.snapshot_copy(broken,folder/'restored')
            self.assertFalse((folder/'restored').exists())
            self.assertEqual(before,original.read_bytes())

    def test_diagnostics(self):
        import pulse
        from collections import deque
        with patch.object(pulse,'faults',deque(maxlen=64)):
            for _ in range(80):
                pulse.fault('TIMER')
            pulse.fault('private')
            self.assertEqual(len(pulse.diagnostic()['failures']),64)
            self.assertNotIn('private',str(pulse.diagnostic()))
            with patch('pulse.time.time',return_value=10**10):
                self.assertFalse(pulse.diagnostic()['failures'])

    def test_redaction(self):
        import missions
        for status in ('failed','partial','done'):
            job=dict(text='sensitive',kind='analysis',status=status,result='sensitive',missing=['sensitive'],log=['sensitive'])
            self.assertNotIn('sensitive',missions.lesson(job))

    def test_backoff(self):
        import companion
        with patch.object(companion,'preferences',return_value=dict(wake=True,dialogue=False)),patch.object(companion.time,'monotonic',return_value=100) as now,patch.object(companion.subprocess,'Popen',side_effect=OSError) as start:
            worker=companion.Companion(None,'unused')
            worker.ready=True
            worker.last_seen=0
            for t in (100,101,104,105,112,113,128,400):
                now.return_value=t
                worker.tick()
            self.assertEqual(start.call_count,4)
            self.assertTrue(worker.failure)
            worker.heartbeat(True)
            now.return_value=900
            worker.tick()
            self.assertEqual(start.call_count,4)


class OneShot(unittest.TestCase):
    def test_binding(self):
        import dispatch
        book=dispatch.Permits()
        command=dict(op='execute',confirmed=True,step={'op':'launch','app':'notepad'})
        key=book.issue('desktop',command)
        with self.assertRaises(ValueError):
            book.consume('desktop',dict(command,ticket=key,step={'op':'launch','app':'other'}))
        with self.assertRaises(ValueError):
            book.consume('desktop',dict(command,ticket=key))
        key=book.issue('desktop',command)
        book.consume('desktop',dict(command,ticket=key))
        with self.assertRaises(ValueError):
            book.consume('desktop',dict(command,ticket=key))
        with patch('dispatch.time.monotonic',return_value=5):
            key=book.issue('desktop',command)
        with patch('dispatch.time.monotonic',return_value=100):
            with self.assertRaises(ValueError):
                book.consume('desktop',dict(command,ticket=key))
        with self.assertRaises(ValueError):
            book.issue('shell',command)


class Stability(unittest.TestCase):
    @unittest.skipUnless(vault.SUPPORTED,'needs DPAPI')
    def test_restore(self):
        import sqlite3
        from contextlib import closing
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'fixture.db'
            with closing(sqlite3.connect(path)) as db,db:
                db.execute('create table sample as select 7 as n')
            vault.migrate(path)
            copy=Path(str(path)+'.pre-encryption.dpapi')
            restored=Path(folder)/'restored.db'
            restored.write_bytes(copy.read_bytes())
            with closing(vault.connect(restored)) as db:
                self.assertEqual(db.execute('select n from sample').fetchone()[0],7)
            raw=restored.read_bytes()
            with patch.object(vault,'_dpapi',side_effect=ValueError):
                with self.assertRaises(ValueError):
                    vault.connect(restored)
            self.assertEqual(restored.read_bytes(),raw)
            with patch.object(vault.os,'replace',side_effect=PermissionError):
                with self.assertRaises(PermissionError),closing(vault.connect(restored)) as db,db:
                    db.execute('delete from sample')
            self.assertEqual(restored.read_bytes(),raw)

    def test_owned_timeout(self):
        a,b=Mock(),Mock()
        a.poll.return_value=b.poll.return_value=None
        a.wait.side_effect=[subprocess.TimeoutExpired('owned',8),0]
        with patch.object(local_ai,'_accelerator',a),patch.object(local_ai,'_process',b):
            with patch.object(local_ai,'_stopped'):
                local_ai.stop()
        a.kill.assert_called_once()
        b.terminate.assert_called_once()

    def test_read_only(self):
        with tempfile.TemporaryDirectory() as tmp,patch.object(server,'DB',Path(tmp)/'tmp.db'), \
                patch.object(local_ai,'installed',return_value=None),patch.object(server,'workers',create=True) as jobs:
            jobs.handle.return_value={'active':0}
            server.DB.write_bytes(b'bad data')
            before=list(Path(tmp).iterdir())
            checks=server.health()
            self.assertEqual([c['code'] for c in checks][1:2],['MODEL_OFFLINE'])
            self.assertIn('DB_INVALID',str(checks))
            self.assertEqual(server.DB.read_bytes(),b'bad data')
            self.assertEqual(before,list(Path(tmp).iterdir()))
