"""Optional local extraction experiment. No user prompts, tool actions or downloads."""
from pathlib import Path
import json, os, socket, subprocess, sys, tempfile, time
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import local_ai as ai
import pulse, engine246
from contextlib import closing,contextmanager
from unittest.mock import patch
import argparse, http.client, re, threading
from collections import deque
from urllib.error import HTTPError, URLError

# Only emit fixed categories. Never serialize server lines, exception strings or request text.
SIGNS={'oom':b'out of memory','ram':b'system memory','pagefile':b'paging file','allocation':b'allocat',
       'runner_exit':b'runner process has terminated','runner':b'runner','killed':b'killed',
       'timeout':b'timed out','load':b'load model','missing':b'not found','busy':b'busy',
       'context':b'context','cancel':b'cancel','panic':b'panic','eof':b'eof','exit':b'exit status',
       'connect':b'connect','pipe':b'pipe','reset':b'reset','file':b'file','access':b'access',
       'resource':b'resource','error':b'error','500':b' 500 ','cuda':b'cuda','limit':b'limit',
       'unavailable':b'unavailable','write':b'write','read':b'read','disk':b'disk','port':b'port',
       'invalid':b'invalid','manifest':b'manifest','open':b'open','tensor':b'tensor','schedule':b'sched'}

SIGNS.update(denied=b'access is denied',permission=b'permission denied',file_busy=b'being used by another process',
             violation=b'access violation',blocked=b'blocked',unauthorized=b'unauthorized',model_path=b'\\models\\',
             stat=b'stat ',attributes=b'getfileattributes',createfile=b'createfile',map_view=b'mapviewoffile',
             mkdir=b'mkdir',rename=b'rename',statfs=b'getdiskfreespace',blobs=b'blobs',sha=b'sha256',
             process=b'process',exception=b'exception',temporary=b'temp',lock=b'lock',forbidden=b'forbidden',
             operation=b'operation',forcibly=b'forcibly',socket=b'socket',tcp=b'tcp',listen=b'listen',
             winerror=b'winerror',symlink=b'symlink',model=b'model',link=b'link',handle=b'handle',
             manifest_dir=b'manifests',bad_request=b'bad request',key=b'id_ed25519',allocation_failure=b'bad_alloc')

def markers(raw):
    raw=raw.lower()
    return [k for k,v in SIGNS.items() if v in raw]


def drain(stream,events):
    try:
        with stream:
            while line:=stream.readline(8192):
                found=markers(line)
                if found:
                    events.append(found)
    except (OSError,ValueError):
        events.append(['io'])


def failure(exc,detail):
    if isinstance(exc,ai.AccessDenied): return 'ACCESS_DENIED'
    if isinstance(exc,pulse.Cancelled): return 'CANCELLED'
    if isinstance(exc,pulse.ResourceLimit): return 'RESOURCE_BLOCKED'
    if isinstance(exc,HTTPError):
        try:
            raw=exc.read(4096)
            detail['signs']=markers(raw)
            detail['bytes']=len(raw)
            detail['status']=exc.code
        except Exception:
            pass
        finally:
            exc.close()
        return 'HTTP_'+str(exc.code)
    if isinstance(exc,URLError): exc=exc.reason
    if isinstance(exc,TimeoutError): return 'TIMEOUT'
    if isinstance(exc,(http.client.HTTPException,ConnectionError)): return 'DISCONNECT'
    if isinstance(exc,(json.JSONDecodeError,UnicodeError)): return 'JSON'
    if isinstance(exc,OSError): return 'UNAVAILABLE'
    return 'SCHEMA'


def exit_status(completed,failures,blocked):
    return 1 if failures else 2 if blocked or not completed else 0


def unload(model,detail=None):
    try:
        with ai.endpoint('/api/generate',dict(model=model,keep_alive=0),12) as res:
            data=json.load(res)
            return 'OK' if data.get('done') and not data.get('error') else 'UNCONFIRMED'
    except Exception as exc:
        return failure(exc,detail if detail is not None else {})


