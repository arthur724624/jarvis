import {parse} from '@babel/parser';
import {parse as sfc} from '@vue/compiler-sfc';
import postcss from 'postcss';
import {chromium} from 'playwright-core';
import {spawn} from 'node:child_process';
import {createServer} from 'node:net';
import {createInterface} from 'node:readline/promises';
import {randomUUID,createHash} from 'node:crypto';
import {fileURLToPath,pathToFileURL} from 'node:url';
import {join,resolve,dirname,relative,sep} from 'node:path';
import * as fs from 'node:fs/promises';
import {existsSync} from 'node:fs';
import {setTimeout as wait} from 'node:timers/promises';

const widths=[390,768,1366],js=/\.(?:[jt]sx?|mjs)$/i;
const rootDir=resolve(dirname(fileURLToPath(import.meta.url)),'../..');
const decoder=new TextDecoder('utf-8',{fatal:true,ignoreBOM:true});
function inspectJS(source){
  const tree=parse(source,{sourceType:'unambiguous',plugins:['jsx','typescript','decorators-legacy']});
  const imports=[],fixes=[];
  function visit(n){
    if(!n||typeof n!=='object')return;
    if(['ImportDeclaration','ExportNamedDeclaration','ExportAllDeclaration'].includes(n.type)&&n.source?.value)imports.push(n.source.value);
    if(n.type==='JSXAttribute'&&n.name.name==='style'){
      const obj=n.value?.expression;
      if(obj?.type!=='ObjectExpression')return;
      if(obj.properties.some(p=>p.type!=='ObjectProperty'||p.computed||['maxWidth','boxSizing'].includes(p.key.name||p.key.value)))return;
      const width=obj.properties.find(p=>(p.key.name||p.key.value)==='width')?.value;
      if(width&&((width.type==='NumericLiteral'&&width.value>389)||(width.type==='StringLiteral'&&/^\d+px$/.test(width.value)&&parseInt(width.value)>389))){
        fixes.push([obj.start+1," maxWidth: '100%', boxSizing: 'border-box', "]);
      }
    }
    for(const [key,value] of Object.entries(n)){
      if(['loc','extra','comments','tokens'].includes(key))continue;
      if(Array.isArray(value))value.forEach(visit);
      else if(value?.type)visit(value);
    }
  }
  visit(tree.program);
  for(const [at,insert] of fixes.reverse())source=source.slice(0,at)+insert+source.slice(at);
  return {imports,next:source};
}
function css(source){
  const ast=postcss.parse(source);
  ast.walkRules(rule=>{
    if(rule.parent.type!=='root'||rule.selector.includes('::'))return;
    const props=rule.nodes.filter(n=>n.type==='decl');
    const fixed=props.some(d=>d.prop==='width'&&/^\d+px$/.test(d.value)&&parseInt(d.value)>389);
    if(fixed&&!props.some(d=>['max-width','box-sizing'].includes(d.prop))){
      rule.append({prop:'max-width',value:'100%'},{prop:'box-sizing',value:'border-box'});
    }
  });
  return ast.toString();
}
export function inspect(name,source){
  if(name.endsWith('.css'))return {next:css(source),imports:[]};
  if(name.endsWith('.vue')){
    const {descriptor,errors}=sfc(source,{filename:name});
    if(errors.length)throw Error(String(errors[0]));
    const imports=[descriptor.script,descriptor.scriptSetup].filter(Boolean).flatMap(s=>inspectJS(s.content).imports);
    let next=source;
    for(const style of [...descriptor.styles].reverse()){
      if(style.src||style.lang&&style.lang!=='css')continue;
      next=next.slice(0,style.loc.start.offset)+css(style.content)+next.slice(style.loc.end.offset);
    }
    return {next,imports};
  }
  return inspectJS(source);
}

