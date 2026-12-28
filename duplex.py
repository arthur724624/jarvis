"""Local 16 kHz, 10 ms render/capture frames. Never connect to a room."""
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import json
import queue
import re
import sys
import threading
import time

import numpy as np
import sounddevice as sd
import win32com.client
import pythoncom
from livekit import rtc
from local_speech import transcribe

ROOT=Path(__file__).resolve().parent/'.local-ai'
PROFILE=ROOT/'voiceprint.dpapi'
N=160


class Echo:
    def __init__(self,delay=80):
        self.apm=rtc.AudioProcessingModule(echo_cancellation=True,noise_suppression=True,high_pass_filter=True)
        self.delay=delay

    def clean(self,mic,render):
        self.apm.process_reverse_stream(rtc.AudioFrame(bytearray(render.tobytes()),16000,1,N))
        self.apm.set_stream_delay_ms(self.delay)
        frame=rtc.AudioFrame(bytearray(mic.tobytes()),16000,1,N)
        self.apm.process_stream(frame)
        return np.frombuffer(frame.data,dtype=np.int16).copy()


def synth(speaker,text,role='jarvis'):
    stream=win32com.client.Dispatch('SAPI.SpMemoryStream')
    fmt=win32com.client.Dispatch('SAPI.SpAudioFormat')
    fmt.Type=18
    stream.Format=fmt
    voices=speaker.GetVoices('Language='+('804' if re.search('[\u3400-\u9fff]',text) else '409'))
    if voices.Count:
        gender='female' if role=='friday' else 'male'
        speaker.Voice=next((voices.Item(i) for i in range(voices.Count)
                           if voices.Item(i).GetAttribute('Gender').lower()==gender),voices.Item(0))
    speaker.AllowAudioOutputFormatChangesOnNextSet=False
    speaker.AudioOutputStream=stream
    speaker.Speak(text,16)
    return np.frombuffer(bytes(stream.GetData()),dtype=np.int16)


class Identity:
    def __init__(self,load=True):
        import sherpa_onnx
        config=sherpa_onnx.SpeakerEmbeddingExtractorConfig(model=str(ROOT/'voice-models/campplus.onnx'),num_threads=2)
        self.engine=sherpa_onnx.SpeakerEmbeddingExtractor(config)
        self.ref=None
        if load and PROFILE.is_file():
            import win32crypt
            raw=win32crypt.CryptUnprotectData(PROFILE.read_bytes(),None,None,None,1)[1]
            self.ref=np.frombuffer(raw,dtype=np.float32)
            if len(self.ref)!=self.engine.dim or not np.isfinite(self.ref).all():
                raise ValueError('Invalid profile')

    def vector(self,audio):
        stream=self.engine.create_stream()
        stream.accept_waveform(16000,audio)
        stream.input_finished()
        if not self.engine.is_ready(stream):
            raise ValueError('请重新说一段更长的话。')
        value=np.asarray(self.engine.compute(stream),dtype=np.float32)
        return value/max(np.linalg.norm(value),1e-9)

    def match(self,audio):
        return self.ref is None or (len(audio)>=12800 and float(self.vector(audio)@self.ref)>=.46)


def profile():
    import win32crypt
    if '--forget' in sys.argv:
        PROFILE.unlink(missing_ok=True)
        print('已移除本机声纹。')
        return
    from faster_whisper.vad import get_vad_model
    print('仅登记你本人的声音。每次录 5 秒，共 3 次。原始录音留在内存，仅加密保存特征。')
    if input('输入 YES 开始并替换旧登记 > ').strip()!='YES':
        return
    model=Identity(False)
    vad=get_vad_model()
    samples=[]
    for i in range(3):
        input('按 Enter 后自然说话 5 秒，第 '+str(i+1)+' 次 > ')
        x=sd.rec(80000,samplerate=16000,channels=1,dtype='float32',blocking=True).flatten()
        if (vad(x[:79872])>.55).sum()<48:
            raise ValueError('有效语音太短，请在安静环境重新登记。')
        samples.append(model.vector(x))
    if min(a@b for a in samples for b in samples)<.4:
        raise ValueError('三次声音差异较大，未保存。')
    ref=np.mean(samples,axis=0)
    raw=(ref/np.linalg.norm(ref)).astype(np.float32).tobytes()
    tmp=PROFILE.with_suffix('.new')
    tmp.write_bytes(win32crypt.CryptProtectData(raw,'JARVIS',None,None,None,1))
    tmp.replace(PROFILE)
    print('已登记。请重启后台语音。声纹仅辅助过滤，不能证明身份。')


