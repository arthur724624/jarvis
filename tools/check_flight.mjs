import {chromium} from './project/node_modules/playwright-core/index.mjs';
import {join} from 'node:path';
import assert from 'node:assert/strict';
const browser=await chromium.launch({channel:'chrome',headless:true});
const url=process.argv[2],out=process.argv[3],errors=[];
assert.match(url,/^http:\/\/127\.0\.0\.1:\d+\/$/);
const p=await browser.newPage({viewport:{width:1380,height:910}});
p.on('pageerror',e=>errors.push(e.message));
let accept=true;
p.on('dialog',d=>accept?d.accept():d.dismiss());
p.setDefaultTimeout(6000);
const btn=name=>p.getByRole('button',{name,exact:true}).first();
const publish=btn('预览并写入待办');
const shot=async name=>p.screenshot({path:join(out,name+'.png')});
const fit=async()=>assert(await p.evaluate(()=>['modal','body'].every(k=>{
  const n=document.getElementById(k);return n.scrollWidth<=n.clientWidth+2
})&&document.documentElement.scrollWidth<=innerWidth+1));
await p.addInitScript(()=>localStorage.setItem('jarvis.preferences',JSON.stringify({sound:false})));
await p.route('**/*',r=>r.request().url().startsWith(url)?r.continue():r.abort());
try{
  await p.goto(url);
  await p.click('#flight');
  await publish.waitFor();
  await shot('flight');await fit();
  const map=p.locator('.flightNode');
  assert.equal(await map.count(),5);
  await p.route('**/flight',async r=>{
    const op=r.request().postDataJSON()?.op;
    if(op==='review')return r.fulfill({json:{risk:'注意时间分配',test:'彩排复测',model:'fixture'}});
    if(op==='design')return r.fulfill({status:400,json:{error:'本机模型不可用，请手动编辑。'}});
    return r.continue();
  });
  await btn('FRIDAY 复核').click();await p.getByText(/彩排复测/).waitFor();
  await btn('JARVIS 拆解').click();await p.getByText(/本机模型不可用/).waitFor();
  await publish.waitFor();assert.equal(await map.count(),5);
  await btn('采用预留工时').click();await btn('恢复原工时').waitFor();
  assert.equal(await p.getByLabel('工时（分钟）').inputValue(),'13');
  await btn('恢复原工时').click();await btn('采用预留工时').waitFor();
  assert.equal(await p.getByLabel('工时（分钟）').inputValue(),'10');
  await map.nth(1).click();assert.equal(await p.getByLabel('步骤名称').inputValue(),'整理关键证据');
  await p.getByLabel('工时（分钟）').fill('200');
  await p.locator('.flightSummary .risk').waitFor();assert(await publish.isDisabled());
  await p.getByLabel('工时（分钟）').fill('22');
  await p.locator('.flightSummary .fit').waitFor();
  await p.getByLabel('计时彩排').check();await p.getByText(/形成循环/).waitFor();assert.equal(await publish.count(),0);
  await p.getByLabel('计时彩排').uncheck();await publish.waitFor();
  await btn('添加步骤').click();await p.getByLabel('步骤名称').fill('a'.repeat(60));
  await p.locator('.flightMap').waitFor();await fit();
  await btn('移除本步').click();await publish.waitFor();
  accept=false;await publish.click();assert.equal(await p.locator('#tasks .entry').count(),0);
  accept=true;await publish.click();await btn('撤销整批待办').waitFor();
  await p.waitForFunction(()=>document.querySelectorAll('#tasks .entry').length===5);
  // A step that was made a daily reminder cannot be ticked off, and the plan is no longer removed with it.
  for(const [value,shown,disabled] of [['daily','待办有变动',true],['','完成状态与待办同步',false]]){
    await p.keyboard.press('Escape');await p.locator('#modal').waitFor({state:'hidden'});
    await p.locator('#tasks .entry').first().getByRole('button').last().click();
    await p.selectOption('#repeat',value);await p.locator('#editor .primary').click();
    await p.waitForFunction(n=>document.querySelectorAll('#tasks .repeats').length===n,value?1:0);
    await p.click('#flight');await p.locator('#flightNote').getByText(shown).waitFor();
    assert.equal(await btn('撤销整批待办').isDisabled(),disabled);
    if(!value)continue;
    await btn('确认完成').click();await p.locator('.toast,#toast,#flightNote').getByText('这一步已改成重复提醒').first().waitFor();
    assert.equal(await p.locator('#tasks .repeats').count(),1);
  }
  await btn('撤销整批待办').click();await btn('编辑草稿').waitFor();
  await p.waitForFunction(()=>document.querySelectorAll('#tasks .entry').length===0);
  await btn('开发与验收').click();await publish.click();
  await btn('开始专注').click();
  await btn('暂停计时').waitFor();
  await shot('focus');
  await p.reload();await p.keyboard.press('Alt+j');
  await btn('沉浸专注').click();await p.locator('#focusArc').waitFor();
  await fit();await shot('immersive');
  await p.getByLabel('交付记录',{exact:true}).fill('我已测试正常和空值。');
  await p.route('**/chat',async r=>{
    const d=r.request().postDataJSON();
    assert.equal(d.assistant,'friday');assert(!d.tools&&!d.share&&d.isolated&&d.document&&d.provider==='local');
    assert(d.text.includes('我已测试正常和空值'));
    await r.fulfill({body:'{"text":"再测试边界。"}\n{"done":true}\n'});
  });
  await btn('FRIDAY 检查成果').click();await btn('追加到草稿').click();
  await btn('保存记录').click();await p.getByText(/交付记录与本机助理 · 已保存/).waitFor();
  assert.match(await p.getByLabel('交付记录',{exact:true}).inputValue(),/再测试边界/);
  await btn('返回任务图').click();
  await p.waitForTimeout(1050);
  await btn('暂停计时').click();await btn('继续专注').waitFor();
  assert(await btn('撤销整批待办').isDisabled());
  await map.last().click();await p.getByText(/前置未完成/).waitFor();
  await btn('定位下一步').click();await btn('确认完成').click();
  await p.getByText('1 / 5',{exact:true}).waitFor();
  const [file]=await Promise.all([p.waitForEvent('download'),btn('导出日历').click()]);
  assert.equal(file.suggestedFilename(),'Jarvis-Plan.ics');
  const [summary]=await Promise.all([p.waitForEvent('download'),btn('导出复盘').click()]);
  const {readFileSync}=await import('node:fs');
  assert.match(readFileSync(await summary.path(),'utf8'),/再测试边界/);
  assert.equal(readFileSync(await file.path(),'utf8').split('BEGIN:VEVENT').length,6);
  await p.keyboard.press('Escape');await p.locator('#modal').waitFor({state:'hidden'});
  await p.fill('#message','下一步做什么');await p.press('#message','Enter');
  await p.locator('#response').getByText(/准备测试数据/).waitFor();
  await p.fill('#message','安排冲刺，整理资料十分钟，写报告三十分钟，校对五分钟');await p.press('#message','Enter');
  await p.locator('#flightNote').getByText(/离线拆分/).waitFor();
  assert.equal(await map.count(),3);await p.keyboard.press('Escape');
  await p.click('#flight');await p.locator('.flightTab').last().click();await p.keyboard.press('Escape');
  await p.click('[data-persona=friday]');
  for(const width of [1024,768,390,360]){
    await p.setViewportSize({width,height:844});await p.click('#flight');await map.first().waitFor();
    await fit();await shot('flight-'+width);
    if(width<800){
      await btn('计划列表').click();await btn('自定目标').click();
      await p.fill('#missionGoal','本次目标');await publish.waitFor();await fit();await shot('draft-'+width);
      await btn('计划列表').click();await p.locator('.flightTab').last().click();
    }
    await p.keyboard.press('Escape');
  }
  assert.deepEqual(errors,[]);console.log('PASS · dependency edits, conflict, confirmation, undo, reload, timer, finish, calendar, two palettes and five widths');
}catch(e){
  console.log(errors,await p.locator('#flightNote').textContent({timeout:500}).catch(()=>''));
  console.log(await p.evaluate(()=>[...document.querySelectorAll('*')].filter(e=>e.clientWidth&&e.scrollWidth>e.clientWidth+3).slice(0,10).map(e=>[e.nodeName,e.id,e.className,e.clientWidth,e.scrollWidth])));
  await shot('error');throw e;
}finally{await browser.close()}
