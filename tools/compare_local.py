"""Optional local extraction experiment. No user prompts, tools, GPU or downloads."""
from pathlib import Path
import json, os, socket, subprocess, sys, tempfile, time
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import local_ai as ai
import pulse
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


def sample(model,role,query,detail=None,cancel=None,timeout=55):
    body=dict(model=model,stream=True,think=False,options=dict(num_ctx=2048,num_predict=36,temperature=0),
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
                if piece and first is None:
                    first=round(time.monotonic()-start,3)
                content+=piece
                if row.get('done') is True: break
            if row is None: return result('EMPTY')
            if not row.get('done'): return result('DISCONNECT' if getattr(response,'length',0) else 'NO_DONE')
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
            with pulse.slot(model,lane='main'):
                value,first,_=sample(model,'Planner.' if i%2==0 else 'Independent verifier.',query)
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


def studio_probe(child,model,home,sufficient=False):
    """An independent local worker, synthetic slides and no publishing."""
    from unittest.mock import patch
    import sqlite3
    import server,studio
    from test_genesis1524 import fixture
    if sufficient:from test_245 import sufficient as fixture
    actual=ai.installed
    def installed():
        if child.poll() is not None:return set()
        return {model}.intersection(actual() or ())
    def check():
        if model not in installed():raise ValueError('probe unavailable')
    try:
        with patch.object(ai,'start',check),patch.object(ai,'installed',installed),patch.object(server,'DB',home/'studio.sqlite'):
            sqlite3.connect(server.DB).close()
            server.setup()
            due=int(time.time()//60+720)*60
            data=studio.handle(server.connect,dict(fixture(),due=due))
            params={k:data[k] for k in ('id','ticket','project')}
            complete=True
            for stage in ('audit','draft','compare'):
                print('before',stage,snapshot(child),flush=True)
                result=studio.enrich(server.connect,dict(params,confirmed=True,stage=stage))
                if result['model']!=model:return 1
                reply=result['content']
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
    args=dict(confirmed=True,mode='fast',goal='按照评分表准备课程实验汇报',source=sid,version=source['version'])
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
        if names is not None: break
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
            print('BLOCKED',model,ram,need,flush=True)
            blocked+=1
            continue
        if getattr(args,'course',False) or getattr(args,'studio',False):
            code=studio_probe(child,model,service_home,args.sufficient) if args.studio else course_probe(child,model,service_home)
            released=unload(model)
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
                        value,first,elapsed=sample(model,role,query,detail)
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


def run():
    parser=argparse.ArgumentParser()
    choice=parser.add_mutually_exclusive_group()
    for key,model in zip(('fast','deep','expert'),BUDGET):
        choice.add_argument('--'+key,dest='model',action='store_const',const=model)
    for flag in ('diagnostic','warm','single','keep','managed','rules'):
        parser.add_argument('--'+flag,action='store_true')
    parser.add_argument('--held',action='store_true',help='Separate variant probes, no tuning or writes')
    parser.add_argument('--profile',action='store_true',help='After the normal cases run 3 x 60 s CPU samples, requires --fast --managed')
    parser.add_argument('--windows',type=int,choices=(1,2,3),help='Number of 60 second profile windows, default 3')
    parser.add_argument('--from-case',type=int,choices=range(1,len(cases)+1),default=1,
                        help='Resume the fixed extraction set at a blocked case (one-based). Partial results only.')
    parser.add_argument('--course',action='store_true',help='Local 2B sample rubric only, requires --fast --managed')
    parser.add_argument('--sufficient',action='store_true',help='Use evidence-rich slide deck with --studio')
    parser.add_argument('--studio',action='store_true',help='Local sample slides and evidence review, requires --fast or --deep with --managed')
    args=parser.parse_args()
    if args.sufficient and not args.studio:parser.error('--sufficient requires --studio')
    if args.studio and args.course:parser.error('select one course experiment')
    if (args.course or args.studio) and (not args.managed or args.model not in ((ai.MODEL,ai.DEEP_MODEL) if args.studio else (ai.MODEL,)) or args.rules or args.profile or args.keep or args.from_case!=1):
        parser.error('--course requires --fast, --studio requires --fast or --deep. Both require --managed only')
    if args.from_case!=1 and (not args.managed or args.profile or args.rules):
        parser.error('--from-case requires --managed, without --profile or --rules')
    if args.windows and not args.profile:
        parser.error('--windows requires --profile')
    args.windows=args.windows or 3
    if args.profile and (not args.managed or args.model!=ai.MODEL or args.rules or args.single or args.keep):
        parser.error('profiling requires --fast --managed without --rules, --single or --keep')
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
        answers=[deterministic(q) for q,_ in cases]
        print('Deterministic rules only',answers)
        return int(answers!=[v for _,v in cases])
    if args.managed and not args.model:
        parser.error('--managed requires one model')
    os.environ.pop('JARVIS_GPU',None)
    if not ai.EXE.is_file():
        print('BLOCKED missing runtime')
        return 2
    with socket.socket() as s:
        s.bind(('127.0.0.1',0))
        host='127.0.0.1:'+str(s.getsockname()[1])
    original=ai.BASE
    with tempfile.TemporaryDirectory() as tmp:
        env={k:v for k,v in os.environ.items() if k.upper() in ('PATH','SYSTEMROOT','WINDIR','COMSPEC','NUMBER_OF_PROCESSORS')}
        env.update(OLLAMA_HOST=host,OLLAMA_MODELS=str(ai.HOME/'models'),OLLAMA_NO_CLOUD='1',
                   OLLAMA_NUM_PARALLEL='1',OLLAMA_MAX_LOADED_MODELS='1',CUDA_VISIBLE_DEVICES='-1',
                   HOME=tmp,USERPROFILE=tmp,TEMP=tmp,TMP=tmp)
        with subprocess.Popen([str(ai.EXE),'serve'],env=env,cwd=tmp,stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0)) as child:
            ai.BASE='http://'+host
            events=deque(maxlen=64)
            reader=threading.Thread(target=drain,args=(child.stdout,events),daemon=True)
            reader.start()
            try:
                return experiment(child,args,events,Path(tmp))
            finally:
                ai.BASE=original
                if child.poll() is None:
                    child.terminate()
                    try: child.wait(8)
                    except subprocess.TimeoutExpired: child.kill()
                reader.join(2)


if __name__=='__main__':
    raise SystemExit(run())
