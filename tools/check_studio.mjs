import {chromium} from './project/node_modules/playwright-core/index.mjs';
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
const url=process.argv[2];
assert.match(url,/^http:\/\/127\.0\.0\.1:\d+\/$/);
const browser=await chromium.launch({channel:'chrome',headless:true});
try{
 const p=await browser.newPage({timezoneId:'Asia/Kuala_Lumpur',viewport:{width:1366,height:768}});
 const errors=[],external=[],writes=[];
 let steps=null;
 p.on('pageerror',e=>console.error('page',e.message));
 p.on('pageerror',e=>errors.push(e.message));
 p.setDefaultTimeout(7000);
 p.on('dialog',d=>d.accept());
 await p.route('**/*',r=>{
   const q=r.request();
   if(!q.url().startsWith(url)){external.push(new URL(q.url()).hostname);return r.abort()}
   if(q.url().endsWith('/studio')&&q.postDataJSON().op==='model')
     return steps?r.fulfill({json:steps[q.postDataJSON().stage]}):r.abort('connectionfailed');
   if(q.url().endsWith('/entries')&&q.postDataJSON()?.op)writes.push(q.postDataJSON().op);
   return r.continue();
 });
 await p.clock.setFixedTime(new Date('2026-12-28T20:00:00+08:00'));
 await p.addInitScript(()=>localStorage.setItem('jarvis.preferences',JSON.stringify({sound:false})));
 await p.coverage.startJSCoverage({resetOnNavigation:false});
 await p.goto(url+'#command');
 await p.waitForFunction(()=>!!document.querySelector('#displayMode').onchange);
 const btn=name=>p.getByRole('button',{name,exact:true}).first();
 async function ask(s){await p.fill('#message',s);await p.press('#message','Enter')}
 await ask('电脑为什么这么慢？');
 await p.locator('#response').getByText(/没有结束任何进程/).waitFor();
 await btn('查看计时').click();
 await p.getByText('页面 GENESIS R24.6 · 服务 GENESIS R24.6',{exact:true}).waitFor();
 await p.getByText(/网页权限 · 麦克风/).waitFor();
 await p.getByText('推理设备与实际驻留',{exact:true}).click();
 await p.getByText(/该模型显存驻留/).waitFor();
 const notices=[];
 p.on('dialog',d=>notices.push(d.message()));
 await p.getByLabel('推理设备',{exact:true}).selectOption('auto');
 await btn('保存到下次启动').click();
 await p.getByText(/下次启动 自动加速/).waitFor();
 // The first use of the card compiles its programs once. Say so before the user waits for it.
 assert.match(notices.at(-1),/首次使用显卡.*1 到 2 分钟/);
 await p.getByLabel('推理设备',{exact:true}).selectOption('cpu');
 await btn('保存到下次启动').click();
 await p.getByText(/下次启动 仅 CPU/).waitFor();
 assert.doesNotMatch(notices.at(-1),/首次使用显卡/);
 await p.getByLabel('推理设备',{exact:true}).selectOption('legacy');
 await btn('保存到下次启动').click();
 await p.getByText(/下次启动 沿用原策略/).waitFor();
 await p.click('#close');
 await p.click('#library');
 for(const [name,data] of [['slides.pptx',await readFile('slides.pptx')],['rubric.txt','旧版本 50'],
    ['rubric.txt','问题定义 20 证据 30 方案 30 表达 20 图表需标来源和页码']]){
   const done=p.waitForResponse(r=>r.url().endsWith('/library')&&r.request().postDataJSON().op==='add');
   await p.locator('#sourceInput').setInputFiles({name,mimeType:'application/octet-stream',buffer:Buffer.from(data)});
   assert.equal((await done).status(),200);
   await p.locator('text=已导入，请选择要引用的资料。').waitFor();
 }
 await p.click('#close');
 await ask('Jarvis，明天下午两点有 presentation，帮我检查 slides，准备 5 分钟英文稿，再叫 Friday 看看哪里会扣分。先别动我的日历。');
 const field=name=>p.locator('#courseCard [name='+name+']');
 await field('project').fill('UTAR A');
 assert.equal(await field('due').inputValue(),'2026-12-29T14:00');
 await field('writerMode').selectOption('4b');await field('reviewMode').selectOption('2b');
 await field('source0').selectOption('1');await field('source1').selectOption('3');
 await btn('检查所选版本').click();
 await btn('另存为 Markdown').waitFor();
 const content=await p.textContent('#courseCard');
 assert.match(content,/图表来源待补/);assert.match(content,/无可提取文字/);assert.doesNotMatch(content,/把文件发给同学/);
 await btn('本机双助理写稿与复核').click();
 await p.locator('#courseCard').getByText(/原稿保留/).waitFor();
 // A second reader that names a wrong slide. The page shows what the rules proved next to it.
 const both='待核对。规则：除过渡语外，英文逐字来自幻灯片 1。模型：认为这段出自幻灯片 4。';
 const text='We study waiting times.',by={model:'fixture',ms:1};
 steps={audit:{...by,remaining:2,content:{basis:'幻灯片 3',finding:'图表来源未标注。'}},
   draft:{...by,remaining:1,words:4,links:{'幻灯片 1':''},content:{'幻灯片 1':text}},
   compare:{...by,remaining:0,limit:40,content:{'幻灯片 1':'待核对'},
     rows:[{page:'幻灯片 1',requirement:'证据',quote:text,words:4,issue:both,evidence:text,advice:'人工核对上下文和限制条件',priority:'未知'}]}};
 await btn('本机双助理写稿与复核').click();
 await btn('采纳 幻灯片 1').waitFor();
 for(const title of [/^幻灯片 1 · 证据 · 未知$/,/^复核 · /]){
   const pane=p.locator('#courseCard details').filter({has:p.locator('summary',{hasText:title})});
   await pane.locator('summary').click();
   await pane.getByText(both).waitFor();
 }
 steps=null;
 const save=p.waitForEvent('download');
 await btn('另存为 Markdown').click();
 const file=await readFile(await (await save).path(),'utf8');
 assert.match(file,/We study waiting times/);
 assert.match(file,/未经人工复核/);assert.match(file,/引用索引/);
 assert.doesNotMatch(file,/把文件发给同学/);
 await p.click('#close');
 await p.click('#spaceOpen');await btn('汇报并排').click();
 await p.locator('.spaceBoard').getByText(/We study waiting times/).first().waitFor();
 await btn('返回对话').click();
 await ask('改成三点，讲稿缩到四分钟');
 assert.equal(await field('due').inputValue(),'2026-12-29T15:00');
 assert.equal(await field('minutes').inputValue(),'4');
 assert.match(await p.textContent('#courseCard'),/已过期/);
 await btn('检查所选版本').press('Enter');
 await p.locator('#courseCard h3').filter({hasText:/v2/}).waitFor();
 await btn('保存草稿并暂停').click();
 await p.locator('#modal').waitFor({state:'hidden'});
 const metadata=await p.evaluate(()=>localStorage.getItem('jarvis.course.resume.v1'));
 assert.doesNotMatch(metadata,/ticket|We study|speech/);
 await p.reload();
 await p.waitForFunction(()=>!!document.querySelector('#displayMode').onchange);
 await ask('汇报草稿');
 await btn('恢复本机彩排草稿').click();
 await p.locator('#courseCard h3').filter({hasText:/v3/}).waitFor();
 assert.equal(await field('due').inputValue(),'2026-12-29T15:00');
 assert.equal(await field('minutes').inputValue(),'4');
 assert.equal(await field('writerMode').inputValue(),'4b');assert.equal(await field('reviewMode').inputValue(),'2b');
 await btn('只发布彩排待办').click();
 await p.locator('#courseCard').getByText(/已读回/).waitFor();
 await btn('核对回执').click();
 for(const scale of [1.25,1.5]){
   await p.setViewportSize({width:1920,height:1080});
   await p.emulateMedia({reducedMotion:'reduce'});
   await p.evaluate(n=>document.documentElement.style.zoom=n,scale);
   const closeRect=await p.locator('#close').boundingBox();
   console.log('close geometry',scale,closeRect);
   assert(closeRect.y>=0&&closeRect.y+closeRect.height<=1080&&closeRect.x+closeRect.width<=1920);
   assert(await p.locator('#courseCard').evaluate(el=>el.scrollWidth<=el.clientWidth+1));
 }
 await p.click('#close');
 await p.evaluate(()=>document.documentElement.style.zoom='');
 await ask('这个周末别提醒这门课');
 await btn('这个周末静默彩排建议 · UTAR A').click();
 await btn('开启前台提示（不显示正文）').click();
 await btn('关闭前台提示').waitFor();
 await btn('恢复全部建议').click();
 await btn('开启前台提示（不显示正文）').waitFor();
 assert.deepEqual(writes,[]);
 const headers={Origin:url.slice(0,-1),'X-Jarvis':'1'};
 const post=(route,data)=>p.request.post(url+route,{headers,data});
 const cases=JSON.parse(await readFile(new URL('../time245.json',import.meta.url)));
 const entries=async()=>(await (await post('state',{})).json()).entries;
 await p.click('#close');
 const count=(await entries()).length;
 assert.equal(count,1);
 const extra=JSON.parse(await readFile(new URL('../time246.json',import.meta.url)));
 cases.push(...extra);
 for(const c of cases.filter(c=>c.now.startsWith('2026'))){
   const r=await (await post('intent',{text:c.text,preview:true})).json();
   assert.equal(r.preview?.due??null,c.expected_due?Date.parse(c.expected_due)/1000:null,c.id);
   assert.equal((await entries()).length,count+c.allowed_writes);
 }
 for(const i of [13,14,30]){
   await ask(cases[i].text);
   await p.waitForFunction(()=>!document.body.classList.contains('busy'));
   assert.equal(await p.locator('#editor').count(),0);
 }
 assert.equal((await entries()).length,count);
 for(const i of [2,7,10,cases.indexOf(extra[0]),cases.indexOf(extra[1])]){
   const c=cases[i];
   await ask(c.text);
   await p.waitForSelector('#editor');
   assert.equal(await p.inputValue('#title'),c.expected_title);
   const save=p.waitForRequest(r=>r.url().endsWith('/entries')&&r.postDataJSON().op==='reminder');
   await p.click('#editor .primary');
   const payload=(await save).postDataJSON();
   await p.locator('#modal').waitFor({state:'hidden'});
   assert.equal((await post('entries',payload)).status(),200);
   assert.equal((await entries()).filter(e=>e.title===c.expected_title&&e.due===Date.parse(c.expected_due)/1000).length,1);
   for(const tamper of [{ticket:undefined},{project:'other'},{item:{...payload.item,effort:12}},{item:{...payload.item,due:payload.item.due+1}}])
     assert((await post('entries',{...payload,...tamper})).status()>=400);
 }
 assert.equal((await entries()).length,count+5);
 await ask('明天上午九点提醒我开会');
 await p.getByLabel('更正提醒时间').fill('不是九点，改成九点半');
 await btn('更新预览').click();
 await p.waitForFunction(()=>document.querySelector('#due')?.value.startsWith('2026-12-29T09:30'));
 await p.getByLabel('更正提醒时间').fill('改成半小时后');
 await btn('更新预览').click();
 await p.waitForFunction(()=>document.querySelector('#due')?.value.startsWith('2026-12-28T20:30'));
 await p.click('#close');
 assert.equal((await entries()).length,count+5);
 console.log('HTTP preview and 3-language readback OK',cases.filter(c=>c.now.startsWith('2026')).length);
 // Exercise the real page with synthetic audio and video endpoints. No media permission.
 const bench=await browser.newPage({permissions:[]});
 bench.setDefaultTimeout(6000);
 bench.on('pageerror',e=>errors.push(e.message));
 await bench.route('**/*',r=>r.request().url().startsWith(url)?r.continue():r.abort());
 await bench.addInitScript(()=>{
   if(window!==top)return;
   window.playing=false;
   Object.defineProperty(window,'SpeechSynthesisUtterance',{value:class {constructor(line){this.text=line}}});
   Object.defineProperty(window,'speechSynthesis',{value:{
     addEventListener(){},getVoices:()=>[{name:'local-test',lang:'zh-CN',localService:true}],
     speak(u){window.playing=true;u.onstart?.()},cancel(){window.playing=false}
   }});
   navigator.mediaDevices.getUserMedia=async()=>{throw new DOMException('fixture','NotAllowedError')};
   localStorage.setItem('jarvis.preferences',JSON.stringify({sound:true}));
 });
 await bench.goto(url+'#command');
 await bench.waitForFunction(()=>!!document.querySelector('#displayMode').onchange);
 const times=[];
 for(let i=0;i<30;i++){
   await bench.fill('#message','现在几点');
   await bench.press('#message','Enter');
   await bench.waitForFunction(()=>window.playing);
   times.push(await bench.evaluate(()=>{
     const start=performance.now();
     document.querySelector('#stop').click();
     if(window.playing)throw Error('Playback not interrupted');
     return performance.now()-start;
   }));
 }
 const p95=times.sort((a,b)=>a-b)[28];
 console.log('synthetic software stop n=30 p95_ms',p95);assert(p95<=150);
 await bench.click('#vision');
 await bench.getByRole('button',{name:/打开摄像头预览/}).click();
 await bench.waitForFunction(()=>document.querySelector('#notice').innerText.includes('未授权'));
 assert(await bench.locator('#camera').isHidden());
 await bench.evaluate(()=>{
   navigator.mediaDevices.getUserMedia=async()=>{
     const c=document.createElement('canvas');c.width=160;c.height=90;
     c.getContext('2d').fillRect(0,0,80,60);
     window.fakeVideo=c.captureStream(10);
     return window.fakeVideo;
   };
 });
 await bench.route('**/gesture-assets',r=>r.fulfill({json:{ready:true}}));
 await bench.route('**/gestures.js',r=>r.fulfill({contentType:'text/javascript',body:
   "onmessage=e=>{if(e.data instanceof ImageBitmap){e.data.close();parent.postMessage({label:'frame',point:null},'*')}};parent.postMessage({ready:true},'*')"}));
 await bench.click('#vision');
 await bench.getByRole('button',{name:/开启摄像头与手势/}).click();
 await bench.waitForFunction(()=>document.querySelector('#gesture').textContent==='frame');
 await bench.click('#pauseFrame');
 assert.equal(await bench.evaluate(()=>fakeVideo.getTracks()[0].enabled),false);
 await bench.click('#pauseFrame');
 await bench.waitForFunction(()=>document.querySelector('#gesture').textContent==='frame');
 await bench.click('#closeCam');
 assert.equal(await bench.evaluate(()=>fakeVideo.getTracks()[0].readyState),'ended');
 assert.equal(await bench.locator('iframe[src="gestures.html"]').count(),0);
 await bench.close();
 console.log('synthetic camera denial, pause, resume and teardown OK');
 const coverage=(await p.coverage.stopJSCoverage()).filter(x=>x.url.startsWith(url)&&x.url.endsWith('.js'));
 for(const match of [()=>true,x=>x.url.endsWith('/studio.js')]){
   const group=coverage.filter(match);
   let total=0,used=0;
   for(const script of group){
     assert.equal(typeof script.source,'string');
     const mask=new Uint8Array(script.source.length);
     const length=r=>r.endOffset-r.startOffset;
     for(const r of script.functions.flatMap(fn=>fn.ranges).sort((a,b)=>length(b)-length(a)))
       mask.fill(r.count>0?1:0,r.startOffset,r.endOffset);
     total+=mask.length;used+=mask.reduce((a,b)=>a+b,0);
   }
   assert(used>0&&used<=total);console.log('V8 covered character ranges',group.length,used,total);
 }
 assert.deepEqual(writes,Array(5).fill('reminder'));assert.deepEqual(errors,[]);
 console.log('Studio UI, source versions, revision, Markdown readback, receipt OK',external.length,'external requests blocked');
}finally{await browser.close()}
