// Only geometry is persisted. Every panel renders text from a scoped, local snapshot.
const titles=['任务图','资料','对话','系统诊断','项目预览'];
const presets={
  学习:[[0,0,46,63],[47,0,53,63],[0,64,65,36],[66,64,34,36]],
  开发:[[0,0,35,62],null,[0,63,55,37],[56,63,44,37],[36,0,64,62]],
  专注:[[0,0,53,100],[54,0,46,100]]
};
const fit=(n,lo,hi)=>Math.max(lo,Math.min(n,hi));
export function layoutFor(data){
  return titles.map((_,i)=>{
    const row=data?.[i];
    if(!Array.isArray(row)||row.length!==4||!row.every(Number.isFinite))return null;
    const w=fit(row[2],23,100),h=fit(row[3],23,100);
    return [fit(row[0],0,100-w),fit(row[1],0,100-h),w,h];
  });
}

// The local detector only exposes a pass/fail geometry gate. Older producers supplied scores.
function trackable(p){
  if(!p||![p.x,p.y].every(n=>Number.isFinite(n)&&n>=0&&n<=1))return false;
  if(p.tracked!==undefined)return p.tracked===true&&Number.isFinite(p.size)&&p.size>.055&&p.size<.65;
  return Number.isFinite(p.score)&&p.score>=.8&&p.score<=1;
}
export function handFilter(){
  let start,prev,until=0;
  return (point,t)=>{
    if(!trackable(point)||point.palm||!Number.isFinite(t)){
      start=prev=null;return;
    }
    const p={...point,t};
    if(!start||t<=prev.t||t-prev.t>280||prev.side!==p.side||prev.pinch!==p.pinch){start=prev=p;return}
    if(t<until||t-start.t<320){prev=p;return}
    if(p.pinch){
      const x=p.x-prev.x,y=p.y-prev.y;
      if(Math.hypot(x,y)<.012){prev.t=t;return}
      prev=p;
      if(Math.hypot(x,y)<.18)return {move:[x*100,y*100]};
      start=null;return;
    }
    prev=p;
    if(Math.abs(p.x-start.x)>.23&&Math.abs(p.y-start.y)<.14){
      const step=Math.sign(p.x-start.x);until=t+850;start=null;return {step};
    }
  };
}

