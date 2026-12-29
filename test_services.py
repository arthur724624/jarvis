"""Outside services and background work. Every remote side is a small local stand-in: no network, sensor, model or account."""
from contextlib import closing
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock,patch
import io
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest

import awareness
import companion
import missions
import personal
import research
import sentinel
import server
import speech_bridge
import traffic
from test_round2 import Fixture


class Web(unittest.TestCase):
    """A local web server that answers with whatever the test puts into `answers` and keeps every request."""
    def serve(self,answers):
        seen=[]
        class Handler(BaseHTTPRequestHandler):
            def log_message(self,*args):
                pass
            def do_GET(self):
                body=self.rfile.read(int(self.headers.get('Content-Length',0)))
                seen.append((self.command,self.path,json.loads(body) if body else None,dict(self.headers)))
                reply=answers(self.command,self.path,seen)
                status,data=reply if isinstance(reply,tuple) else (200,reply)
                self.send_response(status)
                if status in (301,302,307):
                    self.send_header('Location',data)
                    data=''
                raw=data if isinstance(data,bytes) else json.dumps(data).encode()
                self.send_header('Content-Length',str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)
            do_POST=do_GET
        web=self.enterContext(ThreadingHTTPServer(('127.0.0.1',0),Handler))
        worker=threading.Thread(target=web.serve_forever,kwargs=dict(poll_interval=.02),daemon=True)
        worker.start()
        self.addCleanup(worker.join)
        self.addCleanup(web.shutdown)
        return f'http://127.0.0.1:{web.server_port}',seen


class HomeAssistant(Web):
    def test_a_lamp_is_switched_and_read_back(self):
        lamp=dict(entity_id='light.desk',state='off',attributes={})
        def answers(method,path,seen):
            if method=='POST':
                lamp.update(state=path.rsplit('_',1)[1],attributes=dict(brightness=127))
                return []
            return lamp
        url,seen=self.serve(answers)
        home=personal.Home(url,'secret-token',['light.desk'])
        self.assertEqual(home.handle(dict(op='state',device='light.desk'))['state'],'off')
        done=home.handle(dict(op='turn_on',device='light.desk',level=50,confirmed=True))
        self.assertEqual((done['verified'],done['state'],done['level']),(True,'on',50))
        self.assertEqual([(m,p,b) for m,p,b,_ in seen],[('GET','/api/states/light.desk',None),
            ('POST','/api/services/light/turn_on',dict(entity_id='light.desk',brightness_pct=50)),('GET','/api/states/light.desk',None)])
        self.assertEqual({h['Authorization'] for *_,h in seen},{'Bearer secret-token'})

    def test_a_lamp_that_does_not_react_is_reported(self):
        url,seen=self.serve(lambda method,path,seen:dict(entity_id='light.desk',state='off',attributes=dict(brightness=None)))
        with patch.object(personal.time,'sleep'):
            done=personal.Home(url,'t',['light.desk']).handle(dict(op='turn_on',device='light.desk',confirmed=True))
        self.assertEqual((done['verified'],len(seen)),(False,4))

    def test_the_token_never_follows_a_redirect(self):
        other,stolen=self.serve(lambda *a:dict(entity_id='light.desk',state='on',attributes={}))
        url,_=self.serve(lambda *a:(302,other+'/api/states/light.desk'))
        with self.assertRaisesRegex(ValueError,'设备端确认'):
            personal.Home(url,'secret-token',['light.desk']).handle(dict(op='state',device='light.desk'))
        self.assertEqual(stolen,[])

    def test_broken_answers_are_never_a_state(self):
        for reply in ((500,{}),b'{broken',[],dict(entity_id='light.other',state='on'),dict(entity_id='light.desk',state='on',attributes=[])):
            url,_=self.serve(lambda *a:reply)
            with self.subTest(reply=reply),self.assertRaises(ValueError):
                personal.Home(url,'t',['light.desk']).handle(dict(op='state',device='light.desk'))

    def test_a_scene_keeps_going_past_one_silent_device(self):
        states={'light.a':'off','fan.b':'on'}
        def answers(method,path,seen):
            name=path.rsplit('/',1)[1]
            if method=='POST':
                target=seen[-1][2]['entity_id']
                states[target]=name[5:]
                return []
            return dict(entity_id=name,state=states[name],attributes={}) if name in states else (404,{})
        url,_=self.serve(answers)
        home=personal.Home(url,'t',['light.a','fan.b','light.gone','sensor.temp'])
        plan=home.handle(dict(op='study',scene='study'))
        self.assertEqual({i['device']:i['before'] for i in plan['items']},{'light.a':'off','fan.b':'on','light.gone':'unknown','sensor.temp':'unknown'})
        self.assertEqual(states['light.a'],'off')
        done=home.handle(dict(op='apply-study',scene='study',ticket=plan['ticket'],confirmed=True))
        self.assertEqual({i['device']:i['result'] for i in done['items']},{'light.a':'verified','fan.b':'verified','light.gone':'unknown','sensor.temp':'read-only'})
        self.assertEqual(states,{'light.a':'on','fan.b':'on'})
        with self.assertRaises(ValueError):
            home.handle(dict(op='apply-study',scene='study',ticket=plan['ticket'],confirmed=True))