class Player:
    role='jarvis'
    def __init__(self):
        self.events=queue.Queue()
        self.samples=deque()
        self.generation=0
        self.lock=threading.Lock()
        self.pending=0
        self.failed=False
        threading.Thread(target=self.render,daemon=True).start()

    def clear(self):
        with self.lock:
            self.generation+=1
            self.pending=0
            self.samples.clear()
            while True:
                try:
                    self.events.get_nowait()
                except queue.Empty:
                    break

    def speak(self,text):
        with self.lock:
            from local_speech import spoken_text
            text=spoken_text(text)
            for phrase in re.findall(r'[^。！？!?；\n]{1,72}[。！？!?；\n]?',text):
                self.pending+=1
                self.events.put((self.generation,phrase,self.role))

    def render(self):
        pythoncom.CoInitialize()
        try:
            speaker=win32com.client.Dispatch('SAPI.SpVoice')
            while True:
                token,text,role=self.events.get()
                if token!=self.generation:
                    continue
                data=synth(speaker,text,role)
                chunks=[data[i:i+N] for i in range(0,len(data),N)]
                with self.lock:
                    if token==self.generation:
                        self.samples.extend(chunks)
                        self.pending-=1
        except Exception:
            self.failed=True
        finally:
            pythoncom.CoUninitialize()

    def play(self,out):
        out.fill(0)
        with self.lock:
            if self.samples:
                part=self.samples.popleft()
                out[:len(part),0]=part

    def busy(self):
        return self.pending or self.samples


def window(text):
    if re.search(r'确认|confirm',text,re.I):
        return 16
    return 20 if re.search(r'[?？]|请问|要不要|可以吗',text) else 12


def friday_call(text):
    return bool(re.fullmatch(r'\s*(?:hey[,\s]+friday|(?:嘿[，,\s]*)?[弗芙]莱[迪蒂])[，。!！?？,.\s]*',text,re.I))


def audio_route():
    # Only compare device IDs in memory. Never log or retain device labels.
    return tuple(sd.default.device)


