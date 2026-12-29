import {chromium} from './project/node_modules/playwright-core/index.mjs';
import {join} from 'node:path';
import assert from 'node:assert/strict';
const [url,out]=process.argv.slice(2),before=process.argv.includes('--before');
assert.match(url,/^http:\/\/127\.0\.0\.1:\d+\/$/);
const browser=await chromium.launch({channel:'chrome',headless:true});
try{
 const page=await browser.newPage();
 const errors=[];
 page.on('pageerror',e=>errors.push(e.message));
 await page.route('**/*',r=>r.request().url().startsWith(url)?r.continue():r.abort());
 const began=Date.now();
 await page.goto(url);page.setDefaultTimeout(4500);
 await page.waitForSelector('#settings');
 await page.waitForFunction(()=>typeof document.getElementById('displayMode').onchange==='function');
 console.log('navigation to controls ms',Date.now()-began);
 if(process.argv.includes('--profile')){
   const cdp=await page.context().newCDPSession(page);
   await cdp.send('Performance.enable');
   const read=async()=>Object.fromEntries((await cdp.send('Performance.getMetrics')).metrics.map(m=>[m.name,m.value]));
   const sets={standard:[],eco:[]};
   const modes=['standard','eco','standard','eco'];
   if(!process.argv.includes('--baseline')){
     modes.push('command','command');sets.command=[];
   }
   for(const mode of modes){
     await page.selectOption('#displayMode',mode);
     await page.waitForTimeout(4000);
     let prev=await read();const task=[],heap=[];
     for(let i=0;i<10;i++){
       await page.waitForTimeout(1000);
       const cur=await read();
       task.push(Math.round((cur.TaskDuration-prev.TaskDuration)*1000/(cur.Timestamp-prev.Timestamp)));
       heap.push(Math.round(cur.JSHeapUsedSize/1048576*10)/10);
       prev=cur;
     }
     sets[mode].push(...task);
     console.log(mode,task.join(','),'peak heap MiB',Math.max(...heap),'renderer',await page.locator('#core').getAttribute('data-renderer'));
   }
   for(const [mode,a] of Object.entries(sets)){
     a.sort((x,y)=>x-y);console.log(mode,'n=20 p50/p95/max ms/s',(a[9]+a[10])/2,a[18],a[19]);
   }
 }
 if(!before){
   await page.emulateMedia({reducedMotion:'reduce'});
   // On a busy computer the first picture can come later than the wait below. An empty canvas is nothing to compare.
   await page.waitForFunction(()=>document.getElementById('core').dataset.renderer==='canvas');
   await page.evaluate(()=>new Promise(done=>requestAnimationFrame(()=>requestAnimationFrame(done))));
   await page.waitForTimeout(300);
   const pixels=()=>page.locator('#core').evaluate(e=>e.toDataURL());
   const frame=await pixels();
   await page.waitForTimeout(540);
   assert.equal((await pixels())===frame,true,'reduced motion should settle');
   const stableAcrossIdle=await page.evaluate(async()=>{
     const {renderCore,control}=await import('./core.js');
     control('reset');
     const frameAt=t=>{
       document.dispatchEvent(new Event('visibilitychange'));
       renderCore(t);
       return document.querySelector('#core').toDataURL();
     };
     const early=frameAt(100);
     control('rotate',.2,.1);
     const moved=frameAt(400);
     control('reset');
     return early!==moved&&early===frameAt(3500);
   });
   assert.equal(stableAcrossIdle,true,'static rendering changed across idle threshold');
   assert(await page.locator('#phase').getAttribute('role')==='status');
   assert(await page.locator('#core').getAttribute('aria-label'));
   if(await page.locator('#taskStation').isVisible()){
     await page.locator('#taskStation').focus();
     await page.keyboard.press('Enter');
     await page.locator('#modal[open]').waitFor();
     await page.keyboard.press('Escape');
     await page.waitForFunction(()=>document.activeElement.id==='taskStation');
   }
   await page.selectOption('#displayMode','standard');
   await page.locator('#agentHub').focus();
   await page.keyboard.press('Enter');
   await page.locator('#modal[open]').waitFor();
   await page.keyboard.press('Escape');
   await page.waitForFunction(()=>document.activeElement.id==='agentHub');
   await page.waitForFunction(()=>document.getElementById('jarvisLane').textContent.includes('空闲'));
   await page.emulateMedia({reducedMotion:'no-preference'});
   const canvases=await page.locator('canvas').count();
   await page.selectOption('#displayMode','daily');
   for(let i=0;i<20;i++)await page.locator('#showPanels').click();
   assert.equal(await page.locator('canvas').count(),canvases);
   assert(!await page.locator('aside.left').isVisible());
 }
 for(const [width,height,zoom=1] of [[360,800],[390,844],[768,1024],[1366,768],[1920,1080],[1366,768,1.25],[1366,768,1.5]]){
   await page.setViewportSize({width:Math.floor(width/zoom),height:Math.floor(height/zoom)});
   await page.waitForTimeout(170);
   const overflow=await page.evaluate(()=>document.documentElement.scrollWidth-innerWidth);
   console.log(width,height,zoom,'overflow',overflow);
   if(!before)assert(overflow<=1);
   await page.screenshot({path:join(out,'r7-'+(process.argv.includes('--baseline')?'before':'after')+'-'+width+'-'+zoom+'.png')});
 }
 if(!before){
   await page.selectOption('#displayMode','eco');
   await page.waitForTimeout(550);
   assert(await page.evaluate(()=>document.documentElement.dataset.display==='eco'));
   await page.selectOption('#displayMode','standard');
   if(!process.argv.includes('--baseline')){
     await page.selectOption('#displayMode','command');
     await page.waitForFunction(()=>document.querySelector('#agentStates').textContent.includes('空闲'));
     await page.waitForTimeout(550);
     console.log('command renderer',await page.locator('#core').getAttribute('data-renderer'));
     for(const width of [390,1366]){
       await page.setViewportSize({width,height:850});
       await page.evaluate(()=>document.body.style.zoom='1');
       await page.waitForTimeout(240);
       assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
       await page.screenshot({path:join(out,'command-'+width+'.png'),fullPage:true});
     }
     await page.locator('#taskStation').click();
     await page.locator('#workerText').waitFor();await page.keyboard.press('Escape');
     if(await page.locator('#wideHud').isVisible()){
       await page.locator('#wideHud').click();
       await page.waitForFunction(()=>!!document.fullscreenElement);
       await page.locator('#wideHud').click();
       await page.waitForFunction(()=>!document.fullscreenElement);
     }
     await page.click('[data-persona=friday]');
     await page.waitForFunction(()=>document.documentElement.dataset.assistant==='friday');
     await page.waitForTimeout(300);
     await page.screenshot({path:join(out,'command-friday.png'),fullPage:true});
     await page.emulateMedia({reducedMotion:'reduce'});
     await page.waitForFunction(()=>document.getElementById('core').dataset.renderer==='canvas');
     await page.emulateMedia({reducedMotion:'no-preference'});
     await page.click('[data-persona=jarvis]');
     await page.selectOption('#displayMode','standard');
     for(const silent of [false,true]){
     const standalone=await browser.newPage();
     await standalone.addInitScript(silent=>{
       const original=HTMLCanvasElement.prototype.getContext;
       HTMLCanvasElement.prototype.getContext=function(type,...args){
         return type==='webgl'?null:original.call(this,type,...args);
       };
       // Chrome sends no change event to a query that was read just before it. The core must notice by itself.
       const media=window.matchMedia.bind(window);
       if(silent)window.matchMedia=query=>{const found=media(query);if(query.includes('reduced-motion'))found.addEventListener=()=>{};return found};
     },silent);
     await standalone.route('**/*',r=>r.request().url().startsWith(url)?r.continue():r.abort());
     await standalone.goto(url+'#command');
     await standalone.locator('#taskStation').waitFor({timeout:4500});
     await standalone.waitForTimeout(2800);
     await standalone.waitForFunction(()=>document.getElementById('core').dataset.renderer==='canvas',null,{timeout:4500});
     assert.equal(await standalone.evaluate(()=>localStorage.getItem('jarvis.display')),null);
     // Without WebGL the core is frozen in place. A first status report repaints it and must not move it.
     await standalone.emulateMedia({reducedMotion:'reduce'});
     await standalone.waitForTimeout(200);
     const core=()=>standalone.locator('#core').evaluate(e=>e.toDataURL());
     const held=await core();
     assert.equal(await standalone.evaluate(()=>document.body.dataset.joint),'off');
     await standalone.evaluate(()=>{delete document.body.dataset.joint});
     await standalone.waitForTimeout(200);
     assert.equal((await core())===held,true,'a status report moved the core under reduced motion'+(silent?' without a change event':''));
     await standalone.close();
     }
     await page.bringToFront();
   }
   await page.keyboard.press('Alt+j');
   await page.locator('#modal[open]').waitFor();
   await page.keyboard.press('Escape');
   await page.locator('#modal').waitFor({state:'hidden'});
   assert(await page.locator('#agentHub').isVisible());
   const demo=await browser.newPage();
   const posts=[];
   demo.on('request',r=>{if(r.method()!=='GET')posts.push(r.url())});
   await demo.goto(url+'showcase.html');
   for(let i=0;i<4;i++)await demo.click('#advance',{timeout:3000});
   assert.equal(await demo.innerText('#step'),'重排完成');
   await demo.keyboard.press('Escape');
   assert.equal(await demo.innerText('#step'),'待命');
   assert.deepEqual(posts,[]);
 }
 assert.deepEqual(errors,[]);
}finally{await browser.close()}
