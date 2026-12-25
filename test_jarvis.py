"""Offline tests. No live actions, microphone, account or outgoing requests."""
import io
import base64
import zipfile
import json
import tempfile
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
                for h in ({}, dict(headers, Origin='null'), dict(headers, Host='bad.example')):
                    with self.assertRaises(HTTPError) as err:
                        http.urlopen(http.Request(base + '/action', b'{}', h))
                    self.assertEqual(err.exception.code, 403)
                    err.exception.close()
                for file in ['jarvis.db', 'server.py', 'jarvis_v3_claude.html']:
                    with self.assertRaises(HTTPError) as err:
                        http.urlopen(base + '/' + file)
                    self.assertEqual(err.exception.code, 404)
                    err.exception.close()
            finally:
                httpd.shutdown()
                worker.join()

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
        with patch.object(server, 'generate', model):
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
        with patch.object(server, 'generate', model):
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


if __name__ == '__main__':
    unittest.main()

