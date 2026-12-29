"""Local intent proposals. Execution and confirmation belong to the UI."""
from datetime import datetime, timedelta
from functools import cached_property
import json
import re
import unicodedata

import local_ai
import pulse


_RULES=[]


class _Rule:
    """A pattern that is compiled at its first use. All of them together would delay every start."""
    def __init__(self,*source):
        self.source=source
        _RULES.append(self)

    @cached_property
    def compiled(self):
        return re.compile(*self.source)

    def __getattr__(self,name):
        # Called only until the method is stored on the object.
        value=getattr(self.compiled,name)
        setattr(self,name,value)
        return value


def prepare():
    """Compile the rest once the page is up, so that the first request does not wait."""
    for rule in _RULES:
        rule.compiled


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
DENIED=_Rule(
    r'不要|不想|不需要|不可以|不允许|不许|不(?:要再)?(?:打开|启动|运行|查|提醒|执行)|没让|没叫|不是让|(?<![识区分特类级性鉴辨])别(?!忘|让)|'
    r'不必|不用|不准|禁止|取消|无需|避免|不能|算了|撤回|改成|改为|(?:暂停|停止)(?:打开|提醒|通知)|'
    r'删[除掉]|清空|转账|付款|支付|下单|买入|汇款|格式化|卸载|发消息|发送邮件|'
    r"\b(?:pay|purchase|buy|transfer|delete|remove|erase|uninstall|format|send|jangan|batal(?:kan)?|"
    r"tak perlu|tidak (?:mahu|perlu|ingin)|bayar|padam|pindah wang|not|never|cancel|avoid|no need|"
    r"don['’]?t(?! let me forget)|stop (?:opening|launching|reminding)|forget it|instead|nevermind)\b",re.I)
REFERENCE=_Rule(r'怎么(?:设置|打开|启动)|如何|举例|解释|翻译|假如|如果|说说|教我|教程|写一个|是什么(?!时候)|什么意思|什么是|[<>{}\n]|https?://|'
                     r'\b(?:explain|translate|example|how to|what is|apa itu|terjemah|contoh|bagaimana)\b',re.I)
VAGUE=_Rule(r'(?:打开|启动|开启|调出|运行)\s*(?:它|那个(?:东西)?|这个|刚才的?(?:那个)?(?:软件)?|上次那个|之前的应用|某个软件|随便一个|一个软件)?[吧吗呀?！。.!]*$|'
                 r'\b(?:open|launch|start|buka)\s*(?:it|that(?: app)?|something|the previous one|itu|yang tadi|apa sahaja|aplikasi itu)?[.?!]*$',re.I)
SEPARATOR=_Rule(r'(?:然后|接着|顺便|同时|并且|，|,|；|;|。|\b(?:then|and|kemudian|dan)\b|(?:并|和|再)(?=过|打开|查|提醒|启动))',re.I)
SYMBOL={'launch':'A','reminder':'R','performance':'P'}
# How often a reminder comes back, in days.
REPEATS={'daily':1,'weekly':7}


