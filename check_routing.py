"""Local evaluation only. No desktop, reminders or command execution."""
import argparse
import collections
import json
from datetime import datetime
from pathlib import Path
import planner
import local_ai

root=Path(__file__).resolve().parent
cases=[line.split('\t') for line in (root/'routing_200.tsv').read_text(encoding='utf-8').splitlines()]
assert len(cases)==len(set(q for _,_,q in cases))==200
codes={'launch':'A','performance':'P','reminder':'R'}
cache=root/'.local-ai/agent-evaluation.jsonl'


def measure():
    cache.parent.mkdir(exist_ok=True)
    saved={json.loads(line)['text'] for line in cache.read_text(encoding='utf-8').splitlines()} if cache.exists() else set()
    with cache.open('a',encoding='utf-8') as f:
        for i,(_,expected,text) in enumerate(cases,1):
            if text in saved:
                continue
            try:
                calls=planner.native_calls(text,datetime.now(),timeout=420)
                actual=''.join(codes.get(planner.KINDS.get(c['function']['name']),'?') for c in calls)
            except (ValueError,TypeError,OSError,KeyError) as error:
                print('Stopped before case',i,type(error).__name__,flush=True)
                raise SystemExit(1)
            f.write(json.dumps(dict(text=text,actual=actual),ensure_ascii=False)+'\n')
            f.flush()
            if i%20==0:
                print(i,flush=True)


def check():
    counts=collections.defaultdict(collections.Counter)
    saved={r['text']:r['actual'] for r in map(json.loads,cache.read_text(encoding='utf8').splitlines())} if cache.exists() else {}
    for i,(group,expected,text) in enumerate(cases,1):
        decision=planner.screen(text)
        actual=decision['code']
        if expected!=actual:
            print(i,expected,actual,text)
        for g in (group,'total'):
            c=counts[g]
            c['cases']+=1
            c['routing']+=int(actual==expected)
            if text in saved:
                c['measured']+=1
                c['native']+=int(saved[text]==('' if expected in ('N','B','Q') else expected))
    for group,c in counts.items():
        print(group,dict(c))
    return counts['total']['routing']==len(cases)


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--native',action='store_true')
    parser.add_argument('--gpu',action='store_true',help='Dedicated local benchmark process only')
    args=parser.parse_args()
    if args.gpu:
        import os
        os.environ['JARVIS_GPU']='1'
        local_ai.HOST='127.0.0.1:11441'
        local_ai.BASE='http://'+local_ai.HOST
    if args.native:
        measure()
    else:
        raise SystemExit(0 if check() else 1)
