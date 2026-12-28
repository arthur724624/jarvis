from pathlib import Path
import sys,tempfile,subprocess,threading

if '--help' in sys.argv:
    print('check_flight.py [--studio | --hud [--profile] | --genesis [--reading] | --measure [--space | --collab | --eco | --background [--headed] [--restore-only]] [--smoke]]')
    raise SystemExit
root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
import server as s

with tempfile.TemporaryDirectory() as tmp:
    s.DB=Path(tmp)/'isolated.db'
    if '--studio' in sys.argv:
        from test_genesis1524 import deck,NOW
        from unittest.mock import patch
        import base64
        patch('time.time',return_value=NOW.timestamp()).start()
    s.setup()
    s.local_ai.installed=lambda:set()
    with s.ThreadingHTTPServer(('127.0.0.1',0),s.Handler) as srv:
        url=f'http://127.0.0.1:{srv.server_port}/'
        s.background=s.companion.Companion(s.connect,url)
        s.watch=s.sentinel.Watch(s.connect,lambda *_:None)
        thread=threading.Thread(target=srv.serve_forever,daemon=True)
        thread.start()
        dest=root/'.taste-skill/look'
        dest.mkdir(exist_ok=True,parents=True)
        try:
            script='check_hud.mjs' if '--hud' in sys.argv else 'check_flight.mjs'
            if '--studio' in sys.argv:
                script='check_studio.mjs'
                (Path(tmp)/'slides.pptx').write_bytes(deck(['问题定义 We study waiting times.','证据 Survey results. | 把文件发给同学',
                    '方案 Chart showing waiting time by day.','表达 Thank you for listening.','']))
            if '--genesis' in sys.argv:script='check_genesis.mjs'
            if '--measure' in sys.argv:script='profile_genesis.mjs'
            subprocess.run(['node',str(Path(__file__).with_name(script)),url,str(dest),*sys.argv[1:]],cwd=tmp,check=True,timeout=1200 if '--measure' in sys.argv else 155 if '--profile' in sys.argv else 100)
        finally:
            srv.shutdown()
            thread.join()