export function spaceDesk({$,course,dialog,node,button,close,flights,project,session,stats,gesturing,stopCamera,audit}){
  let dispose,hand;
  function open(){
    dispose?.();
    const scope=project(),plan=flights.snapshot(),key='jarvis.space.1.'+encodeURIComponent(scope);
    const box=dialog('空间工作台'),modal=$('modal'),board=node('div','','spaceBoard');
    const bar=node('div','','spaceBar'),tabs=node('div','','spaceBar'),info=node('small',scope||'本次会话 · 未选项目');
    modal.classList.add('wideSpace');
    box.append(bar,tabs,board);
    let layout=layoutFor(presets.学习),active=0,selected=plan?.index??0,pinned=-1,filter=handFilter();
    try{
      const saved=layoutFor(JSON.parse(localStorage.getItem(key)));
      if(saved.some(Boolean))layout=saved;
    }catch{}
    const panes=[],buttons=[],bodies=[],evidence=[];
    const save=()=>{try{localStorage.setItem(key,JSON.stringify(layout))}catch{info.textContent='布局仅此会话有效'}};
    const narrow=()=>board.clientWidth<760;
    function paint(){
      const w=board.clientWidth,h=board.clientHeight;
      if(!w||!h)return;
      panes.forEach((pane,i)=>{
        const row=layout[i];
        pane.hidden=!row||narrow()&&active!==i;
        buttons[i].setAttribute('aria-pressed',String(active===i));
        buttons[i].classList.toggle('folded',!row);
        if(pane.hidden)return;
        const [x,y,a,b]=narrow()?[0,0,100,100]:row;
        const width=fit(a*w/100,Math.min(216,w),w),height=fit(b*h/100,Math.min(130,h),h);
        Object.assign(pane.style,{width:width+'px',height:height+'px',
          left:fit(x*w/100,0,w-width)+'px',top:fit(y*h/100,0,h-height)+'px',zIndex:pinned===i?3:i===active?2:1});
      });
    }
    function select(i){
      layout[i]??=[8+i*5,8+i*4,55,55];active=i;paint();save();
    }
    function arrange(i,dx,dy,grow=false,base=layout[i]){
      if(narrow()||!base)return;
      const [x,y,w,h]=base,snap=n=>Math.abs(n-Math.round(n/5)*5)<.8?Math.round(n/5)*5:n;
      layout[i]=grow?[x,y,fit(snap(w+dx),23,100-x),fit(snap(h+dy),23,100-y)]:
        [fit(snap(x+dx),0,100-w),fit(snap(y+dy),0,100-h),w,h];
      paint();
    }
    function movable(el,i,grow){
      el.onpointerdown=e=>{
        if(e.button!==0||narrow())return;
        select(i);const base=layout[i];el.setPointerCapture(e.pointerId);
        el.onpointermove=m=>arrange(i,(m.clientX-e.clientX)*100/board.clientWidth,(m.clientY-e.clientY)*100/board.clientHeight,grow,base);
        el.onlostpointercapture=()=>{el.onpointermove=null;save()};
      };
      el.onkeydown=e=>{
        const delta={ArrowLeft:[-2,0],ArrowRight:[2,0],ArrowUp:[0,-2],ArrowDown:[0,2]}[e.key];
        if(delta){e.preventDefault();select(i);arrange(i,...delta,grow||e.shiftKey);save()}
      };
    }
    function reset(name){
      pinned=-1;layout=layoutFor(presets[name]);active=0;
      board.querySelectorAll('.pin').forEach(b=>b.setAttribute('aria-pressed','false'));paint();save();
    }
    for(const name of Object.keys(presets))bar.append(button(name,()=>reset(name)));
    bar.append(button('重置布局',()=>reset('学习')),button('返回对话',close),info);
    titles.forEach((title,i)=>{
      const tab=button(title,()=>select(i));buttons.push(tab);tabs.append(tab);
      const pane=node('section','','spacePane'),head=node('div','','spaceHead'),body=node('div','','spaceBody');
      const move=node('button',title,'move'),size=node('button','↘','size');
      move.title='拖动或方向键移动，Shift + 方向键缩放';size.setAttribute('aria-label','缩放'+title);
      movable(move,i,false);movable(size,i,true);
      const pin=button('置顶',()=>{
        pinned=pinned===i?-1:i;
        board.querySelectorAll('.pin').forEach((b,k)=>b.setAttribute('aria-pressed',String(k===pinned)));paint();
      },'pin');
      const hide=button('收起',()=>{
        if(layout.filter(Boolean).length===1)return;
        layout[i]=null;select(layout.findIndex(Boolean));buttons[i].focus();
      });
      head.append(move,pin,hide);pane.append(head,body,size);
      pane.addEventListener('pointerdown',()=>{active=i;paint()});
      panes.push(pane);bodies.push(body);board.append(pane);
    });
    function showStep(i){
      selected=i;
      const [tasks,refs]=bodies;
      tasks.replaceChildren();
      if(plan){
        tasks.append(node('strong',plan.plan.goal),node('small',plan.layout?'已试排':'排程未核实'));
        plan.plan.steps.forEach((step,k)=>{
          const label=(k+1)+' · '+step.title+'　'+step.minutes+' 分';
          const b=button(label,()=>{showStep(k);if(narrow())select(1)},'spaceStep');
          b.setAttribute('aria-pressed',String(k===i));tasks.append(b);
          if(i===k){
            tasks.append(node('p','前置 '+(step.after.map(n=>n+1).join('、')||'无')+' · '+step.check));
            if(plan.review)tasks.append(node('p','整份计划复核 · '+(plan.review.basis?'模型建议，请对照评分表原文 · ':'')+plan.review.risk+' / '+plan.review.test));
          }
        });
      }
      tasks.append(button('进入指挥舱',()=>flights.open(),'secondary'));
      refs.replaceChildren();
      const ref=plan?.reference;
      if(ref){
        refs.append(node('small',ref.title+' · v'+ref.version.slice(0,8)));
        const step=plan.plan.steps[i];
        const terms=(step.title+step.check).match(/[\u3400-\u9fff]{2}|[A-Za-z]{3,}/g)||[];
        for(const q of ref.quotes){
          const linked=evidence[i]?.includes(q)||terms.some(t=>q.body.includes(t));
          if(linked)refs.append(node('strong',q.location),node('p',q.body));
          else refs.append(button('关联本步 · '+q.location+' · '+q.body.slice(0,24),()=>{
            (evidence[i]??=[]).push(q);showStep(i);
          },'secondary'));
        }
      }else refs.append(node('p','从知识库选择「用于汇报计划」后可关联原文。'));
      refs.append(button('打开知识库',()=>$('library').click(),'secondary'));
    }
    showStep(selected);
    if(course?.snapshot()){
      const display=async only=>{
        const d=await course.validated();
        if(!board.isConnected)return;
        if(!d){info.textContent='草稿或资料版本已失效，请重新检查。';return}
        const r=d.report;
        const docs=[r.rubric,r.pages.map(p=>p.location+' · '+p.seconds+' s\n'+(p.speech||'待补')).join('\n\n'),
          r.review?.text||'尚未完成 FRIDAY 复核。\n'+r.pages.flatMap(p=>p.needs.map(n=>p.location+' · '+n)).join('\n')];
        if(only&&!confirm('演示仅显示英文稿。请先确认内容可公开，使用窗口分享。'))return;
        for(let i=0;i<5;i++){
          bodies[i].replaceChildren();
          const title=['评分表','英文稿','复核'][i]||'';
          buttons[i].textContent=title;
          buttons[i].hidden=i>2||only&&i!==1;
          panes[i].querySelector('.move').textContent=title;
          if(!buttons[i].hidden)bodies[i].append(node('small','v'+d.revision),node('p',docs[i]));
        }
        if(only){info.textContent='演示 · 仅讲稿';hand=null;if(gesturing())stopCamera()}
        bar.replaceChildren(button('返回对话',close),info);
        layout=layoutFor(only?[null,[0,0,100,100]]:[[0,0,32,100],[33,0,34,100],[68,0,32,100]]);
        active=1;pinned=-1;paint();
      };
      bar.append(button('汇报并排',()=>display(false)),button('演示讲稿',()=>display(true)));
    }
    const history=session().slice(-12);
    for(const line of history)bodies[2].append(node('small',line.role==='user'?'你':line.name),node('p',line.content));
    if(!history.length)bodies[2].append(node('p','当前角色暂无对话。'));
    bodies[2].append(button('继续对话',()=>{close();$('message').focus()}));
    const metrics=['cpu','ram','gpu','disk'].map(k=>[k,node('p')]);
    bodies[3].append(...metrics.map(([,row])=>row),button('响应诊断',()=>$('engineMore').click(),'secondary'));
    const update=()=>{
      const s=stats();
      for(const [k,row] of metrics){
        const label=k.toUpperCase()+'　'+(s[k]==null?'暂无采样':s[k]+'%');
        if(row.textContent!==label)row.textContent=label;
      }
    };
    update();
    const file=node('input'),preview=node('pre');
    file.type='file';file.accept='.txt,.md,.js,.css,.html,.json,.py,.tsx,.jsx,.vue';
    file.onchange=async()=>{
      const item=file.files[0];preview.textContent='';
      if(!item)return;
      if(item.size>524288)return void(preview.textContent='仅支持 512 KiB 内文本文件。');
      const text=await item.text();
      if(board.isConnected&&project()===scope&&item===file.files[0])
        preview.textContent=item.name+' · '+new Date(item.lastModified).toLocaleString()+'\n'+text;
    };
    bodies[4].append(node('p','只读文本，不运行脚本。'),file,preview,button('检查网页项目',()=>audit('检查网页布局'),'secondary'));
    const observer=new ResizeObserver(paint);observer.observe(board);
    const clock=setInterval(()=>{if(board.isConnected&&!document.hidden)update()},4000);
    const sensor=gesturing();
    if(sensor){
      const hint=node('small','手势已启用 · 张掌暂停');
      bar.append(button('校准手势',()=>{filter=handFilter();hint.textContent='请将单手放在中央停留 1 秒';anchor=lastFrame=0;calibrate=true}),
        button('停止摄像头',()=>{stopCamera();hint.textContent='摄像头已停止'}),hint);
      const side=node('select'),mirror=node('input'),sensitivity=node('input');
      for(const [v,t] of [['','双侧择一'],['Left','左手'],['Right','右手']])side.add(new Option(t,v));
      mirror.type='checkbox';mirror.checked=true;sensitivity.type='range';sensitivity.min=50;sensitivity.max=150;sensitivity.value=100;
      for(const [e,t] of [[side,'惯用手'],[mirror,'镜像'],[sensitivity,'移动灵敏度']]){
        const l=node('label',t);l.append(e);bar.append(l);e.onchange=()=>{filter=handFilter();anchor=lastFrame=0};
      }
      let calibrate=false,anchor=0,lastFrame=0;
      hand=point=>{
        if(side.value&&point?.side!==side.value)point=null;
        if(point&&!mirror.checked)point={...point,x:1-point.x};
        if(calibrate){
          const now=performance.now();
          if(now-lastFrame>280)anchor=0;
          lastFrame=now;
          if(!trackable(point)||Math.abs(point.x-.5)>.16||Math.abs(point.y-.5)>.16)anchor=0;
          else if(!anchor)anchor=now;
          else if(now-anchor>=1000){calibrate=false;hint.textContent='已校准 · 捏合拖动，挥手切换'}
          return;
        }
        const a=filter(point,performance.now());
        if(a?.move){arrange(active,...a.move.map(n=>n*sensitivity.value/100));save()}
        if(a?.step)select((active+a.step+titles.length)%titles.length);
      };
    }else bar.append(node('small','手势关闭 · 需要在视觉中授权并加载模型'));
    dispose=()=>{
      clearInterval(clock);observer.disconnect();hand=null;
      if(sensor)stopCamera();
      file.value='';preview.textContent='';board.replaceChildren();
      modal.classList.remove('wideSpace');dispose=null;
    };
    if(!layout[active])active=layout.findIndex(Boolean);
    paint();
  }
  return {open,exit:()=>dispose?.(),gesture:p=>hand?.(p)};
}
