"""Private Ollama runtime for JARVIS. Downloads only on explicit setup."""
import atexit
import json
import os
from pathlib import Path
import subprocess
import threading
import ctypes
import socket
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


def capacity(names,ram,loaded,vram=0):
    # Main service only loads one model. Reuse RAM from evictable CPU weights.
    for m in loaded:
        if m.get('name') in (EXPERT_MODEL,DEEP_MODEL,MODEL,EMBED_MODEL):
            gpu=m.get('size_vram',0)//1048576
            ram+=max(0,m.get('size',0)//1048576-gpu)
            if vram:
                vram+=gpu
    if ram>=5000:
        ram+=max(0,vram-768)
    for name,need in ((EXPERT_MODEL,8900),(DEEP_MODEL,4500),(MODEL,0)):
        if name in names and ram>=need:
            return name
    return DEEP_MODEL if DEEP_MODEL in names else MODEL


def choose():
    names=installed()
    if not names:
        return DEEP_MODEL
    try:
        ram,vram=resources()
        with endpoint('/api/ps',timeout=1) as response:
            loaded=json.load(response)['models']
        return capacity(names,ram,loaded,vram if os.environ.get('JARVIS_GPU')=='1' else 0) if ram else DEEP_MODEL
    except (OSError,ValueError,KeyError,TypeError):
        return DEEP_MODEL if DEEP_MODEL in names else MODEL


def structured(prompt,schema,limit=640):
    """One local schema-bound response. No actions, documents or conversation history."""
    import pulse
    start()
    initial=choose()
    choices=[EXPERT_MODEL,DEEP_MODEL,MODEL]
    for model in choices[choices.index(initial):]:
        body=dict(model=model,format=schema,stream=False,think=False,keep_alive='1m',
                  options=dict(num_ctx=4096,num_predict=limit,temperature=.1),
                  messages=[dict(role='user',content=prompt)])
        try:
            with pulse.slot(model),infer(body,timeout=240) as response:
                data=json.load(response)
            return json.loads(data['message']['content']),model
        except (OSError,ValueError,TypeError,KeyError):
            if model==MODEL:
                raise ValueError('本机模型未返回有效结构，请检查模型安装和可用内存。') from None


def _gpu_service():
    global _accelerator,_accelerator_url,_retry_after,_policy
    with _lane_lock:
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
            _accelerator=subprocess.Popen([str(EXE),'serve'],cwd=HOME,env=env,
                creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0),stdin=subprocess.DEVNULL,stdout=log,stderr=log)
        _accelerator_url='http://'+host
        for _ in range(32):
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
    if _scheduled and body['model']==MODEL and HOST.endswith(':11439'):
        try:
            url=_gpu_service()
            if url and time.monotonic()>=_retry_after:
                data={**body,'keep_alive':'45s'}
                req=request.Request(url+'/api/chat',json.dumps(data).encode(),{'Content-Type':'application/json'})
                res=_client.open(req,timeout=timeout)
                _policy='2B 加速服务 · 4B 主服务'
                return res
        except (OSError,ValueError):
            _retry_after=time.monotonic()+60
            _policy='加速请求失败 · 主服务接管'
    return endpoint('/api/chat',body,timeout=timeout)


class NoRedirect(request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


# Keep loopback prompts out of system HTTP proxies and never follow redirects.
_client = request.build_opener(request.ProxyHandler({}), NoRedirect())


def endpoint(path, payload=None, timeout=2):
    body = json.dumps(payload, ensure_ascii=False).encode('utf-8') if payload is not None else None
    req = request.Request(BASE + path, body, {'Content-Type': 'application/json'})
    return _client.open(req, timeout=timeout)


def installed():
    for delay in (0, .25, .75):
        time.sleep(delay)
        try:
            with endpoint('/api/tags', timeout=1.5) as res:
                names = {m['name'] for m in json.load(res)['models']}
            if names:
                return names
        except (OSError, ValueError, KeyError):
            return None
    return set()


def status(model=MODEL):
    names = installed()
    if names is None:
        return 'offline'
    return 'ready' if model in names else 'missing'


def start():
    global _process
    with _lock:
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
            logname='runtime.log' if HOST.endswith(':11439') else 'evaluation.log' if HOST.endswith(':11441') else 'setup.log'
            with (HOME / logname).open('wb') as log:
                _process = subprocess.Popen([str(EXE), 'serve'], cwd=HOME, env=env,
                                            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
                                            stdin=subprocess.DEVNULL, stdout=log, stderr=log)
        for _ in range(40):
            if _process.poll() is not None:
                break
            if status() != 'offline':
                return
            time.sleep(.25)
        raise ValueError('Ollama 启动失败，请检查 .local-ai/runtime.log。')


@atexit.register
def stop():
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

