"""Private Ollama runtime for JARVIS. Downloads only on explicit setup."""
import atexit
from contextlib import contextmanager
from contextvars import ContextVar
import http.client
import pulse
import json
import os
from pathlib import Path
import subprocess
import threading
import ctypes
import socket
import select
import time
from urllib import request
from urllib.error import HTTPError

HOME = Path(__file__).resolve().parent / '.local-ai'
EXE = HOME / 'ollama.exe'
MODEL = 'qwen3.5:2b'
DEEP_MODEL = 'qwen3.5:4b'
EXPERT_MODEL = 'qwen3.5:9b'
EMBED_MODEL = 'qwen3-embedding:0.6b'
HOST = '127.0.0.1:11439'
BASE = 'http://' + HOST
_lock = threading.Lock()
_stopped=threading.Event()
_process = None
_accelerator = None
_lane_lock=threading.Lock()
_accelerator_url=''
_retry_after=0
_policy='按需调度'
_scheduled=False


def schedule(enabled=True):
    global _scheduled
    _scheduled=enabled and os.getenv('JARVIS_DUAL','1')!='0' and os.getenv('JARVIS_GPU')!='1'


def stopping():
    return _stopped.is_set()


def request_stop():
    _stopped.set()


def resources():
    if os.name!='nt':
        return 0,0
    import vision
    gpu=vision.gpu()
    # MEMORYSTATUSEX begins with two DWORDs, then seven DWORDLONGs.
    info=(ctypes.c_uint64*8)()
    info[0]=ctypes.sizeof(info)
    if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(info)):
        return 0,0
    return info[2]//1048576,gpu.get('vramTotal',0)-gpu.get('vram',0)


def runtime():
    return dict(policy=_policy,dual=_scheduled,second=bool(_accelerator and _accelerator.poll() is None))


BUDGET={EXPERT_MODEL:8900,DEEP_MODEL:4500,MODEL:2400,EMBED_MODEL:1500}
_last_choice=(None,0)
_seen=set()
REQUEST_BUDGET={MODEL:3100,DEEP_MODEL:5200,EXPERT_MODEL:9200,EMBED_MODEL:1500}


def budget(ram,loaded,vram=0):
    if type(ram) is not int or not 0<ram<=2**24:
        return 0
    if not isinstance(loaded,(list,tuple)):return 0
    if type(vram) is not int or not 0<=vram<=2**20:vram=0
    # Only one main-service runner is evictable. Never count the accelerator.
    cpu=gpu=0
    for m in loaded:
        if isinstance(m,dict) and isinstance(m.get('name'),str) and m['name'] in BUDGET:
            size,gpu_size=m.get('size',0),m.get('size_vram',0)
            if type(size) is not int or type(gpu_size) is not int or not 0<=gpu_size<=size<=BUDGET[m['name']]*1048576:
                continue
            size//=1048576
            gpu=gpu_size//1048576
            cpu=size-gpu
            break
    ram+=cpu
    return ram+(max(0,vram+gpu-768) if ram>=5000 and vram else 0)


def capacity(names,ram,loaded,vram=0):
    available=budget(ram,loaded,vram)
    return next((m for m in (EXPERT_MODEL,DEEP_MODEL,MODEL) if m in (names or ()) and available>=BUDGET[m]),None)


def inventory():
    ram,vram=resources()
    with endpoint('/api/ps',timeout=1) as response:
        loaded=json.load(response)['models']
    return ram,loaded,vram if os.environ.get('JARVIS_GPU')=='1' else 0


def choose():
    global _last_choice
    names=installed()
    if not names:
        return None
    try:
        ram,loaded,vram=inventory()
        with pulse.gate:
            # A main-lane caller will wait for its predecessor. Only the
            # separate accelerator may remain active at dispatch time.
            ram-=pulse.reservations.get('fast',0)
            available=budget(ram,loaded,vram)
            now=time.monotonic()
            eligible=[m for m in (EXPERT_MODEL,DEEP_MODEL,MODEL) if m in names and available>=REQUEST_BUDGET[m]
                      and pulse.failures.get(m,(0,0))[1]<=now]
            best=next(iter(eligible),None)
            old,stamp=_last_choice
            if best and old in eligible and BUDGET[best]>BUDGET[old] and now-stamp<20:
                return old
            if old!=best:
                _last_choice=best,time.monotonic()
            return best
    except (OSError,ValueError,KeyError,TypeError,AttributeError):
        return None


def _context_extra(body):
    ctx=body.get('options',{}).get('num_ctx',4096)
    return (max(0,ctx-4096)+3)//4


