"""Request-scoped, read-only engine telemetry. No endpoint discovery."""
import ctypes
import json
import os
import re
import subprocess
import time
from pathlib import Path

MIB=1<<20


def memory():
    info=(ctypes.c_uint64*8)()
    info[0]=ctypes.sizeof(info)
    if os.name=='nt' and ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(info)):
        return info[1]//MIB,info[2]//MIB
    return None,None


def gpu():
    try:
        exe=str(Path(os.environ.get('SystemRoot','C:/Windows'))/'System32/nvidia-smi.exe') if os.name=='nt' else 'nvidia-smi'
        proc=subprocess.run([exe,'--query-gpu=name,driver_version,memory.total,memory.free,memory.used,utilization.gpu',
            '--format=csv,noheader,nounits'],capture_output=True,timeout=2,check=True,
            creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        rows=proc.stdout.decode().strip().splitlines()
        if len(rows)!=1:return dict(reason='no unique NVIDIA device')
        name,driver,total,free,used,load=map(str.strip,rows[0].split(','))
        if not 0<=int(free)<=int(total) or not 0<=int(used)<=int(total):raise ValueError
        return dict(name=name,driver=driver,totalMiB=int(total),freeMiB=int(free),usedMiB=int(used),load=int(load) if load.isdigit() else None)
    except (ValueError,OSError,subprocess.SubprocessError) as exc:
        return dict(reason=type(exc).__name__)


def inspect():
    cpu=None
    if os.name=='nt':
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,r'HARDWARE\DESCRIPTION\System\CentralProcessor\0') as key:
                cpu=winreg.QueryValueEx(key,'ProcessorNameString')[0].strip()
        except OSError:pass
    total,free=memory()
    return dict(at=int(time.time()),cpu=cpu,totalMiB=total,freeMiB=free,gpu=gpu(),
                visibility='restricted' if 'CUDA_VISIBLE_DEVICES' in os.environ else 'inherited')


def resident(rows,model,digest=None):
    if not isinstance(rows,list):return dict(path='unknown')
    matches=[m for m in rows if isinstance(m,dict) and m.get('name')==model]
    if not matches:return dict(path='idle' if not rows else 'not-loaded')
    row=matches[0]
    if len(matches)!=1 or (digest and row.get('digest')!=digest):return dict(path='unknown')
    size,vram=row.get('size'),row.get('size_vram')
    if type(size)!=int or type(vram)!=int or not 0<=vram<=size or not 0<size<1<<40:
        return dict(path='unknown')
    details=row.get('details') or {}
    return dict(model=model,path='cpu' if not vram else 'gpu' if vram==size else 'mixed',
                bytes=size,vramBytes=vram,context=row.get('context_length'),
                quant=details.get('quantization_level') if isinstance(details,dict) else None)


def owned(client,url,process,model,digest=None):
    if not process or process.poll() is not None:return dict(path='offline')
    if not re.fullmatch(r'http://127\.0\.0\.1:\d{1,5}',url):return dict(path='unknown')
    try:
        with client.open(url+'/api/ps',timeout=1.2) as r:
            state=resident(json.load(r)['models'],model,digest)
        return state if process.poll() is None else dict(path='stale')
    except (ValueError,OSError,TypeError,KeyError) as exc:
        return dict(path='unavailable',reason=type(exc).__name__)

def select(mode,deep,free,total,vram,extra,reuse,load=None,voice=False):
    """Separate admission budgets. Free memory already reflects open programs."""
    need=(5200 if deep else 3100)+extra
    valid=type(total)==int and 0<total<=2**24 and type(free)==int and 0<free<=total
    if not valid:return dict(gpu=False,reason='无法确认物理内存')
    minimum=(768 if reuse else 3000 if not deep else 3456)+min(extra,1024)
    if free<need:return dict(gpu=False,reason=f'可用 {free} MiB，最低 {need} MiB，请等待或选择轻量模型')
    if mode not in ('auto','gpu'):return dict(gpu=False,reason='使用指定 CPU')
    if type(vram)!=int or not minimum<=vram<=2**20:return dict(gpu=False,reason='独显余量不足或未知')
    if not reuse and mode=='auto' and (voice or (load is not None and load>=90)):
        return dict(gpu=False,reason='语音冷请求或显卡繁忙，保留交互余量')
    if mode=='auto' and deep and not reuse and free<need+(640 if total<28000 else 256):
        return dict(gpu=False,reason='深度档额外内存余量不足')
    return dict(gpu=True,reason='复用已加载模型' if reuse else '由推理引擎选择卸载层数')
