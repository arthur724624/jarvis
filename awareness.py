"""Read-only contextual advice. No window titles, screenshots or file contents."""
import ctypes as ct
from ctypes import wintypes as wt
from contextlib import closing
import os
import json
from pathlib import Path
import subprocess
import tempfile
import time
import agents
import personal
from companion import PS,FLAGS


class LastInput(ct.Structure):
    _fields_=[('size',wt.UINT),('time',wt.DWORD)]


def foreground():
    if os.name!='nt':
        return {}
    user,kernel=ct.windll.user32,ct.windll.kernel32
    info=LastInput(ct.sizeof(LastInput),0)
    if not user.GetLastInputInfo(ct.byref(info)):
        return {}
    idle=((kernel.GetTickCount()-info.time)&0xffffffff)//1000
    user.GetForegroundWindow.restype=wt.HWND
    kernel.OpenProcess.restype=wt.HANDLE
    pid=wt.DWORD()
    user.GetWindowThreadProcessId(wt.HWND(user.GetForegroundWindow()),ct.byref(pid))
    name=''
    handle=kernel.OpenProcess(0x1000,False,pid)
    if handle:
        try:
            path=ct.create_unicode_buffer(2048)
            length=wt.DWORD(len(path))
            if kernel.QueryFullProcessImageNameW(wt.HANDLE(handle),0,path,ct.byref(length)):
                name=Path(path.value).stem
        finally:
            kernel.CloseHandle(wt.HANDLE(handle))
    states={'code':'编程','devenv':'编程','pycharm64':'编程','excel':'表格','winword':'写作',
            'powerpnt':'演示','zoom':'会议','teams':'会议','ms-teams':'会议','chrome':'浏览网页','msedge':'浏览网页'}
    states.update({'acrord32':'阅读 PDF','acrobat':'阅读 PDF','sumatrapdf':'阅读 PDF','idea64':'编程',
                   'androidstudio':'编程','studio64':'编程','discord':'通话或聊天','obs64':'录制或直播',
                   'valorant-win64-shipping':'游戏','cs2':'游戏','dota2':'游戏','league of legends':'游戏'})
    return dict(app=name,idle=idle,state='空闲' if idle>=300 else states.get(name.lower(),'使用电脑' if name else '未知'))


def top_memory():
    script="""[Console]::OutputEncoding=[Text.UTF8Encoding]::new($false)
    Get-Process | Group-Object ProcessName | ForEach-Object {
        [pscustomobject]@{app=$_.Name;mb=[math]::Round(($_.Group | Measure-Object WorkingSet64 -Sum).Sum / 1MB)}
    } | Sort-Object mb -Descending | Select-Object -First 4 | ConvertTo-Json -Compress"""
    try:
        result=subprocess.run([str(PS),'-NoProfile','-NonInteractive','-Command',script],timeout=8,
                              creationflags=FLAGS,capture_output=True,check=True)
        rows=json.loads(result.stdout.decode('utf-8-sig'))
        return rows if isinstance(rows,list) else [rows]
    except (OSError,ValueError,subprocess.SubprocessError):
        return []


def temp_hint(now):
    size=count=0
    try:
        with os.scandir(tempfile.gettempdir()) as files:
            for i,item in enumerate(files):
                if i>=2000:
                    break
                if item.is_file(follow_symlinks=False):
                    stat=item.stat(follow_symlinks=False)
                    if stat.st_mtime<now-604800:
                        size+=stat.st_size
                        count+=1
    except OSError:
        return '无法估算临时文件大小，请打开 Windows 存储设置核对。'
    return f'用户临时目录顶层抽查到 {count} 个超过 7 天的文件，共约 {size/1048576:.1f} MB。请在 Windows 存储设置中核对，未删除文件。'