def admit(body):
    model=body['model']
    names=installed()
    if availability(names,model)=='unavailable':
        # Only retry a metadata read, never the inference or any write.
        time.sleep(.25)
        pulse.check()
        names=installed()
        if availability(names,model)=='unavailable':
            raise AccessDenied('先前可见的模型清单暂不可读，请检查本机文件访问权限。')
    if model not in (names or ()):
        raise ValueError('无法确认所选模型已安装，请检查本地服务或更换模型。')
    try:
        ram,loaded,vram=inventory()
        available=budget(ram,loaded,vram)
        need=REQUEST_BUDGET[model]+_context_extra(body)
    except (OSError,KeyError,ValueError,TypeError,AttributeError):
        raise pulse.ResourceLimit('无法读取本机资源，暂缓推理。') from None
    if available<need:
        raise pulse.ResourceLimit('本机余量不足，请选择较小模型或释放内存。')
    reserved=max(0,need-(available-ram))
    pulse.reserve(reserved,ram)
    state=pulse._active.get()
    if state is not None:
        current=next((m for m in loaded if isinstance(m,dict) and m.get('name')==model),{})
        size,gpu=current.get('size'),current.get('size_vram')
        valid=type(size)==type(gpu)==int and 0<=gpu<=size<=BUDGET[model]*1048576
        state['allocation']=dict(reservedMiB=reserved,extraContextMiB=_context_extra(body),
            beforeCpuMiB=(size-gpu)//1048576 if valid else None,beforeGpuMiB=gpu//1048576 if valid else None)


_single=ContextVar('single_generation',default=False)


@contextmanager
def single_generation():
    token=_single.set(True)
    try:yield
    finally:_single.reset(token)


def structured(prompt,schema,limit=640):
    """One local schema-bound response. No actions, documents or conversation history."""
    import pulse
    start()
    initial=choose()
    choices=[EXPERT_MODEL,DEEP_MODEL,MODEL]
    if _single.get() and not initial:
        # Only re-probe readiness before a generation starts, never repeat inference.
        for delay in (.25,.75,1.5,2.5):
            pulse.check()
            time.sleep(delay)
            pulse.check()
            initial=choose()
            if initial:break
        if not initial:raise pulse.ResourceLimit('等待后仍无可用模型。已暂停，请检查内存和安装清单。')
    if not initial:
        raise ValueError('无可用模型，请检查内存和安装清单。')
    options=[m for m in choices[choices.index(initial):] if m in (installed() or ())][:2]
    for model in (options[:1] if _single.get() else options):
        body=dict(model=model,format=schema,stream=False,think=False,keep_alive='1m',
                  options=dict(num_ctx=4096,num_predict=limit,temperature=.1),
                  messages=[dict(role='user',content=prompt)])
        try:
            with pulse.slot(model),infer(body,timeout=240) as response:
                data=json.load(response)
            if _single.get() and data.get('model')!=model:raise ValueError('模型回执不匹配。')
            return json.loads(data['message']['content']),model
        except (pulse.Cancelled,AccessDenied):
            raise
        except (OSError,ValueError,TypeError,KeyError) as exc:
            if _single.get() and isinstance(exc,pulse.ResourceLimit):raise
            pulse.check()
    raise ValueError('本机模型未返回有效结构，请检查模型安装和可用内存。')


def _gpu_service():
    global _accelerator,_accelerator_url,_retry_after,_policy
    with _lane_lock:
        pulse.check()
        if _stopped.is_set(): raise pulse.Cancelled('服务已停止。')
        if time.monotonic()<_retry_after:
            return ''
        ram,vram=resources()
        if _accelerator and _accelerator.poll() is None:
            try:
                with _client.open(_accelerator_url+'/api/ps',timeout=1) as response:
                    loaded=any(m.get('name')==MODEL for m in json.load(response)['models'])
                if loaded:
                    return _accelerator_url
                if ram>=2800 and vram>=3000:
                    return _accelerator_url
            except (OSError,KeyError,ValueError):
                _retry_after=time.monotonic()+30
            _policy='加速服务暂缓 · 主服务接管'
            return ''
        if ram<2800 or vram<3000:
            _policy='资源紧张 · 单服务排队'
            return ''
        with socket.socket() as probe:
            probe.bind(('127.0.0.1',0))
            host='127.0.0.1:'+str(probe.getsockname()[1])
        cache=HOME/'cuda-cache'
        cache.mkdir(exist_ok=True)
        env=dict(os.environ,OLLAMA_HOST=host,OLLAMA_MODELS=str(HOME/'models'),OLLAMA_NO_CLOUD='1',
                 OLLAMA_KEEP_ALIVE='45s',OLLAMA_NUM_PARALLEL='1',OLLAMA_MAX_LOADED_MODELS='1',
                 USERPROFILE=str(HOME),HOME=str(HOME),CUDA_CACHE_PATH=str(cache))
        for key in ('ANTHROPIC_API_KEY','JARVIS_HA_TOKEN','OLLAMA_API_KEY','OLLAMA_ORIGINS','GOOGLE_ROUTES_API_KEY'):
            env.pop(key,None)
        with (HOME/'accelerator.log').open('wb') as log:
            pulse.check()
            if stopping(): raise pulse.Cancelled('服务已停止。')
            _accelerator=subprocess.Popen([str(EXE),'serve'],cwd=HOME,env=env,
                creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0),stdin=subprocess.DEVNULL,stdout=log,stderr=log)
        _accelerator_url='http://'+host
        for _ in range(32):
            pulse.check()
            if stopping(): raise pulse.Cancelled('服务已停止。')
            if _accelerator.poll() is not None:
                break
            try:
                with _client.open(_accelerator_url+'/api/tags',timeout=.5) as r:
                    names={m['name'] for m in json.load(r)['models']}
                if MODEL in names and _accelerator.poll() is None:
                    return _accelerator_url
            except (OSError,ValueError,KeyError):
                pass
            time.sleep(.2)
        if _accelerator.poll() is None:
            _accelerator.terminate()
        _retry_after=time.monotonic()+60
        _policy='加速服务不可用 · 单服务排队'
        return ''