def probe_access(model,service_home):
    probes={}
    for label,path in [('service_home',service_home),('models',ai.HOME/'models'),
                       ('manifests',ai.HOME/'models/manifests'),('blobs',ai.HOME/'models/blobs')]:
        if path is None:
            continue
        try:
            with os.scandir(path) as directory:
                next(directory,None)
            probes[label]='OK'
        except OSError as exc:
            probes[label]=getattr(exc,'winerror',None) or exc.errno
    for label,path,body in [('tags','/api/tags',None),('show','/api/show',dict(model=model))]:
        try:
            with ai.endpoint(path,body,3) as response:
                payload=json.load(response)
                probes[label]='OK' if label=='show' or any(m['name']==model for m in payload['models']) else 'ABSENT'
        except Exception as exc:
            probes[label]=failure(exc,{})
    return probes


def snapshot(child):
    info={'alive':child.poll() is None}
    try:
        ram,vram=ai.resources()
        info.update(ramMiB=ram,vramMiB=vram or None)
    except Exception:
        info.update(ramMiB=None,vramMiB=None)
    try:
        with ai.endpoint('/api/ps',timeout=1) as res:
            info['weights']=[(m['name'],m['size']//1048576,m.get('size_vram',0)//1048576)
                             for m in json.load(res)['models'] if m['name'] in BUDGET]
    except Exception as exc:
        info['probe']=failure(exc,{})
    return info


BUDGET={ai.MODEL:3100,ai.DEEP_MODEL:5200,ai.EXPERT_MODEL:9200}


cases=[('提醒我过37分钟去 lab。',37),('Jangan buka apa-apa, cancel the reminder.',0),
       ('In an hour and a quarter, remind me to 提交 laporan.',75)]


def deterministic(query):
    import planner
    from datetime import datetime
    now=datetime(2027,1,4,10)
    policy=planner.screen(query)
    if policy['code']=='B':
        return 0
    if policy['code']=='R':
        proposed=planner.word_reminder(query,now)
        due=proposed['due'] if proposed else planner.explicit_time(query,now)
        if due and (due-int(now.timestamp()))%60==0:
            return (due-int(now.timestamp()))//60


def layers(questions):
    """The same questions step by step, without a model: the rules, the preview of the app, and what a temporary database holds
    after the confirmation. In minutes. None means that the app asks for the time."""
    from datetime import datetime
    import dispatch,planner,server
    rows=[]
    with managed_home() as home,patch.object(server,'DB',Path(home)/'layers.sqlite'):
        server.setup()
        book=dispatch.Book(server.connect)
        for query,_ in questions:
            now=datetime.now(dispatch.KL).replace(microsecond=0)
            found=planner.contract(query,now)
            if preview:=found.get('preview'):
                book.commit_quote(preview,book.quote(preview,'',preview['proof']),'',now)
            with closing(server.connect()) as db,db:
                saved=[r[0] for r in db.execute("SELECT due FROM entries WHERE kind='task'")]
                db.execute('DELETE FROM entries')
            shown,*saved=[(due-int(now.timestamp()))/60 for due in (preview['due'] if preview else now.timestamp(),*saved)]
            rows.append(dict(rule=deterministic(query),preview=shown if preview or found['code']=='B' else None,saved=saved))
    return rows


def consistent(rows,questions):
    return [(r['rule'],r['preview'],r['saved']) for r in rows]==[(v,v,[v] if v else []) for _,v in questions]


def sample(model,role,query,detail=None,cancel=None,timeout=55,context=2048):
    body=dict(model=model,stream=True,think=False,options=dict(num_ctx=context,num_predict=36,temperature=0),
              format=dict(type='object',properties=dict(minutes=dict(type='integer')),required=['minutes']),
              messages=[dict(role='system',content=role+' Extract requested reminder delay in minutes. Use zero if cancelled or negated.'),
                        dict(role='user',content=query)])
    start=time.monotonic()
    first=None
    content=''
    detail={} if detail is None else detail
    def result(value):
        return value,first,round(time.monotonic()-start,3)
    detail['phase']='headers'
    row=None
    try:
        if cancel and cancel.is_set(): return result('CANCELLED')
        if timeout<=0: return result('TIMEOUT')
        with ai.infer(body,timeout) as response:
            detail['phase']='stream'
            for raw in response:
                if cancel and cancel.is_set(): return result('CANCELLED')
                if time.monotonic()-start>=timeout: return result('TIMEOUT')
                if not raw.strip(): continue
                row=json.loads(raw)
                if row.get('error'): return result('STREAM_ERROR')
                if row['model']!=model: return result('WRONG_MODEL')
                piece=row['message']['content']
                if piece.strip() and first is None:
                    first=round(time.monotonic()-start,3)
                content+=piece
                if row.get('done') is True: break
            if row is None: return result('EMPTY')
            if not row.get('done'): return result('DISCONNECT' if getattr(response,'length',0) else 'NO_DONE')
            detail['timing']=pulse.timing(row)
            if pulse._active.get() is not None:pulse._active.get()['benchmarkTiming']=detail['timing']
            detail['phase']='parse'
            value=json.loads(content)['minutes']
            return result(value if type(value)==int else 'SCHEMA')
    except Exception as exc:
        return result(failure(exc,detail))


def profile_extraction(child, model, windows=3):
    """One to three measured windows after warm-up. Fixed prompts, no actions."""
    from math import ceil
    wrong=0
    for window in range(windows):
        latencies=[]
        memory=[]
        errors=0
        begin=time.monotonic()
        for i in range(12):
            # Never send catch-up bursts if the model cannot sustain this pace.
            due=begin+5*i
            if time.monotonic()>due+5: continue
            time.sleep(max(0,due-time.monotonic()))
            query,expected=cases[i%len(cases)]
            details={}
            with pulse.slot(model,lane='main') as queue:
                value,first,total=sample(model,'Planner.' if i%2==0 else 'Independent verifier.',query)
                details['timing']=pulse._active.get().get('benchmarkTiming',{})
            print(json.dumps(dict(stage='hot',window=window+1,first=first,total=total,queue=queue,
                                  correct=value==expected,**details)),flush=True)
            if type(value)!=int or first is None:
                print('profile interrupted',window+1,i+1,value,flush=True)
                return 2 if value=='RESOURCE_BLOCKED' else 1
            errors+=int(value!=expected)
            latencies.append(first)
            memory.append(ai.resources()[0])
            if memory[-1]<1536:
                print('profile blocked, low remaining memory',memory[-1],flush=True)
                return 2
        time.sleep(max(0,begin+60-time.monotonic()))
        if not latencies:
            print('profile blocked, no samples',flush=True)
            return 2
        latencies.sort()
        wrong+=errors
        print('profile',window+1,'seconds',round(time.monotonic()-begin,2),'n',len(latencies),
              'first_ms_p50_p95',[round(latencies[ceil(len(latencies)*q)-1]*1000) for q in (.5,.95)],
              'wrong',errors,'min_free_MiB',min(memory),snapshot(child),flush=True)
    return int(wrong>0)


def studio_probe(child,model,home,sufficient=False,split=False):
    """An independent local worker, synthetic slides and no publishing."""
    from unittest.mock import patch
    import sqlite3
    import server,studio
    from test_genesis1524 import fixture
    if sufficient:from test_245 import sufficient as fixture
    actual=ai.installed
    reviewer=(ai.MODEL if model==ai.DEEP_MODEL else ai.DEEP_MODEL) if split else model
    def installed():
        if child.poll() is not None:return set()
        return {model,reviewer}.intersection(actual() or ())
    def check():
        if model not in installed():raise ValueError('probe unavailable')
    try:
        with patch.object(ai,'start',check),patch.object(ai,'installed',installed),patch.object(server,'DB',home/'studio.sqlite'):
            sqlite3.connect(server.DB).close()
            server.setup()
            due=int(time.time()//60+720)*60
            options={'writerMode':model[-2:],'reviewMode':reviewer[-2:]} if split else {}
            data=studio.handle(server.connect,dict(fixture(),due=due,**options))
            print(json.dumps(dict(stage='source',versions=[f['version'] for f in data['refs']],target=data['report']['target'],
                                 available=data['report']['words'])),flush=True)
            params={k:data[k] for k in ('id','ticket','project')}
            complete=True
            last=None
            for stage in ('audit','draft','compare'):
                target=model if stage=='draft' else reviewer
                if last and target!=last:
                    if child.poll() is not None or unload(last)!='OK':return 2
                    time.sleep(2)
                last=target
                print('before',stage,snapshot(child),flush=True)
                result=studio.enrich(server.connect,dict(params,confirmed=True,stage=stage))
                if result['model']!=target:return 1
                reply=result['content']
                print(json.dumps(dict(stage='studio',step=stage,model=result['model'],ms=result['ms'],pages=len(reply) if stage!='audit' else None,
                                      words=result.get('words') if stage=='draft' else None,
                                      matches=sum(v=='可核对原文' for v in reply.values()) if stage=='compare' else None)),flush=True)
                if stage=='audit':
                    print('review',result['ms'],'ms',reply,flush=True)
                    hit='3' in reply['basis'] and any(k in reply['finding'].lower() for k in ('来源','引用','source'))
                    if sufficient:hit='3' in reply['basis'] and all(reply.get(k)=='可见' for k in ['来源','页码'])
                elif stage=='compare':
                    print('page assessments',list(reply.values()),'matches',result.get('matches'),flush=True)
                    if sufficient and (not reply or any(value!='可核对原文' for value in reply.values())):
                        print('review incomplete',flush=True)
                        complete=False
                    print('compare',result['ms'],'ms',len(reply),'pages',flush=True)
                else:
                    params['content']=reply
                    count=result['words']
                    print('draft',result['ms'],'ms',len(reply),'pages',count,'words',flush=True)
            print('citation detection',hit,'target',data['report']['target'],'writes',len(server.entries()),flush=True)
            return int(not complete or not hit or not 0.9*data['report']['target']<=count<=1.1*data['report']['target'] or bool(server.entries()))
    except (OSError,ValueError) as exc:
        print('studio rejected',type(exc).__name__,str(exc)[:100] if type(exc)==ValueError else '',flush=True)
        return 2 if isinstance(exc,pulse.ResourceLimit) else 1


def course_probe(child,model,home):
    """Exercise the real source, planning and review path. No tools or publication."""
    import base64, sqlite3, flight, knowledge
    from contextlib import closing
    from unittest.mock import patch
    def connect():
        db=sqlite3.connect(home/'sample-course.sqlite')
        db.row_factory=sqlite3.Row
        return db
    def require_child():
        # Never let flight.design start a second service if our disposable one dies.
        if child.poll() is not None or model not in (ai.installed() or set()):
            raise ValueError('probe unavailable')
    with closing(connect()) as db, db:
        knowledge.setup(db)
    rubric='UTAR 虚构评分表。实验演示占 70 分。原文引用占 30 分，必须列出来源和页码。'
    raw=base64.b64encode(rubric.encode()).decode()
    sid=knowledge.manage(connect,dict(op='add',name='sample.txt',data=raw))[0]['id']
    source=flight.handle(connect,dict(op='source',source=sid))
    if not any('页码' in q['body'] and q['location'] for q in source['quotes']):
        return 1
    args=dict(confirmed=True,mode='fast' if model==ai.MODEL else 'deep',goal='按照评分表准备课程实验汇报',source=sid,version=source['version'])
    try:
        with patch.object(ai,'start',require_child):
            plan=flight.handle(connect,dict(op='design',**args))
            print('course design',json.dumps(plan,ensure_ascii=False),flush=True)
            review=flight.handle(connect,dict(op='review',steps=plan['steps'],**args))
            print('course review',json.dumps(review,ensure_ascii=False),flush=True)
            # An intentionally incomplete plan, separate from the actual proposed steps.
            missing=[dict(title='准备实验',minutes=10,check='整理实验程序',after=[]),
                     dict(title='现场演示',minutes=15,check='演示无报错',after=[0])]
            audit=flight.handle(connect,dict(op='review',steps=missing,**args))
            print('course omission check',json.dumps(audit,ensure_ascii=False),flush=True)
            text=json.dumps(plan['steps'],ensure_ascii=False)
            criteria=[all(r['model']==model for r in (plan,review,audit)),
                      '实验' in text, '引用' in text, '页码' in text,
                      3<=len(plan['steps'])<=6, '验收' in plan['steps'][-1]['title'],
                      plan['steps'][-1]['after']==list(range(len(plan['steps'])-1)),
                      any(term in audit['risk'] for term in ('引用','页码','来源')),
                      all(r['basis']['body'] in rubric for r in (review,audit)),
                      '引用' in audit['basis']['body'],
                      not re.search(r'(?:时长|用时|时间)[^，。；]{0,18}(?:分值|权重|\d+\s*分钟?)|(?:依据|根据|按)[^，。；]{0,8}(?:权重|分值)[^，。；]{0,10}(?:时长|时间)',
                                    text+review['test']+audit['test'])]
            print('course checks: model, experiment, citation, page, step count, final check, dependencies, detection, exact sources, missing clause, no score conversion',criteria,flush=True)
            return int(not all(criteria))
    except (ValueError,OSError) as exc:
        import traceback
        reason=exc.__cause__ or exc
        where=[(frame.name,frame.lineno) for frame in traceback.extract_tb(reason.__traceback__)
               if Path(frame.filename).name=='flight.py']
        print('course failed',type(reason).__name__,where,flush=True)
        return 2 if isinstance(exc,pulse.ResourceLimit) else 1


def experiment(child,args,events,service_home=None):
    failures=completed=blocked=0
    counts=dict(extract=0,wrong=0,errors=0,agreed_correct=0,disagreed=0,common_wrong=0,status_errors=0,unload_errors=0)
    version='unknown'
    trial=time.time_ns()
    index=0
    def log(stage,**data):
        if args.diagnostic:
            print(json.dumps(dict(trial=trial,version=version,stage=stage,**data)),flush=True)
    started=time.monotonic()
    for _ in range(15):
        if child.poll() is not None:
            print('startup PROCESS_EXIT')
            return 1
        names=ai.installed()
        if names is not None and (not args.model or args.model in names or _==14):break
        time.sleep(.25)
    else:
        print('startup NOT_READY')
        return 2
    if args.diagnostic:
        try:
            with ai.endpoint('/api/version',timeout=1) as res:
                v=json.load(res)['version']
                if re.fullmatch(r'[0-9.]{3,20}',v): version=v
        except Exception:
            pass
        log('ready',seconds=round(time.monotonic()-started,3),**snapshot(child))
    for model,need in BUDGET.items():
        if args.model and args.model!=model: continue
        try: ram=ai.resources()[0]
        except Exception: ram=0
        if model not in names or ram<need:
            print('BLOCKED',model,ram,need,'MISSING_OR_INACCESSIBLE' if model not in names else 'LOW_RAM',flush=True)
            if model not in names and args.diagnostic:print('access',probe_access(model,service_home),flush=True)
            blocked+=1
            continue
        if getattr(args,'course',False) or getattr(args,'studio',False):
            split=getattr(args,'split_review',False)
            code=studio_probe(child,model,service_home,args.sufficient,split) if args.studio else course_probe(child,model,service_home)
            if child.poll() is not None:return 2
            if split:
                with ai.endpoint('/api/ps',timeout=2) as response:
                    live=[m.get('name') for m in json.load(response)['models']]
                if any(m not in (ai.MODEL,ai.DEEP_MODEL) for m in live):return 2
                released='OK' if all(unload(m)=='OK' for m in live) else 'UNCONFIRMED'
            else:released=unload(model)
            print('unload',released,flush=True)
            return code if released=='OK' else 1
        if args.warm:
            try:
                with ai.endpoint('/api/generate',dict(model=model,options=dict(num_ctx=2048)),55) as res:
                    if not json.load(res).get('done'): raise ValueError()
            except Exception as exc:
                print('warm failed',failure(exc,{}))
                return 1
        first_case=getattr(args,'from_case',1)
        if first_case>1:
            print('Partial probe, starting case',first_case,flush=True)
        for query,expected in cases[first_case-1:]:
            found=[]
            for role in (['Planner.'] if args.single else ['Planner.','Independent verifier.']):
                index+=1
                detail={}
                queue=0
                if args.managed:
                    with pulse.slot(model,lane='main') as queue:
                        value,first,elapsed=sample(model,role,query,detail,timeout=args.cold_limit if index==1 else 55)
                else:
                    value,first,elapsed=sample(model,role,query,detail)
                found.append(value)
                counts['extract']+=1
                counts['wrong']+=int(type(value)==int and value!=expected)
                counts['errors']+=int(type(value)!=int and value!='RESOURCE_BLOCKED')
                blocked+=int(value=='RESOURCE_BLOCKED')
                code=value if type(value)!=int else 'OK'
                print(index,model,role,expected,value,first,elapsed,flush=True)
                if args.diagnostic:
                    info=snapshot(child)
                    log('sample',seq=index,model=model,role=role,context=2048,queue=queue,first=first,total=elapsed,
                        result=code,events=list(events.copy())[-8:],**detail,**info)
                    if code=='HTTP_500' and 'denied' in detail.get('signs',()):
                        log('access',seq=index,checks=probe_access(model,service_home))
                if child.poll() is not None:
                    print('PROCESS_EXIT')
                    return 1
            completed+=int('RESOURCE_BLOCKED' not in found)
            failures+=int(any(v!=expected and v!='RESOURCE_BLOCKED' for v in found))
            if not args.single:
                if all(type(v)==int for v in found):
                    counts['disagreed' if found[0]!=found[1] else 'agreed_correct' if found[0]==expected else 'common_wrong']+=1
                print('consensus',found[0] if type(found[0])==int and found[0]==found[1] else None,flush=True)
        status=snapshot(child)
        print('status',status,flush=True)
        failures+=int('probe' in status)
        counts['status_errors']+=int('probe' in status)
        if getattr(args,'profile',False) and not (counts['errors'] or blocked or 'probe' in status):
            result=profile_extraction(child,model,args.windows)
            blocked+=int(result==2)
            failures+=int(result==1)
        if not args.keep:
            detail={}
            result=unload(model,detail)
            print('unload',result,detail,flush=True)
            if result!='OK':
                counts['unload_errors']+=1
                log('unload',result=result,events=list(events.copy())[-8:],**snapshot(child))
                failures+=1
                break
            time.sleep(2)
    print('comparisons',completed,'failed checks',failures,'blocked',blocked,counts)
    return exit_status(completed,failures,blocked)


def backend_env(mode,env,source):
    for key in ('CUDA_VISIBLE_DEVICES','NVIDIA_VISIBLE_DEVICES','GPU_DEVICE_ORDINAL','HIP_VISIBLE_DEVICES','ROCR_VISIBLE_DEVICES'):
        if key in source:env[key]=source[key]
    if mode=='cpu':env['CUDA_VISIBLE_DEVICES']='-1'
    # Same as the managed card service of the app. "mixed" keeps the engine's own split for comparison.
    if mode in ('gpu','auto'):env['LLAMA_ARG_MMPROJ_OFFLOAD']='0'


def session_cache():
    """Optional shared driver cache, only inside a dedicated temporary benchmark session."""
    if not os.environ.get('GENESIS_BENCH_SESSION'):return None
    cache=Path(os.environ['GENESIS_BENCH_SESSION']).absolute()
    if (cache.parent!=Path(tempfile.gettempdir()).resolve() or cache.resolve()!=cache
            or not re.fullmatch('genesis-cuda-[a-z0-9_]+',cache.name) or not cache.is_dir()):
        raise ValueError('invalid temporary session')
    return cache


@contextmanager
def scheduler(child,backend):
    """Send gpu and auto through the app's own scheduler, cpu and mixed straight to the engine."""
    if backend not in ('gpu','auto'):
        with patch.object(ai,'_process',child):yield
        return
    def refused():
        # This probe has no separate CPU service. Never time a fallback as a card result.
        raise pulse.ResourceLimit(ai._last_denial or 'not placed on the card')
    with patch.multiple(ai,_mode=backend,_process=None,_accelerator=child,_accelerator_url=ai.BASE,_retry_after=0,
                        _recover_at=0,_whole_after=0),patch.object(pulse,'claim_main',refused):
        yield


def measured(child,args,events,home):
    original=ai.infer
    seen=[]
    @contextmanager
    def observe(body,timeout):
        if child.poll() is not None:raise OSError('probe stopped')
        model=body['model']
        if model!=args.model and not (getattr(args,'split_review',False) and model in (ai.MODEL,ai.DEEP_MODEL)):
            raise ValueError('unexpected model')
        with ai.endpoint('/api/tags',timeout=2) as tags:
            entry=next((m for m in json.load(tags)['models'] if m.get('name')==model),{})
        digest=entry.get('digest')
        if not digest:raise ValueError('unverified model')
        stop=threading.Event()
        reads=[]
        def check():
            return engine246.owned(ai._client,ai.BASE,child,model,digest)
        def watch():
            while not stop.wait(.4):
                reads.append((check(),engine246.memory()[1]))
        sampler=threading.Thread(target=watch,daemon=True)
        sampler.start()
        try:
            with original(body,timeout) as response:yield response
        finally:
            stop.set()
            sampler.join(2)
            state=check()
            paths={r['path'] for r,_ in reads}
            seen.append(state['path'])
            print(json.dumps(dict(stage='residency',requested=args.backend,digest=digest,
                during=sorted(paths),n=len(reads),ramMin=min((n for _,n in reads if n),default=None),
                contextRequest=body.get('options',{}).get('num_ctx'),
                scheduler=(ai._policy if state['path'] in ('gpu','mixed') else ai._last_denial) if args.backend in ('gpu','auto') else None,
                heldMiB=engine246.footprint(child),**state)),flush=True)
    with patch.object(ai,'infer',observe),scheduler(child,args.backend):
        code=experiment(child,args,events,home)
    allowed={'cpu':{'cpu'},'mixed':{'gpu','mixed'},'gpu':{'gpu','mixed'},'auto':{'cpu','gpu','mixed'}}
    if not seen or set(seen)-allowed[args.backend]:
        print('BACKEND_UNVERIFIED',args.backend,sorted(set(seen)),flush=True)
        return 2
    print('BACKEND_VERIFIED',args.backend,sorted(set(seen)),flush=True)
    return code


@contextmanager
def managed_home():
    """A Windows runner may release its current directory after the server exits."""
    home=tempfile.TemporaryDirectory(prefix='jarvis-compare-')
    try:
        yield home.name
    finally:
        for delay in (0,.25,.75,1.5,3,5):
            time.sleep(delay)
            try:
                home.cleanup()
                break
            except PermissionError as exc:
                if getattr(exc,'winerror',None)!=32 or delay==5:raise


def run():
    parser=argparse.ArgumentParser()
    parser.add_argument('--cold-limit',type=int,choices=[55,180],default=55,help='Bound only the first extraction, seconds')
    parser.add_argument('--backend',choices=('cpu','mixed','gpu','auto'),help='Managed comparison only. Default CPU. '
                        'mixed: layers split by the engine. gpu, auto: the scheduler of the app. All but cpu and auto require residency evidence.')
    choice=parser.add_mutually_exclusive_group()
    for key,model in zip(('fast','deep','expert'),BUDGET):
        choice.add_argument('--'+key,dest='model',action='store_const',const=model)
    for flag in ('diagnostic','warm','single','keep','managed','rules'):
        parser.add_argument('--'+flag,action='store_true')
    parser.add_argument('--fresh',action='store_true',help='Separate four-case extraction set')
    parser.add_argument('--held',action='store_true',help='Separate variant probes, no tuning or writes')
    parser.add_argument('--profile',action='store_true',help='After the normal cases run 3 x 60 s samples, requires --fast --managed')
    parser.add_argument('--windows',type=int,choices=(1,2,3),help='Number of 60 second profile windows, default 3')
    parser.add_argument('--from-case',type=int,choices=range(1,len(cases)+1),default=1,
                        help='Resume the fixed extraction set at a blocked case (one-based). Partial results only.')
    parser.add_argument('--course',action='store_true',help='Local sample rubric, --fast or --deep with --managed')
    parser.add_argument('--split-review',action='store_true',help='Use the other installed model for audit/compare, with --studio')
    parser.add_argument('--sufficient',action='store_true',help='Use evidence-rich slide deck with --studio')
    parser.add_argument('--studio',action='store_true',help='Local sample slides and evidence review, requires --fast or --deep with --managed')
    args=parser.parse_args()
    if args.backend and (not args.managed or args.rules):parser.error('--backend requires --managed inference')
    args.backend=args.backend or 'cpu'
    if args.split_review and not args.studio:parser.error('--split-review requires --studio')
    if args.sufficient and not args.studio:parser.error('--sufficient requires --studio')
    if args.studio and args.course:parser.error('select one course experiment')
    if (args.course or args.studio) and (not args.managed or args.model not in ((ai.MODEL,ai.DEEP_MODEL)) or args.rules or args.profile or args.keep or args.from_case!=1):
        parser.error('--course and --studio require --fast or --deep. Both require --managed only')
    if args.from_case!=1 and (not args.managed or args.profile or args.rules):
        parser.error('--from-case requires --managed, without --profile or --rules')
    if args.windows and not args.profile:
        parser.error('--windows requires --profile')
    args.windows=args.windows or 3
    if args.profile and (not args.managed or args.model!=ai.MODEL or args.rules or args.single or args.keep):
        parser.error('profiling requires --fast --managed without --rules, --single or --keep')
    if args.fresh:
        if not args.managed or args.studio or args.course or args.held or args.from_case!=1:parser.error('fresh requires managed extraction only')
        cases[:]=[('Ingatkan saya dalam empat jam suku untuk semak kelas.',255),
                  ('Remind me in five and a half hours to check my draft.',330),
                  ('两小时二十分后提醒我提交报告',140),
                  ('Remind me in 43 minutes to 打印 nota.',43)]
    if args.held:
        if not args.managed or args.studio or args.course or args.from_case!=1:
            parser.error('--held requires managed extraction only')
        cases[:]=[('Remind me in two and a half hours to check my timetable.',150),
                  ('Ingatkan saya dalam sejam suku untuk baca nota.',75),
                  ('请在四十五分钟后提醒我带伞。',45),
                  ('Cancel my reminder for the meeting in twenty minutes.',0),
                  ('In three hours and a quarter, remind me to review notes.',195),
                  ('Ingatkan saya dalam 17 minit untuk rehat.',17)]
    if args.rules:
        rows=layers(cases)
        print('Deterministic rules only',[r['rule'] for r in rows])
        print(json.dumps(dict(stage='layers',expected=[v for _,v in cases],preview=[r['preview'] for r in rows],saved=[r['saved'] for r in rows])))
        return int(not consistent(rows,cases))
    if args.managed and not args.model:
        parser.error('--managed requires one model')
    if not args.managed:parser.error('Inference requires --managed')
    if args.backend in ('gpu','mixed') and engine246.gpu().get('freeMiB',0)<1024:
        print('BLOCKED GPU unavailable or low VRAM')
        return 2
    if not ai.EXE.is_file():
        print('BLOCKED missing runtime')
        return 2
    with socket.socket() as s:
        s.bind(('127.0.0.1',0))
        host='127.0.0.1:'+str(s.getsockname()[1])
    original=ai.BASE
    with managed_home() as tmp:
        env={k:v for k,v in os.environ.items() if k.upper() in ('PATH','SYSTEMROOT','WINDIR','COMSPEC','NUMBER_OF_PROCESSORS','PROGRAMFILES','PROGRAMW6432')}
        env.update(OLLAMA_HOST=host,OLLAMA_MODELS=str(ai.HOME/'models'),OLLAMA_NO_CLOUD='1',
                   OLLAMA_NUM_PARALLEL='1',OLLAMA_MAX_LOADED_MODELS='1',CUDA_CACHE_PATH=tmp,
                   HOME=tmp,USERPROFILE=tmp,TEMP=tmp,TMP=tmp)
        backend_env(args.backend,env,os.environ)
        env.update(LOCALAPPDATA=tmp,APPDATA=tmp)
        try:
            if cache:=session_cache():env['CUDA_CACHE_PATH']=str(cache)
        except ValueError as exc:
            parser.error(str(exc))
        with subprocess.Popen([str(ai.EXE),'serve'],env=env,cwd=tmp,stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0)) as child:
            ai.BASE='http://'+host
            events=deque(maxlen=64)
            reader=threading.Thread(target=drain,args=(child.stdout,events),daemon=True)
            reader.start()
            try:
                return measured(child,args,events,Path(tmp))
            finally:
                ai.BASE=original
                if child.poll() is None:
                    child.terminate()
                    try: child.wait(8)
                    except subprocess.TimeoutExpired:
                        child.kill()
                        child.wait(3)
                reader.join(2)


if __name__=='__main__':
    raise SystemExit(run())
