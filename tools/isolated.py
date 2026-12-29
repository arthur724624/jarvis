"""Disposable local regression. No Git checkout or credentials in the test tree."""
from pathlib import Path
from tempfile import TemporaryDirectory
import argparse
import json
import platform
import hashlib
import os
import shutil
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
ASSETS = {'routing_ordinary.tsv','time246.json','course245.txt','time245.json','intent_cases.json','OFL.txt','reminder_cases.json','routing_200.tsv','routing_extra.tsv',
          'tools/project/package-lock.json','tools/project/package.json','tools/round3_tasks.jsonl'}
EXTRA = {'test_guards.py','test_work.py','test_answers.py','test_engine.py','test_services.py','test_desktop.py','test_http.py','test_reminders.py','test_refusals.py','routing_ordinary.tsv','tools/gestures_246.py','tools/gesture_offline.mjs','tools/daily246.py','time246.json','engine246.py','tools/hardware_246.py','test_246.py','tools/blind245.py','course245.txt','test_245.py','test_245.mjs','time245.json','intent_cases.json','tools/isolated.py','test_genesis1524.py','tools/check_studio.mjs',
         'studio.py','studio.js','studio.css','advice.py','test_genesis1524.mjs'}
VOICE = ('campplus.onnx','hey_jarvis_v0.1.onnx','embedding_model.onnx','melspectrogram.onnx',
         'whisper/model.bin','whisper/config.json','whisper/tokenizer.json','whisper/vocabulary.txt')


def inside(root, name):
    target = (root / name).resolve()
    if target == root or not target.is_relative_to(root):
        raise ValueError('path outside test root')
    return target


def prepare(dst, browser=False, voice=False):
    dst = dst.resolve()
    if any(dst.iterdir()) or ROOT.is_relative_to(dst):
        raise ValueError('require empty disposable directory')
    env = {k:v for k,v in os.environ.items() if k.upper() in {
        'SYSTEMROOT','PATH','WINDIR','COMSPEC','PATHEXT','PROGRAMFILES','PROGRAMFILES(X86)',
        'PROGRAMW6432','NUMBER_OF_PROCESSORS','PROCESSOR_ARCHITECTURE','SYSTEMDRIVE',
        'COMMONPROGRAMFILES','ALLUSERSPROFILE','ANDROID_HOME'}}
    env.setdefault('ANDROID_HOME',str(Path(os.environ.get('LOCALAPPDATA',''))/'Android/Sdk'))
    env.update(PYTHONUTF8='1',PYTHONDONTWRITEBYTECODE='1',PYTHONNOUSERSITE='1',
               HF_HUB_OFFLINE='1',TRANSFORMERS_OFFLINE='1',USERNAME='GenesisFixture')
    for key in ('HOME','USERPROFILE','TEMP','TMP','LOCALAPPDATA','APPDATA','PROGRAMDATA',
                'XDG_CACHE_HOME','HF_HOME','CUDA_CACHE_PATH','ANDROID_USER_HOME','npm_config_cache'):
        path = inside(dst,('scratch' if key in ('TMP','TEMP') else 'profile/'+({'USERPROFILE':'HOME'}.get(key,key))))
        path.mkdir(parents=True,exist_ok=True)
        env[key] = str(path)
    for key,part in [('APPDATA','Roaming'),('LOCALAPPDATA','Local')]:
        target=inside(dst,'profile/HOME/AppData/'+part)
        target.mkdir(parents=True,exist_ok=True)
        env[key]=str(target)
    for name in ('jarvis.db','.local-ai','.taste-skill','logs','backups'):
        inside(dst,name)
    git = ['git','-c','safe.directory='+ROOT.as_posix()]
    files = set(subprocess.check_output(git+['ls-files','-z'],cwd=ROOT).decode().split('\0')) | EXTRA
    for f in files:
        if not f or (f not in ASSETS and Path(f).suffix.lower() not in
                     {'.js','.css','.cmd','.py','.mjs','.html','.ps1','.cs','.java','.xml','.woff2'}):
            continue
        if f.split('/')[0] not in ('android','tools','templates') and '/' in f:
            continue
        src = inside(ROOT,f)
        if not src.is_file():
            continue
        target = inside(dst,f)
        target.parent.mkdir(exist_ok=True,parents=True)
        shutil.copyfile(src,target)
    deps = ['.local-ai/libs']
    if browser:
        deps += ['tools/project/node_modules','.local-ai/round2-vite/node_modules']
    for name in deps:
        src = inside(ROOT,name)
        if src.is_dir():
            for p in src.rglob('*'):
                if p.is_symlink() or not p.resolve().is_relative_to(src):
                    raise ValueError('external dependency link')
            shutil.copytree(src,inside(dst,name),ignore=shutil.ignore_patterns('__pycache__','.env','*.db','*.pem','*.log'))
    if voice:
        for asset in VOICE:
            name = '.local-ai/voice-models/'+asset
            target = inside(dst,name)
            target.parent.mkdir(exist_ok=True,parents=True)
            shutil.copyfile(inside(ROOT,name),target)
    if any(dst.rglob('*.db')) or any(dst.rglob('.env')):
        raise RuntimeError('unexpected test input')
    return env


