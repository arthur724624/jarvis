"""Opt-in local feedback. No prompts, output text or labels supplied by the model."""
import time
import re
import hashlib
from contextlib import closing

STYLES={'short':'先给结论，精简为三句话以内。','steps':'按步骤说明并给出一个检查结果的方法。','detail':'解释依据、假设和一个具体例子。'}
MAX_AGE=90*86400


def setup(db):
    db.execute('''CREATE TABLE IF NOT EXISTS feedback_v1(
        seq INTEGER PRIMARY KEY AUTOINCREMENT,job TEXT,previous TEXT,chosen TEXT,stamp INTEGER)''')
    db.execute('CREATE TABLE IF NOT EXISTS adaptation(enabled INTEGER PRIMARY KEY CHECK(enabled=1))')
    db.execute('''CREATE TABLE IF NOT EXISTS outcomes(
        job TEXT PRIMARY KEY,role TEXT,topic TEXT,mode TEXT,verified INTEGER,rating TEXT,stamp INTEGER)''')
    db.execute('''CREATE TABLE IF NOT EXISTS method_sources(
        job TEXT PRIMARY KEY,item INTEGER NOT NULL,revision INTEGER NOT NULL)''')
    db.execute('CREATE INDEX IF NOT EXISTS method_lookup ON method_sources(item)')
    db.execute('''CREATE TRIGGER IF NOT EXISTS forget_method AFTER DELETE ON entries
                  BEGIN DELETE FROM method_sources WHERE item=old.id; END''')
    db.execute('''CREATE TRIGGER IF NOT EXISTS revise_method AFTER UPDATE OF revision ON entries
                  WHEN new.kind='memory' AND new.revision!=old.revision
                  BEGIN DELETE FROM method_sources WHERE item=old.id; END''')


def topic(text):
    for name,pattern in [('编程','代码|函数|项目|debug|python|程序|开发|react|code'),
                         ('规划','安排|规划|时间|任务|课表|日程|计划|考试|schedule'),
                         ('系统','电脑|性能|内存|系统|cpu|磁盘|安全|诊断')]:
        if re.search(pattern,text,re.I):
            return name
    return '通用'


def enabled(db):
    return bool(db.execute('SELECT 1 FROM adaptation').fetchone())


def method_votes(db,role,text):
    if not enabled(db):
        return {}
    # One method per job only. An answer rating is a tie-breaker, never verification.
    rows=db.execute("""SELECT s.item,sum(CASE WHEN o.rating='good' THEN 1 ELSE -1 END)
        FROM method_sources s JOIN outcomes o USING(job)
        JOIN entries e ON e.id=s.item AND e.revision=s.revision
        WHERE o.role=? AND o.topic=? AND o.rating IN ('good','bad') AND o.stamp BETWEEN ? AND ?
        GROUP BY s.item""",(role,topic(text),int(time.time())-MAX_AGE,int(time.time())))
    return dict(rows)


def save(connect,job,rating=None):
    if not connect or job['status'] not in ('done','partial','failed'):
        return
    if rating is not None and rating not in (*STYLES,'good','bad'):
        raise ValueError('请选择反馈类型。')
    with closing(connect()) as db,db:
        db.execute('BEGIN IMMEDIATE')
        if not enabled(db):
            if rating is not None:
                raise ValueError('请先在工作台开启本机学习。')
            return
        # An answer alone is not evidence of success.
        result=0 if job['status']!='done' else 1 if job['kind'] in ('timetable','builder') else None
        if rating is None and db.execute('SELECT 1 FROM outcomes WHERE job=? AND rating IS NOT NULL',(job['id'],)).fetchone():
            db.execute('UPDATE outcomes SET verified=? WHERE job=?',(result,job['id']))
            return
        if rating is not None:
            old=db.execute('SELECT rating FROM outcomes WHERE job=?',(job['id'],)).fetchone()
            if not old or old[0]!=rating:
                db.execute('INSERT INTO feedback_v1(job,previous,chosen,stamp) VALUES(?,?,?,?)',
                           (job['id'],old[0] if old else None,rating,int(time.time())))
        db.execute('INSERT OR REPLACE INTO outcomes VALUES(?,?,?,?,?,?,?)',
                   (job['id'],job['role'],topic(job['text']),job['mode'],result,rating,int(time.time())))
        sources=job.get('sources',[])
        if len(sources)==1 and job.get('share') and job['kind'] in ('workflow','analysis'):
            source=sources[0]
            db.execute("""INSERT OR REPLACE INTO method_sources
                SELECT ?,id,revision FROM entries WHERE id=? AND revision=? AND kind='memory'
                AND owner IN ('shared',?) AND (category='procedure' OR (category='project' AND project=?))""",
                (job['id'],source['id'],source['revision'],job['role'],job.get('project','')))
        db.execute('DELETE FROM outcomes WHERE rowid NOT IN (SELECT rowid FROM outcomes ORDER BY rowid DESC LIMIT 200)')
        db.execute('DELETE FROM method_sources WHERE job NOT IN (SELECT job FROM outcomes)')
        db.execute('DELETE FROM feedback_v1 WHERE job NOT IN (SELECT job FROM outcomes) OR seq NOT IN '
                   '(SELECT seq FROM feedback_v1 ORDER BY seq DESC LIMIT 200)')


