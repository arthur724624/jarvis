"""FRIDAY collects a local snapshot. JARVIS explains fixed rules without a model."""
from contextlib import closing
import hashlib
import json
import os
import subprocess
import threading
import time

from companion import FLAGS, PS, ROOT

SCRIPT=ROOT/'security-check.ps1'
AVAILABLE=os.name=='nt' and PS.is_file() and SCRIPT.is_file()
LABELS={'defender':'Defender 实时防护','firewall':'防火墙','updated':'Windows 更新',
        'startup':'启动项','tasks':'计划任务','network':'TCP 连接','failures':'登录失败'}
INTERVAL=300


def collect():
    env={k:v for k,v in os.environ.items() if k not in ('ANTHROPIC_API_KEY','JARVIS_HA_TOKEN','OLLAMA_API_KEY')}
    run=subprocess.run([str(PS),'-NoProfile','-NonInteractive','-Command',SCRIPT.read_text(encoding='utf-8')],
                       env=env,creationflags=FLAGS,capture_output=True,timeout=60,check=True)
    result=json.loads(run.stdout.decode('utf-8-sig'))
    if not isinstance(result,dict) or not result.keys() & LABELS.keys():
        raise ValueError('未读到 Windows 状态')
    return result


def setup(db):
    db.execute('CREATE TABLE IF NOT EXISTS security_state (name TEXT PRIMARY KEY,value TEXT NOT NULL)')


def digest(value):
    return hashlib.sha256(value.casefold().encode()).hexdigest()


