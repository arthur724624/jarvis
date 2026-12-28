// A fresh offline context, the real sandboxed panel and a deterministic empty frame.
// No HTTP server, cache, camera, microphone, or unverified script sources.
import {chromium} from './project/node_modules/playwright-core/index.mjs';
import {readFile,realpath} from 'node:fs/promises';
import {fileURLToPath} from 'node:url';
import {createHash} from 'node:crypto';
import assert from 'node:assert/strict';
import path from 'node:path';

const root=fileURLToPath(new URL('../',import.meta.url));
const base=path.join(root,'.local-ai','gestures');
async function checked(file){
  assert.equal(await realpath(file),file);
  return readFile(file);
}
const tag=String(await checked(path.join(base,'current')));
assert.match(tag,/^[0-9a-f]{32}$/);
const bytes=await checked(path.join(base,tag,'manifest.json'));
const sha=b=>createHash('sha256').update(b).digest('hex');
assert.equal(sha(bytes),'991f462f21a2b09b7fa601384f2678546d7de3a4ad27975f80ee94d56e57b63f');
const manifest=JSON.parse(bytes),files=new Map();
for(const [key,value] of Object.entries(manifest)){
  if(['license','version'].includes(key))continue;
  const b=await checked(path.join(base,tag,key));
  assert.equal(sha(b),value);
  files.set('/gesture-assets/'+key,b);
}
for(const page of ['gestures.html','gestures.js'])files.set('/'+page,await checked(path.join(root,page)));
const origin='http://127.0.0.1:49761';
const browser=await chromium.launch({channel:'chrome',headless:true});
try{
  for(const simd of [true,false]){
    const context=await browser.newContext({offline:true,serviceWorkers:'block',permissions:[]});
    const p=await context.newPage(),external=[],errors=[],fetched=[];
    p.on('pageerror',e=>errors.push(e.message));
    p.on('console',m=>{if(m.type()==='error')console.log(m.text().slice(0,200))});
    await context.route('**/*',async r=>{
      const url=new URL(r.request().url()),name=url.pathname;
      if(url.origin!==origin){external.push(url.origin);return r.abort()}
      if(name==='/')return r.fulfill({contentType:'text/html',body:'<!doctype html><title>Offline</title>'});
      if(!files.has(name))return r.abort();
      fetched.push(name);
      const headers=name==='/gestures.html'?{'Content-Security-Policy':"sandbox allow-scripts; frame-ancestors 'self'; base-uri 'none'; form-action 'none'"}:
        name.startsWith('/gesture-assets/')?{'Access-Control-Allow-Origin':'null'}:{};
      await r.fulfill({headers,body:files.get(name),contentType:name.endsWith('.html')?'text/html; charset=utf-8':
        name.endsWith('js')?'text/javascript':name.endsWith('.wasm')?'application/wasm':'application/octet-stream'});
    });
    await p.goto(origin+'/');
    const result=await p.evaluate(async simd=>{
      if(navigator.onLine)throw Error('Browser is not offline');
      return new Promise((resolve,reject)=>{
        const frame=document.createElement('iframe');
        frame.sandbox='allow-scripts';
        const timer=setTimeout(()=>reject(Error('Model timeout')),25000);
        window.onmessage=async e=>{
          if(e.source!==frame.contentWindow||e.origin!=='null')return;
          if(e.data.ready){
            const c=document.createElement('canvas');c.width=400;c.height=300;
            const ctx=c.getContext('2d');ctx.fillStyle='#aaa';ctx.fillRect(0,0,400,300);
            const bitmap=await createImageBitmap(c);
            frame.contentWindow.postMessage(bitmap,'*',[bitmap]);
          }else{
            clearTimeout(timer);frame.remove();resolve(e.data);
          }
        };
        frame.src='/gestures.html'+(simd?'':'#nosimd');document.body.append(frame);
      });
    },simd);
    console.log(JSON.stringify({simd,fetched,external,errors,result}));
    assert.equal(result.label,'手势就绪');
    assert.equal(result.point,null);assert.equal(result.op,'');
    assert.ok(fetched.includes('/gesture-assets/wasm/vision_wasm_'+(simd?'':'nosimd_')+'internal.wasm'));
    assert.deepEqual(external,[]);assert.deepEqual(errors,[]);
    await context.close();
  }
}finally{await browser.close()}
