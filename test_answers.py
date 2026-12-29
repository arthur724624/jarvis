"""How a question becomes an answer: model choice, review, fallback, sources, voice and the tools that need no model."""
from contextlib import closing
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock,patch
from urllib.error import HTTPError
import base64
import io
import itertools
import json
import subprocess
import sys
import time
import unittest
import zipfile

import dialogue
import knowledge
import local_ai as ai
import planner
import pulse
import reasoning
import server
from test_round2 import Fixture

IMAGE=dict(mime='image/png',data=base64.b64encode(b'\x89PNG\r\n\x1a\n'+bytes(40)).decode())
DEEP='请分析这个方案的优缺点并比较两种做法'


class Chat(Fixture):
    """The model is a list of prepared answers. An exception in the list is raised at that point."""
    def setUp(self):
        super().setUp()
        self.asked=[]
        self.replies=[]
        self.enterContext(patch.object(server,'_generate',self.generate))
        self.enterContext(patch.object(ai,'installed',return_value={ai.MODEL,ai.DEEP_MODEL}))
        self.choose=self.enterContext(patch.object(ai,'choose',return_value=ai.DEEP_MODEL))
        self.enterContext(patch.object(ai,'quick',return_value=ai.MODEL))

    def generate(self,body):
        self.asked.append(json.loads(json.dumps(body)))
        reply=self.replies.pop(0)
        for part in reply if isinstance(reply,tuple) else (reply,):
            if isinstance(part,Exception):
                raise part
            yield dict(text=part)
        yield dict(done=True)

    def ask(self,text,*replies,**data):
        self.asked.clear()
        self.replies[:]=replies
        self.got=[]
        for part in server.chat(dict(text=text,**data)):
            self.got.append(part)
        self.assertEqual(self.replies,[])
        return ''.join(p.get('text','') for p in self.got)

    def models(self):
        return [body['model'] for body in self.asked]

    def system(self,i=0):
        return self.asked[i]['messages'][0]['content']

    def test_a_short_question_is_asked_once(self):
        self.assertEqual(self.ask('马来西亚的首都是哪里','吉隆坡'),'吉隆坡')
        self.assertEqual(self.models(),[ai.MODEL])
        with patch.object(ai,'quick',return_value=ai.DEEP_MODEL):
            self.ask('马来西亚的首都是哪里','吉隆坡')
        self.assertEqual((self.models(),self.got[0]['method']),([ai.DEEP_MODEL],'4B 快速 · 已在显卡'))

    def test_the_other_assistant_checks_a_long_answer(self):
        for reply,text,approved in (('OK.','草稿',True),('更正后的答案','更正后的答案',False)):
            self.assertEqual(self.ask(DEEP,'草稿',reply),text)
            self.assertEqual((self.got[-1]['collaboration']['approved'],self.got[-1]['collaboration']['proposal']),(approved,'草稿'))
            self.assertEqual(self.got[-1]['collaboration']['reviewer'],'friday')
        self.assertIn('FRIDAY',self.system(1))
        self.assertEqual(self.asked[1]['messages'][-2],dict(role='assistant',content='草稿'))
        self.assertEqual(self.ask(DEEP,'草稿','OK',team=False),'草稿')
        self.assertEqual((self.got[-1]['method'],'collaboration' in self.got[-1]),('4B · 已自检',False))
        self.assertEqual(self.ask(DEEP,'草稿',review=False),'草稿')

    def test_an_unfinished_check_keeps_the_draft_and_says_so(self):
        for reply in (ValueError('busy'),('半',ValueError('lost')),'','更正\n（达到本轮长度限制，可说「请继续」。）'):
            self.assertEqual(self.ask(DEEP,'草稿',reply),'草稿')
            self.assertIn('复核未完成',self.got[-1]['method'])
        with self.assertRaises(pulse.Cancelled):
            self.ask(DEEP,'草稿',pulse.Cancelled('停止'))

    def test_the_small_model_takes_over_only_before_the_first_word(self):
        self.assertEqual(self.ask(DEEP,ValueError('no memory'),'答案','OK'),'答案')
        self.assertEqual(self.models(),[ai.DEEP_MODEL,ai.MODEL,ai.MODEL])
        self.assertTrue(any(p.get('routeNote') for p in self.got))
        with self.assertRaisesRegex(ValueError,'lost'):
            self.ask(DEEP,('半句',ValueError('lost')))
        self.assertEqual(self.got[-1],dict(text='半句',interrupted=True))
        # A chosen model is never replaced, and neither is one that was refused or stopped.
        for error,options in ((ValueError('no'),dict(mode='deep')),(ai.AccessDenied('no'),{}),(pulse.Cancelled('no'),{})):
            with self.assertRaises(type(error)):
                self.ask(DEEP,error,**options)
            self.assertEqual(self.models(),[ai.DEEP_MODEL])
        with self.assertRaisesRegex(ValueError,'未生成'):
            self.ask(DEEP,' ')

    def test_the_users_choice_and_limits(self):
        self.choose.return_value=ai.MODEL
        self.ask(DEEP,'草稿','OK')
        self.assertIn('使用 2B',self.got[0]['phase'])
        for text,data in (('x',dict(mode='turbo')),('x'*2201,{}),(DEEP,dict(mode='deep')),('x',dict(provider='other')),('x',dict(provider='claude',library=1)),
                          ('x',dict(history=[dict(role='system',content='y')]))):
            with self.subTest(data=data),self.assertRaises(ValueError):
                self.ask(text,**data)
            self.assertEqual(self.asked,[])
        self.choose.return_value=None
        with self.assertRaisesRegex(ValueError,'暂不可用'):
            self.ask(DEEP)

    def test_a_long_wait_says_what_is_happening(self):
        clock=itertools.count(0,3)
        with patch.object(server.time,'monotonic',side_effect=lambda:next(clock)):
            self.assertEqual(self.ask(DEEP,('草','稿','。'),('更','正')),'更正')
        phases=[p['phase'] for p in self.got if 'phase' in p]
        # Once at the start and once for each packet, of which the last one only says "done".
        self.assertEqual([phases.count(p) for p in dict.fromkeys(phases)],[1+4,1+3])
        # Without a wait each step is named once.
        self.ask(DEEP,('草','稿','。'),('更','正'))
        self.assertEqual(len([p for p in self.got if 'phase' in p]),2)

    def test_the_largest_model_gives_way_while_answers_are_slow(self):
        self.choose.return_value=ai.EXPERT_MODEL
        with patch.object(pulse,'constrained',return_value=True) as slow:
            self.ask(DEEP,'草稿','OK')
            self.assertEqual(self.models(),[ai.DEEP_MODEL]*2)
            self.assertIn('改用已安装的 4B',str(self.got))
            slow.return_value=False
            self.ask(DEEP,'草稿','OK')
            self.assertEqual(self.models(),[ai.EXPERT_MODEL]*2)

    def test_learned_wishes_are_a_hint_and_never_an_order(self):
        with patch.object(server.learning,'advice',return_value=dict(style='先给步骤。',hint='',deepen=False)) as learned:
            self.ask('介绍一下番茄工作法','好')
            self.assertIn('仅在不冲突时参考以下用户偏好：先给步骤。',self.system())
            self.ask('介绍一下番茄工作法','好',isolated=True)
            self.assertNotIn('先给步骤',self.system())
            learned.return_value=dict(style='',hint='',deepen=True)
            self.ask('介绍一下番茄工作法','好','OK')
            self.assertEqual(self.models(),[ai.DEEP_MODEL]*2)

    def test_old_messages_are_left_out_first(self):
        talk=[dict(role=r,content=c*900) for r,c in (('user','a'),('assistant','b'),('user','c'),('assistant','d'))]
        self.ask('继续说说','好',history=talk)
        self.assertEqual([m['content'][:1] for m in self.asked[0]['messages'][1:]],['c','d','继'])
        self.ask('继续说说','好',history=[dict(role='user',content='a'*1500),dict(role='assistant',content='b'*1500)])
        self.assertEqual(len(self.asked[0]['messages']),2)

    def test_a_picture_is_sent_with_the_question(self):
        self.ask('这张图有什么问题，请分析','一张表','OK',attachment=IMAGE)
        self.assertEqual((self.models()[0],self.asked[0]['messages'][-1]['images']),(ai.DEEP_MODEL,[IMAGE['data']]))
        for wrong in (dict(mime='application/pdf',data=IMAGE['data']),dict(mime='text/html',data=''),dict(mime='image/png',data='A'*7100001)):
            with self.assertRaises(ValueError):
                self.ask('这张图',attachment=wrong)
        with self.assertRaisesRegex(ValueError,'1000 字'):
            self.ask('字'*1001,attachment=IMAGE)

    def document(self,name='课程.txt',text='期末报告在十二月三十日截止。迟交每天扣十分。'):
        return knowledge.manage(server.connect,dict(op='add',name=name,data=base64.b64encode(text.encode()).decode()))[0]['id']

    def test_answers_from_the_library_carry_their_sources(self):
        sid=self.document()
        with patch.object(ai,'status',return_value='offline'):
            self.ask('期末报告截止日期','十二月三十日 [1]',library=sid)
            refs=next(p['references'] for p in self.got if 'references' in p)
            self.assertEqual((len(refs),refs[0]['title']),(1,'课程.txt'))
            self.assertIn('[1] 期末报告在十二月三十日截止',self.system())
            self.assertIn('没有找到相关原文',self.ask('量子纠缠',library=sid))
            for data in (dict(attachment=IMAGE),dict(document=True)):
                with self.assertRaisesRegex(ValueError,'移除附件'):
                    self.ask('期末',library=sid,**data)

    def test_only_matching_and_visible_notes_are_used(self):
        server.modify(dict(op='add',items=[dict(kind='memory',title='通勤坐火车'),dict(kind='memory',title='通勤密道',owner='friday'),
                                           dict(kind='memory',title='通勤旧路线',expires=int(time.time())-5),dict(kind='memory',title='喜欢深色界面')]))
        with patch.object(ai,'status',return_value='offline'):
            self.ask('我的通勤方式','火车',share=True)
        notes=self.system().split('Saved notes:')[1]
        self.assertIn('通勤坐火车',notes)
        for hidden in ('密道','旧路线','深色'):
            self.assertNotIn(hidden,notes)
        self.ask('我的通勤方式','不知道')
        self.assertNotIn('Saved notes',self.system())

    def test_notes_without_a_match_fall_back_to_shared_preferences(self):
        server.modify(dict(op='add',items=[dict(kind='memory',title='喜欢深色界面'),dict(kind='memory',title='项目甲的预算',category='project',project='甲')]))
        with patch.object(ai,'status',return_value='offline'):
            self.ask('你好吗','好',share=True)
        self.assertIn('喜欢深色界面',self.system())
        self.assertNotIn('预算',self.system())

    def test_a_plan_is_never_an_answer(self):
        self.assertEqual((self.ask('今天天气如何',planOnly=True),self.got[-1]),('',dict(proposal=dict(tool='incomplete'),done=True)))
        for found in (None,dict(tool='launch',query='计算器')):
            with patch.object(planner,'propose',return_value=found):
                self.ask('打开计算器',tools=True,planOnly=True)
                self.assertEqual(self.got[-1]['proposal'],found or dict(tool='incomplete'))
        self.assertEqual(self.asked,[])

    def test_a_calculation_needs_no_model(self):
        self.assertIn('= 14',self.ask('计算 2*(3+4)'))
        self.assertEqual((self.got[0]['method'],self.asked),('双重验算',[]))

    def test_a_spoken_answer_is_short_and_streams(self):
        self.ask('讲个笑话',('一。','二。'),voice=True)
        self.assertEqual([p['text'] for p in self.got if 'text' in p],['一。','二。'])
        self.assertEqual((self.got[0]['spoken'],self.asked[0]['options']['num_predict']),(True,260))
        self.ask(DEEP,('一。','二。'),voice=True,review=False)
        self.assertEqual(([p['text'] for p in self.got if 'text' in p],self.models()),(['一。','二。'],[ai.DEEP_MODEL]))

    def test_both_assistants_give_their_own_view(self):
        self.ask('你们两个一起分析一下搬家计划','先列清单','补充：先量尺寸')
        self.assertIn('at most three sentences',self.system())
        self.assertIn('standalone recommendation',self.asked[1]['messages'][-1]['content'])
        self.assertTrue(self.got[-1]['collaboration']['discussion'])


