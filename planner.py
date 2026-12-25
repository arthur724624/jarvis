"""Local intent proposals. Execution and confirmation belong to the UI."""
from datetime import datetime, timedelta
import json
import re

import local_ai


TOOLS = {
    'reminder': r'提醒|喊我|叫我|通知我|别忘|别让|记得|闹钟|定时|倒计时|备忘|到点|提示我|remind|alarm|notify|don.t let me forget',
    'launch': r'打开|启动|调出|开一下|开个|开下|开一[个下]|运行|帮我开|拉起|想用|切到|进入|调出来|开起来|用一下|开启|开软件|开台|\b(?:open|launch|start|bring up|pull up)\b',
    'performance': r'卡顿|卡死|好卡|好慢|变慢|内存|磁盘|硬盘|性能|cpu|处理器|ram\b|系统资源|电脑.{0,8}(?:慢|卡|不流畅)|占用|空间.*够|电脑体检|系统负载|\b(?:slow|memory|disk|performance)\b',
}
SCHEMA = {
    'type': 'object',
    'properties': {
        'tool': {'type': 'string', 'enum': ['none', *TOOLS]},
        'argument': {'type': 'string'},
        'minutes': {'type': 'integer', 'minimum': 0, 'maximum': 525600},
        'when': {'type': 'string'},
    },
    'required': ['tool', 'argument', 'minutes', 'when'],
    'additionalProperties': False,
}


def candidates(text):
    if len(text)>220 or re.search(
            r'不要|不想|别(?!忘|让)|不必|不用|不准|禁止|取消|无需|避免|不能|怎么(?:设置|打开|启动)|'
            r'如何|举例|解释|翻译|代码|假如|如果|说说|教我|教程|写一个|是什么|什么意思|什么是|[<>{}\n]|https?://|'
            r'删[除掉]|清空|转账|付款|支付|下单|买入|汇款|格式化|卸载|发消息|发送邮件|'
            r'\b(?:pay|purchase|buy|transfer|delete|remove|erase|uninstall|format|send)\b|'
            r"\b(?:not|never|cancel|explain|translate|example|how to|what is|don['’]?t(?! let me forget))\b",
            text,re.I):
        return set()
    return {name for name,pattern in TOOLS.items() if re.search(pattern,text,re.I)}


def validate(intent, allowed, now):
    if not isinstance(intent,dict) or not isinstance(intent.get('tool'),str):
        return None
    tool=intent['tool']
    if tool not in allowed or tool not in TOOLS:
        return None
    if tool=='performance':
        return dict(tool=tool)
    arg=intent.get('argument')
    if not isinstance(arg,str) or not 1<=len(arg.strip())<=180 or re.search(r'[\x00-\x1f]',arg):
        return None
    arg=arg.strip()
    if tool=='launch':
        if not re.fullmatch(r'[\w .+#()（）-]{1,60}',arg) or not re.search(r'\w',arg) or re.search(
                r'\b(?:cmd|powershell|pwsh|regedit|wscript|cscript|terminal|mshta)\b|终端|命令提示符|\.(?:exe|cmd|ps1|bat|lnk)$',arg,re.I):
            return None
        return dict(tool=tool,query=arg)
    minutes=intent.get('minutes')
    when=intent.get('when')
    if type(minutes) is not int or not 0<=minutes<=525600 or not isinstance(when,str):
        return None
    if minutes and when:
        return None
    due=None
    if minutes:
        due=now+timedelta(minutes=minutes)
    elif when:
        try:
            due=datetime.strptime(when,'%Y-%m-%d %H:%M')
        except ValueError:
            return None
        if not now<due<=now+timedelta(days=366):
            return None
    return dict(tool=tool,title=arg,due=int(due.timestamp()) if due else None)


