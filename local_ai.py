"""Private Ollama runtime for JARVIS. Downloads only on explicit setup."""
import atexit
import json
import os
from pathlib import Path
import subprocess
import threading
import time
from urllib import request
from urllib.error import HTTPError

HOME = Path(__file__).resolve().parent / '.local-ai'
EXE = HOME / 'ollama.exe'
MODEL = 'qwen3.5:2b'
DEEP_MODEL = 'qwen3.5:4b'
EMBED_MODEL = 'qwen3-embedding:0.6b'
HOST = '127.0.0.1:11439'
BASE = 'http://' + HOST
_lock = threading.Lock()
_process = None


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
        for key in ('ANTHROPIC_API_KEY', 'JARVIS_HA_TOKEN', 'OLLAMA_API_KEY', 'OLLAMA_ORIGINS'):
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
    if _process and _process.poll() is None:
        _process.terminate()
        _process.wait(timeout=8)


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
    models.add_argument('--embed', action='store_true')
    args = p.parse_args()
    model = EMBED_MODEL if args.embed else DEEP_MODEL if args.deep else MODEL
    if args.pull:
        HOST = '127.0.0.1:11440'
        BASE = 'http://' + HOST
        pull(model)
    print(model, status(model))