class Stream(unittest.TestCase):
    """Lines of the engine as they arrive."""
    def read(self,*packets,error=None):
        lines=[json.dumps(p).encode()+b'\n' if not isinstance(p,bytes) else p for p in packets]
        with patch.object(ai,'start'),patch.object(server,'open_model',side_effect=error,return_value=io.BytesIO(b''.join(lines))):
            return list(server._stream_model(dict(model=ai.MODEL)))

    def part(self,text,**fields):
        return dict(model=ai.MODEL,message=dict(content=text),**fields)

    def test_a_cut_answer_says_so(self):
        got=self.read(self.part('a'),b'\n',self.part('b',done=True,done_reason='length'))
        self.assertEqual(''.join(p.get('text','') for p in got[:2]),'ab')
        self.assertIn('请继续',got[2]['text'])
        self.assertTrue(got[-1]['done'])

    def test_wrong_packets_are_never_an_answer(self):
        end=self.part('a',done=True)
        for packets in ([self.part('a')],[[],end],[dict(self.part('a'),model='other'),end],[dict(error='x',model=ai.MODEL),end],[dict(model=ai.MODEL,message=[]),end],
                        [dict(model=ai.MODEL,message=dict(content=5)),end],[self.part(' ',done=True)],[b'{broken\n',end]):
            with self.subTest(packets=packets),self.assertRaises(ValueError):
                self.read(*packets)

    def test_failures_say_what_to_do(self):
        for error,text in ((HTTPError('u',404,'m',{},io.BytesIO()),'暂时无法找到'),(HTTPError('u',500,'m',{},io.BytesIO()),'请求失败（500）'),
                           (TimeoutError(),'超时'),(ConnectionRefusedError(),'重新启动')):
            with self.assertRaisesRegex(ValueError,text):
                self.read(error=error)