class Travel(Fixture):
    KEY='AIza-fixture-key-0123'

    def setUp(self):
        super().setUp()
        self.add()
        self.item=server.entries()[0]
        self.trips=traffic.Trips(server.entries)
        self.route=self.enterContext(patch.object(traffic.http,'build_opener')).return_value.open
        self.minutes(30)

    def minutes(self,now,usual=25):
        self.route.side_effect=lambda *a,**k:io.BytesIO(json.dumps(dict(routes=[dict(duration=f'{now*60}s',staticDuration=f'{usual*60}s')])).encode())

    def ask(self,**fields):
        return self.trips.handle(dict(dict(op='query',id=self.item['id'],confirmed=True,origin='A 路',destination='B 路',key=self.KEY,watch=True),**fields))

    def test_the_leaving_time_counts_every_margin(self):
        answer=self.ask(parking=5,walk=10,rain=5)
        self.assertEqual(answer['leave'],self.item['due']-50*60)
        self.assertEqual((answer['minutes'],answer['active']),(30,True))
        self.assertIn('比常规多 5 分钟',answer['text'])
        sent=self.route.call_args.args[0]
        self.assertNotIn(self.KEY,sent.full_url)
        self.assertEqual(sent.get_header('X-goog-api-key'),self.KEY)
        self.assertEqual(json.loads(sent.data)['origin'],dict(address='A 路'))
        self.assertEqual(self.trips.handle(dict(op='status')),dict(active=[self.item['id']]))
        self.trips.handle(dict(op='stop',id=self.item['id']))
        self.assertEqual(self.trips.handle(dict(op='status')),dict(active=[]))

    def test_nothing_is_sent_without_a_clear_request(self):
        for wrong in (dict(confirmed=False),dict(op='erase'),dict(id='1'),dict(id=99),dict(origin=''),dict(origin='a\nb'),dict(destination='x'*201),
                      dict(key='short'),dict(key=self.KEY+' x'),dict(parking=-1),dict(walk=181),dict(rain=1.5)):
            with self.subTest(wrong=wrong),self.assertRaises(ValueError):
                self.ask(**wrong)
        server.modify(dict(op='toggle',id=self.item['id']))
        with self.assertRaises(ValueError):
            self.ask()
        self.route.assert_not_called()

    def test_an_error_never_shows_the_key(self):
        for reply in (OSError(self.KEY),io.BytesIO(b'{}'),io.BytesIO(b'{"routes":[{"duration":"soon"}]}'),io.BytesIO(b'{"routes":[{"duration":"-5s","staticDuration":"1s"}]}')):
            self.route.side_effect=[reply]
            with self.assertRaises(ValueError) as error:
                self.ask()
            self.assertIn('手动时间仍然有效',str(error.exception))
            self.assertNotIn(self.KEY,str(error.exception))

    def at(self,leave,minutes_before):
        self.today=self.today.fromtimestamp(leave-60*minutes_before,self.today.tzinfo)
        said=[]
        self.trips.tick(lambda text,title:said.append(text))
        return ''.join(said)

    def test_more_traffic_and_the_leaving_time_are_announced(self):
        leave=self.ask()['leave']
        self.assertEqual(self.at(leave,60),'')
        self.minutes(50)
        self.assertIn('当前车程 50 分钟',self.at(leave,29))
        self.assertEqual(self.at(leave,28),'')
        self.assertIn('五分钟内出发',self.at(leave-20*60,4))
        self.assertEqual(self.trips.watches,{})

    def test_a_failed_refresh_is_announced_once(self):
        leave=self.ask()['leave']
        self.route.side_effect=OSError
        self.assertIn('沿用上次估算',self.at(leave,25))
        self.assertEqual(self.at(leave,10),'')
        self.assertIn('五分钟内出发',self.at(leave,5))

    def test_a_changed_or_finished_task_ends_the_watch(self):
        for change in (dict(op='toggle'),dict(op='edit',title='实验报告',due=self.item['due']+3600),dict(op='delete')):
            leave=self.ask()['leave']
            server.modify(dict(change,id=self.item['id']))
            self.assertEqual((self.at(leave,3),self.trips.watches),('',{}))
            self.tearDownEntries()

    def tearDownEntries(self):
        for row in server.entries():
            server.modify(dict(op='delete',id=row['id']))
        self.today=self.today.replace(day=27,hour=18,minute=0)
        self.add()
        self.item=server.entries()[0]

    def test_the_loop_survives_an_error(self):
        stop=Mock()
        stop.wait.side_effect=[False,False,True]
        with patch.object(self.trips,'tick',side_effect=[ValueError,None]) as tick:
            self.trips.loop(stop,None)
        self.assertEqual(tick.call_count,2)


