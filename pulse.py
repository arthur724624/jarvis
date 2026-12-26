"""Process-local, content-free latency samples and bounded inference admission."""
from collections import deque
from contextlib import contextmanager
import threading
import time
import local_ai

gate=threading.Condition()
waiting=[]
running=set()
samples=deque(maxlen=40)
faults=deque(maxlen=64)


def fault(code):
    if code not in ('TIMER','HTTP','VOICE','MODEL'):
        return
    with gate:
        faults.append((int(time.time()),code))


def diagnostic():
    with gate:
        while faults and faults[0][0]<time.time()-86400:
            faults.popleft()
        return dict(active=len(running),queued=len(waiting),failures=list(faults),
                    latency=[{k:r.get(k) for k in ('first','elapsed','queue')} for r in samples])


@contextmanager
def slot(model,voice=False):
    lane='fast' if local_ai.runtime()['dual'] and model==local_ai.MODEL else 'main'
    start=time.monotonic()
    ticket=(lane,start,voice)
    with gate:
        waiting.append(ticket)
        try:
            while True:
                now=time.monotonic()
                first=min((t for t in waiting if t[0]==lane),key=lambda t:t[1]-(8 if t[2] else 0))
                if first is ticket and lane not in running:
                    running.add(lane)
                    break
                if now-start>=120:
                    raise ValueError('本地推理排队超时，请稍后再试。')
                gate.wait(120-(now-start))
        finally:
            waiting.remove(ticket)
            gate.notify_all()
    try:
        yield round((now-start)*1000)
    finally:
        with gate:
            running.remove(lane)
            gate.notify_all()


def track(body,source,voice=False):
    with slot(body['model'],voice) as delay:
        start=time.monotonic()
        first=None
        for part in source(body):
            if part.get('text') and first is None:
                first=round((time.monotonic()-start)*1000)
            if part.get('done'):
                row=dict(model=body['model'],voice=voice,queue=delay,first=first,
                         elapsed=round((time.monotonic()-start)*1000),**part.pop('_timing',{}))
                with gate:
                    samples.append(row)
            yield part


def constrained(model):
    with gate:
        recent=[s['first'] for s in samples if s['model']==model and s.get('first') is not None][-3:]
        return bool(waiting) or len(recent)==3 and min(recent)>5000


def report(stats,jobs):
    with gate:
        rows=list(samples)
        queued=len(waiting)
        active=len(running)
    last=rows[-1] if rows else {}
    tips=[]
    if stats.get('ram',0)>=85:
        tips.append('内存紧张，先暂停大型构建或关闭闲置应用。')
    if stats.get('cpu',0)>=85:
        tips.append('处理器负载较高，离线转写也可能变慢。')
    if queued or last.get('queue',0)>800:
        tips.append('有推理排队，可暂停不急的后台任务。')
    if last.get('load',0)>1500:
        tips.append('最近一次模型加载超过 1.5 秒，连续问答可预热快速模型。')
    if 0<last.get('rate',0)<5:
        tips.append('最近生成速度低于每秒 5 个词元，日常对话可用快速模式。')
    return dict(stats=stats,active=active,queued=queued,jobs=jobs,recent=rows[-10:],tips=tips,
                runtime=local_ai.runtime())


def spoken_report(stats):
    data=report(stats,0)
    last=data['recent'][-1] if data['recent'] else None
    text=f"当前处理器 {stats.get('cpu','未知')}%，内存 {stats.get('ram','未知')}%。"
    if last and last.get('first') is not None:
        text+=f"最近一次模型等待首字约 {last['first']/1000:.1f} 秒，排队约 {last['queue']/1000:.1f} 秒。"
    else:
        text+='还没有本地回答计时。'
    return text+(''.join(data['tips'][:2]) or '可到控制台的响应诊断里检查麦克风与识别时间。')


def warm():
    with gate:
        if running or waiting:
            raise ValueError('正在推理，暂不预热。')
    if 0<local_ai.resources()[0]<3000:
        raise ValueError('可用内存不足 3 GB，跳过预热。')
    start=time.monotonic()
    with slot(local_ai.MODEL):
        local_ai.start()
        with local_ai.infer(dict(model=local_ai.MODEL,stream=False,keep_alive='3m',messages=[],
                                 options=dict(num_ctx=4096)),timeout=60) as res:
            import json
            if not json.load(res).get('done'):
                raise ValueError('预热未完成。')
    return dict(ms=round((time.monotonic()-start)*1000))
