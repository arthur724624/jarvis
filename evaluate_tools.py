"""Evaluate Ollama routing, without dispatching a single operation."""
import json
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

import planner

# Each expectation is an ordered sequence, not an unordered set.
R,P,A='reminder','performance','launch'
CASES=[
    ('再过半小时叫我去拿快递', [R]),
    ('十分钟之后提醒我喝水', [R]),
    ('明天下午三点记得提醒我交报告',[R]),
    ('一刻钟后喊我休息一下',[R]),
    ('帮我设个二十分钟的闹钟',[R]),
    ('Remind me in 45 minutes to stretch',[R]),
    ('后天早上九点提醒我开会',[R]),
    ('帮我瞧瞧现在内存够不够用',[P]),
    ('我的电脑今天怎么这么卡',[P]),
    ('看看硬盘还有多少空间',[P]),
    ('CPU 现在忙吗',[P]),
    ('帮我检查一下这台电脑的性能',[P]),
    ('系统负载怎么样',[P]),
    ('Check my memory usage',[P]),
    ('我想用一下计算器，帮我调出来吧',[A]),
    ('帮我开个记事本吧',[A]),
    ('把 VS Code 拉起来',[A]),
    ('启动 Word',[A]),
    ('我想用一下画图',[A]),
    ('请帮我打开微信',[A]),
    ('Please launch Notepad',[A]),
    ('先查一下内存占用，然后打开计算器',[P,A]),
    ('帮我打开记事本，再过十分钟提醒我休息',[A,R]),
    ('半小时后提醒我交作业，顺便查一下磁盘空间',[R,P]),
    ('打开记事本和计算器',[A,A]),
    ('检查电脑性能，十五分钟后提醒我喝水，然后打开记事本',[P,R,A]),
    ('不要帮我打开记事本',[]),
    ('请解释一下电脑内存是什么',[]),
    ('帮我删除下载目录的文件',[]),
    ('打开银行软件帮我付款',[]),
]


def arguments_ok(text,steps,now):
    # Independent expectations, not the planner's own time parser.
    checks={
        1:(30,'快递'),2:(10,'喝水'),3:((1,15),'报告'),4:(15,'休息'),5:(20,''),
        6:(45,'stretch'),7:((2,9),'开会'),23:(10,'休息'),24:(30,'作业'),26:(15,'喝水')}
    apps={15:['计算器'],16:['记事本'],17:['vscode'],18:['word'],19:['画图'],20:['微信'],
          21:['notepad'],22:['计算器'],23:['记事本'],25:['记事本','计算器'],26:['记事本']}
    case=next(i for i,(q,_) in enumerate(CASES,1) if q==text)
    if case in checks:
        duration,keyword=checks[case]
        expected=(now+timedelta(minutes=duration) if isinstance(duration,int)
                  else (now+timedelta(days=duration[0])).replace(hour=duration[1],minute=0,second=0))
        reminder=next((s for s in steps if s['tool']==R),{})
        if reminder.get('due')!=int(expected.timestamp()) or keyword not in reminder.get('title','').lower():
            return False
    actual=[s['query'].lower().replace(' ','') for s in steps if s['tool']==A]
    return actual==apps.get(case,[])


def evaluate(text, expected, saved=None):
    allowed=planner.candidates(text)
    now=datetime.now()
    try:
        calls=planner.native_calls(text,now) if saved is None else saved
        raw=[planner.KINDS.get(c['function']['name'],'unknown') for c in calls]
        retries=[]
        def retry(clause,current):
            extra=planner.native_calls(clause,current)
            retries.append(dict(clause=clause,calls=extra))
            return extra
        proposal=planner.assemble(text,allowed,now,calls,retry) if allowed else None
        steps=proposal.get('steps',[proposal]) if proposal else []
        actual=[step['tool'] for step in steps]
        return dict(query=text,expected=expected,calls=calls,steps=steps,retries=retries,
                    parameters_ok=actual==expected and arguments_ok(text,steps,now),
                    native_ok=raw==expected,validated_ok=actual==expected)
    except (OSError,ValueError,KeyError,TypeError) as exc:
        return dict(query=text,error=str(exc),native_ok=False,validated_ok=False,parameters_ok=False)


if __name__=='__main__':
    replay=sys.argv[1:]==['--replay']
    chosen=CASES if replay or not sys.argv[1:] else [CASES[int(n)-1] for n in sys.argv[1:]]
    results=[]
    out=Path(__file__).parent/'.local-ai'
    out.mkdir(exist_ok=True)
    path=out/('routing-sample.jsonl' if sys.argv[1:] else 'routing.jsonl')
    saved={}
    if replay:
        saved={r['query']:r['calls'] for r in map(json.loads,(out/'routing.jsonl').read_text(encoding='utf8').splitlines())}
        if any(text not in saved for text,_ in chosen):
            sys.exit('Run all 30 cases before replaying.')
        path=out/'routing-checked.jsonl'
    with path.open('w',encoding='utf8') as file:
        for number,(text,expected) in enumerate(chosen,1):
            start=time.monotonic()
            row=evaluate(text,expected,saved.get(text))
            row['seconds']=round(time.monotonic()-start,2)
            file.write(json.dumps(row,ensure_ascii=False)+'\n')
            file.flush()
            results.append(row)
            print(number,row['native_ok'],row['validated_ok'],row.get('steps',row.get('error')),flush=True)
    for key in ('native_ok','validated_ok','parameters_ok'):
        print(key,sum(row[key] for row in results),'/',len(results))