class Sources(unittest.TestCase):
    """Public keyword search with recorded shapes of the three services."""
    WIKI=dict(pages=[dict(title='Solar <b>cell</b>',key='Solar_cell',excerpt='A solar <span>cell</span> &amp; module')])
    PAPERS=dict(resultList=dict(result=[dict(source='MED',id='123',title='Solar cell ageing',abstractText='Intro. Solar cell ageing was measured in 40 modules over ten years. End.',
                                            firstPublicationDate='2024-05-01',doi='10.1000/solar'),dict(source='bad source',id='1',abstractText='x',title='t'),]))
    BOOKS=dict(message=dict(items=[dict(title=['Solar cell ageing'],DOI='10.1000/solar',published={'date-parts':[[2023]]}),dict(title=[],DOI='10.1/x'),dict(title=['No DOI'])]))

    def setUp(self):
        self.asked=[]
        self.enterContext(patch.object(research,'fetch',self.fetch))
        self.missing=set()
        self.record=dict(message=dict(DOI='10.1000/SOLAR',title=['Solar cell ageing'],published={'date-parts':[[2023]]}))

    def fetch(self,address):
        self.asked.append(address)
        for part,answer in (('/search/page?',self.WIKI),('extracts',dict(query=dict(pages={'1':dict(extract='Solar cells turn light into power. They were invented long ago.')}))),
                            ('europepmc',self.PAPERS),('works/10',self.record),('works?',self.BOOKS)):
            if part in address:
                if part in self.missing:
                    raise OSError
                return answer
        raise AssertionError(address)

    def job(self,**fields):
        return dict(dict(text='solar cell ageing',checks={},log=[],kind='research',status='running'),**fields)

    def test_the_three_sources_are_read_and_the_record_is_checked(self):
        job=self.job(extended=True)
        text=research.run(job,lambda j:None)
        self.assertIn('书目信息核对一致 1/1',text)
        self.assertIn('同一 DOI',text)
        self.assertIn('年份待核对 · [2] 2023 与 [3] 2024',text)
        self.assertEqual(job['links'],['https://en.wikipedia.org/wiki/Solar_cell','https://doi.org/10.1000/solar','https://europepmc.org/article/MED/123'])
        self.assertIn('跨来源出版年',job['missing'])
        self.assertNotIn('<',text)
        self.assertTrue(all(a.startswith('https://') and ' ' not in a for a in self.asked))
        # A second run in the same hour asks nobody again, only the comparison is new.
        count=len(self.asked)
        research.run(job,lambda j:None)
        self.assertEqual(len(self.asked),count)

    def test_a_silent_source_is_named(self):
        self.missing={'works?'}
        job=self.job()
        self.assertIn('缺少资料 · crossref',research.run(job,lambda j:None))
        self.assertEqual(job['bibliography'],dict(verified=0,total=0))
        self.missing={'/search/page?','works?'}
        with self.assertRaises(missions.Invalid):
            research.run(self.job(),lambda j:None)

    def test_an_empty_answer_is_asked_again_next_time(self):
        with patch.object(self,'WIKI',dict(pages=[])):
            job=self.job()
            self.assertIn('缺少资料 · wiki',research.run(job,lambda j:None))
        self.assertNotIn('wiki',job['checks'])
        self.assertNotIn('缺少资料 · wiki',research.run(job,lambda j:None))

    def test_one_publication_is_checked_once(self):
        book=self.BOOKS['message']['items'][0]
        with patch.object(self,'BOOKS',dict(message=dict(items=[book,dict(book,DOI='10.1000/SOLAR')]))):
            job=self.job()
            research.run(job,lambda j:None)
        self.assertEqual(len([a for a in self.asked if 'works/10' in a]),1)

    def test_only_matching_sources_and_exact_quotes_are_used(self):
        solar=dict(provider='Crossref',title='Solar cell',body='The solar cell was measured in 40 modules.',url='https://b.example')
        tomato=dict(provider='Wikipedia',title='Tomato',body='A red fruit',url='https://a.example')
        with self.assertRaisesRegex(missions.Invalid,'没有找到与检索词重合'):
            research.compare('solar',[tomato])
        report=research.compare('solar',[tomato,solar])
        self.assertEqual(report['evidence'],[solar['body']])
        good=dict(source=1,quote='measured in 40 modules',point='共测量 40 个组件')
        def read(*found):
            with patch.object(research.local_ai,'structured',return_value=(dict(observations=list(found)),'fake')):
                return research.summarize('solar',report)
        self.assertEqual(read(5,good).count('原文「'),1)
        for wrong in (5,dict(good,quote=7),dict(good,quote='measured in 41 modules'),dict(good,source=2),dict(good,point='见 https://x.example')):
            with self.subTest(wrong=wrong),self.assertRaisesRegex(ValueError,'引文检查'):
                read(wrong)

    def test_a_wrong_record_is_not_verified(self):
        self.record=dict(message=dict(DOI='10.1000/solar',title=['Another paper'],published={'date-parts':[[2023]]}))
        job=self.job()
        self.assertIn('与详情不符',research.run(job,lambda j:None))
        self.assertEqual((job['bibliography']['verified'],'record' in job['checks']),(0,False))
        self.record={}
        self.assertIn('详情未核实',research.run(self.job(),lambda j:None))

    def test_the_introduction_and_the_summary_can_be_missing(self):
        self.missing={'extracts'}
        with patch.object(research.local_ai,'structured',side_effect=ValueError):
            text=research.run(self.job(extended=True,digest=True),lambda j:None)
        self.assertIn('百科正文',text)
        self.assertIn('模型解读或引文核验',text)
        self.assertIn('Solar cell',text)

    def test_chinese_words_ask_the_chinese_encyclopedia(self):
        research.search('wiki','太阳能 电池')
        self.assertIn('https://zh.wikipedia.org/',self.asked[0])
        self.assertIn('%E5%A4%AA',self.asked[0])


