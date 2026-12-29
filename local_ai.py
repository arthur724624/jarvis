"""Private Ollama runtime for JARVIS. Downloads only on explicit setup."""
import atexit
import engine246
import tempfile
from contextlib import contextmanager
from contextvars import ContextVar
import http.client
import pulse
import json
import os
from pathlib import Path
import subprocess
import threading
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


_mode='legacy'
_last_device=None
_last_denial=''
_recover_at=0
_recover_model=''
_whole_after=0
_actor=ContextVar('actor',default=None)
_MODEL_DIR=HOME/'models'


def preference():
    try:
        mode=(HOME/'compute-mode').read_text('ascii').strip()
        return mode if mode in ('cpu','auto','gpu','legacy') else 'legacy'
    except (OSError,UnicodeError):return 'legacy'


def set_preference(mode,confirmed):
    if confirmed is not True or mode not in ('cpu','auto','gpu','legacy'):
        raise ValueError('请确认新的推理设备策略。')
    HOME.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=HOME) as t:
        p=Path(t)/'mode'
        p.write_text(mode,encoding='ascii')
        p.replace(HOME/'compute-mode')
    return dict(pending=mode,restart=mode!=_mode)


def diagnostics():
    data=engine246.inspect()
    total=(data.get('gpu') or {}).get('totalMiB')
    # By the size of the card. The free part also shrinks because of our own loaded model.
    data['whole']=[m for m in (MODEL,DEEP_MODEL) if type(total)==int and engine246.whole(m==DEEP_MODEL,total-150,total)]
    with pulse.gate:
        last=pulse.samples[-1] if pulse.samples else {}
        data.update(mode=_mode,pending=preference(),reason=_last_denial,path='idle',
                    active=len(pulse.running),queued=len(pulse.waiting),
                    generation={k:last.get(k) for k in ('first','rate','model')})
    prev=_last_device
    if prev:
        lane,url,child,model,role,stamp=prev
        data.update(service=lane,role=role,lastModel=model,lastAt=int(stamp))
        data.update(engine246.owned(_client,url,child,model))
        if data['path'] in ('cpu','mixed','gpu'):
            try:
                with _client.open(url+'/api/version',timeout=1) as r:
                    data['version']=json.load(r)['version']
            except (ValueError,OSError,KeyError,TypeError):pass
        if _last_device is not prev or (child is not (_process if lane=='main' else _accelerator)):
            data.update(path='stale',vramBytes=None)
    return data


def accelerator_allowed():
    keys=('CUDA_VISIBLE_DEVICES','NVIDIA_VISIBLE_DEVICES','GPU_DEVICE_ORDINAL')
    return os.getenv('JARVIS_DUAL','1')!='0' and all(
        os.getenv(k,'1').strip().lower() not in ('','-1','none','void') for k in keys)


def schedule(enabled=True):
    global _scheduled,_mode
    _mode=preference() if enabled else 'legacy'
    _scheduled=enabled and _mode=='legacy' and accelerator_allowed() and os.getenv('JARVIS_GPU')!='1'


def stopping():
    return _stopped.is_set()


def request_stop():
    _stopped.set()


def resources(card=True):
    """Free memory and free card memory in MiB. A sleeping card takes 1 to 2 seconds to answer, so ask it only if its number is used."""
    ram=engine246.memory()[1]
    if not ram:
        return 0,0
    import vision
    return ram,vision.gpu().get('vramFree',0) if card else 0


def runtime():
    return dict(mode=_mode,policy=_policy,dual=_scheduled,second=bool(_accelerator and _accelerator.poll() is None))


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
    return ram+cpu


def capacity(names,ram,loaded,vram=0):
    available=budget(ram,loaded,vram)
    # Legacy sizing estimate (not admission). Runtime never borrows this headroom.
    if available>=5000 and type(vram)==int and 0<vram<=2**20:available+=max(0,vram-768)
    return next((m for m in (EXPERT_MODEL,DEEP_MODEL,MODEL) if m in (names or ()) and available>=BUDGET[m]),None)


def inventory():
    ram,vram=resources(os.environ.get('JARVIS_GPU')=='1')
    with endpoint('/api/ps',timeout=1) as response:
        loaded=json.load(response)['models']
    return ram,loaded,vram


