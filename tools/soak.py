"""Disposable, hardware-free local HTTP/SQLite soak. No production daemon or tokens."""
import argparse, ctypes, json, os, sys, threading, time, tempfile, http.client
from contextlib import closing
from pathlib import Path

root=Path(__file__).resolve().parents[1]
for key in list(os.environ):
    if key.startswith(('JARVIS_', 'ANTHROPIC_', 'OLLAMA_', 'GOOGLE_ROUTES_')):
        os.environ.pop(key)
sys.path.insert(0,str(root))
import server

def process_stats():
    if os.name!='nt':
        return None,None
    kernel=ctypes.windll.kernel32
    count=ctypes.c_ulong()
    handle=ctypes.c_void_p(-1)
    class Info(ctypes.Structure):
        _fields_=[('size',ctypes.c_ulong),('faults',ctypes.c_ulong),('peak',ctypes.c_size_t),
                  ('current',ctypes.c_size_t),('other',ctypes.c_size_t*6)]
    info=Info()
    info.size=ctypes.sizeof(info)
    ok=ctypes.windll.psapi.GetProcessMemoryInfo(handle,ctypes.byref(info),info.size)
    handles=kernel.GetProcessHandleCount(handle,ctypes.byref(count))
    return round(info.current/1048576,2) if ok else None,count.value if handles else None


def sample(httpd,stats):
    import planner, missions, dispatch
    from datetime import datetime
    now=datetime.now()
    due=planner.explicit_time('in one and a half hours',now)
    if due!=int(now.timestamp())+5400:
        raise RuntimeError('time parse')
    preview=dispatch.Book(server.connect)
    ticket=preview.preview('明天下午三点前要交报告，还要做45分钟，帮我安排并提醒')
    preview.cancel(ticket['id'])
    if preview.pending or server.pulse.diagnostic()['queued']:
        raise RuntimeError('queue or permit')
    job=dict(status='running',log=[],text='smoke')
    def read(): return 'read'
    def no_replay(): raise RuntimeError('replayed')
    for fn in (read,no_replay):
        if missions.checkpoint(job,'health','smoke',fn,lambda row:None)!='read':
            raise RuntimeError('checkpoint')
    port=httpd.server_port
    with closing(http.client.HTTPConnection('127.0.0.1',port,timeout=4)) as client:
        client.request('POST','/intent',json.dumps({'text':'检查内存'}),
                       {'X-Jarvis':'1','Origin':f'http://127.0.0.1:{port}','Content-Type':'application/json'})
        response=client.getresponse()
        if response.status!=200 or json.loads(response.read())['code']!='P':
            raise RuntimeError('routing')
    server.modify(dict(op='add',items=[dict(title='Synthetic',kind='task',due=1)]))
    due=server.due_now()+server.due_now()
    stats['duplicates']+=max(0,len(due)-1)
    with closing(server.connect()) as db,db:
        if due!=['Synthetic'] or db.execute('PRAGMA quick_check').fetchone()[0]!='ok':
            raise RuntimeError('integrity')
        db.execute("DELETE FROM entries WHERE kind='task' AND title='Synthetic'")


def rotate(path,limit=4*1024**2,parts=3):
    import shutil
    if shutil.disk_usage(path.parent).free<300*1024**2:
        raise SystemExit('Under 300 MiB free, preserve logs and stop')
    if not path.exists() or path.stat().st_size<limit:return
    for i in range(1,parts+1):
        target=path.with_suffix(f'.{i}.jsonl')
        if not target.exists():
            path.rename(target)
            return
    raise SystemExit('Diagnostic log limit reached. Preserve logs before resuming')


def run(args):
    output=root/'.local-ai/genesis-soak'
    output.mkdir(parents=True,exist_ok=True)
    path=output/('long.jsonl' if args.hours else 'smoke.jsonl')
    stats=dict(active=0,unobserved=0,downtime=0,checks=0,failures=0,duplicates=0,restarts=0)
    if args.resume:
        with path.open('rb') as f:
            last=None
            for line in f:
                if not line.endswith(b'\n'):
                    raise SystemExit('Incomplete final sample, preserve log and inspect before resuming')
                last=json.loads(line)
            if not last or last['failures'] or last['duplicates']:
                raise SystemExit('No healthy sample to resume')
        for k in stats:
            stats[k]=last[k]
        stats['restarts']+=1
        stats['downtime']+=max(0,time.time()-last['wall'])
    limit=args.hours*3600 if args.hours else 5
    period=30 if args.hours else 1
    if stats['active']>=limit:
        raise SystemExit('Run already complete')
    mode='a' if args.resume or not args.hours else 'x'
    if mode=='x' and list(output.glob('long*.jsonl')):raise SystemExit('Existing session. Inspect before resuming')
    if mode=='x':path.touch(exist_ok=False)
    with tempfile.TemporaryDirectory() as folder:
        server.DB=Path(folder)/'synthetic.db'
        server.setup()
        server.workers=server.agents.Queues(None,None,connect=server.connect)
        with server.LocalServer(('127.0.0.1',0),server.Handler) as httpd:
            thread=threading.Thread(target=httpd.serve_forever,daemon=True)
            thread.start()
            last=time.monotonic()
            try:
                while stats['active']<limit:
                    try:
                        sample(httpd,stats)
                        ok=True
                    except Exception:
                        stats['failures']+=1
                        ok=False
                    now=time.monotonic()
                    delta=now-last
                    last=now
                    prior=stats['active']
                    if not ok or delta>period+5:
                        stats['unobserved']+=delta
                    elif ok:
                        stats['active']+=delta
                    stats['checks']+=1
                    mem,handles=process_stats()
                    milestones=[h for h in (1,8,24,72,168) if prior<h*3600<=stats['active']]
                    row=dict(stats,wall=time.time(),memoryMiB=mem,handles=handles,integrity=ok,
                             queue=server.workers.handle(dict(op='count'))['active'],milestones=milestones)
                    rotate(path)
                    with path.open('a',encoding='utf8') as log:
                        print(json.dumps(row),file=log,flush=True)
                    if milestones or not args.hours or stats['checks']%120==1:
                        print(row,flush=True)
                    if mem is not None and mem>1024 or handles is not None and handles>5000:
                        raise SystemExit('Resource ceiling exceeded, inspect before restarting')
                    if not ok or stats['duplicates']:
                        raise SystemExit('Soak stopped on failed check')
                    if stats['active']<limit:
                        time.sleep(period)
            except KeyboardInterrupt:
                print('Stopped. Metrics saved.')
            finally:
                httpd.shutdown()
                thread.join()

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--hours',type=int,choices=[1,8,24,72,168])
    p.add_argument('--resume',action='store_true')
    run(p.parse_args())
