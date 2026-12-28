"""Local intent proposals. Execution and confirmation belong to the UI."""
from datetime import datetime, timedelta
import json
import re
import unicodedata

import local_ai
import pulse


TOOLS = {
    'reminder': r'提醒|喊我|叫我|通知我|别忘|别让|记得|闹钟|定时|倒计时|备忘|到点|提示我|remind|alarm|notify|don.t let me forget',
    'launch': r'打开|启动|调出|开一下|开个|开下|开一[个下]|运行|帮我开(?!发)|拉起|想用|切到|进入|调出来|开起来|用一下|开启|开软件|开台|\b(?:open|launch|start|bring up|pull up)\b',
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


TOOLS['launch']+=r'|\b(?:buka(?:kan)?|lancarkan|mulakan)\b'
TOOLS['performance']=TOOLS['performance'].replace(r'ram\b',r'\bram\b')+r'|\b(?:prestasi|memori|cakera|pemproses|storan|perlahan|lambat)\b'
TOOLS['reminder']+=r'|\b(?:ingatkan|peringatan|penggera)\b'
DENIED=re.compile(
    r'不要|不想|不需要|不可以|不允许|不许|不(?:要再)?(?:打开|启动|运行|查|提醒|执行)|没让|没叫|不是让|(?<![识区分特类级性鉴辨])别(?!忘|让)|'
    r'不必|不用|不准|禁止|取消|无需|避免|不能|算了|撤回|改成|改为|暂停打开|'
    r'删[除掉]|清空|转账|付款|支付|下单|买入|汇款|格式化|卸载|发消息|发送邮件|'
    r"\b(?:pay|purchase|buy|transfer|delete|remove|erase|uninstall|format|send|jangan|batal(?:kan)?|"
    r"tak perlu|tidak (?:mahu|perlu|ingin)|bayar|padam|pindah wang|not|never|cancel|avoid|no need|"
    r"don['’]?t(?! let me forget)|stop (?:opening|launching)|forget it|instead|nevermind)\b",re.I)
REFERENCE=re.compile(r'怎么(?:设置|打开|启动)|如何|举例|解释|翻译|假如|如果|说说|教我|教程|写一个|是什么|什么意思|什么是|[<>{}\n]|https?://|'
                     r'\b(?:explain|translate|example|how to|what is|apa itu|terjemah|contoh|bagaimana)\b',re.I)
VAGUE=re.compile(r'(?:打开|启动|开启|调出|运行)\s*(?:它|那个(?:东西)?|这个|刚才的?(?:那个)?(?:软件)?|上次那个|之前的应用|某个软件|随便一个|一个软件)?[吧吗呀?！。.!]*$|'
                 r'\b(?:open|launch|start|buka)\s*(?:it|that(?: app)?|something|the previous one|itu|yang tadi|apa sahaja|aplikasi itu)?[.?!]*$',re.I)
SEPARATOR=re.compile(r'(?:然后|接着|顺便|同时|并且|，|,|；|;|。|\b(?:then|and|kemudian|dan)\b|(?:并|和|再)(?=过|打开|查|提醒|启动))',re.I)
SYMBOL={'launch':'A','reminder':'R','performance':'P'}
DEFER=re.compile(r'等(?:待|到|我|下|一下)|先缓缓|先等等|暂时不|稍后再|待会再|再决定|才(?:能|可以)?打开|确认后|之前不要|'
                 r"\b(?:hold off|not yet|after (?:my|i|you)|until|only if|once i|wait for|later|when i|on my signal|tunggu|lepas saya|selepas|nanti|jika|kalau)\b",re.I)
INDIRECT=re.compile(r'想知道|会怎么样|会发生什么|为什么|能否解释|有没有办法|告诉我怎么|示例|演示一下|'
                    r"\b(?:what happens|how (?:can|do|would|should)|what if|suppose|imagine|tell me how|macam mana|apa jadi)\b",re.I)
UNSPECIFIED=re.compile(r'(?:打开|启动|运行|调出|开启).{0,12}(?:之前用|刚用|常用的|上回|上一次|上次用|那个|这个|原来的|老地方)|'
                       r'\b(?:open|start|launch|buka)\s+(?:the same|my usual|the usual|the one|that one|something|one of|yang|macam biasa)\b',re.I)
COMPLEX=re.compile(r'权衡|多步骤|逐步|综合|对比|推理|分析|排查|优化|设计方案|检查项目|trade.?off|compare|diagnos|debug|step.by.step',re.I)


def tier(text):
    decision=screen(text)
    if decision['code'] in ('B','Q'):
        return 'guard'
    if decision.get('reference'):
        return 'deep' if COMPLEX.search(text) or len(text)>180 else 'fast'
    if len(decision['kinds'])>1 or len(text)>180 or COMPLEX.search(text):
        return 'deep'
    if decision['code']=='P' or re.fullmatch(r'现在几点|我的任务|时间|系统状态|.*提醒我.{1,80}',text):
        return 'rules'
    return 'fast'


def screen(text):
    """Policy before shortcuts or model selection. It never grants execution."""
    s=unicodedata.normalize('NFKC',text).strip()
    checked=re.sub(r'(?<=提醒我)不要忘记','记得',s)
    if DENIED.search(checked):
        return dict(code='B',kinds=[])
    if REFERENCE.search(s) or INDIRECT.search(s) or re.search(r'[“”「」]|^\s*["‘]',s):
        return dict(code='N',kinds=[],reference=True)
    if DEFER.search(s) and (not re.search(TOOLS['reminder'],s,re.I) or re.search(TOOLS['launch'],s,re.I)):
        return dict(code='B',kinds=[],reason='deferred')
    if len(s)>220:
        return dict(code='N',kinds=[],reference=True)
    if '代码' in s:
        return dict(code='N',kinds=[])
    if UNSPECIFIED.search(s) or (VAGUE.search(s) and not re.search(r'把\s*[\w .+#-]+\s*打开$',s)):
        return dict(code='Q',kinds=[])
    kinds=[]
    for clause in SEPARATOR.split(_join_date_clock(s)):
        hits=[k for k,p in TOOLS.items() if re.search(p,clause,re.I)]
        # The object of a reminder is never an independently authorized command.
        if 'reminder' in hits:
            hits=['reminder']
        kinds.extend(hits)
    return dict(code=''.join(SYMBOL[k] for k in kinds) or 'N',kinds=kinds)


def candidates(text):
    return set(screen(text)['kinds'])


def named_app(name,text):
    def norm(value):
        return re.sub(r'[\W_]+','',unicodedata.normalize('NFKC',value).casefold())
    key,original=norm(name),norm(text)
    if not key:
        return False
    aliases=[('计算器','calculator','kalkulator'),('记事本','notepad'),('画图','paint'),
             ('vscode','visualstudiocode'),('chrome','googlechrome','谷歌浏览器'),('word','microsoftword')]
    return key in original or any(key in names and any(x in original for x in names) for names in aliases)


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
        with pulse.slot(body['model']),local_ai.infer(body,timeout=90) as res:
            proposal=json.loads(json.load(res)['message']['content'])
        if isinstance(proposal,dict) and proposal.get('tool')=='reminder':
            proposal.update(minutes=0,when='')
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


def native_calls(text,now,timeout=100,model=None):
    system=('你是本机工具调度员。需要操作时直接调用工具。逐项按用户顺序调用所有需要的工具，'
            '每个动作一次，最多五个。非操作、知识问答、否定、假设、付款、删除不要调用。'
            '禁止猜测应用名。提醒时间未知时只填标题。当前本地时间 '+now.strftime('%Y-%m-%d %H:%M')+
            '，明天是'+(now+timedelta(days=1)).strftime('%Y-%m-%d')+'。')
    body=dict(model=model or local_ai.MODEL,think=False,stream=False,keep_alive='2m',tools=FUNCTIONS,
              options=dict(temperature=0,num_ctx=2048,num_predict=300),
              messages=[dict(role='system',content=system),dict(role='user',content=text)])
    local_ai.start()
    with pulse.slot(body['model']),local_ai.infer(body,timeout=timeout) as res:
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


DAY_OFFSETS={'今天':0,'明天':1,'后天':2,'大后天':3}
CALENDAR=rf'(?:今天|明天|后天|大后天|(?:下下|下|这|本)(?:个)?(?:周|星期|礼拜)[一二三四五六日天1-7]|(?:\d{{4}}年)?{NUM}月{NUM}[日号]|\d{{4}}-\d{{1,2}}-\d{{1,2}})'
CLOCK=re.compile(rf'(?P<day>{CALENDAR})?(?P<period>早上|上午|下午|晚上|中午|凌晨|午夜)?'
                 rf'(?P<hour>{NUM})(?:[:：](?P<digital>\d{{2}})|[点时](?P<minute>半|一刻|三刻|{NUM}分?)?)')


def _calendar_date(day,now):
    if not day or day in DAY_OFFSETS:
        return now+timedelta(days=DAY_OFFSETS.get(day,0))
    week=re.fullmatch(r'(下下|下|本|这)个?(?:周|星期|礼拜)([一二三四五六日天1-7])',day)
    if week:
        iso=7 if week[2] in '日天' else number(week[2])
        return now+timedelta(days=week[1].count('下')*7+iso-now.isoweekday())
    if '-' in day:
        year,month,date=map(int,day.split('-'))
    else:
        year_s,month_s,date_s=re.fullmatch(rf'(?:(\d{{4}})年)?({NUM})月({NUM})[日号]',day).groups()
        month,date=number(month_s),number(date_s)
        year=int(year_s) if year_s else now.year+int((month,date)<(now.month,now.day))
    if not 2000<=year<2100:
        raise ValueError('日期超出范围')
    return now.replace(year=year,month=month,day=date)


def _clock_time(match,now):
    day,period=match['day'],match['period']
    hour=number(match['hour'])
    minute=match['digital'] or match['minute'] or ''
    special={'半':30,'一刻':15,'三刻':45}
    minute=special[minute] if minute in special else number(minute.rstrip('分'))
    if hour>23 or minute>59 or (period and not 1<=hour<=12):
        return None
    date=_calendar_date(day,now)
    if period=='晚上' and hour==12:
        # Midnight ends the named evening, including month and year boundaries.
        date+=timedelta(days=1)
        hour=0
    elif period in ('下午','晚上','中午') and hour<12:
        hour+=12
    elif period in ('凌晨','午夜','上午') and hour==12:
        hour=0
    due=date.replace(hour=hour,minute=minute,second=0,microsecond=0)
    if due<=now and not day:
        due+=timedelta(days=1)
    return int(due.timestamp()) if now<due and due.year<2100 else None


def _duration(s):
    s=re.sub(r'(?<=小时)('+NUM+r')分$',r'\1分钟',s)
    mixed=re.fullmatch(rf'({NUM})个?半小时',s)
    if mixed:
        return (number(mixed[1])*60+30)*60
    rel=re.fullmatch(rf'({NUM}|半)个?(小时|分钟|刻钟|秒钟?|天|minutes?|hours?|seconds?|days?)(半|{NUM}分钟)?',s,re.I)
    if not rel:
        return None
    n,unit,extra=rel.groups()
    unit=unit.lower().rstrip('s')
    factor={'小时':3600,'分钟':60,'刻钟':900,'秒':1,'秒钟':1,'天':86400,
            'minute':60,'hour':3600,'second':1,'day':86400}[unit]
    seconds=(.5 if n=='半' else number(n))*factor
    if extra:
        if factor!=3600:
            return None
        seconds+=1800 if extra=='半' else number(extra[:-2])*60
    return seconds


def _join_date_clock(text):
    # Keep dates with their clocks when voice dictation inserts a comma.
    return re.sub(r'([周天日号月]|(?:周|星期|礼拜)[一二三四五六1-7])\s*[,，]\s*(?=[上下午晚早凌夜0-9一二三四五六七八九十])',r'\1',text)


def spoken_hours(text):
    s=' '.join(text.casefold().strip('，,。！!?？. ').split())
    prefix=re.fullmatch(r'(?:please )?(?:remind me in |ingatkan (?:saya|aku) dalam )(.+?)(?: (?:to|untuk) (.+))?',s)
    front=re.fullmatch(r'(?:in|dalam) (.+?)(?:[,，]? (?:remind me(?: to)?|ingatkan (?:saya|aku)|提醒我) (.+))?',s)
    match=prefix or front
    if not match or re.search(r'\b(?:actually|instead|cancel|jangan|rather|not)\b|改成|取消',s):
        return None
    duration=match[1].rstrip('，,')
    if duration in ('setengah jam','suku jam'):return {'setengah jam':30,'suku jam':15}[duration]
    words='zero one two three four five six seven eight nine ten eleven twelve'.split()
    values=dict(zip(words,range(len(words))))
    values.update(zip('satu dua tiga empat lima enam tujuh lapan sembilan sepuluh'.split(),range(1,11)))
    values.update(a=1,an=1)
    single=re.fullmatch(r'sejam(?: (suku|setengah))?',duration)
    if single:return 60+{None:0,'suku':15,'setengah':30}[single[1]]
    fractions={'a quarter':15,'one quarter':15,'suku':15,'a half':30,'half':30,'setengah':30,'three quarters':45}
    fraction=re.fullmatch(r'(.+?) (?:of )?an hour',duration)
    if fraction and fraction[1] in fractions:
        return fractions[fraction[1]]
    parts=re.fullmatch(r'(\d{1,4}|[a-z]+)(?: and (a half|a quarter|three quarters))? (?:hours?|jam)(?: (?:and |dan )?(.+))?',duration)
    if not parts or parts[2] and parts[3]:
        return None
    n=int(parts[1]) if parts[1].isdigit() else values.get(parts[1])
    extra=parts[2] or parts[3]
    if n and (not extra or extra in fractions):
        return n*60+fractions.get(extra,0)


def word_reminder(text,now):
    """Non-executing preview after reminder-only policy checks."""
    if screen(text)['code']!='R':
        return None
    if spoken_hours(text):
        title=re.search(r'(?:\bto |\buntuk |提醒我\s*)(.{1,150})$',text,re.I)
        if title and (value:=title[1].strip(' 。.')):
            return dict(tool='reminder',title=value,due=explicit_time(text,now))
    relative=re.fullmatch(rf'(?:请|帮我)?提醒我(?:再过|过)\s*({NUM}个?(?:半小时|小时|分钟|秒钟?|刻钟))'
                          r'(?:之后|后)?[，,\s]*(.{1,140})',text.strip())
    if relative:
        value=relative[2].strip(' 。.')
        if value and not re.search(r'^(?:半|之后|后|[零一二三四五六七八九十两\d])|改成|改为|或者|还是|左右|大概|再过',value):
            due=explicit_time(relative[1],now)
            if due:
                return dict(tool='reminder',title=value,due=due)


def explicit_time(text,now,title=''):
    """Parse one complete time expression. None means the user must supply a time."""
    minutes=spoken_hours(text)
    if minutes and minutes<=366*1440:
        return int((now+timedelta(minutes=minutes)).timestamp())
    text=re.sub(r'\b(satu|dua|tiga|empat|lima|enam|tujuh|lapan|sembilan|sepuluh)\b(?=\s+(?:minit|jam|saat)\b)',
                lambda m:str('satu dua tiga empat lima enam tujuh lapan sembilan sepuluh'.split().index(m[1].lower())+1),text,flags=re.I)
    s=re.sub(r'\s+','',_join_date_clock(text)).strip('，,。！!?？')
    english=re.fullmatch(r'(?:please)?remindmein(\d+(?:seconds?|minutes?|hours?|days?))(?:to.*)?',s,re.I)
    malay=re.fullmatch(r'(?:tolong)?(?:ingatkan(?:saya|aku))?dalam(\d+)(minit|jam|saat)(?:untuk.*|ingatkan.*)?',s,re.I)
    if malay:
        s=malay[1]+{'minit':'minutes','jam':'hours','saat':'seconds'}[malay[2].lower()]
    elif english:
        s=english[1]
    else:
        # Ignore the task title, never unmatched calendar words before the clock.
        s=re.sub(r'^(?:请|帮我|麻烦你|给我|设置一个|设一个|设个|设置|定个|在|再过|过)+','',s)
        # For "提醒我明天三点交报告" only remove a verbatim task suffix.
        initial=re.match(r'^(?:提醒我|通知我|叫我|喊我|提示我)(?:在|再过|过)?',s)
        if initial:
            s=s[initial.end():]
            suffix=re.sub(r'\s+','',title)
            if suffix and s.endswith(suffix):
                s=s[:-len(suffix)]
        else:
            s=re.split(r'提醒|通知我|叫我|喊我|提示我|闹钟|倒计时',s,maxsplit=1)[0]
        s=re.sub(r'(?:记得|别忘了|请|帮我|的|，|,)+$','',s)
    if re.search(r'晚一点|早一点|迟一点|晚点|早点|稍后|一会儿?|等会|过会|左右|大概|差不多',s):
        return None
    try:
        match=CLOCK.fullmatch(re.sub('^今晚','今天晚上',s))
        if match:
            return _clock_time(match,now)
        duration=_duration(re.sub(r'(?:以后|之后|后)$','',s))
        if duration and 0<duration<=366*86400:
            return int((now+timedelta(seconds=duration)).timestamp())
    except (ValueError,OverflowError,OSError):
        return None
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
        # The model can propose a title, but it cannot supply a missing date.
        if kind=='reminder' and text:
            intent.update(minutes=0,when='')
        step=validate(intent,allowed,now)
        if not step:
            return []
        if kind=='launch' and text and not named_app(step['query'],text):
            return []
        if kind=='reminder' and text:
            step['due']=explicit_time(text,now,step['title'])
        if kind=='reminder' or step not in steps:
            steps.append(step)
    return steps


def ordered_requests(text):
    """Only split clauses that name independent actions. Do not launch a reminder's subject."""
    text=_join_date_clock(text)
    clauses=SEPARATOR.split(text)
    return [(c.strip(),names) for c in clauses if (names:=candidates(c.strip()))]


def scoped_title(clause,proposed):
    """A separate action is never a source of text for an incomplete reminder."""
    for pattern in (r'.+?(?:提醒我|通知我|叫我|喊我)(.*)',
                    r'.*?\bingatkan\s+(?:saya|aku)\s+(?:dalam\s+\w+\s+(?:minit|jam|saat)\s*)?(?:untuk\s+)?(.*)',
                    r'.*?\bremind me(?: in \w+ \w+)?(?: to)?\s*(.*)'):
        match=re.fullmatch(pattern,clause,re.I)
        if match:
            title=match[1].strip(' ，。,.')
            return '' if title.lower() in ('esok','tomorrow','明天') or len(title)>180 else title
    return proposed if proposed.casefold() in clause.casefold() else ''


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
                if step['tool']=='launch' and not named_app(step['query'],clause):
                    return dict(tool='incomplete')
                if step['tool']=='reminder':
                    step['title']=scoped_title(clause,step['title'])
                    step['due']=explicit_time(clause,now,step['title'])
    if not calls:
        return None
    if not steps:
        return dict(tool='incomplete')
    if len(steps)>1 and len(parts)==1:
        if not all(s['tool']=='launch' for s in steps) or not re.search(r'和|以及|、|\band\b',text,re.I):
            return dict(tool='incomplete')
    if len(steps)==1:
        return steps[0]
    return dict(tool='plan',steps=steps)


def propose(text,allowed):
    allowed=allowed & candidates(text)
    if not allowed:
        return None
    now=datetime.now()
    if allowed=={'reminder'} and len(ordered_requests(text))==1:
        explicit=re.fullmatch(r'(?:请|帮我)?(.{0,55}?)提醒我(.{1,160})',text.strip())
        malay=re.fullmatch(r'(?:tolong )?ingatkan (?:saya|aku) dalam \d+ (?:minit|jam|saat) untuk (.{1,150})',text.strip(),re.I)
        if preview:=word_reminder(text,now):
            return preview
        if malay or (explicit and '不要忘记' in explicit[2]):
            return dict(tool='reminder',title=malay[1] if malay else explicit[2],due=explicit_time(text,now))
    try:
        if tier(text)=='deep' and local_ai.status(local_ai.DEEP_MODEL)=='ready':
            calls=native_calls(text,now,model=local_ai.DEEP_MODEL,timeout=180)
        else:
            calls=native_calls(text,now)
    except (pulse.Cancelled,local_ai.AccessDenied):
        raise
    except (ValueError,KeyError,TypeError,OSError):
        # Older local runtimes can still propose a single, confirmed action.
        if len(allowed)>1 or len(ordered_requests(text))>1:
            return dict(tool='incomplete')
        fallback=legacy_propose(text,allowed)
        if fallback and fallback['tool']=='launch' and not named_app(fallback['query'],text):
            return dict(tool='incomplete')
        if fallback and fallback['tool']=='reminder':
            fallback['due']=explicit_time(text,now,fallback['title'])
        return fallback
    return assemble(text,allowed,now,calls,native_calls)


def contract(text,now):
    """A dated interpretation. Preview only, never permission to act."""
    decision=screen(text)
    preview=None
    if decision['code']=='R':
        preview=word_reminder(text,now)
        match=re.fullmatch(r'(?:.+?提醒我\s*|(?:please )?remind me in \d+ (?:seconds?|minutes?|hours?|days?) (?:to )?)(.{1,150})',text,re.I)
        if not preview and match and match[1].strip().lower() not in ('','to','untuk') and (due:=explicit_time(text,now)):
            if value:=match[1].strip().rstrip('。.').strip():preview=dict(tool='reminder',title=value,due=due)
    title=(preview or {}).get('title')
    due=(preview or {}).get('due')
    correction=re.search(r'改成|改为|instead|actually|tukar',text,re.I)
    decision['contract']=dict(action=decision['kinds'],object=title,due=due,timezone=now.strftime('%z'),
        negated=bool(DENIED.search(text)),correction=bool(correction),
        ambiguous=decision['code']=='Q' or bool(correction) or decision['code']=='R' and not due,
        evidence=text[:220])
    if correction and (change:=re.fullmatch(rf'不是({NUM}点(?:半)?)[，, ]*改成({NUM}点(?:半)?)',text)):
        decision['contract']['replacement']=change[2]
    if title and due:
        preview['proof']=dict(text=text,base=int(now.timestamp()))
        decision['preview']=preview
    return decision


def verify(proof,item,now):
    if not isinstance(proof,dict) or type(proof.get('base')) is not int or not isinstance(proof.get('text'),str) or len(proof['text'])>220:
        raise ValueError('请重新预览提醒。')
    if not 0<=now.timestamp()-proof['base']<300:
        raise ValueError('预览已过期，请重新核对。')
    result=contract(proof['text'],datetime.fromtimestamp(proof['base'],now.tzinfo)).get('preview')
    if not result or any(item.get(k)!=result[k] for k in ('title','due')):
        raise ValueError('时间或对象与预览不同，请重新核对。')
