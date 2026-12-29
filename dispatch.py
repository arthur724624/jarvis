"""One-shot local deadline proposals. No model output or arbitrary tools."""
from contextlib import closing
from datetime import datetime, timezone, timedelta
import re
import json
import hashlib
import secrets
import threading
import time

KL=timezone(timedelta(hours=8),'Asia/Kuala_Lumpur')
import availability
import planner
import unicodedata

REQUEST=re.compile(r'明天(?P<clock>[^,前]{1,20})前(?:要)?(?:提交|交|完成)(?P<title>[\w .+#-]{1,60}?)'
                   r',?(?:还要做|还需|需要)(?P<duration>[^,]{1,22}?),?(?:请)?帮我安排并提醒')


def parse(text,now):
    error='请明确明天的时段、截止时间、任务和剩余工时，例如明天上午十一点前交报告，需要45分钟，帮我安排并提醒。'
    normalized=unicodedata.normalize('NFKC',text).strip().rstrip('。.!！')
    m=REQUEST.fullmatch(re.sub(r'\s*([,前])\s*',r'\1',normalized))
    if not m or re.search(r'不要|取消|算了|别|无需|不用|不对|改成|改为|忽略|翻译|例如|示例',normalized):
        raise ValueError(error)
    raw=re.sub(r'\s+','',m['clock'])
    duration=re.sub(r'\s+','',m['duration'])
    clock=planner.CLOCK.fullmatch('明天'+raw)
    title=m['title'].strip()
    if not clock or not title or not re.search(r'\w',title) or re.search(r'十十|百百|十百',raw+duration):
        raise ValueError(error)
    period=clock['period']
    hour=planner.number(clock['hour'])
    if not period and (not clock['digital'] or not re.match(r'^\d\d:',raw)):
        raise ValueError(error)
    if (period in ('中午','午夜') and hour!=12) or (period=='上午' and hour==12):
        raise ValueError(error)
    end=planner._clock_time(clock,now)
    seconds=planner._duration(duration)
    if not end or not seconds or seconds%60 or not 60<=seconds<=43200:
        raise ValueError(error)
    return '开始完成'+title,end,int(seconds//60)


def occupied(db):
    return db.execute("SELECT * FROM entries WHERE kind='task' AND done=0 AND due IS NOT NULL")


def stamp(epoch):
    return datetime.fromtimestamp(epoch,KL).strftime('%Y-%m-%d %H:%M')


class Permits:
    """Anti-replay for controller-confirmed actions, never an alternative to tool validation."""
    def __init__(self):
        self.lock=threading.Lock()
        self.pending={}

    @staticmethod
    def fingerprint(route,payload):
        data=json.dumps([route,payload],sort_keys=True,allow_nan=False,separators=(',',':'))
        if len(data)>64000:
            raise ValueError('操作内容过长。')
        return hashlib.sha256(data.encode()).digest()

    def issue(self,route,payload):
        if not isinstance(payload,dict) or payload.get('confirmed') is not True or 'ticket' in payload:
            raise ValueError('缺少有效确认。')
        if not (route=='desktop' and payload.get('op')=='execute' and isinstance(payload.get('step'),dict)
                or route=='action' and isinstance(payload.get('name'),str)
                or route=='home' and payload.get('op') in ('turn_on','turn_off')):
            raise ValueError('未授权的工具。')
        key=secrets.token_urlsafe(24)
        with self.lock:
            now=time.monotonic()
            self.pending={k:v for k,v in self.pending.items() if v[0]>now}
            if len(self.pending)>=64:
                raise ValueError('待确认请求过多。')
            self.pending[key]=(now+60,self.fingerprint(route,payload))
        return key

    def consume(self,route,payload):
        body=payload.copy()
        key=body.pop('ticket',None)
        with self.lock:
            found=self.pending.pop(key,None) if isinstance(key,str) else None
            if not found or found[0]<=time.monotonic() or self.fingerprint(route,body)!=found[1]:
                raise ValueError('确认已过期、已使用或内容变更，请重新核对。')
            return found


def setup(db):
    db.execute("""CREATE TABLE IF NOT EXISTS operations_v1(
        opid TEXT PRIMARY KEY, route TEXT, digest BLOB, expires INTEGER,
        state TEXT, entry INTEGER, due INTEGER, created INTEGER)""")
    db.execute("CREATE INDEX IF NOT EXISTS operation_args ON operations_v1(digest,state)")
    db.execute("""CREATE TABLE IF NOT EXISTS step_links_v1(
        task TEXT, position INTEGER, opid TEXT, PRIMARY KEY(task,position))""")
    db.execute("""CREATE TABLE IF NOT EXISTS stopped_v1(task TEXT PRIMARY KEY, stamp INTEGER)""")
    db.execute("""CREATE TABLE IF NOT EXISTS effect_receipts(
        opid TEXT PRIMARY KEY, version INTEGER NOT NULL, target BLOB NOT NULL)""")
    # Legacy deadline records did not store the actual title digest separately.
    # A matching row number and clock alone are insufficient evidence.
    # A repeating reminder moves on after each notice, so version 3 compares the time that was written.
    for key,version,target,title,due,done,repeat,*fields in db.execute("""SELECT o.opid,r.version,r.target,e.title,o.due,e.done,
          e.repeat,e.progress,e.effort,e.travel,e.buffer
          FROM operations_v1 o LEFT JOIN effect_receipts r ON o.opid=r.opid
          LEFT JOIN entries e ON o.entry=e.id AND e.kind='task' AND (o.due=e.due OR r.version=3 AND e.due>o.due)
          WHERE o.state='committed'""").fetchall():
        expected=[title,due,False]+(fields if version in (2,3) else [])+([repeat] if version==3 else [])
        valid=version in (1,2,3) and title and done==0 and target==Permits.fingerprint('entry',expected)
        db.execute("UPDATE operations_v1 SET state=? WHERE opid=?",('reconciled' if valid else 'unknown',key))


def receipt(db,key,title,due,fields=(0,0,0,0),repeat=''):
    db.execute('INSERT INTO effect_receipts VALUES(?,?,?)',
               (key,3 if repeat else 2,Permits.fingerprint('entry',[title,due,False,*fields]+([repeat] if repeat else []))))


def require_resolved(db,digest):
    if db.execute("SELECT 1 FROM operations_v1 WHERE state='unknown' AND digest=?",(digest,)).fetchone():
        raise ValueError('存在未核实记录，请先查看待办和操作状态，不要重复写入。')


def task_key(task):
    if not isinstance(task,str) or not re.fullmatch('[a-f0-9]{32}',task):
        raise ValueError('无效任务编号。')
    return hashlib.sha256(task.encode()).hexdigest()


def stop_task(connect,task):
    with closing(connect()) as db,db:
        db.execute('INSERT OR IGNORE INTO stopped_v1 VALUES(?,?)',(task_key(task),int(time.time())))


def link(db,task,position,key):
    if task is None and position is None:
        return
    task=task_key(task)
    if type(position) is not int or not 0<=position<200:
        raise ValueError('无效任务步骤。')
    if db.execute('SELECT 1 FROM stopped_v1 WHERE task=?',(task,)).fetchone():
        raise ValueError('任务已停止。')
    if not db.execute('INSERT OR IGNORE INTO step_links_v1 VALUES(?,?,?)',(task,position,key)).rowcount:
        raise ValueError('步骤已提交，请核对结果，不重复执行。')


def effect_digest(route,payload):
    body={k:v for k,v in payload.items() if k not in ('task','position','ticket')}
    if route=='action' and isinstance(body.get('name'),str) and body['name'].startswith('light:'):
        parts=body['name'].split(':')
        if len(parts)==3:
            return effect_digest('home',dict(device=parts[1],op=parts[2],confirmed=True))
    if route=='home' and body.get('level') is None:
        body.pop('level',None)
    return Permits.fingerprint(route,body)


def effect_keys(route,payload):
    """Also find pre-upgrade light and null-brightness journal entries."""
    keys={effect_digest(route,payload)}
    if route=='action' and str(payload.get('name','')).startswith('light:'):
        parts=payload['name'].split(':')
        if len(parts)==3:
            return effect_keys('home',dict(device=parts[1],op=parts[2],confirmed=True))
    if route=='home' and payload.get('level') is None and isinstance(payload.get('device'),str):
        op,device=payload.get('op'),payload['device']
        keys.add(Permits.fingerprint('home',dict(op=op,device=device,level=None,confirmed=True)))
        keys.add(Permits.fingerprint('action',dict(name=f'light:{device}:{op}',confirmed=True)))
    return keys


def uncertain(db,route,payload):
    for digest in effect_keys(route,payload):
        row=db.execute("SELECT opid FROM operations_v1 WHERE digest=? AND state='unknown'",(digest,)).fetchone()
        if row:
            return row


def unresolved(connect,route,payload,ack=None):
    if not isinstance(payload,dict):
        raise ValueError('操作内容无效。')
    with closing(connect()) as db,db:
        row=uncertain(db,route,payload)
        if not row:
            return None
        if row[0]!=ack:
            return row[0]
        if row[0] in active:
            raise ValueError('操作仍在执行，请等待。')
        db.execute("UPDATE operations_v1 SET state='acknowledged' WHERE opid=? AND state='unknown'",(ack,))
    return 'reviewed'


active=set()


def review(connect,data):
    """Local, explicit acknowledgement only. No callback or execution path."""
    with closing(connect()) as db,db:
        if 'ack' in data:
            key=data['ack']
            if data.get('confirmed') is not True or not isinstance(key,str) or not re.fullmatch('[a-f0-9]{64}',key):
                raise ValueError('请先人工核对结果。')
            db.execute('BEGIN IMMEDIATE')
            if key in active or not db.execute("""UPDATE operations_v1 SET state='acknowledged'
                    WHERE opid=? AND state='unknown'""",(key,)).rowcount:
                raise ValueError('状态已变化或仍在执行，请刷新。')
        return dict(items=[dict(id=k,route=r,created=stamp(t),due=stamp(d) if d else None,entry=entry)
                           for k,r,t,d,entry in db.execute("""SELECT opid,route,created,due,entry FROM operations_v1
                           WHERE state='unknown' ORDER BY created DESC LIMIT 50""") if k not in active])


def study_write(connect,body,expiry,fn):
    permit=Permits()
    key=permit.issue('home',body)
    _,fingerprint=permit.pending[key]
    permit.pending[key]=(expiry,fingerprint)
    return execute(connect,permit,'home',dict(body,ticket=key),fn)


def execute(connect,permits,route,data,fn):
    expires,_=permits.consume(route,data)
    fingerprint=effect_digest(route,data)
    key=hashlib.sha256(data['ticket'].encode()).hexdigest()
    active.add(key)
    try:
        return _execute(connect,key,expires,fingerprint,route,data,fn)
    finally:
        active.discard(key)


def _execute(connect,key,expires,fingerprint,route,data,fn):
    with closing(connect()) as db,db:
        db.execute('BEGIN IMMEDIATE')
        if expires<=time.monotonic():
            raise ValueError('授权已过期。')
        if db.execute("SELECT 1 FROM operations_v1 WHERE opid=?",(key,)).fetchone() or uncertain(db,route,data):
            raise ValueError('存在未核实的操作，请先在诊断中核对，禁止重复执行。')
        link(db,data.get('task'),data.get('position'),key)
        db.execute("INSERT INTO operations_v1 VALUES(?,?,?,?,'unknown',NULL,NULL,?)",
                   (key,route,fingerprint,int(time.time()+expires-time.monotonic()),int(time.time())))
    if expires<=time.monotonic():
        with closing(connect()) as db,db:
            db.execute("UPDATE operations_v1 SET state='expired' WHERE opid=?",(key,))
        raise ValueError('授权已过期。')
    if data.get('task') is not None:
        with closing(connect()) as db,db:
            stopped=db.execute('SELECT 1 FROM stopped_v1 WHERE task=?',(task_key(data['task']),)).fetchone()
            if stopped:
                db.execute("UPDATE operations_v1 SET state='cancelled' WHERE opid=?",(key,))
        if stopped:
            raise ValueError('任务已停止。')
    result=fn(data)
    state='verified' if result.get('verified') is True else 'unknown' if route=='home' or result.get('verified') is False else 'sent'
    with closing(connect()) as db,db:
        db.execute("UPDATE operations_v1 SET state=? WHERE opid=?",(state,key))
    return result


class Book:
    def __init__(self,connect):
        self.connect=connect
        self.lock=threading.Lock()
        self.pending=None
        self.quotes={}

    @staticmethod
    def reminder_fields(item):
        return (item.get('title'),item.get('due'),*(item.get(k,0) for k in ('progress','effort','travel','buffer')),item.get('repeat') or '')

    def quote(self,item,project,proof=None,prior=None,operation=None):
        if not isinstance(project,str) or len(project)>64 or not isinstance(item,dict):
            raise ValueError('请核对项目和提醒。')
        if type(item.get('due'))!=int or not isinstance(item.get('title'),str) or not 0<len(item['title'].strip())<=240:
            raise ValueError('请核对时间与标题。')
        if (item.get('repeat') or '') not in ('',*planner.REPEATS):
            raise ValueError('重复方式仅支持每天或每周。')
        with self.lock:
            now=time.monotonic()
            self.quotes={k:v for k,v in self.quotes.items() if v[0]>now}
            if prior is not None:
                previous=self.quotes.get(prior) if isinstance(prior,str) else None
                if not previous or previous[1]!=project:raise ValueError('旧预览已失效。')
                del self.quotes[prior]
                operation=previous[4]
            if len(self.quotes)>=128:raise ValueError('预览过多，请稍后再试。')
            ticket=secrets.token_hex(16)
            self.quotes[ticket]=(now+300,project,self.reminder_fields(item),proof,operation or ticket)
            return ticket

    def commit_quote(self,item,ticket,project,now,task=None,position=None):
        import planner
        with self.lock:
            row=self.quotes.get(ticket) if isinstance(ticket,str) else None
            if not row or row[0]<=time.monotonic() or project!=row[1] or self.reminder_fields(item)!=row[2]:
                raise ValueError('提醒预览已失效或内容不同，请重新核对。')
            if row[3]:planner.verify(row[3],item,now)
            self.reminder(item,row[4],expiry=row[0],task=task,position=position)

    def cancel(self,key):
        with self.lock:
            if self.pending and key==self.pending[0]:
                self.pending=None
        return dict(text='已取消。')

    def voice_action(self,name,action,expiry):
        if name not in ('notepad','calculator') or time.monotonic()>=expiry:
            raise ValueError('授权无效或过期。')
        permits=Permits()
        body=dict(name=name,confirmed=True)
        key=permits.issue('action',body)
        permits.pending[key]=(expiry,permits.pending[key][1])
        return execute(self.connect,permits,'action',dict(body,ticket=key),
                       lambda data:dict(text=action(data['name'])))

    def reminder(self,item,operation,expiry=None,task=None,position=None):
        title,due=item['title'],item['due']
        if not isinstance(title,str) or not 1<=len(title.strip())<=240 or type(due) is not int or not 0<due<4102444800:
            raise ValueError('提醒内容或时间无效。')
        title=title.strip()
        if not isinstance(operation,str) or not re.fullmatch(r'[0-9a-f]{32}',operation):
            raise ValueError('无效的操作编号。')
        key=hashlib.sha256(operation.encode()).hexdigest()
        fields=[item.get(k,0) for k in ('progress','effort','travel','buffer')]
        if any(type(v) is not int or not 0<=v<=limit for v,limit in zip(fields,(100,30000,1440,240))):
            raise ValueError('请核对进度、工时和通勤。')
        repeat=item.get('repeat') or ''
        if repeat not in ('',*planner.REPEATS):
            raise ValueError('重复方式仅支持每天或每周。')
        digest=Permits.fingerprint('reminder',[title,due]+(fields if any(fields) else [])+([repeat] if repeat else []))
        with closing(self.connect()) as db,db:
            db.execute('BEGIN IMMEDIATE')
            require_resolved(db,digest)
            old=db.execute("SELECT digest,entry FROM operations_v1 WHERE opid=?",(key,)).fetchone()
            if old:
                if old[0]!=digest:
                    raise ValueError('操作编号已用于不同提醒。')
                ident=old[1]
            else:
                if due<=time.time() or (expiry is not None and time.monotonic()>=expiry):
                    raise ValueError('提醒或确认时间已过。')
                link(db,task,position,key)
                receipt(db,key,title,due,fields,repeat)
                present=db.execute("SELECT id,progress,effort,travel,buffer,repeat FROM entries WHERE kind='task' AND title=? AND due=? AND done=0",(title,due)).fetchone()
                if present and list(present[1:])!=[*fields,repeat]:
                    raise ValueError('已有同名同时间提醒，但安排不同，请在待办中核对。')
                ident=present[0] if present else db.execute("""INSERT INTO entries(kind,title,due,progress,effort,travel,buffer,repeat)
                    VALUES('task',?,?,?,?,?,?,?)""",(title,due,*fields,repeat)).lastrowid
                expires=int(time.time()+expiry-time.monotonic()) if expiry is not None else None
                db.execute("INSERT INTO operations_v1 VALUES(?,'reminder',?,?,'committed',?,?,?)",
                           (key,digest,expires,ident,due,int(time.time())))
        self.settle(key,ident,title,due,fields,repeat)
        return dict(text='已核对提醒。')

    def preview(self,text):
        with self.lock,closing(self.connect()) as db:
            self.pending=None
            now=datetime.now(KL)
            title,deadline,minutes=parse(text,now)
            digest=Permits.fingerprint('deadline',[title,deadline,minutes])
            require_resolved(db,digest)
            if db.execute("""SELECT 1 FROM operations_v1 o JOIN entries e ON e.id=o.entry
                    WHERE o.digest=? AND e.title=? AND e.due=o.due AND e.kind='task'""",(digest,title)).fetchone():
                return dict(text='已有相同提醒，不重复创建。')
            candidates=list(occupied(db))
            # Legacy reminders have no journal. Recognise the original candidate first.
            if any(r['title']==title and r['due']==deadline-minutes*60 for r in candidates):
                return dict(text='已有相同提醒，不重复创建。')
            due,end=availability.latest(candidates,now.timestamp(),deadline,minutes)
            if db.execute("SELECT id FROM entries WHERE kind='task' AND title=? AND due=?",(title,due)).fetchone():
                return dict(text='已有相同提醒，不重复创建。')
            token=secrets.token_urlsafe(24)
            self.pending=(token,time.monotonic()+60,title,due,end,digest)
            note='原时段有冲突，已提前，请确认新时段。' if end!=deadline else ''
            return dict(id=token,title=title,due=due,end=end,deadline=deadline,
                        text=f'{note}{title} · {stamp(due)} 至 {stamp(end)} Asia/Kuala_Lumpur。'
                             f'工时 {minutes} 分钟，截止 {stamp(deadline)}。60 秒内确认添加开始提醒。')

    @staticmethod
    def free(db,start,end):
        if start<=time.time() or availability.windows(occupied(db),start,end)[0]:
            raise ValueError('时间已过或新增冲突，请重新预览。')

    def approve(self,key):
        with self.lock:
            if not self.pending or self.pending[0]!=key:
                raise ValueError('确认无效，请检查待办。')
            _,expiry,title,due,end,digest=self.pending
            self.pending=None
            with closing(self.connect()) as db,db:
                db.execute('BEGIN IMMEDIATE')
                if time.monotonic()>=expiry:
                    raise ValueError('确认已过期。')
                self.free(db,due,end)
                require_resolved(db,digest)
                opid=hashlib.sha256(key.encode()).hexdigest()
                receipt(db,opid,title,due)
                ident=db.execute("INSERT INTO entries(kind,title,due) VALUES('task',?,?)",(title,due)).lastrowid
                db.execute("INSERT INTO operations_v1 VALUES(?,'deadline',?,?,'committed',?,?,?)",
                           (opid,digest,int(time.time()+expiry-time.monotonic()),ident,due,int(time.time())))
            return self.settle(opid,ident,title,due)

    def settle(self,opid,*entry):
        """Read the entry back. What reads back differently is listed for a check by hand and is not written again."""
        try:
            result=self.verify(*entry)
        except ValueError:
            with closing(self.connect()) as db,db:
                # A result that was verified earlier stays so: the user may have edited the entry since.
                db.execute("UPDATE operations_v1 SET state='unknown' WHERE opid=? AND state='committed'",(opid,))
            raise
        with closing(self.connect()) as db,db:
            db.execute("UPDATE operations_v1 SET state='verified' WHERE opid=?",(opid,))
        return result

    def verify(self,ident,title,due,fields=(0,0,0,0),repeat=''):
        with closing(self.connect()) as db:
            row=db.execute("SELECT title,due,progress,effort,travel,buffer,repeat FROM entries WHERE id=? AND kind='task' AND done=0",(ident,)).fetchone()
            if not row or tuple(row)!=(title,due,*fields,repeat):
                raise ValueError('结果未知，请检查待办，不要重试。')
        return dict(text=f'已添加并读回核对开始提醒 · {title} · {stamp(due)} Asia/Kuala_Lumpur。')
