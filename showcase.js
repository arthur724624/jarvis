'use strict';
const el=id=>document.getElementById(id);
let phase,clock,start;
const first={name:'程序设计',start:540,end:630};
const second={name:'数据库',start:600,end:660};
const alternatives=[600,615,660,720];
const at=t=>String(Math.floor(t/60)).padStart(2,'0')+':'+String(t%60).padStart(2,'0');
const range=c=>at(c.start)+'–'+at(c.end)+' '+c.name;
const overlap=c=>Math.max(0,Math.min(first.end,c.end)-Math.max(first.start,c.start));
const replacement=alternatives.map(start=>({...second,start,end:start+second.end-second.start})).find(c=>!overlap(c));
function show(n){
  phase=n;
  const [title,line,action]=[
    ['待命','只运行本页的排课规则，不连接助手或麦克风。','开始演示'],
    ['模拟唤醒','Hey Jarvis，帮我检查明天的课表。','分配任务'],
    ['JARVIS 排课，FRIDAY 检查',range(first)+' · '+range(second),'核对时间'],
    ['两门课重叠 '+overlap(second)+' 分钟','可调整为 '+range(replacement)+'。等待确认。','确认重排'],
    ['重排完成',range(first)+' · '+range(replacement)+'。间隔 '+(replacement.start-first.end)+' 分钟。','返回待命']
  ][phase];
  el('step').textContent=title;el('detail').textContent=line;el('advance').textContent=action;
}
function reset(){clearInterval(clock);show(0);el('timer').textContent='60 秒'}
el('advance').onclick=()=>{
  if(phase===4)return reset();
  if(!phase){
    start=performance.now();
    clock=setInterval(()=>{
      const t=(performance.now()-start)/1000;
      if(t>=60)return reset();
      el('timer').textContent=Math.ceil(60-t)+' 秒';
      if(phase===1&&t>=7)show(2);
      if(phase===2&&t>=16)show(3);
    },250);
  }
  show(phase+1);
};
el('cancel').onclick=reset;
addEventListener('keydown',e=>{if(e.key==='Escape')reset()});
addEventListener('pagehide',reset);reset();
