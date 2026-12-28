import {speechInput,speechProfiles} from './assistants.js';

export function segmenter(mode,emit,begin,tooLong){
  const pause=mode==='sensitive'?12:mode==='normal'?16:19;
  const factor=mode==='noisy'?3.2:2.2;
  const floor=mode==='sensitive'?.003:mode==='normal'?.007:.014;
  let noise=.001,quiet=0,count=0,tail=[],frames=[],discard=false;
  return block=>{
    let power=0;
    for(const v of block)power+=v*v;
    const rms=Math.sqrt(power/block.length)/32768;
    const voiced=rms>Math.max(floor,noise*factor);
    if(!voiced)noise=.96*noise+.04*Math.min(rms,.03);
    quiet=voiced?0:quiet+1;
    if(discard){if(quiet>=pause)discard=false;return}
    if(!frames.length){
      tail.push(block);if(tail.length>9)tail.shift();
      count=voiced?count+1:0;
      if(count<2)return;
      frames=tail;tail=[];begin();
    }else{
      frames.push(block);
      if(voiced)count++;
    }
    if(frames.length>=499){
      frames=[];count=0;discard=true;tooLong();return;
    }
    if(quiet>=pause){
      if(count>=4){
        const audio=new Int16Array(frames.length*640);
        frames.forEach((f,i)=>audio.set(f,i*640));
        emit(audio,quiet*40);
      }
      frames=[];count=0;
    }
  };
}

export function offline({$,api,hud,prefs,ready,result,fail,status,idle,heard,measure}){
  const controller=new AbortController(),signal=controller.signal;
  let feed,tap,busy=0,loading,sequence=0,delivered=0;
  function abort(){
    controller.abort();tap?.disconnect();tap?.port.close();hud.endWave();
  }
  async function decode(samples,pause){
    if(signal.aborted)return;
    if(busy>=2){status('转写繁忙，请稍后再说。');return}
    busy++;
    const serial=++sequence,ended=Date.now()-pause;
    try{
      status('本机转写中…');
      const bytes=new Uint8Array(samples.buffer);
      let raw='';
      for(let i=0;i<bytes.length;i+=8192)raw+=String.fromCharCode(...bytes.subarray(i,i+8192));
      await loading;
      if(signal.aborted)return;
      const started=performance.now();
      const {text}=await api('speech',{op:'decode',pcm:btoa(raw),lang:prefs.offlineLang||'auto'},AbortSignal.any([signal,AbortSignal.timeout(20000)]));
      if(signal.aborted)return;
      if(serial!==sequence||serial<=delivered)return;
      delivered=serial;
      measure.stt=Math.round(performance.now()-started);measure.pause=pause;
      if(!text)return status('没有听清，请再说一次。');
      measure.ended=ended;measure.sample('定稿',Date.now()-ended);
      result(text,speechInput(text,prefs.assistant));
    }catch(e){if(!signal.aborted)fail(e.message)}
    finally{busy--}
  }
  async function init(){
    status('准备本机 Whisper…');
    try{
      const profile=speechProfiles[prefs.sensitivity]||speechProfiles.sensitive;
      const audio=await hud.wave(profile.gain,rms=>{
        $('micLevel').value=Math.min(1,Math.sqrt(rms*5));measure.level(rms);
      },prefs.inputDevice);
      if(signal.aborted)return;
      if(!audio?.context.audioWorklet)throw Error('当前浏览器不支持本机音频处理。');
      audio.source.onended=()=>{if(!signal.aborted)fail('麦克风断开，请在设置中重新选择。')};
      $('micLevel').title=audio.source.label;
      await audio.context.audioWorklet.addModule('/capture.js');
      if(signal.aborted)return;
      tap=new AudioWorkletNode(audio.context,'mono-speech');
      feed=segmenter(prefs.sensitivity||'sensitive',decode,()=>{sequence++;heard();status('正在听 · 本机')},
        ()=>status('单句超过 19 秒，已丢弃，请分段说。'));
      tap.port.onmessage=e=>{if(!signal.aborted)feed(e.data)};
      loading=api('speech',{op:'warm'},signal);
      audio.analyzer.connect(tap).connect(audio.context.destination);
      ready();status('本机准备中 · 已能收音');
      const model=await loading;
      if(signal.aborted)return;
      measure.load=model.ms;
      if(!busy)status(idle());
    }catch(e){if(!signal.aborted)fail(e.name==='NotAllowedError'?'未授权麦克风。':e.message)}
  }
  function finish(){
    if(!feed||signal.aborted)return false;
    tap.port.onmessage=null;
    tap.disconnect();hud.endWave();
    for(let i=0;i<20;i++)feed(new Int16Array(640));
    return busy>0;
  }
  return {init,abort,finish};
}
