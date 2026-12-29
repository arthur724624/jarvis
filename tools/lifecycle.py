"""Run two copies of the real entry point in a disposable, offline checkout."""
from contextlib import closing
import http.client, json, os, shutil, socket, subprocess, sys, tempfile, threading, time
from pathlib import Path
from http.server import HTTPServer, BaseHTTPRequestHandler

root=Path(__file__).resolve().parents[1]
for key in list(os.environ):
    if key.startswith(('JARVIS_', 'ANTHROPIC_', 'OLLAMA_', 'GOOGLE_ROUTES_')):
        os.environ.pop(key)
bootstrap="""
import runpy,threading,http.server,pathlib,sentinel,companion,local_ai,planner,time
activate=http.server.ThreadingHTTPServer.server_activate
def signal_ready(self):
    activate(self)
    pathlib.Path('listen').write_text(str(time.perf_counter()))
http.server.ThreadingHTTPServer.server_activate=signal_ready
sentinel.AVAILABLE=False
local_ai.installed=lambda:None
companion.Companion.check=lambda *a:[]
# The older reference compiles its rules at import and has no such step.
prepare=getattr(planner,'prepare',None)
def prepared():
    prepare()
    pathlib.Path('rules').write_text('')
if prepare:
    planner.prepare=prepared
serve=http.server.ThreadingHTTPServer.serve_forever
def run(self,**kwargs):
    pathlib.Path('serve').write_text(str(time.perf_counter()))
    def monitor():
        while not pathlib.Path('stop').exists():
            threading.Event().wait(.01)
        self.shutdown()
    threading.Thread(target=monitor,daemon=True).start()
    from soak import process_stats
    import json
    before=process_stats()
    serve(self,**kwargs)
    pathlib.Path('stats').write_text(json.dumps([before,process_stats()]))
http.server.ThreadingHTTPServer.serve_forever=run
runpy.run_module('server',run_name='__main__')
"""
clock=time.perf_counter
class Other(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b'unrelated')
    def log_message(self,*args): pass

def call(port,path='/',data=None):
    with closing(http.client.HTTPConnection('127.0.0.1',port,timeout=2)) as c:
        c.request('POST' if data else 'GET',path,json.dumps(data) if data else None,
                  {'X-Jarvis':'1','Origin':f'http://127.0.0.1:{port}','Content-Type':'application/json'})
        r=c.getresponse()
        body=r.read()
        assert r.status==200,(path,r.status)
        return body

def duplicate_exit(port):
    with launch(port) as child:
        try:
            return child.wait(10)
        finally:
            if child.poll() is None: child.kill()

def launch(port):
    return subprocess.Popen([sys.executable,'-B','-c',bootstrap,'--no-browser','--port',str(port)],
                            cwd=folder,stdout=subprocess.DEVNULL)

profile='--profile' in sys.argv
timings={k:[] for k in ('listen','serve','cold_http','warm_intent','shutdown','preview')}
def mark(k,t):
    timings[k].append(round((clock()-t)*1000,2))

with tempfile.TemporaryDirectory() as folder:
    for src in [*root.glob('*.py'),root/'index.html',root/'tools'/'soak.py']:
        shutil.copy(src,folder)
    stop=Path(folder)/'stop'
    for _ in range(20 if profile else 3):
        for name in ('listen','serve','rules'):
            (Path(folder)/name).unlink(missing_ok=True)
        with socket.socket() as sock:
            sock.bind(('127.0.0.1',0))
            port=sock.getsockname()[1]
        t=clock()
        with launch(port) as child:
            try:
                # Connecting before Windows bind can add a TCP retransmit unrelated to bootstrap.
                while not (Path(folder)/'listen').exists():
                    assert child.poll() is None and clock()-t<12
                    time.sleep(.005)
                while True:
                    try:
                        assert call(port)==(root/'index.html').read_bytes()
                        break
                    except OSError:
                        assert child.poll() is None and clock()-t<12
                mark('cold_http',t)
                for name in ('listen','serve'):
                    timings[name].append(round((float((Path(folder)/name).read_text())-t)*1000,2))
                if not profile:
                    # The rules get ready by themselves once the page is up.
                    while not (Path(folder)/'rules').exists():
                        assert child.poll() is None and clock()-t<12
                        time.sleep(.01)
                if '--single' not in sys.argv and not profile:
                    assert duplicate_exit(port)==0
                for i in range(2 if profile else 10):
                    t=clock()
                    json.loads(call(port,'/intent',{'text':'查看电脑性能'}))
                    mark('warm_intent',t)
                for i in range(2 if profile else 10):
                    t=clock()
                    p=json.loads(call(port,'/deadline',{'op':'preview','text':'明天下午三点前要交报告，还要做45分钟，帮我安排并提醒'}))
                    assert p['id']
                    mark('preview',t)
                    call(port,'/deadline',{'op':'cancel','id':p['id']})
                assert json.loads(call(port,'/agents',{'op':'count'}))['active']==0
                assert call(port)
                t=clock()
                stop.touch()
                assert child.wait(8)==0
                mark('shutdown',t)
            finally:
                if child.poll() is None: child.kill()
        print('idle/after requests [MiB,handles], queue=0', (Path(folder)/'stats').read_text())
        stop.unlink()
    with HTTPServer(('127.0.0.1',0),Other) as other:
        threading.Thread(target=other.serve_forever,daemon=True).start()
        if '--single' not in sys.argv:
            assert duplicate_exit(other.server_port)!=0 and call(other.server_port)==b'unrelated'
        other.shutdown()
for name,rows in timings.items():
    rows.sort()
    import statistics
    print(name,'n',len(rows),'p50/p95/max ms',round(statistics.median(rows),2),rows[int(.95*len(rows)-.001)],rows[-1])
