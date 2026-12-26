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
REQUEST=re.compile(r'明天(上午|下午)([一二两三四五六七八九十]|\d{1,2})点前(?:要)?(?:提交|交|完成)([\w]{1,30})[,，]?(?:还要做|还需|需要)(\d{1,3})分钟[,，]?(?:请)?帮我安排并提醒')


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


class Book:
    def __init__(self,connect):
        self.connect=connect
        self.lock=threading.Lock()
        self.pending=None

    def cancel(self,key):
        with self.lock:
            if self.pending and key==self.pending[0]:
                self.pending=None
        return dict(text='已取消。')

    def preview(self,text):
        m=REQUEST.fullmatch(re.sub(r'\s+','',text.rstrip('。.!！')))
        if not m or re.search(r'不要|取消|算了|别|无需|不用',text):
            raise ValueError('请明确明天的截止时间、内容和剩余分钟数。')
        hour=int(m[2]) if m[2].isdigit() else '零一二三四五六七八九十'.index(m[2].replace('两','二'))
        minutes=int(m[4])
        if not 1<=hour<=12 or not 1<=minutes<=720:
            raise ValueError('请核对小时和工时。')
        end=(datetime.now(KL)+timedelta(days=1)).replace(hour=hour%12+12*(m[1]=='下午'),minute=0,second=0,microsecond=0)
        start=end-timedelta(minutes=minutes)
        due=int(start.timestamp())
        title='开始完成'+m[3]
        with self.lock,closing(self.connect()) as db:
            self.pending=None
            if db.execute("SELECT id FROM entries WHERE kind='task' AND title=? AND due=?",(title,due)).fetchone():
                return dict(text='已有相同提醒，不重复创建。')
            self.free(db,due,int(end.timestamp()))
            token=secrets.token_urlsafe(24)
            self.pending=(token,time.monotonic()+60,title,due,int(end.timestamp()))
            return dict(id=token,text=f'{title} · {start:%Y-%m-%d %H:%M} 至 {end:%m-%d %H:%M} Asia/Kuala_Lumpur。'
                        f'倒排 {minutes} 分钟，无缓冲。未发现区间内的待办到期点。60 秒内确认添加开始提醒。')

    @staticmethod
    def free(db,start,end):
        if start<=time.time() or db.execute("SELECT 1 FROM entries WHERE kind='task' AND done=0 AND due BETWEEN ? AND ?",(start,end)).fetchone():
            raise ValueError('时间已过或有待办冲突，请重新安排。')

    def approve(self,key):
        with self.lock:
            if not self.pending or self.pending[0]!=key:
                raise ValueError('确认无效，请检查待办。')
            _,expiry,title,due,end=self.pending
            self.pending=None
            with closing(self.connect()) as db,db:
                db.execute('BEGIN IMMEDIATE')
                if time.monotonic()>=expiry:
                    raise ValueError('确认已过期。')
                self.free(db,due,end)
                ident=db.execute("INSERT INTO entries(kind,title,due) VALUES('task',?,?)",(title,due)).lastrowid
            return self.verify(ident,title,due)

    def verify(self,ident,title,due):
        with closing(self.connect()) as db:
            row=db.execute("SELECT title,due FROM entries WHERE id=? AND kind='task'",(ident,)).fetchone()
            if not row or tuple(row)!=(title,due):
                raise ValueError('结果未知，请检查待办，不要重试。')
        return dict(text='已添加并读回核对开始提醒。')
