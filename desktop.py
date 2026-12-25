"""Interactive Windows actions scoped to Start-menu entries, windows and UIA controls."""
import ctypes as ct
from ctypes import wintypes as wt
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import threading
import time
import unicodedata
from urllib.parse import quote_plus
from xml.sax.saxutils import escape
from zipfile import ZipFile, ZIP_DEFLATED

ROOT = Path(__file__).resolve().parent
DRAFTS = ROOT / 'Jarvis Drafts'
SYSTEM = Path(os.environ.get('SystemRoot', 'C:/Windows'))
PS = SYSTEM / 'System32' / 'WindowsPowerShell' / 'v1.0' / 'powershell.exe'
catalog = {}
catalog_lock = threading.Lock()
run_lock = threading.Lock()
stop_event = threading.Event()
SENSITIVE = re.compile(
    r'uninstall|remove|setup|install(?:er)?\b|shutdown|restart|reset|format disk|password|credential|'
    r'regedit|registry editor|powershell|command prompt|\bcmd\b|windows terminal|administrator|'
    r'卸载|移除|安装|关机|重启|重置|密码|管理员|注册表|命令提示符|终端', re.I)
BLOCKED_PROCESS = {'cmd','powershell','pwsh','windowsterminal','conhost','openssh','regedit',
                   'consent','credentialuibroker','logonui','taskmgr','mmc','runtimebroker','mstsc'}
RESTRICTED = re.compile(
    r'password|passcode|pin code|payment|bank|wallet|transfer|send|submit|purchase|pay now|checkout|'
    r'delete|erase|publish|post message|share|allow access|sign in|log in|login|confirm|authorize|'
    r'密码|口令|验证码|付款|支付|转账|发送|提交|购买|删除|清空|清除|发布|共享|授权|登录|确认',re.I)
HINTS = {'visualstudiocode':'code','googlechrome':'chrome','microsoftedge':'msedge',
         'word':'winword','excel':'excel','powerpoint':'powerpnt','microsoftteams':'ms-teams',
         'calculator':'calculatorapp','notepad':'notepad','fileexplorer':'explorer','记事本':'notepad',
         '计算器':'calculatorapp','画图':'mspaint','paint':'mspaint'}


def norm(s):
    return ''.join(ch for ch in unicodedata.normalize('NFKC', s).casefold() if ch.isalnum())


def key(*fields):
    return hashlib.sha256(json.dumps(fields, ensure_ascii=True).encode()).hexdigest()[:24]


def check():
    if stop_event.is_set():
        raise ValueError('已停止后续操作。已发出的操作不会撤回。')


def ps(data, cancellable=False):
    script = (ROOT/'windows-ui.ps1').read_text(encoding='utf8')
    env = {k:v for k,v in os.environ.items() if k not in ('ANTHROPIC_API_KEY','JARVIS_HA_TOKEN','OLLAMA_API_KEY')}
    proc = subprocess.Popen([str(PS),'-NoLogo','-NoProfile','-NonInteractive','-Command',script],
        stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE, env=env,
        creationflags=subprocess.CREATE_NO_WINDOW)
    end=time.monotonic()+22
    payload=json.dumps(data,ensure_ascii=True).encode('ascii')+b'\n'
    try:
        while True:
            if cancellable:
                check()
            try:
                out,_=proc.communicate(payload,timeout=.18)
                break
            except subprocess.TimeoutExpired:
                payload=None
                if time.monotonic()>end:
                    raise ValueError('窗口响应超时。请确认软件没有阻塞或弹出权限提示。')
        if proc.returncode or not out.strip():
            raise ValueError('Windows 未提供可用界面，请检查窗口是否已关闭或需要更高权限。')
        result=json.loads(out.decode('utf-8-sig'))
        if isinstance(result,dict) and result.get('error'):
            raise ValueError('窗口或控件已改变，请重新选择。')
        return result
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.communicate()


