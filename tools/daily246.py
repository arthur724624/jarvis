"""Exercise the real dual-service dispatcher using only temporary profiles."""
import argparse,json,os,shutil,socket,time,sys
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import local_ai as ai
import pulse
from tools.compare_local import backend_env,sample,managed_home,session_cache

# Model, context size, and whether the loaded copy must answer without loading again.
ORDER={'legacy':[(ai.DEEP_MODEL,2048,False),(ai.MODEL,2048,False)],
       'managed':[(ai.MODEL,2048,False),(ai.MODEL,4096,True),(ai.DEEP_MODEL,4096,False),(ai.DEEP_MODEL,2048,True),(ai.MODEL,2048,False)]}


def passed(mode,model,result,seen):
    if result!=35 or seen.get('model')!=model:return False
    if mode=='legacy':
        return seen.get('path') in ('cpu','mixed','gpu') and seen.get('service')==('main' if model==ai.DEEP_MODEL else 'accelerator')
    return seen.get('path') in (('cpu',) if mode=='cpu' else ('gpu','mixed'))


def reused(timing):
    return timing.get('load',10**9)<1000


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--managed',action='store_true',required=True)
    parser.add_argument('--mode',choices=('legacy','auto','cpu','gpu'),default='legacy')
    args=parser.parse_args()
    if not ai.EXE.is_file():return 2
    cache=session_cache()
    env={k:v for k,v in os.environ.items() if k.upper() in
         ('PATH','SYSTEMROOT','WINDIR','COMSPEC','PROGRAMFILES','PROGRAMW6432','NUMBER_OF_PROCESSORS','JARVIS_DUAL','JARVIS_GPU')}
    # The app sets the variables of its own services.
    backend_env('mixed',env,os.environ)
    with managed_home() as tmp:
        env.update(HOME=tmp,USERPROFILE=tmp,TEMP=tmp,TMP=tmp,LOCALAPPDATA=tmp,APPDATA=tmp)
        if cache:shutil.copytree(cache,Path(tmp)/'cuda-cache')
        with socket.socket() as s:
            s.bind(('127.0.0.1',0))
            host='127.0.0.1:'+str(s.getsockname()[1])
        with patch.dict(os.environ,env,clear=True),patch.multiple(ai,HOME=Path(tmp),HOST=host,BASE='http://'+host):
            try:
                if args.mode!='legacy':ai.set_preference(args.mode,True)
                ai.schedule()
                ai.start()
                if not ai._process or ai._process.poll() is not None:return 2
                failed=False
                for model,context,warm in ORDER.get(args.mode,ORDER['managed']):
                    if ai._process.poll() is not None:return 2
                    if model not in (ai.installed() or ()):
                        print('BLOCKED',model,'MISSING_OR_INACCESSIBLE',flush=True)
                        failed=True
                        continue
                    detail={}
                    with ai.single_generation(actor='friday' if model==ai.DEEP_MODEL else 'jarvis'):
                        with pulse.slot(model):
                            result,first,elapsed=sample(model,'Planner.','remind me in 35 minutes to read',detail,timeout=180,context=context)
                    d=ai.diagnostics()
                    ok=passed(args.mode,model,result,d) and (not warm or reused(detail.get('timing',{})))
                    print(json.dumps(dict(stage='daily',ok=ok,result=result,first=first,total=elapsed,timing=detail.get('timing'),
                        request=model,contextRequest=context,dual=ai.runtime()['dual'],sample=d)),flush=True)
                    failed|=not ok
                    if args.mode=='legacy' and model==ai.DEEP_MODEL and d.get('model')==model:
                        with ai.endpoint('/api/generate',dict(model=model,keep_alive=0),12) as r:
                            if not json.load(r).get('done'):return 2
                        time.sleep(2)
                return int(failed)
            except (OSError,ValueError) as e:
                print('BLOCKED',type(e).__name__,str(e)[:120] if isinstance(e,pulse.ResourceLimit) else '')
                return 2
            finally:
                ai.stop()
                time.sleep(1)


if __name__=='__main__':raise SystemExit(main())
