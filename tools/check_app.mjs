import {chromium} from './project/node_modules/playwright-core/index.mjs';
import {pathToFileURL} from 'node:url';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
const target=JSON.parse(readFileSync(0,'utf8')||'null');
let browser,stage='start';
try{
 browser=await chromium.launch({channel:'chrome',headless:true}).catch(()=>chromium.launch({channel:'msedge',headless:true}));
 const local=/^http:\/\/127\.0\.0\.1:\d+\/$/.test(process.argv[2]);
 const p=await browser.newPage({viewport:{width:390,height:844},offline:!local,serviceWorkers:'block',acceptDownloads:false});
 const errors=[];
 p.on('pageerror',()=>errors.push('script'));
 p.setDefaultTimeout(3500);
 p.on('dialog',d=>d.accept());
 const url=local?process.argv[2]:pathToFileURL(process.argv[2]).href;
 await p.route('**/*',r=>r.request().url()===url||local&&r.request().url()===url+'records'?r.continue():r.abort());
 const sync=async()=>{if(local)await p.waitForFunction(()=>!document.getElementById('new').disabled)};
 await p.goto(url);
 if(target!==null){
  const frame=p.frames()[1];
  stage='empty';assert(frame);assert((await frame.locator('body').innerText()).trim().length);
  stage='script';assert.equal(errors.length,0);
  stage='layout';
  for(const width of [390,1366]){
    await p.setViewportSize({width,height:850});
    await frame.evaluate(()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(()=>resolve()))));
    assert(await frame.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
  }
  if(target.length){
    stage='button';const b=frame.getByRole('button',{name:target[0],exact:true});
    const visible=()=>frame.evaluate(t=>document.body.innerText.split('\n').map(x=>x.trim()).filter(v=>v===t).length,target[1]);
    const before=await visible();
    await b.click();stage='output';
    for(let j=0;j<12&&(await visible())<=before;j++)await p.waitForTimeout(100);
    assert(await visible()>before);
  }
  stage='script';assert.equal(errors.length,0);
 }else{
 stage='create';await p.click('#new');
 const text=p.locator('input[type=text]').first();
 for(const input of await p.locator('#fields input').all()){
  const type=await input.getAttribute('type');
  if(type==='checkbox')await input.check();
  else await input.fill(type==='text'?'Demo':type==='date'?'2026-09-12':'17');
 }
 await p.click('#save');await sync();assert.equal(await p.locator('article').count(),1);
 stage='total';if(await p.locator('input[type=number]').count())assert.match(await p.innerText('#stats'),/合计 17/);
 stage='reload';await p.reload();assert.match(await p.innerText('article'),/Demo/);
 stage='edit';await p.click('article button');await text.fill('VerifyExample');await p.click('#save');await sync();
 assert.match(await p.innerText('article'),/VerifyExample/);
 stage='layout';for(const width of [390,1366]){
  await p.setViewportSize({width,height:850});assert(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
 }
 stage='search';await p.fill('#filter','missing___000');assert.equal(await p.locator('article').count(),0);
 await p.fill('#filter','VerifyExample');assert.equal(await p.locator('article').count(),1);
 stage='delete';await p.locator('article button').last().click();await sync();assert.equal(await p.locator('article').count(),0);
 }
 console.log('PASS');
}catch{console.log(stage);process.exitCode=1}finally{await browser?.close()}
