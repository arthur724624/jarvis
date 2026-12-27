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
   for(const mode of ['standard','eco','standard','eco']){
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
     console.log(mode,task.join(','),'peak heap MiB',Math.max(...heap));
   }
   for(const [mode,a] of Object.entries(sets)){
     a.sort((x,y)=>x-y);console.log(mode,'n=20 p50/p95/max ms/s',(a[9]+a[10])/2,a[18],a[19]);
   }
 }
 if(!before){
   await page.emulateMedia({reducedMotion:'reduce'});
   await page.waitForTimeout(300);
   const pixels=()=>page.locator('#core').evaluate(e=>e.toDataURL());
   const frame=await pixels();
   await page.waitForTimeout(540);
   assert.equal((await pixels())===frame,true,'reduced motion should settle');
   assert(await page.locator('#phase').getAttribute('role')==='status');
   assert(await page.locator('#core').getAttribute('aria-label'));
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
   await page.screenshot({path:join(out,'r3-'+(process.argv.includes('--baseline')?'before':'after')+'-'+width+'-'+zoom+'.png')});
 }
 if(!before){
   await page.selectOption('#displayMode','eco');
   await page.waitForTimeout(550);
   assert(await page.evaluate(()=>document.documentElement.dataset.display==='eco'));
   await page.selectOption('#displayMode','standard');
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