class Cloud(Fixture):
    """The optional cloud answer. Nothing leaves this computer: the connection is replaced."""
    def setUp(self):
        super().setUp()
        self.enterContext(patch.object(server,'KEY','fixture-key'))
        self.open=self.enterContext(patch.object(server.http,'urlopen'))

    def ask(self,*events,**data):
        lines=[b': comment\n']+[b'data: '+json.dumps(e).encode()+b'\n' for e in events]
        self.open.return_value.__enter__.return_value=lines
        return list(server.chat(dict(dict(text='打开计算器',provider='claude'),**data)))

    def sent(self):
        return json.loads(self.open.call_args.args[0].data)

    STOP=dict(type='message_stop')

    def test_text_and_sources(self):
        got=self.ask(dict(type='content_block_delta',delta=dict(type='text_delta',text='你好')),
                     dict(type='content_block_delta',delta=dict(type='citations_delta',citation=dict(url='https://a.org',title='A'))),
                     dict(type='content_block_delta',delta=dict(type='citations_delta',citation=dict(url='javascript:x'))),
                     dict(type='message_delta',delta=dict(stop_reason='max_tokens')),self.STOP,search=True)
        self.assertEqual(got[:2],[dict(text='你好'),dict(url='https://a.org',title='A')])
        self.assertIn('尚未完成',got[2]['text'])
        self.assertEqual(got[3:],[dict(done=True)])
        self.assertEqual([t['name'] for t in self.sent()['tools']],['web_search'])
        self.assertNotIn('fixture-key',self.open.call_args.args[0].data.decode())

    def test_only_listed_actions_are_proposed(self):
        def plan(actions):
            text=json.dumps(dict(actions=actions))
            return self.ask(dict(type='content_block_start',content_block=dict(name='propose_actions')),
                            *[dict(type='content_block_delta',delta=dict(type='input_json_delta',partial_json=p)) for p in (text[:9],text[9:])],
                            dict(type='content_block_stop'),self.STOP)
        self.assertEqual(plan(['calculator','youtube']),[dict(actions=['calculator','youtube']),dict(done=True)])
        for wrong in ([],['format'],['calculator']*6):
            self.assertEqual(plan(wrong),[dict(done=True)])
        for text in ('不要打开计算器','怎么打开计算器'):
            self.ask(self.STOP,text=text)
            self.assertNotIn('tools',self.sent())
        self.ask(self.STOP,text='总结这份文件',document=True)
        self.assertNotIn('tools',self.sent())

    def test_only_shared_preferences_leave_the_computer(self):
        server.modify(dict(op='add',items=[dict(kind='memory',title='喜欢简短'),dict(kind='memory',title='私人',owner='friday'),
                                           dict(kind='memory',title='项目',category='project',project='甲'),dict(kind='task',title='待办')]))
        self.ask(self.STOP,share=True)
        self.assertIn('喜欢简短',self.sent()['system'])
        for hidden in ('私人','项目','待办'):
            self.assertNotIn(hidden,self.sent()['system'])
        self.ask(self.STOP)
        self.assertNotIn('喜欢简短',self.sent()['system'])

    def test_a_file_is_attached(self):
        self.ask(self.STOP,attachment=dict(IMAGE,mime='application/pdf'))
        self.assertEqual([part['type'] for part in self.sent()['messages'][-1]['content']],['document','text'])

    def test_errors(self):
        for events in ([dict(type='error')],[dict(type='message_start')]):
            with self.assertRaises(ValueError):
                self.ask(*events)
        self.open.reset_mock()
        for data in (dict(model='other'),dict(history=[dict(role='system',content='x')]),dict(text='')):
            with self.assertRaises(ValueError):
                self.ask(self.STOP,**data)
        with patch.object(server,'KEY',''),self.assertRaisesRegex(ValueError,'连接 Claude'):
            self.ask(self.STOP)
        self.open.assert_not_called()


