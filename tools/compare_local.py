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
        if args.warm:
            try:
                with ai.endpoint('/api/generate',dict(model=model,options=dict(num_ctx=2048)),55) as res:
                    if not json.load(res).get('done'): raise ValueError()
            except Exception as exc:
                print('warm failed',failure(exc,{}))
                return 1
        for query,expected in cases:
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
    args=parser.parse_args()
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
