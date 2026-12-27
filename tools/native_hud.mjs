// Playwright forces focus in the page session, which keeps document.hidden false on
// Windows. Only for the explicit native window test, use Chrome's child pipe. No TCP
// debug listener, persistent browser profile, or attachment to a user's existing tab.
import {spawn} from 'node:child_process';
import {mkdtempSync,existsSync} from 'node:fs';
import {join} from 'node:path';
import {setTimeout as wait} from 'node:timers/promises';

export async function nativeWindow(headed){
  const exe=[process.env.ProgramFiles,process.env['ProgramFiles(x86)']].filter(Boolean)
    .map(d=>join(d,'Google','Chrome','Application','chrome.exe')).find(existsSync);
  if(!exe)throw Error('BLOCKED system Chrome not installed');
  // check_flight.py owns this disposable cwd.
  const profile=mkdtempSync(join(process.cwd(),'profile-'));
  const child=spawn(exe,[...(headed?[]:['--headless=new']),'--user-data-dir='+profile,'--no-first-run','--no-default-browser-check',
    '--disable-background-networking','--disable-sync','--disable-extensions','--remote-debugging-pipe',
    '--window-size=1366,768','about:blank'],{stdio:['ignore','ignore','ignore','pipe','pipe']});
  let seq=0,buffer='',ended=false;
  const pending=new Map();
  function closed(){
    ended=true;
    for(const request of pending.values()){clearTimeout(request.timer);request.reject(Error('Chrome pipe closed'))}
    pending.clear();
  }
  child.on('exit',(code,signal)=>{if(code||signal)console.error('Chrome exit',code,signal);closed()});child.on('error',closed);
  child.stdio[3].on('error',closed);child.stdio[4].on('error',closed);
  child.stdio[4].setEncoding('utf8').on('data',data=>{
    buffer+=data;
    let i;
    while((i=buffer.indexOf('\0'))>=0){
      const part=buffer.slice(0,i);buffer=buffer.slice(i+1);
      if(!part)continue;
      const {id,error,result}=JSON.parse(part);
      const entry=pending.get(id);
      if(!entry)continue;
      if(error)entry.reject(Error(error.message));else entry.resolve(result);
    }
  });
  function send(method,params={},sessionId){
    if(ended)return Promise.reject(Error('Chrome exited'));
    const id=++seq;
    return new Promise((resolve,reject)=>{
      const timer=setTimeout(()=>reject(Error('Chrome timed out '+method)),10000);
      pending.set(id,{resolve,reject,timer});
      child.stdio[3].write(JSON.stringify({id,method,params,sessionId})+'\0');
    }).finally(()=>{clearTimeout(pending.get(id)?.timer);pending.delete(id)});
  }
  async function close(){
    if(!ended)await send('Browser.close').catch(()=>{});
    for(let i=0;i<50&&child.exitCode===null;i++)await wait(100);
    if(child.exitCode===null)child.kill();
  }
  try{
    const {targetInfos}=await send('Target.getTargets');
    const {targetId}=targetInfos.find(t=>t.type==='page'&&t.url==='about:blank')
      ||await send('Target.createTarget',{url:'about:blank'});
    const {sessionId}=await send('Target.attachToTarget',{targetId,flatten:true});
    const cdp={send:(name,params)=>send(name,params,sessionId)};
    await cdp.send('Network.enable');
    await cdp.send('Network.setBlockedURLs',{urls:['https://*','wss://*']});
    await cdp.send('Emulation.setDeviceMetricsOverride',{width:1366,height:768,deviceScaleFactor:1,mobile:false});
    async function evaluate(fn){
      const {result,exceptionDetails}=await cdp.send('Runtime.evaluate',{expression:'('+fn.toString()+')()',returnByValue:true});
      if(exceptionDetails)throw Error(exceptionDetails.text);
      return result.value;
    }
    const page={evaluate,waitForTimeout:wait,
      addInitScript:fn=>cdp.send('Page.addScriptToEvaluateOnNewDocument',{source:'('+fn.toString()+')()'}),
      async navigate(url){
        if(!/^http:\/\/127\.0\.0\.1:\d+\/#command$/.test(url))throw Error('Loopback only');
        await cdp.send('Page.enable');
        await cdp.send('Page.navigate',{url});
        for(let i=0;i<80;i++){
          await wait(150);
          if(await evaluate(()=>document.querySelector('#displayMode')?.value==='command'&&
            !!document.querySelector('#displayMode').onchange&&!!document.querySelector('#core').dataset.renderer))return;
        }
        throw Error('Native HUD startup timeout');
      }};
    return {page,cdp,system:{send},close};
  }catch(error){await close();throw error}
}