class Actions(Fixture):
    def setUp(self):
        super().setUp()
        self.spawn=self.enterContext(patch.object(server.subprocess,'Popen'))
        self.open=self.enterContext(patch.object(server.os,'startfile',create=True))

    def test_listed_programs_and_pages(self):
        server.action('youtube')
        self.open.assert_called_once_with(server.SITES['youtube'])
        for name,file in (('notepad','notepad.exe'),('calculator','calc.exe')):
            server.action(name)
            path=Path(self.spawn.call_args.args[0][0])
            self.assertEqual((path.name,path.parent.name),(file,'System32'))
        self.spawn.reset_mock()
        with patch.dict(server.os.environ,LOCALAPPDATA=str(server.DB.parent),ProgramFiles=str(server.DB.parent)):
            with self.assertRaisesRegex(ValueError,'VS Code'):
                server.action('vscode')
            code=server.DB.parent/'Programs/Microsoft VS Code/Code.exe'
            code.parent.mkdir(parents=True)
            code.write_bytes(b'x')
            server.action('vscode')
        self.assertEqual(self.spawn.call_args.args[0],[str(code)])
        for name in ('cmd','light:light.a:turn_on','../calc'):
            with self.assertRaises(ValueError):
                server.action(name)

    def test_volume_keys_are_pressed_and_released(self):
        with patch.object(server.ct.windll.user32,'keybd_event') as keys:
            server.action('volume_down')
        self.assertEqual([c.args for c in keys.call_args_list],[(174,0,0,0),(174,0,2,0)])

    def test_a_lamp_reports_what_was_read_back(self):
        with patch.object(server,'DEVICES',['light.a']),patch.object(server.home,'handle',side_effect=[dict(verified=True),dict(verified=False)]) as lamp:
            self.assertIn('已读回',server.action('light:light.a:turn_on'))
            self.assertIn('未能验证',server.action('light:light.a:turn_off'))
        lamp.assert_called_with(dict(device='light.a',op='turn_off',confirmed=True))

    def test_the_steps_of_a_check_read_only_what_was_shared(self):
        self.add()
        server.modify(dict(op='add',items=[dict(kind='memory',title='报告用蓝色模板')]))
        self.assertIn('实验报告',server.collect_step('calendar',{}))
        with patch.object(server.advisor,'report',return_value='CPU 3%') as report:
            self.assertEqual(server.collect_step('health',{}),'CPU 3%')
            report.assert_called_once_with('health')
        job=dict(text='报告模板',role='jarvis',project='',share=True)
        with patch.object(ai,'status',return_value='offline'):
            self.assertIn('蓝色模板',server.collect_step('memory',job))
        for key,data in (('memory',dict(job,share=False)),('files',job)):
            with self.assertRaises(ValueError):
                server.collect_step(key,data)
        self.assertEqual(server.collect_step('security',{}),'尚未启用')
        watch=Mock()
        with patch.object(server,'watch',watch):
            for state,text in ((dict(checked=0,error='',review=0,unknown=0),'尚无可用'),(dict(checked=1,error='',review=2,unknown=1),'2 项待核对，1 项不可读')):
                watch.request.return_value=state
                self.assertIn(text,server.collect_step('security',{}))

    def test_entries_reject_what_cannot_be_right(self):
        self.add()
        ident=server.entries()[0]['id']
        for wrong in (dict(op='add',items=[]),dict(op='add',items=[dict(kind='task',title='x')]*201),dict(op='add',items=[dict(kind='note',title='x')]),
                      dict(op='add',items=[dict(kind='task',title='x',due=-1)]),dict(op='add',items=[dict(kind='task',title=' ')]),dict(op='erase'),
                      dict(op='edit',id=ident,title='x',due='soon'),dict(op='edit',id=ident,title='x',revision=99),dict(op='undo',id=ident)):
            with self.subTest(wrong=str(wrong)[:60]),self.assertRaises((ValueError,KeyError)):
                server.modify(wrong)
        self.assertEqual([r['title'] for r in server.entries()],['实验报告'])

    def test_a_table_is_counted_exactly(self):
        text=server.table_summary('name,score,note\nA,0.1,x\nB,0.2,\n\nC,,y')['report']
        self.assertIn('3 行 · 3 列',text)
        self.assertIn('score　缺失 1 · 均值 0.15 · 最小 0.1 · 最大 0.2',text)
        self.assertIn('note　缺失 1 · 不同值 2',text)
        for wrong in ('','a,b\n1','a,b','a,b\n"1,2',','.join('a'*51)+'\n1',5,'a\n'+'1\n'*10001):
            with self.subTest(wrong=str(wrong)[:12]),self.assertRaises(ValueError):
                server.table_summary(wrong)
        for text in ('a\n1e999','a\n1\nx','a\nx\n1','a\nnan'):
            self.assertNotIn('均值',server.table_summary(text)['report'])

    def test_the_health_list_names_a_broken_database(self):
        with patch.object(ai,'installed',return_value=None),patch.object(server,'metrics',return_value={}):
            self.assertIn('MODEL_OFFLINE',[r['code'] for r in server.health()])
            with patch.object(server.vault,'status',side_effect=ValueError):
                self.assertIn('DB_INVALID',[r['code'] for r in server.health()])
            with patch.object(server,'DB',server.DB.with_name('gone.db')):
                self.assertIn('DB_MISSING',[r['code'] for r in server.health()])
            with patch.object(server.companion,'voice_available',side_effect=RuntimeError):
                self.assertIn('CHECK_ERROR',[r['code'] for r in server.health()])