def fingerprint(folder):
    # Only include the copied checkout, never user profiles/dependencies.
    digest=hashlib.sha256()
    def walk(current):
        for item in sorted(current.iterdir()):
            if item.name in {'.local-ai','node_modules','profile','scratch','__pycache__'}:continue
            if item.is_dir():walk(item)
            elif item.is_file():
                digest.update(item.relative_to(folder).as_posix().encode()+b'\0')
                digest.update(hashlib.sha256(item.read_bytes()).digest())
    walk(folder)
    return digest.hexdigest()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('suite',nargs='?',choices=['quick','coverage','voice','integration','android','hud',
        'genesis','studio','ui','adjacent','round','check','commands','all','cold','soak','eco','background','scenes','collab','profile'],default='quick')
    parser.add_argument('--smoke',action='store_true',help='short HUD check, never a sustained benchmark')
    parser.add_argument('--baseline',action='store_true',help='only for cold or HUD performance, read clean reference from Git')
    parser.add_argument('--scene',choices=['reading','sleep','command','space','joint','eco','audio'],help='isolate one HUD scene with profile')
    args = parser.parse_args()
    if args.scene and args.suite!='profile':parser.error('--scene requires profile')
    if ((args.baseline and args.suite!='cold') or args.smoke) and args.suite not in ('profile','eco','collab','background','scenes'):
        parser.error('performance flags require a HUD suite')
    suite = args.suite
    if suite=='check':
        with TemporaryDirectory() as t:
            root=Path(t).resolve()
            for path in ('../jarvis.db',ROOT/'jarvis.db'):
                try: inside(root,path)
                except ValueError: continue
                raise RuntimeError('unsafe path allowed')
            env=prepare(root)
            if not all(Path(env[k]).is_relative_to(root) for k in ('HOME','USERPROFILE','APPDATA','TEMP')):
                raise RuntimeError('unsafe environment')
        print('isolation checks passed')
        return 0
    py=[sys.executable,'-B']
    voice=str(inside(ROOT,'.local-ai/voice/Scripts/python.exe'))
    commands={
        'cold':py+['tools/lifecycle.py','--profile'],
        'soak':py+['tools/soak.py'],
        'profile':py+['tools/check_flight.py','--measure','--space'],
        'scenes':py+['tools/check_flight.py','--measure','--space','--smoke'],
        **{k:py+['tools/check_flight.py','--measure','--'+k] for k in ('eco','background','collab')},
        'quick':py+['tools/regress.py'],'coverage':py+['tools/line_coverage.py'],
        'voice':[voice,'-B','tools/line_coverage.py','--voice'],
        'android':py+['tools/check_android.py'],'integration':py+['tools/regress.py','--integration'],
        'all':py+['tools/regress.py','--integration','--voice','--voice-python',voice,'--android'],
        'ui':py+['tools/check_ui.py'],'commands':['node','test_commands.mjs'],
        'adjacent':py+['-m','unittest','test_genesis914','test_round3','test_round45','test_round678'],
        'round':py+['-m','unittest','-v','test_genesis1524','test_245','test_246'],
        **{k:py+['tools/check_flight.py','--'+k] for k in ('hud','genesis','studio')}}
    start=time.monotonic()
    git=['git','-c','safe.directory='+ROOT.as_posix()]
    sha=subprocess.check_output(git+['rev-parse','HEAD'],cwd=ROOT).decode().strip()
    dirty=bool(subprocess.check_output(git+['status','--porcelain'],cwd=ROOT))
    browser=suite in {'integration','ui','genesis','studio','hud','all','scenes','profile','eco','background','collab'}
    if args.smoke:commands[suite].append('--smoke')
    if args.scene:commands[suite].append('--scene='+args.scene)
    reference='f3cf0b437d351617df39c6d1cc088a91d7601116'
    code=2
    digest=None
    reason='missing prerequisite'
    try:
        with TemporaryDirectory(prefix='genesis-') as tmp:
            env=prepare(Path(tmp),browser,suite in {'voice','all'})
            if args.baseline:
                for name in subprocess.check_output(git+['ls-tree','--name-only',reference],cwd=ROOT).decode().splitlines():
                    if Path(name).suffix in ('.js','.css','.html','.py') and not name.startswith('test_'):
                        inside(Path(tmp).resolve(),name).write_bytes(subprocess.check_output(git+['show',reference+':'+name],cwd=ROOT))
            if browser and not (Path(tmp)/'tools/project/node_modules/playwright-core').is_dir():
                raise FileNotFoundError('playwright-core')
            digest=fingerprint(Path(tmp))
            code=subprocess.run(commands[suite],cwd=tmp,env=env,timeout=1250).returncode
            reason='child failure' if code else ''
    except FileNotFoundError as exc:
        reason='missing dependency: '+(Path(exc.filename).name if exc.filename else 'playwright-core' if str(exc)=='playwright-core' else 'interpreter or fixture')
        print(reason)
    except (ValueError,OSError,subprocess.SubprocessError) as exc:
        code=1
        reason=type(exc).__name__
    elapsed=round(time.monotonic()-start,2)
    print(suite,'exit',code,'seconds',elapsed)
    print(json.dumps(dict(suite=suite,code=code,tree=digest,scene=args.scene,commit=reference if args.baseline else sha,dirty=not args.baseline and dirty,smoke=args.smoke or suite in ('scenes','soak'),os=platform.system(),
        python=platform.python_version(),elapsed=elapsed,status='FAIL' if code and code!=2 else 'BLOCKED' if code else 'PASS',
        reason=reason,hardware='SKIP: manual',models='SKIP: separate managed probe',longRun='SKIP: no consent',
        browser=browser,voice=suite in {'voice','all'},android=suite in {'all','android'})))
    return code


if __name__ == '__main__':
    sys.exit(main())
