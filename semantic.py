"""Bounded, local vector search over explicitly selected knowledge or memory."""
from array import array
from contextlib import closing
import json
import math
import threading
from datetime import datetime, timedelta

import knowledge
import local_ai
import pulse

LOCK = threading.Lock()
BATCH = 24


def setup(db):
    db.execute('''CREATE TABLE IF NOT EXISTS vectors(
        kind TEXT, item INTEGER, model TEXT, vector BLOB, PRIMARY KEY(kind,item))''')
    for event in ['DELETE','UPDATE OF title']:
        db.execute(f'''CREATE TRIGGER IF NOT EXISTS memory_{event.split()[0]} AFTER {event} ON entries
            BEGIN DELETE FROM vectors WHERE kind='memory' AND item=old.id; END''')
    db.execute("""CREATE TRIGGER IF NOT EXISTS memory_metadata AFTER UPDATE OF project,category,owner ON entries
                  BEGIN DELETE FROM vectors WHERE kind='memory' AND item=old.id; END""")


def embed(texts):
    body=dict(model=local_ai.EMBED_MODEL,input=texts,keep_alive=0,options=dict(num_ctx=2048))
    with pulse.slot(local_ai.EMBED_MODEL),local_ai.endpoint('/api/embed',body,timeout=150) as response:
        values=json.load(response)['embeddings']
    if len(values)!=len(texts):
        raise ValueError('向量条数不一致')
    result=[]
    for row in values:
        norm=math.sqrt(sum(n*n for n in row))
        if not norm or not math.isfinite(norm):
            raise ValueError('无效向量')
        result.append(array('f',(n/norm for n in row)))
    return result


def _rows(db,scope,role=None,project=None):
    if scope=='memory':
        return list(db.execute("""SELECT id AS item,CASE category WHEN 'procedure' THEN '操作经验'
                WHEN 'episode' THEN '事件' WHEN 'project' THEN project ELSE '长期记忆' END AS title,
                owner AS location,title AS body FROM entries WHERE kind='memory'
                AND inactive=0 AND (expires=0 OR expires>CAST(strftime('%s','now') AS INTEGER))
                AND (? IS NULL OR owner='shared' OR owner=?)
                AND (? IS NULL OR category!='project' OR project=?) ORDER BY id DESC""",(role,role,project,project)))
    sql="""SELECT p.rowid AS item,s.title,p.location,p.body FROM passages p
           JOIN sources s ON p.source=s.id"""
    if scope=='all':
        return list(db.execute(sql+' ORDER BY s.id DESC,p.rowid'))
    return list(db.execute(sql+' WHERE s.id=? ORDER BY p.rowid',(int(scope),)))


def _cache(db,kind):
    return {r['item']:r['vector'] for r in db.execute(
        'SELECT item,vector FROM vectors WHERE kind=? AND model=?',(kind,local_ai.EMBED_MODEL))}


def resume(connect,role,project,period,now=None):
    if role not in ('jarvis','friday') or not isinstance(project,str) or len(project)>64:
        raise ValueError('请核对助理和项目。')
    if not project.strip():
        return '请在双助理工作台选择项目。请选择唯一项目名。'
    now=now or datetime.now()
    if period=='刚刚':
        start=now-timedelta(minutes=30)
        end=now+timedelta(seconds=1)
    else:
        start=(now-timedelta(days=1)).replace(hour=0,minute=0,second=0,microsecond=0) if period=='昨天' else datetime.strptime(period,'%Y-%m-%d')
        end=start+timedelta(days=1)
    with closing(connect()) as db:
        rows=list(db.execute("""SELECT id,title,reviewed FROM entries WHERE kind='memory'
            AND inactive=0 AND (expires=0 OR expires>CAST(strftime('%s','now') AS INTEGER))
            AND category='project' AND project=? AND owner IN ('shared',?)
            AND reviewed>=? AND reviewed<? ORDER BY reviewed DESC,id DESC LIMIT 5""",
            (project,role,start.timestamp(),min(end.timestamp(),now.timestamp()+1))))
        checkpoints=[]
        for row in db.execute('SELECT payload FROM agent_jobs'):
            task=json.loads(row[0])
            if task.get('role')!=role or task.get('project')!=project or task.get('status')=='cancelled':
                continue
            for key,step in task.get('checks',{}).items():
                at=step.get('at',0)
                if start.timestamp()<=at<end.timestamp() and at<=now.timestamp():
                    checkpoints.append((at,key,task['status']))
    lines=[f'记忆 #{r[0]} · {datetime.fromtimestamp(r[2]):%m-%d %H:%M} · {r[1]}' for r in rows]
    lines.extend(f'检查点 {datetime.fromtimestamp(t):%m-%d %H:%M} · {k} · {s}' for t,k,s in sorted(checkpoints,reverse=True)[:4])
    if not lines:
        return '该时段没有可核实的项目记录。要换一个日期吗？'
    return project+' · 本机时间\n'+'\n'.join(lines)+'\n请在工作台核对未完成步骤后手动恢复。'