def legacy_propose(text, allowed):
    now=datetime.now()
    instructions=(
        '你是本机工具选择器。仅根据用户这一次明确的真实请求选一个工具。只输出规定的 JSON。'
        '闲聊、假设、知识问答、引用、否定、多项操作均选 none。'
        'reminder 表示提醒，argument 只写要做的事。相对时间只填 minutes 整数，例如半小时后填30，'
        '一刻钟后填15。绝对时间只填 when，格式 YYYY-MM-DD HH:MM，未指定时间就留空。'
        'launch 表示启动已安装软件，argument 只填单个软件名。'
        'performance 表示查看本机性能、资源或卡顿原因，仅为只读检查。'
        '不用的字符串填空串，整数填0。当前本地时间 '+now.strftime('%Y-%m-%d %H:%M %A'))
    examples=[
        ('帮我调出画图吧','launch','画图',0,''),
        ('我想用一下微信','launch','微信',0,''),
        ('再过一刻钟叫我收衣服','reminder','收衣服',15,''),
        ('明天早上八点记得提醒我上课','reminder','上课',0,(now+timedelta(days=1)).strftime('%Y-%m-%d 08:00')),
        ('看下硬盘快满了没','performance','',0,''),
        ('电脑内存是什么','none','',0,'')]
    messages=[dict(role='system',content=instructions)]
    for sample,tool,arg,minutes,when in examples:
        answer=dict(tool=tool,argument=arg,minutes=minutes,when=when)
        messages.extend([dict(role='user',content=sample),
                         dict(role='assistant',content=json.dumps(answer,ensure_ascii=False,separators=(',',':')))])
    messages.append(dict(role='user',content=text))
    body=dict(model=local_ai.MODEL,think=False,stream=False,keep_alive='2m',format=SCHEMA,
              options=dict(temperature=0,num_ctx=2048,num_predict=140),
              messages=messages)
    try:
        local_ai.start()
        with local_ai.endpoint('/api/chat',body,timeout=90) as res:
            proposal=json.loads(json.load(res)['message']['content'])
        return validate(proposal,allowed,now)
    except (ValueError,KeyError,TypeError,OSError):
        return None


def function(name,description,fields,required):
    return dict(type='function',function=dict(name=name,description=description,
        parameters=dict(type='object',properties=fields,required=required,additionalProperties=False)))


FUNCTIONS=[
    function('set_reminder','设置一次提醒。相对时间填 minutes，绝对时间填 when。不要同时填写。',{
        'title':dict(type='string',description='仅填写待办事项，不含时间'),
        'minutes':dict(type='integer',description='几分钟后，例如半小时填 30'),
        'when':dict(type='string',description='本地日期时间 YYYY-MM-DD HH:MM')},['title']),
    function('check_performance','读取当前电脑的处理器、内存和磁盘指标，检查卡顿和磁盘空间。',{},[]),
    function('open_app','启动一款已安装软件。多个软件分别调用。',{
        'app':dict(type='string',description='只填软件名称，保留用户原话中的名称')},['app']),
]
KINDS={'set_reminder':'reminder','open_app':'launch','check_performance':'performance'}


def native_calls(text,now):
    system=('你是本机工具调度员。需要操作时直接调用工具。逐项按用户顺序调用所有需要的工具，'
            '每个动作一次，最多五个。非操作、知识问答、否定、假设、付款、删除不要调用。'
            '禁止猜测应用名。提醒时间未知时只填标题。当前本地时间 '+now.strftime('%Y-%m-%d %H:%M')+
            '，明天是'+(now+timedelta(days=1)).strftime('%Y-%m-%d')+'。')
    body=dict(model=local_ai.MODEL,think=False,stream=False,keep_alive='2m',tools=FUNCTIONS,
              options=dict(temperature=0,num_ctx=2048,num_predict=300),
              messages=[dict(role='system',content=system),dict(role='user',content=text)])
    local_ai.start()
    with local_ai.endpoint('/api/chat',body,timeout=100) as res:
        data=json.load(res)
    if data.get('done_reason')=='length':
        raise ValueError('工具计划未完成')
    return data['message'].get('tool_calls') or []


NUM = r'(?:[0-9]{1,4}|[零〇一二两三四五六七八九十百]{1,6})'


def number(s):
    if not s:
        return 0
    s=s.translate(str.maketrans('零〇一二两三四五六七八九','001223456789'))
    for symbol,mul in [('百',100),('十',10)]:
        if symbol in s:
            a,b=s.split(symbol,1)
            return (number(a) if a else 1)*mul+number(b)
    return int(s)


def explicit_time(text,now):
    """Resolve explicit clock/duration phrases independently of model arithmetic."""
    absolute=re.search(rf'(今天|明天|后天)?\s*(早上|上午|下午|晚上|中午|凌晨)?\s*({NUM})'
                       rf'(?:点|时|[:：])\s*(半|一刻|三刻|{NUM})?',text)
    if absolute and not re.search(r'小时',absolute[0]):
        day,period,hour,minute=absolute.groups()
        h=number(hour)
        special={'半':30,'一刻':15,'三刻':45}
        m=special[minute] if minute in special else number(minute)
        if h>23 or m>59:
            return 0
        if period in ('下午','晚上','中午') and h<12:
            h+=12
        if period=='凌晨' and h==12:
            h=0
        due=now.replace(hour=h,minute=m,second=0,microsecond=0)
        due+=timedelta(days={'明天':1,'后天':2}.get(day,0))
        if due<=now and not day:
            due+=timedelta(days=1)
        return int(due.timestamp()) if due>now else 0
    duration=re.search(rf'({NUM}|半)\s*(?:个)?\s*(小时|分钟|刻钟|minutes?(?![a-z])|hours?(?![a-z]))',text,re.I)
    if duration:
        n,unit=duration.groups()
        unit=unit.lower()
        factor=60 if unit=='小时' or unit.startswith('hour') else 15 if unit=='刻钟' else 1
        minutes=(.5 if n=='半' else number(n))*factor
        if factor==60:
            extra=re.match(rf'\s*(半|{NUM}\s*分钟)',text[duration.end():])
            if extra:
                minutes+=30 if extra[1]=='半' else number(extra[1].split('分')[0].strip())
        if 0<minutes<=525600:
            return int((now+timedelta(minutes=minutes)).timestamp())
        return 0
    return None