def available_for(model,ram,loaded):
    # Reuse only resident CPU bytes for the same model. A different model
    # can be reclaimed only by the owner, after its generation has ended.
    if not isinstance(loaded,(list,tuple)):return 0
    same=[row for row in loaded if isinstance(row,dict) and row.get('name')==model and 'size_vram' in row]
    return budget(ram,same)


def _held(model,row,child):
    """MiB that a loaded model already takes out of the free memory. Its next answer does not need them again."""
    held=engine246.footprint(child)
    if held is None:
        held=max(0,row['bytes']-row['vramBytes'])//1048576 if row['path'] in ('cpu','mixed','gpu') else 0
    return min(held,BUDGET[model])


def _room(model,ram,loaded):
    """Free MiB for the next answer of the main service, with what its loaded model already holds."""
    row=engine246.resident(loaded,model)
    if row['path'] in ('cpu','mixed','gpu') and engine246.footprint(_process) is not None:
        return ram+_held(model,row,_process)
    return available_for(model,ram,loaded)


def choose(*,expert=False):
    global _last_choice
    names=installed()
    if not names:
        return None
    try:
        ram,loaded,vram=inventory()
        # This credit is for selection only. The selected service must independently
        # validate its own residency and budget at dispatch, including CPU fallback.
        # There is one lane, so whatever the card service holds is reused or makes room.
        spare=0
        if _mode in ('auto','gpu') and _accelerator and accelerator_allowed():
            spare=_held(DEEP_MODEL,engine246.owned(_client,_accelerator_url,_accelerator,DEEP_MODEL),_accelerator)
        with pulse.gate:
            # A main-lane caller will wait for its predecessor. Only the
            # separate accelerator may remain active at dispatch time.
            ram-=pulse.reservations.get('fast',0)
            now=time.monotonic()
            eligible=[m for m in ((EXPERT_MODEL,DEEP_MODEL,MODEL) if expert else (DEEP_MODEL,MODEL)) if m in names and _room(m,ram,loaded)+(spare if m!=EXPERT_MODEL else 0)>=REQUEST_BUDGET[m]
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


def quick():
    """Model for a short question. A 4B that is already on the card answers sooner than a change to the 2B."""
    if _mode in ('auto','gpu') and _accelerator and accelerator_allowed():
        row=engine246.owned(_client,_accelerator_url,_accelerator,DEEP_MODEL)
        if row['path']=='gpu' and row.get('context')==4096:return DEEP_MODEL
    return MODEL


def _context_extra(body):
    ctx=body.get('options',{}).get('num_ctx',4096)
    return (max(0,ctx-4096)+3)//4


def admit(body):
    global _last_denial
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
        available=_room(model,ram,loaded)
        need=REQUEST_BUDGET[model]+_context_extra(body)
    except (OSError,KeyError,ValueError,TypeError,AttributeError):
        raise pulse.ResourceLimit('无法读取本机资源，暂缓推理。') from None
    if available<need:
        _last_denial=f'可用 {ram} MiB，含可复用部分 {available} MiB，最低要求 {need} MiB，请等待或选较小模型。'
        raise pulse.ResourceLimit(_last_denial)
    reserved=max(0,need-(available-ram))
    pulse.reserve(reserved,ram)
    state=pulse._active.get()
    if state is not None:
        current=next((m for m in loaded if isinstance(m,dict) and m.get('name')==model),{})
        size,gpu=current.get('size'),current.get('size_vram')
        valid=type(size)==type(gpu)==int and 0<=gpu<=size<=BUDGET[model]*1048576
        state['allocation']=dict(reservedMiB=reserved,extraContextMiB=_context_extra(body),
            beforeCpuMiB=(size-gpu)//1048576 if valid else None,beforeGpuMiB=gpu//1048576 if valid else None)


_forced=ContextVar('forced_model',default=None)
_single=ContextVar('single_generation',default=False)


@contextmanager
def single_generation(mode='auto',actor=None):
    if mode not in ('2b','4b','auto'):raise ValueError('未知模型档位。')
    token=_single.set(True)
    role=_actor.set(actor or _actor.get())
    force=_forced.set({'2b':MODEL,'4b':DEEP_MODEL}.get(mode))
    try:yield
    finally:
        _forced.reset(force)
        _actor.reset(role)
        _single.reset(token)


def release_after_stage(model):
    """Only the completed, exclusively held inference stage can release its own runner."""
    lane=(pulse._active.get() or {}).get('lane')
    prev=_last_device
    if not prev or lane!='main' or model!=DEEP_MODEL or prev[3]!=model:return
    service,url,child,*_=prev
    if child is None or child is not (_process if service=='main' else _accelerator):return
    try:
        total,free=engine246.memory()
        if not free or not total or free>=REQUEST_BUDGET[model]:return
        row=engine246.owned(_client,url,child,model)
        if row['path'] not in ('mixed','cpu','gpu'):return
        if free+_held(model,row,child)>=REQUEST_BUDGET[model]+192:return
        pulse.check()
        if prev is not _last_device or child.poll() is not None or stopping():return
        req=request.Request(url+'/api/generate',json.dumps(dict(model=model,keep_alive=0)).encode(),
                            {'Content-Type':'application/json'})
        with _open(req,8) as res:
            if json.load(res).get('done') is not True:return
        # Recheck RAM for the next stage. Never count an unload receipt as free RAM.
        for delay in (.15,.35,.75,1.25):
            pulse.check()
            if (engine246.memory()[1] or 0)>=REQUEST_BUDGET[model]:break
            time.sleep(delay)
    except pulse.Cancelled:raise
    except (OSError,ValueError,TypeError,KeyError,AttributeError):
        # A maintenance failure must not lose a finished draft or replay its generation.
        pulse.fault('MODEL')


def structured(prompt,schema,limit=640):
    """One local schema-bound response. No actions, documents or conversation history."""
    import pulse
    start()
    forced=_forced.get()
    if forced and forced not in (installed() or ()):
        raise ValueError('指定模型未安装或未就绪，本次不会换档。')
    initial=forced or choose()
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
    options=[forced] if forced else [m for m in choices[choices.index(initial):] if m in (installed() or ())][:2]
    for model in (options[:1] if _single.get() else options):
        body=dict(model=model,format=schema,stream=False,think=False,keep_alive='1m',
                  options=dict(num_ctx=4096,num_predict=limit,temperature=.1),
                  messages=[dict(role='user',content=prompt)])
        try:
            with pulse.slot(model):
                with infer(body,timeout=240) as response:
                    data=json.load(response)
                if _single.get() and data.get('model')!=model:raise ValueError('模型回执不匹配。')
                if _single.get() and data.get('done') is True and not data.get('error'):
                    release_after_stage(model)
            return json.loads(data['message']['content']),model
        except (pulse.Cancelled,AccessDenied):
            raise
        except (OSError,ValueError,TypeError,KeyError) as exc:
            if _single.get() and isinstance(exc,pulse.ResourceLimit):raise
            pulse.check()
    raise ValueError('本机模型未返回有效结构，请检查模型安装和可用内存。')


def _gpu_service(model=MODEL,managed=False):
    global _accelerator,_accelerator_url,_retry_after,_policy
    with _lane_lock:
        pulse.check()
        if _stopped.is_set(): raise pulse.Cancelled('服务已停止。')
        if time.monotonic()<_retry_after:
            return ''
        if _accelerator and _accelerator.poll() is None:
            if managed:return _accelerator_url
            try:
                with _client.open(_accelerator_url+'/api/ps',timeout=1) as response:
                    loaded=any(m.get('name')==model for m in json.load(response)['models'])
                if loaded:
                    return _accelerator_url
                ram,vram=resources()
                if ram>=2800 and vram>=3000:
                    return _accelerator_url
            except (OSError,KeyError,ValueError):
                _retry_after=time.monotonic()+30
            _policy='加速服务暂缓 · 主服务接管'
            return ''
        # The scheduler has checked a managed request already.
        ram,vram=(2800,3000) if managed else resources()
        if ram<2800 or vram<3000:
            _policy='资源紧张 · 单服务排队'
            return ''
        with socket.socket() as probe:
            probe.bind(('127.0.0.1',0))
            host='127.0.0.1:'+str(probe.getsockname()[1])
        cache=HOME/'cuda-cache'
        cache.mkdir(exist_ok=True)
        env=dict(os.environ,OLLAMA_HOST=host,OLLAMA_MODELS=str(_MODEL_DIR),OLLAMA_NO_CLOUD='1',
                 OLLAMA_KEEP_ALIVE='45s',OLLAMA_NUM_PARALLEL='1',OLLAMA_MAX_LOADED_MODELS='1',
                 USERPROFILE=str(HOME),HOME=str(HOME),CUDA_CACHE_PATH=str(cache))
        if managed:
            # Only pictures need this part of the model. Its 860 MiB stay in RAM so that every text layer fits on the card.
            env['LLAMA_ARG_MMPROJ_OFFLOAD']='0'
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
                if model in names and _accelerator.poll() is None:
                    return _accelerator_url
            except (OSError,ValueError,KeyError):
                pass
            time.sleep(.2)
        if _accelerator.poll() is None:
            _accelerator.terminate()
        _retry_after=time.monotonic()+60
        _policy='加速服务不可用 · 单服务排队'
        return ''


def _unload(url,child):
    """Unload the idle models of one own service and wait until their memory is free again."""
    try:
        for row in engine246.loaded(_client,url,child):
            req=request.Request(url+'/api/generate',json.dumps(dict(model=row['name'],keep_alive=0)).encode(),
                                {'Content-Type':'application/json'})
            with _open(req,8) as res:
                if json.load(res).get('done') is not True:return
        for delay in (.1,.2,.4,.8,1.5):
            pulse.check()
            if not engine246.footprint(child):return
            time.sleep(delay)
    except pulse.Cancelled:raise
    except (OSError,ValueError,TypeError,KeyError):pass


def adaptive(body):
    """URL of the card service for this request, or '' for the main service. The caller holds the inference slot."""
    global _last_denial,_recover_at,_recover_model,_policy
    model=body['model']
    if not accelerator_allowed():
        _last_denial='外部设备限制'
        return ''
    state=pulse._active.get() or {}
    context=body.get('options',{}).get('num_ctx',4096)
    extra=_context_extra(body)
    rows=engine246.loaded(_client,_accelerator_url,_accelerator)
    row=engine246.resident(rows,model)
    reusable=row['path'] in ('mixed','gpu') and row.get('context')==context
    credit=_held(model,row,_accelerator) if reusable else 0
    if model==_recover_model and time.monotonic()<_recover_at and not reusable:
        _last_denial='等待资源稳定后恢复加速'
        return ''

    def decide(ram=0,vram=0):
        total,free=engine246.memory()
        gpu={} if reusable else engine246.gpu()
        room=gpu.get('freeMiB')
        if room is not None:room=min(room+vram,gpu.get('totalMiB') or room)
        # A split model stays split until it is unloaded. Another layer count would load it again.
        fits=row['path']=='gpu' if reusable else time.monotonic()>=_whole_after and engine246.whole(
            model==DEEP_MODEL,room,gpu.get('totalMiB'),context)
        return free,fits,engine246.select(_mode,model==DEEP_MODEL,min(total,free+credit+ram) if free and total else None,
            total,room,extra,reusable,gpu.get('load'),bool(state.get('voice')),fits)

    free,fits,choice=decide()
    if not choice['gpu'] and state.get('lane')=='main':
        # The only lane is ours, so the other models of this app are idle. Unload them only if that is enough.
        own=[*([] if reusable else [(_accelerator_url,_accelerator)]),(BASE,_process)]
        idle=[(url,child,held) for url,child in own if (held:=engine246.footprint(child))]
        vram=0 if reusable else sum(m['size_vram'] for m in rows if isinstance(m,dict) and type(m.get('size_vram'))==int)//1048576
        if idle and decide(sum(held for *_,held in idle),vram)[2]['gpu']:
            for url,child,_ in idle:
                _unload(url,child)
                free,fits,choice=decide()
                if choice['gpu']:break
    if not choice['gpu']:
        _last_denial=choice['reason']
        _recover_at,_recover_model=time.monotonic()+10,model
        return ''
    pulse.reserve(max(0,REQUEST_BUDGET[model]+extra-credit),free)
    _policy=choice['reason']
    # Between two questions of a conversation the model stays, unless memory is short.
    left=free if reusable else free-(2048 if fits else 3072)
    state.update(whole=fits,cold=not reusable,ttl='3m' if left>=2560 else '45s' if left>=1536 else '15s')
    url=_gpu_service(model,True)
    if not url:_last_denial='加速服务正在冷却或未就绪'
    return url


def infer(body,timeout):
    """Dispatch inference only. Never replay streamed tokens or actions."""
    global _policy,_retry_after,_last_device,_last_denial,_whole_after
    pulse.ready(body['model'])
    options=body.get('options') or {}
    if options.get('num_ctx',4096)<4096:
        # Another context size makes the engine load the whole model again, 4 to 13 seconds.
        body={**body,'options':{**options,'num_ctx':4096}}
    plan={}
    managed=_mode in ('auto','gpu') and body['model'] in (MODEL,DEEP_MODEL)
    if managed or (_scheduled and body['model']==MODEL):
        try:
            url=adaptive(body) if managed else _gpu_service()
        except pulse.Cancelled:
            raise
        except (ValueError,OSError):
            url=''
            _retry_after=time.monotonic()+60
            _policy=_last_denial='加速服务未就绪 · 转入主服务队列'
        try:
            if url and time.monotonic()>=_retry_after:
                # expire under pressure through Ollama's idle timer, never evict live generations
                plan=(pulse._active.get() or {}) if managed else {}
                data={**body,'keep_alive':plan.get('ttl','45s')}
                if plan.get('whole'):data['options']={**body.get('options',{}),'num_gpu':99}
                req=request.Request(url+'/api/chat',json.dumps(data).encode(),{'Content-Type':'application/json'})
                if not managed:pulse.reserve(1200+_context_extra(body),resources(False)[0])
                pulse.check()
                res=_open(req,timeout)
                _last_device=('accelerator',url,_accelerator,body['model'],_actor.get(),time.time())
                if not managed:_policy='2B 加速服务 · 4B 主服务'
                return res
        except pulse.Cancelled:
            raise
        except (OSError,ValueError) as exc:
            _retry_after=time.monotonic()+60
            _policy=_last_denial='加速请求失败 · 后续请求由主服务接管'
            if plan.get('whole') and plan.get('cold') and isinstance(exc,HTTPError):
                # The whole model did not load. Let the engine split it for the next ten minutes.
                _whole_after=time.monotonic()+600
            # A refused TCP connection cannot have delivered the request. Never
            # replay a timeout, partial stream, 500, or another unknown outcome.
            if not isinstance(getattr(exc,'reason',exc),ConnectionRefusedError):raise
            pulse.check()
            _policy=_last_denial='加速端口拒绝连接 · 本次改用主服务'
    pulse.claim_main()
    response=endpoint('/api/chat',body,timeout=timeout)
    _last_device=('main',BASE,_process,body['model'],_actor.get(),time.time())
    return response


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


def _unused():
    """True if nobody listens on the port of the main service. To ask a closed port takes 1.5 seconds on Windows, to try to take it takes none."""
    with socket.socket() as probe:
        try:
            probe.bind(('127.0.0.1',int(HOST.rsplit(':',1)[1])))
            return True
        except OSError:
            return False


def start():
    global _process
    with _lock:
        pulse.check()
        if _stopped.is_set(): raise pulse.Cancelled('服务已停止。')
        if not _unused() and status() != 'offline':
            return
        if not EXE.is_file():
            raise ValueError('未找到便携版 Ollama，请检查 .local-ai 文件夹。')
        env = dict(os.environ, OLLAMA_HOST=HOST, OLLAMA_MODELS=str(_MODEL_DIR),
                   OLLAMA_NO_CLOUD='1', OLLAMA_NUM_PARALLEL='1', OLLAMA_MAX_LOADED_MODELS='1',
                   OLLAMA_KEEP_ALIVE='2m', OLLAMA_CONTEXT_LENGTH='4096',
                   USERPROFILE=str(HOME), HOME=str(HOME))
        for key in ('ANTHROPIC_API_KEY', 'JARVIS_HA_TOKEN', 'OLLAMA_API_KEY', 'OLLAMA_ORIGINS','GOOGLE_ROUTES_API_KEY'):
            env.pop(key, None)
        if _mode=='legacy' and os.environ.get('JARVIS_GPU') == '1':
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


def prepare():
    """Start the services of the chosen mode without loading a model."""
    start()
    if _mode in ('auto','gpu') and accelerator_allowed():
        _gpu_service(MODEL,True)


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

