"""Local agenda suggestions, transactional mobile merges and allowlisted home controls."""
from contextlib import closing
from datetime import datetime,timedelta
import json
import re
import statistics
import secrets
import threading
import time
import urllib.request as http


def predict(rows,now):
    # A repeated task must have occurred on at least three consecutive dates/weeks.
    groups={}
    for r in rows:
        if r['kind']!='task' or not r['due']:
            continue
        key=' '.join(r['title'].lower().split())
        if now-75*86400<=r['due']<now and r['done']:
            groups.setdefault(key,[]).append(r)
    result=[]
    for key,events in groups.items():
        events.sort(key=lambda r:r['due'])
        dates=[datetime.fromtimestamp(r['due']) for r in events[-3:]]
        if len(dates)<3:
            continue
        delta=(dates[1].date()-dates[0].date()).days
        if delta not in (1,7) or (dates[2].date()-dates[1].date()).days!=delta:
            continue
        mins=[v.hour*60+v.minute for v in dates]
        if max(mins)-min(mins)>60:
            continue
        when=datetime.combine(dates[-1].date(),datetime.min.time())+timedelta(days=delta,minutes=statistics.median(mins))
        due=int(when.timestamp())
        if due<=now or any(r['kind']=='task' and r['due'] and abs(r['due']-due)<43200 and
                           ' '.join(r['title'].lower().split())==key for r in rows):
            continue
        result.append(dict(title=events[-1]['title'],due=due,reason='最近 3 次'+('每天' if delta==1 else '每周')+
                           '同一时段完成的同名待办，按截止时间中位数推算。'))
    return sorted(result,key=lambda r:r['due'])[:6]


def setup(db):
    db.execute('CREATE TABLE IF NOT EXISTS synced_changes (change_id TEXT PRIMARY KEY)')


class LivePair:
    """One console-approved WebRTC connection. Never send the lease to the phone."""
    def __init__(self):
        self.lock=threading.RLock()
        self.token=None
        self.until=self.idle=0
        self.ids=set()

    def check(self,token):
        with self.lock:
            if not self.token or self.token!=token or time.monotonic()>=min(self.until,self.idle):
                raise ValueError('手机配对已撤销或过期，请重新核对编号。')

    def handle(self,connect,d):
        op=d.get('op')
        with self.lock:
            now=time.monotonic()
            if op=='pair':
                if d.get('confirmed') is not True:raise ValueError('请在电脑核对配对编号。')
                items=snapshot(connect,d.get('ids'),True)
                if len(items)!=len(d['ids']):raise ValueError('所选待办已变化，请重选。')
                self.ids=set(d['ids'])
                self.token=secrets.token_hex(24)
                self.until,self.idle=now+3600,now+25
                self.follow=d.get('follow') is True
                return dict(lease=self.token)
            self.check(d.get('lease'))
            if op=='unpair':
                self.token=None
                self.ids.clear()
                return {}
            if op=='live-snapshot':
                items=snapshot(connect,list(self.ids),True)
                self.check(d['lease'])
                self.idle=now+25
                return dict(items=items,follow=self.follow)
            if op=='live-merge':
                changes=d.get('changes')
                if not isinstance(changes,list) or len(changes)!=1 or not isinstance(changes[0],dict):
                    raise ValueError('请逐条确认手机修改。')
                target=changes[0].get('id')
                if target is None:
                    if len(self.ids)>=40:raise ValueError('已达到本次共享上限。')
                elif type(target) is not int or target not in self.ids:
                    raise ValueError('未授权的手机待办。')
                if target is not None and (not isinstance(changes[0].get('base'),list) or len(changes[0]['base'])<4):
                    raise ValueError('实时接续必须先刷新并核对待办版本。')
                result=merge(connect,d,verify=lambda:self.check(d['lease']))
                self.ids.update(result['created'])
                return result
            raise ValueError('未知手机会话操作。')