def scan(refresh=False):
    with catalog_lock:
        if catalog and not refresh:
            return descriptions()
        try:
            rows=ps(dict(op='catalog'))
        except (OSError,ValueError):
            rows=[]
        if not rows:
            for env in ('APPDATA','ProgramData'):
                if os.getenv(env):
                    root=Path(os.environ[env])/'Microsoft/Windows/Start Menu/Programs'
                    for lnk in root.rglob('*.lnk'):
                        if lnk.is_file() and not lnk.is_symlink():
                            rows.append(dict(name=lnk.stem,target=str(lnk),kind='shortcut'))
        found={}
        for row in rows:
            name,target=row.get('name'),row.get('target')
            if not name or not target or not norm(name) or SENSITIVE.search(name):
                continue
            if row['kind']=='app' and (target.startswith(('-', '/')) or re.search(r'[\r\n"]',target)):
                continue
            found[key(row['kind'],target)]=row
        for exe,title in [('notepad.exe','Notepad'),('calc.exe','Calculator')]:
            if not any(norm(a['name'])==norm(title) for a in found.values()):
                found[key('system',exe)]=dict(name=title,kind='system',target=exe)
        catalog.clear()
        catalog.update(found)
        return descriptions()


def descriptions():
    return sorted([dict(id=ident,name=row['name']) for ident,row in catalog.items()],
                  key=lambda a:a['name'].casefold())


def windows():
    if os.name!='nt':
        return []
    u,k=ct.windll.user32,ct.windll.kernel32
    k.OpenProcess.restype=wt.HANDLE
    rows=[]
    @ct.WINFUNCTYPE(wt.BOOL,wt.HWND,wt.LPARAM)
    def visit(handle,_):
        h=wt.HWND(handle)
        if not u.IsWindowVisible(h) or u.GetWindow(h,4):
            return True
        title=ct.create_unicode_buffer(513)
        if not u.GetWindowTextW(h,title,513) or title.value in ('Program Manager','Windows Input Experience'):
            return True
        hidden=wt.DWORD()
        if not ct.windll.dwmapi.DwmGetWindowAttribute(h,14,ct.byref(hidden),4) and hidden.value:
            return True
        pid=wt.DWORD()
        u.GetWindowThreadProcessId(h,ct.byref(pid))
        ph=k.OpenProcess(0x1000,0,pid)
        if not ph:
            return True
        path=ct.create_unicode_buffer(1024)
        try:
            size=wt.DWORD(1024)
            if not k.QueryFullProcessImageNameW(wt.HANDLE(ph),0,path,ct.byref(size)):
                return True
        finally:
            k.CloseHandle(wt.HANDLE(ph))
        app=Path(path.value).stem
        if app.lower() not in BLOCKED_PROCESS:
            rows.append(dict(id=key(handle,pid.value,title.value,app),hwnd=handle,pid=pid.value,
                             title=title.value,app=app))
        return True
    u.EnumWindows(visit,0)
    return rows


def public(win):
    return {k:win[k] for k in ('id','title','app')}


def current(ident):
    for win in windows():
        if win['id']==ident:
            return win
    raise ValueError('目标窗口已改变，请重新选择。')


def note_editor(win):
    if win['app'].lower()!='notepad':
        raise ValueError('仅支持追加到已选择的记事本窗口。')
    u=ct.windll.user32
    handles=[]
    @ct.WINFUNCTYPE(wt.BOOL,wt.HWND,wt.LPARAM)
    def visit(h,_):
        handle=wt.HWND(h)
        cls=ct.create_unicode_buffer(100)
        u.GetClassNameW(handle,cls,100)
        if u.IsWindowVisible(handle) and cls.value in ('Edit','RichEditD2DPT','RichEdit20W'):
            handles.append(h)
        return True
    u.EnumChildWindows(wt.HWND(win['hwnd']),visit,0)
    if len(handles)!=1:
        raise ValueError('无法唯一确认编辑区。请先关闭查找框并恢复记事本窗口。')
    return handles[0]


def editor_message(handle,msg,a=0,b=0):
    result=ct.c_size_t()
    if not ct.windll.user32.SendMessageTimeoutW(wt.HWND(handle),msg,a,b,2,1800,ct.byref(result)):
        raise ValueError('记事本未响应，请手动检查。')
    return result.value


