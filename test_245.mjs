import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {reminder} from './commands.js';
process.env.TZ='Asia/Kuala_Lumpur';
const cases=JSON.parse(readFileSync(new URL('./time245.json',import.meta.url)));
cases.push(...JSON.parse(readFileSync(new URL('./time246.json',import.meta.url))));
for(const c of cases){
 const r=reminder(c.text,new Date(c.now));
 assert.equal(r?.due??null,c.expected_due?Date.parse(c.expected_due)/1000:null,c.id);
 if(r?.due)assert.equal(r.title,c.expected_title,c.id);
}
console.log('Time vectors',cases.length);

import {holdKey,interruption,finalPacket} from './assistants.js';
const key={ctrlKey:true,code:'Space'};
assert.ok(holdKey(key));
for(const field of ['isComposing','repeat','altKey','shiftKey','metaKey'])assert.ok(!holdKey({...key,[field]:true}));
assert.equal(holdKey({...key,keyCode:229}),false);
assert.equal(holdKey(key,'off'),false);
assert.ok(holdKey({code:'F8'},'F8'));
const oneIndex=finalPacket();
assert.ok(oneIndex(0,'没有唤醒'));
assert.ok(oneIndex(0,'Hey Friday'));
assert.equal(oneIndex(0,'Hey Friday'),false);
const accept=finalPacket();
for(let i=0;i<30;i++){
  assert.equal(interruption('停，改成四分钟英文稿'),'改成四分钟英文稿');
  assert.ok(accept(i));assert.equal(accept(i),false);assert.equal(accept(i-1),false);
}

import {region} from './vision.js';
assert.equal(region([0,0,100,100,0],800,600),null);
assert.equal(region([0,0,100,100],Infinity,600),null);
