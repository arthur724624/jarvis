"""Exercise the real dual-service dispatcher using only temporary profiles."""
import argparse,json,os,socket,time,sys
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import local_ai as ai
import pulse
from tools.compare_local import backend_env,sample,managed_home


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--managed',action='store_true',required=True)
    parser.add_argument('--mode',choices=('legacy','auto','cpu','gpu'),default='legacy')
    args=parser.parse_args()
    if not ai.EXE.is_file():return 2
    env={k:v for k,v in os.environ.items() if k.upper() in
         ('PATH','SYSTEMROOT','WINDIR','COMSPEC','PROGRAMFILES','PROGRAMW6432','NUMBER_OF_PROCESSORS','JARVIS_DUAL','JARVIS_GPU')}
    backend_env('auto',env,os.environ)
    with managed_home() as tmp:
        env.update(HOME=tmp,USERPROFILE=tmp,TEMP=tmp,TMP=tmp,LOCALAPPDATA=tmp,APPDATA=tmp)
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
                for model in (ai.DEEP_MODEL,ai.MODEL):
                    if ai._process.poll() is not None:return 2
                    if model not in (ai.installed() or ()):
                        print('BLOCKED',model,'MISSING_OR_INACCESSIBLE',flush=True)
                        failed=True
                        continue
                    with ai.single_generation(actor='friday' if model==ai.DEEP_MODEL else 'jarvis'):
                        with pulse.slot(model):
                            result,first,elapsed=sample(model,'Planner.','remind me in 35 minutes to read',timeout=180)
                    d=ai.diagnostics()
                    print(json.dumps(dict(stage='daily',result=result,first=first,total=elapsed,
                        request=model,dual=ai.runtime()['dual'],sample=d)),flush=True)
                    failed|=result!=35 or d.get('model')!=model or d['path'] not in ('cpu','mixed','gpu')
                    if args.mode=='legacy':
                        failed|=d.get('service')!=('main' if model==ai.DEEP_MODEL else 'accelerator')
                    if model==ai.DEEP_MODEL and d.get('model')==model:
                        owner=ai._accelerator if d['service']=='accelerator' else ai._process
                        if not owner or owner.poll() is not None:return 2
                        with patch.object(ai,'BASE',ai._accelerator_url if owner is ai._accelerator else ai.BASE):
                            with ai.endpoint('/api/generate',dict(model=model,keep_alive=0),12) as r:
                                if not json.load(r).get('done'):return 2
                        time.sleep(2)
                return int(failed)
            except (OSError,ValueError) as e:
                print('BLOCKED',type(e).__name__)
                return 2
            finally:
                ai.stop()
                time.sleep(1)


if __name__=='__main__':raise SystemExit(main())
