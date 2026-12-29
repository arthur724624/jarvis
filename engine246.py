"""Request-scoped, read-only engine telemetry. No endpoint discovery."""
import ctypes
from ctypes import wintypes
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


class _Guid(ctypes.Structure):
    _fields_=[('a',wintypes.DWORD),('b',wintypes.WORD),('c',wintypes.WORD),('d',ctypes.c_ubyte*8)]


class _Device(ctypes.Structure):
    _fields_=[('size',wintypes.DWORD),('kind',_Guid),('instance',wintypes.DWORD),('reserved',ctypes.c_size_t)]


def _adapters():
    """Display adapters with the power state that Windows has recorded: 1 is awake, 4 is asleep. This wakes nothing."""
    if os.name!='nt':return []
    api=ctypes.WinDLL('setupapi')
    display=_Guid(0x4d36e968,0xe325,0x11ce,(ctypes.c_ubyte*8)(0xbf,0xc1,8,0,0x2b,0xe1,3,0x18))
    api.SetupDiGetClassDevsW.restype=wintypes.HANDLE
    api.SetupDiGetClassDevsW.argtypes=[ctypes.POINTER(_Guid),wintypes.LPCWSTR,wintypes.HWND,wintypes.DWORD]
    device=ctypes.POINTER(_Device)
    api.SetupDiEnumDeviceInfo.argtypes=[wintypes.HANDLE,wintypes.DWORD,device]
    api.SetupDiGetDeviceInstanceIdW.argtypes=[wintypes.HANDLE,device,wintypes.LPWSTR,wintypes.DWORD,ctypes.c_void_p]
    api.SetupDiGetDeviceRegistryPropertyW.argtypes=[wintypes.HANDLE,device,wintypes.DWORD,ctypes.c_void_p,ctypes.c_void_p,wintypes.DWORD,ctypes.c_void_p]
    api.SetupDiDestroyDeviceInfoList.argtypes=[wintypes.HANDLE]
    present=api.SetupDiGetClassDevsW(ctypes.byref(display),None,None,2)
    if present in (None,wintypes.HANDLE(-1).value):return []
    rows=[]
    try:
        for i in range(16):
            row=_Device()
            row.size=ctypes.sizeof(row)
            if not api.SetupDiEnumDeviceInfo(present,i,ctypes.byref(row)):break
            name=ctypes.create_unicode_buffer(260)
            power=(wintypes.DWORD*14)()
            if api.SetupDiGetDeviceInstanceIdW(present,ctypes.byref(row),name,260,None) and \
               api.SetupDiGetDeviceRegistryPropertyW(present,ctypes.byref(row),30,None,power,ctypes.sizeof(power),None):
                rows.append((name.value,power[1]))
    finally:
        api.SetupDiDestroyDeviceInfoList(present)
    return rows


def asleep():
    """True if the one NVIDIA card is powered down, False if it is awake, None if this cannot be read."""
    try:
        states=[state for name,state in _adapters() if 'VEN_10DE' in name.upper()]
    except (OSError,AttributeError):
        return None
    return {1:False,4:True}.get(states[0]) if len(states)==1 else None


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


class _Entry(ctypes.Structure):
    _fields_=[('size',wintypes.DWORD),('usage',wintypes.DWORD),('pid',wintypes.DWORD),('heap',ctypes.c_size_t),
              ('module',wintypes.DWORD),('threads',wintypes.DWORD),('parent',wintypes.DWORD),('priority',wintypes.LONG),
              ('flags',wintypes.DWORD),('name',wintypes.WCHAR*260)]


class _Counters(ctypes.Structure):
    _fields_=[('size',wintypes.DWORD),('faults',wintypes.DWORD),('peak',ctypes.c_size_t),('current',ctypes.c_size_t),
              ('other',ctypes.c_size_t*6)]