def infer(body,timeout):
    """Dispatch inference only. Never replay streamed tokens or actions."""
    global _policy,_retry_after
    pulse.ready(body['model'])
    if _scheduled and body['model']==MODEL and HOST.endswith(':11439'):
        try:
            url=_gpu_service()
        except pulse.Cancelled:
            raise
        except (ValueError,OSError):
            url=''
            _retry_after=time.monotonic()+60
            _policy='加速服务未就绪 · 转入主服务队列'
        try:
            if url and time.monotonic()>=_retry_after:
                data={**body,'keep_alive':'45s'}
                req=request.Request(url+'/api/chat',json.dumps(data).encode(),{'Content-Type':'application/json'})
                pulse.reserve(1200+_context_extra(body),resources()[0])
                pulse.check()
                res=_open(req,timeout)
                _policy='2B 加速服务 · 4B 主服务'
                return res
        except pulse.Cancelled:
            raise
        except (OSError,ValueError):
            _retry_after=time.monotonic()+60
            _policy='加速请求失败 · 后续请求由主服务接管'
            raise
    pulse.claim_main()
    return endpoint('/api/chat',body,timeout=timeout)


class NoRedirect(request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class InterruptibleSocket(socket.socket):
    """Poll only idle local reads, without consuming any buffered HTTP bytes."""
    def recv_into(self,*args,**kwargs):
        while True:
            pulse.check()
            if stopping():
                raise pulse.Cancelled('服务已停止。')
            remaining=self.deadline-time.monotonic()
            if remaining<=0:
                raise TimeoutError('本地推理超时。')
            if select.select([self],[],[],min(.12,remaining))[0]:
                return super().recv_into(*args,**kwargs)


class Connection(http.client.HTTPConnection):
    def connect(self):
        super().connect()
        if self.timeout and self.host=='127.0.0.1' and pulse._active.get():
            self.sock=InterruptibleSocket(fileno=self.sock.detach())
            self.sock.settimeout(self.timeout)
            self.sock.deadline=time.monotonic()+self.timeout


class LocalHTTP(request.HTTPHandler):
    def http_open(self,req):
        return self.do_open(Connection,req)


# Keep loopback prompts out of system HTTP proxies and never follow redirects.
_client = request.build_opener(request.ProxyHandler({}), NoRedirect(),LocalHTTP())


def endpoint(path, payload=None, timeout=2):
    if path in ('/api/chat','/api/embed') and pulse._active.get():
        admit(payload)
        pulse.check()
    body = json.dumps(payload, ensure_ascii=False).encode('utf-8') if payload is not None else None
    req = request.Request(BASE + path, body, {'Content-Type': 'application/json'})
    return _open(req,timeout)


def _open(req,timeout):
    if pulse._active.get():
        pulse.check()
    try:
        return _client.open(req, timeout=timeout)
    except HTTPError as exc:
        if exc.code!=500 or not pulse._active.get():
            raise
        try:
            if b'access is denied' in exc.read(4096).lower():
                raise AccessDenied('本地模型服务拒绝访问。请检查当前账户对模型目录和临时目录的权限。') from exc
        except OSError:
            pass
        finally:
            exc.close()
        raise
    except OSError:
        pulse.check()
        raise


class AccessDenied(ValueError):
    pass


def installed():
    try:
        with endpoint('/api/tags', timeout=1.5) as res:
            names={m['name'] for m in json.load(res)['models']}
            _seen.update(names.intersection(BUDGET))
            return names
    except pulse.Cancelled:
        raise
    except (OSError, ValueError, KeyError, TypeError):
        return None


def availability(names,model):
    if names is None:
        return 'offline'
    return 'ready' if model in names else 'unavailable' if model in _seen else 'missing'


def status(model=MODEL):
    return availability(installed(),model)


def start():
    global _process
    with _lock:
        pulse.check()
        if _stopped.is_set(): raise pulse.Cancelled('服务已停止。')
        if status() != 'offline':
            return
        if not EXE.is_file():
            raise ValueError('未找到便携版 Ollama，请检查 .local-ai 文件夹。')
        env = dict(os.environ, OLLAMA_HOST=HOST, OLLAMA_MODELS=str(HOME / 'models'),
                   OLLAMA_NO_CLOUD='1', OLLAMA_NUM_PARALLEL='1', OLLAMA_MAX_LOADED_MODELS='1',
                   OLLAMA_KEEP_ALIVE='2m', OLLAMA_CONTEXT_LENGTH='4096',
                   USERPROFILE=str(HOME), HOME=str(HOME))
        for key in ('ANTHROPIC_API_KEY', 'JARVIS_HA_TOKEN', 'OLLAMA_API_KEY', 'OLLAMA_ORIGINS','GOOGLE_ROUTES_API_KEY'):
            env.pop(key, None)
        if os.environ.get('JARVIS_GPU') == '1':
            cache = HOME / 'cuda-cache'
            cache.mkdir(exist_ok=True)
            env['CUDA_CACHE_PATH'] = str(cache)
        else:
            env['CUDA_VISIBLE_DEVICES'] = '-1'
        if _process is None or _process.poll() is not None:
            pulse.check()
            if stopping(): raise pulse.Cancelled('服务已停止。')
            logname='runtime.log' if HOST.endswith(':11439') else 'evaluation.log' if HOST.endswith(':11441') else 'setup.log'
            with (HOME / logname).open('wb') as log:
                _process = subprocess.Popen([str(EXE), 'serve'], cwd=HOME, env=env,
                                            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
                                            stdin=subprocess.DEVNULL, stdout=log, stderr=log)
        for _ in range(40):
            pulse.check()
            if _stopped.is_set(): raise pulse.Cancelled('服务已停止。')
            if _process.poll() is not None:
                break
            if status() != 'offline':
                return
            time.sleep(.25)
        raise ValueError('Ollama 启动失败，请检查 .local-ai/runtime.log。')


@atexit.register
def stop():
    _stopped.set()
    for child in (_accelerator,_process):
        if child and child.poll() is None:
            try:
                child.terminate()
                try:
                    child.wait(timeout=8)
                except subprocess.TimeoutExpired:
                    child.kill()
                    child.wait(timeout=2)
            except (OSError,subprocess.TimeoutExpired):
                print('Local AI child shutdown incomplete.')


def pull(model):
    start()
    last = -1
    with endpoint('/api/pull', dict(model=model, stream=True), timeout=180) as stream:
        for line in stream:
            event = json.loads(line)
            if event.get('error'):
                raise ValueError(event['error'])
            if event.get('total', 0) > 10000000:
                percent = int(100 * event.get('completed', 0) / event['total'])
                if percent // 10 != last:
                    print('Download:', percent, '% of', event['total'], flush=True)
                    last = percent // 10
            elif not event.get('total'):
                print(event['status'], flush=True)
    if status(model) != 'ready':
        raise ValueError('模型尚未就绪。')


if __name__ == '__main__':
    import argparse
    p = argparse.ArgumentParser()
    p.add_argument('--pull', action='store_true')
    models = p.add_mutually_exclusive_group()
    models.add_argument('--deep', action='store_true')
    models.add_argument('--expert', action='store_true')
    models.add_argument('--embed', action='store_true')
    args = p.parse_args()
    model = EMBED_MODEL if args.embed else EXPERT_MODEL if args.expert else DEEP_MODEL if args.deep else MODEL
    if args.pull:
        HOST = '127.0.0.1:11440'
        BASE = 'http://' + HOST
        pull(model)
    print(model, status(model))

