import {renderCore} from './core.js';

export function makeHud({$,api,toast,failure,securityDialog,getWeather,city,phase}){
  let audio,stream,processed,frame,waveId=0;
  function endWave(){
    waveId++;cancelAnimationFrame(frame);
    stream?.getTracks().forEach(t=>t.stop());stream=null;
    processed?.getTracks().forEach(t=>t.stop());processed=null;
    audio?.close().catch(()=>{});audio=null;$('scope').hidden=true;
  }
  async function wave(gain=1,level=()=>{},device=''){
    endWave();
    const id=waveId;
    try{
      audio=new AudioContext();
      await audio.resume();
      if(id!==waveId)return;
      const media=await navigator.mediaDevices.getUserMedia({audio:{...(device?{deviceId:{exact:device}}:{}),echoCancellation:true,noiseSuppression:true,autoGainControl:true,channelCount:1}});
      if(id!==waveId){media.getTracks().forEach(t=>t.stop());return}
      stream=media;
      const analyzer=audio.createAnalyser();analyzer.fftSize=1024;
      const boost=audio.createGain(),limiter=audio.createDynamicsCompressor();
      boost.gain.value=gain;
      limiter.threshold.value=-10;limiter.knee.value=6;limiter.ratio.value=12;
      limiter.attack.value=.003;limiter.release.value=.15;
      const output=audio.createMediaStreamDestination();
      processed=output.stream;
      audio.createMediaStreamSource(media).connect(boost).connect(limiter).connect(analyzer).connect(output);
      const signal=new Uint8Array(analyzer.fftSize);
      const samples=new Float32Array(analyzer.fftSize);
      let last=0,painted=0,colorKey;
      const scope=$('scope'),ctx=scope.getContext('2d');
      scope.hidden=false;
      function draw(){
        if(id!==waveId)return;
        const now=performance.now();
        if(now-last>60){
          last=now;analyzer.getFloatTimeDomainData(samples);
          let sum=0;
          for(const v of samples)sum+=v*v;
          level(Math.sqrt(sum/samples.length));
        }
        if(id!==waveId)return;
        if(document.hidden||scope.hidden||now-painted<32){frame=requestAnimationFrame(draw);return}
        painted=now;
        analyzer.getByteTimeDomainData(signal);ctx.clearRect(0,0,172,46);
        const theme=document.documentElement.dataset.assistant;
        if(!colorKey||theme!==colorKey){ctx.fillStyle=getComputedStyle(scope).color;colorKey=theme}
        for(let k=0;k<43;k++){
          let peak=0;
          for(let i=k*23;i<(k+1)*23;i++)peak=Math.max(peak,Math.abs(signal[i]-128));
          const h=Math.min(46,2+peak*1.1);
          ctx.fillRect(k*4,23-h/2,2,h);
        }
        frame=requestAnimationFrame(draw);
      }
      draw();
      return {track:processed.getAudioTracks()[0],source:media.getAudioTracks()[0],context:audio,analyzer};
    }catch(e){if(id===waveId)endWave();throw e}
  }

  let weatherTimer,weatherGeneration=0;
  function showWeather(w){
    weatherGeneration++;
    $('forecast').textContent=w.location+' · '+Math.round(w.now.temp_c)+'°C';
    $('weatherTile').title='体感 '+w.now.feels_like_c+'°C · 湿度 '+w.now.humidity_pct+'% · 点击刷新';
    clearTimeout(weatherTimer);
    weatherTimer=setTimeout(updateWeather,30*60*1000);
  }
  async function updateWeather(){
    if(document.body.classList.contains('sleep'))return;
    const id=++weatherGeneration,requested=city();
    clearTimeout(weatherTimer);
    $('forecast').textContent='查询中…';
    try{
      const w=await getWeather(requested,AbortSignal.timeout(12000));
      if(id!==weatherGeneration)return;
      if(city()!==requested||document.body.classList.contains('sleep')){
        $('forecast').textContent='点击刷新';return;
      }
      if(w.error)throw Error('找不到城市，请检查设置。');
      showWeather(w);
    }catch(e){
      if(id!==weatherGeneration)return;
      $('forecast').textContent='点击重试';$('weatherTile').title='未取得最新天气';
      toast('天气暂不可用，请检查城市或网络。');
    }
  }
  $('weatherTile').onclick=updateWeather;
  $('shieldTile').onclick=()=>securityDialog().catch(failure);
  async function readSecurity(){
    if(document.hidden||document.body.classList.contains('sleep'))return;
    const el=$('shieldState');
    try{
      const s=await api('security',{op:'summary'});
      el.textContent=!s.enabled?'已暂停':s.error?'检查失败':s.busy?'检查中':s.review?s.review+' 项待核对':
        !s.checked?'等待检查':s.unknown?s.unknown+' 项不可读':'未触发告警';
      el.classList.toggle('warn',s.enabled&&!!(s.review||s.error||s.unknown));
    }catch{el.textContent='未连接'}
  }
  readSecurity();setInterval(readSecurity,30000);
  document.addEventListener('visibilitychange',readSecurity);
  let floating;
  if(window.documentPictureInPicture){
    $('floatCore').hidden=false;
    $('floatCore').onclick=async()=>{
      try{
        if(floating&&!floating.closed){floating.close();return}
        const win=floating=await documentPictureInPicture.requestWindow({width:320,height:355});
        const doc=win.document,c=doc.createElement('canvas'),p=doc.createElement('button');
        doc.body.style.cssText='margin:0;background:#06101b;display:grid;grid-template-rows:minmax(0,1fr) 48px;height:100dvh';
        c.style.cssText='width:100%;height:100%;object-fit:contain';
        p.style.cssText='border:none;background:#112534;color:#b6ecff;font-size:15px;cursor:pointer';
        p.onclick=()=>{window.focus();win.close()};
        doc.body.append(c,p);
        const ctx=c.getContext('2d');
        const refresh=win.setInterval(()=>{
          if(document.hidden)renderCore(performance.now());
          const core=$('core');
          if(c.width!==core.width||c.height!==core.height){c.width=core.width;c.height=core.height}
          ctx.clearRect(0,0,c.width,c.height);ctx.drawImage(core,0,0);
          p.textContent=document.documentElement.dataset.assistant.toUpperCase()+' · '+phase()+'  /  返回控制台';
        },220);
        win.addEventListener('pagehide',()=>win.clearInterval(refresh),{once:true});
      }catch{toast('浏览器未允许悬浮窗口。')}
    };
  }
  setInterval(()=>{
    if(document.hidden&&!floating)return;
    const state=phase();
    if($('phase').textContent!==state)$('phase').textContent=state;
    const error=String(state==='操作未完成');
    if($('phase').dataset.error!==error)$('phase').dataset.error=error;
    document.body.classList.toggle('speaking',state.endsWith('回答中'));
    document.body.classList.toggle('listening',['聆听','聆听中','转写'].includes(state));
    if(document.body.classList.contains('sleep'))floating?.close();
  },200);

  const panel=$('camera'),handle=$('gesture');
  let drag;
  function position(x,y){
    panel.style.left=Math.max(0,Math.min(innerWidth-panel.offsetWidth,x))+'px';
    panel.style.top=Math.max(0,Math.min(innerHeight-panel.offsetHeight,y))+'px';
    panel.style.right=panel.style.bottom='auto';
  }
  handle.onpointerdown=e=>{
    drag=[e.clientX-panel.offsetLeft,e.clientY-panel.offsetTop];handle.setPointerCapture(e.pointerId);
  };
  handle.onpointermove=e=>{if(drag)position(e.clientX-drag[0],e.clientY-drag[1])};
  handle.onlostpointercapture=()=>{drag=null};
  new ResizeObserver(()=>{if(!panel.hidden&&panel.style.left)position(panel.offsetLeft,panel.offsetTop)}).observe(panel);
  window.addEventListener('resize',()=>{if(!panel.hidden)position(panel.offsetLeft,panel.offsetTop)});
  return {wave,endWave,showWeather,readSecurity};
}
