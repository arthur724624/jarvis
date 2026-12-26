/** End-to-end local decoder check. No real audio device, actions, or personal data. */
import {chromium} from './project/node_modules/playwright-core/index.mjs';
import {execFileSync} from 'node:child_process';
import {fileURLToPath} from 'node:url';
import assert from 'node:assert/strict';
const root=fileURLToPath(new URL('../',import.meta.url));
const phrases=JSON.parse(execFileSync(root+'.local-ai/voice/Scripts/python.exe',['-B','-c',
  "import duplex,win32com.client,base64,json; s=win32com.client.Dispatch('SAPI.SpVoice'); items=[('Hey Friday.','friday'),('Hey Jarvis.','jarvis')]; items+=([('弗莱迪，电脑状态。','friday'),('贾维斯，现在几点？','jarvis')] if s.GetVoices('Language=804').Count else []); print(json.dumps([base64.b64encode(duplex.synth(s,text,role)).decode() for text,role in items]))"
],{cwd:root,encoding:'utf8'}));
const base='http://127.0.0.1:8765';
const browser=await chromium.launch({channel:'chrome',headless:true});
try{
  const p=await browser.newPage({serviceWorkers:'block'});
  p.setDefaultTimeout(19000);
  p.on('dialog',d=>d.accept());
  p.on('pageerror',e=>console.log(e.message));
  await p.route('**/*',route=>{
    const r=route.request(),url=new URL(r.url());
    if(url.origin!==base)return route.abort();
    if(r.method()==='GET'||url.pathname==='/speech')return route.continue();
    const dummy={'/state':{entries:[],devices:[],metrics:{},ai:false,local:'ready'},
      '/insight':{context:{},schedule:[]},'/agents':{active:0,jobs:[]}};
    return route.fulfill({json:dummy[url.pathname]||{}});
  });
  await p.addInitScript(()=>{
    localStorage.setItem('jarvis.preferences',JSON.stringify({sound:false,voiceEngine:'offline',offlineLang:'auto'}));
    navigator.mediaDevices.getUserMedia=async()=>{
      const ctx=new AudioContext(),dest=ctx.createMediaStreamDestination();
      await ctx.resume();
      window.sendClip=clip=>{
        const bytes=Uint8Array.from(atob(clip),c=>c.charCodeAt(0)),pcm=new Int16Array(bytes.buffer);
        const buffer=ctx.createBuffer(1,pcm.length,16000);
        buffer.copyToChannel(Float32Array.from(pcm,n=>n/32768*.32),0);
        const source=ctx.createBufferSource();source.buffer=buffer;source.connect(dest);source.start();
      };
      return dest.stream;
    };
  });
  await p.goto(base);
  const prepared=p.waitForResponse(r=>r.url()===base+'/speech');
  await p.click('#mic');
  console.log('Prepare',await (await prepared).json());
  let passed=0;
  for(const [i,clip] of phrases.entries()){
    const role=i%2?'jarvis':'friday';
    const result=p.waitForResponse(r=>r.url()===base+'/speech');
    await p.evaluate(clip=>sendClip(clip),clip);
    const r=await (await result).json();
    console.log(role,r);
    const parsed=await p.evaluate(async ({text,role})=>(await import('/assistants.js')).speechInput(text,role),{text:r.text,role});
    const question=['','','电脑状态','现在几点'][i];
    await p.waitForTimeout(350);
    if(parsed.woke&&parsed.q===question&&await p.getAttribute('html','data-assistant')===role)passed++;
    else console.log('Unexpected wake or role',parsed);
  }
  await p.click('#mic');
  assert.equal(passed,phrases.length);
  console.log('PASS · synthetic SAPI → Web Audio → worklet → local Whisper → role selection');
}finally{await browser.close()}
