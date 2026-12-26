from pathlib import Path
import sys,tempfile,subprocess,threading
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import server as s
with tempfile.TemporaryDirectory() as tmp:
    s.DB=Path(tmp)/'isolated.db'
    s.setup()
    s.modify(dict(op='add',items=[dict(kind='task',title='Local test task'),dict(kind='memory',title='Never exported')]))
    s.workers=s.agents.Queues(s.chat,s.advisor.report,s.collect_step,s.connect)
    srv=s.ThreadingHTTPServer(('127.0.0.1',0),s.Handler)
    url=f'http://127.0.0.1:{srv.server_port}/'
    s.background=s.companion.Companion(s.connect,url)
    s.watch=s.sentinel.Watch(s.connect,lambda *_:None)
    s.home=s.personal.Home('http://test','mock',['light.test','sensor.test'])
    level=0
    def mock(path,body=None):
        global level
        if body:
            level=0 if path.endswith('turn_off') else body.get('brightness_pct',100)
            return []
        return dict(entity_id=path.split('/')[1],state='on' if level else 'off',attributes=dict(brightness=round(level*2.55)))
    s.home.request=mock
    s.local_ai.installed=lambda:set()
    def answer(body):
        assert 'tools' not in body and len(body['messages'])==2
        assert 'Never exported' not in str(body)
        return [dict(text='local text reply')]
    s.generate=answer
    versions=[]
    def design(prompt,schema,*args):
        if 'html' in schema['properties']:
            versions.append(prompt)
            number=1 if 'output' in prompt else 0
            return (dict(html='<button id="add">Add</button><p id="v">0</p>',css='',
                js="document.getElementById('add').onclick=function(){document.getElementById('v').textContent="+str(number)+"}"),'mock')
        return (dict(title='Tracker',fields=[
            dict(label='内容',kind='text'),dict(label='时长',kind='number')]),'mock')
    s.local_ai.structured=design
    worker=threading.Thread(target=srv.serve_forever,daemon=True)
    worker.start()
    try:
        subprocess.run(['node',str(Path(__file__).with_suffix('.mjs')),url,*sys.argv[1:]],cwd=tmp,check=True,timeout=120)
        if any(arg in sys.argv for arg in ('--smoke','--vision','--round2')):
            sys.exit(0)
        assert len(versions)==2 and 'output' in versions[-1]
        import zipfile
        import importlib.util
        with zipfile.ZipFile(Path(tmp)/'bundle.zip') as archive:
            for name in ('schema.json','index.html','app.py','check.py'):
                (Path(tmp)/name).write_bytes(archive.read(name))
        for name,template in [('app.py','records_backend.py'),('check.py','records_check.py')]:
            assert (Path(tmp)/name).read_text(encoding='utf8')==(s.ROOT/'templates'/template).read_text(encoding='utf8')
        subprocess.run([sys.executable,'-B','-E','-s','check.py'],cwd=tmp,check=True,timeout=15)
        spec=importlib.util.spec_from_file_location('isolated_export',Path(tmp)/'app.py')
        project=importlib.util.module_from_spec(spec)
        spec.loader.exec_module(project)
        project.ROOT=Path(tmp)
        project.DB=project.ROOT/'test-records.db'
        with project.serve(0) as app:
            thread=threading.Thread(target=app.serve_forever,daemon=True)
            thread.start()
            try:
                subprocess.run(['node',str(Path(__file__).with_name('check_app.mjs')),'http://'+app.host+'/'],
                    input=b'',cwd=tmp,check=True,timeout=40)
            finally:
                app.shutdown()
                thread.join()
    finally:
        srv.shutdown()
        srv.server_close()
        worker.join()