class Voice(Fixture):
    def setUp(self):
        super().setUp()
        self.action=Mock(return_value='已发出启动请求。')
        self.chat=Mock(side_effect=lambda data:iter([dict(text='回答')]))
        self.talk=dialogue.Session(self.chat,server.entries,server.modify,self.action,lambda:dict(cpu=3,ram=50,disk=60),lambda:'先写提纲',self.book)
        self.talk.cancel(1)

    def say(self,text):
        return self.talk.reply(text,1)['text']

    def test_a_deadline_is_planned_and_saved_after_the_right_words(self):
        plan='明天下午三点前要交报告，还要做45分钟，帮我安排并提醒'
        self.assertIn('请说确认设置',self.say(plan))
        self.assertEqual(server.entries(),[])
        # Nothing was done, so the answer must not ask the user to check the computer.
        self.assertIn('不匹配，已取消',self.say('确认执行'))
        self.assertIn('没有待确认',self.say('确认设置'))
        self.action.assert_not_called()
        self.say(plan)
        self.say('确认设置')
        self.assertTrue(server.entries())
        self.assertNotIn('请说确认设置',self.say('帮我安排并提醒'))
        self.talk.read_only=True
        self.assertIn('只读',self.say(plan))
        self.assertIn('只读',self.say('确认设置'))

    def test_a_change_of_a_reminder_is_made_on_the_screen(self):
        self.add()
        before=server.entries()
        for text in ('取消明天的提醒','停止每天的提醒','turn off my alarm'):
            with self.subTest(text=text):
                self.assertRegex(self.say(text),'任务与提醒.*没有改动')
        self.assertEqual(server.entries(),before)
        self.chat.assert_not_called()

    def test_a_program_needs_the_right_confirmation_in_time(self):
        self.assertIn('请说确认执行',self.say('打开计算器'))
        self.assertIn('不匹配',self.say('确认设置'))
        self.action.assert_not_called()
        self.say('打开计算器')
        with patch.object(dialogue.time,'monotonic',return_value=time.monotonic()+26):
            self.assertIn('没有待确认',self.say('确认执行'))
        self.action.assert_not_called()
        self.say('open notepad')
        self.say('确认执行')
        self.action.assert_called_once_with('notepad')
        self.assertIn('仅允许',self.say('打开微信'))

    def test_without_the_journal_the_action_still_needs_words(self):
        self.talk.deadlines=None
        self.say('打开计算器')
        self.assertEqual(self.say('确认执行'),'已发出启动请求。')
        self.assertIn('请说确认设置',self.say('十分钟后提醒我喝水'))
        self.assertEqual(self.say('确认设置'),'已设置提醒。')
        self.assertEqual([r['title'] for r in server.entries()],['喝水'])

    def test_a_failed_action_is_not_repeated(self):
        self.action.side_effect=OSError
        self.say('打开计算器')
        self.assertIn('结果未核实',self.say('确认执行'))
        self.assertIn('没有待确认',self.say('确认执行'))

    def test_a_reminder_that_became_late_is_not_saved(self):
        self.say('一分钟后提醒我喝水')
        with patch.object(dialogue.time,'time',return_value=datetime.now().timestamp()+200):
            self.assertIn('时间已过',self.say('确认设置'))
        self.assertEqual(server.entries(),[])

    def test_questions_about_the_day(self):
        self.assertEqual(self.say('我的任务'),'暂时没有待办。')
        self.add()
        first='12月28日 15点30分 实验报告'
        self.assertEqual((self.say('我的任务'),self.say('下一步做什么')),(first,'先写提纲'))
        self.assertEqual((self.say('今天还有哪些提醒'),self.say('what reminders do I have')),(first,first))
        # "When does my alarm ring" needs the times, the earliest first.
        for title,due in (('买牛奶',None),('考试',31),('起床',30)):
            server.modify(dict(op='add',items=[dict(kind='task',title=title,due=due and int(datetime(2026,12,due,7,5).timestamp()))]))
        self.assertEqual(self.say('我的闹钟几点响'),first+'。12月30日 07点05分 起床。12月31日 07点05分 考试。买牛奶')
        self.assertRegex(self.say('现在几点'),r'现在是 \d\d 点')
        self.assertIn('处理器使用率 3%',self.say('检查电脑性能'))
        self.assertIn('当前处理器 3%',self.say('响应诊断'))
        self.assertIn('上午或下午',self.say('明天3点提醒我开会'))
        self.assertIn('一次说一项',self.say('打开那个'))
        self.chat.assert_not_called()
        self.assertEqual(self.talk.reply('再见',1),dict(text='好的。',end=True))
        self.assertEqual(self.talk.reply('你好',7),dict(text='已停止。',end=True))

    def test_long_answers_are_spoken_in_parts(self):
        self.chat.side_effect=lambda data:iter([dict(text='第一句话。'),dict(text='字'*80),dict(text='最后。')])
        parts=[]
        rest=self.talk.reply('讲个故事',1,parts.append)['text']
        self.assertEqual(''.join(parts)+rest,'第一句话。'+'字'*80+'最后。')
        self.assertGreater(len(parts),1)
        self.assertEqual(self.talk.history[0]['content'],'讲个故事')
        self.chat.side_effect=lambda data:iter([])
        self.assertIn('没有得到回答',self.say('讲个故事'))
        def stopped(data):
            yield dict(text='a')
            self.talk.cancel(2)
            yield dict(text='b')
        self.chat.side_effect=stopped
        self.assertEqual(self.talk.reply('讲个故事',1),dict(text='已停止。',end=True))


