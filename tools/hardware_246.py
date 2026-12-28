"""No model launches or probes of unowned services."""
import argparse,json,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import engine246,local_ai

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--inspect',action='store_true')
    p.add_argument('--json',action='store_true')
    args=p.parse_args()
    data=engine246.inspect()
    data.update(service='no owned instance in CLI',portable=local_ai.EXE.is_file(),
                dualAllowed=local_ai.accelerator_allowed() and local_ai.os.getenv('JARVIS_GPU')!='1')
    print(json.dumps(data,ensure_ascii=False,indent=None if args.json else 2))
