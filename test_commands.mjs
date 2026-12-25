import assert from 'node:assert/strict';
import {stripWake,switchRequest,chooseVoice,performanceReport,toolRequest} from './assistants.js';
for(const command of ['帮我检查为什么电脑这么慢','电脑为什么这么慢？','性能分析','检查一下我的电脑性能','我的电脑最近很卡','why is my laptop so slow?']){
  assert.equal(toolRequest(command),'performance',command);
}
for(const command of ['不要分析电脑性能','提醒我检查电脑性能','记住我的电脑很卡','分析电脑性能并打开记事本','为什么电脑慢会导致这个报错','告诉我什么是性能分析']){
  assert.equal(toolRequest(command),undefined,command);
}
assert.equal(toolRequest('编程与 Debug'),'debug');
assert.equal(toolRequest('故障诊断'),'diagnostics');
assert.equal(toolRequest('分析一下Excel表格'),'table');
assert.equal(switchRequest('Jarvis, switch to Friday.'),'friday');
assert.equal(switchRequest('Friday, switch back to Jarvis!'),'jarvis');
assert.equal(switchRequest('切换到 FRIDAY 模式'),'friday');
assert.equal(switchRequest('弗莱迪，切换回贾维斯。'),'jarvis');
assert.equal(switchRequest('别切换到 Friday'),undefined);
assert.equal(stripWake('Friday meeting','friday'),'Friday meeting');
assert.equal(stripWake('星期五下午3点提醒我交报告','friday'),'星期五下午3点提醒我交报告');
assert.equal(stripWake('Friday，故障诊断','friday'),'故障诊断');
const voices=[{name:'Kangkang',lang:'zh-CN',localService:true},{name:'Xiaoxiao',lang:'zh-CN',localService:false},{name:'Huihui',lang:'zh-CN',localService:true}];
assert.equal(chooseVoice(voices,'friday',true,true).name,'Huihui');
assert.equal(chooseVoice(voices,'jarvis',true,true).name,'Kangkang');
assert.equal(chooseVoice(voices,'friday',false,true),undefined);
assert.match(performanceReport({cpu:91,disk:97},[[1000,99],[13000,91]]),/平均 95%，峰值 99%.*磁盘空间紧张/s);
import {commands,reminder,calendar} from './commands.js';
import {parseDesktop,matches,emergency} from './desktop.js';
assert.deepEqual(parseDesktop('打开计算器并最大化'),{type:'launch',query:'计算器',verb:'maximize'});
assert.deepEqual(parseDesktop('打开 Discord 和 Word'),{type:'multiple',items:['Discord','Word']});
assert.equal(parseDesktop('打开 Word 起草 学习计划').generate,true);
assert.equal(parseDesktop('打开记事本并输入 明天交报告。').text,'明天交报告。');
assert.equal(parseDesktop('open Notepad and type hello').text,'hello');
assert.equal(parseDesktop('打开浏览器并搜索 Kuala Lumpur').query,'Kuala Lumpur');
assert.equal(parseDesktop('打开计算器然后点击 Seven').filter,'Seven');
assert.equal(parseDesktop('不要打开 Discord'),null);
assert.equal(parseDesktop('do not open Word'),null);
assert.equal(parseDesktop('打开Discord然后不要打开Word'),null);
assert.equal(matches([{name:'Word'},{name:'WordPad'}],'Word').length,1);
assert.equal(matches([{name:'Visual Studio Code'}],'VS Code').length,1);
assert.equal(matches([{name:'Google Chrome'}],'谷歌浏览器').length,1);
assert(emergency('stop everything.'));
assert(emergency('紧急停止'));
for(const s of ['不要打开YouTube','do not open YouTube','Jarvis, open WBLE and check my assignments','别打开 VS Code','打开WBLE但是不要打开Portal','open YouTube and delete files','constructor']){
  assert.equal(commands(s),null,s);
}
assert.deepEqual(commands('打开 WBLE 和 VS Code'),['wble','vscode']);
assert.deepEqual(commands('Jarvis, open YouTube Music and open the UTAR Portal.'),['music','portal']);
assert.deepEqual(commands('open the vs code'),['vscode']);
const now=new Date(2026,11,1,14,0);
assert.equal(reminder('明天下午3点提醒我交报告',now).due,+new Date(2026,11,2,15,0)/1000);
assert.equal(reminder('5分钟后提醒我休息',now).due,+now/1000+300);
assert.equal(reminder('remind me in 2 hours to study',now).due,+now/1000+7200);
assert.equal(calendar('BEGIN:VEVENT\r\nDTSTART:20990101T090000Z\r\nSUMMARY:Lecture\r\nEND:VEVENT').items.length,1);
console.log('Command checks passed.');