def next_due(due,repeat,now):
    """The next occurrence after now, at the same time of day on this computer's clock."""
    days=REPEATS[repeat]
    first=datetime.fromtimestamp(due)
    count=max(1,int((now-due)//(86400*days)))
    while (moment:=int((first+timedelta(days=days*count)).timestamp()))<=now:
        count+=1
    return moment


DEFER=_Rule(r'等(?:待|到|我|下|一下)|先缓缓|先等等|暂时不|稍后再|待会再|再决定|才(?:能|可以)?打开|确认后|之前不要|'
                 r"\b(?:hold off|not yet|after (?:my|i|you)|until|only if|once i|wait for|later|when i|on my signal|tunggu|lepas saya|selepas|nanti|jika|kalau)\b",re.I)
INDIRECT=_Rule(r'想知道|会怎么样|会发生什么|为什么|能否解释|有没有办法|告诉我怎么|示例|演示一下|'
                    r"\b(?:what happens|how (?:can|do|would|should)|what if|suppose|imagine|tell me how|macam mana|apa jadi)\b",re.I)
UNSPECIFIED=_Rule(r'(?:打开|启动|运行|调出|开启).{0,12}(?:之前用|刚用|常用的|上回|上一次|上次用|那个|这个|原来的|老地方)|'
                       r'\b(?:open|start|launch|buka)\s+(?:the same|my usual|the usual|the one|that one|something|one of|yang|macam biasa)\b',re.I)
COMPLEX=_Rule(r'权衡|多步骤|逐步|综合|对比|推理|分析|排查|优化|设计方案|检查项目|trade.?off|compare|diagnos|debug|step.by.step',re.I)

# The words in DENIED are also everyday vocabulary. They stop an order. They must not stop a question,
# a problem report or a writing task, which goes to the model without any tool.
_OPEN=r'打开|启动|开启|调出|运行|拉起|帮我开(?!发)|开(?:一?下|个(?!玩笑|会|头))|\b(?:open|launch|start|buka(?:kan)?|lancarkan|mulakan)(?:ing)?\b'
_REMIND=r'提醒|通知我|叫我|喊我|闹钟|\b(?:reminders?|remind(?:ing)?|notify|alarms?|ingatkan|peringatan|penggera)\b'
_LIMITED=(r'删[除掉]|清空|转账|付款|支付(?!宝)|下单|买入|汇款|卸载|发消息|发送邮件|取消|撤回|'
          r'格式化(?=.{0,8}(?:盘|卡|电脑|手机|分区|系统))|'
          r'\b(?:pay(?! attention)|purchase|buy|transfer(?! (?:learning|functions?|rates?|speeds?|students?|credits?|rna)\b)|'
          r'uninstall|cancel|send(?! me\b)|format(?=.{0,30}\b(?:disk|drive|usb|partition|card|computer|laptop|pc|phone|ssd)\b)|'
          r'(?:delete|remove|erase)(?!(?: \S+){0,3} (?:duplicates?|elements?|columns?|rows?|nodes?|characters?|words?|'
          r'sentences?|paragraphs?|lines?|spaces?|punctuation|outliers?|comments?)\b)|'
          r'bayar(?:kan)?|padam(?:kan)?|pindah(?:kan)? wang|batal(?:kan)?)\b')
_NO=(r"不要|别|不用|不必|不许|不准|不能|不可以|无需|禁止|停止|暂停|避免|"
     r"\b(?:do not|don['’]?t|not|never|stop|avoid|no need to|jangan|tak (?:perlu|payah)|tidak perlu)\b")
_CHECK=r'查|看|分析|\b(?:check|show|inspect|look|semak|periksa|tengok)\b'
_FILL=r'(?:\s|再|先|也|就|都|快|去|直接|现在|马上|立刻|立即|暂时|随便){0,4}'
# Bounded: repeated words in a long paste must not multiply the attempts.
_LINK=_FILL+r'(?:(?:把|将|给|向)[^，,。]{1,20}?)?'+_FILL
_ACT=rf'(?:(?:{_NO}){_LINK}(?:帮我|让我)?{_LINK}(?:{_OPEN}|{_REMIND}|{_LIMITED}|{_CHECK})|{_OPEN}|{_LIMITED})'
# "帮我删除…" and "can you delete…" are orders even when they are phrased as questions.
DIRECT=_Rule(r"(?:帮我|替我|给我|麻烦你?|请(?!问)|\b(?:please|kindly|(?:can|could|would|will) (?:you|we)(?: help me(?: to)?)?|go ahead and|"
                  r"(?:ask|want|need|like) you to|tolong|sila|boleh (?:awak|kau|anda))\b)"+_LINK+_ACT,re.I)
BARE=_Rule(rf"\W{{0,8}}(?:(?:那|还是|千万|今天|明天|什么[都也]|谁[都也]|ok(?:ay)?\b|no\b|just\b|now\b|and\b|actually\b){_FILL}){{0,3}}{_LINK}{_ACT}|"
                r"\W*(?:算了|取消|撤回|不用了?|不要了?|不必了?|never ?mind|forget it|cancel(?: (?:it|that))?|batal(?:kan)?|jangan|tak (?:perlu|payah))吧?\W*$|"
                # A new time without its reminder. Nothing says which one to change.
                r"\W*改[成为到]\s*(?:今|明|后天|下?周|星期|礼拜|[上下]午|早上|晚上|中午|凌晨|.{1,6}后|[\d零一二两三四五六七八九十]+\s*[点:：])|"
                r"\W*(?:change|move|make|push|reschedule)\b.{0,30}(?:\d\s*[ap]m|\d:\d\d|o['’]?clock|tomorrow|tonight)\b",re.I)
_WHAT=(r"怎么|怎样|咋|如何|为什么|为何|为啥|(?<!没)什么(?!都|也)|啥(?!都|也)|哪(?!.{0,3}[都也])|谁(?!都|也)|多少|多久|多长|几[点个次天号岁]|是否|是不是|"
       r"\b(?:how|why|what|whats|who|whom|whose|kenapa|mengapa|bagaimana|macam ?mana|siapa|di ?mana|berapa|adakah|"
       r"(?<!-)apa(?:kah)?(?! ?(?:-apa|sahaja|saja|pun)))\b")
_WH=(_WHAT+r"|\bboleh(?:kah)? (?:saya|kami|kita)\b|"
     r"^\W*(?:(?:and|but|so|or|hey|well)\s+)?(?:when|where|which|bila|is|are|am|was|were|do(?! not\b|n)|does|did|has|have|had|"
     r"should|shall|may|might|can|could|would|will|must)\b")
ASK=_Rule(_WH+r"|能否|可否|有没有|会不会|该不该|要不要|应该|还是(?!不|别|算|先)|"
               r"(?<![好行以])吗|呢|(?<!好吗)(?<!行吗)(?<!以吗)[?？]\s*$|"
               r"的?(?:区别|差别|含义|意思|方法|办法|步骤|流程|原因|原理|技巧|用法|写法|建议|好处|坏处|优缺点|利弊|后果|例子)|"
               r"\b(?:difference between|meaning of|tips (?:to|for|on)|ways to|steps to|examples? of|advice (?:on|for)|"
               r"pros and cons|maksud|perbezaan|beza)\b|"
               # Writing and explaining, at the start of the clause.
               r"^\W*(?:请|帮我|给我|麻烦你?|\b(?:please|help me|tolong|(?:can|could|would|will) you)\b|\s)*"
               r"(?:翻译|润色|改写|总结|概括|解释|说明|介绍|举例|写|续写|扩写|缩写|校对|纠正|比较|对比|推荐|列出|讲|描述|评价|告诉我|"
               r"把.{0,12}[句段篇封文话稿].{0,12}[改翻译润写]|\b(?:write|rewrite|draft|compose|explain|describe|translate|summari[sz]e|"
               r"paraphrase|rephrase|proofread|polish|correct|compare|list|tell me|suggest|recommend|define|tulis(?:kan)?|terangkan|"
               r"jelaskan|terjemah(?:kan)?|ringkaskan|senaraikan|cadangkan|bandingkan)\b)",re.I)
TROUBLE=_Rule(r"(?:不能|无法|没法|没办法)(?:正常|自动|再|继续|成功|\s)*(?:打开|启动|运行|开启)|"
                   r"\b(?:can(?:no|['’]?)t|can not|won['’]?t|will not|does(?: not|n['’]?t)|did(?: not|n['’]?t)|could(?: not|n['’]?t)|"
                   r"unable to|fail(?:s|ed)? to|refuses? to|(?:tak|tidak) (?:boleh|dapat))\s+(?:\w+\s+)?(?:open|launch|start|run|buka|mulakan)\b",re.I)
_BREAK=_Rule(r'[。!！；;\n]+|\.(?=\s|$)|(?<=[?？])|然后|接着|随后|\b(?:then|kemudian|lepas itu)\b',re.I)


NOTE=_Rule(r'\s*(?:记住|记一下|新增任务|添加任务|添加待办|remember\b|add task\b)',re.I)


def _ordered(s):
    """True if some part tells the assistant to act, or not to act."""
    head,colon,_=s.replace('：',':').partition(':')
    if colon and ASK.search(head):
        # The text after the colon is material to work on.
        s=head
    for part in _BREAK.split(s):
        asked=False
        for piece in re.split('[，,]',part):
            asked=asked or bool(ASK.search(piece))
            if DIRECT.search(piece) or not asked and BARE.match(piece):
                return True
    return False


def _conversation(s):
    """A question, a problem report, or a sentence that does not name any action."""
    return not _ordered(s) and bool(ASK.search(s) or TROUBLE.search(s) or not re.search(_OPEN+'|'+_REMIND,s,re.I))


# One explicit reminder request. The words after it are text to keep, never an order.
# "提醒我的那个" is a reminder that exists already.
CALL=_Rule(r'提醒(?:一下)?我们?(?:一下)?(?!的)|(?P<weak>通知(?:一下)?我|叫我|喊我|提示我|\bnotify me\b)|(?P<wake>叫醒我|\bwake me(?: up)?\b)|'
                r'\bremind (?:me|us)\b|\bingatkan (?:saya|aku|kami)\b',re.I)
_SETUP=_Rule(
    r"(?P<lead>.*?)(?:设(?:置|定)?(?![计备施想法立])|[加建来](?=一?个)|[定订](?=一?个|[^，,：:]{0,12}闹[钟铃])|[调开弄](?=一?个[^，,：:]{0,12}(?:闹[钟铃]|倒计时))|"
    r"新[建增]|添加|增加|创建|建立)(?P<when>(?:一?个)?[^，,：:]*?)(?P<noun>提醒|闹钟|闹铃|倒计时)[，,：:\s]*(?P<what>.*)|"
    r"(?P<lead2>.*?)\b(?P<verb2>set|create|add|make|schedule|start)(?: up)?(?: me)?(?P<one2> an?| another)?(?: (?:new|simple|quick|recurring|repeating|one-time|countdown|phone))*"
    r"(?: (?P<when2>daily|weekly|[\w-]+[ -](?:minutes?|mins?|hours?)))?"
    r"(?P<task2>(?: (?!(?:to|the|an?|my|your|this|that|for|at|on|in|and|or|if|when|set|create|add|make|schedule|start|new)\b)[\w'’-]+){0,4}?)"
    r" (?P<noun2>reminder|alarm|timer)s?\b(?: clock\b)?(?: for (?:me|us)\b)?(?: for\b)?(?P<what2>.*)|"
    r"(?P<lead3>.*?)\b(?:set(?:kan)?|tetapkan|buat(?:kan)?|cipta|tambah)(?: satu)? (?P<noun3>peringatan|penggera)\b(?: untuk saya)?(?P<what3>.*)",re.I)
# Words before the noun that do not say what it is for, and words that point to another one.
_PLAIN=_Rule(r"^(一?个)?(?:(?:新|重要|简单|普通|临时|单独|定时|循环|重复|手机|系统|桌面|语音|声音)(?:的|$))+")
_SAME=_Rule(r"^[了过好的]|一样|同样|相同|类似|上次|刚才|之前|那样|这样|别的|其他")
_MAKES=_Rule(r"设(?:置|定)?一?个|[定订加建来]一?个|新[建增]|添加|增加|创建|建立|\b(?:set|create|add|make|schedule)\b",re.I)
# An alarm says what it is for by its name.
_ALARMS={'闹钟':'闹钟','闹铃':'闹钟','倒计时':'倒计时','alarm':'Alarm','timer':'Timer','penggera':'Penggera'}
_FOLLOWS=_Rule(
    r"(?:再过|[在于到过])?(?:今|明|大?后天|每|半|周|星期|礼拜|下|早[上晨]|清晨|[上中下]午|傍晚|晚上|凌晨|\d|[零一二两三四五六七八九十百]+[点个分小天秒刻周月])|"
    r"\s+(?:to|that|about|on|at|in|by|every|each|today|tonight|tomorrow|this|next|daily|weekly|untuk|supaya|agar|tentang|bahawa|"
    r"pada|pukul|jam|esok|lusa|setiap|tiap|dalam|hari|malam)\b|\s+\d",re.I)
_POLITE=_Rule(
    r"设(?:置|定)?(?:一?个)?(?:闹[钟铃]|提醒(?!我))|别忘了?|别忘记|不要忘[了记]?|到时候?|到点|准时|按时|务必|一定|记得|记住|麻烦|帮[我忙]|给我|对了|另外|还有|顺便|然后|设[置定]?(?:一?个(?![半多小钟星礼月刻]))?|一个(?![半多小钟星礼月刻])|"
    r"可以|需要|希望|我[想要]|[请你您让叫能要再也就都在于的那好嗯哦嘿喂]|"
    r"\b(?:(?:don['’]?t|do not) forget(?: to)?|remember to|make sure(?: to)?|please|kindly|can|could|would|will|you|hey|hi|ok|okay|"
    r"also|and(?! (?:(?:a|one|three) )?(?:half|quarters?)\b)|just|then|so|i|need|want|like|to|help|me|"
    r"jangan lupa(?: untuk)?|tolong|sila|boleh|awak|kau|anda|saya|nak|mahu|dan)\b",re.I)
_MONTHS=r'(jan(?:uary|uari)?|feb(?:ruary|ruari)?|mar(?:ch)?|mac|apr(?:il)?|may|mei|june?|jul(?:y|ai)?|aug(?:ust)?|ogos|sep(?:t|tember)?|o[ck]t(?:ober)?|nov(?:ember)?|dec(?:ember)?|dis(?:ember)?)'
_TIMEWORD=_Rule(
    rf"\b{_MONTHS} \d{{1,2}}(?:st|nd|rd|th)?\b|\b\d{{1,2}}(?:(?:st|nd|rd|th)?(?: of)? {_MONTHS}|st|nd|rd|th)\b|"
    r"\d{1,2}(?:[:.]\d\d)?\s?[ap]\.?m\b\.?|今[天早晚]|明[天早晚]|大?后天|早[上晨]|清晨|[上中下]午|傍晚|晚上|凌晨|[午半]夜|月[初底中]|[年周]末|年底|工作日|或者?|(?:周|星期|礼拜)[一二三四五六日天末1-7]|星期|礼拜|"
    r"小时|之后|以后|左右|大概|大约|差不多|[早晚迟]一?点|稍后|[待等一过]会儿?|等一?下|每[天日周月年晚早隔个]?|天天|隔天|"
    r"[零〇一二两三四五六七八九十百半\d年月日号点钟整时分秒刻天周个下上这本早晚后过：:/.\-]|"
    r"\b(?:to(?:day|night|morrow)|(?:day|days|week|weeks|month|months|hour|hours|minute|minutes|mins?|seconds?) ?(?:after|from (?:now|today)|later)?|"
    r"mornings?|afternoons?|evenings?|nights?|noon|midday|midnight|at|on|in|by|around|about|this|next|every|each|everyday|daily|weekly|monthly|"
    r"weekdays?|weekends?|later|half|quarters?|past|an?|the|of|o['’]?clock|[ap]\.?m|"
    r"(?:mon|tues|wednes|thurs|fri|satur|sun)days?|mon|tue|wed|thu|fri|sat|sun|\d+|"
    r"one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|fifteen|twenty|thirty|forty|fifty|"
    r"and (?:a |one |three )?(?:half|quarters?)|dan (?:suku|setengah)|"
    r"esok|lusa|hari|ini|malam|pagi|petang|tengah ?hari|pukul|jam|sejam|minit|saat|setengah|suku|dalam|lagi|pada|setiap|tiap|minggu|bulan|depan|nanti|"
    r"isnin|selasa|rabu|khamis|jumaat|sabtu|ahad|satu|dua|tiga|empat|lima|enam|tujuh|lapan|sembilan|sepuluh|sebelas|belas|puluh)\b",re.I)
# "After class" names a moment that no clock can give. The form asks for the time.
_EVENT=_Rule(r"\W*(?:等.{1,12}|.{1,12}(?:后|时候?|前|的话)|(?:after|before|when|once)\b.{1,40})\W*",re.I)
_RETRACT=_Rule(
    r"(?:算了|never ?mind|forget it)\W*$|"
    r"[，,。.;；!！]\s*(?:还是)?(?:(?:不用|不要|不必|取消|撤回|别提醒|cancel|batal(?:kan)?)(?:了|吧|掉|它|这个| (?:it|that|this))?\W*$|"
    r"不对|说错了|改[成为到]|(?:no|actually|instead|rather|scratch that|make (?:it|that)|jangan|tukar|tak (?:perlu|payah|jadi))\b)|"
    r"^\W*(?:to |untuk )?(?:取消|cancel|batal(?:kan)?)(?: (?:it|that))?\W*$",re.I)
_THEN=_Rule(r'[。!！；;]|\.(?=\s|$)|然后|接着|随后|之后再|\b(?:then|kemudian|lepas itu)\b',re.I)


# "Which reminders do I have", "did you remind me": the list on this computer answers it.
_LISTED=_Rule(
    r"(?:哪些|哪几|什么|啥|几[个条]|多少).{0,6}(?:提醒|闹[钟铃])(?!我)|提醒我的.{0,8}(?:哪些|什么)|提醒我(?:什么|啥)了?\W*$|"
    r"(?:有没有|是不是|是否)(?!可能|办法|可以).{0,20}(?:提醒|闹[钟铃])|(?:说|叫|让|设|定)过.{0,20}(?:提醒|闹[钟铃])|"
    r"(?:提醒|闹[钟铃])(?!我).{0,4}(?:(?:设|定|开|加|取消)[好了过]*[吗没]|几点|什么时候|在哪)|(?:什么时候|几点).{0,8}提醒我|"
    r"^\W*(?:请|帮我|给我)*(?:列出|查看|看看|看一?下|显示|打开|(?=[我所全今明当]))(?:我的?|所有的?|全部的?|今天的?|明天的?|当前的?)*(?:提醒|闹[钟铃])(?:列表|清单)?\W*$|"
    r"\b(?:what time|when) (?:is|are|was|were|will|do|does|did)\b.{0,20}\b(?:reminders?|alarms?)\b|"
    r"\b(?:what|which|any|how many|list|show|open)\b.{0,30}\b(?:reminders|alarms)\b|\b(?:did|have|has) (?:you|i)\b.{0,30}\b(?:remind(?:ed)?|reminders?|alarms?)\b|"
    r"\b(?:apa|berapa|senarai(?:kan)?|tunjukkan)\b.{0,20}\b(?:peringatan|penggera)\b|\badakah (?:awak|kau|saya)\b.{0,20}\bingatkan\b",re.I)
# To stop or move a reminder that exists already. The user does that on the screen. It must never end as a new reminder.
_ITEM=r"(?:提醒|闹[钟铃])(?!我|功能|系统|软件|应用|程序|页面|按钮)"
_CHANGED=_Rule(
    rf"(?:取消|删[除掉]?|清空|关[掉闭了上]|停[止掉用了]|暂停|修改|更改|调整|改(?![善进良])|推迟|延后|延迟)[^，,。.;；？?！!]{{0,12}}{_ITEM}|"
    rf"把[^，,。.;；？?！!]{{0,12}}{_ITEM}[^，,。.;；？?！!]{{0,4}}(?:取消|删|清空|关|停|改|调|推迟|延后|延迟|提前)|"
    r"(?:别|不要|不用|不必|无需|停止|取消)(?:再|继续)*提醒我|"
    r"\b(?:cancel|delete|remove|stop|turn off|disable|change|move|edit|snooze|postpone|reschedule|clear)\b[^,.;?!]{0,20}\b(?:reminders?|alarms?)\b|"
    r"\b(?:stop reminding|don['’]?t remind|jangan ingatkan)\b|"
    r"\b(?:batal(?:kan)?|padam(?:kan)?|tukar|ubah|hentikan|matikan)\b[^,.;?!]{0,20}\b(?:peringatan|penggera)\b",re.I)
_USAGE=_Rule(r"怎么|怎样|如何|区别|原理|\bhow (?!many\b)",re.I)


def _timewords_only(s):
    return not re.search(r'\w',_TIMEWORD.sub('',_POLITE.sub('',s)))


def _requested(s):
    """Text before and after the verb and a default title, if the whole sentence asks for one reminder."""
    hit=CALL.search(s)
    if len(s)>220 or re.search(r'[\n<>{}]',s):
        return None
    if hit:
        head,content=s[:hit.start()],s[hit.end():]
        name=hit['wake'] and ('起床' if '醒' in hit['wake'] else 'Wake up') or ''
    elif setup:=_SETUP.fullmatch(s):
        i=next(i for i in ('','2','3') if setup['noun'+i])
        if not _timewords_only(setup['lead'+i]):
            return None
        early='设'+_PLAIN.sub(lambda m:m[1] or '',setup['when']) if not i else ' '+(setup['when2'] or '').replace('-',' ')
        content=setup['what'+i]
        # "提醒功能" and "a reminder app" are other things.
        if re.match(r'\s*\w',s[setup.end('noun'+i):]) and (not i or s[setup.end('noun'+i):].strip()==content.strip()) and not _FOLLOWS.match(content):
            return None
        content=re.sub(r'^(?:内容|事项|标题)(?:[是为]|[：:])\s*','',content)
        name=_ALARMS.get(setup['noun'+i].lower(),'')
        task=(setup['task2'] or '').strip()
        # "Start work reminder" is a reminder to start work, and to create a timer is a programming task.
        if task and (verb:=setup['verb2'].lower())!='set' and (name=='Timer' and verb!='start' or verb=='start' and not setup['one2']):
            return None
        if not i and not _timewords_only(early):
            # "一个半小时后" is one and a half hours, or half an hour. The form asks.
            half=re.match(r'设一个半个?(?:小时|天|月|年)?(?:[之以]?后)?的?',early)
            task=re.sub('^一?个|的$','',early[half.end() if half else 1:])
            early=half[0] if half else '设'
        if task:
            # "设一个关窗的提醒，今晚10点": the task stands before the noun, so only a time may follow.
            what=re.sub('[吗吧呀啊哦]$','',content[:_CLOSING.search(content).start()]).strip(' ，,：:')
            if late:=re.fullmatch(rf'(.+)的((?:{NUM}|半)个?(?:分钟|小时|刻钟|秒))',task):
                task,what=late[1],late[2]+what
            if _SAME.search(task) or re.match(_WHAT,task,re.I) or _RETRACT.search(task) or not _timewords_only(what):
                return None
            dated=_TIMEWORD.match(task) if i else _LEAD.match(task) or _OTHER_REPEAT.match(task)
            content,name=(task+('，'+what if what else ''),'') if dated else (what,task)
        head=setup['lead'+i]+early
    else:
        return None
    *context,last=re.split(r'[，,。;；!！]|\.(?=\s|$)',head)
    if not _timewords_only(last) and (not _EVENT.fullmatch(last) or DENIED.search(last)):
        return None
    if REFERENCE.search(head) or INDIRECT.search(head) or ASK.search(_POLITE.sub(' ',head)) or re.search('[“”「」"]',head):
        return None
    for part in context:
        if _ordered(part) or any(re.search(p,part,re.I) for p in TOOLS.values()):
            return None
    if hit and hit['weak'] and not re.search('闹[钟铃]',head) and not re.search(r'\w',_POLITE.sub('',last+''.join(context))):
        return None
    # A second reminder or another action keeps the stricter rules for the whole sentence.
    if any(not m['weak'] for m in CALL.finditer(content)):
        return None
    if any(re.search(TOOLS[k],c,re.I) for c in SEPARATOR.split(content)[1:] for k in ('launch','performance')):
        return None
    if any(_ordered(part) for part in _THEN.split(content)[1:]):
        return None
    return head,content,name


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
    # A polite "can you", although it contains the characters for "cannot".
    s=re.sub('能不能|可不可以','可以',s)
    chat=dict(code='N',kinds=[],reference=True)
    if NOTE.match(s) and not _ordered(s):
        return dict(code='N',kinds=[])
    if request:=_requested(s):
        content=re.sub(rf'^(?:{_TIMEWORD.pattern}|\W)+','',request[1],flags=re.I)
        if _RETRACT.search(content):
            return dict(code='B',kinds=[])
        # "Remind me how to…" asks for an answer.
        if re.match(_WHAT,content,re.I):
            return chat
        return dict(code='R',kinds=['reminder'])
    # "Set a reminder to change my password" makes one. It changes none.
    changed=(m:=_CHANGED.search(s)) and not CALL.search(s[:m.start()]) and not _MAKES.search(re.split('[，,。.;；？?！!]',s[:m.start()])[-1])
    checked=re.sub(r'(?<=提醒我)不要忘记','记得',s)
    if DENIED.search(checked):
        return chat if _conversation(s) else dict(code='B',kinds=[],**dict(reason='existing') if changed else {})
    if REFERENCE.search(s) or INDIRECT.search(s) or re.search(r'[“”「」]|^\s*["‘]',s):
        return chat
    if DEFER.search(s) and (not re.search(TOOLS['reminder'],s,re.I) or re.search(TOOLS['launch'],s,re.I)):
        return chat if _conversation(s) else dict(code='B',kinds=[],reason='deferred')
    if len(s)>220:
        return chat
    if '代码' in s:
        return dict(code='N',kinds=[])
    if UNSPECIFIED.search(s) or (VAGUE.search(s) and not re.search(r'把\s*[\w .+#-]+\s*打开$',s)):
        return chat if _conversation(s) else dict(code='Q',kinds=[])
    if TROUBLE.search(s) and _conversation(s):
        return chat
    kinds=[]
    for clause in SEPARATOR.split(_join_date_clock(s)):
        hits=[k for k,p in TOOLS.items() if re.search(p,clause,re.I)]
        # The object of a reminder is never an independently authorized command.
        if 'reminder' in hits:
            hits=['reminder']
        kinds.extend(hits)
    if 'launch' in kinds and re.search(_WH,s,re.I) and not _ordered(s):
        return chat
    if kinds and set(kinds)=={'reminder'}:
        if _USAGE.search(s) and not CALL.search(s):
            return chat
        if changed:
            return dict(code='B',kinds=[],reason='existing')
        if _LISTED.search(s):
            return dict(code='N',kinds=[],tasks=True)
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
CALENDAR=rf'(?:今天|明天|后天|大后天|(?:(?:下下|下|这|本)个?)?(?:周|星期|礼拜)[一二三四五六日天1-7]|(?:\d{{4}}年)?{NUM}月{NUM}[日号]|{NUM}[日号]|\d{{4}}-\d{{1,2}}-\d{{1,2}})'
# Minutes without 分 need two digits. "3点一起吃饭" is three o'clock.
CLOCK=_Rule(rf'(?P<day>{CALENDAR})?(?P<period>早上|早晨|清晨|上午|下午|傍晚|晚上|中午|凌晨|午夜)?'
                 rf'(?P<hour>{NUM})(?:[:：](?P<digital>\d{{2}})|[点时](?:钟|整|(?P<minute>半|一刻|三刻|{NUM}分|\d\d|[零〇][一二三四五六七八九]|[二三四五]?十[一二三四五六七八九]?))?)')


def _calendar_date(day,now):
    if not day or day in DAY_OFFSETS:
        return now+timedelta(days=DAY_OFFSETS.get(day,0))
    week=re.fullmatch(r'(下下|下|本|这)?个?(?:周|星期|礼拜)([一二三四五六日天1-7])',day)
    if week:
        iso=7 if week[2] in '日天' else number(week[2])
        ahead=iso-now.isoweekday()
        # Without 这 or 下 the next one is meant, today included.
        return now+timedelta(days=week[1].count('下')*7+ahead if week[1] else ahead%7)
    if only:=re.fullmatch(rf'({NUM})[日号]',day):
        date=number(only[1])
        first=now.replace(day=1)
        month=first if date>=now.day else (first+timedelta(days=32)).replace(day=1)
        return month.replace(day=date)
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
    period={'早晨':'早上','清晨':'早上','傍晚':'下午'}.get(period,period)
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
    elif due<=now and re.match('周|星期|礼拜',day):
        due+=timedelta(days=7)
    return int(due.timestamp()) if now<due and due.year<2100 else None


def _duration(s):
    s=re.sub(r'(?<=小时)('+NUM+r')分$',r'\1分钟',s)
    mixed=re.fullmatch(rf'({NUM})个?半小时',s)
    if mixed:
        return (number(mixed[1])*60+30)*60
    rel=re.fullmatch(rf'({NUM}|半)个?(小时|分钟|刻钟|秒钟?|天|周|星期|礼拜|minutes?|hours?|seconds?|days?)(半|{NUM}分钟)?',s,re.I)
    if not rel or rel[1]=='半' and rel[2] in ('周','星期','礼拜'):
        return None
    n,unit,extra=rel.groups()
    unit=unit.lower().rstrip('s')
    factor={'小时':3600,'分钟':60,'刻钟':900,'秒':1,'秒钟':1,'天':86400,'周':604800,'星期':604800,'礼拜':604800,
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


_COUNTS={w:i for i,w in enumerate('zero one two three four five six seven eight nine ten eleven twelve'.split())}
_COUNTS.update({w:i for i,w in enumerate('satu dua tiga empat lima enam tujuh lapan sembilan sepuluh sebelas'.split(),1)},a=1,an=1,fifteen=15)
_TENS=dict(twenty=20,thirty=30,forty=40,fifty=50,sixty=60)


def _count(word):
    """45 for "45", "forty five" and "empat puluh lima"."""
    word=word.strip()
    if word.isdigit():
        return int(word)
    malay=re.fullmatch(r'(\w+) (?:(belas)|puluh(?: (\w+))?)',word)
    if malay and malay[1] in _COUNTS:
        return 10+_COUNTS[malay[1]] if malay[2] else _COUNTS[malay[1]]*10+(_COUNTS.get(malay[3],0) if malay[3] else 0)
    tens,_,unit=word.replace('-',' ').partition(' ')
    return _TENS[tens]+(_COUNTS.get(unit,0) if unit else 0) if tens in _TENS else _COUNTS.get(word)


_PARTS={'a quarter':15,'one quarter':15,'suku':15,'a half':30,'half':30,'setengah':30,'three quarters':45,'tiga suku':45}
_UNITS=dict(second=1,saat=1,minute=60,min=60,minit=60,hour=3600,jam=3600,day=86400,hari=86400,week=604800,minggu=604800)


_LATER=_Rule(r'^(?:in|after|dalam|selepas) | (?:later|from (?:now|today)|lagi)$')


def _spoken_duration(s):
    """Seconds in "an hour and a quarter", "in 20 minutes", "dua jam setengah" or "dua setengah jam"."""
    s=_LATER.sub('',s)
    if s in ('setengah jam','suku jam','tiga suku jam'):
        return _PARTS[s[:-4]]*60
    if fraction:=re.fullmatch(r'(.+?) (?:of )?an hour',s):
        return _PARTS.get(fraction[1],0)*60
    s=re.sub(r'^sejam\b','satu jam',s)
    unit='|'.join(sorted(_UNITS,key=len,reverse=True))
    parts=re.fullmatch(rf'([\w-]+(?: (?:puluh|belas)(?: \w+)?)?|(?:twenty|thirty|forty|fifty) \w+)(?: (?:and (a half|a quarter|three quarters)|(?:dan )?(setengah)))? ?({unit})s?'
                       rf'(?: (?:and |dan )?(?:(a half|a quarter|three quarters|suku|setengah)|([\w-]+(?: \w+)?) ?(minutes?|mins?|minit)))?',s)
    if not parts:
        return None
    n,before,half,unit,after,minutes,_=parts.groups()
    n=_count(n)
    before=before or half
    extra=_count(minutes) if minutes else _PARTS[before or after] if before or after else 0
    if not n or extra is None or (before and (after or minutes)) or (extra and _UNITS[unit]!=3600):
        return None
    return n*_UNITS[unit]+extra*60


_WEEK=dict(mon='一',tues='二',tue='二',wednes='三',wed='三',thurs='四',thur='四',thu='四',fri='五',satur='六',sat='六',sun='日',
           isnin='一',selasa='二',rabu='三',khamis='四',jumaat='五',sabtu='六',ahad='日')
_DAYNAME=r'(mon|tues?|wed(?:nes)?|thu(?:rs?)?|fri|sat(?:ur)?|sun)(?:day)?|(isnin|selasa|rabu|khamis|jumaat|sabtu|ahad)'
_MONTH=['jan','feb','mar|mac','apr','may|mei','jun','jul','aug|ogos','sep','oct|okt','nov','dec|dis']
_EACH=r'(?:every|each|setiap|tiap(?:[- ]tiap)?)'
# Tried in order at each position. Everything must be read, or the time counts as unclear.
_MANY=r'[\w-]+(?: (?:puluh|belas)(?: \w+)?)?'
_TOKENS=[(kind,_Rule(pattern+r'(?![a-z0-9])')) for kind,pattern in [
    ('ahead',rf'(?:in|dalam) ({_MANY}) (days?|weeks?|hari|minggu)|({_MANY}) (days?|weeks?) from (?:now|today)|({_MANY}) (hari|minggu) lagi'),
    ('weekly',rf'(?:{_EACH}(?: hari)?|weekly on) (?:{_DAYNAME})s?|(?:on )?(?:{_DAYNAME})s|weekly|(?:every|each) week|(?:setiap|tiap) minggu'),
    ('daily',rf'every ?day|each day|daily|{_EACH} hari|{_EACH}(?= (?:morning|afternoon|evening|night|pagi|petang|malam))'),
    ('day2',r'the day after tomorrow|lusa'),('tonight',r'tonight|malam (?:ini|ni)'),('day0',r'today|hari (?:ini|ni)'),('day1',r'tomorrow|esok'),
    ('month',rf'(?:on |pada )?(?:the )?(\d{{1,2}})(?:st|nd|rd|th)?(?: of)? {_MONTHS}|(?:on )?{_MONTHS} (\d{{1,2}})(?:st|nd|rd|th)?'),
    ('date',r'(?:on )?the (\d{1,2})(?:st|nd|rd|th)'),
    ('week',rf'(?:on |pada )?(?:(next week|minggu depan)(?: on| pada)? (?:hari )?|(this |next |coming )?(?:hari )?)(?:{_DAYNAME})( ini| depan| next week| minggu depan)?'),
    ('clock',r"(?:at |pukul |jam )?(\d{1,2})(?:[:.](\d\d))? ?([ap])\.?m\.?|(?:at )?(noon|midday)|(?:at |pukul |jam )?(\d{1,2})[:.](\d\d)|"
             r"(?:at|pukul|jam) (\d{1,2}|[a-z]{3,})(?: (setengah|suku))?(?: ?o['’]?clock)?"),
    ('part',r'(?:in the |this )?(morning|afternoon|evening)|(?:at )?(night)|(tengah ?hari|pagi|petang|malam)'),
    ('skip',r'at|on|pada')]]


def _hour(hour,half,part):
    """24-hour value, or None if the words leave morning or evening open."""
    if half:
        hour=hour%12+(12 if half=='p' else 0)
        wrong={'morning':hour>=12,'afternoon':not 12<=hour<20,'evening':hour<16,'night':5<hour<17}.get(part,False)
        return None if wrong else hour
    if hour>12 or not hour:
        return hour if hour<24 and part!='morning' else None
    if part=='morning':
        return hour if hour<12 else None
    if part=='noon':
        return hour if hour>10 else hour+12 if hour<3 else None
    if part=='afternoon':
        return 12 if hour==12 else hour+12 if hour<8 else None
    if part=='evening':
        return hour+12 if 3<hour<12 else None
    return hour+12 if part=='night' and 5<hour<12 else None


_PAST=_Rule(rf"(?:at )?(half|(?:a )?quarter|\d{{1,2}}|five|ten|twenty(?:[- ]five)?)(?: minutes?)? (past|to) "
                 rf"(\d{{1,2}}|{'|'.join(list(_COUNTS)[1:13])})(?: ?([ap])\.?m\b\.?)?(?![\w:.])")


def _past(m):
    """"quarter to nine" as "at 8:45"."""
    minute={'half':30,'quarter':15,'a quarter':15}.get(m[1]) or _count(m[1])
    hour=_count(m[3])
    if not hour or hour>12 or minute>30 or m[2]=='to' and (m[1]=='half' or hour==12 and m[4]):
        return m[0]
    if m[2]=='to':
        hour,minute=hour-1 or 12,60-minute
    return f'at {hour}:{minute:02}'+(m[4]+'m' if m[4] else '')


_SPOKEN=_Rule(rf"\b({'|'.join(list(_COUNTS)[1:13])})(?: ([a-z]+(?:[- ][a-z]+)?))? ([ap])\.?m\b")


def _spoken(m):
    """"five thirty pm" as "5:30 pm"."""
    minute=_count(m[2]) if m[2] else 0
    return m[0] if minute is None or m[2] and not 9<minute<60 else f'{_COUNTS[m[1]]}:{minute:02} {m[3]}m'


def _latin(s,now):
    """English or Malay time words as the Chinese form that CLOCK reads, with the repeat."""
    day=part=clock=repeat=''
    s=re.sub(r'^tepat | (?:sharp|on the dot|tepat)$','',_SPOKEN.sub(_spoken,_PAST.sub(_past,s)))
    while s:=s.lstrip(' ，,'):
        for kind,pattern in _TOKENS:
            if m:=pattern.match(s):
                break
        else:
            return None
        s=s[m.end():]
        words=[g for g in m.groups() if g]
        if kind=='skip':
            continue
        if kind in ('daily','weekly'):
            if repeat:
                return None
            repeat=kind
        if kind=='part':
            if part:
                return None
            part={'pagi':'morning','petang':'afternoon','malam':'night'}.get(words[0],'noon' if words[0].startswith('tengah') else words[0])
        elif kind=='clock':
            if clock:
                return None
            clock=words
        elif words or kind not in ('daily','weekly'):
            if day:
                return None
            if kind=='tonight':
                day,part='今天','night'
            elif kind=='ahead':
                count=_count(words[0])
                if not count or count>366:
                    return None
                date=now+timedelta(days=count*(1 if words[1][0] in 'dh' else 7))
                day=f'{date.year}年{date.month}月{date.day}日'
            elif kind=='month':
                name,date=sorted(words,key=str.isdigit)
                day=f'{next(i for i,k in enumerate(_MONTH,1) if re.match(k,name))}月{int(date)}日'
            elif kind=='date':
                day=str(int(words[0]))+'号'
            elif kind in ('week','weekly'):
                name=next(w for w in words if w in _WEEK)
                near=next((w.strip() for w in words if w not in _WEEK),'')
                day=('下' if re.search('next|depan',near) else '这' if near in ('this','ini') else '')+'周'+_WEEK[name]
            else:
                day={'day0':'今天','day1':'明天','day2':'后天'}[kind]
    if repeat=='weekly' and '周' not in day:
        return None if day else ('',repeat)
    if not clock:
        return repeat and (day+{'morning':'早上','afternoon':'下午','evening':'晚上','night':'晚上'}.get(part,''),repeat)
    if clock[0] in ('noon','midday'):
        return day+'12:00',repeat
    half=next((w for w in clock if w in 'ap'),'')
    hour,*minute=[w for w in clock if w not in ('a','p') or not half]
    hour=_count(hour)
    minute=_PARTS[minute[0]] if minute and minute[0] in _PARTS else int(minute[0]) if minute else 0
    if hour is None or half and not 1<=hour<=12:
        return None
    if part=='night' and hour==12 and half!='p':
        return (day+'晚上12点'+(f'{minute}分' if minute else ''),repeat)
    hour=_hour(hour,half,part)
    return None if hour is None else (f'{day}{hour}:{minute:02}',repeat)


# "两三天" and "七八点" name no number.
_UNSURE=_Rule(r'[晚早迟]一?点(?!\d)|稍后|[待等一过]会儿?|左右|大概|大约|差不多|或|还是|一二|二三|一两|两三|三四|四五|五六|六七|七八|八九|'
                   r'\b(?:around|about|or|atau|nanti|later)\b')
_OTHER_REPEAT=_Rule(r"每|隔|工作日|\b(?:every|each|weekdays?|weekly|monthly|yearly|setiap|tiap)\b")


def _moment(text,now,bare=True):
    """(due, repeat) if the text is nothing but one time. due stays None when the time is incomplete or unclear.
    A length such as "30 minutes" counts only if bare is true or the words say that it lies ahead."""
    s=' '.join(unicodedata.normalize('NFKC',text).casefold().split()).strip(' ，,。.!?')
    s=re.sub(r'(\d{4})-(\d{1,2})-(\d{1,2}) ?(?=\d{1,2}:)',lambda m:f'{m[1]}年{int(m[2])}月{int(m[3])}日',s)
    if not re.search('[\u4e00-\u9fff]',s):
        if (bare or _LATER.search(s)) and (duration:=_spoken_duration(s)):
            return (int((now+timedelta(seconds=duration)).timestamp()) if 0<duration<=366*86400 else None),''
        if not (read:=_latin(s,now)):
            return None
        s,repeat=read
    else:
        repeat=''
        s=re.sub(r'(\d{1,2})(?:[:.](\d\d))? ?([ap])\.?m\b\.?',lambda m:('上午' if m[3]=='a' else '下午')+m[1]+'点'+(m[2]+'分' if m[2] else ''),s)
        s=re.sub(r'(?<!\d)\s+|\s+(?!\d)','',_join_date_clock(s))
        s=re.sub('今晚','今天晚上',re.sub('明晚','明天晚上',re.sub('今早(?!上)','今天早上',re.sub('明早(?!上)','明天早上',s))))
        s=re.sub('(?<=明天|今天|后天)晚(?=[\\d一二两三四五六七八九十]+[点:])','晚上',s)
        if m:=re.match(r'每个?(?:周|星期|礼拜)(?![一二三四五六日天末1-7])',s):
            # Every week, but on which day?
            clock=CLOCK.fullmatch(s[m.end():])
            return (None,'weekly') if not s[m.end():] or clock and not clock['day'] else None
        if m:=re.match(r'每天|每日|天天|每(?=[早晚]上?[\d一二两三四五六七八九十]|早上|晚上|上午|中午|下午|傍晚)|每个?(?=(?:周|星期|礼拜)[一二三四五六日天1-7](?![一二三四五六日天至到和、,]))',s):
            repeat='daily' if s[m.end()-1] in '天日' or not re.match('周|星期|礼拜',s[m.end():]) else 'weekly'
            s=re.sub('^早(?!上|晨)','早上',re.sub('^晚(?!上)','晚上',s[m.end():]))
            if not s:
                return None,repeat
    if _UNSURE.search(s):
        return None
    if ahead:=re.match(rf'(?:再?过)?({NUM})(天|个?(?:周|星期|礼拜))(?:以后|之后|后)的?(?=.*[点时:])',s):
        count=number(ahead[1])*(1 if ahead[2]=='天' else 7)
        if not 0<count<=366:
            return None,repeat
        date=now+timedelta(days=count)
        s=f'{date.year}年{date.month}月{date.day}日'+s[ahead.end():]
    after=bare or re.match('再?过',s) or s.endswith('后')
    s=re.sub('^(?:在|再过|过)+','',s)
    try:
        if match:=CLOCK.fullmatch(s):
            return _clock_time(match,now),repeat
        if repeat:
            return (None,repeat) if re.fullmatch(rf'{CALENDAR}?(?:早上|上午|下午|傍晚|晚上|中午)?',s) else None
        duration=_duration(re.sub(r'(?:以后|之后|后)$','',s))
        if duration and after:
            return (int((now+timedelta(seconds=duration)).timestamp()) if 0<duration<=366*86400 else None),''
    except (ValueError,OverflowError,OSError):
        return None,repeat
    return None


_LEAD=_Rule(rf"(?:\s|[，,]|今天|明天|大?后天|今晚|明晚|[今明]早|早上|早晨|清晨|上午|中午|下午|傍晚|晚上|凌晨|(?:(?:下下|下|这|本)个?)?(?:周|星期|礼拜)[一二三四五六日天]|"
                 rf"{NUM}(?:[点:：](?:\d\d|半|整|钟)?|[日号]|月(?=\d)|个?(?:分钟|小时|刻钟|天)后?)|[晚早迟]一?点|稍后|"
                 r"\b(?:in|at|on|dalam|pukul|jam|pada)\b(?= ?[\w-]+\b)(?: -?\d+(?:[:.]\d+)?)?(?: ?(?:am|pm|minutes?|hours?|days?|minit|jam|hari)\b)?|"
                 r"\b(?:today|tonight|tomorrow|esok|lusa|this|next|morning|afternoon|evening|night|pagi|petang|malam|ini)\b)+",re.I)
_JOIN=_Rule(r"[\s，,：:]*(?:(?:to|that|about|untuk|supaya|agar|tentang|bahawa)\b)?\s*",re.I)
_CLOSING=_Rule(r"[\s，,。.!！?？]*(?:好吗|好不好|可以吗|行吗|谢谢你?|\b(?:please|thanks|thank you|ya|boleh)\b)?[\s，,。.!！?？]*$",re.I)
_UNIT=r'(?:days?|weeks?|months?|years?|hours?|minutes?|mins?|hari|minggu|bulan|tahun|jam|minit)'
_WEEKDAY=r'(?:(?:mon|tues|wednes|thurs|fri|satur|sun)days?|isnin|selasa|rabu|khamis|jumaat|sabtu|ahad)'
_PERIOD=r'(?:早[上晨]|清晨|上午|中午|下午(?!茶)|傍晚|晚上|凌晨)'
# What a task cannot end with when a time follows. "The meeting tomorrow at 3pm" and "by Friday" name
# something else than the moment to remind, and "in a week" at noon is only half of it.
_BLOCK=_Rule(
    r"\b(?:by|before|until|till|from|between|after|since|for|and|or|to|around|about|except|and again|after next|every|each|(?:every|each|the) (?:other|first|second|third|last)|"
    r"is|are|was|sebelum|hingga|sampai|dari|dan|atau|selepas|kecuali|setiap|tiap)\s*$|"
    rf"\b(?:in|an?|{'|'.join(list(_COUNTS)[1:13])}|\d+|next|this|last|every|each|per|dalam|satu|dua|tiga|empat|lima|{_WEEKDAY}) {_UNIT}(?: lagi)?\s*$|\b{_UNIT} depan\s*$|"
    rf"\b(?:to(?:day|night|morrow)|esok|lusa|{_WEEKDAY})\s*$|\d[/.\-]\d{{1,2}}(?:[/.\-]\d{{2,4}})?\s*$|\b\d+ ?[ap]\.?m\s*$|"
    rf"(?:{CALENDAR}|[下这本]个?[周月]|[周月年][末底]|每.{{0,4}}|或者?)$",re.I)
# What a task cannot begin with when a time came before.
_CONTINUES=_Rule(
    rf"[\s，,、]*(?:和|或者?|到|至|~|-|以及|还有)?\s*(?:{CALENDAR}的?)?{_PERIOD}?{NUM}(?:[点:：]|分钟|个?半?小时)|[\s，,、]*{_PERIOD}|\s*(?:和|或者?|到|至|~|-)\s*{CALENDAR}|"
    r"\s*(?:的(?!士)|(?:之|以)?前(?!往|台|去|面)|(?:之|以)?后(?!勤|台|面|天|院)|左右(?!手)|上下(?!班|课|车|楼|铺)|多(?!带|买|喝|吃|穿|拿|准备|睡|运动|休息|加|放|写|看|练|打)|"
    r"改[成为到]|差(?=[\d一二两三四五六七八九十])|除了|连续|直到|再过|to \d)|"
    r"[\s,，]*(?:(?:and|dan|or|atau) )?(?:from|before|after|past|until|till|except|unless|again|sebelum|selepas|hingga|sampai|kecuali|\w+ time|"
    rf"for (?:the (?:next|rest)|[\w-]+) {_UNIT})\b",re.I)
_COUNTED=_Rule(r'[个人位名份本张次页章节元块盒杯瓶条家层件台场只对种岁间集题篇价决程]|楼(?![下上])')


_ELSEWHERE=_Rule(rf"{CALENDAR}|\d|不对|不是|说错|改|还是|\b(?:to(?:day|night|morrow)|esok|lusa|actually|wait|no|instead|rather|"
                      rf"{'|'.join(w for w in [*_COUNTS,*_TENS] if len(w)>2)}|{_DAYNAME})\b",re.I)


def _find(content,now):
    """The time before, after or around the task: (due, repeat) and where the task begins and ends.
    A second time or a left-over part of one makes it unclear."""
    size=len(content)
    unclear=(None,''),0,size
    def read(*parts):
        found=_moment(' '.join(parts),now,bare=False)
        return found if found and (found[0] or found[1]) else None
    def no_day(part):
        return read('明天' if re.search('[\u4e00-\u9fff]',part) else 'tomorrow',part)
    gaps=[(m.start(),m.end()) for m in re.finditer(r'[，,\s]+',content)]
    for i in range(min(size,60),0,-1):
        if i<size and re.match('[a-z0-9]{2}',content[i-1:i+1],re.I) or not (found:=read(before:=content[:i])):
            continue
        rest=content[i:]
        if re.search(rf'[点时](?:半|{NUM})$',before):
            if _COUNTED.match(rest):
                continue
            if re.match('[天年月周日小分号点度]',rest):
                return unclear
        if before[-1]=='分' and rest[:1]=='钟':
            return unclear
        following=re.match(r"[\s,，]*(?:(?:and|dan|or|atau)\s+)?([a-z'’]+|\d+(?:[ap]m)?)(?![\d\u4e00-\u9fff])",rest,re.I)
        if _CONTINUES.match(rest) or following and _TIMEWORD.fullmatch(following[1]):
            return unclear
        if not found[0] or no_day(before) and not re.match(r'\s*(?:that|about|tentang|bahawa)\b',rest,re.I):
            for a,b in gaps:
                both=a>=i and (read(before,content[b:]) or read(content[b:],before))
                if both and both[0]:
                    # "at 9am … on Friday": Friday may be part of the task.
                    return (both,i,a) if both[1] or both[0]==found[0] else unclear
        return found,i,size
    if re.match(r'\s*(?:that|about|tentang|bahawa)\b',content,re.I):
        return None
    for a,b in gaps:
        if not (found:=read(content[b:])):
            continue
        if _BLOCK.search(content[:a]):
            return unclear
        if not found[1] and no_day(content[b:]):
            for i in range(min(a,40),0,-1):
                if content[:i].strip() and (both:=read(content[:i],content[b:])) and both[0]:
                    return both,i,a
            if _LEAD.match(content.strip()) or re.match(rf'\s*(?:hari|{_WEEKDAY}|{_MONTHS})\b',content,re.I):
                return unclear
        return found,0,a
    return None


def remind(text,now):
    """One explicit reminder request as title, due and repeat. due is None if the words do not give one complete time."""
    plain=''.join(n if len(n:=unicodedata.normalize('NFKC',c))==1 else c for c in text)
    request=_requested(plain)
    if not request:
        return None
    head,content,name=request
    raw=text[len(text)-len(content):] if len(plain)==len(text) and plain.endswith(content) else content
    closing=_CLOSING.search(content)
    content,raw=content[:closing.start()],raw[:closing.start()]
    if re.search(r'可以|能|\bcan\b|\bboleh\b',head,re.I):
        raw=re.sub('吗$','',raw)
        content=content[:len(raw)]
    parts=re.split(r'[，,。;；!！]|\.(?=\s|$)',_PAST.sub(_past,head.casefold()))
    when=' '.join(re.sub(r'\s+',' ',_POLITE.sub(' ',c)).strip() for c in parts if _timewords_only(c)).strip()
    aside=[c for c in parts if not _timewords_only(c)]
    found,title,note=(None,''),raw,''
    if any(_ELSEWHERE.search(c) for c in aside) or re.search('设(?:置|定)?一个半',head):
        when=when or ' '
    elif when and (moment:=_moment(when,now)):
        found=moment
        # "每天提醒我早上8点吃药"
        if found[1] and not found[0] and (late:=_find(content,now)) and late[0][0] and not late[0][1]:
            _,a,b=late
            again=_moment(' '.join((when,content[:a],content[b:])),now)
            if again and again[0]:
                found,title=again,raw[a:b]
    elif name and (moment:=_moment((when+' '+content).strip(),now)):
        # "Set a timer for 10 minutes": the length is the time.
        found,title=moment,''
    elif not when and (placed:=_find(content,now)):
        found,a,b=placed
        title=raw[a:b]
    if not found[0] and not found[1]:
        lead=_LEAD.match(title)
        if lead and not when and not _CONTINUES.match(title[lead.end():]):
            title=title[lead.end():]
        if _OTHER_REPEAT.search(when) or not when and _OTHER_REPEAT.match(content.lstrip()):
            note='repeat'
    title=title[_JOIN.match(title).end():].strip().rstrip('。.').strip()
    if name and _timewords_only(title):
        title=name
    return dict(tool='reminder',title=title[:180],due=found[0],**({'repeat':found[1]} if found[1] else {}),**({'note':note} if note else {}))


def _kept(text):
    """The words of a reminder request that the rules cannot take apart. The form asks for the time."""
    hit=CALL.search(text)
    if hit and not hit['weak']:
        head,title=text[:hit.start()],text[hit.end():]
    elif re.match(rf'(?:{_POLITE.pattern}|\W)*(?:提醒|remind\b|ingatkan\b)',text,re.I) and re.search(rf'{CALENDAR}|{NUM}[点:]|\d|{_PERIOD}',text):
        head,title='',text
    else:
        return None
    title=title[:_CLOSING.search(title).start()]
    title=title[_JOIN.match(title).end():].strip()
    return dict(tool='reminder',title=title[:180],due=None,**({'note':'repeat'} if _OTHER_REPEAT.search(head) else {}))


def word_reminder(text,now):
    """Non-executing preview after reminder-only policy checks."""
    if screen(text)['code']=='R' and (found:=remind(text,now)) and found['title'] and found['due']:
        return found


def explicit_time(text,now):
    """The one complete time in a sentence. None means the user must supply a time."""
    if found:=remind(text,now):
        return found['due']
    # "设一个明天下午三点的提醒" names the time before the noun.
    s=re.split(r'提醒|通知我|叫我|喊我|提示我|闹钟|倒计时|\bremind me\b|\bingatkan (?:saya|aku)\b',text.strip(),maxsplit=1,flags=re.I)[0]
    s=re.sub(r'^(?:请|帮我|麻烦你|给我|设置一个|设一个|设个|设置|定个|在|再过|过)+','',s)
    found=_moment(re.sub(r'(?:记得|别忘了|请|帮我|的|，|,)+$','',s),now)
    return found[0] if found and not found[1] else None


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
            step['due']=explicit_time(text,now)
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
            # The steps of a plan have no repeat. Ask for that reminder on its own.
            if any(kind=='reminder' and (found:=remind(clause,now)) and (found.get('repeat') or found.get('note')) for (clause,_),kind in zip(parts,wanted)):
                return dict(tool='incomplete')
            for (clause,_),step in zip(parts,steps):
                if step['tool']=='launch' and not named_app(step['query'],clause):
                    return dict(tool='incomplete')
                if step['tool']=='reminder':
                    step['title']=scoped_title(clause,step['title'])
                    step['due']=explicit_time(clause,now)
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
            fallback['due']=explicit_time(text,now)
        return fallback
    return assemble(text,allowed,now,calls,native_calls)


def contract(text,now):
    """A dated interpretation. Preview only, never permission to act."""
    decision=screen(text)
    preview=None
    found=(remind(text,now) or _kept(text)) if decision['code']=='R' else None
    if found and found['title'] and found['due'] and not found.get('note'):
        preview=found
    elif found:
        decision['draft']=found
    title=(preview or {}).get('title')
    due=(preview or {}).get('due')
    correction=re.search(r'改成|改为|instead|actually|tukar',text,re.I)
    decision['contract']=dict(action=decision['kinds'],object=title,due=due,timezone=now.strftime('%z'),
        negated=not found and bool(DENIED.search(text)),correction=bool(correction),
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
    if not result or any((item.get(k) or '')!=result.get(k,'') for k in ('title','due','repeat')):
        raise ValueError('时间或对象与预览不同，请重新核对。')
