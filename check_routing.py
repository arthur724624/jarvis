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


def multi():
    """Compare tool order and report any missing fields without dispatch."""
    local_ai.start()
    if local_ai.status(local_ai.DEEP_MODEL)!='ready':
        raise SystemExit('Install the 4B model first.')
    total=correct=0
    for i,row in enumerate((root/'routing_extra.tsv').read_text(encoding='utf8').splitlines(),1):
        expected,text=row.split('\t')
        if len(expected)!=2:
            continue
        now=datetime.now()
        calls=planner.native_calls(text,now,timeout=200,model=local_ai.DEEP_MODEL)
        actual=''.join(codes.get(planner.KINDS.get(c['function']['name']),'?') for c in calls)
        proposal=planner.assemble(text,planner.candidates(text),now,calls,planner.native_calls)
        steps=(proposal or {}).get('steps',[])
        total+=1
        correct+=int(actual==expected)
        fields=[('title' if not s.get('title') else 'time') for s in steps
                if s['tool']=='reminder' and not(s.get('title') and s.get('due'))]
        print(i,expected,actual or '-',steps,'missing',fields,flush=True)
    print('4B native tool order',correct,'/',total)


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
    extra=[s.split('\t') for s in (root/'routing_extra.tsv').read_text(encoding='utf8').splitlines()]
    assert len(extra)==len({q for c,q in extra})==50 and not {q for c,q in extra}.intersection(q for _,_,q in cases)
    missed=[(i,c,planner.screen(q)['code']) for i,(c,q) in enumerate(extra,1) if planner.screen(q)['code']!=c]
    print('Additional routing cases:',len(extra)-len(missed),'/',len(extra),'mismatches',missed)
    return not missed and counts['total']['routing']==len(cases)


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--native',action='store_true')
    parser.add_argument('--multi',action='store_true',help='Check 4B on additional multi-step requests')
    parser.add_argument('--gpu',action='store_true',help='Dedicated local benchmark process only')
    args=parser.parse_args()
    if args.gpu:
        import os
        os.environ['JARVIS_GPU']='1'
        local_ai.HOST='127.0.0.1:11441'
        local_ai.BASE='http://'+local_ai.HOST
    if args.multi:
        multi()
    elif args.native:
        measure()
    else:
        raise SystemExit(0 if check() else 1)