class Fetch(Web):
    def test_only_a_direct_and_short_answer_is_read(self):
        url,seen=self.serve(lambda method,path,seen:{'/ok':dict(a=1),'/long':b' '*800001,'/away':(302,'/ok')}[path])
        self.assertEqual(research.fetch(url+'/ok'),dict(a=1))
        for path in ('/long','/away'):
            with self.assertRaises((ValueError,OSError)):
                research.fetch(url+path)
        self.assertEqual([p for _,p,*_ in seen],['/ok','/long','/away'])


class Security(Fixture):
    DATA=dict(defender=True,firewall=[],startup=['Known'],network=[dict(kind='listen',program='app.exe',endpoint='0.0.0.0:1')])

    def setUp(self):
        super().setUp()
        self.enterContext(patch.object(sentinel,'AVAILABLE',True))
        self.said=[]
        self.watch=sentinel.Watch(server.connect,self.said.append)
        self.read=self.enterContext(patch.object(sentinel,'collect',return_value=self.DATA))

    def run_once(self,before=None):
        """Let the loop make one round, then stop it."""
        self.watch.stop.clear()
        def wait(_):
            if self.read.call_count>=target:
                self.watch.stop.set()
        target=self.read.call_count+1
        with patch.object(self.watch.wake,'wait',wait):
            self.watch.run()

    def test_the_first_look_is_silent_and_a_new_entry_is_announced(self):
        self.run_once()
        self.assertEqual(self.said,[])
        self.assertEqual(self.watch.request(dict(op='summary'))['review'],0)
        self.read.return_value=dict(self.DATA,startup=['Known','New thing'])
        self.run_once()
        self.assertEqual(len(self.said),1)
        self.assertIn('启动项共 2 项，新增 1 项',self.said[0])
        report=self.watch.request(dict(op='status'))
        self.assertEqual(report['recent'][0]['changes'],['新增 · New thing'])
        # The reference survives a restart of the program, so the same entry is not new again.
        self.watch=sentinel.Watch(server.connect,self.said.append)
        self.run_once()
        self.assertEqual(len(self.said),1)
        self.watch=sentinel.Watch(server.connect,self.said.append)
        self.read.return_value=dict(self.DATA,startup=['Known','New thing','Third'])
        self.run_once()
        self.assertIn('启动项共 3 项，新增 1 项',self.said[1])

    def test_a_failed_look_keeps_the_last_result(self):
        self.run_once()
        self.read.side_effect=OSError
        self.run_once()
        report=self.watch.request(dict(op='status'))
        self.assertIn('检查失败',report['error'])
        self.assertTrue(report['rows'])
        self.assertFalse(report['busy'])

    def test_switched_off_means_no_look(self):
        self.assertFalse(self.watch.request(dict(op='configure',enabled=False,confirmed=True))['enabled'])
        self.watch.wake.set()
        rounds=iter([False,False,True])
        with patch.object(self.watch.wake,'wait',lambda _:self.watch.stop.set() if next(rounds) else None):
            self.watch.run()
        self.read.assert_not_called()
        self.assertFalse(sentinel.Watch(server.connect,print).enabled)
        # One look on request is still possible.
        self.watch.request(dict(op='scan'))
        self.run_once()
        self.read.assert_called_once()
        for wrong in (dict(op='configure',enabled=True),dict(op='configure',enabled=1,confirmed=True),dict(op='erase')):
            with self.assertRaises(ValueError):
                self.watch.request(wrong)

    def test_a_look_that_ends_after_switching_off_is_dropped(self):
        def late():
            self.watch.request(dict(op='configure',enabled=False,confirmed=True))
            return dict(self.DATA,defender=False)
        self.read.side_effect=late
        self.run_once()
        self.assertEqual((self.said,self.watch.rows,self.watch.busy),([],[],False))

    def test_the_reader_gets_no_keys(self):
        reader=self.enterContext(patch.object(sentinel.subprocess,'run',return_value=SimpleNamespace(stdout=b'\xef\xbb\xbf{"defender":true}')))
        with patch.dict(sentinel.os.environ,ANTHROPIC_API_KEY='k',JARVIS_HA_TOKEN='t'):
            self.assertEqual(sentinel_collect(),dict(defender=True))
        self.assertFalse({'ANTHROPIC_API_KEY','JARVIS_HA_TOKEN'}&set(reader.call_args.kwargs['env']))
        for wrong in (b'[]',b'{"other":1}',b'broken'):
            reader.return_value=SimpleNamespace(stdout=wrong)
            with self.assertRaises(ValueError):
                sentinel_collect()