class OldRuntime(unittest.TestCase):
    """A runtime without tool calls answers with one fixed JSON shape."""
    def propose(self,text,answer):
        reply=io.BytesIO(json.dumps(dict(message=dict(content=json.dumps(answer) if isinstance(answer,dict) else answer))).encode())
        with patch.object(planner,'native_calls',side_effect=ValueError),patch.object(ai,'start'),patch.object(ai,'infer',return_value=reply) as self.infer, \
             patch.object(ai,'status',return_value='missing'):
            return planner.propose(text,{'launch','reminder','performance'})

    def test_one_action_is_still_proposed(self):
        self.assertEqual(self.propose('我想用一下计算器',dict(tool='launch',argument='计算器',minutes=0,when=''))['query'],'计算器')
        body=self.infer.call_args.args[0]
        self.assertEqual((body['model'],body['options']['temperature']),(ai.MODEL,0))

    def test_what_the_user_did_not_say_is_refused(self):
        self.assertEqual(self.propose('我想用一下计算器',dict(tool='launch',argument='微信',minutes=0,when='')),dict(tool='incomplete'))
        self.infer.assert_called_once()
        self.assertEqual(self.propose('检查内存，然后打开计算器',{}),dict(tool='incomplete'))
        self.infer.assert_not_called()
        for broken in ('{broken',dict(tool='erase'),dict(tool='none',argument='',minutes=0,when='')):
            self.assertIsNone(self.propose('我想用一下计算器',broken))


