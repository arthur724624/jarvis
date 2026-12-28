// Local synthetic scenes only. rAF intervals are separate from actual canvas draws and CDP task time.
import {chromium} from './project/node_modules/playwright-core/index.mjs';
import {writeFileSync} from 'node:fs';
import {join} from 'node:path';
const [url,out]=process.argv.slice(2);
if(!/^http:\/\/127\.0\.0\.1:\d+\/$/.test(url))throw Error('Loopback only');
const background=process.argv.includes('--background');
const headed=background&&process.argv.includes('--headed');
const browser=background?await (await import('./native_hud.mjs')).nativeWindow(headed):
  await chromium.launch({channel:'chrome',headless:true});
try{
 const p=browser.page||await browser.newPage({viewport:{width:1366,height:768}});
 if(!background)await p.route('**/*',r=>r.request().url().startsWith(url)?r.continue():r.abort());
 await p.addInitScript(()=>{
   const orig=CanvasRenderingContext2D.prototype.clearRect;
   CanvasRenderingContext2D.prototype.clearRect=function(...args){
     if(this.canvas.id==='core'&&window.draws)window.draws.push(performance.now());
     return orig.apply(this,args);
   };
   new PerformanceObserver(list=>{if(window.draws)window.blocks+=list.getEntries().length}).observe({type:'longtask'});
 });
 const cdp=browser.cdp||await p.context().newCDPSession(p);
 await cdp.send('Performance.enable');
 const read=async()=>Object.fromEntries((await cdp.send('Performance.getMetrics')).metrics.map(m=>[m.name,m.value]));
 const system=browser.system||await browser.newBrowserCDPSession();
 const cpu=async()=>{try{return (await system.send('SystemInfo.getProcessInfo')).processInfo.reduce((n,p)=>n+p.cpuTime,0)}catch{return null}};
 const result=[];
 const gpu=await system.send('SystemInfo.getInfo').then(v=>v.gpu?.featureStatus?.webgl??null).catch(()=>null);
 const smoke=process.argv.includes('--smoke');
 const selected=process.argv.find(v=>v.startsWith('--scene='))?.slice(8);
 const modes=selected?[selected]:background?['minimized','restored']:process.argv.includes('--eco')?['eco']:process.argv.includes('--collab')?['joint','audio','sleep','resume']:['eco','command','reading',...(process.argv.includes('--space')?['space']:[])];
 for(const mode of modes){
   if(mode==='joint')await p.route('**/agents',async r=>{
     if(r.request().postDataJSON().op!=='station')return r.fallback();
     const response=await r.fetch(),data=await response.json();
     data.items=[{id:'fixture',turn:1,kind:'team',role:'jarvis',phase:'交叉复核',status:'running',steps:[]}];
     data.roles.jarvis='running';data.inference.active=1;
     await r.fulfill({response,json:data});
   });
   if(mode==='audio'){
     await p.unroute('**/agents');
     await p.addInitScript(()=>{
       window.SpeechRecognition=class{start(){this.onstart()}abort(){}};
       navigator.mediaDevices.getUserMedia=async()=>{
         const ctx=new AudioContext(),osc=ctx.createOscillator(),out=ctx.createMediaStreamDestination();
         osc.connect(out);osc.start();await ctx.resume();return out.stream;
       };
     });
     p.once('dialog',d=>d.accept());
   }
   if(background&&mode==='minimized')await p.navigate(url+'#command');
   else if(mode!=='restored'){
     await p.goto('about:blank');await p.goto(url+'#command');
     await p.waitForFunction(()=>!!document.querySelector('#displayMode').onchange);
     await p.selectOption('#displayMode',mode==='eco'?'eco':'command');
   }
   if(mode==='reading')await p.evaluate(()=>{const el=document.createElement('div');el.className='long';el.textContent='课程汇报与任务复核\n'.repeat(400);document.querySelector('#response').replaceChildren(el)});
   if(mode==='space')await p.click('#spaceOpen');
   if(mode==='joint')await p.waitForFunction(()=>document.body.dataset.joint==='on');
   if(mode==='audio'){await p.click('#mic');await p.waitForFunction(()=>document.querySelector('#micLevel').value>0)}
   if(mode==='sleep')await p.click('#sleep');
   if(mode==='resume'){await p.click('#sleep');await p.click('#wake')}
   if(background){
     const {windowId}=await cdp.send('Browser.getWindowForTarget');
     const hidden=mode==='minimized';
     await cdp.send('Emulation.setFocusEmulationEnabled',{enabled:false});
     await cdp.send('Browser.setWindowBounds',{windowId,bounds:{windowState:hidden?'minimized':'normal'}});
     let state;
     for(let attempt=0;attempt<10;attempt++){
       await p.waitForTimeout(400);
       state=(await cdp.send('Browser.getWindowBounds',{windowId})).bounds.windowState;
       if((state==='minimized')===hidden&&await p.evaluate(()=>document.hidden)===hidden)break;
       if(attempt===9)throw Error('BLOCKED Chrome visibility mismatch. Native state '+state);
     }
   }
   if(mode==='minimized'&&process.argv.includes('--restore-only')){
     await p.waitForTimeout(4500);
     continue;
   }
   await cdp.send('HeapProfiler.collectGarbage');
   for(let run=1;run<=(smoke?1:3);run++){
     await p.waitForTimeout(smoke?500:4000);
     const a=await read(),cpuStart=await cpu();
     const supply=await p.evaluate(()=>document.querySelector('#battery').textContent);
     await p.evaluate(()=>{
       window.blocks=0;window.rafSamples=[];window.draws=[];
       function tick(t){if(window.rafSamples){framesList(t);requestAnimationFrame(tick)}}
       function framesList(t){window.rafSamples.push(t)}
       requestAnimationFrame(tick);
     });
     const samples=[];
     let prev=a;
     for(let i=0;i<(smoke?2:60);i++){
       await p.waitForTimeout(1000);
       const m=await read();
       samples.push((m.TaskDuration-prev.TaskDuration)*1000/(m.Timestamp-prev.Timestamp));
       prev=m;
     }
     const stats=await p.evaluate(()=>{
       function intervals(v){
         const d=v.slice(1).map((n,i)=>n-v[i]).sort((a,b)=>a-b);
         return [d.length,...[.5,.95].map(q=>d.length?+d[Math.ceil(d.length*q)-1].toFixed(2):null)];
       }
       const data={viewport:[innerWidth,innerHeight,devicePixelRatio],hidden:document.hidden,fcp:performance.getEntriesByName('first-contentful-paint')[0]?.startTime??null,raf:intervals(window.rafSamples),draw:intervals(window.draws),longTasks:window.blocks,renderer:document.querySelector('#core').dataset.renderer};
       window.rafSamples=null;window.draws=null;return data;
     });
     samples.sort((a,b)=>a-b);
     const cpuEnd=await cpu();
     const cpuSeconds=cpuStart!=null&&cpuEnd!=null&&cpuEnd>=cpuStart?+(cpuEnd-cpuStart).toFixed(2):null;
     const row={mode,run,gpu,ac:supply.includes('已接电源')?true:supply?false:null,...stats,cpuSeconds,n:samples.length,task:[.5,.95].map(q=>Math.round(samples[Math.ceil(q*samples.length)-1])),heapMiB:+(prev.JSHeapUsedSize/1048576).toFixed(2),nodes:prev.Nodes,listeners:prev.JSEventListeners};
     if(background&&await p.evaluate(()=>document.hidden)!==(mode==='minimized'))throw Error('Unexpected visibility during measurement');
     if(mode==='minimized'&&stats.draw[0])throw Error('Core drew while hidden');
     if(mode==='restored'&&!stats.draw[0])throw Error('Core did not resume');
     // Measure keyboard event to next frame separately, after idle metrics.
     if(!background&&!['space','minimized','sleep','audio'].includes(mode)&&await p.locator('#message').isEditable()){
       const field=p.locator('#message');
       await field.focus();
       const delays=[];
       for(let i=0;i<(smoke?4:20);i++){
         await p.evaluate(()=>{
           const el=document.querySelector('#message');
           window.keyFrame=new Promise(resolve=>el.addEventListener('keydown',e=>
             requestAnimationFrame(()=>resolve(performance.now()-e.timeStamp)),{once:true}));
         });
         await p.keyboard.press('a');
         delays.push(await p.evaluate(()=>window.keyFrame));
       }
       await field.fill('');
       delays.sort((a,b)=>a-b);
       row.input=[delays.length,...[.5,.95].map(q=>+delays[Math.ceil(q*delays.length)-1].toFixed(2))];
     }
     result.push(row);console.log(JSON.stringify(row));
     writeFileSync(join(out,process.argv.includes('--restore-only')?'restored.json':'profile.json'),JSON.stringify(result,null,2));
   }
 }
}finally{await browser.close()}