def note_contents(handle):
    size=editor_message(handle,14)
    if size>150000:
        raise ValueError('文档过大，无法安全核对内容。')
    buf=ct.create_unicode_buffer(size+2)
    editor_message(handle,13,size+2,buf)
    return buf.value.replace('\r\n','\n').replace('\r','\n')


def append_note(win,text):
    if not isinstance(text,str) or not 1<=len(text.strip())<=4000 or '\x00' in text:
        raise ValueError('请提供 1 至 4000 个字符。')
    h=note_editor(win)
    old=note_contents(h)
    extra=('\n' if old and not old.endswith('\n') else '')+text.replace('\r\n','\n').replace('\r','\n')
    check()
    if note_editor(current(win['id']))!=h or note_contents(h)!=old:
        raise ValueError('当前文档已改变。')
    end=editor_message(h,14)+1
    editor_message(h,0xB1,end,end)  # EM_SETSEL with both endpoints past the text
    check()
    if note_editor(current(win['id']))!=h:
        raise ValueError('当前文档已改变。')
    editor_message(h,0xC2,1,ct.c_wchar_p(extra.replace('\n','\r\n')))
    if note_contents(h)!=old+extra:
        return dict(verified=False,message='已请求输入，内容未通过核对。请检查记事本，必要时按 Ctrl+Z。')
    return dict(verified=True,message='已追加并核对文字，尚未保存。')


def window_action(win,verb):
    check()
    u=ct.windll.user32
    h=wt.HWND(current(win['id'])['hwnd'])
    if verb not in ('restore','focus','minimize','maximize'):
        raise ValueError('不支持该窗口操作。')
    if verb!='focus' or u.IsIconic(h):
        u.ShowWindowAsync(h,{'focus':9,'restore':9,'minimize':6,'maximize':3}[verb])
    u.GetForegroundWindow.restype=wt.HWND
    for _ in range(12):
        check()
        if verb=='focus':
            u.SetForegroundWindow(h)
        status={'focus':u.GetForegroundWindow()==win['hwnd'],'minimize':bool(u.IsIconic(h)),
                'maximize':bool(u.IsZoomed(h)),'restore':not (u.IsZoomed(h) or u.IsIconic(h))}
        if status[verb]:
            return dict(verified=True,message='已验证窗口状态。')
        stop_event.wait(.09)
    return dict(verified=False,message='已请求改变窗口状态，Windows 未确认。')


def native_controls(win):
    """Legacy WinForms can expose every child as a UIA Pane. Scope fallback to native controls."""
    u=ct.windll.user32
    handles=[]
    @ct.WINFUNCTYPE(wt.BOOL,wt.HWND,wt.LPARAM)
    def visit(h,_):
        handle=wt.HWND(h)
        if not u.IsWindowVisible(handle) or not u.IsWindowEnabled(handle):
            return True
        cls=ct.create_unicode_buffer(256)
        u.GetClassNameW(handle,cls,256)
        match=re.fullmatch(r'(?:WindowsForms\d+\.)?(Edit|Button)(?:\.app\..+)?',cls.value,re.I)
        if not match:
            return True
        pid=wt.DWORD()
        u.GetWindowThreadProcessId(handle,ct.byref(pid))
        if pid.value!=win['pid']:
            return True
        style=u.GetWindowLongW(handle,-16)
        edit=match[1].lower()=='edit'
        if (edit and style&(0x20|0x800)) or (not edit and (style&15) not in (0,1,11)):
            return True
        handles.append((h,edit))
        return len(handles)<100
    u.EnumChildWindows(wt.HWND(win['hwnd']),visit,0)
    for h,edit in handles:
        try:
            if edit:
                if editor_message(h,0xD2) or editor_message(h,14)!=0:
                    continue
                name=''
            else:
                name=note_contents(h).replace('&','').strip()
                if not 0<len(name)<=128:
                    continue
            yield dict(id='native:'+str(h),name=name,action='fill' if edit else 'invoke',
                       kind='Edit' if edit else 'Button',native=h)
        except ValueError:
            continue