class Calculation(unittest.TestCase):
    def solve(self,text):
        return (reasoning.solve(text) or (None,None))[1]

    def test_results_are_exact(self):
        for text,answer in (('计算 1/3+1/6','1/3+1/6 = 1/2 ≈ 0.5'),('2^10等于多少','2^10 = 1024'),('算一下 -(3-5)*4','-(3-5)*4 = 8'),
                            ('化简 (x+1)^2','x^2 + 2*x + 1'),('解方程 x^2-5x+6=0','x = 2 或 x = 3'),('解方程 x^2+1=0','没有实数解'),
                            ('解方程 2x=x+x','等式对所有实数 x 成立'),('比较 3/4 和 5/7','3/4 > 5/7'),('0.3和3/10哪个大','0.3 = 3/10')):
            with self.subTest(text=text):
                self.assertIn(answer,self.solve(text))

    def test_plain_numbers_do_not_wait_for_the_algebra_library(self):
        # Loading it takes about 2.6 s after every start of the app.
        code="import sys,reasoning;print(reasoning.solve('计算 (1/3+1/6)^2*-4')[1],'sympy' in sys.modules)"
        child=subprocess.run([sys.executable,'-B','-X','utf8','-c',code],cwd=Path(__file__).parent,capture_output=True,encoding='utf8',timeout=30)
        self.assertEqual(child.stdout.strip(),'(1/3+1/6)^2*-4 = -1 False',child.stderr[-300:])

    def test_what_cannot_be_proved_is_refused_or_left_to_the_model(self):
        for text in ('计算 1/0','计算 2^13','解方程 x^3=8','计算 1/x','计算 12345678901234*2','计算 7//2','计算 (x+1)^5','计算 '+'+'.join('9'*60),
                     '计算 999^12*999^12*999^12*999^12*999^12*999^12*999^12*999^12*999^12','比较 1/0 和 2'):
            with self.subTest(text=text),self.assertRaises(ValueError):
                self.solve(text)
        for text in ('2026-12-29','计算一下我的开销','计算 2+','2=2','今天是 5','计算 3+x=5=x'):
            with self.subTest(text=text):
                self.assertIsNone(self.solve(text))

    def test_a_schedule_is_the_shortest_one(self):
        text=self.solve('2名工人排班求最短工期：A 需要 3 小时，B 需要 2 小时，C 需要 4 小时，等待 A 完成。')
        self.assertIn('最短工期为 7 小时',text)
        self.assertIn('最短工期为 5 小时',self.solve('两名工人的工期：A:3小时，B:2小时，C:5小时'))
        self.assertIn('最短工期为 7 小时',self.solve('请帮我算两名工人的排程。A 需要 3 小时；B 需要 2 小时；C 需要 4 小时，必须等 A 和 B 都完成后才能开始。最快多久做完？请说明安排。'))
        for wrong,reason in (('1名工人排程：A 需要 2 小时，等待 B 完成。B 需要 1 小时，等待 A 完成。','循环'),('1名工人排程：A 需要 2 小时，等待 Z 完成。B 需要 1 小时','未定义')):
            with self.assertRaisesRegex(ValueError,reason):
                self.solve(wrong)
        for unclear in ('工期多长','两名工人排程：A 需要 2 小时','两名工人排程：A 需要 2 小时，B 需要 3 小时，中间休息','两名工人排程：A 需要 2 小时，A 需要 3 小时',
                        '两名工人排程：A 需要 2 小时，很急，B 需要 0 小时','两名工人排程：A 需要 2 小时 不着急，B 需要 3 小时'):
            self.assertIsNone(self.solve(unclear),unclear)

    def test_a_condition_that_was_not_understood_is_never_left_out(self):
        # The answer says that durations and order were checked, so every condition has to be counted.
        jobs='A 需要 3 小时，B 需要 2 小时，C 需要 4 小时'
        for text in (f'两名工人排程：{jobs}，C 在 A 之后',f'两名工人排程：{jobs}。B 完成后才能做 C',f'两名工人排程，C 必须等 A 完成。{jobs}',
                     f'两名工人排程：{jobs}，打扫需要 1 小时',f'两名工人排程：{jobs}，一名工人下午才来',f'两名工人排程：{jobs}，A 只能由第一名工人做',
                     '两名工人排程：任务A 需要 3 小时，B 需要 2 小时，C 需要 4 小时','两名工人排程：A 需要 1.5 小时，B 需要 2 小时，C 需要 3 小时',
                     f'两名工人每天工作 8 小时，排程：{jobs}',f'12名工人排程：{jobs}',f'十二名工人排程：{jobs}'):
            with self.subTest(text=text):
                self.assertIsNone(self.solve(text))

    def test_the_latest_start(self):
        for text,answer in (('下午三点截止，需要45分钟，最晚几点开始','最迟 14:15 开始'),('凌晨一点截止，需要两小时，最晚几点出发','最迟 前一天 23:00 出发'),
                            ('due at 5pm, takes 30 minutes, when should I start','最迟 16:30'),('上午12点截止，需要10分钟，最晚几点开始','前一天 23:50')):
            with self.subTest(text=text):
                self.assertIn(answer,self.solve(text))
        for unclear in ('三点截止，需要45分钟，最晚几点开始','下午三点截止，大约45分钟，最晚几点开始','下午三点或四点截止，需要45分钟，最晚几点开始',
                        '下午三点截止，最晚几点开始','25:00截止，需要45分钟，最晚几点开始',
                        '先写报告需要45分钟，然后坐车，下午三点截止，最晚几点开始','下午三点截止，写报告需要45分钟，还要坐车，最晚几点开始'):
            self.assertIsNone(self.solve(unclear),unclear)

    def test_stages_are_counted_back(self):
        text=self.solve('按顺序：洗澡20分钟，吃早餐15分钟，开车40分钟，必须在09:00前到达，最晚几点开始')
        self.assertIn('最迟 07:45',text)
        self.assertIsNone(self.solve('按顺序：洗澡20分钟，或者吃早餐15分钟，必须在09:00前到达，最晚几点开始'))
        self.assertIsNone(self.solve('按顺序：洗澡很久，吃早餐15分钟，必须在09:00前到达，最晚几点开始'))


