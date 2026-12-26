/** Run only the fixture below with locally provisioned Vite. No package scripts. */
import {inspect,apply,browserCheck,routesFor,improves} from './review.mjs';
import {fileURLToPath} from 'node:url';
import {join,dirname} from 'node:path';
import {tmpdir} from 'node:os';
import * as fs from 'node:fs/promises';
import assert from 'node:assert/strict';

const deps=fileURLToPath(new URL('../../.local-ai/round2-vite/node_modules/',import.meta.url));
await fs.access(join(deps,'vite/bin/vite.js'));
const temp=await fs.realpath(tmpdir());
const root=await fs.realpath(await fs.mkdtemp(join(temp,'jarvis-vite-')));
const name='layout.css',source='body{margin:0}.report{width:820px;padding:12px}';
const routes=routesFor('/reports');
const probe=async page=>{
  assert.equal(await page.evaluate(()=>document.activeElement.tagName),'BUTTON');
  await page.keyboard.press('Enter');
  assert.equal(await page.locator('output').textContent(),'1');
  await page.locator('button').click();
  assert.equal(await page.locator('output').textContent(),'2');
};
try{
  await fs.cp(deps,join(root,'node_modules'),{recursive:true,dereference:true});
  await fs.writeFile(join(root,'index.html'),'<main><button>Count</button><output>0</output></main><script type="module" src="/app.js"></script>');
  await fs.writeFile(join(root,'app.js'),"import './layout.css';if(location.pathname==='/reports')document.querySelector('main').className='report';document.querySelector('button').onclick=()=>document.querySelector('output').textContent++;");
  await fs.writeFile(join(root,name),source);
  const run=label=>browserCheck(root,'vite',root,label,routes,probe);
  const old=await run('before');
  assert(old.some(r=>r.path==='/reports'&&r.overflow>0));
  assert(old.every(r=>r.path!=='/'||!r.overflow));
  const change={name,source,next:inspect(name,source).next};
  await assert.rejects(apply(root,[change],async()=>{throw Error('verification failed')}),/verification failed/);
  assert.equal(await fs.readFile(join(root,name),'utf8'),source);
  await apply(root,[change],async()=>{
    const fresh=await run('after');
    console.table(old.map((r,i)=>({path:r.path,width:r.width,before:r.overflow,after:fresh[i].overflow})));
    assert(improves(old,fresh)&&fresh.every(r=>!r.overflow));
  });
}finally{
  if(dirname(root)===temp&&root.startsWith(join(temp,'jarvis-vite-')))
    await fs.rm(root,{recursive:true,maxRetries:4});
}