class RoomGate:
    """Estimate room level from idle 80 ms blocks. Retain no audio."""
    def __init__(self):
        self.levels=deque(maxlen=48)
        self.floor=None
        self.reset()

    def reset(self):
        self.strong=self.voiced=0

    @staticmethod
    def energy(block):
        x=block.astype(np.float32)
        return float(np.sqrt(np.mean(x*x)))

    def observe(self,block):
        self.levels.append(self.energy(block))
        if len(self.levels)>=12:
            self.floor=max(8,sorted(self.levels)[len(self.levels)//4])

    def speech(self,score,block,playing):
        if playing:
            return score>.66
        clear=self.floor is not None and self.energy(block)>2.6*self.floor
        return score>(.39 if clear else .48)

    def interrupt(self,score,block):
        level=self.energy(block)
        audible=self.floor is None or level>min(300,1.2*self.floor)
        self.voiced=self.voiced+1 if audible and score>.66 else 0
        strong=self.floor is not None and level>2.6*self.floor and score>.9
        self.strong=self.strong+1 if strong else 0
        return self.voiced>=3 or self.strong>=2


def end_pause(draft):
    if re.search(r'(还有|然后|以及|接着|还有一个|\b(?:and|then|because|dan|kemudian))[,，。.\s]*$',draft,re.I):
        return 1.15
    return .40 if draft.strip().endswith(('。','!','！','?','？')) else .48


def run(wake,stt,vad,emit,lift,wake_score,dual=False):
    identity=Identity() if PROFILE.is_file() else None
    capture=queue.Queue(120)
    frames=queue.Queue(28)
    replies=queue.Queue()
    player=Player()
    echo=Echo()
    gate=RoomGate()

    def receiver():
        import os
        for line in sys.stdin:
            replies.put(json.loads(line))
        os._exit(0)

    def callback(mic,out,frames,timing,status):
        player.play(out)
        try:
            capture.put_nowait((mic[:,0].copy(),out[:,0].copy()))
        except queue.Full:
            pass

    def process():
        while True:
            stream=[echo.clean(*capture.get()) for _ in range(8)]
            if frames.full():
                try:
                    frames.get_nowait()
                except queue.Empty:
                    pass
            frames.put_nowait(np.concatenate(stream))

    threading.Thread(target=receiver,daemon=True).start()
    threading.Thread(target=process,daemon=True).start()
    serial=0
    state='wake'
    tail=deque(maxlen=7)
    chunks=[]
    voiced=0
    last=deadline=ignore=0
    follow=12
    acknowledge=0
    end=False
    spoken=''
    partial=None
    pause=.48
    keyword=None
    probe=deque(maxlen=34)
    gap=0
    with ThreadPoolExecutor(max_workers=1) as decoder, sd.Stream(samplerate=16000,channels=1,dtype='int16',blocksize=N,callback=callback) as device:
        echo.delay=max(0,min(500,round(sum(device.latency)*1000)))
        route=audio_route()
        next_check=time.monotonic()+1
        emit(ready=True)
        while True:
            try:
                block=frames.get(timeout=2)
                if time.monotonic()>=next_check:
                    next_check=time.monotonic()+1
                    if not device.active or audio_route()!=route:
                        raise ValueError('Audio device changed')
            except (queue.Empty,ValueError,sd.PortAudioError):
                player.clear()
                emit(cancel=True,serial=-1)
                raise
            if player.failed:
                raise ValueError('TTS failed')
            now=time.monotonic()
            playing=bool(player.busy())
            raw=block
            if not playing:
                block=lift(block)
            threshold=.60 if playing else wake_score
            friday=False
            if keyword and keyword.done():
                friday=state=='wake' and friday_call(keyword.result())
                keyword=None
            if (max(wake.predict(block).values())>=threshold or friday) and now-last>1.8:
                serial+=1
                player.role='friday' if friday else 'jarvis'
                emit(cancel=True,serial=serial,role=player.role)
                probe.clear();gap=0;keyword=None
                last=now
                wake.reset()
                player.clear()
                # Listen immediately. Only speak the acknowledgement if the user paused.
                spoken=''
                acknowledge=now+.48
                state='listen'
                end=False
                follow=12;deadline=now+follow
                chunks=[];tail.clear();voiced=0;ignore=0;partial=None
                gate.reset()
                continue
            if state=='wake':
                if not playing:
                    gate.observe(raw)
                # Optional local phrase spotter. Never treat a wake transcript as a command.
                if dual and keyword is None:
                    probe.append(block)
                    if len(probe)>=4:
                        recent=np.concatenate(list(probe)[-4:]).astype(np.float32)/32768
                        if max(vad(recent)[-3:])>.55:
                            gap=1
                        elif gap:
                            gap+=1
                        if gap>=5:
                            clip=np.concatenate(probe).astype(np.float32)/32768
                            if not identity or identity.match(clip):
                                keyword=decoder.submit(transcribe,stt,clip)
                            probe.clear();gap=0
                continue
            if state=='waiting':
                if now>deadline:
                    state='wake'
                    player.clear()
                    emit(cancel=True,serial=-1)
                    continue
                if not replies.empty():
                    reply=replies.get_nowait()
                    if reply.get('serial')==serial:
                        spoken+=reply['text']
                        player.speak(reply['text'])
                        if not reply.get('partial'):
                            state='speaking'
                            end=reply.get('end',False)
                            follow=window(spoken)
            if state=='speaking' and not player.busy():
                state='wake' if end else 'listen'
                deadline=now+follow
                ignore=now+.08
                tail.clear();voiced=0
                continue
            if now<ignore:
                continue
            tail.append(block)
            if len(tail)<2:
                continue
            size=min(6,len(tail)//2*2)
            sample=np.concatenate(list(tail)[-size:]).astype(np.float32)/32768
            score=max(vad(sample)[-3:])
            talking=gate.speech(score,raw,playing)
            if not playing and score<.15 and not chunks:
                gate.observe(raw)
            if acknowledge:
                if talking:
                    acknowledge=0
                elif now>=acknowledge:
                    acknowledge=0
                    spoken='FRIDAY 在。' if player.role=='friday' else '我在。'
                    player.speak(spoken)
                    state='speaking'
                    continue
            voiced=voiced+1 if talking else 0
            if state in ('waiting','speaking'):
                if not gate.interrupt(score,raw):
                    continue
                # An interruption revokes the previous pending confirmation.
                if partial:
                    partial.cancel()
                    partial=None
                player.clear()
                gate.reset()
                serial+=1
                emit(cancel=True,serial=serial,interrupt=True)
                state='listen';deadline=now+8
            if not chunks:
                if not voiced:
                    if now>=deadline:
                        state='wake'
                    continue
                chunks=list(tail)
                pause=.48
            else:
                chunks.append(block)
            # Streaming hypotheses may extend the pause but cannot issue actions.
            if partial and partial.done():
                draft=partial.result()
                pause=end_pause(draft)
                partial=None
            if len(chunks)%36==0 and partial is None:
                partial=decoder.submit(transcribe,stt,np.concatenate(chunks).astype(np.float32)/32768,True)
            if talking:
                deadline=now+pause
            if now<deadline and len(chunks)<200:
                continue
            audio=np.concatenate(chunks).astype(np.float32)/32768
            if partial:
                partial.cancel()
                partial=None
            chunks=[];tail.clear();voiced=0
            if identity and not identity.match(audio):
                state='wake'
                continue
            partial=None
            text=decoder.submit(transcribe,stt,audio).result()
            text=re.sub(r'^(?:hey\s+jarvis\b|jarvis\b|贾维斯)[,，。.!！\s]*','',text,flags=re.I).strip()
            while not frames.empty():
                frames.get_nowait()
            normal=lambda s:re.sub(r'[\W_]+','',s.casefold())
            confirm=normal(text) in ('确认执行','确认设置','confirmaction','confirmreminder')
            if not normal(text) or (not confirm and normal(text) in normal(spoken)):
                # A swallowed wake tail must not end the newly opened listening window.
                if time.monotonic()-last<6:
                    state='listen';deadline=time.monotonic()+6
                else:
                    state='wake'
                continue
            spoken=''
            gate.reset()
            emit(text=text[:500],serial=serial)
            state='waiting'
            deadline=time.monotonic()+110


if __name__=='__main__':
    profile()
