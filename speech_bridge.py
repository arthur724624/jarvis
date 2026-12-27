"""One offline decoder, in-memory mono 16 kHz PCM, no microphone access."""
import atexit
import base64
import json
import queue
import subprocess
import threading
import time
import companion

lock=threading.Lock()
child=None
timer=None


def stop(expected=None):
    global child,timer
    with lock:
        if expected is not None and timer is not expected:
            return
        if timer:
            timer.cancel()
            timer=None
        if child:
            if child.poll() is None:
                child.kill()
            child.wait(timeout=4)
            child.stdin.close()
            child.stdout.close()
            child=None


def request(data):
    global child,timer
    pcm=data.get('pcm','')
    if not isinstance(pcm,str) or len(pcm)>860000 or data.get('op') not in ('warm','decode'):
        raise ValueError('语音数据无效。')
    if data['op']=='decode':
        raw=base64.b64decode(pcm,validate=True)
        if len(raw)%2 or not 6400<=len(raw)<=640000:
            raise ValueError('请将每句语音控制在 20 秒内。')
    if not companion.voice_available():
        raise ValueError('请先运行 Install-Voice.ps1 安装本机语音。')
    with lock:
        if timer:
            timer.cancel()
        start=time.monotonic()
        if not child or child.poll() is not None:
            child=subprocess.Popen([str(companion.VOICE_PYTHON),'-B','-u',__file__],
                stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
                cwd=companion.ROOT,creationflags=companion.FLAGS)
        result=queue.Queue()
        try:
            lang=data.get('lang')
            child.stdin.write((json.dumps(dict(pcm=pcm,lang=lang if lang in ('zh','en','ms') else None))+'\n').encode())
            child.stdin.flush()
            threading.Thread(target=lambda out=child.stdout:result.put(out.readline()),daemon=True).start()
            reply=json.loads(result.get(timeout=38))
            if not isinstance(reply,dict) or not isinstance(reply.get('text'),str):
                raise ValueError
            return dict(text=reply['text'],ms=round((time.monotonic()-start)*1000))
        except (ValueError,OSError,queue.Empty) as exc:
            child.kill()
            raise ValueError('离线识别超时或启动失败，请检查语音安装。') from exc
        finally:
            idle=threading.Timer(150,lambda:stop(idle))
            timer=idle
            timer.daemon=True
            timer.start()


if __name__=='__main__':
    import sys
    import numpy as np
    from local_speech import load,lift,transcribe
    model=load()
    for line in sys.stdin.buffer:
        try:
            item=json.loads(line)
            samples=np.frombuffer(base64.b64decode(item['pcm']),dtype='<i2')
            text=transcribe(model,lift(samples).astype(np.float32)/32768,language=item['lang']) if samples.size else ''
            print(json.dumps(dict(text=text)),flush=True)
        except Exception:
            print('{}',flush=True)
else:
    atexit.register(stop)
