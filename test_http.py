"""The loopback web service: routes, one-time permits, confirmations and error texts. No model, no device, no real database."""
from contextlib import closing
from http import client
from unittest.mock import Mock,patch
from urllib import request
from urllib.error import HTTPError
import base64
import io
import json
import threading
import time
import unittest

import awareness
import desktop
import dispatch
import engine246
import local_ai
import pulse
import server
import vault
from test_round2 import Fixture

JPEG=base64.b64encode(b'\xff\xd8\xff\xe0'+b'\0'*64).decode()


class Web(Fixture):
    def setUp(self):
        super().setUp()
        self.httpd=self.enterContext(server.ThreadingHTTPServer(('127.0.0.1',0),server.Handler))
        worker=threading.Thread(target=self.httpd.serve_forever,kwargs=dict(poll_interval=.02),daemon=True)
        worker.start()
        self.addCleanup(worker.join)
        self.addCleanup(self.httpd.shutdown)
        self.base=f'http://127.0.0.1:{self.httpd.server_port}'

    def patch(self,target,name,value=None):
        p=patch.object(target,name,value if value is not None else Mock())
        self.addCleanup(p.stop)
        return p.start()

    def send(self,path,data,raw=None):
        head={'Origin':self.base,'X-Jarvis':'1','Content-Type':'application/json'}
        req=request.Request(self.base+path,raw if raw is not None else json.dumps(data).encode(),head)
        try:
            with request.urlopen(req,timeout=5) as answer:
                return answer.status,answer.read()
        except HTTPError as exc:
            with exc:
                return exc.code,exc.read()

    def call(self,path,data):
        status,body=self.send(path,data)
        return status,json.loads(body)

    def test_a_permit_runs_its_action_once(self):
        act=self.patch(server,'action',Mock(return_value='已发出启动请求。'))
        order=dict(name='calculator',confirmed=True)
        self.assertEqual(self.call('/permit',dict(route='action',payload=dict(name='calculator')))[0],400)
        ticket=self.call('/permit',dict(route='action',payload=order))[1]['ticket']
        # A ticket is bound to one payload.
        self.assertEqual(self.call('/action',dict(name='notepad',confirmed=True,ticket=ticket))[0],400)
        self.assertEqual(self.call('/action',dict(order,ticket=ticket))[0],400)
        act.assert_not_called()
        ticket=self.call('/permit',dict(route='action',payload=order))[1]['ticket']
        self.assertEqual(self.call('/action',dict(order,ticket=ticket)),(200,dict(message='已发出启动请求。')))
        self.assertEqual(self.call('/action',dict(order,ticket=ticket))[0],400)
        act.assert_called_once_with('calculator')

    def test_a_spoken_reminder_is_saved_once_after_its_preview(self):
        self.assertNotIn('ticket',self.call('/intent',dict(text='明天上午9点提醒我交报告'))[1]['preview'])
        got=self.call('/intent',dict(text='明天上午9点提醒我交报告',preview=True))[1]['preview']
        self.assertEqual((got['title'],server.entries()),('交报告',[]))
        item=dict(title=got['title'],due=got['due'])
        save=dict(op='reminder',confirmed=True,item=item,ticket=got['ticket'],project='')
        for wrong in (dict(ticket='x'),dict(project='其他'),dict(item=dict(item,title='交别的')),dict(item=dict(item,due=got['due']+60)),dict(confirmed=False)):
            with self.subTest(wrong=wrong):
                self.assertEqual(self.call('/entries',dict(save,**wrong))[0],400)
        self.assertEqual(server.entries(),[])
        # A repeated answer of the page must not add a second entry.
        for _ in range(2):
            status,rows=self.call('/entries',save)
            self.assertEqual((status,[(r['title'],r['due']) for r in rows]),(200,[('交报告',got['due'])]))
        self.assertNotIn('preview',self.call('/intent',dict(text='打开计算器',preview=True))[1])

    def test_a_form_reminder_replaces_its_old_ticket(self):
        item=dict(title='喝水',due=int(self.today.timestamp())+600,repeat='daily')
        first=self.call('/intent',dict(op='form',item=item))[1]['ticket']
        second=self.call('/intent',dict(op='form',item=item,prior=first))[1]['ticket']
        self.assertEqual(self.call('/entries',dict(op='reminder',confirmed=True,item=item,ticket=first))[0],400)
        for change in (dict(title='别的'),dict(due=item['due']+60),dict(repeat='')):
            with self.subTest(change=change):
                self.assertEqual(self.call('/entries',dict(op='reminder',confirmed=True,item=dict(item,**change),ticket=second))[0],400)
        # A shown reminder can be confirmed for five minutes.
        with patch.object(dispatch.time,'monotonic',return_value=time.monotonic()+301):
            self.assertEqual(self.call('/entries',dict(op='reminder',confirmed=True,item=item,ticket=second))[0],400)
        self.assertEqual(server.entries(),[])
        self.assertEqual([r['repeat'] for r in self.call('/entries',dict(op='reminder',confirmed=True,item=item,ticket=second))[1]],['daily'])
        for wrong in (dict(title='',due=5),dict(title='x',due='5'),dict(title='x',due=5,repeat='yearly'),5):
            self.assertEqual(self.call('/intent',dict(op='form',item=wrong))[0],400)

    def test_an_unknown_result_must_be_checked_first(self):
        self.patch(server,'action',Mock(side_effect=OSError))
        order=dict(name='calculator',confirmed=True)
        ticket=self.call('/permit',dict(route='action',payload=order))[1]['ticket']
        status,answer=self.call('/action',dict(order,ticket=ticket))
        self.assertEqual((status,answer['error']),(400,'连接或启动失败，请检查网络、软件安装与权限。'))
        pending=self.call('/permit',dict(route='action',payload=order))[1]
        self.assertEqual(set(pending),{'unresolved'})
        # Checking the old result gives no permission by itself. The user has to ask again.
        self.assertEqual(self.call('/permit',dict(route='action',payload=order,ack=pending['unresolved']))[1],dict(unresolved='reviewed'))
        self.assertIn('ticket',self.call('/permit',dict(route='action',payload=order))[1])

    def test_a_lamp_must_be_listed_and_is_read_back(self):
        self.patch(server,'DEVICES',['light.desk'])
        lamp=self.patch(server.home,'handle')
        def press(name):
            order=dict(name=name,confirmed=True)
            return self.call('/action',dict(order,ticket=self.call('/permit',dict(route='action',payload=order))[1]['ticket']))
        for verified,text in ((True,'已读回目标灯光状态。'),(False,'结果未知，请核对设备。')):
            lamp.return_value=dict(verified=verified)
            self.assertEqual(press('light:light.desk:'+('turn_on' if verified else 'turn_off'))[1],dict(verified=verified,message=text))
        lamp.reset_mock()
        self.assertEqual(press('light:light.door:turn_on')[0],400)
        self.assertEqual(press('light:light.desk:unlock')[0],400)
        lamp.assert_not_called()

    def test_each_address_reaches_its_module(self):
        for path,target,name,data in [
                ('/speech',server.speech_bridge,'request',dict(op='status')),('/library',server.knowledge,'manage',dict(op='list')),
                ('/learning',server.learning,'handle',dict(op='list')),('/traffic',server.trips,'handle',dict(op='list')),
                ('/brief',server.advice,'inbox',dict(op='list')),('/vision',server.vision,'handle',dict(op='ocr')),
                ('/studio',server.studio,'handle',dict(op='list')),('/studio',server.studio,'enrich',dict(op='model')),
                ('/flight',server.flight,'handle',dict(op='list')),('/flight',server.flight,'handle',dict(op='design')),
                ('/home',server.home,'handle',dict(op='read')),('/agents',server.workers,'handle',dict(op='count')),
                ('/portable',server.phone_pair,'handle',dict(op='pair')),('/portable',server.personal,'merge',dict(op='merge')),
                ('/desktop',desktop,'handle',dict(op='list')),('/table',server,'table_summary',dict(text='a,b'))]:
            with self.subTest(path=path,op=data.get('op')),patch.object(target,name,return_value=dict(reached=name)) as module:
                self.assertEqual(self.call(path,data),(200,dict(reached=name)))
                self.assertIn(data if path!='/table' else 'a,b',module.call_args.args)
        self.assertEqual(self.send('/nowhere',{}),(404,b'{}'))

    def test_diagnostics(self):
        self.patch(server,'metrics',Mock(return_value=dict(cpu=1,ram=2)))
        self.patch(engine246,'inspect',Mock(return_value=dict(gpu=dict(totalMiB=4096))))
        self.patch(local_ai,'installed',Mock(return_value={local_ai.MODEL}))
        self.patch(awareness,'top_memory',Mock(return_value=[dict(app='editor',mb=10)]))
        report=self.call('/pulse',dict(op='computer'))[1]
        self.assertEqual((report['build'],report['stats']['cpu'],report['top']),(server.BUILD_ID,1,[dict(app='editor',mb=10)]))
        self.assertNotIn('top',self.call('/pulse',dict(op='report'))[1])
        self.assertIn('whole',self.call('/pulse',dict(op='device'))[1])
        self.assertEqual(self.call('/pulse',dict(op='compute',mode='auto'))[0],400)
        self.assertEqual(self.call('/pulse',dict(op='unresolved'))[1],dict(items=[]))
        self.assertTrue(self.call('/pulse',dict(op='diagnostic'))[1])
        checks={row['name']:row['code'] for row in self.call('/pulse',dict(op='health'))[1]['checks']}
        self.assertIn('OK',checks.values())
        with patch.object(pulse,'warm',return_value=dict(ms=5)):
            self.assertEqual(self.call('/pulse',dict(op='warm'))[1],dict(ms=5))
        self.assertIn('inference',self.call('/agents',dict(op='station'))[1])

    def test_deadline_needs_its_own_preview(self):
        plan=self.call('/deadline',dict(op='preview',text='明天下午三点前要交报告，还要做 45 分钟，帮我安排并提醒'))[1]
        self.assertEqual(server.entries(),[])
        self.assertEqual(self.call('/deadline',dict(op='approve',id='x'*20))[0],400)
        self.assertEqual(self.call('/deadline',dict(op='approve',id=plan['id']))[0],200)
        self.assertTrue(server.entries())
        self.assertEqual(self.call('/deadline',dict(op='erase',id=plan['id']))[0],400)
        plan=self.call('/deadline',dict(op='preview',text='明天上午十一点前交CS 102 报告，需要四十五分钟，帮我安排并提醒。'))[1]
        count=len(server.entries())
        self.assertEqual(self.call('/deadline',dict(op='cancel',id=plan['id']))[0],200)
        self.assertEqual(self.call('/deadline',dict(op='approve',id=plan['id']))[0],400)
        self.assertEqual(len(server.entries()),count)

    def test_phone_questions_need_a_lease(self):
        self.assertIn('<html',self.call('/portable',dict(op='live-template'))[1]['html'].lower())
        page=self.call('/portable',dict(op='template'))[1]['html']
        self.assertNotIn('/*CORE*/',page)
        self.assertEqual(self.call('/portable',dict(op='snapshot',ids=[]))[1],dict(items=[]))
        ask=self.patch(server,'generate',Mock(side_effect=lambda body:iter([dict(text='Hel'),dict(phase='x'),dict(text='lo')])))
        question=dict(op='question',text='hi',role='friday',lease='l')
        self.assertEqual(self.call('/portable',question)[0],400)
        ask.assert_not_called()
        lease=self.patch(server.phone_pair,'check')
        self.assertEqual(self.call('/portable',question)[1],dict(text='Hello'))
        self.assertIn('FRIDAY',ask.call_args.args[0]['messages'][0]['content'])
        # The phone was unpaired while the model was writing.
        lease.side_effect=[None,ValueError('已撤销')]
        self.assertEqual(self.call('/portable',question),(400,dict(error='已撤销')))
        self.assertEqual(self.call('/portable',dict(op='copy-all'))[0],400)

    def test_a_shared_screen_is_read_only_after_consent(self):
        look=self.patch(server,'scene_text',Mock(return_value=' 看到一个表格。'+'字'*400))
        self.assertEqual(self.call('/scene',dict(image=JPEG))[0],400)
        self.assertEqual(self.call('/scene',dict(image=base64.b64encode(b'GIF89a'+b'\0'*40).decode(),confirmed=True))[0],400)
        look.assert_not_called()
        text=self.call('/scene',dict(image=JPEG,confirmed=True,prior='桌面'))[1]['text']
        self.assertEqual((text[:8],len(text)),('看到一个表格。字',280))
        sent=look.call_args.args[0]
        self.assertEqual((sent['model'],sent['messages'][0]['images']),(local_ai.DEEP_MODEL,[JPEG]))
        self.assertIn('桌面',sent['messages'][0]['content'])

    def test_background_settings_need_a_confirmation(self):
        self.assertEqual(self.call('/companion',{})[0],404)
        back=self.patch(server,'background')
        for name in ('status','heartbeat','configure','pause_voice'):
            getattr(back,name).return_value=dict(done=name)
        self.assertEqual(self.call('/companion',{})[1],dict(done='status'))
        self.assertEqual(self.call('/companion',dict(op='heartbeat',paused=True))[1],dict(done='heartbeat'))
        back.heartbeat.assert_called_once_with(True)
        self.assertEqual(self.call('/companion',dict(op='pauseVoice'))[1],dict(done='pause_voice'))
        for op in ('resumeVoice','configure','exit','erase'):
            self.assertEqual(self.call('/companion',dict(op=op))[0],400,op)
        back.configure.assert_not_called()
        self.assertEqual(self.call('/companion',dict(op='configure',confirmed=True))[1],dict(done='configure'))
        self.assertEqual(self.call('/companion',dict(op='resumeVoice',confirmed=True))[1],dict(done='pause_voice'))
        back.pause_voice.assert_called_with(False)
        with patch.object(self.httpd,'shutdown') as stop:
            self.assertEqual(self.call('/companion',dict(op='exit',confirmed=True))[1],dict(stopping=True))
            for _ in range(50):
                if stop.called:
                    break
                threading.Event().wait(.02)
            stop.assert_called_once()

    def test_security_and_encryption(self):
        self.assertEqual(self.call('/security',dict(op='summary'))[0],404)
        self.patch(server,'watch').request.return_value=dict(review=2)
        self.patch(vault,'status',Mock(return_value='plain'))
        self.assertEqual(self.call('/security',dict(op='summary'))[1],dict(review=2,database='plain'))
        move=self.patch(vault,'migrate',Mock(return_value=dict(encrypted=True)))
        for wrong in (dict(op='encrypt'),dict(confirmed=True),dict(op='erase',confirmed=True)):
            self.assertEqual(self.call('/encrypt',wrong)[0],400)
        move.assert_not_called()
        self.assertEqual(self.call('/encrypt',dict(op='encrypt',confirmed=True))[1],dict(encrypted=True))

    def test_errors_are_short_and_say_what_to_do(self):
        failure=self.patch(server,'metrics')
        for error,text in [(HTTPError('u',401,'m',{},io.BytesIO()),'API Key 未通过验证。'),(HTTPError('u',429,'m',{},io.BytesIO()),'请求过于频繁，请稍后重试。'),
                           (HTTPError('u',503,'m',{},io.BytesIO()),'服务返回 HTTP 503'),(ValueError('长'*400),'长'*160),
                           (OSError('C:/private/path'),'连接或启动失败，请检查网络、软件安装与权限。'),(KeyError('secret'),'请求失败，请检查输入和本地数据库。')]:
            with self.subTest(text=text[:20]):
                failure.side_effect=error
                self.assertEqual(self.call('/metrics',{}),(400,dict(error=text)))
                if isinstance(error,HTTPError):
                    self.assertTrue(error.fp.closed)
        for raw in (b'[]',b'{broken',b'"x"'):
            self.assertEqual(self.send('/metrics',None,raw)[0],400)

    def test_a_huge_request_is_refused_before_it_is_read(self):
        line=client.HTTPConnection('127.0.0.1',self.httpd.server_port,timeout=5)
        self.addCleanup(line.close)
        line.putrequest('POST','/intent')
        for name,value in (('Origin',self.base),('X-Jarvis','1'),('Content-Type','application/json'),('Content-Length','8000001')):
            line.putheader(name,value)
        line.endheaders()
        with line.getresponse() as answer:
            self.assertEqual((answer.status,json.loads(answer.read())['error']),(400,'请求过大'))

    def test_a_scene_is_written_to_the_journal(self):
        order=dict(device='light.desk',op='turn_on',confirmed=True)
        self.patch(server.home,'study',lambda data,write:write(order,time.monotonic()+5,Mock(return_value=dict(verified=data['ticket']=='t'))))
        for ticket,state in (('t','verified'),('x','unknown')):
            self.assertEqual(self.call('/home',dict(op='apply-study',ticket=ticket))[1],dict(verified=state=='verified'))
            with closing(server.connect()) as db:
                self.assertEqual([tuple(r) for r in db.execute('SELECT route,state FROM operations_v1 ORDER BY rowid DESC LIMIT 1')],[('home',state)])

    def test_the_gesture_files_are_reported_as_they_are(self):
        self.patch(server,'gesture_asset',Mock(return_value=b'abc'))
        self.assertEqual(self.call('/gesture-assets',{})[1],dict(ready=True,sizes=dict.fromkeys(server.GESTURE_ASSETS,3)))
        server.gesture_asset.side_effect=ValueError
        self.assertFalse(self.call('/gesture-assets',{})[1]['ready'])

    def test_a_broken_answer_ends_with_an_error_line(self):
        def talk(data):
            yield dict(text='第一句')
            raise ValueError('本地推理超时。')
        self.patch(server,'chat',Mock(side_effect=talk))
        status,body=self.send('/chat',dict(text='hi'))
        self.assertEqual((status,[json.loads(line) for line in body.splitlines()]),(200,[dict(text='第一句'),dict(error='本地推理超时。')]))

    def test_a_key_is_checked_and_never_returned(self):
        self.patch(server,'KEY','')
        self.assertEqual(self.call('/key',dict(key='short'))[0],400)
        self.assertEqual(server.KEY,'')
        self.assertEqual(self.call('/key',dict(key=' fixture-key-123 '))[1],dict(ai=True))
        self.assertEqual(server.KEY,'fixture-key-123')
        self.assertEqual(self.call('/key',dict(key=''))[1],dict(ai=False))

    def test_search_stays_inside_a_known_scope(self):
        found=self.patch(server.semantic,'search',Mock(return_value=dict(refs=[])))
        for wrong in (dict(scope='files'),dict(scope=0),dict(role='root'),dict(project='x'*65),dict(project=3)):
            self.assertEqual(self.call('/retrieve',dict(dict(text='a'),**wrong))[0],400,wrong)
        found.assert_not_called()
        self.assertEqual(self.call('/retrieve',dict(text='a',scope='memory',role='friday',project='P'))[0],200)
        found.assert_called_once_with(server.connect,'memory','a',limit=6,role='friday',project='P')
        with patch.object(server.semantic,'resume',return_value='上次到第 3 步'):
            self.assertEqual(self.call('/resume-project',dict(role='jarvis',project='P',period='week'))[1],dict(text='上次到第 3 步'))

    def test_stop_reaches_the_running_task(self):
        self.patch(desktop,'handle',Mock(return_value=dict(stopped=True)))
        stop=self.patch(dispatch,'stop_task')
        self.addCleanup(desktop.stop_event.clear)
        self.assertEqual(self.call('/desktop',dict(op='stop',task='t'*32))[1],dict(stopped=True))
        self.assertTrue(desktop.stop_event.is_set())
        stop.assert_called_once_with(server.connect,'t'*32)

    def test_pages_are_sandboxed_and_nothing_else_is_served(self):
        for path,policy in (('/',"default-src 'self'"),('/gestures.html','sandbox allow-scripts'),('/showcase.html',"default-src 'none'")):
            with request.urlopen(self.base+path,timeout=5) as page:
                self.assertIn(policy,page.headers['Content-Security-Policy'])
                self.assertEqual((page.headers['Cache-Control'],page.headers['X-Content-Type-Options']),('no-store','nosniff'))
        with patch.object(server,'gesture_asset',side_effect=lambda name:b'\0asm' if name=='wasm/a.wasm' else (_ for _ in ()).throw(ValueError())):
            with request.urlopen(request.Request(self.base+'/gesture-assets/wasm/a.wasm',headers=dict(Origin='null')),timeout=5) as asset:
                self.assertEqual((asset.headers['Content-Type'],asset.headers['Access-Control-Allow-Origin'],asset.read()),
                                 ('application/wasm; charset=utf-8','null',b'\0asm'))
            for path in ('/gesture-assets/../server.py','/gesture-assets/b.js','/planner.py'):
                with self.assertRaises(HTTPError) as gone:
                    request.urlopen(self.base+path,timeout=5)
                gone.exception.close()
                self.assertEqual(gone.exception.code,404)
            self.assertFalse(self.call('/gesture-assets',{})[1]['ready'])


if __name__=='__main__':
    unittest.main()
