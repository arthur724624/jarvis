"""Spoken reminders in Chinese, English and Malay: when, what, and how often."""
from contextlib import closing
from datetime import datetime,timedelta,timezone
from unittest.mock import Mock,patch
import random
import unittest

import dialogue
import dispatch
import personal
import planner
import server
from test_round2 import Fixture

# Monday
NOW=datetime(2026,12,28,20,tzinfo=timezone(timedelta(hours=8)))


def at(text):
    return int(datetime.strptime(text,'%Y-%m-%d %H:%M').replace(tzinfo=NOW.tzinfo).timestamp())


def call(title,**time):
    return [dict(function=dict(name='set_reminder',arguments=dict(title=title,**time)))]


class Times(unittest.TestCase):
    def test_common_times_give_a_preview(self):
        for text,due,title in [
                ('明天下午3点提醒我付款','2026-12-29 15:00','付款'),
                ('周五下午三点提醒我开会','2027-01-01 15:00','开会'),
                # This Monday morning has passed.
                ('周一上午9点提醒我交周报','2027-01-04 09:00','交周报'),
                ('星期三晚上8点提醒我看球','2026-12-30 20:00','看球'),
                ('30号上午10点提醒我看牙','2026-12-30 10:00','看牙'),
                # Midnight ends the named evening.
                ('今晚12点提醒我锁门','2026-12-29 00:00','锁门'),('remind me at 12 tonight to lock the door','2026-12-29 00:00','lock the door'),
                ('remind me tonight at 12:30 to lock the door','2026-12-29 00:30','lock the door'),
                ('ingatkan saya pukul 12 malam ini untuk kunci pintu','2026-12-29 00:00','kunci pintu'),
                ('3号下午2点提醒我交作业','2027-01-03 14:00','交作业'),
                ('明早8点提醒我带伞','2026-12-29 08:00','带伞'),
                ('明晚8点半提醒我锁门','2026-12-29 20:30','锁门'),
                ('明天傍晚6点提醒我接孩子','2026-12-29 18:00','接孩子'),
                ('明天下午三点钟提醒我交表','2026-12-29 15:00','交表'),
                ('提醒我明天下午3点付款','2026-12-29 15:00','付款'),
                ('提醒我付款，明天下午3点','2026-12-29 15:00','付款'),
                ('提醒我半小时后关火','2026-12-28 20:30','关火'),
                ('不能迟到，明天早上7点提醒我起床','2026-12-29 07:00','起床'),
                ('麻烦你周六中午12点提醒我吃药','2027-01-02 12:00','吃药'),
                ('可以明天下午3点提醒我付款吗','2026-12-29 15:00','付款'),
                ('10分钟后叫我不要再看手机','2026-12-28 20:10','不要再看手机'),
                ('明天3pm提醒我取快递','2026-12-29 15:00','取快递'),
                ('一个小时后提醒我关火','2026-12-28 21:00','关火'),
                ('一个半小时后提醒我关火','2026-12-28 21:30','关火'),
                ('提醒我过37分钟去 lab。','2026-12-28 20:37','去 lab'),
                ('2027-1-5 15:00提醒我交表','2027-01-05 15:00','交表'),
                ('提醒我 in 5 minutes 喝水','2026-12-28 20:05','喝水'),
                ('10分钟后 remind me to rest','2026-12-28 20:10','rest'),
                ('remind me in 20 minutes to buy milk','2026-12-28 20:20','buy milk'),
                ('remind me in thirty minutes to check the oven','2026-12-28 20:30','check the oven'),
                ('remind me in half an hour to check the oven','2026-12-28 20:30','check the oven'),
                ('remind me tomorrow at 3pm to submit the report','2026-12-29 15:00','submit the report'),
                ('remind me to submit the report tomorrow at 3pm','2026-12-29 15:00','submit the report'),
                ('Remind me at 9 pm to call mum.','2026-12-28 21:00','call mum'),
                ('remind me to call mum at 7:30 am','2026-12-29 07:30','call mum'),
                ('remind me on Friday at 9am to pay rent','2027-01-01 09:00','pay rent'),
                ('remind me next Friday at 9am to pay rent','2027-01-08 09:00','pay rent'),
                ('remind me tomorrow morning at 8 to bring my ID','2026-12-29 08:00','bring my ID'),
                ('remind me tonight at 9 to lock the door','2026-12-28 21:00','lock the door'),
                ('tomorrow at noon remind me to eat','2026-12-29 12:00','eat'),
                ('remind me at 15:30 tomorrow to leave','2026-12-29 15:30','leave'),
                ('Remind me not to skip lunch tomorrow at 1pm','2026-12-29 13:00','not to skip lunch'),
                ('Can you remind me to cancel my gym membership tomorrow at 5pm?','2026-12-29 17:00','cancel my gym membership'),
                ('remind me to call mum at 9pm please','2026-12-28 21:00','call mum'),
                ('ingatkan saya dalam 30 minit untuk bayar bil','2026-12-28 20:30','bayar bil'),
                ('ingatkan saya esok pukul 3 petang untuk hantar laporan','2026-12-29 15:00','hantar laporan'),
                ('ingatkan saya bayar bil esok pukul 8 pagi','2026-12-29 08:00','bayar bil'),
                ('ingatkan saya untuk bayar bil esok jam 8.30 malam','2026-12-29 20:30','bayar bil'),
                ('malam ini pukul 9 ingatkan saya kunci pintu','2026-12-28 21:00','kunci pintu'),
                ('hari Jumaat pukul 10 pagi ingatkan saya pergi klinik','2027-01-01 10:00','pergi klinik'),
                ('ingatkan saya esok pukul 12 tengah hari untuk makan','2026-12-29 12:00','makan')]:
            with self.subTest(text=text):
                preview=planner.contract(text,NOW).get('preview') or {}
                self.assertEqual((preview.get('due'),preview.get('title')),(at(due),title))

    def test_next_week_and_spoken_numbers(self):
        for text,due,title in [
                ('remind me next week Monday at 9am to see the dentist','2027-01-04 09:00','see the dentist'),
                ('remind me on Friday next week at 3pm to submit the form','2027-01-08 15:00','submit the form'),
                ('remind me to submit the form at 3pm on Friday next week','2027-01-08 15:00','submit the form'),
                ('ingatkan saya minggu depan hari Isnin pukul 9 pagi untuk mesyuarat','2027-01-04 09:00','mesyuarat'),
                ('ingatkan saya hari Jumaat minggu depan pukul 3 petang untuk hantar borang','2027-01-08 15:00','hantar borang'),
                ('remind me at five thirty pm tomorrow to leave','2026-12-29 17:30','leave'),
                ('remind me tomorrow at seven am to run','2026-12-29 07:00','run'),
                ('remind me tonight at nine forty five pm to lock the door','2026-12-28 21:45','lock the door')]:
            with self.subTest(text=text):
                preview=planner.contract(text,NOW).get('preview') or {}
                self.assertEqual((preview.get('due'),preview.get('title')),(at(due),title))
        for text in ('remind me next week at 9am to pay rent','remind me next week Monday to pay rent','remind me at five thirty to call mum'):
            with self.subTest(text=text):
                self.assertNotIn('preview',planner.contract(text,NOW))

    def test_unclear_time_is_asked_for(self):
        # The words are kept as the title and the form opens without a time.
        for text,title in [
                ('明天提醒我付房租','付房租'),('明天九点或十点提醒我复习','复习'),('晚点提醒我给花浇水','给花浇水'),
                ('明天下午3点左右提醒我喝水','喝水'),('下课后提醒我付款','付款'),
                # A range, a meeting time and a day named in another clause are not a reminder time.
                ('提醒我明天下午3点到5点看店',None),('明天提醒我下午3点开会',None),('我后天要去银行，上午9点提醒我转账','转账'),
                ('设一个半小时后提醒我关火','关火'),('1 2点提醒我开会','开会'),('提醒我下午3点和5点喝水',None),
                ('remind me at 3pm and 5pm to drink water',None),('in one hour, actually two, remind me to eat','eat'),
                ('32号下午2点提醒我交作业','交作业'),('明天25点提醒我交作业','交作业'),
                ('remind me tomorrow to pay rent','pay rent'),('remind me at 5 to call mum','call mum'),
                ('remind me tomorrow at 25:00 to leave','leave'),('remind me in 0 minutes to walk','walk'),
                # Morning or evening? And "a" is no hour.
                ('remind me at a quarter to nine to call mum',None),('at a quarter to nine, remind me to call mum','call mum'),
                ('remind me at a later time to call mum',None),('remind me at a meeting to take notes',None),('remind me at p to leave',None),
                ('ingatkan saya jam a untuk rehat',None),('ingatkan saya dalam dua suku jam untuk rehat',None),('ingatkan saya dalam dua setengah hari untuk rehat',None),
                ('ingatkan saya pukul 3 untuk rehat','rehat'),('ingatkan saya esok untuk bayar bil','bayar bil')]:
            with self.subTest(text=text):
                result=planner.contract(text,NOW)
                self.assertNotIn('preview',result)
                self.assertIsNone(result['draft']['due'])
                if title:
                    self.assertEqual(result['draft']['title'],title)

    def test_a_time_in_two_parts_is_read_whole_or_asked_for(self):
        """A leftover half of the time must never turn into another moment or into the title."""
        first=[('remind me {} to renew my pass','remind me to renew my pass {}'),('提醒我{}续证件','{}提醒我续证件','提醒我续证件，{}'),
               ('ingatkan saya {} untuk baharui pas','ingatkan saya baharui pas {}')]
        titles=('renew my pass','续证件','baharui pas')
        for group,due,phrase in [
                # A day counted from now, with its own time.
                (0,'2027-01-04 20:00','a week from today'),(0,'2027-01-04 12:00','a week from today at noon'),
                (0,'2026-12-31 09:00','three days from now at 9am'),(0,'2026-12-30 09:00','in two days at 9am'),
                (0,'2026-12-31 15:00','at 3pm in 3 days'),(0,'2027-01-04 12:00','in a week at noon'),
                (1,'2026-12-31 14:00','三天后的下午两点'),(1,'2026-12-31 14:00','三天后下午两点'),(1,'2027-01-11 20:00','两周后'),
                (1,'2027-01-11 09:00','两个星期后上午9点'),
                (2,'2026-12-31 10:00','tiga hari lagi pukul 10 pagi'),(2,'2026-12-31 10:00','dalam tiga hari pukul 10 pagi'),
                # Clock words.
                (0,'2026-12-28 21:30','at half past 9 tonight'),(0,'2026-12-28 21:15','at quarter past 9 tonight'),
                (0,'2026-12-28 20:45','at a quarter to 9 tonight'),(0,'2026-12-28 20:50','at 10 to 9 tonight'),
                # Two times, a limit, an exception or a moment relative to something else.
                *((0,None,p) for p in ('an hour before noon','half an hour before 9pm','ten minutes after 9pm','an hour after lunch',
                    'a day after tomorrow','a week after next Monday','two days before Friday','every second Monday at 9am',
                    'the Monday after next at 9am','a week on Monday at 9am','Monday week at 9am','twice a day','daily at 8am except Sunday',
                    'every day at 8am for a week','every Monday and Friday at 9am','every Monday at 9am and 5pm','at 9am and again at 5pm',
                    'at 9pm or 10pm','around 9pm','at 9pm Singapore time','31/12 at 9pm','next week at 9am','at 9am on Monday and Tuesday')),
                *((1,None,p) for p in ('每天早上8点除了周日','每天上午9点连续一周','明天上午9点再过一小时','明天9点差5分','晚上9点差一刻',
                    '两三天后','七八分钟后','明天下午3点到5点','每周一和周三上午9点','下周 上午9点','下个月 3号下午2点')),
                *((2,None,p) for p in ('sejam sebelum tengah hari','sehari selepas esok','minggu depan pukul 9 pagi',
                    'setiap Isnin dan Rabu pukul 9 pagi','pukul 9 malam atau 10 malam','pukul 9 pagi dan pukul 5 petang'))]:
            for form in first[group]:
                text=form.format(phrase)
                with self.subTest(text=text):
                    preview=planner.contract(text,NOW).get('preview')
                    if preview:
                        self.assertEqual((preview['due'],preview['title'],preview.get('repeat')),(due and at(due),titles[group],None))
                    else:
                        self.assertIsNone(due)

    def test_the_time_may_stand_before_or_after_the_request(self):
        """The same words give the same time wherever they stand."""
        def check(title,forms,times):
            for time,due in times.items():
                for form in forms:
                    text=form.format(time,time[0].upper()+time[1:])
                    with self.subTest(text=text):
                        shown=planner.contract(text,NOW).get('preview') or {}
                        self.assertEqual((shown.get('due'),shown.get('title')),(at(due),title))
        check('call mum',('remind me {0} to call mum','remind me to call mum {0}','{1}, remind me to call mum','{1} remind me to call mum',
                          'hey, {0} can you remind me to call mum','please set a reminder {0} to call mum'),
              {'in one and a half hours':'2026-12-28 21:30','in two and a half hours':'2026-12-28 22:30','in one and a quarter hours':'2026-12-28 21:15',
               'in an hour and a half':'2026-12-28 21:30','in three hours and a quarter':'2026-12-28 23:15','in three quarters of an hour':'2026-12-28 20:45',
               'in a quarter of an hour':'2026-12-28 20:15','in two hours and 20 minutes':'2026-12-28 22:20','in 1 hour 30 minutes':'2026-12-28 21:30',
               'tonight at a quarter to nine':'2026-12-28 20:45','at a quarter to nine tonight':'2026-12-28 20:45','at ten to ten tonight':'2026-12-28 21:50',
               'at half past nine tonight':'2026-12-28 21:30','tomorrow at half past eight in the morning':'2026-12-29 08:30','at nine thirty pm':'2026-12-28 21:30',
               'in two days at 9am':'2026-12-30 09:00','on Friday at 3pm':'2027-01-01 15:00','on the 30th at 9am':'2026-12-30 09:00',
               'on January 5th at 10am':'2027-01-05 10:00','on 5 January at 10am':'2027-01-05 10:00','on the 5th of January at 10am':'2027-01-05 10:00'})
        check('hantar laporan',('ingatkan saya {0} untuk hantar laporan','ingatkan saya untuk hantar laporan {0}','{1}, ingatkan saya untuk hantar laporan',
                                'tolong {0} ingatkan saya hantar laporan'),
              {'dalam sejam suku':'2026-12-28 21:15','dalam dua jam dan suku':'2026-12-28 22:15','dalam dua jam setengah':'2026-12-28 22:30','setengah jam lagi':'2026-12-28 20:30',
               'dalam satu setengah jam':'2026-12-28 21:30','dalam satu dan setengah jam':'2026-12-28 21:30','dua setengah jam lagi':'2026-12-28 22:30','dalam tiga suku jam':'2026-12-28 20:45',
               'dalam dua puluh lima minit':'2026-12-28 20:25','tiga hari lagi pukul 10 pagi':'2026-12-31 10:00','malam ini jam 9.30':'2026-12-28 21:30',
               'pada 5 Januari pukul 10 pagi':'2027-01-05 10:00'})
        check('交报告',('{0}提醒我交报告','{0}，提醒我交报告','请在{0}提醒我交报告','提醒我{0}交报告'),
              {'一个半小时后':'2026-12-28 21:30','两个半小时后':'2026-12-28 22:30','三刻钟后':'2026-12-28 20:45','今晚九点三刻':'2026-12-28 21:45','三天后的下午两点':'2026-12-31 14:00'})

    def test_any_order_of_the_words_gets_an_answer(self):
        """No sentence may raise. A time that is shown lies ahead and has a title."""
        rnd=random.Random(2026)
        latin=('a an the one two ten half quarter quarters to past and of at in on hour hours minutes days am pm p 9 10:30 25:00 0 30th January '
               'Friday tomorrow tonight every noon midnight later now jam pukul setengah suku dan lagi esok hari setiap call mum').split()
        chinese='今天 明天 今晚 每天 每周 周五 早上 晚上 半 一 两 九点 3点 25点 30分 一刻 小时 分钟 天 个 后 内 到 和 或 号 月 点 每 吃药'.split()
        shown=0
        for words,calls,gap in ((latin,('remind me','ingatkan saya','set an alarm','set a timer'),' '),(chinese,('提醒我','设个闹钟','叫我'),'')):
            for _ in range(900):
                parts=rnd.choices(words,k=rnd.randint(1,7))
                parts.insert(rnd.randint(0,len(parts)),rnd.choice(calls))
                text=gap.join(parts)
                with self.subTest(text=text):
                    preview=planner.contract(text,NOW).get('preview')
                    if preview:
                        shown+=1
                        self.assertTrue(preview['title'].strip())
                        self.assertGreater(preview['due'],NOW.timestamp())
        self.assertGreater(shown,20)

    def test_a_day_and_a_clock_around_the_words(self):
        for text,due,title in [('remind me on Friday to renew my pass at 9am','2027-01-01 09:00','renew my pass'),
                               ('remind me tomorrow to call mum at 3pm','2026-12-29 15:00','call mum'),
                               ('ingatkan saya hari Jumaat untuk bayar bil pukul 9 pagi','2027-01-01 09:00','bayar bil'),
                               # Is Friday the day of the reminder or part of the task?
                               ('remind me at 9am to renew my pass on Friday',None,None),
                               ('remind me at 9pm to submit the form tomorrow',None,None),
                               ('remind me next week to renew my pass at 9am',None,None)]:
            with self.subTest(text=text):
                preview=planner.contract(text,NOW).get('preview') or {}
                self.assertEqual((preview.get('due'),preview.get('title')),(due and at(due),title))

    def test_a_task_may_end_in_a_number_or_a_direction(self):
        for text,title in [('remind me to finish chapter 3 tomorrow at 3pm','finish chapter 3'),('remind me to print Report 2 tomorrow at 3pm','print Report 2'),
                           ('提醒我把书带上，明天下午3点','把书带上'),('提醒我买早点，明天下午3点','买早点'),('提醒我明天下午3点下楼','下楼'),
                           ('remind me tomorrow at 3pm to sign up for the gym','sign up for the gym')]:
            with self.subTest(text=text):
                preview=planner.contract(text,NOW).get('preview') or {}
                self.assertEqual((preview.get('due'),preview.get('title')),(at('2026-12-29 15:00'),title))

    def test_a_task_may_begin_like_a_time(self):
        for title in ('一起吃饭','一定要交作业','三个人开会','两个会','二楼开会','四楼见','百度面试','20个人开会','二十个人开会','半价抢购','半决赛',
                      '和老师开会','到学校','前往机场','后勤开会','分发资料','点名','点外卖','年会彩排','月会','日语课','时装秀','号码牌领取',
                      '楼下取件','多带一件衣服','上下班打卡','差旅报销','除草','下午茶'):
            for time,due in (('明天下午3点','2026-12-29 15:00'),('10分钟后','2026-12-28 20:10')):
                with self.subTest(title=title,time=time):
                    preview=planner.contract('提醒我'+time+title,NOW).get('preview') or {}
                    self.assertEqual((preview.get('due'),preview.get('title')),(at(due),title))
        for text in ('提醒我明天下午3点多开会','提醒我明天下午3点的会议','提醒我明天下午3点和5点吃药','提醒我明天下午3点到5点看店',
                     '提醒我明天下午3点十五分钟的会','提醒我三天后下午开会','提醒我明天下午3点，5点再吃药'):
            with self.subTest(text=text):
                self.assertNotIn('preview',planner.contract(text,NOW))

    def test_minutes_need_two_digits_or_the_word(self):
        for clock,due in (('3点20','15:20'),('3点05','15:05'),('三点二十','15:20'),('三点零五','15:05'),('三点四十五','15:45'),('三点5分','15:05'),
                          ('三点半','15:30'),('三点一刻','15:15'),('三点十分','15:10')):
            with self.subTest(clock=clock):
                preview=planner.contract('提醒我明天下午'+clock+'开会',NOW).get('preview') or {}
                self.assertEqual((preview.get('due'),preview.get('title')),(at('2026-12-29 '+due),'开会'))

    def test_how_long_the_task_takes_is_not_a_reminder_time(self):
        for text in ('remind me to walk 30 minutes','remind me to study two hours','remind me to sleep 8 hours a day','ingatkan saya berjalan 30 minit'):
            with self.subTest(text=text):
                result=planner.contract(text,NOW)
                self.assertNotIn('preview',result)
                self.assertIsNone(result['draft']['due'])

    def test_the_day_and_the_clock_may_stand_apart(self):
        for text,due,title,repeat in [('remind me every Friday to back up my files at 5pm','2027-01-01 17:00','back up my files','weekly'),
                                      ('每周五提醒我交周报，下午3点','2027-01-01 15:00','交周报','weekly'),
                                      ('每天提醒我吃药，早上8点','2026-12-29 08:00','吃药','daily'),
                                      ('提醒我周五续证件，上午9点','2027-01-01 09:00','续证件',None),
                                      # Tonight is the reminder, tomorrow belongs to the task.
                                      ('提醒我今晚9点明天要交作业','2026-12-28 21:00','明天要交作业',None),
                                      ('提醒我明天要交作业，今晚9点','2026-12-28 21:00','明天要交作业',None)]:
            with self.subTest(text=text):
                preview=planner.contract(text,NOW).get('preview') or {}
                self.assertEqual((preview.get('due'),preview.get('title'),preview.get('repeat')),(at(due),title,repeat))

    def test_set_a_reminder_is_a_request_too(self):
        for text,due,title,repeat in [
                ('添加提醒：明天下午3点交表','2026-12-29 15:00','交表',None),('帮我设个明早7点的闹钟','2026-12-29 07:00','闹钟',None),
                ('设个闹钟，明天早上7点','2026-12-29 07:00','闹钟',None),('定个每天早上7点的闹钟','2026-12-29 07:00','闹钟','daily'),
                ('设一个明天下午三点的提醒，交表','2026-12-29 15:00','交表',None),('定个20分钟的倒计时','2026-12-28 20:20','倒计时',None),
                ('set a reminder to call mum tomorrow at 5pm','2026-12-29 17:00','call mum',None),
                ('Can you set a reminder for tomorrow at 5pm to call mum?','2026-12-29 17:00','call mum',None),
                ('create a reminder for the dentist on Friday at 9am','2027-01-01 09:00','the dentist',None),
                ('set an alarm for 7am tomorrow','2026-12-29 07:00','Alarm',None),
                ('set penggera pukul 7 pagi esok','2026-12-29 07:00','Penggera',None),
                ('set a timer for 10 minutes','2026-12-28 20:10','Timer',None),('set an alarm clock for 6:30 am every day','2026-12-29 06:30','Alarm','daily'),
                ('设个闹钟叫我明天早上7点起床','2026-12-29 07:00','起床',None),('设个提醒明天下午3点交表','2026-12-29 15:00','交表',None),
                ('set a daily alarm for 7am','2026-12-29 07:00','Alarm','daily'),('set a 20-minute timer','2026-12-28 20:20','Timer',None),
                ('start a 5 minute timer','2026-12-28 20:05','Timer',None),('帮我建立一个提醒，每天晚上9点吃药','2026-12-28 21:00','吃药','daily'),
                ('set a weekly reminder on Monday at 9am to submit my timesheet','2027-01-04 09:00','submit my timesheet','weekly'),
                ('设置一个明天早上8点的提醒，内容是带伞','2026-12-29 08:00','带伞',None),('新建提醒每周五下午5点交周报','2027-01-01 17:00','交周报','weekly'),
                ('tetapkan peringatan esok pukul 9 pagi untuk bayar bil','2026-12-29 09:00','bayar bil',None),
                ('明早7点叫醒我','2026-12-29 07:00','起床',None),('wake me up at 7am tomorrow','2026-12-29 07:00','Wake up',None),
                ('明天下午3点提醒我们开会','2026-12-29 15:00','开会',None),('remind us to leave at 9pm','2026-12-28 21:00','leave',None)]:
            with self.subTest(text=text):
                preview=planner.contract(text,NOW).get('preview') or {}
                self.assertEqual((preview.get('due'),preview.get('title'),preview.get('repeat')),(at(due),title,repeat))

    def test_the_task_may_stand_before_the_noun(self):
        for text,due,title,repeat in [
                ('设一个关窗的提醒，今晚10点','2026-12-28 22:00','关窗',None),('设一个明天下午三点关窗的提醒','2026-12-29 15:00','关窗',None),
                ('明天下午三点设一个关窗的提醒','2026-12-29 15:00','关窗',None),('设一个每天早上8点吃药的提醒','2026-12-29 08:00','吃药','daily'),
                ('设一个明天开会的提醒，下午3点','2026-12-29 15:00','开会',None),('设一个周五考试的提醒，明天9点','2026-12-29 09:00','周五考试',None),
                ('设个起床闹钟，明早7点','2026-12-29 07:00','起床',None),('添加一个吃药提醒，每天晚上9点','2026-12-28 21:00','吃药','daily'),
                ('帮我设置喝水提醒，明天上午10点','2026-12-29 10:00','喝水',None),('设一个煮蛋的倒计时，8分钟','2026-12-28 20:08','煮蛋',None),
                ('设一个煮蛋的8分钟倒计时','2026-12-28 20:08','煮蛋',None),('设一个新的提醒，明天8点开会','2026-12-29 08:00','开会',None),
                ('设一个手机闹钟，明早7点','2026-12-29 07:00','闹钟',None),
                ('订个明早7点的闹钟','2026-12-29 07:00','闹钟',None),('调个明早7点的闹钟','2026-12-29 07:00','闹钟',None),
                ('开个明早7点的闹钟','2026-12-29 07:00','闹钟',None),('定闹钟，明早7点','2026-12-29 07:00','闹钟',None),
                ('定明早7点的闹钟','2026-12-29 07:00','闹钟',None),('明天早上7点设个闹钟','2026-12-29 07:00','闹钟',None),
                ('明天早上7点，帮我定个闹钟','2026-12-29 07:00','闹钟',None),('明天设个闹钟，早上7点','2026-12-29 07:00','闹钟',None),
                ('明天设一个关窗的提醒，下午3点','2026-12-29 15:00','关窗',None),('设一个关窗的提醒，今晚10点，谢谢','2026-12-28 22:00','关窗',None),
                ('可以设一个关窗的提醒，今晚10点吗','2026-12-28 22:00','关窗',None),
               ('tomorrow at 7am set an alarm','2026-12-29 07:00','Alarm',None),
                # The task may be to change something. That changes no reminder.
                ('明天九点设一个修改简历的提醒','2026-12-29 09:00','修改简历',None),('给我设个改论文的闹钟，明早7点','2026-12-29 07:00','改论文',None),
                ('明天下午3点定一个取消订阅的提醒','2026-12-29 15:00','取消订阅',None),('新建一个调整预算的提醒，明天早上8点','2026-12-29 08:00','调整预算',None),
                ('设一个不要忘记带伞的提醒，明天早上7点','2026-12-29 07:00','不要忘记带伞',None),
                ('set a laundry timer for 40 minutes','2026-12-28 20:40','laundry',None),('set laundry timer for 40 minutes','2026-12-28 20:40','laundry',None),
                ('set a 20-minute pasta timer','2026-12-28 20:20','pasta',None),
                ('set a daily stretch reminder at 9am','2026-12-29 09:00','stretch','daily'),
                ('set a Monday meeting reminder for 9am','2027-01-04 09:00','meeting',None),
                ('add a dentist appointment reminder for Monday at 3pm','2027-01-04 15:00','dentist appointment',None),
                ('set a cancel subscription reminder for tomorrow at 9am','2026-12-29 09:00','cancel subscription',None),
                ('set a countdown timer for 10 minutes','2026-12-28 20:10','Timer',None)]:
            with self.subTest(text=text):
                preview=planner.contract(text,NOW).get('preview') or {}
                self.assertEqual((preview.get('due'),preview.get('title'),preview.get('repeat')),(at(due),title,repeat))
        for text,title,repeat in [('设一个关窗的提醒','关窗',None),('加一个每天早上背单词的提醒','背单词','daily'),('设一个修改简历的提醒','修改简历',None),
                                  # One and a half hours, or one in half an hour? The meeting is at three, the reminder is not.
                                  ('设一个半小时后关火的提醒','关火',None),('设一个明天下午3点的会议提醒','明天下午3点的会议',None),
                                  ('add a dentist reminder','dentist',None),('set a report reminder by 9am','report',None),('Set an alarm for 7','Alarm',None)]:
            with self.subTest(text=text):
                result=planner.contract(text,NOW)
                self.assertNotIn('preview',result)
                self.assertEqual((result['draft']['title'],result['draft']['due'],result['draft'].get('repeat')),(title,None,repeat))
        for text in ('设计一个背单词的提醒','给项目加一个登录的提醒','在网页上加一个保存的提醒','设一个和上次一样的提醒','不要设一个关窗的提醒','别设起床闹钟',
                     '怎么设一个关窗的提醒','设一个喝水提醒的网页','create a pomodoro timer','make an egg timer app','set my alarm','设备的提醒',
                     '我设了一个明天9点的提醒','设置了一个关窗的提醒','新增的关窗提醒不见了','设一个取消的提醒','设一个什么提醒好呢','make a note to set an alarm for 7','明天开个会的提醒',
                     '设个什么闹钟','start work reminder at 9am','设一个开会的提醒，明天下午3点，带电脑'):
            with self.subTest(text=text):
                self.assertFalse({'preview','draft'}&set(planner.contract(text,NOW)))

    def test_every_reminder_request_opens_the_form(self):
        for text,title,due in [('过几天提醒我交表','交表',None),('每天早上8点除了周日提醒我吃药','吃药',None),('元旦早上9点提醒我给妈妈打电话','给妈妈打电话',None),
                               ('设一个明天下午三点的提醒','','2026-12-29 15:00'),('设置提醒','',None),('设一个半小时的倒计时','倒计时',None),
                               ('set a reminder','',None),('提醒爸爸明天下午3点吃药','提醒爸爸明天下午3点吃药',None),('到5点提醒我','',None)]:
            with self.subTest(text=text):
                result=planner.contract(text,NOW)
                self.assertNotIn('preview',result)
                self.assertEqual((result['draft']['title'],result['draft']['due']),(title,due and at(due)))

    def test_a_question_about_reminders_opens_no_form(self):
        for text in ('我有哪些提醒','查看我的提醒','提醒功能怎么用','How do I set a reminder?','what reminders do I have','bagaimana nak set peringatan',
                     '提醒我的那个取消掉','把每天提醒我的那条删掉','明天提醒我的事改一下','增加提醒功能','创建一个提醒系统的方案','添加闹钟组件到页面','设个提醒的功能好用吗','create a reminder app for my students',
                     'add an alarm widget to the page','start an alarm company','set a daily reminder quota for each student','set up a reminder system','buat peringatan banjir untuk penduduk',
                     '不要设提醒','取消明天的提醒','别设闹钟','打开计算器，过几天提醒我交表','what time should you wake me up'):
            with self.subTest(text=text):
                result=planner.contract(text,NOW)
                self.assertFalse({'preview','draft'}&set(result))

    def test_repeats_are_read_in_three_languages(self):
        for text,due,title,repeat in [
                ('每天早上8点提醒我吃药','2026-12-29 08:00','吃药','daily'),
                ('每天晚上11点提醒我睡觉','2026-12-28 23:00','睡觉','daily'),
                ('每日中午12点提醒我吃饭','2026-12-29 12:00','吃饭','daily'),
                ('每晚10点提醒我锁门','2026-12-28 22:00','锁门','daily'),
                ('提醒我每天早上8点吃药','2026-12-29 08:00','吃药','daily'),
                ('每天提醒我早上8点吃药','2026-12-29 08:00','吃药','daily'),
                ('每周五下午3点提醒我交周报','2027-01-01 15:00','交周报','weekly'),
                # This Monday morning has passed.
                ('每个星期一上午9点提醒我开会','2027-01-04 09:00','开会','weekly'),
                ('remind me every day at 8am to take my pills','2026-12-29 08:00','take my pills','daily'),
                ('remind me to take my pills every day at 8am','2026-12-29 08:00','take my pills','daily'),
                ('Every night at 10pm remind me to lock the door','2026-12-28 22:00','lock the door','daily'),
                ('remind me every Monday at 9am to submit my timesheet','2027-01-04 09:00','submit my timesheet','weekly'),
                ('remind me on Fridays at 5pm to back up my files','2027-01-01 17:00','back up my files','weekly'),
                ('remind me every week on Monday at 9am to submit my timesheet','2027-01-04 09:00','submit my timesheet','weekly'),
                ('remind me on Monday at 9am every week to submit my timesheet','2027-01-04 09:00','submit my timesheet','weekly'),
                ('ingatkan saya setiap minggu pada hari Isnin pukul 9 pagi untuk hantar laporan','2027-01-04 09:00','hantar laporan','weekly'),
                ('ingatkan saya setiap hari pukul 8 pagi untuk makan ubat','2026-12-29 08:00','makan ubat','daily'),
                ('setiap Jumaat pukul 5 petang ingatkan saya hantar laporan','2027-01-01 17:00','hantar laporan','weekly')]:
            with self.subTest(text=text):
                preview=planner.contract(text,NOW).get('preview') or {}
                self.assertEqual((preview.get('due'),preview.get('title'),preview.get('repeat')),(at(due),title,repeat))

    def test_a_repeat_without_a_time_keeps_the_repeat(self):
        for text,title,repeat in [('每天提醒我喝水','喝水','daily'),('每周五提醒我交周报','交周报','weekly'),
                                  ('remind me every day to drink water','drink water','daily'),
                                  # Every week, but on which day?
                                  ('每周提醒我交周报','交周报','weekly'),('每周早上9点提醒我交周报','交周报','weekly'),
                                  ('remind me every week to water the plants','water the plants','weekly'),
                                  ('remind me weekly at 9am to water the plants','water the plants','weekly'),
                                  ('ingatkan saya setiap minggu untuk siram pokok','siram pokok','weekly'),
                                  ('ingatkan saya setiap hari untuk minum air','minum air','daily')]:
            with self.subTest(text=text):
                result=planner.contract(text,NOW)
                self.assertNotIn('preview',result)
                self.assertEqual({k:result['draft'].get(k) for k in ('title','due','repeat')},dict(title=title,due=None,repeat=repeat))

    def test_other_repeats_are_never_saved_as_one_reminder(self):
        for text in ('每周一三五早上8点提醒我跑步','工作日早上8点提醒我打卡','每月1号上午9点提醒我交房租','每两天提醒我浇花',
                     '每小时提醒我喝水','remind me every weekday at 8am to stretch','remind me every 2 hours to drink water',
                     'ingatkan saya setiap bulan untuk bayar bil'):
            with self.subTest(text=text):
                result=planner.contract(text,NOW)
                self.assertNotIn('preview',result)
                self.assertEqual({k:result['draft'].get(k) for k in ('due','repeat','note')},dict(due=None,repeat=None,note='repeat'))

    def test_a_plan_never_drops_a_repeat(self):
        text='每天早上8点提醒我吃药，然后打开计算器'
        calls=[*call('吃药'),dict(function=dict(name='open_app',arguments=dict(app='计算器')))]
        self.assertEqual(planner.assemble(text,{'reminder','launch'},NOW,calls,Mock()),dict(tool='incomplete'))