def merge(connect,data,*,verify=None):
    created=[]
    changes=data.get('changes')
    if data.get('confirmed') is not True or not isinstance(changes,list) or not 1<=len(changes)<=100:
        raise ValueError('请先预览并确认 1 至 100 条待办变更。')
    with closing(connect()) as db,db:
        db.execute('BEGIN IMMEDIATE')
        if verify:verify()
        for item in changes:
            fields={'cid','id','title','due','done','base'}
            if not isinstance(item,dict) or set(item) not in (fields,fields|{'progress'}):
                raise ValueError('仅允许同步待办。')
            progress=item.get('progress')
            if 'progress' in item and (type(progress) is not int or not 0<=progress<=100):
                raise ValueError('待办进度必须是 0 至 100 的整数。')
            cid,title,due,done=item['cid'],item['title'],item['due'],item['done']
            if (not isinstance(cid,str) or not re.fullmatch('[0-9a-f]{32}',cid) or
                not isinstance(title,str) or not 1<=len(title.strip())<=240 or type(done) is not bool or
                (due is not None and (type(due) is not int or not 946684800<=due<4102444800))):
                raise ValueError('无效的手机记录。')
            if not db.execute('INSERT OR IGNORE INTO synced_changes VALUES(?)',(cid,)).rowcount:
                raise ValueError('这批记录含已处理的变更，未重复写入。')
            if item['id'] is None and item['base'] is None:
                cur=db.execute("INSERT INTO entries(kind,title,due,done,progress) VALUES('task',?,?,?,?)",(title.strip(),due,done,progress or 0))
                created.append(cur.lastrowid)
            elif type(item['id']) is int:
                base=item['base']
                if not (isinstance(base,list) and len(base) in ((5,) if progress is not None else (3,4)) and type(base[2]) is bool
                        and (len(base)==3 or type(base[3]) is int) and (len(base)<5 or type(base[4]) is int)
                        and (base[1] is None or type(base[1]) is int)):
                    raise ValueError('手机记录版本格式无效。')
                row=db.execute("SELECT title,due,done,revision,progress FROM entries WHERE kind='task' AND repeat='' AND id=?",(item['id'],)).fetchone()
                if not row or base!=[row[0],row[1],bool(row[2]),row[3],row[4]][:len(base)]:
                    raise ValueError('电脑端待办已经变化，本批未写入。请重新导出核对。')
                db.execute('UPDATE entries SET title=?,alerted=CASE WHEN due IS ? AND done=? THEN alerted ELSE 0 END,'
                           'due=?,done=?,progress=COALESCE(?,progress) WHERE id=?',(title.strip(),due,done,due,done,progress,item['id']))
            else:
                raise ValueError('变更格式不正确。')
        if verify:verify()
    return dict(count=len(changes),created=created)


def snapshot(connect,ids,progress=False):
    if not isinstance(ids,list) or len(ids)>40 or any(type(i) is not int or not 0<i<2**53 for i in ids):
        raise ValueError('请选择不超过 40 个待办。')
    if not ids:
        return []
    with closing(connect()) as db:
        return [dict(id=r[0],title=r[1],due=r[2],done=bool(r[3]),**({'progress':r[4],'revision':r[5]} if progress else {})) for r in db.execute(
            # The phone page has no repeat, so it could only turn these into single reminders.
            "SELECT id,title,due,done,progress,revision FROM entries WHERE kind='task' AND repeat='' AND id IN ("+','.join('?' for _ in ids)+')',ids)]


class NoRedirect(http.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):
        return None


