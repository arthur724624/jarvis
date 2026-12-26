"""Optional local speech process. Raw audio stays in RAM in this process."""
import json
import os
from pathlib import Path
import queue
import re
import sys
import threading
import time

ROOT=Path(__file__).resolve().parent/'.local-ai/voice-models'
os.environ['HF_HUB_OFFLINE']='1'
os.environ['HF_HUB_DISABLE_TELEMETRY']='1'
import numpy as np
import sounddevice as sd
import win32com.client
from faster_whisper import WhisperModel
from faster_whisper.vad import get_vad_model
from openwakeword.model import Model

WAKE_SCORE=.50


def lift(block):
    """Boost quiet 16-bit speech without amplifying digital silence or clipping."""
    peak=int(np.max(np.abs(block.astype(np.int32))))
    if peak<40 or peak>=9000:
        return block
    return (block.astype(np.float32)*min(2.2,9000/peak)).astype(np.int16)


def models():
    wake=Model(wakeword_models=[str(ROOT/'hey_jarvis_v0.1.onnx')],inference_framework='onnx',
               embedding_model_path=str(ROOT/'embedding_model.onnx'),melspec_model_path=str(ROOT/'melspectrogram.onnx'))
    stt=WhisperModel(str(ROOT/'whisper'),device='cpu',cpu_threads=3,compute_type='int8',local_files_only=True)
    return wake,stt,get_vad_model(),win32com.client.Dispatch('SAPI.SpVoice')


def emit(**fields):
    print(json.dumps(fields,ensure_ascii=True),flush=True)


def say(speaker,text):
    # Async, purge pending audio and force plain text, including for model responses.
    language='804' if re.search('[\u3400-\u9fff]',text) else '409'
    voices=speaker.GetVoices('Language='+language)
    if voices.Count:
        speaker.Voice=voices.Item(0)
    speaker.Speak(text[:360],19)


def run(check):
    wake,stt,vad,speaker=models()
    advanced=(ROOT/'campplus.onnx').exists()
    if advanced:
        import duplex
        if not check:
            return duplex.run(wake,stt,vad,emit,lift,WAKE_SCORE)
        ref=duplex.synth(speaker,'This is a local voice and audio check.')
        vector=duplex.Identity(False).vector(ref.astype(np.float32)/32768)
        assert len(vector)>0 and np.isfinite(vector).all()
        echo=duplex.Echo()
        x=np.zeros(160,dtype=np.int16)
        assert len(echo.clean(x,x))==160
    if check:
        empty=np.zeros(1280,dtype=np.int16)
        for _ in range(8):
            wake.predict(empty)
        assert max(vad(np.zeros(8192,dtype=np.float32)))<.6
        segments,_=stt.transcribe(np.zeros(16000,dtype=np.float32),language='en',beam_size=1)
        list(segments)
        emit(ready=True,voices=speaker.GetVoices().Count,duplex=advanced)
        return
    replies=queue.Queue()
    def receiver():
        for line in sys.stdin:
            replies.put(json.loads(line))
        os._exit(0)  # No listener if the owning local service exits.
    threading.Thread(target=receiver,daemon=True).start()
    blocks=queue.Queue(maxsize=30)
    def receive(audio,*_):
        try:
            blocks.put_nowait(audio[:,0].copy())
        except queue.Full:
            pass
    serial=0
    state='wake'
    voiced=False
    chunks=[]
    deadline=time.monotonic()
    last=0
    with sd.InputStream(samplerate=16000,channels=1,dtype='int16',blocksize=1280,callback=receive):
        emit(ready=True)
        while True:
            block=lift(blocks.get(timeout=6))
            now=time.monotonic()
            detected=max(wake.predict(block).values())>=WAKE_SCORE
            if detected and now-last>1.8:
                serial+=1
                last=now
                emit(cancel=True,serial=serial)
                say(speaker,'我在。')
                state='speaking'
                wake.reset()
                continue
            if state=='wake':
                continue
            if state=='waiting':
                if now>deadline:
                    state='wake'
                elif not replies.empty():
                    reply=replies.get_nowait()
                    if reply.get('serial')==serial:
                        say(speaker,reply['text'])
                        state='ending' if reply.get('end') else 'speaking'
                continue
            if state in ('speaking','ending'):
                if speaker.WaitUntilDone(0):
                    state='wake' if state=='ending' else 'listen'
                    chunks=[];voiced=False
                    deadline=now+10
                    begin=now+.3
                continue
            if now<begin:
                continue
            chunks.append(block)
            if len(chunks)%2:
                continue
            sample=np.concatenate(chunks[-6:]).astype(np.float32)/32768
            if max(vad(sample)[-5:])>.46:
                voiced=True
                deadline=now+.48
            if not voiced:
                if now>=deadline:
                    state='wake'
                chunks=chunks[-6:]
                continue
            if now<deadline and len(chunks)<188:
                continue
            audio=np.concatenate(chunks).astype(np.float32)/32768
            segments,_=stt.transcribe(audio,beam_size=2,condition_on_previous_text=False,
                                      vad_filter=True,vad_parameters={'min_silence_duration_ms':550})
            transcript=''.join(s.text for s in segments if s.no_speech_prob<.65).strip()
            chunks=[]
            while not blocks.empty():
                blocks.get_nowait()
            if not transcript:
                state='wake'
                continue
            emit(text=transcript[:500],serial=serial)
            state='waiting'
            deadline=time.monotonic()+110


if __name__=='__main__':
    run('--check' in sys.argv)