sentinel_collect=sentinel.collect


class Background(Fixture):
    ON=dict(alerts=True,wake=True,dialogue=False,awareness=False,dualWake=False,readOnlyVoice=False,startup=False)

    def setUp(self):
        super().setUp()
        self.folder=Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.dict(companion.os.environ,APPDATA=str(self.folder)))
        self.clock=1000.0
        self.enterContext(patch.object(companion.time,'monotonic',side_effect=lambda:self.clock))
        self.build=self.enterContext(patch.object(companion,'build_listener'))
        self.spawn=self.enterContext(patch.object(companion.subprocess,'Popen'))
        self.spawn.return_value.poll.return_value=None
        self.browser=self.enterContext(patch.object(companion.webbrowser,'open'))
        self.back=companion.Companion(server.connect,'http://127.0.0.1:8765/')

    def later(self,seconds):
        self.clock+=seconds
        self.back.tick()

    def test_the_listener_waits_for_the_page_and_opens_it_on_the_wake_word(self):
        self.back.configure(self.ON)
        self.build.assert_called_once()
        self.later(5)
        self.spawn.assert_not_called()
        self.later(10)
        self.spawn.assert_called_once()
        self.later(5)
        self.spawn.return_value.poll.return_value=10
        self.later(1)
        self.browser.assert_called_once_with('http://127.0.0.1:8765/')
        self.back.heartbeat()
        self.assertIsNone(self.back.listener)

    def test_a_listener_that_keeps_failing_is_given_up(self):
        self.back.configure(self.ON)
        self.spawn.return_value.poll.return_value=3
        for _ in range(200):
            self.later(1)
        self.assertEqual(self.spawn.call_count,4)
        self.assertIn('已暂停自动重试',self.back.status()['error'])
        self.spawn.side_effect=OSError
        self.back.configure(self.ON)
        self.assertEqual(self.back.status()['error'],'')
        for _ in range(200):
            self.later(1)
        self.assertEqual(self.spawn.call_count,8)
        self.assertIn('离线唤醒启动失败',self.back.status()['error'])

    def test_a_listener_that_ran_well_gets_all_its_tries_back(self):
        self.back.configure(self.ON)
        self.later(13)
        self.back.failures=3
        self.later(121)
        self.assertEqual(self.back.failures,0)

    def test_settings_that_cannot_work_change_nothing(self):
        before=self.back.settings
        self.build.side_effect=OSError
        with self.assertRaisesRegex(ValueError,'语音包'):
            self.back.configure(self.ON)
        for wrong in (dict(alerts=1),dict(quietStart=1440),dict(quietEnd='8'),dict(dialogue=True)):
            with self.assertRaises(ValueError):
                self.back.configure(dict(self.ON,**wrong))
        self.assertEqual((self.back.settings,companion.preferences(server.connect)),(before,before))

    def test_the_login_shortcut_is_made_once_and_removed(self):
        link=companion.shortcut()
        self.assertTrue(link.is_relative_to(self.folder))
        def make(command,**options):
            self.assertEqual(options['env']['JARVIS_LINK'],str(link))
            link.parent.mkdir(parents=True)
            link.write_bytes(b'x')
        with patch.object(companion.subprocess,'run',side_effect=make) as run:
            self.assertTrue(self.back.configure(dict(self.ON,wake=False,startup=True))['startup'])
            self.back.configure(dict(self.ON,wake=False,startup=True))
            run.assert_called_once()
            self.assertFalse(self.back.configure(dict(self.ON,wake=False))['startup'])
            run.side_effect=OSError
            with self.assertRaisesRegex(ValueError,'快捷方式'):
                self.back.configure(dict(self.ON,wake=False,startup=True))
        self.assertFalse(link.exists())

    def test_a_reminder_goes_to_the_open_page_or_to_windows(self):
        self.back.insight=lambda stats,now,enabled,messages:['建议'] if now<2 else []
        self.assertEqual(self.back.check({},1),[])
        self.assertEqual(self.back.heartbeat()['message'],'建议')
        self.back.check(dict(ram=95),100)
        self.assertEqual(self.back.check(dict(ram=95),115),[])
        self.assertEqual(self.back.check(dict(ram=95),130),[])
        self.assertEqual(self.back.check(dict(ram=95),145),[])
        self.assertEqual(self.back.check(dict(ram=95),160),[])
        # The page was closed before it could show the text.
        self.clock+=30
        self.assertIn('内存已连续一分钟',self.back.check({},175)[0])
        self.back.configure(dict(self.ON,wake=False,quietStart=1,quietEnd=0))
        self.back.message='later'
        self.clock+=30
        with patch.object(companion.time,'localtime',return_value=SimpleNamespace(tm_hour=3,tm_min=0)):
            self.assertEqual(self.back.check({},300),[])
        self.assertEqual(self.back.message,'later')

    def test_a_failing_adviser_does_not_stop_reminders(self):
        self.back.insight=Mock(side_effect=ValueError)
        self.add()
        self.clock+=30
        due=server.entries()[0]['due']
        self.assertIn('还有约 5 分钟到期',self.back.check({},due-300)[0])

    def talk(self,session,lines):
        """Run the reader of the voice program with the given lines and return what was sent back."""
        sent=[]
        done=threading.Event()
        def write(raw):
            sent.append(json.loads(raw))
            if 'partial' not in sent[-1]:
                done.set()
        child=SimpleNamespace(stdout=self.feed(lines,done),stdin=SimpleNamespace(write=write,flush=lambda:None),poll=lambda:None,terminate=Mock())
        self.back.listener=child
        with patch.object(companion,'ROOT',self.folder):
            self.back.serve_voice(child,session)
        child.terminate.assert_called_once()
        return sent

    @staticmethod
    def feed(lines,done):
        for line in lines:
            if line=='wait':
                done.wait(5)
            else:
                yield json.dumps(line).encode()

    def test_only_the_current_voice_question_is_answered(self):
        session=server.dialogue.Session(Mock(return_value=iter([dict(text='第一句。第二句。')])),server.entries,server.modify,Mock(),dict)
        (self.folder/'.local-ai/voice-models').mkdir(parents=True)
        (self.folder/'.local-ai/voice-models/campplus.onnx').write_bytes(b'x')
        sent=self.talk(session,[dict(text='old',serial=1),dict(cancel=True,serial=2,role='friday'),dict(cancel=True,serial=1),dict(text='half',serial=2,partial=True),
                                dict(text='讲个笑话',serial=2),'wait'])
        self.assertEqual([(r['text'],r.get('partial'),r['serial']) for r in sent],[('第一句。',True,2),('第二句。',None,2)])
        self.assertEqual(session.chat.call_args.args[0]['assistant'],'friday')

    def test_an_error_in_the_answer_is_spoken(self):
        session=server.dialogue.Session(Mock(side_effect=RuntimeError('secret')),server.entries,server.modify,Mock(),dict)
        sent=self.talk(session,[dict(cancel=True,serial=1),dict(text='讲个笑话',serial=1),'wait'])
        self.assertEqual(sent,[dict(text='这次处理没有完成，请再试一次。',serial=1)])

    def test_an_answer_for_a_stopped_voice_program_is_dropped(self):
        for replaced in (False,True):
            asked,go=threading.Event(),threading.Event()
            session=Mock(current=lambda serial:True,reply=lambda text,serial,stream:asked.set() or go.wait(5) and dict(text='late'))
            child=Mock(stdout=[json.dumps(dict(cancel=True,serial=1)),json.dumps(dict(text='hi',serial=1)),'{broken'],poll=lambda:None)
            child.stdin.write.side_effect=OSError
            self.back.listener=child
            before=set(threading.enumerate())
            lost=self.enterContext(patch.object(threading,'excepthook'))
            self.back.serve_voice(child,session)
            # A broken line ends the talk and the program.
            session.cancel.assert_called_with()
            child.terminate.assert_called_once_with()
            self.assertTrue(asked.wait(5))
            if replaced:
                self.back.listener=None
            go.set()
            for worker in set(threading.enumerate())-before:
                worker.join(5)
            self.assertEqual((child.stdin.write.call_count,lost.call_count),(0 if replaced else 1,0))
        self.back.listener=None

    def test_the_voice_program_is_started_and_replaced(self):
        session=Mock()
        self.back.dialogue_factory=lambda:session
        with patch.object(companion,'voice_available',return_value=True),patch.object(self.back,'serve_voice'):
            self.back.configure(dict(self.ON,dialogue=True,dualWake=True,readOnlyVoice=True))
            self.build.assert_not_called()
            self.later(13)
            self.assertEqual((self.spawn.call_args.args[0][-1],session.read_only),('--dual-wake',True))
            self.spawn.return_value.wait.side_effect=[subprocess.TimeoutExpired('voice',2),0]
            self.assertEqual(self.back.pause_voice(),dict(voicePaused=True))
            self.spawn.return_value.kill.assert_called_once()
            session.cancel.assert_called()
            self.later(60)
            self.spawn.assert_called_once()
            self.back.pause_voice(False)
            self.later(1)
            self.spawn.return_value.poll.return_value=1
            self.later(1)
        self.assertEqual((self.spawn.call_count,self.back.failures),(2,1))
        self.browser.assert_not_called()