def search(connect,scope,question='',limit=3,role=None,project=None):
    result=_search(connect,scope,question,limit,role,project)
    # Embedding runs outside the database lock. Recheck even on lexical fallback.
    if scope=='memory' and result['refs']:
        with closing(connect()) as db:
            current={r['item']:dict(r) for r in _rows(db,scope,role,project)}
        result['refs']=[r for r in result['refs'] if current.get(r['item'])==r]
    return result


def _search(connect,scope,question='',limit=3,role=None,project=None):
    """Each call can add one batch. An empty query builds the next batch only."""
    kind='memory' if scope=='memory' else 'passage'
    with LOCK:
        with closing(connect()) as db:
            rows=_rows(db,scope,role,project)
            cached=_cache(db,kind)
        lexical=[]
        if question and rows:
            if kind=='passage':
                lexical=knowledge.retrieve(connect,question,None if scope=='all' else scope)
            else:
                words=set(knowledge.tokens(question))
                for group in (('tuition','学费','教育费','yuran'),('deadline','截止','到期','tarikh akhir'),
                              ('commute','通勤','路程','perjalanan'),('classroom','课室','教室','bilik kuliah'),
                              ('assignment','作业','功课','tugasan'),('exam','考试','测验','peperiksaan')):
                    if any(t in question.lower() for t in group):
                        words.update(knowledge.tokens(' '.join(group)))
                scored=[(len(words.intersection(knowledge.tokens(r['body']))),r) for r in rows]
                lexical=[dict(r) for n,r in sorted(scored,key=lambda x:-x[0]) if n][:limit]
        key=lambda r:(r['title'],r['location'],r['body'])
        ranks={key(r):i for i,r in enumerate(lexical)}
        todo=[r for r in rows if r['item'] not in cached]
        todo.sort(key=lambda r:ranks.get(key(r),99))
        batch=todo[:BATCH]
        result=dict(total=len(rows),pending=len(todo),refs=lexical,mode='关键词')
        if not rows or (not batch and not question):
            return result
        try:
            if local_ai.status(local_ai.EMBED_MODEL)!='ready':
                return result
            texts=[r['title']+'\n'+r['body'] if kind=='passage' else r['body'] for r in batch]
            vectors=embed(([question] if question else [])+texts)
            query=vectors.pop(0) if question else None
            if batch:
                with closing(connect()) as db, db:
                    db.execute('BEGIN IMMEDIATE')
                    valid={r['item']:key(r) for r in _rows(db,scope,role,project)}
                    if any(valid.get(r['item'])!=key(r) for r in rows):
                        raise ValueError('资料已更新，请重新检索。')
                    for r,vector in zip(batch,vectors):
                        cached[r['item']]=vector.tobytes()
                        db.execute('INSERT OR REPLACE INTO vectors VALUES(?,?,?,?)',
                                   (kind,r['item'],local_ai.EMBED_MODEL,cached[r['item']]))
            result.update(mode='向量 + 关键词',pending=len(todo)-len(batch))
            if query is not None:
                hits=[]
                for r in rows:
                    rank=ranks.get(key(r))
                    vector=array('f',cached.get(r['item'],b''))
                    score=sum(a*b for a,b in zip(vector,query)) if len(vector)==len(query) else 0
                    if score>=.50 or rank is not None:
                        hits.append((score+(.15/(rank+1) if rank is not None else 0),r))
                result['refs']=[dict(r) for _,r in sorted(hits,key=lambda x:-x[0])[:limit]]
            return result
        except (KeyError,OSError,ValueError,TypeError):
            return result
