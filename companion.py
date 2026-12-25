"""User-controlled local reminders, login shortcut and offline wake-word listener."""
from contextlib import closing
import os
from pathlib import Path
import subprocess
import sys
import threading
import time
import webbrowser

ROOT=Path(__file__).resolve().parent
PS=Path(os.getenv('SystemRoot','C:/Windows'))/'System32/WindowsPowerShell/v1.0/powershell.exe'
FLAGS=getattr(subprocess,'CREATE_NO_WINDOW',0)
DEFAULTS={'alerts':True,'wake':False}


def setup(db):
    db.execute('CREATE TABLE IF NOT EXISTS preferences (name TEXT PRIMARY KEY,value INTEGER)')
    db.execute('CREATE TABLE IF NOT EXISTS notices (name TEXT PRIMARY KEY,value INTEGER)')
    db.execute('''CREATE TRIGGER IF NOT EXISTS cancel_notice AFTER DELETE ON entries
                  BEGIN DELETE FROM notices WHERE name='task:'||old.id; END''')
    db.execute('''CREATE TRIGGER IF NOT EXISTS reset_notice AFTER UPDATE OF done,due ON entries
                  WHEN new.done!=old.done OR new.due IS NOT old.due
                  BEGIN DELETE FROM notices WHERE name='task:'||old.id; END''')


def preferences(connect):
    with closing(connect()) as db:
        return {**DEFAULTS,**{key:bool(value) for key,value in db.execute(
            'SELECT name,value FROM preferences') if key in DEFAULTS}}


class Monitor:
    def __init__(self):
        self.above={}
        self.last=None

    def check(self,connect,stats,now):
        if self.last is not None and now-self.last>20:
            self.above.clear()
        self.last=now
        reminders=[]
        with closing(connect()) as db, db:
            db.execute('BEGIN IMMEDIATE')
            def once(name,value,interval,message):
                row=db.execute('SELECT value FROM notices WHERE name=?',(name,)).fetchone()
                if not row or value-row[0]>=interval:
                    db.execute('INSERT OR REPLACE INTO notices VALUES(?,?)',(name,value))
                    reminders.append(message)
            for ident,title,due in db.execute("""SELECT id,title,due FROM entries
                    WHERE kind='task' AND done=0 AND due>? AND due<=? ORDER BY due""",(now+60,now+600)):
                once('task:'+str(ident),due,1,f'还有约 {(due-now+59)//60} 分钟到期 · {title}')
            for name,threshold,seconds,interval,label in (
                    ('ram',90,60,1800,'内存'),('disk',95,60,21600,'程序所在磁盘')):
                value=stats.get(name)
                if value is None or value<threshold:
                    self.above.pop(name,None)
                elif now-self.above.setdefault(name,now)>=seconds:
                    once(name,now,interval,f'{label}已连续一分钟使用 {threshold}% 以上，当前 {value}%。')
        return reminders


def shortcut():
    return Path(os.environ['APPDATA'])/'Microsoft/Windows/Start Menu/Programs/Startup/JARVIS Local Assistant.lnk'


def startup(enable):
    target=shortcut()
    python=Path(sys.executable).with_name('pythonw.exe')
    if enable and not python.is_file():
        raise ValueError('缺少 pythonw.exe，无法注册登录启动。')
    if enable==target.exists():
        return
    if not enable:
        target.unlink()
        return
    script="""$ErrorActionPreference='Stop'
    $item=(New-Object -ComObject WScript.Shell).CreateShortcut($env:JARVIS_LINK)
    $item.TargetPath=$env:JARVIS_PYTHON
    $item.WorkingDirectory=$env:JARVIS_ROOT
    $item.Arguments='-B "' + (Join-Path $env:JARVIS_ROOT 'server.py') + '" --no-browser'
    $item.Description='JARVIS Local Assistant'
    $item.Save()"""
    subprocess.run([str(PS),'-NoProfile','-NonInteractive','-Command',script],check=True,
                   env=dict(os.environ,JARVIS_LINK=str(target),JARVIS_PYTHON=str(python),JARVIS_ROOT=str(ROOT)),
                   creationflags=FLAGS,timeout=12,capture_output=True)