def controls(win,cancellable=False):
    if RESTRICTED.search(win['title']) or SENSITIVE.search(win['title']):
        raise ValueError('请手动操作登录、付款或受保护的窗口。')
    rows=ps(dict(op='list',**win),cancellable)
    if not any(r['action']=='fill' or r['name'] not in ('Close','Maximize','Minimize','System') for r in rows):
        rows.extend(native_controls(win))
    allowed={}
    for row in rows:
        if row.get('action') not in ('fill','select','invoke'):
            continue
        if RESTRICTED.search(row['name']+' '+row['id']) or SENSITIVE.search(row['name']):
            continue
        if row['action']=='invoke' and re.fullmatch(r'OK|Yes|Run|Apply|Accept|确定|是|执行|运行|应用|同意',row['name'],re.I):
            continue
        allowed[key(win['id'],row['id'],row['action'],row['name'])]=row
    return allowed


def apply_control(win,step):
    possible=controls(win,True)
    row=possible.get(step.get('control'))
    if not row:
        raise ValueError('找不到同一个控件，已停止。请重新检查窗口。')
    text=step.get('text','')
    if row['action']=='fill' and (not isinstance(text,str) or not 0<len(text)<=1000 or
                                  re.search(r'[\x00-\x1f]',text)):
        raise ValueError('仅允许在空白输入框中填入一行普通文字。')
    check()
    if row.get('native'):
        h=row['native']
        if row not in list(native_controls(current(win['id']))):
            raise ValueError('控件已改变。')
        check()
        if row['action']=='fill':
            editor_message(h,12,0,ct.c_wchar_p(text))
            ok=note_contents(h)==text
            return dict(verified=ok,message='已填入并核对文字。' if ok else '无法验证输入结果，请检查。')
        editor_message(h,0xF5)
        return dict(verified=False,message='已请求点击，请查看软件中的结果。')
    result=ps(dict(op='act',hwnd=win['hwnd'],pid=win['pid'],title=win['title'],text=text,**row),True)
    result['message']={'filled':'已填入并核对内容。','selected':'已选中标签。'}.get(
        result['status'],'已请求点击，请查看软件中的结果。') if result['verified'] else '已发出操作请求，结果需在软件中核对。'
    return result


def best_window(app, before, marker=''):
    name=norm(app)
    hinted=norm(HINTS.get(name,name))
    for _ in range(25):
        check()
        hits=[]
        for w in windows():
            if marker:
                if marker.lower() not in w['title'].lower():
                    continue
            elif norm(w['app'])!=hinted and not (len(name)>=3 and name in norm(w['title'])):
                continue
            hits.append(w)
        new=[w for w in hits if w['hwnd'] not in before]
        if len(new)==1:
            return new[0]
        if len(hits)==1 and (marker or _>=6):
            return hits[0]
        stop_event.wait(.18)
    return None


def launch(row,verb=None):
    before={w['hwnd'] for w in windows()}
    check()
    target=row['target']
    if row['kind']=='app':
        subprocess.Popen([str(SYSTEM/'explorer.exe'),'shell:AppsFolder\\'+target])
    elif row['kind']=='shortcut':
        os.startfile(target)
    elif row['kind']=='system' and target in ('calc.exe','notepad.exe'):
        subprocess.Popen([str(SYSTEM/'System32'/target)])
    else:
        raise ValueError('启动项已失效，请刷新列表。')
    w=best_window(row['name'],before)
    if not w:
        return dict(verified=False,message='已请求启动，未能唯一识别窗口。请在「已打开」中选择。')
    result=dict(verified=True,message='已找到窗口 · '+w['title'],window=public(w))
    if verb:
        checked=window_action(w,verb)
        result.update(checked)
    return result