export function routesFor(route){
  const paths=new Set(['/']);
  for(const raw of (route||'').trim().split(/[,，\s]+/)){
    if(!raw||raw==='/')continue;
    if(!/^\/[a-z0-9_-]+(?:\/[a-z0-9_-]+)*\/?$/i.test(raw)||raw.length>180)throw Error('请输入站内路径，例如 /reports');
    paths.add(raw.replace(/\/$/,''));
    if(paths.size>6)throw Error('一次最多五个附加页面。');
  }
  return [...paths];
}
export const excluded=name=>/(?:^|[._-])(?:secrets?|credentials?|private|tokens?|passwords?|apikey|keystore|id_rsa)(?:[._-]|$)|\.(?:key|pem|jks|db|sqlite3?|pfx|log|dpapi|bak)(?:-.+)?$/i.test(name);
async function scan(root){
  const changes=[],graph={},errors=[];
  let size=0,count=0;
  async function walk(dir){
    for(const entry of await fs.readdir(dir,{withFileTypes:true})){
      if(entry.name.startsWith('.')||['node_modules','dist','out','coverage','build','vendor','public'].includes(entry.name)||entry.isSymbolicLink())continue;
      if(excluded(entry.name))continue;
      const file=join(dir,entry.name),name=relative(root,file);
      if(await fs.realpath(file)!==file)throw Error('路径不一致，停止索引。');
      if(entry.isDirectory()){await walk(file);continue}
      if(!entry.isFile()||!(js.test(name)||/\.(css|vue)$/.test(name))||/\.min\.|\.config\.|\.d\.ts$/.test(name))continue;
      const stat=await fs.stat(file);
      if(++count>600||stat.size>1500000||(size+=stat.size)>12000000)throw Error('源码量超过单次检查限制。');
      try{
        const source=decoder.decode(await fs.readFile(file));
        const {next,imports}=inspect(name,source);
        graph[name]=imports;
        if(next!==source){inspect(name,next);changes.push({name,source,next})}
      }catch(e){errors.push(name+' · '+e.message.slice(0,160))}
    }
  }
  await walk(root);
  return {changes,graph,errors};
}

async function port(){
  const s=createServer();
  await new Promise((ok,fail)=>s.once('error',fail).listen(0,'127.0.0.1',ok));
  const n=s.address().port;
  await new Promise(ok=>s.close(ok));
  return n;
}
const env={...process.env,NEXT_TELEMETRY_DISABLED:'1',BROWSER:'none',CI:'1'};
for(const key of Object.keys(env))if(/TOKEN|SECRET|PASSWORD|CREDENTIAL|API_KEY|JARVIS_/i.test(key))delete env[key];
export async function browserCheck(root,tool,report,label,routes,probe=null,production=false){
  const p=String(await port()),url='http://127.0.0.1:'+p;
  const target=join(root,'node_modules',tool==='next'?'next/dist/bin/next':tool==='vite'?'vite/bin/vite.js':
    tool==='vue'?'@vue/cli-service/bin/vue-cli-service.js':'react-scripts/bin/react-scripts.js');
  const args=tool==='next'?[production?'start':'dev','-H','127.0.0.1','-p',p]:tool==='react'?['start']:
    [tool==='vue'?'serve':'--strictPort','--host','127.0.0.1','--port',p];
  if(!existsSync(target))throw Error('项目缺少依赖，请在可信项目中先完成安装。');
  const run=flags=>spawn(process.execPath,[target,...flags],{cwd:root,env:{...env,HOST:'127.0.0.1',PORT:p},windowsHide:true,stdio:['ignore','pipe','pipe']});
  function track(child){
    let log='';
    const read=x=>log=(log+x.toString()).slice(-1800);
    child.stdout.on('data',read);child.stderr.on('data',read);
    child.on('error',e=>read(e.message));
    return ()=>log;
  }
  const build=run(tool==='next'&&production?['build','--webpack']:['build']),buildLog=track(build);
  const result=await new Promise(ok=>{
    const timer=setTimeout(()=>{build.kill();ok(-1)},150000);
    build.once('close',code=>{clearTimeout(timer);ok(code)});
  });
  if(result!==0)throw Error('构建未通过，以下路由均未验证：'+routes.join('、')+'\n'+buildLog());
  const child=run(args),logs=track(child);
  let browser;
  try{
    let ready=false;
    for(let i=0;i<90&&child.exitCode===null;i++){
      try{const r=await fetch(url,{signal:AbortSignal.timeout(2500),redirect:'error'});await r.body?.cancel();if(r.ok){ready=true;break}}catch{}
      await wait(400);
    }
    if(!ready)throw Error('本地开发服务未就绪\n'+logs());
    browser=await chromium.launch({channel:process.env.JARVIS_BROWSER==='msedge'?'msedge':'chrome',headless:true});
    const rows=[];
    for(const [index,path] of routes.entries())for(const width of widths){
      const page=await browser.newPage({viewport:{width,height:850},serviceWorkers:'block'});
      const errors=[];
      page.on('pageerror',e=>errors.push(e.message));
      page.on('console',m=>{if(m.type()==='error'&&!m.text().includes('Failed to load resource'))errors.push(m.text())});
      await page.route('**/*',route=>new URL(route.request().url()).origin===url?route.continue():route.abort());
      const response=await page.goto(url+path,{waitUntil:'load',timeout:40000});
      await page.waitForTimeout(900);
      if(new URL(page.url()).pathname.replace(/\/$/,'')!==path.replace(/\/$/,''))throw Error('路由被重定向，无法验证。');
      await page.keyboard.press('Tab');
      if(probe)await probe(page,path,width);
      if(!response?.ok()||errors.length||await page.locator('vite-error-overlay').count())throw Error('页面运行异常 '+errors.join(' ').slice(0,280));
      const row=await page.evaluate(()=>{
        const doc=document.documentElement;
        const visible=e=>e.getClientRects().length&&getComputedStyle(e).visibility!=='hidden';
        const elements=[...document.querySelectorAll('a,button,input,textarea,select,[role=button]')].filter(visible);
        const actions=elements.map(e=>JSON.stringify([e.localName,e.type,e.name,e.matches(':disabled,[aria-disabled=true]'),
          e.getAttribute('href'),e.getAttribute('aria-label')||e.innerText.trim().slice(0,120)||e.getAttribute('placeholder')]));
        const clipped=elements.filter(e=>{
          const b=e.getBoundingClientRect();
          return b.left< -1||b.right>doc.clientWidth+1||b.width<1||b.height<1;
        }).length;
        return {width:innerWidth,overflow:Math.max(0,doc.scrollWidth-innerWidth),controls:elements.length,actions,clipped,content:document.body.innerText.trim().length};
      });
      // Keep only local fingerprints, never print form labels or link parameters.
      row.actions=row.actions.map(s=>createHash('sha256').update(s).digest('hex'));
      if(!row.content&&!row.controls)throw Error('空白页面，无法核对。');
      rows.push({...row,path,focused:await page.evaluate(()=>document.activeElement!==document.body)});
      await page.screenshot({path:join(report,label+'-'+index+'-'+width+'.png'),animations:'disabled'});
      await page.close();
    }
    return rows;
  }finally{
    if(child.exitCode===null){
      const ended=new Promise(resolve=>child.once('close',resolve));
      child.kill();
      await Promise.race([ended,wait(3000,null,{ref:false})]);
    }
    await browser?.close();
  }
}

