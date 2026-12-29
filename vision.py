"""Opt-in, in-memory Windows OCR and OpenCV Zoo YOLOX inference."""
import base64
import hashlib
import json
import os
import re
import subprocess
import threading
import time
from pathlib import Path
import engine246
from companion import PS, FLAGS

ROOT=Path(__file__).resolve().parent
MODEL=ROOT/'.local-ai/yolox.onnx'
SHA='c5c2d13e59ae883e6af3b45daea64af4833a4951c92d116ec270d9ddbe998063'
LABELS=('人 自行车 汽车 摩托车 飞机 公交车 火车 卡车 船 红绿灯 消防栓 停车标志 停车计时器 长椅 鸟 猫 狗 马 羊 牛 '
        '大象 熊 斑马 长颈鹿 背包 雨伞 手提包 领带 行李箱 飞盘 滑雪板 单板滑雪 运动球 风筝 棒球棒 棒球手套 滑板 冲浪板 网球拍 '
        '瓶子 酒杯 杯子 叉子 刀 勺子 碗 香蕉 苹果 三明治 橙子 西兰花 胡萝卜 热狗 披萨 甜甜圈 蛋糕 椅子 沙发 盆栽 床 餐桌 马桶 '
        '电视 笔记本电脑 鼠标 遥控器 键盘 手机 微波炉 烤箱 烤面包机 水槽 冰箱 书 时钟 花瓶 剪刀 玩具熊 吹风机 牙刷').split()
ERROR=re.compile(r'\b(?:fatal error|error|exception|failed|traceback|undefined reference|[a-z]+(?:error|exception)|C\d{4})\b|错误|异常|未定义|失败',re.I)
_lock=threading.Lock()
_net=None
_gpu_lock=threading.Lock()
_gpu={}
_next=0


def gpu():
    global _next,_gpu
    exe=Path(os.getenv('SystemRoot','C:/Windows'))/'System32/nvidia-smi.exe'
    if not exe.is_file() or time.monotonic()<_next or not _gpu_lock.acquire(False):
        return _gpu
    try:
        if _gpu.get('vram')==0 and engine246.asleep():
            # Nothing has run since the last reading. Another question would wake the card.
            _gpu=dict(_gpu,gpu=None,gpuAsleep=True)
            _next=time.monotonic()+5
            return _gpu
        output=subprocess.check_output([str(exe),'--query-gpu=name,utilization.gpu,memory.used,memory.total,memory.free',
                '--format=csv,noheader,nounits'],timeout=3,creationflags=FLAGS,stderr=subprocess.DEVNULL)
        rows=output.decode().strip().splitlines()
        if len(rows)!=1:raise ValueError
        name,load,used,total,free=map(str.strip,rows[0].split(','))
        if not 0<=int(free)<=int(total) or not 0<=int(used)<=int(total):raise ValueError
        _gpu=dict(gpu=int(load) if load.isdigit() else None,gpuName=name,vram=int(used),vramTotal=int(total),vramFree=int(free))
        _next=time.monotonic()+(5 if int(used)>0 else 20)
    except (OSError,ValueError,IndexError,subprocess.SubprocessError):
        _gpu={}
        _next=time.monotonic()+60
    finally:
        _gpu_lock.release()
    return _gpu


def ocr(raw,lang):
    try:
        script=(ROOT/'vision-ocr.ps1').read_text(encoding='utf8')
        result=subprocess.run([str(PS),'-NoProfile','-NonInteractive','-Command',script],
            input=base64.b64encode(raw)+b'\n'+lang.encode()+b'\n',capture_output=True,
            check=True,timeout=20,creationflags=FLAGS)
        data=json.loads(result.stdout.decode('utf-8-sig'))
    except (OSError,ValueError,subprocess.SubprocessError) as exc:
        raise ValueError('本机文字识别不可用，请检查 Windows OCR 语言包。') from exc
    if not isinstance(data,dict) or not isinstance(data.get('lines'),list):
        raise ValueError('文字识别未返回有效结果。')
    data['lines']=[r for r in data['lines'] if isinstance(r,dict) and isinstance(r.get('text'),str)]
    for row in data['lines']:
        row['error']=bool(ERROR.search(row['text']))
    return data