class Home:
    def __init__(self,address,token,allowed):
        self.address=address
        self.token=token
        self.study_lock=threading.Lock()
        self.plan=None
        self.applying=None
        self.allowed=[s for s in dict.fromkeys(allowed) if re.fullmatch(r'(?:light|fan|sensor)\.[a-z0-9_]+',s)][:30] if address and token else []

    def request(self,path,body=None):
        req=http.Request(self.address+'/api/'+path,None if body is None else json.dumps(body).encode(),
                         {'Authorization':'Bearer '+self.token,'Content-Type':'application/json'})
        try:
            with http.build_opener(NoRedirect).open(req,timeout=6) as res:
                return json.loads(res.read(500000))
        except (OSError,ValueError):
            raise ValueError('Home Assistant 未返回可用结果，请在设备端确认。') from None

    def state(self,device):
        info=self.request('states/'+device)
        if not isinstance(info,dict) or info.get('entity_id')!=device:
            raise ValueError('设备读回结果不匹配。')
        attrs=info.get('attributes',{})
        if not isinstance(attrs,dict):
            raise ValueError('设备属性无效。')
        b=attrs.get('brightness')
        return dict(id=device,state=str(info.get('state','unknown'))[:60],
                    unit=str(attrs.get('unit_of_measurement',''))[:15],
                    level=round(b/2.55) if type(b) in (int,float) else None)

    def study(self,data,write=None):
        scene=data.get('scene','study')
        if scene not in ('study','night','away'):
            raise ValueError('不支持的家居场景。')
        with self.study_lock:
            if self.applying:
                key,kind,stop=self.applying
                if data.get('op')=='cancel-study' and data.get('ticket')==key and scene==kind:
                    stop.set()
                    return dict(cancelled=True)
                raise ValueError('已有场景正在核实，请等待或停止后续设备。')
            if data['op']=='study':
                self.plan=None
                items=[]
                for device in self.allowed:
                    try:
                        before=self.state(device)['state']
                    except (ValueError,OSError):
                        before='unknown'
                    skip=device.startswith('sensor.') or (scene=='night' and not device.startswith('light.'))
                    items.append(dict(device=device,before=before,target=None if skip else 'on' if scene=='study' else 'off'))
                key=secrets.token_urlsafe(24)
                self.plan=(key,time.monotonic()+60,items,scene)
                return dict(ticket=key,items=[dict(item) for item in items],scene=scene)
            if not self.plan or self.plan[0]!=data.get('ticket') or self.plan[3]!=scene:
                raise ValueError('预览失效，请重新读取设备。')
            _,expiry,items,_=self.plan
            self.plan=None
            if data['op']=='cancel-study':
                return dict(cancelled=True)
            if data['op']!='apply-study' or data.get('confirmed') is not True or time.monotonic()>=expiry:
                raise ValueError('家居场景需要重新确认。')
            stop=threading.Event()
            self.applying=(data['ticket'],scene,stop)
        try:
            return self._apply_scene(items,expiry,write,stop)
        finally:
            with self.study_lock:
                self.applying=None

    def _apply_scene(self,items,expiry,write,stop):
        for item in items:
            device=item['device']
            item['result']='unknown'
            if not item['target']:
                item['result']='read-only'
                continue
            if stop.is_set():
                item['result']='cancelled'
                continue
            try:
                if item['before'] not in ('off','on') or time.monotonic()>=expiry:
                    continue
                if self.state(device)['state']!=item['before']:
                    item['result']='changed'
                    continue
                if stop.is_set():
                    item['result']='cancelled'
                    continue
                body=dict(device=device,op='turn_'+item['target'],confirmed=True)
                if item['before']==item['target'] or (write(body,expiry,self.handle) if write else self.handle(body))['verified']:
                    item['result']='verified'
            except (ValueError,OSError):
                continue
        return dict(items=items)

    def handle(self,data):
        op=data.get('op','list')
        if op in ('study','apply-study','cancel-study'):
            return self.study(data)
        if op=='list':
            return dict(devices=self.allowed)
        device=data.get('device')
        if device not in self.allowed:
            raise ValueError('设备未授权。')
        if op=='state':
            return self.state(device)
        domain=device.split('.')[0]
        if op not in ('turn_on','turn_off') or domain not in ('light','fan') or data.get('confirmed') is not True:
            raise ValueError('需要明确确认可控灯具或风扇。')
        payload=dict(entity_id=device)
        level=data.get('level')
        if level is not None:
            if domain!='light' or op!='turn_on' or type(level) is not int or not 1<=level<=100:
                raise ValueError('灯光亮度范围为 1 至 100。')
            payload['brightness_pct']=level
        self.request('services/'+domain+'/'+op,payload)
        for attempt in range(3):
            if attempt:
                time.sleep(.4)
            result=self.state(device)
            if result['state']==op[5:] and (level is None or (result['level'] is not None and abs(result['level']-level)<=2)):
                return dict(**result,verified=True)
        return dict(**result,verified=False)