class Files(unittest.TestCase):
    def raw(self,files):
        data=io.BytesIO()
        with zipfile.ZipFile(data,'w',zipfile.ZIP_DEFLATED) as z:
            for name,text in files.items():
                z.writestr(name,text)
        return data.getvalue()

    WORD='<w:document xmlns:w="w"><w:p><w:r><w:t>第一段</w:t></w:r></w:p><w:p><w:r><w:t>第二段</w:t></w:r></w:p></w:document>'

    def slide(self,text):
        return f'<p:sld xmlns:p="p" xmlns:a="a"><a:p><a:r><a:t>{text}</a:t></a:r></a:p></p:sld>'

    def test_office_files_keep_their_order_and_notes(self):
        self.assertEqual(knowledge.extract(self.raw({'word/document.xml':self.WORD}),'.docx'),[('正文 · 段 1','第一段 第二段')])
        rel='xmlns="r"'
        deck={'ppt/slides/slide1.xml':self.slide('一'),'ppt/slides/slide2.xml':self.slide('二'),'ppt/slides/slide3.xml':self.slide(''),
              'ppt/presentation.xml':'<p:p xmlns:p="p" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><p:sldId r:id="b"/><p:sldId r:id="a"/><p:sldId r:id="c"/></p:p>',
              'ppt/_rels/presentation.xml.rels':f'<R {rel}><r Id="a" Target="slides/slide1.xml"/><r Id="b" Target="slides/slide2.xml"/><r Id="c" Target="slides/slide3.xml"/></R>',
              'ppt/slides/_rels/slide2.xml.rels':f'<R {rel}><r Target="../notesSlides/notesSlide9.xml"/></R>','ppt/notesSlides/notesSlide9.xml':self.slide('备注内容')}
        self.assertEqual([c for _,c in knowledge.extract(self.raw(deck),'.pptx')],['二 | 备注 备注内容','一','〔无可提取文字，图像未解读〕'])
        deck['ppt/_rels/presentation.xml.rels']=f'<R {rel}><r Id="a" Target="slides/slide1.xml"/></R>'
        with self.assertRaisesRegex(ValueError,'页序'):
            knowledge.extract(self.raw(deck),'.pptx')

    def test_notes_from_outside_the_file_are_ignored(self):
        deck={'ppt/slides/slide1.xml':self.slide('一'),'ppt/notesSlides/notesSlide1.xml':self.slide('备注')}
        for target,mode in (('../notesSlides/notesSlide1.xml','External'),('../../secret.xml','Internal'),('https://example.com/notesSlide1.xml','External')):
            deck['ppt/slides/_rels/slide1.xml.rels']=f'<R xmlns="r"><r Target="{target}" TargetMode="{mode}"/></R>'
            self.assertEqual([c for _,c in knowledge.extract(self.raw(deck),'.pptx')],['一'])

    def test_a_short_rest_stays_with_the_piece_before(self):
        for size,pieces in ((440,[440]),(441,[440,61]),(820,[440,440]),(821,[440,440,61])):
            self.assertEqual([len(c) for _,c in knowledge.extract(('字'*size).encode(),'.txt')],pieces)

    def test_dangerous_or_huge_files_are_not_read(self):
        whole={'word/document.xml':self.WORD}
        for files,reason in (({**whole,'word/vbaProject.bin':'x'},'宏'),({**whole,'../x':'x'},'路径'),({'word/document.xml':'<!DOCTYPE a>'+self.WORD},'实体'),
                             ({'word/document.xml':self.WORD.replace('第一段',' '*20000001+'第一段')},'解压后过大'),({'other.xml':'x'},'读取失败'),
                             ({**whole,**{str(i):'' for i in range(3000)}},'归档过大')):
            with self.subTest(reason=reason),self.assertRaisesRegex(ValueError,reason):
                knowledge.extract(self.raw(files),'.docx')
        for raw,ext,reason in ((b'','.txt','非空'),(b'x'*5242881,'.txt','5 MB'),(b'\xff\xfe\x00','.txt','UTF-8'),(b'   ','.txt','没有可提取'),(b'x','.exe','格式不支持'),
                               (b'x','.docx','读取失败'),('字'.encode()*350001,'.txt','35 万字')):
            with self.subTest(reason=reason),self.assertRaisesRegex(ValueError,reason):
                knowledge.extract(raw,ext)

    def pdf(self,text):
        stream=f'BT /F1 24 Tf 20 100 Td ({text}) Tj ET'.encode()
        parts=[b'<</Type/Catalog/Pages 2 0 R>>',b'<</Type/Pages/Kids[3 0 R]/Count 1>>',b'<</Type/Page/Parent 2 0 R/MediaBox[0 0 300 200]/Contents 4 0 R/Resources<</Font<</F1 5 0 R>>>>>>',
               b'<</Length %d>>stream\n%s\nendstream'%(len(stream),stream),b'<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>']
        out=b'%PDF-1.4\n'
        places=[]
        for i,part in enumerate(parts,1):
            places.append(len(out))
            out+=b'%d 0 obj\n%s\nendobj\n'%(i,part)
        table=len(out)
        return out+b'xref\n0 6\n0000000000 65535 f \n'+b''.join(b'%010d 00000 n \n'%p for p in places)+b'trailer<</Size 6/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF'%table

    def test_a_pdf_is_read_in_its_own_process(self):
        self.assertEqual(knowledge.extract(self.pdf('Hello rubric 40 points'),'.pdf'),[['第 1 页 · 段 1','Hello rubric 40 points']])
        for raw in (b'%PDF-broken',self.pdf('')):
            with self.assertRaisesRegex(ValueError,'PDF'):
                knowledge.extract(raw,'.pdf')
        with patch.object(knowledge.subprocess,'run',side_effect=knowledge.subprocess.TimeoutExpired('pdf',25)),self.assertRaisesRegex(ValueError,'超时'):
            knowledge.extract(b'%PDF-','.pdf')


class Library(Fixture):
    def test_only_named_files_and_known_orders_change_the_library(self):
        raw=base64.b64encode('评分表 演示 40 分'.encode()).decode()
        do=lambda **data:knowledge.manage(server.connect,data)
        for name in (' ','x'*217+'.txt'):
            with self.assertRaisesRegex(ValueError,'文件名'):
                do(op='add',name=name,data=raw)
        with self.assertRaisesRegex(ValueError,'未知知识库操作'):
            do(op='replace',id=1)
        self.assertEqual(do(),[])
        kept=do(op='add',name='C:/somewhere/rubric.txt',data=raw)[0]
        self.assertEqual((kept['title'],kept['pieces']),('rubric.txt',1))
        with self.assertRaisesRegex(ValueError,'已在知识库'):
            do(op='add',name='other.txt',data=raw)
        self.assertEqual([r['title'] for r in knowledge.retrieve(server.connect,'演示几分')],['rubric.txt'])
        self.assertEqual(knowledge.retrieve(server.connect,'？！'),[])
        self.assertEqual(do(op='delete',id=kept['id']),[])
        self.assertEqual(knowledge.retrieve(server.connect,'演示几分'),[])


if __name__=='__main__':
    unittest.main()