class Timers(Fixture):
    def loop(self,rounds=1):
        stop=Mock()
        stop.is_set.side_effect=lambda:stop.wait.call_count>=rounds
        with patch.object(server,'metrics',return_value={}):
            server.reminders(stop)

    def test_a_due_task_is_announced_once(self):
        self.add()
        self.today=self.today.fromtimestamp(server.entries()[0]['due']+1,self.today.tzinfo)
        back=Mock()
        back.check.return_value=[]
        with patch.object(server,'notify') as say,patch.object(server,'background',back):
            self.loop(3)
        say.assert_called_once_with('实验报告','到期提醒')
        self.assertEqual(back.tick.call_count,3)

    def test_one_failure_does_not_end_the_reminders(self):
        back=Mock()
        back.check.side_effect=[OSError,['内存紧张']]
        with patch.object(server,'notify') as say,patch.object(server,'background',back),patch.object(server.pulse,'fault') as fault:
            self.loop(2)
        fault.assert_called_once_with('TIMER')
        say.assert_called_once_with('内存紧张','主动提醒')

    def test_a_security_notice_goes_to_the_open_page_first(self):
        back=companion.Companion(server.connect,'')
        back.message='早'
        with patch.object(server,'background',back),patch.object(server,'notify') as say:
            server.security_notice('发现新启动项')
            say.assert_not_called()
            self.assertEqual(back.heartbeat()['message'],'早\n发现新启动项')
            back.last_seen-=60
            server.security_notice('发现新启动项')
            say.assert_called_once_with('发现新启动项','FRIDAY 安全提醒')

    @unittest.skipUnless(os.name=='nt','Windows only')
    def test_a_notice_window_never_blocks(self):
        shown=threading.Event()
        with patch.object(server.ct.windll.user32,'MessageBoxW',lambda *a:shown.set()):
            server.notify('text','title')
            self.assertTrue(shown.wait(3))


