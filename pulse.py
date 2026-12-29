"""Process-local, content-free latency samples and bounded inference admission."""
from collections import deque
from contextlib import contextmanager,ExitStack
from contextvars import ContextVar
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


def station():
    with gate:
        return dict(active=len(running),queued=len(waiting),
                    recent=[{k:r.get(k) for k in ('model','first','elapsed','queue')} for r in list(samples)[-16:]])


class Cancelled(ValueError):
    pass


class ResourceLimit(ValueError):
    pass


_stop=ContextVar('stop',default=None)
_active=ContextVar('slot',default=None)
reservations={}
failures={}


@contextmanager
def cancellable(predicate):
    token=_stop.set(predicate)
    try:
        yield
    finally:
        _stop.reset(token)


def check():
    if local_ai.stopping():
        raise Cancelled('服务已停止。')
    predicate=_stop.get()
    if predicate and predicate():
        raise Cancelled('推理已停止。')


@contextmanager
def slot(model,voice=False,*,lane=None,timeout=120):
    lane=lane or ('fast' if local_ai.runtime()['dual'] and model==local_ai.MODEL else 'main')
    start=time.monotonic()
    ticket=(lane,start,voice,object())
    with gate:
        if len(waiting)>=24:
            raise ResourceLimit('等待推理的任务已满，请稍后重试。')
        waiting.append(ticket)
        try:
            while True:
                check()
                now=time.monotonic()
                first=min((t for t in waiting if t[0]==lane),key=lambda t:t[1]-(8 if t[2] else 0))
                if now-start>=timeout:
                    raise ValueError('本地推理排队超时，请稍后再试。')
                if first is ticket and lane not in running:
                    running.add(lane)
                    break
                gate.wait(min(.15,timeout-(now-start)))
        finally:
            waiting.remove(ticket)
            gate.notify_all()
    try:
        with ExitStack() as stack:
            token=_active.set(dict(stack=stack,lane=lane,voice=voice,start=start,extra=0))
            stack.callback(_active.reset,token)
            yield round((now-start)*1000)
    finally:
        with gate:
            reservations.pop(lane,None)
            running.remove(lane)
            gate.notify_all()


def claim_main():
    check()
    state=_active.get()
    if state and state['lane']=='fast':
        with gate:
            reservations.pop('fast',None)
        remaining=120-(time.monotonic()-state['start'])
        state['extra']=state['stack'].enter_context(slot(None,state['voice'],lane='main',timeout=remaining))
        _active.get()['extra']=state['extra']


def reserve(amount,available):
    if type(amount)!=int or type(available)!=int or not 0<=amount<=available:raise ResourceLimit('内存预约越界。')
    with gate:
        state=_active.get()
        if state:
            lane=state['lane']
            if available-sum(v for k,v in reservations.items() if k!=lane)<amount:
                raise ResourceLimit('在途任务已占用内存预算，请等待或选择较小模型。')
            reservations[lane]=amount


def ready(model):
    check()
    with gate:
        failure=failures.get(model)
        if failure and failure[1]>time.monotonic():
            if failure[2]=='access':
                raise local_ai.AccessDenied('模型清单访问被拒，暂缓该模型。请在响应诊断中查看剩余时间。')
            raise ValueError('模型连续失败，暂缓请求，请稍后再试。')


def outcome(model,ok,reason='request'):
    with gate:
        if ok:
            failures.pop(model,None)
        else:
            count=failures.get(model,(0,0))[0]+1
            delay=min(60,4*2**min(count,4)) if reason=='access' else (0 if count==1 else min(60,2**min(count,6)))
            failures[model]=(count,time.monotonic()+delay,reason)
            fault('MODEL')


def timing(packet):
    """Keep absence distinct from a measured zero. Ollama durations are ns."""
    result={}
    for field,name in (('eval_duration','generate'),('load_duration','load'),
                       ('prompt_eval_duration','prefill'),('eval_count',None)):
        if field not in packet:continue
        value=packet[field]
        if type(value) is not int or not 0<=value<2**63:
            raise ValueError('本机模型计时数据无效。')
        if name:result[name]=round(value/1e6)
    if packet.get('eval_duration') and 'eval_count' in packet:
        result['rate']=round(packet['eval_count']*1e9/packet['eval_duration'],1)
    return result


def queued_ms(delay):
    state=_active.get()
    return delay+(state['extra'] if state else 0)


def track(body,source,voice=False):
    with slot(body['model'],voice) as delay:
        start=time.monotonic()
        first=None
        for part in source(body):
            check()
            if part.get('text','').strip() and first is None:
                first=round((time.monotonic()-start)*1000)
            if part.get('done'):
                row=dict(model=body['model'],voice=voice,queue=queued_ms(delay),first=first,
                         elapsed=round((time.monotonic()-start)*1000),**part.pop('_timing',{}))
                row.update(_active.get().get('allocation',{}))
                row['context']=body.get('options',{}).get('num_ctx')
                row['request']=format(time.monotonic_ns(),'x')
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
        now=time.monotonic()
        cooling=[(model,int(until-now)+1,reason) for model,(_,until,reason) in failures.items() if until>now]
    last=rows[-1] if rows else {}
    tips=[]
    for model,seconds,reason in cooling:
        label={'access':'清单访问被拒','timeout':'请求超时','http500':'服务 HTTP 500'}.get(reason,'请求失败')
        tips.append(f"{model} · {label}，约 {seconds} 秒后可重新尝试。")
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
    if 0<local_ai.resources(False)[0]<3000:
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
