"""Background voice session. No unsupervised shell, web or desktop automation."""
from datetime import datetime
import re
import time
import threading
import planner
import secrets
import pulse


class Session:
    def __init__(self,chat,entries,modify,action,metrics,brief=None,deadlines=None):
        self.deadlines=deadlines
        self.brief=brief
        self.chat,self.entries,self.modify,self.action,self.metrics=chat,entries,modify,action,metrics
        self.lock=threading.RLock()
        self.pending=None
        self.serial=0
        self.history=[]
        self.role='jarvis'
        self.read_only=False

    def cancel(self,serial=-1,keep_history=False,role=None):
        with self.lock:
            self.serial=serial
            if self.pending and self.pending[1]=='deadline':
                self.deadlines.cancel(self.pending[2])
            self.pending=None
            if role in ('jarvis','friday') and role!=self.role:
                self.role=role
                keep_history=False
            if not keep_history:
                self.history=[]

    def current(self,serial):
        return self.serial==serial

    def reply(self,text,serial,stream=None):
        q=text.strip('，。！？.!? \n').lower()
        with self.lock:
            if not self.current(serial):
                return dict(text='已停止。',end=True)
            pending,self.pending=self.pending,None
            if pending and pending[1]=='deadline':
                if q=='确认设置' and not self.read_only:
                    try:
                        return self.deadlines.approve(pending[2])
                    except ValueError as exc:
                        return dict(text=str(exc))
                self.deadlines.cancel(pending[2])
            if self.deadlines and '安排并提醒' in re.sub(r'\s+','',q):
                if self.read_only:
                    return dict(text='当前为只读模式，请在控制台安排。')
                try:
                    proposal=self.deadlines.preview(text)
                except ValueError as exc:
                    return dict(text=str(exc))
                if proposal.get('id'):
                    self.pending=(time.monotonic()+60,'deadline',proposal['id'])
                    return dict(text=proposal['text']+' 请说确认设置。')
                return proposal
            if self.read_only and q in ('确认执行','确认设置','confirm action','confirm reminder'):
                return dict(text='只读模式，请在控制台操作。')
            if q in ('停止','取消','不用了','再见','stop','goodbye','cancel','结束对话') or re.fullmatch(r'(?:等一下|算了)[，, ]*(?:取消|不要打开|停下)',q):
                self.history.clear()
                return dict(text='好的。',end=True)
            if q in ('确认执行','确认设置','confirm action','confirm reminder'):
                if not pending or time.monotonic()>pending[0]:
                    return dict(text='没有待确认的操作。')
                _,kind,value=pending
                if kind=='deadline' or (kind=='task')!=(q in ('确认设置','confirm reminder')):
                    return dict(text='确认内容不匹配，已取消。')
                if kind=='task':
                    if value['due']<=time.time():
                        return dict(text='时间已过，请重新设置。')
                    if self.deadlines:
                        try:
                            return self.deadlines.reminder(value,secrets.token_hex(16),pending[0])
                        except (ValueError,OSError):
                            return dict(text='未能核实，请检查待办，不要重复设置。')
                    self.modify(dict(op='add',items=[value]))
                    return dict(text='已设置提醒。')
                if self.deadlines:
                    try:
                        return self.deadlines.voice_action(value,self.action,pending[0])
                    except (ValueError,OSError):
                        return dict(text='结果未核实，请在电脑上检查，不要重复执行。')
                return dict(text=self.action(value))
            if q in ('几点了','现在几点','现在几点钟','what time is it'):
                return dict(text=datetime.now().strftime('现在是 %H 点 %M 分。'))
            policy=planner.screen(q)
            if q in ('我的任务','今天的任务','任务列表','my tasks') or policy.get('tasks'):
                tasks=[(datetime.fromtimestamp(e['due']).strftime('%m月%d日 %H点%M分 ') if e['due'] else '')+e['title']
                       for e in self.entries() if e['kind']=='task' and not e['done']]
                return dict(text='。'.join(tasks[:5]) or '暂时没有待办。')
            if self.brief and q in ('下一步做什么','下一步该做什么','专注进度','当前专注',"what's next"):
                return dict(text=self.brief())
            if q in ('响应诊断','语音诊断','为什么你今天反应这么慢','你为什么这么慢','为什么反应这么慢','why are you so slow'):
                return dict(text=pulse.spoken_report(self.metrics()))
            if policy.get('reason')=='existing':
                return dict(text='已有的提醒请在电脑的任务与提醒里修改或删除，现在没有改动。')
            if policy['code'] in ('B','Q') or len(policy['kinds'])>1:
                return dict(text='没有执行。请一次说一项明确的要求。')
            if policy['code']=='P':
                m=self.metrics()
                return dict(text=f"处理器使用率 {m.get('cpu')}%，内存 {m.get('ram')}%，磁盘 {m.get('disk')}%。")
            if self.read_only and policy['code'] in ('A','R'):
                return dict(text='后台语音为只读模式，请在控制台设置或打开。')
            if policy['code']=='A':
                match=re.fullmatch(r'(?:请|帮我|请帮我|please )?(?:打开|启动|open |launch |buka )\s*(计算器|记事本|calculator|notepad|kalkulator)',q)
                if not match:
                    return dict(text='后台仅允许打开计算器或记事本，其他软件请在控制台确认。')
                name=match[1]
                self.pending=(time.monotonic()+25,'app','notepad' if name in ('记事本','notepad') else 'calculator')
                return dict(text='将打开'+name+'。请说确认执行，或取消。')
            if policy['code']=='R':
                if re.search(r'(?:今天|明天|后天|周[一二三四五六日])\s*(?:1[012]|[1-9]|[一二两三四五六七八九十]{1,2})点',q):
                    return dict(text='请说明上午或下午，再说一次时间和提醒内容。')
                when=planner.explicit_time(q,datetime.now())
                title=re.search(r'(?:提醒我|叫我|通知我|remind me in \d+ \w+ to |ingatkan saya dalam \d+ \w+ untuk )(.{1,140})$',text,re.I)
                if preview:=planner.word_reminder(text,datetime.now()):
                    when=preview['due']
                    title=(None,preview['title'])
                if not when or not title:
                    return dict(text='请重新说出明确的时间和提醒内容，例如十分钟后提醒我喝水。')
                task=dict(kind='task',due=when,title=title[1])
                day=datetime.fromtimestamp(when)
                said=day.strftime('%m月%d日 %H点%M分')
                if often:=(preview or {}).get('repeat'):
                    task['repeat']=often
                    said=('每天' if often=='daily' else '每周'+'一二三四五六日'[day.weekday()])+day.strftime(' %H点%M分，从%m月%d日起，')
                self.pending=(time.monotonic()+35,'task',task)
                return dict(text=said+'提醒你'+title[1]+'。请说确认设置，或取消。')
            history=list(self.history)
            role=self.role
        output=''
        sent=0
        for chunk in self.chat(dict(text=text,provider='local',assistant=role,history=history,voice=True,
                                    mode='deep' if planner.tier(text)=='deep' else 'fast',
                                    tools=False,share=False,team=False,review=False)):
            if not self.current(serial):
                return dict(text='已停止。',end=True)
            output+=chunk.get('text','')
            if stream and sent<360:
                part=output[sent:360]
                cut=re.search(r'(?<=[。！？!?])|(?<=\.)\s|(?<=，)(?=.{16})',part)
                if cut or len(part)>=72:
                    take=cut.end() if cut else 72
                    stream(part[:take])
                    sent+=take
        with self.lock:
            if self.current(serial):
                self.history=(history+[dict(role='user',content=text),dict(role='assistant',content=output[:600])])[-8:]
        return dict(text=output[sent:360] if output else '没有得到回答，请再说一次。')