class Repeats(Fixture):
    """A repeating reminder stays one record that moves to its next time after each notice."""
    def setUp(self):
        super().setUp()
        self.today=NOW

    def save(self,**fields):
        server.modify(dict(op='add',items=[{**dict(kind='task',title='吃药',due=at('2026-12-28 21:00')),**fields}]))

    def task(self):
        row,=server.entries()
        return row

    def test_a_daily_reminder_notifies_and_moves_on(self):
        self.save(repeat='daily')
        self.assertEqual(server.due_now(),[])
        for day in range(3):
            self.today=NOW+timedelta(days=day,hours=1)
            self.assertEqual(server.due_now(),['吃药'])
            self.assertEqual(server.due_now(),[])
            row=self.task()
            self.assertEqual((row['due'],row['done'],row['repeat']),(at(f'2026-12-{29+day} 21:00'),0,'daily'))

    def test_missed_weeks_give_one_notice(self):
        self.save(repeat='weekly')
        self.today=NOW+timedelta(days=17)
        self.assertEqual(server.due_now(),['吃药'])
        self.assertEqual(server.due_now(),[])
        self.assertEqual(self.task()['due'],at('2027-01-18 21:00'))

    def test_a_repeat_needs_a_time_and_a_known_interval(self):
        for wrong in (dict(repeat='monthly'),dict(repeat=1),dict(repeat='daily',due=None)):
            with self.subTest(wrong=wrong),self.assertRaises(ValueError):
                self.save(**wrong)
        self.assertEqual(server.entries(),[])
        self.save(repeat='daily')
        ident=self.task()['id']
        with self.assertRaises(ValueError):
            server.modify(dict(op='edit',id=ident,title='吃药',due=None))
        server.modify(dict(op='edit',id=ident,title='吃药',due=None,repeat=''))
        self.assertEqual((self.task()['due'],self.task()['repeat']),(None,''))

    def test_changing_only_the_repeat_is_a_new_revision(self):
        self.save(repeat='daily')
        old=self.task()
        change=dict(op='edit',id=old['id'],revision=old['revision'],title=old['title'],due=old['due'])
        server.modify(dict(change,repeat='weekly'))
        self.assertEqual((self.task()['repeat'],self.task()['revision']),('weekly',old['revision']+1))
        with self.assertRaises(ValueError):
            server.modify(dict(change,repeat=''))

    def test_a_repeat_that_starts_in_the_past_begins_at_its_next_time(self):
        self.save(repeat='daily',due=at('2026-12-28 08:00'))
        self.assertEqual((self.task()['due'],server.due_now()),(at('2026-12-29 08:00'),[]))
        self.today=NOW+timedelta(hours=12)
        self.assertEqual(server.due_now(),['吃药'])

    def test_a_reminder_that_has_fired_can_be_made_daily(self):
        self.save()
        self.today=NOW+timedelta(hours=2)
        self.assertEqual((server.due_now(),server.due_now()),(['吃药'],[]))
        row=self.task()
        server.modify(dict(op='edit',id=row['id'],title='吃药',due=row['due'],repeat='daily'))
        self.assertEqual((self.task()['due'],server.due_now()),(at('2026-12-29 21:00'),[]))
        self.today=NOW+timedelta(days=1,hours=1)
        self.assertEqual(server.due_now(),['吃药'])

    def test_a_finished_task_made_daily_comes_back(self):
        self.save()
        row=self.task()
        server.modify(dict(op='toggle',id=row['id']))
        self.assertEqual(self.task()['done'],1)
        server.modify(dict(op='edit',id=row['id'],title='吃药',due=row['due'],repeat='daily'))
        self.assertEqual(self.task()['done'],0)
        self.today=NOW+timedelta(hours=1)
        self.assertEqual(server.due_now(),['吃药'])

    def test_an_older_version_does_not_silence_it(self):
        # That version knows no repeat. It notifies once and marks the entry, or lets the user tick it off.
        for mark in ('alerted','done'):
            with self.subTest(mark=mark):
                self.today=NOW
                self.save(repeat='daily')
                with closing(server.connect()) as db,db:
                    db.execute(f'UPDATE entries SET {mark}=1')
                self.today=NOW+timedelta(days=3)
                self.assertEqual((server.due_now(),server.due_now()),(['吃药'],[]))
                row=self.task()
                self.assertEqual((row['due'],row['done']),(at('2026-12-31 21:00'),0))
                server.modify(dict(op='edit',id=row['id'],title='吃药',due=row['due'],repeat=''))
                self.today=NOW+timedelta(days=3,hours=1)
                self.assertEqual((server.due_now(),server.due_now()),(['吃药'],[]))
                server.modify(dict(op='delete',id=row['id']))

    def test_a_repeating_reminder_is_never_done(self):
        self.save(repeat='daily')
        with self.assertRaises(ValueError):
            server.modify(dict(op='toggle',id=self.task()['id']))
        self.assertEqual(self.task()['done'],0)

    def test_confirmation_binds_the_repeat(self):
        preview=planner.contract('每天早上8点提醒我吃药',NOW)['preview']
        once={k:v for k,v in preview.items() if k!='repeat'}
        ticket=self.book.quote(preview,'A',preview['proof'])
        for changed in (once,dict(preview,repeat='weekly')):
            with self.assertRaises(ValueError):
                self.book.commit_quote(changed,ticket,'A',NOW)
        with self.assertRaises(ValueError):
            self.book.quote(dict(preview,repeat='hourly'),'A')
        # The sentence asked for one reminder.
        single=planner.contract('明天早上8点提醒我吃药',NOW)['preview']
        forged=dict(single,repeat='daily')
        with self.assertRaises(ValueError):
            self.book.commit_quote(forged,self.book.quote(forged,'A',single['proof']),'A',NOW)
        self.assertEqual(server.entries(),[])
        self.book.commit_quote(preview,ticket,'A',NOW)
        self.book.commit_quote(preview,ticket,'A',NOW)
        self.assertEqual((self.task()['due'],self.task()['repeat']),(at('2026-12-29 08:00'),'daily'))
        # Same words and time, but once: that is a different reminder.
        with self.assertRaises(ValueError):
            self.book.reminder(once,'a'*32)

    def test_a_moved_reminder_keeps_its_receipt(self):
        for title,state in (('吃药','reconciled'),('别的事','unknown')):
            with self.subTest(title=title):
                self.today=NOW
                key=('a' if state=='unknown' else 'b')*32
                self.book.reminder(dict(title='吃药 '+state,due=at('2026-12-28 21:00'),repeat='daily'),key)
                self.today=NOW+timedelta(hours=2)
                self.assertEqual(server.due_now(),['吃药 '+state])
                with closing(server.connect()) as db,db:
                    # The app stopped after writing and before reading back.
                    db.execute("UPDATE operations_v1 SET state='committed'")
                    if state=='unknown':
                        db.execute('UPDATE entries SET title=?',(title,))
                    dispatch.setup(db)
                    self.assertEqual([r[0] for r in db.execute('SELECT state FROM operations_v1')],[state])
                    db.execute('DELETE FROM operations_v1')
                    db.execute('DELETE FROM entries')

    def test_phone_sharing_leaves_repeating_reminders_out(self):
        self.save(repeat='daily')
        self.save(title='交表')
        rows=server.entries()
        self.assertEqual([r['title'] for r in personal.snapshot(server.connect,[r['id'] for r in rows],True)],['交表'])
        row=next(r for r in rows if r['repeat'])
        change=dict(cid='c'*32,id=row['id'],title='别的事',due=None,done=True,base=[row['title'],row['due'],False])
        with self.assertRaises(ValueError):
            personal.merge(server.connect,dict(confirmed=True,changes=[change]))
        self.assertEqual(next(r for r in server.entries() if r['repeat'])['title'],'吃药')

    def test_background_voice_says_and_saves_the_repeat(self):
        session=dialogue.Session(Mock(),server.entries,server.modify,Mock(),Mock(),deadlines=self.book)
        with patch.object(dialogue,'datetime',wraps=datetime) as clock:
            clock.now.side_effect=lambda *_:NOW.replace(tzinfo=None)
            self.assertIn('每天',session.reply('每天早上8点提醒我吃药',0)['text'])
            session.reply('确认设置',0)
        self.assertEqual((self.task()['due'],self.task()['repeat']),(at('2026-12-29 08:00'),'daily'))


