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
        if enabled and foreground().get('state') in ('会议','演示','空闲'):
            return out
        due=[a for a in self.schedule(now) if a['at']<=now+300]
        if enabled:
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
