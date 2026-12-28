"""Shared decoder for web PCM and the native duplex worker."""
import os
from pathlib import Path

os.environ['HF_HUB_OFFLINE']='1'
os.environ['HF_HUB_DISABLE_TELEMETRY']='1'
import numpy as np


def load():
    from faster_whisper import WhisperModel
    folder=Path(__file__).resolve().parent/'.local-ai/voice-models/whisper'
    return WhisperModel(str(folder),device='cpu',cpu_threads=3,compute_type='int8',local_files_only=True)


def lift(block):
    peak=int(np.max(np.abs(block.astype(np.int32))))
    if peak<40 or peak>=9000:
        return block
    return (block.astype(np.float32)*min(2.2,9000/peak)).astype(np.int16)


def transcribe(model,audio,partial=False,language=None):
    segments,_=model.transcribe(audio,beam_size=1 if partial else 2,multilingual=not language,language=language,
        hotwords=None if partial else 'UTAR, WBLE, Kampar, assignment, VS Code',
        condition_on_previous_text=False,vad_filter=not partial,vad_parameters={'min_silence_duration_ms':550})
    return ''.join(s.text for s in segments if s.no_speech_prob<.65).strip()


def spoken_text(text):
    import re
    if re.search(r'密码|验证码|密钥|令牌|口令|password|passcode|api[_ -]?key|bearer\s|token\s*[:=]|sk-[a-z0-9]{12}',text,re.I):
        return ''
    return re.sub(r'\x60{3}[\s\S]*?(?:\x60{3}|$)|\x60[^\x60]*\x60|https?://\S+','',text)