class ExistingReminders(unittest.TestCase):
    """What is said about reminders that exist already is answered from the list, not with a new reminder and not by a model."""
    ASKED="""今天还有哪些提醒
提醒我的事情都有哪些
我有什么提醒
我设了几个闹钟
有没有要提醒我的事
明天的闹钟设了吗
我是不是设过明天的闹钟
我有没有让你明天提醒我交报告
昨天你有没有提醒我交报告
你刚才提醒我什么了
我什么时候叫你提醒我喝水的
我说过明天上午9点提醒我交报告吗
列出我的提醒
查看所有提醒
我的提醒
明天的闹钟列表
did you remind me to call mom
did I ask you to remind me at 9
What reminders do I have?
Do I have any alarms tomorrow?
list my reminders
查看提醒
打开我的提醒
open my reminders
show me all alarms
have you reminded me about the bill
apa peringatan saya hari ini
adakah awak ingatkan saya semalam
明天的闹钟是几点
我的闹钟几点响
下一个提醒是什么时候
明天几点提醒我开会
新增的关窗提醒在哪
What time is my alarm?
when is my next reminder""".split('\n')
    WANTED="""你会提醒我吗
能不能十分钟后提醒我
可以明天九点提醒我交报告吗
有没有可能明天九点提醒我交报告
你能每天提醒我喝水吗
明天上午9点提醒我问老师作业要交吗
明天上午9点提醒我看今天有哪些提醒
提醒我查看今天有哪些作业
提醒我明天问他有几个闹钟
设一个明天九点的提醒
can you remind me at 9 pm to call mom
will you remind me tomorrow
remind me at 9 pm to list my reminders
明天上午9点提醒我查怎么报税
remind me at 9 pm to check how the oven works
设置明天的闹钟
开启明天的闹钟
set a reminder for tomorrow at 9 am
boleh ingatkan saya esok pukul 9 pagi untuk bayar bil""".split('\n')
    CHANGED="""取消明天的提醒
取消明天的闹钟
取消喝水的提醒
停止每天的提醒
停止提醒我
别再提醒我喝水
不用提醒我了
关掉我的闹钟
把提醒都关了
把明天的提醒删掉
删除所有提醒
把我的闹钟改到八点
修改明天的提醒
推迟今天的提醒
延后我的闹钟十分钟
cancel my alarm
turn off my alarm
stop the daily reminder
Stop reminding me about the gym
don't remind me again
change my alarm to 8 am
snooze the alarm
move my reminder to tomorrow
batalkan peringatan saya
jangan ingatkan saya lagi
tukar penggera saya ke pukul 8
I set it by mistake, cancel the alarm""".split('\n')
    # These hold the same words, but are about something else.
    OTHER=[('明天上午9点提醒我取消预约','R'),('明天上午9点提醒我关掉闹钟','R'),('remind me at 9 pm to turn off the alarm','R'),('设一个明天九点的闹钟','R'),('取消订单，明天早上7点提醒我起床','B'),
           ('十分钟后提醒我开会，不对，取消','B'),('明天3点提醒我交作业，然后删除所有文件','B'),('怎么取消提醒','N'),('how do I cancel a reminder','N'),('我的闹钟关不掉怎么办','N'),
           ('先停止录音？设个闹钟，明天早上7点','R'),
           ('设一个修改简历的提醒，明天9点，在图书馆','R'),('明天上午9点提醒我查怎么报税，10点提醒我开会','RR'),
           ('明天上午9点提醒我去药店，10点提醒我修改明天的闹钟','RR')]
    EXPLAINED="""提醒功能怎么用
闹钟怎么设
提醒和待办有什么区别
how do reminders work
Can you show me how reminders work?""".split('\n')

    def test_a_question_shows_the_list(self):
        for text in self.ASKED:
            with self.subTest(text=text):
                got=planner.contract(text,NOW)
                self.assertEqual((got['code'],got.get('tasks'),got['kinds'],'draft' in got or 'preview' in got),('N',True,[],False))

    def test_a_change_of_a_reminder_never_makes_a_new_one(self):
        for text in self.CHANGED:
            with self.subTest(text=text):
                got=planner.contract(text,NOW)
                self.assertEqual((got['code'],got.get('reason'),got['kinds'],'draft' in got or 'preview' in got),('B','existing',[],False))
        for text,code in self.OTHER:
            with self.subTest(text=text):
                got=planner.contract(text,NOW)
                self.assertEqual((got['code'],got.get('reason')),(code,None))

    def test_a_request_still_makes_a_reminder(self):
        for text in self.WANTED:
            with self.subTest(text=text):
                got=planner.contract(text,NOW)
                self.assertEqual((got['code'],got.get('tasks')),('R',None))

    def test_how_reminders_work_is_a_question_for_the_model(self):
        for text in self.EXPLAINED:
            with self.subTest(text=text):
                got=planner.screen(text)
                self.assertEqual((got['code'],got.get('reference'),got.get('tasks')),('N',True,None))

    def test_an_action_in_the_same_sentence_is_not_dropped(self):
        got=planner.screen('打开记事本，然后告诉我今天有哪些提醒')
        self.assertEqual((set(got['kinds']),got.get('tasks')),({'launch','reminder'},None))


if __name__=='__main__':
    unittest.main()