class Advice(Fixture):
    def setUp(self):
        super().setUp()
        self.top=self.enterContext(patch.object(awareness.subprocess,'run'))
        self.top.return_value=SimpleNamespace(stdout='[{"app":"code","mb":900},{"app":"chrome","mb":700}]'.encode())
        self.advisor=awareness.Advisor(server.connect,server.entries,lambda:dict(cpu=3,ram=50,disk=60))
        self.state=self.enterContext(patch.object(awareness,'foreground',return_value=dict(app='code',idle=1,state='编程')))

    def test_the_largest_programs(self):
        self.assertEqual(awareness.top_memory()[0],dict(app='code',mb=900))
        self.top.return_value=SimpleNamespace(stdout=b'{"app":"code","mb":900}')
        self.assertEqual(awareness.top_memory(),[dict(app='code',mb=900)])
        self.top.side_effect=OSError
        self.assertEqual(awareness.top_memory(),[])
        self.assertIn('无法读取',self.advisor.report('health'))

    def test_old_temporary_files_are_counted_and_kept(self):
        with tempfile.TemporaryDirectory() as folder,patch.object(awareness.tempfile,'gettempdir',return_value=folder):
            now=time.time()
            for name,age,size in (('old',8,1048576),('new',1,5000000)):
                path=Path(folder)/name
                path.write_bytes(b'x'*size)
                os.utime(path,(now-age*86400,)*2)
            (Path(folder)/'sub').mkdir()
            self.assertIn('1 个超过 7 天的文件，共约 1.0 MB',awareness.temp_hint(now))
            self.assertEqual(len(list(Path(folder).iterdir())),3)
        with patch.object(awareness.tempfile,'gettempdir',return_value=folder):
            self.assertIn('无法估算',awareness.temp_hint(now))

    def test_the_overview(self):
        self.add(effort=60,travel=20)
        whole=self.advisor.snapshot(True,True)
        self.assertEqual((whole['context']['state'],whole['metrics']['cpu'],len(whole['top'])),('编程',3,2))
        self.assertEqual(whole['plan']['slots'][0]['title'],'实验报告')
        self.assertEqual(self.advisor.snapshot(False)['context'],{})
        self.assertNotIn('top',self.advisor.snapshot(False))
        self.assertIn('CPU 3% · 内存 50% · 磁盘 60%',self.advisor.report('health'))
        self.assertIn('实验报告',self.advisor.report('schedule'))

    def test_advice_fits_the_work_and_is_given_once(self):
        now=int(time.time())
        said=lambda later,messages=():self.advisor.advise({},now+later,True,messages)
        self.assertEqual(said(0),[])
        self.assertIn('监测报错窗口',said(600)[0])
        self.assertEqual(said(660),[])
        self.state.return_value=dict(state='会议')
        with patch.object(self.advisor,'schedule') as schedule:
            self.assertEqual(said(700),[])
            schedule.assert_not_called()
        self.assertIn('code 900 MB',said(720,['内存已连续一分钟'])[0])
        self.assertIn('临时',said(740,['程序所在磁盘已连续一分钟'])[0])

    @unittest.skipUnless(os.name=='nt','Windows only')
    def test_the_real_reader_names_no_window(self):
        self.enterContext(patch.object(awareness,'foreground',REAL_FOREGROUND))
        state=awareness.foreground()
        self.assertLessEqual(set(state),{'app','idle','state'})
        self.assertTrue(state=={} or state['idle']>=0)