def save_docx(path,text):
    # Generate a new, macro-free Word file. No templates, network references or user paths.
    paragraphs=''.join('<w:p><w:r><w:t xml:space="preserve">'+escape(line)+'</w:t></w:r></w:p>'
                       for line in text.splitlines())
    with ZipFile(path,'x',ZIP_DEFLATED) as file:
        file.writestr('[Content_Types].xml','<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>')
        file.writestr('_rels/.rels','<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>')
        file.writestr('word/document.xml','<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>'+paragraphs+'</w:body></w:document>')
    with ZipFile(path) as file:
        if file.testzip():
            raise ValueError('Word 草稿未通过校验。')


def draft(app,text):
    if app not in ('notepad','word') or not isinstance(text,str) or not 1<=len(text.strip())<=12000 or re.search(r'[\x00-\x08\x0b\x0c\x0e-\x1f]',text):
        raise ValueError('请先输入草稿正文（最多 12000 字）。')
    before={w['hwnd'] for w in windows()}
    check()
    DRAFTS.mkdir(exist_ok=True)
    if DRAFTS.resolve().parent!=ROOT:
        raise ValueError('草稿文件夹不可用。')
    stem='Jarvis-'+datetime.now().strftime('%Y%m%d-%H%M%S')+'-'+secrets.token_hex(3)
    path=DRAFTS/(stem+('.txt' if app=='notepad' else '.docx'))
    if app=='notepad':
        with path.open('x',encoding='utf-8-sig') as file:
            file.write(text)
        if path.read_text(encoding='utf-8-sig')!=text.replace('\r\n','\n'):
            raise ValueError('未能验证草稿内容。')
    else:
        save_docx(path,text)
    check()
    try:
        if app=='notepad':
            subprocess.Popen([str(SYSTEM/'System32/notepad.exe'),str(path)])
        else:
            os.startfile(str(path))
    except OSError:
        return dict(verified=False,message='已保存草稿，未能启动编辑器。文件位于 '+str(path))
    w=best_window(app,before,stem)
    return dict(verified=bool(w),message='已保存 '+str(path)+('，已找到文档窗口。' if w else '，请检查编辑器是否打开。'),
                window=public(w) if w else None)


def dispatch(step):
    op=step['op']
    if op=='launch':
        if step.get('verb') not in (None,'minimize','maximize','restore','focus'):
            raise ValueError('启动选项不支持。')
        row=catalog.get(step['app'])
        if not row:
            raise ValueError('软件列表已更新，请重新选择。')
        return launch(row,step.get('verb'))
    if op=='window':
        return window_action(current(step['window']),step['verb'])
    if op=='control':
        return apply_control(current(step['window']),step)
    if op=='append':
        return append_note(current(step['window']),step['text'])
    if op=='draft':
        return draft(step['app'],step['text'])
    if op=='search':
        query=step['query']
        if not isinstance(query,str) or not 1<=len(query)<=400:
            raise ValueError('搜索词无效。')
        check()
        os.startfile('https://www.google.com/search?q='+quote_plus(query))
        return dict(verified=False,message='已将搜索交给默认浏览器。')
    raise ValueError('未知电脑操作。')


def watch_stop(done):
    # Read only the emergency shortcut, and only for the duration of a job.
    get=ct.windll.user32.GetAsyncKeyState
    while not done.wait(.07):
        if get(0x77)&0x8000:
            stop_event.set()
            return


def handle(data):
    op=data['op']
    if op=='stop':
        stop_event.set()
        return {'stopped':True}
    if op=='apps':
        return scan(bool(data.get('refresh')))
    if op=='windows':
        return [public(w) for w in windows()]
    if op=='controls':
        return [dict(id=k,name=v['name'],action=v['action'],kind=v['kind'])
                for k,v in controls(current(data['window'])).items()]
    if op!='execute' or data.get('confirmed') is not True:
        raise ValueError('需要确认操作。')
    if not run_lock.acquire(blocking=False):
        raise ValueError('已有操作进行中，请等待或停止。')
    done=threading.Event()
    try:
        stop_event.clear()
        if os.name=='nt':
            threading.Thread(target=watch_stop,args=(done,),daemon=True).start()
        result=dispatch(data['step'])
        check()
        return result
    finally:
        done.set()
        run_lock.release()

