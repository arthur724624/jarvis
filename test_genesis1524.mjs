import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {reminder} from './commands.js';
const now=new Date(2026,11,28,20);
const cases=JSON.parse(readFileSync(new URL('./intent_cases.json',import.meta.url)));
for(const [text,minutes] of cases)
  assert.equal(reminder(text,now)?.due??null,minutes===null?null:+now/1000+minutes*60,text);
console.log('Shared vectors',cases.length);

import {safeSpeech,interruption} from './assistants.js';
assert.equal(interruption('停，刚才那份改成英文'),'刚才那份改成英文');
assert.equal(interruption('不要停止播放'),'');
assert.equal(safeSpeech('您的验证码 123456'),'');
assert.equal(safeSpeech('See https://example.com/test'),'See ');

import {region,safeLine} from './vision.js';
for(const dpi of [1.25,1.5]){
  assert.deepEqual(region([20,10,80,90],800*dpi,400*dpi),[160*dpi,40*dpi,480*dpi,320*dpi]);
}
assert.equal(region([20,10,15,90],800,400),null);
assert.ok(!safeLine('密码 secret').includes('secret'));
assert.equal(safeLine('error at line 4'),'error at line 4');

import {handFilter} from './space.js';
const geometry=(x,extra={})=>({tracked:true,size:.16,x,y:.4,side:'Left',pinch:true,...extra});
for(const mirror of [true,false]){
  const filter=handFilter(),pos=x=>geometry(mirror?1-x:x);
  for(let t=0;t<=400;t+=80)assert.equal(filter(pos(.5+Math.sin(t)*.001),t),undefined);
  assert.equal(Math.sign(filter(pos(.56),480).move[0]),mirror?-1:1);
  let t=480;
  for(const bad of [null,geometry(.56,{size:.01}),geometry(.6,{side:'Right'}),geometry(.7,{palm:true}),geometry(1.1)]){
    assert.equal(filter(bad,t+=80),undefined);
    assert.equal(filter(pos(.56),t+=80),undefined);
  }
  assert.equal(filter(pos(.65),t+500),undefined);
}
console.log('Hand geometry, jitter, mirrored motion, track loss and conflicts OK');
