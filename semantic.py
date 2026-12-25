"""Bounded, local vector search over explicitly selected knowledge or memory."""
from array import array
from contextlib import closing
import json
import math
import threading

import knowledge
import local_ai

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
    with local_ai.endpoint('/api/embed',body,timeout=150) as response:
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


def search(connect,scope,question='',limit=3,role=None,project=None):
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