def detect(image,cv,np):
    global _net
    if _net is None:
        if not MODEL.is_file() or hashlib.sha256(MODEL.read_bytes()).hexdigest()!=SHA:
            raise ValueError('缺少已校验的 YOLOX 模型，请按使用说明安装。')
        _net=cv.dnn.readNetFromONNX(str(MODEL))
    h,w=image.shape[:2]
    ratio=640/max(h,w)
    rw,rh=max(1,int(w*ratio)),max(1,int(h*ratio))
    canvas=np.full((640,640,3),114,np.uint8)
    canvas[:rh,:rw]=cv.resize(image,(rw,rh))
    _net.setInput(cv.dnn.blobFromImage(canvas,swapRB=True))
    output=_net.forward().reshape(-1,85)
    boxes,classes,scores=[],[],[]
    start=0
    for stride in (8,16,32):
        n=640//stride
        chunk=output[start:start+n*n]
        start+=n*n
        for i in np.flatnonzero(chunk[:,4]>=.4):
            data=chunk[i]
            category=int(data[5:].argmax())
            score=float(data[4]*data[5+category])
            if score<.4:
                continue
            center=(data[:2]+[i%n,i//n])*stride/ratio
            size=np.exp(data[2:4])*stride/ratio
            x,y=np.maximum(0,center-size/2).astype(int)
            right,bottom=np.minimum([w,h],center+size/2).astype(int)
            if right>x and bottom>y:
                boxes.append([int(x),int(y),int(right-x),int(bottom-y)])
                classes.append(category)
                scores.append(score)
    results=[]
    if boxes:
        for i in cv.dnn.NMSBoxesBatched(boxes,scores,classes,.4,.45)[:30]:
            x,y,width,height=boxes[i]
            results.append(dict(label=LABELS[classes[i]],score=round(scores[i]*100),box=[x,y,x+width,y+height]))
    return results


def visible(lines,width,height):
    seen=set()
    for row in lines:
        if not isinstance(row,dict) or not isinstance(row.get('text'),str):
            continue
        box=row.get('box',[])
        if not isinstance(box,(list,tuple)) or len(box)!=4 or not all(type(v) in (int,float) for v in box):
            continue
        x,y,r,b=box
        text=row['text'].strip()
        if not text or not (0<=x<r<=width and 0<=y<b<=height):
            continue
        key=(text,*map(round,box))
        if key not in seen:
            seen.add(key)
            yield row


def handle(data):
    op=data.get('op')
    lang=data.get('language','en')
    if op not in ('detect','ocr') or lang not in ('en','zh') or data.get('confirmed') is not True:
        raise ValueError('请先确认本机视觉分析。')
    payload=data.get('image')
    if not isinstance(payload,str) or len(payload)>7000000:
        raise ValueError('图像过大。')
    raw=base64.b64decode(payload,validate=True)
    if not raw.startswith((b'\xff\xd8\xff',b'\x89PNG\r\n\x1a\n')):
        raise ValueError('请使用 JPEG 或 PNG 图片。')
    if not _lock.acquire(timeout=2):
        raise ValueError('正在处理其他画面，请稍后再试。')
    try:
        try:
            import cv2 as cv
            import numpy as np
            from PIL import Image
            import io
        except ImportError as exc:
            raise ValueError('请先安装 OpenCV、NumPy 和 Pillow。') from exc
        try:
            with Image.open(io.BytesIO(raw),formats=['PNG','JPEG']) as src:
                if max(src.size)>4096 or src.width*src.height>9000000:
                    raise ValueError('图像尺寸过大，请缩小后重试。')
            frame=cv.imdecode(np.frombuffer(raw,np.uint8),cv.IMREAD_COLOR|cv.IMREAD_IGNORE_ORIENTATION)
            if frame is None:
                raise ValueError('无法读取图像。')
            height,width=frame.shape[:2]
            if op=='detect':
                return dict(width=width,height=height,objects=detect(frame,cv,np))
            gray=cv.cvtColor(frame,cv.COLOR_BGR2GRAY)
            if gray.mean()<112:
                gray=cv.bitwise_not(gray)
            encoded=cv.imencode('.png',gray)[1].tobytes()
            result=ocr(encoded,lang)
            result['lines']=list(visible(result['lines'],width,height))
            return dict(width=width,height=height,**result)
        except (cv.error,OSError,Image.DecompressionBombError) as exc:
            raise ValueError('图像处理失败，请检查图片或模型。') from exc
    finally:
        _lock.release()