class Companion:
    def __init__(self,connect,url):
        self.connect=connect
        self.url=url
        self.settings=preferences(connect)
        self.lock=threading.RLock()
        self.last_seen=time.monotonic()
        self.paused=False
        self.listener=None
        self.failure=''
        self.message=None
        self.ready=False
        self.monitor=Monitor()

    def stop_listener(self):
        with self.lock:
            if self.listener and self.listener.poll() is None:
                self.listener.terminate()
                try:
                    self.listener.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    self.listener.kill()
            self.listener=None

    def heartbeat(self,paused=None):
        with self.lock:
            self.last_seen=time.monotonic()
            if paused is not None:
                self.paused=paused
            self.stop_listener()
            message=self.message
            self.message=None
            return dict(message=message,error=self.failure)

    def status(self):
        with self.lock:
            return dict(**self.settings,startup=os.name=='nt' and shortcut().exists(),
                        supported=os.name=='nt' and PS.is_file(),error=self.failure,paused=self.paused)

    def configure(self,data):
        with self.lock:
            if any(type(data.get(k)) is not bool for k in ('startup','wake','alerts')):
                raise ValueError('设置无效。')
            if (data['startup'] or data['wake']) and not self.status()['supported']:
                raise ValueError('后台功能需要 Windows PowerShell。')
            if data['wake'] and not self.ready:
                try:
                    self.stop_listener()
                    build_listener()
                    self.ready=True
                except (OSError,subprocess.SubprocessError) as exc:
                    raise ValueError('无法加载离线识别器，请安装 Windows 中文或英文语音包。') from exc
            if os.name=='nt' and data['startup']!=shortcut().exists():
                try:
                    startup(data['startup'])
                except (OSError,subprocess.SubprocessError) as exc:
                    raise ValueError('无法更新当前用户的启动快捷方式。') from exc
            with closing(self.connect()) as db, db:
                db.executemany('INSERT OR REPLACE INTO preferences VALUES(?,?)',
                               [(key,int(data[key])) for key in DEFAULTS])
            self.settings={key:data[key] for key in DEFAULTS}
            self.failure=''
            self.heartbeat(False)
            if not data['alerts']:
                self.monitor=Monitor()
            return self.status()

    def check(self,stats,now):
        with self.lock:
            if not self.settings['alerts']:
                return []
            messages=self.monitor.check(self.connect,stats,now)
            if self.message and time.monotonic()-self.last_seen>=10:
                messages.insert(0,self.message)
                self.message=None
            if messages and not self.paused and time.monotonic()-self.last_seen<10:
                self.message='\n'.join(filter(None,[self.message,*messages]))
                return []
            return messages

    def tick(self):
        with self.lock:
            if self.paused or not self.settings['wake'] or self.failure or time.monotonic()-self.last_seen<12:
                return
            if self.listener is None:
                try:
                    if not self.ready:
                        build_listener()
                        self.ready=True
                    self.listener=subprocess.Popen([str(LISTENER),str(os.getpid())],cwd=ROOT,creationflags=FLAGS,
                        stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
                except (OSError,subprocess.SubprocessError,ValueError):
                    self.failure='离线唤醒启动失败，请检查 .NET Framework 和 Windows 语音组件。'
                return
            code=self.listener.poll()
            if code is None:
                return
            self.listener=None
            if code!=10:
                self.failure='后台唤醒不可用，请检查麦克风权限和 Windows 语音包，保存设置后重试。'
                return
            self.last_seen=time.monotonic()
        webbrowser.open(self.url)


LISTENER=ROOT/'.local-ai'/'JarvisWake.exe'


def build_listener():
    framework=Path(os.environ['SystemRoot'])/'Microsoft.NET'
    compiler=framework/'Framework64/v4.0.30319/csc.exe'
    assembly=next((framework/'assembly/GAC_MSIL/System.Speech').glob('v4*/System.Speech.dll'),None)
    if not assembly or not compiler.is_file():
        raise ValueError('需要 Windows .NET Framework 4 和 System.Speech。')
    LISTENER.parent.mkdir(exist_ok=True)
    subprocess.run([str(compiler),'/nologo','/target:exe','/codepage:65001','/r:'+str(assembly),
                    '/out:'+str(LISTENER),str(ROOT/'Wake.cs')],timeout=18,
                   check=True,capture_output=True,creationflags=FLAGS)
    subprocess.run([str(LISTENER),'test'],check=True,capture_output=True,timeout=10,creationflags=FLAGS)
