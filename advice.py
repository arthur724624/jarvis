"""Local inbox and optional in-app signal. No external calls or model."""
from contextlib import closing
import json
import hashlib
import re
import time

from datetime import datetime, timedelta
import agents
import companion
from dispatch import KL


def key(value):
    return hashlib.sha256(value.encode()).hexdigest()[:32]


def collect(rows,now,pressure=()):
    tasks=sorted((r for r in rows if r['kind']=='task' and not r['done'] and r['due']
                  and now<r['due']<=now+86400),key=lambda r:r['due'])
    result=[]
    def add(kind,identity,reason,action,at,until):
        if now<until:
            result.append(dict(kind=kind,event=key(kind+identity),reason=reason,action=action,at=at,until=until))
    last=None
    for r in tasks:
        ident=f"{r['id']}/{r['revision']}/{r['due']}"
        if last and last['due']==r['due']:
            add('冲突',ident+f"/{last['id']}/{last['revision']}",last['title']+' 和 '+r['title']+' 同时截止',
                '核对优先级或提前完成其中一项',r['due']-3600,r['due'])
        last=r
        for item in agents.task_advice(r,now):
            travel=item['key'].startswith('travel:')
            if item['at']<=now+3600 or travel:
                add('出发' if travel else '截止',ident,item['text'],
                    '手动路程估算，出发前另查路况' if travel else '检查剩余工时，优先补关键部分',item['at'],r['due'])
        if not r['effort'] and r['due']<=now+3600:
            add('截止',ident,r['title']+' 将在一小时内到期，未填工时','核对剩余工作',r['due'],r['due'])
    for name,stamp in pressure:
        if 0<=now-stamp<300:
            add('资源',name+str(stamp),('内存' if name=='ram' else '磁盘')+' 最近一次持续压力告警',
                '查看系统诊断，先核实当前占用',stamp,stamp+300)
    return result


def weekend(now):
    local=datetime.fromtimestamp(now,KL)
    monday=local.replace(hour=0,minute=0,second=0,microsecond=0)+timedelta(days=7-local.weekday())
    return int(monday.timestamp())


def notify(db,events,now):
    # One generic, text-free signal covers all current event versions across tabs.
    local=datetime.fromtimestamp(now,KL)
    midnight=int(local.replace(hour=0,minute=0,second=0,microsecond=0).timestamp())
    existing=dict(db.execute("SELECT name,value FROM notices WHERE name LIKE 'brief.%'"))
    daily=existing.get('brief.count',0) if existing.get('brief.last',0)>=midnight else 0
    if daily>=3 or now-existing.get('brief.last',0)<120:
        return False
    fresh=[('brief.sent.'+e['event'],e['until']) for e in events if existing.get('brief.sent.'+e['event'],0)<=now]
    if not fresh:return False
    db.execute("DELETE FROM notices WHERE name LIKE 'brief.sent.%' AND value<=?",(now,))
    db.executemany('INSERT OR REPLACE INTO notices VALUES(?,?)',fresh+[('brief.count',daily+1),('brief.last',now)])
    return True


def inbox(connect,d):
    now=int(time.time())
    with closing(connect()) as db,db:
        db.execute('BEGIN' if d.get('op','list')=='list' else 'BEGIN IMMEDIATE')
        flags=dict(db.execute("SELECT name,value FROM preferences WHERE name LIKE 'brief.%'"))
        op=d.get('op','list')
        if op=='notify':
            from_prefs=dict(db.execute("SELECT name,value FROM preferences WHERE name IN ('quietStart','quietEnd')"))
            if not flags.get('brief.notify') or flags.get('brief.off.全部') or companion.quiet(from_prefs,now):
                return dict(notify=False)
        elif op!='list':
            if d.get('confirmed') is not True:raise ValueError('请确认建议设置。')
            event=d.get('event','')
            if op=='snooze' and isinstance(event,str) and re.fullmatch('[a-f0-9]{32}',event):
                name,value='brief.wait.'+event,now+1800
            elif op=='disable' and d.get('kind') in ('截止','冲突','出发','资源','资料','全部'):
                name,value='brief.off.'+d['kind'],1
            elif op=='weekend' and isinstance(d.get('project'),str) and 0<len(d['project'].strip())<=64:
                name,value='brief.weekend.'+key(d['project'].strip()),weekend(now)
            elif op=='notifications' and type(d.get('enabled'))==bool:
                name,value='brief.notify',int(d['enabled'])
            elif op=='reset':
                db.execute("DELETE FROM preferences WHERE name LIKE 'brief.%'")
                flags={}
            else:raise ValueError('建议操作无效。')
            if op!='reset':
                db.execute('INSERT OR REPLACE INTO preferences(name,value) VALUES(?,?)',(name,value))
                flags[name]=value
            db.execute("DELETE FROM preferences WHERE (name LIKE 'brief.wait.%' OR name LIKE 'brief.weekend.%') AND value<=?",(now,))
        if flags.get('brief.off.全部'):return dict(disabled=True,items=[],now=now)
        rows=list(db.execute("SELECT * FROM entries WHERE kind='task' AND done=0 AND due>? AND due<=?",(now,now+86400)))
        events=[]
        muted=set()
        projects=set()
        focusing=False
        for record in db.execute('SELECT id,payload FROM flights'):
            data=json.loads(record['payload'])
            if data.get('clock') and data['clock']['until']>now:focusing=True
            if 'studio' not in data:continue
            project=data['studio']['project']
            projects.add(project)
            if now<flags.get('brief.weekend.'+key(project),0)<=now+172800:
                muted.update(data['ids'])
                continue
            task=db.execute('SELECT due,revision,title FROM entries WHERE id=? AND done=0',(data['ids'][0],)).fetchone()
            if not task or not now<task['due']<=now+86400:continue
            if any(not db.execute('SELECT 1 FROM sources WHERE id=? AND digest=?',(r['source'],r['version'])).fetchone()
                   for r in data['studio']['refs']):
                events.append(dict(kind='资料',event=key(record['id']+str(task['revision'])),
                                   at=now,until=task['due'],reason=task['title']+' 的已选版本不可用',
                                   action='请重新选择评分表和幻灯片'))
        events.extend(collect([r for r in rows if r['id'] not in muted],now,
                              db.execute("SELECT name,value FROM notices WHERE name IN ('ram','disk')")))
        visible=[e for e in events if not flags.get('brief.off.'+e['kind']) and flags.get('brief.wait.'+e['event'],0)<=now]
        if op=='notify':
            return dict(notify=not focusing and notify(db,visible,now))
        order='资料冲突截止资源出发' if d.get('period')=='晚间收尾' else '出发截止冲突资料资源'
        visible.sort(key=lambda e:(e['at']>now,order.index(e['kind']),e['at']))
        return dict(now=now,disabled=False,items=visible[:3],notifications=bool(flags.get('brief.notify')),
                    projects=sorted(projects),until=weekend(now))
