"""Local hand tracking. Only --install accesses the network."""
import argparse,base64,hashlib,io,json,sys,tarfile,tempfile
from pathlib import Path
from urllib import request
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import server

VERSION='0.10.14'
NPM='https://registry.npmjs.org/@mediapipe/tasks-vision/-/tasks-vision-0.10.14.tgz'
MODEL='https://storage.googleapis.com/mediapipe-models/hand_landmarker/hand_landmarker/float16/1/hand_landmarker.task?generation=1682480004222387'
SRI='vOifgZhkndgybdvoRITzRkIueWWSiCKuEUXXK6Q4FaJsFvRJuwgg++vqFUMlL0Uox62U5aEXFhHxlhV7Ja5e3Q=='
MD5='FTGEMOo4UWcP6ZFBFqnPrQ=='
PIN='991f462f21a2b09b7fa601384f2678546d7de3a4ad27975f80ee94d56e57b63f'
TASK='hand_landmarker.task'


class Direct(request.HTTPRedirectHandler):
    def redirect_request(self,*args):return None


def fetch(url,limit,algo,expected):
    with request.build_opener(Direct()).open(url,timeout=45) as res:
        data=res.read(limit+1)
        if res.status!=200 or res.url!=url or not 0<len(data)<=limit:
            raise ValueError('Invalid download')
    if hashlib.new(algo,data).digest()!=base64.b64decode(expected):
        raise ValueError('Official digest mismatch')
    return data


def extract(blob,path):
    allowed={'package/'+name for name in server.GESTURE_ASSETS-{TASK}}|{'package/package.json'}
    found=set()
    with tarfile.open(fileobj=io.BytesIO(blob),mode='r:gz') as tar:
        total=0
        for member in tar:
            name=member.name
            total+=member.size
            if (not member.isfile() or total>20231680 or not name.startswith('package/')
                    or '..' in name or '\\' in name or ':' in name or name.count('//')):
                raise ValueError('Invalid package entry')
            if name not in allowed:continue
            if name in found or member.size<=0:raise ValueError('Duplicate/empty entry')
            data=tar.extractfile(member).read()
            found.add(name)
            if name=='package/package.json':
                meta=json.loads(data)
                if (meta['name'],meta['version'],meta['license'])!=('@mediapipe/tasks-vision',VERSION,'Apache-2.0'):
                    raise ValueError('Metadata mismatch')
            else:
                dest=path/name[8:]
                dest.parent.mkdir(exist_ok=True)
                dest.write_bytes(data)
    if found!=allowed:raise ValueError('Missing assets: '+str(allowed-found))


def verify(path):
    return server.import_gestures(path,PIN)


def switch(path):
    sizes=verify(path)
    base=server.ROOT.resolve()/'.local-ai/gestures'
    current=server.gesture_root()
    if current!=base or (base/'manifest.json').exists():
        verify(current)
        return dict(status='already installed',sizes=sizes)
    server.import_gestures(path,PIN,True)
    return dict(status='installed',sizes=sizes)


def rollback():
    base=server.ROOT.resolve()/'.local-ai/gestures'
    current=server.gesture_root()
    if base==current or (base/'manifest.json').exists():raise ValueError('No managed activation')
    # Only deactivate a bundle installed by this tool. Preserve its bytes and pointer.
    marker=current/'manifest.json'
    if marker.resolve()!=marker or marker.stat().st_size>8192 or hashlib.sha256(marker.read_bytes()).hexdigest()!=PIN:
        raise ValueError('Unrecognized installation')
    dest=base/('inactive-'+current.name)
    if dest.exists():raise ValueError('Marker collision')
    (base/'current').rename(dest)
    return dict(status='inactive',restoreFrom=current.name)


def self_test():
    """Round trip the authentic assets in a separate empty root, never the live marker."""
    from unittest.mock import patch
    source=server.gesture_root()
    verify(source)
    with tempfile.TemporaryDirectory() as tmp,patch.object(server,'ROOT',Path(tmp).resolve()):
        case=server.ROOT/'case'
        case.mkdir()
        for name in server.GESTURE_ASSETS|{'manifest.json'}:
            dest=case/name
            dest.parent.mkdir(exist_ok=True)
            dest.write_bytes((source/name).read_bytes())
        switch(case)
        first=server.gesture_root()
        if first==case:raise ValueError('Expected staged installation')
        (case/TASK).write_bytes(b'bad')
        try:switch(case)
        except ValueError:pass
        else:raise ValueError('Accepted damaged file')
        if first!=server.gesture_root():raise ValueError('Lost previous installation')
        verify(first)
        rollback()
        if server.gesture_root()!=first.parent:raise ValueError('Rollback failed')
        switch(first)
        verify(server.gesture_root())
        return dict(isolated=True,damagedRejected=True,rollback=True,reimport=True)


def install():
    current=server.gesture_root()
    if current.name!='gestures' or (current/'manifest.json').exists():
        return dict(status='already installed',sizes=verify(current))

    with tempfile.TemporaryDirectory() as tmp:
        path=Path(tmp).resolve()
        archive=fetch(NPM,6077665,'sha512',SRI)
        extract(archive,path)
        task=fetch(MODEL,7819105,'md5',MD5)
        if len(task)!=7819105:raise ValueError('Model size mismatch')
        (path/TASK).write_bytes(task)
        hashes={name:hashlib.sha256((path/name).read_bytes()).hexdigest() for name in sorted(server.GESTURE_ASSETS)}
        raw=json.dumps(dict(version=VERSION,license='Apache-2.0',**hashes),sort_keys=True).encode('ascii')
        (path/'manifest.json').write_bytes(raw)
        print(json.dumps(dict(verifiedOfficial=True,archiveBytes=len(archive),files=hashes,
                              manifest=hashlib.sha256(raw).hexdigest())))
        return switch(path)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    g=p.add_mutually_exclusive_group()
    for k in ('check','plan','verify','install','rollback','self-test'):g.add_argument('--'+k,action='store_true')
    g.add_argument('--import-dir',type=Path)
    a=p.parse_args()
    try:
        if a.plan:
            result=dict(version=VERSION,runtimeLicense='Apache-2.0',official=[NPM,MODEL],
                        downloadBytes=6077665+7819105,sha512=SRI,modelMD5=MD5,modelBytes=7819105,
                        manifestSHA256=PIN,target='.local-ai/gestures')
        elif a.self_test:result=self_test()
        elif a.rollback:result=rollback()
        elif a.import_dir:result=switch(a.import_dir)
        elif a.install:result=install()
        else:result=verify(server.gesture_root())
        print(json.dumps(result))
    except (ValueError,KeyError,TypeError,OSError,tarfile.TarError) as exc:
        print('BLOCKED',type(exc).__name__,str(exc) if isinstance(exc,ValueError) else getattr(exc,'code',''))
        return 2
    return 0


if __name__=='__main__':raise SystemExit(main())