export function improves(a,b){
  function retained(before,after){
    const counts=new Map();
    for(const key of after.actions||[])counts.set(key,(counts.get(key)||0)+1);
    for(const key of before.actions||[]){
      if(!counts.get(key))return false;
      counts.set(key,counts.get(key)-1);
    }
    return (after.clipped??0)<=(before.clipped??0);
  }
  return a.length===b.length&&a.some((r,i)=>r.overflow>b[i].overflow)&&a.every((r,i)=>
    retained(r,b[i])&&b[i].path===r.path&&(!r.focused||b[i].focused)&&b[i].width===r.width&&b[i].overflow<=r.overflow&&b[i].controls>=r.controls&&b[i].content>=r.content);
}
async function checked(file,expected,value){
  if((await fs.lstat(file)).isSymbolicLink()||await fs.realpath(file)!==file||decoder.decode(await fs.readFile(file))!==expected)
    throw Error('文件已变化，已停止覆盖 '+file);
  const tmp=file+'.jarvis-'+randomUUID()+'.tmp';
  await fs.writeFile(tmp,value,{flag:'wx'});
  if(decoder.decode(await fs.readFile(file))!==expected)throw Error('文件已变化 '+file);
  await fs.rename(tmp,file);
}
export async function apply(root,changes,verify){
  const written=[];
  try{
    for(const c of changes){
      const file=resolve(root,c.name);
      if(!file.startsWith(root+sep))throw Error('无效项目路径。');
      await checked(file,c.source,c.next);
      written.push(c);
    }
    await verify();
    for(const c of written){
      if(decoder.decode(await fs.readFile(resolve(root,c.name)))!==c.next)
        throw Error('验证期间项目被编辑，停止写入。');
    }
  }catch(error){
    const issues=[];
    for(const c of written.reverse()){
      try{await checked(resolve(root,c.name),c.next,c.source)}catch{issues.push(c.name)}
    }
    if(issues.length)throw Error('请从备份手动恢复 '+issues.join(', '),{cause:error});
    throw Error('已撤销本次写入。'+error.message);
  }
}

