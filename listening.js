import {speechInput,speechProfiles} from './assistants.js';

// Final results are the sole path to the command parser. An interim result can
// request finalization, but it never supplies the command or authorizes a wake.
export function listen({$,hud,prefs,ready,result,fail,status,idle,heard,measure}){
  const SR=window.SpeechRecognition||window.webkitSpeechRecognition;
  const profile=speechProfiles[prefs.sensitivity]||speechProfiles.sensitive;
  let closed=false,track,r,restart,watchdog,finish,report,failures=0,disableTrack=false;
  let lastLoud=0,lastText=0,hearing=false,noise=.002,lastChange=Date.now(),stopping=false,interim='';
  let sawAudio=false,started=0,speechAt=0,accepted=false;
  const say=text=>{if(!closed)status(text)};
  function abort(){
    closed=true;clearTimeout(restart);clearTimeout(watchdog);clearInterval(report);clearTimeout(finish);
    try{r?.abort()}catch{}
    hud.endWave();
  }
  function level(rms){
    if(closed)return;
    $('micLevel').value=Math.min(1,Math.sqrt(rms*5));
    measure.level(rms);
    const now=Date.now();
    if(rms>Math.max(.007,noise*2.5)){
      lastLoud=now;sawAudio=true;
    }else noise=Math.max(.0005,Math.min(.035,noise*.95+rms*.05));
  }
  function clearTimers(){
    clearTimeout(watchdog);clearTimeout(finish);
  }
  function start(){
    if(closed)return;
    const engine=r=new SR();
    engine.lang=prefs.lang;engine.continuous=true;engine.interimResults=true;engine.maxAlternatives=3;
    hearing=false;interim='';stopping=false;started=Date.now();speechAt=0;accepted=false;
    const valid=()=>!closed&&engine===r;
    function flush(){
      if(!valid()||stopping||!interim||!lastLoud||lastLoud<speechAt-350)return;
      const delay=Math.max(lastLoud+profile.gap,lastText+280)-Date.now();
      if(delay>0){finish=setTimeout(flush,delay);return}
      if(/(?:然后|还有|接着|以及|and|then|because|dan)[，。,. ]*$/i.test(interim)&&Date.now()-lastText<1350){
        finish=setTimeout(flush,400);return;
      }
      stopping=true;
      try{engine.stop()}catch{}
      watchdog=setTimeout(()=>{if(valid())engine.abort()},1800);
    }
    engine.onstart=()=>{
      if(!valid())return;
      ready();say(idle());lastChange=Date.now();
    };
    engine.onspeechstart=()=>{
      if(!valid())return;
      heard();hearing=true;speechAt=Date.now();say('听到声音，正在识别…');
    };
    engine.onnomatch=()=>{if(valid()){say('听到声音，没听清内容，请再说一次。');lastChange=Date.now()}};
    let lastFinal='',lastIndex=-1;
    engine.onresult=e=>{
      if(!valid())return;
      for(let i=e.resultIndex;i<e.results.length;i++){
        const row=e.results[i],text=row[0].transcript.trim();
        if(!text)continue;
        if(row.isFinal){
          if(i===lastIndex&&text===lastFinal)continue;
          lastFinal=text;lastIndex=i;
          if(row[0].confidence>0&&row[0].confidence<.45){say('没听清，请再说一次。');continue}
          measure.ended=lastLoud&&Date.now()-lastLoud<8000?lastLoud:null;
          if(measure.ended)measure.sample('定稿',Date.now()-measure.ended);
        }
        heard();
        lastChange=lastText=Date.now();failures=0;
        clearTimeout(finish);
        if(!row.isFinal){
          interim=text;hearing=true;
          if(!speechAt)speechAt=lastText;
          say('识别中 · '+text);
          finish=setTimeout(flush,profile.gap);
          continue;
        }
        if(speechAt)measure.asr=Date.now()-speechAt;
        interim='';hearing=false;accepted=true;speechAt=0;
        let input=speechInput(text,prefs.assistant);
        // Alternatives may recover an isolated name, never a different action.
        if(!input.woke&&/^[a-zA-Z\u3400-\u9fff\s，。,!?！？.]{1,14}$/.test(text)&&
           /^(?:(?:hey|hi|嘿|你好)[,，\s]*)?(?:ja[rw]|贾|加维|嘉维|弗莱|fr[iy])/i.test(text)){
          for(let j=1;j<row.length;j++){
            const alt=speechInput(row[j].transcript,prefs.assistant);
            if(alt.woke&&!alt.q){input=alt;break}
          }
        }
        result(text,input);
        if(!valid())break;
      }
    };
    engine.onerror=e=>{
      if(!valid()||['aborted','no-speech'].includes(e.error))return;
      if(e.error==='network'&&++failures<=2){say('识别连接中断，正在重连…');return}
      const tip={'not-allowed':'请在浏览器地址栏允许使用麦克风。','audio-capture':'请检查麦克风连接和 Windows 默认输入设备。',
        'network':'浏览器语音服务连接失败，请检查网络或改用后台离线对话。','language-not-supported':'请在设置里更换语音识别语言。'};
      fail(tip[e.error]||'语音识别不可用（'+e.error+'），请检查浏览器权限。');
    };
    engine.onend=()=>{
      if(!valid())return;
      clearTimers();r=null;
      if(!accepted&&Date.now()-started<300&&++failures>3)return fail('识别器反复中断，请检查输入设备或重启浏览器。');
      if(interim)say('未收到最终识别结果，请再说一次。');
      restart=setTimeout(start,failures?Math.min(2000,failures*550):120);
    };
    try{
      if(track&&!disableTrack)engine.start(track);
      else engine.start();
    }catch{
      if(track&&!disableTrack){disableTrack=true;r=null;restart=setTimeout(start,100)}
      else fail('无法启动语音识别，请检查浏览器权限。');
    }
  }
  async function init(){
    say('正在连接麦克风…');
    try{
      const audio=await hud.wave(profile.gain,level,prefs.inputDevice);
      if(closed)return;
      track=audio?.track;
      if(audio?.source){
        audio.source.onended=()=>{if(!closed)fail('麦克风已断开，请检查 Windows 输入设备。')};
        $('micLevel').title=audio.source.label;
      }
    }catch(e){
      if(closed)return;
      if(e.name==='NotAllowedError')return fail('未授权麦克风，请检查浏览器权限。');
      if(prefs.inputDevice)return fail('找不到所选麦克风，请在设置里重新选择。');
    }
    if(closed)return;
    report=setInterval(()=>{
      const now=Date.now();
      if(hearing&&now-Math.max(speechAt,lastText)<3000)return;
      if(now-lastChange<2300)return;
      if(track&&!sawAudio&&now-lastChange>5000)say('输入信号过低 · 请检查麦克风、静音键或 Windows 输入设备');
      else if(lastLoud&&now-lastLoud<700&&!hearing)say('有输入 · 等待识别');
      else say(idle());
    },350);
    start();
  }
  return {abort,init};
}