REAL_FOREGROUND=awareness.foreground


class Speech(unittest.TestCase):
    """The offline decoder is replaced by a small program with the same line protocol."""
    def setUp(self):
        self.folder=Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(speech_bridge.companion,'voice_available',return_value=True))
        self.enterContext(patch.object(speech_bridge.companion,'VOICE_PYTHON',sys.executable))
        self.enterContext(patch.object(speech_bridge.companion,'ROOT',self.folder))
        self.addCleanup(speech_bridge.stop)

    def program(self,code):
        speech_bridge.stop()
        path=self.folder/'decoder.py'
        path.write_text('import sys,json,time\nfor line in sys.stdin:\n    item=json.loads(line)\n    '+code,encoding='utf8')
        self.enterContext(patch.object(speech_bridge,'__file__',str(path)))

    def test_one_program_answers_several_sentences(self):
        self.program('print(json.dumps(dict(text=str(item["lang"])+str(len(item["pcm"])))),flush=True)')
        self.assertEqual(speech_bridge.request(dict(op='warm',lang='zh'))['text'],'zh0')
        first=speech_bridge.child
        sound=__import__('base64').b64encode(bytes(6400)).decode()
        self.assertEqual(speech_bridge.request(dict(op='decode',pcm=sound,lang='fr'))['text'],'None'+str(len(sound)))
        self.assertIs(speech_bridge.child,first)
        speech_bridge.stop(object())
        self.assertIsNone(first.poll())
        speech_bridge.stop()
        self.assertIsNotNone(first.poll())

    def test_a_broken_program_is_ended_and_started_again(self):
        self.program('print("[]",flush=True)')
        with self.assertRaisesRegex(ValueError,'离线识别'):
            speech_bridge.request(dict(op='warm'))
        speech_bridge.child.wait(5)
        self.program('print(json.dumps(dict(text="ok")),flush=True)')
        self.assertEqual(speech_bridge.request(dict(op='warm'))['text'],'ok')
        with patch.object(speech_bridge.companion,'voice_available',return_value=False),self.assertRaisesRegex(ValueError,'Install-Voice'):
            speech_bridge.request(dict(op='warm'))


class Start(unittest.TestCase):
    def test_the_rules_do_not_delay_the_start(self):
        """Compiling them took a tenth of every start. The first request must not pay for it either."""
        code='''
import importlib,json,re
from datetime import datetime
import planner
real,made=re.compile,[]
def counted(pattern,*flags):
    made.append(pattern)
    return real(pattern,*flags)
re.compile=counted
importlib.reload(planner)
steps=[len(made)]
if hasattr(planner,"prepare"):
    planner.prepare()
steps.append(len(made))
for text in ("明天早上8点提醒我吃药","每周五下午3点提醒我交周报","remind me at 9pm to call mum","ingatkan saya setiap hari pukul 8 pagi",
             "set a laundry timer for 40 minutes","怎么打开计算器？","不要提醒我了","查看电脑性能，然后打开计算器"):
    planner.contract(text,datetime(2026,12,28,20))
print(json.dumps([*steps,len(made)]))
'''
        out=subprocess.run([sys.executable,'-B','-c',code],capture_output=True,timeout=60,env=dict(os.environ,PYTHONUTF8='1'))
        start,prepared,used=json.loads(out.stdout)
        self.assertEqual((start,used-prepared),(0,0),out.stderr)
        self.assertGreater(prepared,40)


if __name__=='__main__':
    unittest.main()
