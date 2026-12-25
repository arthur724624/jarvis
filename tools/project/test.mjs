import assert from 'node:assert/strict';
import {inspect,apply,improves} from './review.mjs';
import {mkdtemp,writeFile,readFile,realpath,unlink,rmdir} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
const source='import Demo from "./Demo"; const X=()=> <main style={{width:900}}><Demo/></main>';
for(const name of ['main.jsx','main.tsx']){
  const result=inspect(name,source);
  assert.deepEqual(result.imports,['./Demo']);
  assert.match(result.next,/maxWidth/);
  assert.equal(inspect(name,result.next).next,result.next);
}
const vue=inspect('app.vue','<script setup>import Card from "./card.vue"</script><template><Card /></template><style>.box{width:1200px}</style>');
assert.deepEqual(vue.imports,['./card.vue']);
assert.match(vue.next,/max-width/);
assert.throws(()=>inspect('invalid.jsx','const X = <main>'));
const before=[{width:390,controls:2,content:40,overflow:720}];
assert(improves(before,[{...before[0],overflow:0}]));
assert(!improves(before,[{...before[0],overflow:0,controls:1}]));
const root=await realpath(await mkdtemp(join(tmpdir(),'jarvis-test-')));
const file=join(root,'demo.tsx'),change={name:'demo.tsx',source,next:inspect('demo.tsx',source).next};
try{
  await writeFile(file,source);
  await assert.rejects(apply(root,[change],async()=>{throw Error('failed check')}));
  assert.equal(await readFile(file,'utf8'),source);
  await apply(root,[change],async()=>{});
  assert.equal(await readFile(file,'utf8'),change.next);
  await assert.rejects(apply(root,[change],async()=>{}));
  assert.equal(await readFile(file,'utf8'),change.next);
}finally{await unlink(file);await rmdir(root)}
console.log('Project checks passed.');
