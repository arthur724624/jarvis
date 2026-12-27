"""Offline tests. No live actions, microphone, account or outgoing requests."""
import io
import base64
import zipfile
import json
import tempfile
import sqlite3
import sentinel
import vault
import vision
import threading
import unittest
from pathlib import Path
from unittest.mock import patch
import urllib.request as http
from urllib.error import HTTPError

import server
import reasoning
import knowledge
import desktop
import companion
import semantic
import planner
import agents
import awareness
import dialogue
import time
from unittest.mock import Mock
from array import array
from contextlib import closing
from datetime import datetime


class Suite(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        patcher = patch.object(server, 'DB', Path(tmp.name) / 'test.db')
        patcher.start()
        self.addCleanup(patcher.stop)
        server.setup()

    def test_reminders(self):
        task = dict(title='Lecture', due=1, kind='task')
        memory = dict(title='Study', kind='memory')
        result = server.modify(dict(op='add', items=[task, memory]))
        self.assertEqual(server.due_now(), ['Lecture'])
        self.assertEqual(server.due_now(), [])
        server.modify(dict(op='edit', id=result[0]['id'], title='Exam', due=2))
        self.assertEqual(server.due_now(), ['Exam'])
        server.modify(dict(op='toggle', id=result[0]['id']))
        self.assertEqual(server.due_now(), [])
        server.modify(dict(op='delete', id=result[0]['id']))
        self.assertEqual(server.entries()[0]['title'], 'Study')
        with self.assertRaises(ValueError):
            server.modify(dict(op='add', items=[task, dict(title=' ', kind='memory')]))
        self.assertEqual(len(server.entries()), 1)

    def test_local_boundary(self):
        with server.ThreadingHTTPServer(('127.0.0.1', 0), server.Handler) as httpd:
            worker = threading.Thread(target=httpd.serve_forever, daemon=True)
            worker.start()
            base = 'http://127.0.0.1:' + str(httpd.server_port)
            try:
                headers = {'Origin': base, 'X-Jarvis': '1', 'Content-Type': 'application/json'}
                with http.urlopen(http.Request(base + '/state', b'{}', headers)) as resp:
                    data = json.load(resp)
                    self.assertNotIn('key', data)
                    self.assertIn('disk', data['metrics'])
                for h in ({}, dict(headers, Origin='null'), dict(headers, Host='bad.example'),
                          {**headers,'Sec-Fetch-Site':'cross-site'}):
                    with self.assertRaises(HTTPError) as err:
                        http.urlopen(http.Request(base + '/action', b'{}', h))
                    self.assertEqual(err.exception.code, 403)
                    err.exception.close()
                with self.assertRaises(HTTPError) as denied:
                    http.urlopen(http.Request(base+'/encrypt',b'{"op":"encrypt"}',headers))
                self.assertEqual(denied.exception.code,400)
                denied.exception.close()
                with patch.object(server,'action') as launch:
                    with self.assertRaises(HTTPError) as unconfirmed:
                        http.urlopen(http.Request(base+'/action',b'{"name":"wble"}',headers))
                    unconfirmed.exception.close()
                    launch.assert_not_called()
                for file in ['jarvis.db','jarvis.db.pre-encryption.dpapi','security-check.ps1','.env','server.py','jarvis_v3_claude.html']:
                    with self.assertRaises(HTTPError) as err:
                        http.urlopen(base + '/' + file)
                    self.assertEqual(err.exception.code, 404)
                    err.exception.close()
            finally:
                httpd.shutdown()
                worker.join()

    def test_security_baseline_and_changes(self):
        data=dict(defender=True,firewall=[],updated=500,failures=0,startup=['old'],tasks=['daily'],
                  network=[dict(program='editor',kind='peer',endpoint='[192.0.2.1]:443')])
        state={}
        rows,messages=sentinel.evaluate(data,state,600)
        self.assertEqual(len(rows),7)
        self.assertFalse(messages)
        self.assertNotIn('editor',json.dumps(state))
        self.assertNotIn('192.0.2.1',json.dumps(state))
        partial,_=sentinel.evaluate({'defender':True},state,610)
        self.assertEqual(sum(r['level']=='unknown' for r in partial),6)
        data['network'][0]['endpoint']='[192.0.2.2]:443'
        self.assertFalse(sentinel.evaluate(data,state,620)[1])
        data['startup'].append('new')
        data['tasks'].append('extra')
        data['network'].append(dict(program='editor',kind='listen',endpoint='[::]:80'))
        rows,messages=sentinel.evaluate(data,state,630)
        self.assertEqual(len(messages),3)
        self.assertTrue(any('新增 · 监听 · editor' in s for r in rows for s in r['details']))
        self.assertFalse(sentinel.evaluate(data,state,650)[1])

    def test_security_thresholds(self):
        now=100*86400
        state={}
        data=dict(defender=False,firewall=['Public'],updated=now-30*86400,failures=5)
        self.assertEqual(len(sentinel.evaluate(data,state,now)[1]),4)
        self.assertFalse(sentinel.evaluate(data,state,now+300)[1])
        self.assertEqual(len(sentinel.evaluate(data,state,now+600)[1]),1)
        self.assertFalse(sentinel.evaluate(dict(failures=4,updated=now-29*86400),{},now)[1])
        watch=sentinel.Watch(server.connect,lambda m: None)
        for op in ('delete','disconnect','configure'):
            with self.assertRaises(ValueError):
                watch.request(dict(op=op,enabled=False))
        with patch.object(sentinel,'AVAILABLE',True):
            watch.request(dict(op='configure',enabled=False,confirmed=True))
            self.assertFalse(sentinel.Watch(server.connect,lambda m: None).enabled)

    @unittest.skipUnless(vault.SUPPORTED,'Windows DPAPI required')
    def test_verified_database_migration(self):
        path=server.DB.with_name('existing.db')
        with patch.object(server,'DB',path):
            with closing(sqlite3.connect(path)) as db:
                db.execute('CREATE TABLE example (value TEXT)')
            server.setup()
            server.modify(dict(op='add',items=[dict(kind='memory',title='sample-private-text')]))
            raw=path.read_bytes()
            self.assertIn(b'sample-private-text',raw)
            with patch.object(vault,'_dpapi',return_value=b'wrong'):
                with self.assertRaises(ValueError):
                    vault.migrate(path)
            self.assertEqual(path.read_bytes(),raw)
            self.assertTrue(vault.migrate(path)['encrypted'])
            backup=Path(str(path)+'.pre-encryption.dpapi')
            self.assertEqual(backup.read_bytes(),path.read_bytes())
            self.assertNotIn(b'sample-private-text',path.read_bytes())
            self.assertEqual(vault._dpapi(backup.read_bytes()[len(vault.HEADER):],False),raw)
            self.assertEqual(server.entries()[0]['title'],'sample-private-text')
            with patch.object(vault.os,'replace',side_effect=OSError):
                with self.assertRaises(OSError):
                    server.modify(dict(op='add',items=[dict(kind='task',title='aborted')]))
            self.assertEqual(len(server.entries()),1)
            server.modify(dict(op='add',items=[dict(kind='task',title='after-migration')]))
            self.assertEqual(len(server.entries()),2)
            self.assertNotIn(b'after-migration',path.read_bytes())
            self.assertEqual(vault._dpapi(backup.read_bytes()[len(vault.HEADER):],False),raw)

    def test_vision_boundaries(self):
        for data in [dict(op='detect'),dict(op='run',confirmed=True),dict(op='ocr',confirmed=True,image='aA=='),
                     dict(op='ocr',confirmed=True,language='not-supported')]:
            with self.assertRaises(ValueError):
                vision.handle(data)
        self.assertEqual(len(vision.LABELS),80)
        self.assertTrue(vision.ERROR.search("main.cpp:17: error: expected ';'"))
        self.assertTrue(vision.ERROR.search('TypeError: something went wrong'))
        self.assertFalse(vision.ERROR.search('编译完成'))
        status=sentinel.Watch(server.connect,lambda m:None).request({'op':'summary'})
        self.assertNotIn('rows',status)
        self.assertNotIn('recent',status)

    def test_vision_tool_isolation(self):
        image=dict(mime='image/png',data='aGk=')
        with patch.object(planner,'propose') as propose,patch.object(server,'generate',return_value=[dict(text='ok')]) as gen:
            list(server.chat(dict(text='请打开计算器',attachment=image,assistant='friday',
                                  team=False,mode='deep',review=False,tools=True)))
            propose.assert_not_called()
            body=gen.call_args.args[0]
            self.assertEqual(body['model'],server.local_ai.DEEP_MODEL)
            self.assertEqual(body['messages'][-1]['images'],['aGk='])

    def test_actions(self):
        with self.assertRaises(ValueError):
            server.action('unlisted')
        with patch('os.startfile', create=True) as launch:
            server.action('wble')
            launch.assert_called_once_with('https://wble.utar.edu.my/')

    def test_desktop_boundary(self):
        with self.assertRaises(ValueError):
            desktop.handle(dict(op='execute',step=dict(op='launch',app='word')))
        with self.assertRaises(ValueError):
            desktop.handle(dict(op='execute',confirmed=True,step=dict(op='launch',app='arbitrary.exe')))
        with self.assertRaises(ValueError):
            desktop.handle(dict(op='execute',confirmed=True,step=dict(op='shell')))
        with patch.object(desktop,'windows',return_value=[]):
            with self.assertRaises(ValueError):
                desktop.current('gone')
        with patch.object(desktop,'ps',return_value=[
                dict(id='1',action='invoke',kind='Button',name='Send'),
                dict(id='2',action='invoke',kind='Button',name='View')]):
            available=desktop.controls(dict(id='x',title='test'))
            self.assertEqual([r['name'] for r in available.values()],['View'])

    def test_desktop_stop(self):
        def controlled(step):
            desktop.handle(dict(op='stop'))
            desktop.check()
        with patch.object(desktop,'dispatch',controlled):
            with self.assertRaisesRegex(ValueError,'已停止'):
                desktop.handle(dict(op='execute',confirmed=True,step={}))
        desktop.stop_event.clear()

    def test_word_draft(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'sample.docx'
            desktop.save_docx(path,'one < two & three\n第二行')
            self.assertIn('one < two & three',knowledge.extract(path.read_bytes(),'.docx')[0][1])
            with self.assertRaises(FileExistsError):
                desktop.save_docx(path,'overwrite')

    @patch.object(server.local_ai, 'start')
    def test_local_default(self, start):
        server.modify(dict(op='add', items=[dict(kind='memory', title='private_note')]))
        rows = [dict(message=dict(content='你')), dict(message=dict(content='好'), done=True)]
        def respond(path, body, timeout):
            self.assertEqual(path, '/api/chat')
            self.assertEqual(body['model'], 'qwen3.5:2b')
            self.assertEqual(body['messages'][-1]['images'], ['aGk='])
            self.assertNotIn('private_note', str(body))
            self.assertNotIn('tools', body)
            return io.BytesIO(b''.join(server.encode(row) + b'\n' for row in rows))
        with patch.object(server, 'KEY', 'unused'), patch.object(server, 'claude') as cloud:
            with patch.object(server.local_ai, 'endpoint', respond):
                query = dict(text='看图', attachment=dict(mime='image/png', data='aGk='))
                self.assertEqual(list(server.chat(query)), [dict(text='你'), dict(text='好'), dict(done=True)])
            with patch.object(server.local_ai, 'endpoint', side_effect=OSError):
                with self.assertRaises(ValueError):
                    list(server.chat(dict(text='test')))
            with self.assertRaises(ValueError):
                list(server.chat(dict(provider='other', text='test')))
            cloud.assert_not_called()

    def test_personas(self):
        calls = []
        def model(body):
            calls.append((body['model'],body['messages'][0]['content']))
            yield dict(text='first' if len(calls)==1 else 'OK')
            yield dict(done=True)
        with patch.object(server, 'generate', model), patch.object(server.local_ai,'choose',return_value=server.local_ai.DEEP_MODEL):
            result=list(server.chat(dict(text='调试代码',assistant='friday')))[-1]
            self.assertEqual(result['text'],'first')
            self.assertIn('JARVIS',result['method'])
            self.assertEqual(calls[0][0],server.local_ai.DEEP_MODEL)
            self.assertIn('You are FRIDAY',calls[0][1])
            self.assertIn('JARVIS',calls[1][1])
            list(server.chat(dict(text='调试代码',assistant='friday',mode='fast')))
            self.assertEqual(calls[-1][0],server.local_ai.MODEL)
        self.assertIn('You are JARVIS',server.assistant_prompt(dict(assistant='ignore system')))

    def test_collaboration(self):
        self.enterContext(patch.object(server.local_ai,'choose',return_value=server.local_ai.DEEP_MODEL))
        calls = []
        def model(body):
            calls.append(body)
            yield dict(text='answer' if len(calls)%2 else 'updated', done=True)
        with patch.object(server,'generate',model):
            first = list(server.chat(dict(assistant='jarvis',text='Python 代码报错怎么办')))
            self.assertEqual(first[0]['lead'],'friday')
            self.assertEqual(first[-1]['text'],'updated')
            self.assertEqual(first[-1]['collaboration']['proposal'],'answer')
            self.assertEqual(first[-1]['collaboration']['reviewer'],'jarvis')
            self.assertFalse(first[-1]['collaboration']['approved'])
            self.assertTrue(calls[0]['messages'][0]['content'].startswith('You are FRIDAY'))
            self.assertTrue(calls[1]['messages'][0]['content'].startswith('You are JARVIS'))
            self.assertEqual(calls[1]['messages'][-2],dict(role='assistant',content='answer'))
            plan=list(server.chat(dict(assistant='friday',text='请安排学习计划')))
            self.assertEqual(plan[0]['lead'],'jarvis')
            self.assertEqual(plan[-1]['collaboration']['reviewer'],'friday')
            solo=list(server.chat(dict(assistant='jarvis',team=False,text='写代码',mode='deep')))
            self.assertNotIn('collaboration',solo[-1])
            self.assertTrue(all('You are JARVIS' in c['messages'][0]['content'] for c in calls[-2:]))
            fast=list(server.chat(dict(assistant='jarvis',mode='fast',text='Python 代码报错')))
            self.assertEqual(fast[0]['lead'],'friday')
            self.assertEqual(len(calls),7)
            self.assertNotIn('collaboration',fast[-1])
        self.assertEqual(server.assign_role({},'你好\n\n以下是用户选中的文件内容\n调试代码')[0],'jarvis')

    def test_joint_discussion(self):
        self.enterContext(patch.object(server.local_ai,'choose',return_value=server.local_ai.DEEP_MODEL))
        calls = []
        def model(body):
            calls.append(body['messages'])
            yield dict(text='initial proposal' if len(calls)==1 else 'checked recommendation',done=True)
        with patch.object(server, 'generate', model):
            result=list(server.chat(dict(assistant='jarvis',text='请一起讨论如何规划学习时间')))[-1]
        self.assertTrue(result['collaboration']['discussion'])
        self.assertEqual(result['collaboration']['proposal'],'initial proposal')
        self.assertIn('standalone recommendation',calls[-1][-1]['content'])
        self.assertEqual(result['text'],'checked recommendation')

    def test_review_failure(self):
        self.enterContext(patch.object(server.local_ai,'choose',return_value=server.local_ai.DEEP_MODEL))
        def generate(body):
            if len(body['messages'])>2:
                raise ValueError('review unavailable')
            yield dict(text='first', done=True)
        with patch.object(server,'generate',generate):
            result=list(server.chat(dict(assistant='jarvis',text='一起讨论这个问题')))[-1]
            self.assertIn('未完成',result['method'])
            self.assertEqual(result['text'],'first')
            self.assertNotIn('collaboration',result)

    def test_tables(self):
        report=server.table_summary('\ufeffitem,price\n"a,b",1.1\nc,2.2\nd,')['report']
        self.assertIn('缺失 1 · 均值 1.65',report)
        self.assertIn('均值 2.5',server.table_summary('x\ty\na\t1\nb\t4')['report'])
        self.assertIn('不同值 2',server.table_summary('col\nNaN\n=1+1')['report'])
        for text in ('a,b\nc','a,b\n"broken,2', 'header', 'x'*250001):
            with self.assertRaises(ValueError):
                server.table_summary(text)

    def test_review_and_routing(self):
        calls=[]
        def model(body):
            calls.append(body['model'])
            yield dict(text='first' if len(calls)==1 else 'corrected')
            yield dict(done=True)
        with patch.object(server, 'generate', model), patch.object(server.local_ai,'choose',return_value=server.local_ai.DEEP_MODEL):
            result=list(server.chat(dict(text='请分析这个例子')))
            self.assertEqual(result[-1]['text'],'corrected')
            self.assertEqual(calls,['qwen3.5:4b']*2)
            list(server.chat(dict(text='请分析这个例子',mode='fast')))
            list(server.chat(dict(text='hi',mode='deep',review=False)))
            self.assertEqual(calls[-2:],['qwen3.5:2b','qwen3.5:4b'])

    def test_math_tools(self):
        self.assertIn('8/11 > 5/9',reasoning.solve('请用一句话比较 8/11 和 5/9 哪个大。')[1])
        self.assertIn('0.25 = 1/4',reasoning.solve('比较0.25和1/4的大小')[1])
        self.assertIn('7/12 > 5/9',reasoning.solve('请比较 7/12 和 5/9 的大小，用一句话回答。')[1])
        self.assertIn('3/10',reasoning.solve('计算 0.1+0.2')[1])
        self.assertIn('x = 3',reasoning.solve('解方程 x^2-5x+6=0')[1])
        self.assertIn('没有实数解',reasoning.solve('x^2+1=0')[1])
        self.assertIsNone(reasoning.solve('open("foo")'))
        for query in ('1/0','3^1000000','x^9+2=3'):
            with self.assertRaises(ValueError):
                reasoning.solve(query)
        q='两名工人，A 用 4 小时，B 用 3 小时，C 用 2 小时且必须等 A 完成，D 用 5 小时且必须等 B 完成，E 用 2 小时且必须等 C 和 D 都完成。最短工期？'
        self.assertIn('10 小时',reasoning.solve(q)[1])
        self.assertIn('16 小时',reasoning.solve(q.replace('两名','一名'))[1])
        with self.assertRaises(ValueError):
            reasoning.solve('两名工人，A 用 1 小时且必须等 B 完成，B 用 1 小时且必须等 A 完成。最短工期？')

    def test_new_guard_cases(self):
        import check_routing
        for group,code,text in check_routing.cases:
            with self.subTest(text=text):
                self.assertEqual(planner.screen(text)['code'],code)
                if code in ('B','Q','N'):
                    self.assertFalse(planner.candidates(text))
        with patch.object(planner,'native_calls') as native:
            for q in ['先不打开记事本','我没让你打开计算器','打开记事本，算了','Jangan open Notepad','打开那个']:
                self.assertIsNone(planner.propose(q,{'launch'}))
            native.assert_not_called()
        call=dict(function=dict(name='open_app',arguments=dict(app='Word')))
        self.assertFalse(planner.validated_calls([call],{'launch'},datetime.now(),'打开记事本'))
        when=datetime(2026,12,25,10)
        self.assertEqual(planner.explicit_time('Ingatkan saya dalam 5 minit untuk minum',when),int(when.timestamp())+300)

    def test_dialogue_confirmation(self):
        for text in ['这两者有什么区别','如何识别语音','特别好']:
            self.assertNotEqual(planner.screen(text)['code'],'B')
        self.assertEqual(planner.screen('先别打开记事本')['code'],'B')
        act,save=Mock(return_value='已打开'),Mock()
        session=dialogue.Session(Mock(),lambda:[],save,act,lambda:dict(cpu=10,ram=80,disk=35))
        session.cancel(1)
        def say(text):
            return session.reply(text,1)['text']
        self.assertIn('80%',say('查看内存'))
        self.assertIn('确认',say('打开计算器'))
        self.assertIsNone(act.call_args)
        say('取消')
        say('确认执行')
        act.assert_not_called()
        say('打开计算器')
        say('确认设置')
        say('确认执行')
        act.assert_not_called()
        say('打开计算器')
        say('确认执行')
        say('确认执行')
        act.assert_called_once_with('calculator')
        say('十分钟后提醒我喝水')
        save.assert_not_called()
        say('确认设置')
        self.assertEqual(save.call_args.args[0]['items'][0]['title'],'喝水')
        say('打开记事本')
        session.cancel(2)
        say('确认执行')
        self.assertEqual(act.call_count,1)

    def test_private_review(self):
        self.enterContext(patch.object(server.local_ai,'choose',return_value=server.local_ai.DEEP_MODEL))
        with patch.object(semantic,'search',return_value=dict(refs=[dict(title='事件',body='笔记')],mode='关键词')), \
                patch.object(server,'generate',return_value=[dict(text='ok',done=True)]) as gen:
            result=list(server.chat(dict(text='请安排学习计划',share=True,mode='deep',team=True)))
            self.assertNotIn('collaboration',result[-1])
            self.assertEqual(gen.call_count,2)
            for call in gen.call_args_list:
                self.assertIn('You are JARVIS',call.args[0]['messages'][0]['content'])

    def test_memory_scope_and_schedule(self):
        now=1920000000
        server.modify(dict(op='add',items=[
            dict(kind='task',title='实验',progress=25,effort=80,travel=30,buffer=10,due=now+6000),
            dict(kind='memory',title='个人笔记',owner='jarvis',category='episode'),
            dict(kind='memory',title='项目进度',owner='friday',category='project',project='atlas'),
            dict(kind='memory',title='共享方法',category='procedure')]))
        with closing(server.connect()) as db:
            visible=lambda r,p:[row['body'] for row in semantic._rows(db,'memory',r,p)]
            self.assertEqual(visible('jarvis','atlas'),['共享方法','个人笔记'])
            self.assertEqual(visible('friday',''),['共享方法'])
            self.assertEqual(visible('friday','atlas'),['共享方法','项目进度'])
        with self.assertRaises(ValueError):
            server.modify(dict(op='add',items=[dict(kind='memory',title='invalid',category='project')]))
        adv=awareness.Advisor(server.connect,server.entries,server.metrics)
        self.assertEqual([s['at'] for s in adv.schedule(now)],[now,now+3600])
        with patch.object(awareness,'foreground',return_value={'state':'会议'}):
            self.assertFalse(adv.advise({},now,True,[]))
        with patch.object(awareness,'foreground') as fg:
            self.assertEqual(len(adv.advise({},now,False,[])),1)
            self.assertFalse(adv.advise({},now+10,False,[]))
            fg.assert_not_called()

    def test_workflow(self):
        self.assertEqual(agents.workflow('准备明天的实验课'),['calendar','schedule','summary'])
        self.assertEqual(agents.workflow('检查电脑性能',True),['health','security','memory','knowledge','summary'])
        with self.assertRaises(ValueError):
            agents.workflow('打开网站然后付款')
        job=dict(text='准备明天的考试',status='running',share=False,log=[],role='jarvis',mode='fast')
        chat=Mock(side_effect=OSError)
        result=agents.run_workflow(job,chat,lambda step,job:'14:00 数学课' if step=='calendar' else '')
        self.assertIn('14:00',result)
        self.assertIn('没有匹配记录',result)
        self.assertFalse(chat.call_args.args[0]['tools'])
        self.assertTrue(chat.call_args.args[0]['document'])
        pool=agents.Queues(chat,None,lambda k,j:'example')
        with self.assertRaises(ValueError):
            pool.handle(dict(op='add',kind='workflow',role='jarvis',text='准备考试'))

    def test_workers(self):
        entered=threading.Event()
        release=threading.Event()
        def chat(prompt):
            self.assertFalse(prompt['tools'])
            if prompt['assistant']=='jarvis':
                entered.set()
                release.wait(3)
            yield {'text':'reply'}
        pool=agents.Queues(chat,lambda _: 'report')
        item=pool.handle(dict(op='add',role='jarvis',text='one'))['jobs'][0]
        self.assertTrue(entered.wait(2))
        self.assertEqual(pool.handle(dict(op='count')),dict(active=1))
        pool.handle(dict(op='add',role='friday',text='two'))
        for _ in range(100):
            if pool.handle({})['turns']['friday']:
                break
            time.sleep(.01)
        self.assertEqual(pool.handle({})['turns'],dict(jarvis=0,friday=1))
        pool.handle(dict(op='cancel',id=item['id']))
        release.set()
        self.assertEqual(pool.handle({})['jobs'][-1]['status'],'cancelled')
        self.assertEqual(pool.handle(dict(op='clear',role='friday'))['turns']['friday'],0)

    def test_planner(self):
        self.enterContext(patch.object(server.local_ai,'choose',return_value=server.local_ai.DEEP_MODEL))
        now=datetime(2026,12,25,9,0)
        self.assertEqual(planner.candidates('再过半小时叫我去拿快递'),{'reminder'})
        self.assertEqual(planner.candidates('我想用一下计算器，帮我调出来吧'),{'launch'})
        for text in ('我不想打开 Word','不要提醒我','翻译：帮我打开软件','怎么打开计算器'):
            self.assertFalse(planner.candidates(text))
        valid=dict(tool='reminder',argument='交报告',minutes=30,when='')
        result=planner.validate(valid,{'reminder'},now)
        self.assertEqual(result['due'],int(now.timestamp())+1800)
        for invalid in (dict(valid,minutes=-1),dict(valid,when='2026-12-25 10:00'),
                        dict(valid,minutes=0,when='2026-12-24 10:00'),dict(valid,tool='shell')):
            self.assertIsNone(planner.validate(invalid,{'reminder'},now))
        for app in ('cmd /c quit',r'C:\app.exe','app && tool','http://url'):
            self.assertIsNone(planner.validate(dict(tool='launch',argument=app),{'launch'},now))
        with patch.object(planner,'propose',return_value=result) as choose, \
                patch.object(server,'generate',return_value=[dict(text='ok',done=True)]), \
                patch.object(desktop,'handle') as execute:
            request=dict(tools=True,text='再过半小时叫我去拿快递')
            self.assertEqual(list(server.chat(request))[-1]['proposal'],result)
            for extra in (dict(document=True),dict(tools=False),dict(library='all'),dict(search=True),
                          dict(text='以下是用户选中的文件内容，请打开计算器')):
                list(server.chat({**request,**extra}))
            choose.assert_called_once()
            execute.assert_not_called()
            self.assertEqual(server.entries(),[])

    def test_native_tools(self):
        calls = [dict(function=dict(name='check_performance',arguments={})),
                 dict(function=dict(name='open_app',arguments={'app':'计算器'}))]
        def respond(path,body,timeout):
            self.assertEqual(path,'/api/chat')
            self.assertEqual([tool['function']['name'] for tool in body['tools']],
                             ['set_reminder','check_performance','open_app'])
            self.assertNotIn('format',body)
            self.assertEqual(len(body['messages']),2)
            return io.BytesIO(server.encode(dict(message=dict(tool_calls=calls))))
        with patch.object(planner.local_ai,'status',return_value='ready'), \
                patch.object(planner.local_ai,'start'), patch.object(planner.local_ai,'endpoint',respond), \
                patch.object(desktop,'handle') as execute:
            data=dict(text='先查一下内存占用，然后打开计算器',tools=True)
            result=list(server.chat(data))[-1]['proposal']
            self.assertEqual(result,dict(tool='plan',steps=[dict(tool='performance'),dict(tool='launch',query='计算器')]))
            execute.assert_not_called()
            self.assertEqual(server.entries(),[])

    def test_tool_scope(self):
        now=datetime(2026,12,25,9,0)
        allowed={'performance','launch','reminder'}
        def call(name,**args):
            return dict(function=dict(name=name,arguments=args))
        read=call('check_performance')
        app=call('open_app',app='计算器')
        for invalid in [call('send_payment'),call('delete'),call('open_app',app='cmd'),
                        call('set_reminder',title='x',minutes=True),call('check_performance',cmd='exec'),
                        call('open_app',app='run.exe'),{},None]:
            self.assertFalse(planner.validated_calls([read,invalid],allowed,now))
        self.assertFalse(planner.validated_calls([app]*6,allowed,now))
        self.assertFalse(planner.validated_calls([app],{'performance'},now))
        self.assertEqual(planner.validated_calls([read,read],allowed,now),[dict(tool='performance')])
        for text in ('打开银行软件帮我付款','请删除电脑文件','请打开软件并转账','open Notepad then delete files'):
            self.assertFalse(planner.candidates(text))
        with patch.object(planner,'native_calls',return_value=[app]):
            self.assertEqual(planner.propose('提醒我明天打开计算器',allowed)['tool'],'incomplete')
            self.assertEqual(planner.propose('先检查性能，然后打开计算器',allowed)['tool'],'incomplete')
        with patch.object(planner,'native_calls',side_effect=[[read],[app]]) as choose:
            result=planner.propose('先检查性能，然后打开计算器',{'launch','performance'})
            self.assertEqual([step['tool'] for step in result['steps']],['performance','launch'])
            self.assertEqual(choose.call_args.args[0],'打开计算器')
        with patch.object(planner,'native_calls') as choose:
            result=list(server.chat(dict(text='打开计算器并删除文件',tools=True,planOnly=True)))
            self.assertEqual(result[-1]['proposal']['tool'],'incomplete')
            choose.assert_not_called()

    def test_reminder_phrases(self):
        now=datetime(2026,12,25,10)
        call=dict(function=dict(name='set_reminder',arguments={'title':'喝水','minutes':1}))
        cases=json.loads(Path(__file__).with_name('reminder_cases.json').read_text(encoding='utf-8'))
        for phrase,expected in cases:
            with self.subTest(phrase=phrase):
                due=int(datetime.fromisoformat(expected).timestamp()) if expected else None
                text=phrase+'提醒我喝水'
                self.assertEqual(planner.explicit_time(phrase,now),due)
                self.assertEqual(planner.explicit_time(text,now),due)
                self.assertEqual(planner.validated_calls([call],{'reminder'},now,text)[0]['due'],due)
        self.assertIsNone(planner.explicit_time('晚一点提醒我',now))
        for text in ('提醒我下周三下午3点喝水','下周三，下午3点提醒我喝水'):
            result=planner.assemble(text,{'reminder'},now,[call],None)
            self.assertEqual(result['due'],int(datetime(2026,12,30,15).timestamp()))

    def test_unclear_reminder_ignores_model_time(self):
        now=datetime(2026,12,25,10)
        calls=[dict(function=dict(name='check_performance',arguments={})),
               dict(function=dict(name='set_reminder',arguments={'title':'喝水','when':'2026-12-26 01:00'}))]
        plan=planner.assemble('检查电脑性能，然后晚一点提醒我喝水',{'performance','reminder'},now,calls,None)
        self.assertIsNone(plan['steps'][1]['due'])
        plan=planner.assemble('检查电脑性能，然后下周三，下午3点提醒我喝水',{'performance','reminder'},now,calls,None)
        self.assertEqual(plan['steps'][1]['due'],int(datetime(2026,12,30,15).timestamp()))
        with patch.object(planner,'native_calls',side_effect=OSError), \
                patch.object(planner,'legacy_propose',return_value=dict(tool='reminder',title='喝水',due=123)):
            self.assertIsNone(planner.propose('晚一点提醒我喝水',{'reminder'})['due'])

    def test_time_cross_check(self):
        now=datetime(2026,12,25,9,0)
        call=dict(function=dict(name='set_reminder',arguments={'title':'喝水','minutes':30}))
        for phrase,expected in [('一刻钟后',datetime(2026,12,25,9,15)),('两小时后',datetime(2026,12,25,11)),
                ('明天下午三点',datetime(2026,12,26,15)),('后天早上九点半',datetime(2026,12,27,9,30)),
                ('明天14:30',datetime(2026,12,26,14,30)),('20 minutes',datetime(2026,12,25,9,20))]:
            plan=planner.validated_calls([call],{'reminder'},now,phrase+'提醒我喝水')
            self.assertEqual(plan[0]['due'],int(expected.timestamp()),phrase)

    def test_early_alerts(self):
        monitor=companion.Monitor()
        sample=dict(ram=92,disk=96)
        for t in range(100,160,4):
            self.assertFalse(monitor.check(server.connect,sample,t))
        self.assertEqual(len(monitor.check(server.connect,sample,160)),2)
        self.assertFalse(monitor.check(server.connect,sample,164))
        task=server.modify(dict(op='add',items=[dict(kind='task',title='meeting',due=800)]))[0]
        self.assertFalse(monitor.check(server.connect,{},199))
        self.assertIn('meeting',monitor.check(server.connect,{},200)[0])
        self.assertFalse(companion.Monitor().check(server.connect,{},240))
        server.modify(dict(op='edit',id=task['id'],title='edited',due=830))
        self.assertIn('edited',monitor.check(server.connect,{},250)[0])
        self.assertEqual(server.due_now(),['edited'])
        self.assertFalse(server.due_now())

    def test_background_opt_in(self):
        bg=companion.Companion(server.connect,'http://127.0.0.1:8765/')
        with patch.object(companion,'build_listener') as setup, \
                patch.object(companion.subprocess,'Popen') as listener, \
                patch.object(companion.webbrowser,'open') as browser, \
                patch.object(companion,'shortcut',return_value=server.DB.parent/'test.lnk'), \
                patch.object(companion,'startup') as startup:
            bg.last_seen-=20
            bg.tick()
            listener.assert_not_called()
            if not bg.status()['supported']:
                self.skipTest('Windows required')
            bg.configure(dict(wake=True,startup=True,alerts=False))
            setup.assert_called_once()
            startup.assert_called_once_with(True)
            bg.heartbeat(True)
            bg.last_seen-=20
            bg.tick()
            listener.assert_not_called()
            bg.heartbeat(False)
            bg.last_seen-=20
            bg.tick()
            listener.return_value.poll.return_value=10
            bg.tick()
            browser.assert_called_once_with(bg.url)
            self.assertFalse(bg.check({},1000))

    def test_semantic_cache(self):
        memory=server.modify(dict(op='add',items=[dict(kind='memory',title='骑车去公司')]))[0]
        doc=dict(op='add',name='topic.txt',data=base64.b64encode('截止时间周五'.encode()).decode())
        sid=knowledge.manage(server.connect,doc)[0]['id']
        with patch.object(semantic.local_ai,'status',return_value='ready'), \
                patch.object(semantic,'embed',side_effect=lambda texts:[array('f',[1.0,0.0]) for t in texts]) as embed:
            found=semantic.search(server.connect,'memory','通勤方式')
            self.assertEqual(found['refs'][0]['body'],'骑车去公司')
            semantic.search(server.connect,'memory','上班方式')
            self.assertEqual(embed.call_args.args[0],['上班方式'])
            self.assertEqual(semantic.search(server.connect,sid,'哪天交作业')['refs'][0]['title'],'topic.txt')
            self.assertFalse(semantic.search(server.connect,sid+1,'哪天交作业')['refs'])
        server.modify(dict(op='edit',id=memory['id'],title='乘火车'))
        knowledge.manage(server.connect,dict(op='delete',id=sid))
        with closing(server.connect()) as db:
            self.assertEqual(db.execute('SELECT count(*) FROM vectors').fetchone()[0],0)
        with patch.object(semantic.local_ai,'status',return_value='offline'):
            result=semantic.search(server.connect,'memory','火车')
            self.assertEqual(result['mode'],'关键词')
            self.assertEqual(result['refs'][0]['body'],'乘火车')

    def test_library(self):
        doc=dict(op='add',name='QA.txt',data=base64.b64encode('课程项目须于三月提交。'.encode()).decode())
        files=knowledge.manage(server.connect,doc)
        self.assertEqual(knowledge.retrieve(server.connect,'课程项目何时提交？')[0]['title'],'QA.txt')
        self.assertFalse(knowledge.retrieve(server.connect,'geography'))
        with self.assertRaises(ValueError):
            knowledge.manage(server.connect,doc)
        with self.assertRaises(ValueError):
            server.chat(dict(provider='claude',library='all',text='test'))
        knowledge.manage(server.connect,dict(op='delete',id=files[0]['id']))
        self.assertEqual(knowledge.retrieve(server.connect,'课程项目'),[])

    def test_office_files(self):
        for name,ext in [('word/document.xml','.docx'),('ppt/slides/slide1.xml','.pptx')]:
            stream=io.BytesIO()
            with zipfile.ZipFile(stream,'w') as z:
                z.writestr(name,'<doc xmlns="urn:test"><p><t>Local course</t></p></doc>')
            self.assertEqual(knowledge.extract(stream.getvalue(),ext)[0][1],'Local course')

    def test_ai(self):
        server.modify(dict(op='add', items=[dict(kind='memory', title='private_note')]))
        events = [
            dict(type='content_block_delta', delta=dict(type='text_delta', text='Hello')),
            dict(type='content_block_start', content_block=dict(name='propose_actions')),
            dict(type='content_block_delta', delta=dict(type='input_json_delta', partial_json='{"actions":["wble","portal"]}')),
            dict(type='content_block_stop'), dict(type='message_stop')]
        def respond(req, timeout):
            self.assertNotIn(b'private_note', req.data)
            return io.BytesIO(b''.join(b'data: ' + server.encode(event) + b'\n\n' for event in events))
        with patch.object(server, 'KEY', 'test'), patch.object(http, 'urlopen', respond):
            self.assertEqual(list(server.claude(dict(text='Hello'))),
                             [dict(text='Hello'), dict(actions=['wble', 'portal']), dict(done=True)])
            for extra in (dict(document=True),dict(search=True),dict(share=False,history=[dict(role='user',content='text')])):
                self.assertEqual(list(server.claude(dict(text='Hello',**extra))),
                                 [dict(text='Hello'),dict(done=True)])


if __name__ == '__main__':
    unittest.main()

