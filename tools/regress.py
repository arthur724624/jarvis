"""Run from a checkout. Integration uses local Chrome and disposable data."""
import argparse, json, os, subprocess, sys, time
from pathlib import Path
parser=argparse.ArgumentParser()
parser.add_argument('--integration',action='store_true')
parser.add_argument('--voice',action='store_true')
parser.add_argument('--voice-python',type=Path,help='Optional existing voice interpreter when running a disposable checkout')
parser.add_argument('--android',action='store_true')
parser.add_argument('--seed',type=int,default=2017184683)
args=parser.parse_args()
root=Path(__file__).resolve().parents[1]
env={k:v for k,v in os.environ.items() if not k.startswith(('JARVIS_', 'ANTHROPIC_', 'OLLAMA_', 'GOOGLE_ROUTES_'))}
env.update(PYTHONUTF8='1',PYTHONHASHSEED=str(args.seed))
py=[sys.executable,'-B']
commands=[py+['-m','unittest','discover','-p','test_*.py'],['node','test_commands.mjs'],['node','test_genesis1524.mjs'],['node','test_245.mjs'],
          py+['check_routing.py'],py+['independent_eval.py','--seed',str(args.seed)],py+['tools/acceptance.py']]
incomplete=False
if args.integration:
    commands.append(py+['tools/scenarios.py'])
    commands.append(py+['tools/check_flight.py','--genesis'])
    commands.append(py+['tools/check_flight.py','--studio'])
    commands.append(py+['tools/check_ui.py','--smoke'])
    commands.extend([py+['tools/'+name+'.py'] for name in ('lifecycle','check_ui','check_flight')])
    commands.append(['node','tools/project/test.mjs'])
    commands.append(py+['tools/check_ui.py','--round2'])
    if (root/'.local-ai/round2-vite/node_modules/vite/bin/vite.js').is_file():
        commands.append(['node','tools/project/vite_test.mjs'])
    else:
        incomplete=True
        print(json.dumps(dict(group='browser',case='Vite',status='BLOCKED',reason='fixture not provisioned')),flush=True)
    commands.extend([py+['tools/check_flight.py','--hud'],py+['tools/check_ui.py','--vision']])
if args.voice:
    voice=str(args.voice_python.resolve() if args.voice_python else root/'.local-ai/voice/Scripts/python.exe')
    commands.extend([[voice,'-B','-c','import livekit, sherpa_onnx'],[voice,'-B','test_voice.py']])
if args.android:
    commands.append(py+['tools/check_android.py'])
for command in commands:
    start=time.monotonic()
    name=next((p for p in command if p.endswith(('.py','.mjs'))),'voice import' if '-c' in command else 'unittest')
    group=('voice' if name in ('voice import','test_voice.py') else 'android' if 'android' in name else
           'browser' if any(s in name for s in ('check_flight','check_ui','project/')) else
           'logic' if name in ('check_routing.py','test_commands.mjs','test_genesis1524.mjs','test_245.mjs') else 'temporary_db')
    try:
        result=subprocess.run(command,cwd=root,env=env,timeout=200)
        code=result.returncode
        reason='child exited '+str(code) if code else ''
    except (OSError,subprocess.TimeoutExpired) as exc:
        code=2 if isinstance(exc,FileNotFoundError) else 1
        reason=type(exc).__name__
    print(json.dumps(dict(group=group,case=name,code=code,options=[x for x in command if x.startswith('--')],
                    seconds=round(time.monotonic()-start,3),status='PASS' if not code else
                    'BLOCKED' if reason=='FileNotFoundError' else 'FAIL',reason=reason)),flush=True)
    if code:raise SystemExit(2 if reason=='FileNotFoundError' else 1)
if incomplete:raise SystemExit(2)