def day_plan(rows,now):
    """Fit divisible work before its deadline, reserving fixed travel windows."""
    import math
    tasks=[r for r in rows if r['kind']=='task' and not r['done'] and now<(r['due'] or 0)<=now+86400]
    blocks=[]
    warnings=[]
    missing=0
    work=[]
    for r in tasks:
        stop=r['due']
        start=stop-60*(r.get('travel',0)+r.get('buffer',0))
        if start<stop:
            blocks.append((start,stop,r['title']))
        minutes=math.ceil(r.get('effort',0)*(100-r.get('progress',0))/100)
        if minutes:
            work.append((start,r['id'],r['title'],minutes*60))
        elif not r.get('effort') and not r.get('travel'):
            missing+=1
    free=[]
    cursor=now
    owner=''
    for start,stop,title in sorted(blocks):
        if start<now:
            warnings.append('「'+title+'」已进入通勤或预留时段，请核对是否已出发。')
        if owner and start<cursor:
            warnings.append('「'+owner+'」与「'+title+'」的通勤或预留时间重叠。')
        if start>cursor:
            free.append([cursor,start])
        if stop>cursor:
            cursor,owner=stop,title
    free.append([cursor,now+86400])
    slots=[]
    i=0
    for due,ident,title,remaining in sorted(work):
        while remaining and i<len(free) and free[i][0]<due:
            start,end=free[i]
            finish=min(end,start+remaining,due)
            if finish>start:
                slots.append(dict(id=ident,title=title,start=start,end=finish))
                remaining-=finish-start
            free[i][0]=finish
            if finish==end:
                i+=1
        if remaining:
            warnings.append(f'按当前顺序，「{title}」还缺 {math.ceil(remaining/60)} 分钟。')
    return dict(slots=slots,warnings=warnings,missing=missing)


class Advisor:
    def __init__(self,connect,entries,metrics):
        self.connect,self.entries,self.metrics=connect,entries,metrics

    def schedule(self,now):
        return sorted([a for r in self.entries() if r['kind']=='task' for a in agents.task_advice(r,now)],key=lambda a:a['at'])

    def snapshot(self,enabled,details=False):
        now=int(time.time())
        state=foreground() if enabled else {}
        advice=self.schedule(now)
        result=dict(context=state,schedule=advice,enabled=enabled)
        if details:
            result['plan']=day_plan(self.entries(),now)
            result['predictions']=personal.predict(self.entries(),now)
            result.update(top=top_memory(),storage=temp_hint(now),metrics=self.metrics())
        return result

    def report(self,kind):
        if kind=='schedule':
            return '\n'.join(a['text'] for a in self.schedule(int(time.time()))) or '在待办中设置时间和总工时或通勤时长后，可计算建议。'
        data=self.snapshot(False,True)
        m=data['metrics']
        processes='、'.join(f"{r['app']} {r['mb']} MB" for r in data['top'])
        return (f"CPU {m.get('cpu')}% · 内存 {m.get('ram')}% · 磁盘 {m.get('disk')}%\n"
                f"工作集占用靠前的程序（含共享内存）\n{processes or '无法读取'}\n{data['storage']}")

    def advise(self,stats,now,enabled,messages):
        out=[]
        if any('内存已连续' in m for m in messages):
            top=top_memory()
            if top:
                out.append('工作集靠前的程序有 '+'、'.join(f"{r['app']} {r['mb']} MB" for r in top[:3])+'，请保存工作后核对。')
        if any('磁盘已连续' in m for m in messages):
            out.append(temp_hint(now))
        activity=foreground().get('state') if enabled else None
        if activity!=getattr(self,'activity',None):
            self.activity=activity
            self.since=now
        if activity in ('会议','演示','空闲','游戏','录制或直播'):
            return out
        due=[a for a in self.schedule(now) if a['at']<=now+300]
        if enabled:
            if activity in ('编程','阅读 PDF','表格'):
                action={'编程':'需要检查报错时，可打开视觉输入并选择监测报错窗口。',
                        '阅读 PDF':'可在视觉输入中选择 PDF 窗口提取文字，核对后再分析。',
                        '表格':'可在专业工具中导入表格，检查缺失值和汇总。'}[activity]
                if now-self.since>=600:
                    due.append(dict(key='focus:'+activity+':'+time.strftime('%Y%m%d',time.localtime(now)),text=action))
            for guess in personal.predict(self.entries(),now):
                if now<guess['due']<=now+3600:
                    due.append(dict(key='pattern:'+str(guess['due'])+':'+guess['title'],
                                    text='根据过去三次待办，接下来可能要准备「'+guess['title']+'」。请在工作状态中核对。'))
        if due:
            with closing(self.connect()) as db,db:
                db.execute('BEGIN IMMEDIATE')
                for item in due:
                    if db.execute('INSERT OR IGNORE INTO notices VALUES(?,?)',(item['key'],now)).rowcount:
                        out.append(item['text'])
        return out