def footprint(process,names=frozenset({'llama-server.exe','ollama.exe','ollama_llama_server.exe'})):
    """MiB of physical memory that the model runners of one own service hold. None if this cannot be read."""
    pid=getattr(process,'pid',None)
    if os.name!='nt' or type(pid)!=int or process.poll() is not None:return None
    kernel=ctypes.WinDLL('kernel32')
    kernel.CreateToolhelp32Snapshot.restype=kernel.OpenProcess.restype=wintypes.HANDLE
    kernel.OpenProcess.argtypes=[wintypes.DWORD,wintypes.BOOL,wintypes.DWORD]
    kernel.Process32FirstW.argtypes=kernel.Process32NextW.argtypes=[wintypes.HANDLE,ctypes.POINTER(_Entry)]
    kernel.K32GetProcessMemoryInfo.argtypes=[wintypes.HANDLE,ctypes.POINTER(_Counters),wintypes.DWORD]
    kernel.CloseHandle.argtypes=[wintypes.HANDLE]
    snapshot=kernel.CreateToolhelp32Snapshot(2,0)
    if snapshot in (None,wintypes.HANDLE(-1).value):return None
    held=0
    try:
        entry=_Entry()
        entry.size=ctypes.sizeof(entry)
        more=kernel.Process32FirstW(snapshot,ctypes.byref(entry))
        while more:
            if entry.parent==pid and entry.name.lower() in names:
                # Query rights only.
                handle=kernel.OpenProcess(0x1000,False,entry.pid)
                if not handle:return None
                try:
                    counters=_Counters()
                    counters.size=ctypes.sizeof(counters)
                    if not kernel.K32GetProcessMemoryInfo(handle,ctypes.byref(counters),counters.size):return None
                    held+=counters.current
                finally:
                    kernel.CloseHandle(handle)
            more=kernel.Process32NextW(snapshot,ctypes.byref(entry))
    finally:
        kernel.CloseHandle(snapshot)
    return held//MIB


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


def loaded(client,url,process):
    """What one own service has loaded. [] if it is offline or does not answer."""
    if not process or process.poll() is not None or not re.fullmatch(r'http://127\.0\.0\.1:\d{1,5}',url):return []
    try:
        with client.open(url+'/api/ps',timeout=1.2) as r:
            rows=json.load(r)['models']
        return rows if isinstance(rows,list) else []
    except (ValueError,OSError,TypeError,KeyError):
        return []


def owned(client,url,process,model,digest=None):
    if not process or process.poll() is not None:return dict(path='offline')
    if not re.fullmatch(r'http://127\.0\.0\.1:\d{1,5}',url):return dict(path='unknown')
    try:
        with client.open(url+'/api/ps',timeout=1.2) as r:
            state=resident(json.load(r)['models'],model,digest)
        return state if process.poll() is None else dict(path='stale')
    except (ValueError,OSError,TypeError,KeyError) as exc:
        return dict(path='unavailable',reason=type(exc).__name__)


# VRAM for one whole model with 4096 context, measured on engine 0.40.25 as 2110 and 2850 MiB, plus 100.
WHOLE={False:2210,True:2950}


def whole(deep,vram,total,context=4096):
    """True if every layer fits. Windows keeps a part of the card back, 657 of 4096 MiB on the measured one."""
    if type(vram)!=int or type(total)!=int or not 0<=vram<=total<=2**20:return False
    return vram-max(700,total*17//100)>=WHOLE[deep]+max(0,context-4096)*40//1024


def select(mode,deep,free,total,vram,extra,reuse,load=None,voice=False,fits=False):
    """Separate admission budgets. Free memory already reflects open programs."""
    need=(5200 if deep else 3100)+extra
    valid=type(total)==int and 0<total<=2**24 and type(free)==int and 0<free<=total
    if not valid:return dict(gpu=False,reason='无法确认物理内存')
    if free<need:return dict(gpu=False,reason=f'可用 {free} MiB，最低 {need} MiB，请等待或选择轻量模型')
    if mode not in ('auto','gpu'):return dict(gpu=False,reason='使用指定 CPU')
    if reuse:return dict(gpu=True,reason='复用已加载模型')
    if type(vram)!=int or not (3456 if deep else 3000)+min(extra,1024)<=vram<=2**20:
        return dict(gpu=False,reason='独显余量不足或未知')
    if mode=='auto' and (load is not None and load>=90 or voice and not fits):
        return dict(gpu=False,reason='语音冷请求或显卡繁忙，保留交互余量')
    # A split model keeps about 1 GB more in RAM than a whole one.
    if mode=='auto' and deep and not fits and free<need+(640 if total<28000 else 256):
        return dict(gpu=False,reason='深度档额外内存余量不足')
    return dict(gpu=True,reason='整个模型放入显存' if fits else '由推理引擎选择卸载层数')