def validated_calls(calls,allowed,now,text=''):
    if not isinstance(calls,list) or not 1<=len(calls)<=5:
        return []
    steps=[]
    for call in calls:
        if not isinstance(call,dict) or not isinstance(call.get('function'),dict):
            return []
        fn=call['function']
        name=fn.get('name')
        args=fn.get('arguments',{})
        if not isinstance(name,str) or name not in KINDS or not isinstance(args,dict):
            return []
        kind=KINDS[name]
        fields={'reminder':{'title','minutes','when'},'launch':{'app'},'performance':set()}[kind]
        if set(args)-fields:
            return []
        minutes=args.get('minutes',0)
        if isinstance(minutes,str) and re.fullmatch('[0-9]{1,6}',minutes):
            minutes=int(minutes)
        intent=dict(tool=kind,argument=args.get('title' if kind=='reminder' else 'app'),
                    minutes=minutes,when=args.get('when',''))
        if kind=='reminder' and text and sum(
                isinstance(c,dict) and isinstance(c.get('function'),dict)
                and c['function'].get('name')=='set_reminder' for c in calls)==1:
            given=explicit_time(text,now)
            if given is not None:
                intent.update(minutes=0,when='')
        else:
            given=None
        step=validate(intent,allowed,now)
        if not step:
            return []
        if given is not None:
            step['due']=given or None
        if step not in steps:
            steps.append(step)
    return steps


def ordered_requests(text):
    """Only split clauses that name independent actions. Do not launch a reminder's subject."""
    clauses=re.split(r'(?:然后|接着|顺便|同时|并且|，|,|；|;|。|\bthen\b|\band\b|(?:并|和|再)(?=过|打开|查|提醒|启动))',text,flags=re.I)
    return [(c.strip(),names) for c in clauses if (names:=candidates(c.strip()))]


def assemble(text,allowed,now,calls,retry):
    parts=ordered_requests(text)
    if 'reminder' in allowed and len(parts)==1:
        allowed={'reminder'}
    steps=validated_calls(calls,allowed,now,text)
    if calls and not steps:
        return dict(tool='incomplete')
    if len(parts)>1 and all(len(names)==1 for _,names in parts):
        wanted=[next(iter(names)) for _,names in parts]
        if len(wanted)>5:
            return dict(tool='incomplete')
        if len(set(wanted))>1 or wanted.count('reminder')>1:
            # A small model can stop after the first call. Only retry missing,
            # explicit clauses, and never discard an unknown or extra call.
            if 0<len(wanted)-len(steps)<=2 and steps and len(set(wanted))==len(wanted):
                by_kind={s['tool']:s for s in steps}
                if len(by_kind)!=len(steps) or not set(by_kind)<=set(wanted):
                    return dict(tool='incomplete')
                for (clause,names),kind in zip(parts,wanted):
                    if kind in by_kind:
                        continue
                    try:
                        more=validated_calls(retry(clause,now),names,now,clause)
                    except (ValueError,KeyError,TypeError,OSError):
                        return dict(tool='incomplete')
                    if len(more)!=1:
                        return dict(tool='incomplete')
                    by_kind[kind]=more[0]
                steps=[by_kind[k] for k in wanted]
            if [s['tool'] for s in steps]!=wanted:
                return dict(tool='incomplete')
            for (clause,_),step in zip(parts,steps):
                if step['tool']=='reminder':
                    given=explicit_time(clause,now)
                    if given is not None:
                        step['due']=given or None
    if not calls:
        return None
    if not steps:
        return dict(tool='incomplete')
    if len(steps)==1:
        return steps[0]
    return dict(tool='plan',steps=steps)


def propose(text,allowed):
    now=datetime.now()
    try:
        calls=native_calls(text,now)
    except (ValueError,KeyError,TypeError,OSError):
        # Older local runtimes can still propose a single, confirmed action.
        if len(allowed)>1 or len(ordered_requests(text))>1:
            return dict(tool='incomplete')
        fallback=legacy_propose(text,allowed)
        if fallback and fallback['tool']=='reminder':
            given=explicit_time(text,now)
            if given is not None:
                fallback['due']=given or None
        return fallback
    return assemble(text,allowed,now,calls,native_calls)