async function review(){
  const io=createInterface({input:process.stdin,output:process.stdout});
  try{
    const input=process.argv[2]||await io.question('输入可信项目目录 > ');
    const root=await fs.realpath(input.trim().replace(/^"|"$/g,''));
    if(root===rootDir||rootDir.startsWith(root+sep))throw Error('请选择单独的前端项目。');
    const manifest=join(root,'package.json');
    if(await fs.realpath(manifest)!==manifest)throw Error('不读取外链配置。');
    const pkg=JSON.parse(decoder.decode(await fs.readFile(manifest)));
    const deps={...pkg.dependencies,...pkg.devDependencies};
    const tool=deps.next?'next':deps.vite?'vite':deps['@vue/cli-service']?'vue':deps['react-scripts']?'react':'';
    const {changes,graph,errors}=await scan(root);
    console.log('项目',root,'·',tool||'只读模式','· 源码',Object.keys(graph).length);
    console.log('组件依赖',graph);
    if(errors.length)throw Error(errors.join('\n'));
    for(const c of changes){
      console.log('建议修改',c.name,'SHA256',createHash('sha256').update(c.source).digest('hex'));
      const old=c.source.split('\n');
      c.next.split('\n').forEach((s,i)=>{if(old[i]!==s)console.log(i+1,s.slice(0,240))});
    }
    if(!tool)return;
    const routes=routesFor((await io.question('最多五个只读路径，逗号分隔，例如 /reports,/settings，回车仅首页 > ')).trim());
    console.log('将以 Node 运行本机依赖',tool,'build 及开发服务',tool==='next'?'dev':tool==='vite'?'--strictPort':tool==='vue'?'serve':'start',routes,'。依赖目录共享，构建可联网，不是安全沙箱。');
    if(await io.question('构建和开发服务会以当前 Windows 权限运行项目代码。仅限可信项目，输入 TEST 在本机副本测试 > ')!=='TEST')return;
    const report=join(rootDir,'.local-ai/project-runs',randomUUID()),trial=join(report,'trial');
    if(report.startsWith(root+sep))throw Error('项目目录与测试目录重叠。');
    console.log('仅本机的测试副本、截图和备份位置',report);
    await fs.mkdir(report,{recursive:true});
    let bytes=0,count=0;
    await fs.cp(root,trial,{recursive:true,filter:async file=>{
      const parts=relative(root,file).split(sep);
      if(parts.some(n=>n.startsWith('.')||['node_modules','coverage','out','dist','build'].includes(n))||
        /\.(?:pem|key|db|pfx|sqlite|log|dpapi|bak)$/i.test(file))return false;
      if(parts.some(excluded))return false;
      const stat=await fs.lstat(file);
      if(stat.isSymbolicLink())return false;
      if(++count>5000||(bytes+=stat.size)>150000000)throw Error('项目超过副本上限。');
      return true;
    }});
    await fs.symlink(join(root,'node_modules'),join(trial,'node_modules'),'junction');
    await fs.writeFile(join(report,'dependencies.json'),JSON.stringify(graph,null,2));
    try{
      const before=await browserCheck(trial,tool,report,'before',routes);
      console.table(before.map(({actions,...summary})=>summary));
      if(!before.some(r=>r.overflow)||!changes.length)return console.log('没有可验证的修复，未写入原项目。');
      let after;
      await apply(await fs.realpath(trial),changes,async()=>{
        after=await browserCheck(trial,tool,report,'after',routes);
        console.table(after.map(({actions,...summary})=>summary));
        if(!improves(before,after))throw Error('未改善或出现控件替换、裁切、焦点或内容回退。');
      });
      const gallery=routes.flatMap((route,i)=>widths.map(w=>'<h2>'+route+' · '+w+' px</h2><div><img src="before-'+i+'-'+w+'.png"><img src="after-'+i+'-'+w+'.png"></div>')).join('');
      await fs.writeFile(join(report,'compare.html'),'<!doctype html><meta charset="utf-8"><title>FRIDAY</title><style>body{font:16px system-ui;background:#111;color:white}div{display:flex;gap:1%}img{width:49%;object-fit:contain;object-position:top}</style><h1>原页面 / 修复预览</h1>'+gallery);
      console.log('打开本地对比页核对效果',pathToFileURL(join(report,'compare.html')).href);
      if(await io.question('将上述变化写回原项目？仅改固定宽度，输入 APPLY 进行备份和写入 > ')!=='APPLY')return;
      for(const c of changes){
        const file=join(report,'backup',c.name);
        await fs.mkdir(dirname(file),{recursive:true});
        await fs.writeFile(file,c.source,{flag:'wx'});
      }
      await apply(root,changes,async()=>{
        for(const c of changes)if(decoder.decode(await fs.readFile(join(root,c.name)))!==c.next)throw Error('原文件复核不一致。');
      });
      console.log('已写入并复核。请另行检查登录、交互与业务功能。');
    }finally{
      const link=join(trial,'node_modules');
      if((await fs.lstat(link)).isSymbolicLink())await fs.unlink(link);
    }
  }finally{io.close()}
}
if(process.argv[1]&&pathToFileURL(resolve(process.argv[1])).href===import.meta.url)
  review().catch(e=>{console.error(e.message);process.exitCode=1});
