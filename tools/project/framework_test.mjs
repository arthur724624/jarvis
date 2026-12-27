// Synthetic sources only. No package installation, downloaded assets or user code.
import {inspect,apply,browserCheck,routesFor,improves} from './review.mjs';
import {fileURLToPath} from 'node:url';
import {join,dirname} from 'node:path';
import {tmpdir} from 'node:os';
import * as fs from 'node:fs/promises';
import assert from 'node:assert/strict';

const framework=process.argv[2];
assert(['react','next'].includes(framework));
const deps=fileURLToPath(new URL('../../.local-ai/round3-frameworks/node_modules/',import.meta.url));
const temp=await fs.realpath(tmpdir());
const root=await fs.realpath(await fs.mkdtemp(join(temp,'jarvis-framework-')));
const next=framework==='next';
const tool=next?'next':'vite';
const app=`import React,{useState} from "react";
export default function Task(){
 const [done,set]=useState(false);
 return <main style={{width:940,padding:16}}><button onClick={()=>set(!done)}>Complete</button>
 <output>{done?'Done':'Pending'}</output>
 <a download="tasks.txt" href={"data:text/plain,"+(done?'done':'pending')}>Export</a></main>
}`;
async function probe(page){
  await page.locator('button').click();
  assert.equal(await page.locator('output').textContent(),'Done');
  const download=page.waitForEvent('download',{timeout:5000});
  await page.locator('a[download]').click();
  const file=await download;
  assert.equal(await fs.readFile(await file.path(),'utf8'),'done');
  await file.delete();
}
try{
  const dest=join(root,'node_modules');
  if(next){
    await fs.cp(deps,dest,{recursive:true,dereference:true});
    await fs.mkdir(join(root,'pages'));
    await fs.writeFile(join(root,'package.json'),'{"private":true}');
    await fs.writeFile(join(root,'next.config.js'),'module.exports={experimental:{cpus:1}}');
    await fs.writeFile(join(root,'pages/index.jsx'),"export {default} from '../task'");
    await fs.writeFile(join(root,'pages/reports.jsx'),"export {default} from '../task'");
  }else{
    const vite=fileURLToPath(new URL('../../.local-ai/round2-vite/node_modules/',import.meta.url));
    await fs.cp(vite,dest,{recursive:true,dereference:true});
    for(const name of ['react','react-dom','scheduler'])await fs.cp(join(deps,name),join(dest,name),{recursive:true});
    await fs.writeFile(join(root,'index.html'),'<div id="app"></div><script type="module" src="/app.jsx"></script>');
    await fs.writeFile(join(root,'app.jsx'),"import React from 'react';import {createRoot} from 'react-dom/client';import Task from './task';createRoot(document.getElementById('app')).render(<Task/>);");
  }
  const name='task.jsx',path=join(root,name);
  await fs.writeFile(path,app);
  const run=label=>browserCheck(root,tool,root,label,routesFor('/reports'),probe,true);
  const before=await run('before');
  const fixed=inspect(name,app).next;
  assert.notEqual(fixed,app);
  await apply(root,[{name,source:app,next:fixed}],async()=>{
    const after=await run('after');
    assert(improves(before,after)&&after.every(r=>!r.overflow));
    console.log(framework,before.map(r=>r.overflow),after.map(r=>r.overflow));
  });
  assert.equal(inspect(name,fixed).next,fixed);
  await assert.rejects(apply(root,[{name,source:fixed,next:fixed+'\ninvalid'}],async()=>{throw Error('second failed')}),/second failed/);
  assert.equal(await fs.readFile(path,'utf8'),fixed);
  if(!next){
    await fs.writeFile(path,'export default function ( {');
    await assert.rejects(run('broken'),/构建未通过.*未验证.*reports/);
    console.log('failed build reports unverified routes OK');
  }
  console.log(framework,'export, interaction, repeated edit and rollback OK');
}finally{
  if(dirname(root)===temp&&root.startsWith(join(temp,'jarvis-framework-')))
    await fs.rm(root,{recursive:true,maxRetries:4});
}
