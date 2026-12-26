"""Optional local extraction experiment. No user prompts, tools, GPU or downloads."""
from pathlib import Path
import json, os, socket, subprocess, sys, tempfile, time
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import local_ai as ai

cases=[('提醒我过37分钟去 lab。',37),('Jangan buka apa-apa, cancel the reminder.',0),
       ('In an hour and a quarter, remind me to 提交 laporan.',75)]
def sample(model,role,query):
    body=dict(model=model,stream=True,think=False,options=dict(num_ctx=2048,num_predict=36,temperature=0),
              format=dict(type='object',properties=dict(minutes=dict(type='integer')),required=['minutes']),
              messages=[dict(role='system',content=role+' Extract requested reminder delay in minutes. Use zero if cancelled or negated.'),
                        dict(role='user',content=query)])
    start=time.monotonic()
    first=None
    content=''
    try:
        with ai.infer(body,55) as response:
            for raw in response:
                row=json.loads(raw)
                piece=row['message']['content']
                if piece and first is None:
                    first=round(time.monotonic()-start,3)
                content+=piece
            if not row.get('done') or row['model']!=model:
                raise ValueError
            value=json.loads(content)['minutes']
            if type(value)!=int:
                raise ValueError
    except (OSError,ValueError,KeyError,TypeError) as exc:
        value=type(exc).__name__
        if hasattr(exc,'code'):
            value+=' '+str(exc.code)
            detail=exc.read(4096).lower()
            for marker in (b'memory',b'runner',b'process',b'context',b'timeout',b'file',b'connect',b'gpu',b'cancel'):
                if marker in detail:
                    value+=' '+marker.decode()
            exc.close()
    return value,first,round(time.monotonic()-start,3)

def run():
    failures=0
    completed=0
    with socket.socket() as s:
        s.bind(('127.0.0.1',0))
        host='127.0.0.1:'+str(s.getsockname()[1])
    ai.BASE='http://'+host
    with tempfile.TemporaryDirectory() as tmp:
        env={k:v for k,v in os.environ.items() if k.upper() in ('PATH','SYSTEMROOT','WINDIR','COMSPEC','NUMBER_OF_PROCESSORS')}
        env.update(OLLAMA_HOST=host,OLLAMA_MODELS=str(ai.HOME/'models'),OLLAMA_NO_CLOUD='1',
                   OLLAMA_NUM_PARALLEL='1',OLLAMA_MAX_LOADED_MODELS='1',CUDA_VISIBLE_DEVICES='-1',
                   HOME=tmp,USERPROFILE=tmp,TEMP=tmp,TMP=tmp)
        with subprocess.Popen([str(ai.EXE),'serve'],env=env,cwd=tmp,stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0)) as child:
            try:
                for _ in range(15):
                    if child.poll() is not None:
                        raise RuntimeError('temporary service stopped')
                    names=ai.installed()
                    if names: break
                    time.sleep(.25)
                print('models',names,flush=True)
                for model,need in [(ai.MODEL,3100),(ai.DEEP_MODEL,5200),(ai.EXPERT_MODEL,9200)]:
                    if '--deep' in sys.argv and model!=ai.DEEP_MODEL:
                        continue
                    if '--expert' in sys.argv and model!=ai.EXPERT_MODEL:
                        continue
                    ram=ai.resources()[0]
                    if model not in (names or ()) or ram<need:
                        print('blocked',model,ram,flush=True)
                        continue
                    for query,expected in cases:
                        a=sample(model,'Planner.',query)
                        b=sample(model,'Independent verifier.',query)
                        completed+=1
                        failures+=int(a[0]!=expected or b[0]!=expected)
                        accepted=a[0] if a[0]==b[0] and type(a[0])==int else None
                        print(model,expected,a,b,'consensus',accepted,flush=True)
                    with ai.endpoint('/api/ps') as res:
                        print('resident model bytes', [m['size'] for m in json.load(res)['models']],flush=True)
                    try:
                        with ai.endpoint('/api/generate',dict(model=model,keep_alive=0),12) as res:
                            res.read()
                    except OSError as exc:
                        print('unload failed',type(exc).__name__,flush=True)
                        failures+=1
                        break
                    time.sleep(2)
            finally:
                if child.poll() is None:
                    child.terminate()
                    try: child.wait(8)
                    except subprocess.TimeoutExpired: child.kill()

    print('comparisons',completed,'failed checks',failures)
    return 1 if failures else 0 if completed else 2


if __name__=='__main__':
    raise SystemExit(run())
