from pathlib import Path
import sys,tempfile,subprocess,threading

root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
import server as s

with tempfile.TemporaryDirectory() as tmp:
    s.DB=Path(tmp)/'isolated.db'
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
            subprocess.run(['node',str(Path(__file__).with_name(script)),url,str(dest),*sys.argv[1:]],cwd=tmp,check=True,timeout=155 if '--profile' in sys.argv else 100)
        finally:
            srv.shutdown()
            thread.join()