def group_version(db,role,category):
    current=[tuple(r) for r in db.execute('SELECT * FROM outcomes WHERE role=? AND topic=? ORDER BY rowid',(role,category))]
    return hashlib.sha256(repr(current).encode()).hexdigest() if current else None


def read(db,role,category):
    now=int(time.time())
    rows=list(db.execute('SELECT mode,verified,rating FROM outcomes WHERE role=? AND topic=? AND stamp BETWEEN ? AND ? ORDER BY rowid DESC LIMIT 20',
                         (role,category,now-MAX_AGE,now)))
    styles=[s for _,_,s in rows if s in STYLES]
    preferred=max(styles,key=styles.count) if styles else None
    votes=[vote for mode,_,vote in rows if mode=='fast' and vote in ('good','bad')][:5]
    deepen=len(votes)>=2 and votes.count('bad')>len(votes)/2
    failures=sum(ok==0 for _,ok,_ in rows)
    return dict(role=role,topic=category,count=len(rows),failures=failures,verified=sum(ok==1 for _,ok,_ in rows),
                style=STYLES.get(preferred,''),deepen=deepen,
                hint=('同类任务近期多次未完成，先列出必要条件和缺失依据。' if failures>=2 else ''))


def advice(connect,role,text):
    if connect:
        with closing(connect()) as db:
            if enabled(db):
                return read(db,role,topic(text))
    return {}


def handle(connect,d):
    op=d.get('op','status')
    with closing(connect()) as db,db:
        db.execute('BEGIN IMMEDIATE' if op!='status' else 'BEGIN')
        if op in ('on','off','clear','undo','forget'):
            if d.get('confirmed') is not True:
                raise ValueError('请确认学习设置。')
            if op=='on':
                db.execute('INSERT OR IGNORE INTO adaptation VALUES(1)')
            if op=='off':
                db.execute('DELETE FROM adaptation')
            if op=='clear':
                db.execute('DELETE FROM outcomes')
                db.execute('DELETE FROM feedback_v1')
                db.execute('DELETE FROM method_sources')
            if op=='forget':
                pair=d.get('role'),d.get('topic')
                if not all(isinstance(v,str) for v in pair) or not d.get('version') or group_version(db,*pair)!=d['version']:
                    raise ValueError('这组学习记录已改变，请重新查看。')
                for table in ('method_sources','feedback_v1'):
                    db.execute(f'DELETE FROM {table} WHERE job IN (SELECT job FROM outcomes WHERE role=? AND topic=?)',pair)
                db.execute('DELETE FROM outcomes WHERE role=? AND topic=?',pair)
            if op=='undo':
                row=db.execute('SELECT seq,job,previous,chosen FROM feedback_v1 ORDER BY seq DESC LIMIT 1').fetchone()
                if not row or type(d.get('version')) is not int or row[0]!=d['version']:
                    raise ValueError('反馈版本已改变，请重新查看。')
                if not db.execute('UPDATE outcomes SET rating=? WHERE job=? AND rating=?',(row[2],row[1],row[3])).rowcount:
                    raise ValueError('反馈已改变，未回退。')
                db.execute('DELETE FROM feedback_v1 WHERE seq=?',(row[0],))
        elif op!='status':
            raise ValueError('无此设置。')
        pairs=db.execute('SELECT DISTINCT role,topic FROM outcomes').fetchall()
        last=db.execute('SELECT seq,role,topic,previous,chosen FROM feedback_v1 JOIN outcomes USING(job) ORDER BY seq DESC LIMIT 1').fetchone()
        return dict(enabled=enabled(db),groups=[dict(read(db,*pair),version=group_version(db,*pair)) for pair in pairs],undo=dict(last) if last else None)