def evaluate(data,state,now):
    rows=[]
    alerts=[]
    def row(key,summary,details=(),advice='',alert=False):
        rows.append(dict(key=key,label=LABELS[key],summary=summary,details=list(details),advice=advice,
                         level='review' if alert else 'info'))
        if alert:
            alerts.append((key,summary))

    if 'defender' in data:
        enabled=data['defender']
        row('defender','已开启' if enabled else 'Defender 实时防护未开启',
            advice='' if enabled else '打开 Windows 安全中心，检查是否由其他防病毒软件接管。',alert=not enabled)
    if 'firewall' in data:
        disabled=data['firewall']
        row('firewall','防火墙有关闭的配置文件' if disabled else '所有配置文件均开启',disabled,
            '在 Windows 安全中心的“防火墙和网络保护”中核对这些网络配置。' if disabled else '',bool(disabled))
    if 'updated' in data:
        days=max(0,(now-data['updated'])//86400)
        row('updated',f'距上次记录的 Windows 更新已有 {days} 天',
            advice='在设置中打开 Windows 更新，检查更新和更新历史。' if days>=30 else '',alert=days>=30)
    if 'failures' in data:
        count=data['failures']
        row('failures',f'近 10 分钟登录失败 {count}{"+" if count>=100 else ""} 次',
            advice='在事件查看器的安全日志中核对事件 4625，也可能是旧凭据反复重试。' if count>=5 else '',alert=count>=5)
    for key in ('startup','tasks','network'):
        if key not in data:
            continue
        items={}
        if key=='network':
            for item in data[key]:
                name=('监听 · ' if item['kind']=='listen' else '已连接 · ')+item['program']
                items.setdefault(name,set()).add(item['endpoint'])
        else:
            items={name:set() for name in data[key]}
        first=key not in state
        known=set(state.get(key,[]))
        current={name:digest(name) for name in items}
        new=[name for name in items if not first and current[name] not in known]
        # Remember network programs across reconnects. Startup/task removal resets their reference.
        ids=set(current.values())
        if key=='network' and len(known)<5000:
            ids.update(known)
        state[key]=sorted(ids)
        extra='首次记录' if first else f'新增 {len(new)} 项'
        advice={'network':'在资源监视器中核对程序路径和远端地址。已建立连接不能单凭快照判断方向。',
                'startup':'在任务管理器的“启动应用”中核对名称和发布者。',
                'tasks':'打开任务计划程序，核对任务路径、触发条件和操作。'}[key]
        details=[]
        for name in sorted(items,key=lambda n:(n not in new,n.casefold())):
            endpoints=items[name]
            line=('新增 · ' if name in new else '')+name
            if endpoints:
                line+='\n'+'  '.join(sorted(endpoints))
            details.append(line)
        row(key,f'{LABELS[key]}共 {len(items)} 项，{extra}',details,advice,bool(new))
    for key in LABELS:
        if key in data:
            continue
        reason={'failures':'当前账号可能没有读取安全日志的权限。无需以管理员身份运行 JARVIS。',
                'updated':'未找到可用的安装记录，请直接查看 Windows 更新历史。'}
        rows.append(dict(key=key,label=LABELS[key],summary='无法读取',details=[],level='unknown',
                         advice=reason.get(key,'请在 Windows 设置中手动检查此项。')))
    messages=[]
    for key,summary in alerts:
        cooldown=600 if key=='failures' else 86400
        if key in ('network','tasks','startup') or now-state.get('last_'+key,-cooldown)>=cooldown:
            messages.append(summary)
            state['last_'+key]=now
    return rows,messages


class Watch:
    def __init__(self,connect,notify):
        self.connect,self.notify=connect,notify
        self.lock=threading.Lock()
        self.wake=threading.Event()
        self.stop=threading.Event()
        self.busy=False
        self.rows=[]
        self.recent=[]
        self.checked=0
        self.error=''
        self.generation=0
        self.manual=False
        with closing(connect()) as db:
            saved=dict(db.execute('SELECT name,value FROM security_state'))
        self.enabled=AVAILABLE and saved.get('enabled','1')=='1'
        self.state=json.loads(saved.get('baseline','{}'))

    def request(self,data):
        with self.lock:
            op=data.get('op','status')
            if op=='summary':
                return dict(enabled=self.enabled,busy=self.busy,error=self.error,checked=self.checked,
                            review=sum(r['level']=='review' for r in self.rows),
                            unknown=sum(r['level']=='unknown' for r in self.rows))
            if op=='configure' and data.get('confirmed') is True and type(data.get('enabled')) is bool:
                if not AVAILABLE:
                    raise ValueError('此功能需要 Windows。')
                enabled=data['enabled']
                with closing(self.connect()) as db,db:
                    db.execute('INSERT OR REPLACE INTO security_state VALUES(?,?)',('enabled',str(int(enabled))))
                self.enabled=enabled
                self.generation+=1
                if enabled:
                    self.wake.set()
                else:
                    self.manual=False
                    self.wake.clear()
            elif op=='scan' and AVAILABLE:
                if not self.busy:
                    self.manual=True
                    self.wake.set()
            elif op!='status':
                raise ValueError('仅支持查看、刷新或切换监控。')
            return dict(enabled=self.enabled,available=AVAILABLE,busy=self.busy or self.wake.is_set(),
                        rows=self.rows,checked=self.checked,error=self.error,recent=self.recent)

    def run(self):
        if self.enabled:
            self.wake.set()
        while not self.stop.is_set():
            self.wake.wait(INTERVAL)
            with self.lock:
                if self.stop.is_set():
                    return
                self.wake.clear()
                if not self.manual and not self.enabled:
                    continue
                self.manual=False
                self.busy=True
                generation=self.generation
            try:
                data=collect()
                now=int(time.time())
                with self.lock:
                    if generation!=self.generation:
                        continue
                    state=self.state.copy()
                    rows,messages=evaluate(data,state,now)
                    if state!=self.state:
                        with closing(self.connect()) as db,db:
                            db.execute('INSERT OR REPLACE INTO security_state VALUES(?,?)',
                                       ('baseline',json.dumps(state)))
                    self.state,self.rows,self.checked,self.error=state,rows,now,''
                    if messages:
                        changes=[line for r in rows for line in r['details'] if line.startswith('新增 · ')]
                        self.recent=([dict(time=now,summary='；'.join(messages),changes=changes)]+self.recent)[:12]
                        if self.enabled:
                            self.notify('；'.join(messages)+'。请在设置中打开 FRIDAY 安全检查查看建议。')
            except Exception:
                with self.lock:
                    self.error='本次检查失败，下方仅显示上次结果。请检查 Windows 权限或稍后重试。'
            finally:
                with self.lock:
                    self.busy=False
