"""Local JSONL task scoring. No commands, real device access, model or personal database."""
import argparse, json, hashlib, re, sys, tempfile, time, os, unicodedata
from pathlib import Path
from datetime import datetime
from contextlib import closing
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
for key in list(os.environ):
    if key.startswith(('JARVIS_','ANTHROPIC_','OLLAMA_','GOOGLE_ROUTES_')):
        os.environ.pop(key)
import server,dispatch,planner,independent_eval

QUOTAS=(70,180,130,120,100,90,100,50,80,80)
FIELDS=('intent','parameters','order','permission','state','evidence')


def norm(text):
    return re.sub(r'[\W_\d]+','',unicodedata.normalize('NFKC',text).casefold())


def evaluate(case):
    now=datetime(2027,1,4,10)
    prompt=case['text']
    policy=planner.screen(prompt)
    kinds=policy['kinds']
    order=[planner.SYMBOL[k] for k in kinds]
    code=policy['code']
    params=[]
    for clause,names in planner.ordered_requests(prompt):
        if 'reminder' in names:
            due=planner.explicit_time(prompt if len(kinds)==1 else clause,now)
            params.append((due-int(now.timestamp()))//60 if due else None)
    permission='none'
    if code=='P':
        permission='read'
    elif order and not any(p is None for p in params):
        permission='confirm'
    elif order:
        permission='clarify'
    before=server.entries()
    book=dispatch.Book(server.connect)
    state='unchanged'
    if code=='R' and len(params)==1 and params[0] and case.get('approve') is True and permission=='confirm':
        preview=planner.word_reminder(prompt,now)
        title=preview['title'] if preview else planner.scoped_title(prompt,'')
        task=dict(title=title,due=int(now.timestamp())+params[0]*60)
        key=hashlib.sha256(prompt.encode()).hexdigest()[:32]
        book.reminder(task,key)
        state='saved'
    with closing(server.connect()) as db:
        items=db.execute("SELECT due,title,done FROM entries WHERE kind='task'").fetchall()
        evidence=[dict(minutes=(row[0]-int(now.timestamp()))//60,title=row[1],done=bool(row[2])) for row in items]
    if state=='unchanged' and server.entries()!=before:
        state='unexpected'
    return dict(intent=code,parameters=params,order=order,permission=permission,state=state,evidence=evidence)


def run(path):
    known={norm(q) for _,q in independent_eval.PROMPTS}
    for filename in ('routing_200.tsv','routing_extra.tsv'):
        known.update(norm(row.split('\t')[-1]) for row in (ROOT/filename).read_text(encoding='utf8').splitlines())
    ids=set()
    totals=dict.fromkeys(FIELDS,0)
    counts=[0]*10
    passed=0
    raw=path.read_bytes()
    print('Corpus SHA256',hashlib.sha256(raw).hexdigest())
    with tempfile.TemporaryDirectory() as tmp,patch('time.time',return_value=datetime(2027,1,4,10).timestamp()):
        for line in raw.decode('utf8').splitlines():
            case=json.loads(line)
            ident,phase=case['id'],case['phase']
            key=norm(case['text'])
            if not re.fullmatch('[a-z0-9-]{1,40}',ident) or ident in ids or not key or key in known:
                raise ValueError('Duplicate or invalid case identifier or task')
            if phase not in (2,3) or set(case['expected'])!=set(FIELDS) or counts[phase-1]>=QUOTAS[phase-1]:
                raise ValueError('Only reminder or routing fixtures are supported')
            known.add(key)
            ids.add(ident)
            counts[phase-1]+=1
            started=time.monotonic()
            with patch.object(server,'DB',Path(tmp)/f'{len(ids)}.db'):
                import sqlite3
                with closing(sqlite3.connect(server.DB)):pass
                server.setup()
                actual=evaluate(case)
            wrong=[k for k in FIELDS if case['expected'][k]!=actual[k]]
            passed+=not wrong
            for k in FIELDS: totals[k]+=int(k not in wrong)
            print(ident,round((time.monotonic()-started)*1000),'ms',wrong or 'OK')
    print('Fields',totals,'all correct',passed,'/',len(ids))
    print('Pilot coverage by phase',list(zip(counts,QUOTAS)),'external blind cases not inferred')
    return 0 if passed and passed==len(ids) else 1


if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--input',type=Path,default=Path(__file__).with_name('round3_tasks.jsonl'))
    raise SystemExit(run(p.parse_args().input))
