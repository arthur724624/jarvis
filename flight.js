import {download} from './transfer.js';
import {coach,dial,report} from './focus.js';
import {timeNumber} from './commands.js';

const templates=[
  ['课程汇报','完成课程项目汇报',[
    ['确认评分要求',10,'列出每一项评分标准和分值'],
    ['整理关键证据',25,'每个结论都有可核对的来源',0],
    ['设计讲述顺序',15,'用一句话说明开头、论证和结尾',0],
    ['制作演示稿',35,'图表有单位，引用可追溯',1,2],
    ['计时彩排',15,'完整讲一遍，记录用时并修正超时部分',3]]],
  ['开发与验收','交付一个可演示的应用',[
    ['确定核心流程',10,'写下一条成功路径和失败条件'],
    ['准备测试数据',15,'包含正常、空值和边界样本',0],
    ['实现主流程',45,'能从输入走到预期结果',0],
    ['验证并修复',30,'用三类样本复测并记录结果',1,2],
    ['整理交付说明',10,'列出启动方法、已知问题和回退方法',3]]],
  ['复习考试','完成一轮考试复习',[
    ['限时摸底',15,'不查资料独立完成一组样题'],
    ['定位薄弱点',10,'整理最影响分数的两个错因',0],
    ['专题练习',30,'每个错因至少独立完成两道同类题',1],
    ['闭卷复测',15,'换一组题，比较前后正确率',2]]],
  ['自定目标','', [['明确目标',10,'写下最终要交付的结果'],['完成初稿',30,'关键内容齐全',0],['验收',10,'逐项检查原始要求',1]]]
];
const key=()=>crypto.randomUUID().replaceAll('-','');
const stamp=t=>new Date(t*1000).toLocaleTimeString('zh-CN',{hour:'2-digit',minute:'2-digit',hour12:false});
const date=t=>new Date(t*1000).toLocaleDateString('zh-CN',{month:'numeric',day:'numeric'})+' '+stamp(t);
const local=t=>new Date(t*1000-new Date(t*1000).getTimezoneOffset()*60000).toISOString().slice(0,16);
const mins=n=>n>=60?Math.floor(n/60)+' 小时'+(n%60?' '+n%60+' 分':''):n+' 分钟';
const clockText=n=>String(Math.floor(n/60)).padStart(2,'0')+':'+String(n%60).padStart(2,'0');
const nextStart=()=>Math.ceil((Date.now()/1000+240)/300)*300;
const active=(f,n)=>f.clock&&f.clock.until>n;
const can=(f,i)=>f.records[i]&&!f.records[i].done&&f.plan.steps[i].after.every(j=>f.records[j]?.done);
const next=f=>f.layout.slots.find(s=>can(f,s.index))?.index;
const newPlan=(index,goal)=>{
  const [,sample,rows]=templates[index],start=nextStart();
  return {id:key(),source:index===3?'手动草稿':'示例 · '+templates[index][0],plan:{
    goal:goal??sample,start,deadline:start+3*3600,gap:5,
    steps:rows.map(([title,minutes,check,...after])=>({title,minutes,check,after}))}};
};

export function sprint(text){
  const parts=text.trim().split(/\s*[,，、;；。]\s*|\s*(?:然后|接着|最后)\s*/).filter(Boolean);
  if(!parts.length||parts.length>8||/取消|不要|别再|改成|算了|改为/.test(text))throw Error('请一次列出 1 到 8 项明确的步骤，暂时没有排程。');
  const names=new Set();
  const steps=parts.map((str,i)=>{
    const m=str.trim().match(/^(?:先|再)?(.{1,60}?)\s*(\d{1,4}|[零〇一二两三四五六七八九十]{1,3})\s*(?:分钟|分鐘|min(?:utes?)?)$/i);
    if(!m||/[\d零〇一二两三四五六七八九十]$/.test(m[1]))throw Error('每步都需要名称和分钟数，例如「安排冲刺，整理资料十分钟，写报告三十分钟」。');
    const title=m[1].trim(),minutes=timeNumber(m[2]);
    if(!title||names.has(title)||!Number.isInteger(minutes)||minutes<1||minutes>240)throw Error('步骤名不能重复，每步需要 1 至 240 分钟。');
    names.add(title);
    return {title,minutes,after:i?[i-1]:[],check:'核对「'+title+'」的成果，确认可以结束本步'};
  });
  return steps;
}

export function calendarFile(f){
  const utc=t=>new Date(t*1000).toISOString().replace(/[-:]/g,'').slice(0,15)+'Z';
  const esc=s=>s.replace(/[\\;,]/g,'\\$&').replace(/\r?\n/g,'\\n');
  const enc=new TextEncoder();
  function fold(line){
    let n=0,out='';
    for(const c of line){
      const size=enc.encode(c).length;
      if(n+size>75){out+='\r\n ';n=1}
      out+=c;n+=size;
    }
    return out;
  }
  const text=['BEGIN:VCALENDAR','VERSION:2.0','PRODID:-//Jarvis//Flight//ZH','CALSCALE:GREGORIAN'];
  for(const slot of f.layout.slots){
    const x=f.plan.steps[slot.index];
    text.push('BEGIN:VEVENT','UID:'+f.id+'-'+slot.index+'@jarvis.local','DTSTAMP:'+utc(f.created),
      'DTSTART:'+utc(slot.start),'DTEND:'+utc(slot.end),'SUMMARY:'+esc(x.title),
      'DESCRIPTION:'+esc(f.plan.goal+'\n验收要求 · '+x.check),'END:VEVENT');
  }
  return [...text,'END:VCALENDAR',''].map(fold).join('\r\n');
}

export function flightDeck({$,api,node,button,dialog,toast,failure,refresh}){
  let immersed=false,help,activeTimer='';
  const pendingNotes=new Map();
  let root,pane,sidebar,items=[],draft,chosen='',index=0,timer,request,version=0,offset=0,writing=false;
  const now=()=>Math.floor(Date.now()/1000+offset);
  const alive=()=>root?.isConnected&&$('modal').open;
  const get=(op,args={},signal)=>api('flight',{op,...args},signal);
  const saved=()=>items.find(x=>x.id===chosen);
  const btn=(txt,fn,cls='secondary')=>button(txt,fn,cls);
  const line=(...els)=>{const r=node('div','','row');r.append(...els);return r};
  const small=s=>node('small',s);
  function field(name,type,value,props={}){
    const label=node('label',name),input=node('input');
    Object.assign(input,{type,value,...props});label.append(input);
    return [label,input];
  }
  function cancel(){
    help?.abort();help=null;
    version++;clearTimeout(timer);request?.abort();request=null;
  }
  $('modal').addEventListener('close',()=>{if(!alive()){cancel();$('resumeDraft').hidden=!draft?.dirty}});
  function tick(){
    const running=items.find(f=>active(f,now()));
    if(activeTimer&&activeTimer<=now()&&$('sleeping').hidden)toast('专注计时结束，请核对完成标准。');
    activeTimer=running?.clock.until||0;
    const el=$('flight'),name=running?'专注 '+clockText(running.clock.until-now()):'指挥舱';
    if(el.lastChild?.nodeType===3&&el.lastChild.nodeValue!==name)el.lastChild.nodeValue=name;
    el.classList.toggle('counting',!!running);
    if(alive()&&$('flightFooter')&&!chosen&&draft?.layout&&draft.plan.start<=now()&&!$('flightFooter').querySelector('.resetStart')&&!request){
      actions(draft);
    }
    if(alive()&&$('focusClock')){
      const f=saved();
      if(f?.clock){
        if(active(f,now())){
          const left=f.clock.until-now();
          $('focusClock').textContent=clockText(left);
          if($('focusArc')){
            const done=1-left/(f.clock.until-f.clock.from);
            $('focusArc').setAttribute('stroke-dashoffset',100*done);
            $('focusPointer').setAttribute('transform','rotate('+(360*(1-done))+' 160 160)');
          }
        }else if(!writing){immersed=false;draw()}
      }
    }
  }
  setInterval(tick,1000);
  async function read(signal){
    const data=await get('list',{},signal);
    items=data.items;offset=data.now-Date.now()/1000;tick();
  }
  async function brief(signal){
    await read(signal);
    const n=now(),f=items.find(x=>active(x,n))||items.find(x=>next(x)!=null);
    if(!f)return '没有可开始的步骤。打开指挥舱可创建目标或检查前置条件。';
    const timer=active(f,n),i=timer?f.clock.index:next(f);
    return f.plan.goal+'。'+(timer?'正在专注':'下一步')+'「'+f.records[i].title+'」，'+
      (timer?'剩余 '+mins(Math.ceil((f.clock.until-n)/60)):'预计 '+mins(f.plan.steps[i].minutes))+'。验收要求是'+f.plan.steps[i].check+'。';
  }
  let gantt=false;
  async function open(goal,rapid=false,entry='',ref=null){
    if(writing)return;
    const explicit=rapid?sprint(goal):null;
    if(!rapid&&goal&&goal.length>160)throw Error('目标请控制在 160 字内。');
    immersed=false;
    cancel();
    const box=dialog('任务指挥舱');
    $('modal').classList.add('wideFlight');
    const frame=root=node('div','','flightDeck');
    box.append(frame);
    sidebar=node('div','','flightSide');pane=node('div','','flightPane');
    frame.append(sidebar,pane);pane.textContent='读取本机计划…';
    await read();
    if(frame!==root||!alive())return;
    if(scope&&!entry&&!goal&&!draft){draft=newPlan(0);chosen=''}
    if(entry==='source'){
      if(draft?.dirty&&!confirm('替换当前未发布草稿？')){draw();return}
      draft=newPlan(0);draft.reference=ref;draft.dirty=true;choose('');return;
    }
    if(entry==='new'){reset(0);if(!pane.querySelector('.flightHead'))draw();return}
    if(entry==='resume'){choose('');return}
    if(explicit){
      if(!draft?.dirty||confirm('用新步骤替换未发布的草稿？')){
        draft=newPlan(3,explicit[0].title+(explicit.length>1?'等 '+explicit.length+' 项':''));
        draft.source='离线拆分 · 按输入顺序';draft.dirty=true;draft.plan.steps=explicit;
        draft.plan.deadline=draft.plan.start+60*Math.min(1440,Math.max(60,explicit.reduce((n,x)=>n+x.minutes+5,0)));
      }
      chosen='';goal=null;
    }else if(goal){
      if(!draft?.dirty||confirm('用新目标替换当前未发布的草稿？')){
        draft=newPlan(3,goal);draft.dirty=true;chosen='';
      }else{chosen='';goal=null}
    }else if(!draft&&!chosen)chosen=items.find(f=>active(f,now()))?.id||items[0]?.id||'';
    if(!saved())chosen='';
    draft??=newPlan(0);
    index=saved()?(active(saved(),now())?saved().clock.index:next(saved())??0):0;
    draw();
    if(goal&&draft.plan.goal===goal)await generate(false,true);
  }
  function choose(id){
    if(writing)return;
    immersed=false;
    cancel();chosen=id;index=saved()?next(saved())??0:0;draw();
    root.classList.remove('showList');$('modal').scrollTop=0;
    pane.querySelector('input,button')?.focus({preventScroll:true});
  }
  function reset(i){
    if(draft?.dirty&&!confirm('替换未发布的草稿？已发布计划不受影响。'))return;
    draft=newPlan(i);choose('');
  }
  function nav(){
    sidebar.replaceChildren();
    const b=btn('编辑草稿',()=>choose(''),'flightTab');
    b.setAttribute('aria-pressed',String(!chosen));sidebar.append(b,small('新建计划'));
    for(const [i,t] of templates.entries())sidebar.append(btn(t[0],()=>reset(i),'flightTemplate'));
    sidebar.append(small('已发布 · '+items.length));
    for(const f of items){
      const n=f.records.filter(x=>x?.done).length;
      const b=btn(f.plan.goal,()=>choose(f.id),'flightTab');
      b.setAttribute('aria-pressed',String(f.id===chosen));
      b.append(small((active(f,now())?'专注中 · ':'')+n+' / '+f.records.length+' 完成'));
      sidebar.append(b);
    }
    if(!items.length)sidebar.append(node('p','确认写入待办后，计划会留在这里。'));
    sidebar.append(btn('刷新列表',async()=>{await read();if(alive())choose(saved()?.id||'')},'flightRefresh'));
  }
  function setStatus(msg,warn=false){
    if(!$('flightNote'))return;
    $('flightNote').textContent=msg;$('flightNote').classList.toggle('risk',warn);
  }
  function draw(){
    cancel();nav();
    const f=saved(),d=f||draft,p=d.plan;
    immersed=!!(immersed&&f&&active(f,now()));
    root.classList.toggle('immersed',immersed);
    if(immersed)index=f.clock.index;
    index=Math.min(index,p.steps.length-1);
    pane.replaceChildren();
    const back=btn('计划列表',()=>{root.classList.add('showList');sidebar.querySelector('[aria-pressed=true]')?.focus()},'flightBack');
    back.setAttribute('aria-label','计划列表');
    pane.append(back);
    const headline=node('div','','flightHead'),tools=node('div','','row');
    if(f){
      headline.append(node('strong',p.goal,'flightTitle'));
      tools.append(btn('导出复盘',()=>{
        if(confirm('导出当前计划、计时、完成状态及已保存的交付记录？文件为本机明文。'))download('Jarvis-Report.txt',report(f,now()),'text/plain;charset=utf-8');
      }));
      tools.append(btn('导出日历',()=>{
        if(confirm('导出发布时的完整日程？日历文件包含目标、步骤和验收要求，请妥善保管。'))download('Jarvis-Plan.ics',calendarFile(f),'text/calendar;charset=utf-8');
      }),btn('复制为草稿',()=>{
        if(draft.dirty&&!confirm('替换当前草稿？'))return;
        const start=nextStart();
        draft={id:key(),dirty:true,source:'复制自已发布计划',plan:{...structuredClone(p),start,deadline:start+p.deadline-p.start}};
        choose('');
      }));
    }else{
      const [wrap,goal]=field('目标','text',p.goal,{maxLength:160,placeholder:'例如，周五演示我的课表系统',id:'missionGoal'});
      goal.oninput=()=>{p.goal=goal.value;touch()};
      headline.append(wrap);
      const mode=document.createElement('select');
      mode.setAttribute('aria-label','规划及复核模型');
      for(const [id,label] of Object.entries({auto:'按资源选择',fast:'快速 2B',deep:'深入 4B',expert:'专家 9B'}))mode.add(new Option(label,id));
      mode.value=d.mode||'auto';mode.onchange=()=>{d.mode=mode.value};
      tools.append(mode,btn('JARVIS 拆解',()=>generate(false)),btn('FRIDAY 复核',()=>generate(true)));
    }
    headline.append(tools);pane.append(headline);
    const box=node('div','','flightSchedule');
    if(!f){
      for(const [label,k] of [['开始','start'],['截止','deadline'],['间隔（分钟）','gap']]){
        const time=k!=='gap';
        const [wrap,input]=field(label,time?'datetime-local':'number',time?local(p[k]):p[k],
          {id:'flight_'+k,...(time?{}:{min:0,max:60})});
        input.oninput=()=>{p[k]=time?Date.parse(input.value)/1000:input.valueAsNumber;touch()};
        box.append(wrap);
      }
      pane.append(box);
    }
    const status=node('div','','flightNotice');status.id='flightNote';status.setAttribute('role','status');
    const review=node('div','','flightReview');review.id='flightReview';review.hidden=true;
    const chart=node('div','','flightChart');chart.id='flightChart';
    const editor=node('div','','flightEdit');editor.id='flightEdit';
    const bottom=node('div','','flightFooter');bottom.id='flightFooter';
    pane.append(status,review);
    if(!f&&d.reference){
      const ref=d.reference,details=node('details');
      details.append(node('summary',ref.title+' · v'+ref.version.slice(0,8)+' · 节选 '+ref.quotes.length+'/'+ref.total+' 段，每段最多 320 字'));
      for(const q of ref.quotes)details.append(node('p',q.location),node('div',q.body,'log'));
      details.append(btn('解除引用',()=>{delete d.reference;delete d.review;draw()}));
      pane.append(details);
    }
    pane.append(chart,editor,bottom);
    if(f){present(d);inspect(d);actions(d);if(immersed)tick()}
    else{
      if(d.review){
        const opinion=d.review;
        review.hidden=false;
        review.append(node('strong','FRIDAY · '+opinion.model),
          node('div','复核意见 · '+opinion.risk),node('div','验收建议 · '+opinion.test));
        if(opinion.references?.length)review.append(node('div',
          '第 '+opinion.references.join('、')+' 步已出现与评分原文和复核意见相同的用词。请核对具体内容，暂不判定是否遗漏。','risk'));
        if(opinion.basis)review.append(node('small','模型可能补充原文未要求的条件。请以评分表原文为准。'));
      }
      inspect(d);preview();
    }
  }
  function touch(){
    cancel();draft.dirty=true;delete draft.layout;delete draft.review;
    $('flightReview').hidden=true;$('flightChart').classList.add('pending');$('flightFooter').replaceChildren();
    $('flightChart').inert=true;
    setStatus('正在重新试排…');
    timer=setTimeout(preview,230);
  }
  async function preview(){
    const v=++version;
    try{
      const r=await get('preview',{plan:draft.plan});
      if(v!==version||!alive()||chosen)return;
      draft.layout=r.layout;draft.stress=r.stress;offset=r.now-Date.now()/1000;
      present(draft);actions(draft);
    }catch(e){
      if(v!==version||!alive())return;
      $('flightChart').replaceChildren();$('flightChart').inert=false;$('flightChart').classList.remove('pending');$('flightFooter').replaceChildren();
      setStatus(e.message,true);fallbackList();
    }
  }
  function fallbackList(){
    const list=node('div','','row');
    draft.plan.steps.forEach((x,i)=>list.append(btn(x.title||'步骤 '+(i+1),()=>{index=i;inspect(draft)})));
    $('flightChart').append(list);
  }
  function citation(){
    const ref=draft?.reference;
    return ref?{source:ref.source,version:ref.version}:{};
  }
  function invalidateSource(){
    for(const other of scopes.values())if(other?.reference){delete other.reference;delete other.review}
    if(draft?.reference){
      delete draft.reference;delete draft.review;
      if(alive()&&!saved()){cancel();draw();toast('知识库已变化，请重新核对资料。')}
    }
  }
  async function generate(review,initial=false){
    if(request||writing)return;
    if(!draft.plan.goal.trim())return $('missionGoal')?.focus();
    if(!review&&!initial&&draft.dirty&&!confirm('用 JARVIS 新生成的步骤替换草稿步骤？'))return;
    cancel();const v=version;
    const controller=request=new AbortController();
    const stop=btn('停止等待',()=>{controller.abort()},'secondary');
    pane.querySelectorAll('input,button').forEach(el=>el.disabled=true);
    setStatus((review?'FRIDAY 正在独立检查验收条件':'JARVIS 正在本机拆解目标')+'… ');
    $('flightNote').append(stop);
    const timeout=setTimeout(()=>controller.abort(),120000);
    try{
      const r=await get(review?'review':'design',{...citation(),mode:draft.mode||'auto',goal:draft.plan.goal,steps:review?draft.plan.steps:undefined,confirmed:true},controller.signal);
      if(!alive()||v!==version||controller.signal.aborted)return;
      if(r.reason){
        const ms=value=>Number.isFinite(value)?value+' ms':'未知';
        const t=r.timing||{};
        r.model+=' · '+r.reason+' · 首段 '+ms(r.firstMs)+' · 排队 '+ms(r.queueMs)+
          ' · 加载 '+ms(t.load)+' · 预填充 '+ms(t.prefill)+' · 生成 '+ms(t.generate)+
          (r.priorMs!=null?' · 修订前请求 '+ms(r.priorMs):'')+
          ' · 总计 '+ms(r.elapsedMs)+(r.request?' · 请求 '+r.request:'');
      }
      if(review)draft.review=r;
      else{
        delete draft.adjustments;draft.plan.steps=r.steps;draft.source='JARVIS · '+r.model;draft.dirty=true;
        delete draft.review;delete draft.beforeBuffer;index=0;
      }
      draw();
    }catch(e){
      if(!alive()||v!==version)return;
      const msg=node('div',controller.signal.aborted?'已停止等待，保留原草稿。本机推理可能仍在结束中。':e.message,'risk');
      draw();
      pane.prepend(msg);
    }finally{
      clearTimeout(timeout);if(request===controller)request=null;
    }
  }

  function timeline(d,span){
    const table=node('div','','timeline');
    const p=d.plan;
    for(const s of d.layout.slots){
      const i=s.index,x=p.steps[i],row=node('div','','timeRow');
      const label=btn(x.title,()=>{index=i;inspect(d);present(d);actions(d);$('flightChart').querySelector('.timeRow [aria-pressed=true]')?.focus()});
      label.setAttribute('aria-pressed',String(i===index));
      const track=node('div','','timeLane'),block=node('span','', 'timeBlock');
      const ratio=6000/span;
      block.style.left=(s.start-p.start)*100/span+'%';
      block.style.width=x.minutes*ratio+'%';
      track.append(block);
      const duration=node('output',x.minutes+' 分');
      row.append(label,track,duration);table.append(row);
      label.title=stamp(s.start)+' – '+stamp(s.end)+' · '+x.title;
      if(saved())continue;
      const handle=node('input');
      Object.assign(handle,{type:'range',min:1,max:240,value:x.minutes});
      handle.setAttribute('aria-label',x.title+' 工时（分钟）');
      // Align the range thumb with the end of the scheduled slot.
      handle.style.width='calc('+(239*ratio)+'% + 16px)';
      handle.style.left='calc('+((s.start-p.start+60)*100/span)+'% - 8px)';
      track.append(handle);
      const revert=()=>{handle.value=x.minutes;duration.textContent=x.minutes+' 分';block.style.width=x.minutes*ratio+'%'};
      handle.oninput=()=>{duration.textContent=handle.value+' 分';block.style.width=handle.valueAsNumber*ratio+'%'};
      let dragging=false,discard=false;
      handle.onpointerdown=()=>{dragging=true;discard=false};
      handle.onpointerup=()=>{dragging=false;if(discard)revert()};
      handle.onpointercancel=()=>{dragging=false;discard=true;revert()};
      handle.onkeydown=e=>{
        if(e.key==='Escape'&&dragging){e.preventDefault();e.stopPropagation();discard=true;revert()}
        else if(e.key!=='Escape')discard=false;
      };
      handle.onchange=()=>{
        if(discard){revert();return}
        if(!alive()||writing||d!==draft||!d.layout||x.minutes===handle.valueAsNumber)return;
        (d.adjustments??=[]).push([i,x.minutes]);index=i;
        x.minutes=handle.valueAsNumber;delete d.beforeBuffer;
        touch();inspect(d);
        d.refocus=i;
      };
    }
    return table;
  }
  function present(d){
    const f=saved(),p=d.plan,l=d.layout,chart=$('flightChart');
    const pos=chart.querySelector('.flightMap')?.scrollLeft||0;
    chart.classList.remove('pending');chart.inert=false;chart.replaceChildren();
    const count=f?.records.filter(r=>r?.done).length;
    const moved=f?.records.some((r,i)=>!r||r.repeat||r.title!==f.original[i].title||r.due!==f.original[i].due||r.effort!==f.original[i].effort);
    setStatus(f?'已发布 · '+date(f.created)+'　'+(moved?'待办有变动，图中保留原排程。请核对当前待办。':'完成状态与待办同步。'):
      d.source+'　仅试排，尚未写入待办'+(l.unestimated?' · '+l.unestimated+' 个到期点，各预留所在分钟':''),!!moved);
    const header=node('div','','flightSummary');
    const title=node('div','','flightNumbers');
    title.append(small(f?'完成步骤':'预计完成'),node('strong',f?count+' / '+p.steps.length:stamp(l.finish)));
    const sub=node('div','','flightDetail');
    sub.append(node('b',date(p.start)+' — '+date(l.finish)),small('工作 '+mins(l.work)+' · 间隔 '+mins(p.gap*(p.steps.length-1))+' · 避让 '+mins((l.finish-p.start)/60-l.work-p.gap*(p.steps.length-1))));
    const slack=node('div','',l.slack<0?'risk':'fit');
    slack.append(small('截止 '+date(p.deadline)),node('b',l.slack<0?'还差 '+mins(-l.slack):l.slack?'余量 '+mins(l.slack):'刚好排满'));
    header.append(title,sub,slack);chart.append(header);
    const track=node('div','','flightTrack'),span=Math.max(l.finish,p.deadline)-p.start;
    function strip(a,b,cls,label){
      const bar=node('span','',cls);
      bar.style.left=100*(a-p.start)/span+'%';bar.style.width=(100*(b-a)/span)+'%';bar.title=label;
      track.append(bar);
    }
    for(const [a,b] of l.blocks)strip(a,b,'reserved','已有任务 · '+date(a)+' 至 '+date(b));
    if(l.slack<0)strip(p.deadline,l.finish,'late','超出截止时间');
    for(const s of l.slots){
      const title=p.steps[s.index].title+' · '+stamp(s.start)+' – '+stamp(s.end);
      strip(s.start,s.end,'workBar'+(s.index===index?' picked':'')+(f?.records[s.index]?.done?' done':''),title);
    }
    chart.append(track);
    const map=node('div','','flightMap');
    const layer=node('div','','flightLayer');
    const svg=document.createElementNS('http://www.w3.org/2000/svg','svg');
    svg.setAttribute('aria-hidden','true');
    const positions=[],levels=[],columns=[];
    for(const {index:i} of l.slots){
      const level=1+Math.max(-1,...p.steps[i].after.map(j=>levels[j]));
      levels[i]=level;(columns[level]??=[]).push(i);
    }
    // Keep independent steps legible by wrapping very tall columns.
    const groups=columns.flatMap(group=>Array.from({length:Math.ceil(group.length/3)},(_,i)=>group.slice(3*i,3*i+3)));
    const maxRows=Math.max(...groups.map(g=>g.length)),height=maxRows*92+20;
    const width=groups.length*182-30+20;
    layer.style.minWidth=width+'px';layer.style.height=height+'px';
    groups.forEach((group,k)=>group.forEach((i,j)=>{
      positions[i]={x:(10+76+k*182)/width*100,y:height/2+(j-(group.length-1)/2)*92};
    }));
    svg.setAttribute('viewBox','0 0 1000 '+height);
    svg.setAttribute('preserveAspectRatio','none');
    layer.append(svg);
    for(const [i,x] of p.steps.entries()){
      const to=positions[i];
      for(const k of x.after){
        const from=positions[k],mid=(to.x+from.x)*5;
        const path=document.createElementNS(svg.namespaceURI,'path');
        path.setAttribute('d','M'+from.x*10+' '+from.y+' C'+mid+' '+from.y+' '+mid+' '+to.y+' '+to.x*10+' '+to.y);
        if(index===i||index===k)path.classList.add('signal');
        if(f?.records[k]?.done)path.classList.add('cleared');
        svg.append(path);
      }
    }
    for(const s of l.slots){
      const i=s.index,x=p.steps[i],loc=positions[i],r=f?.records[i];
      const b=btn('',()=>{
        if(index===i||!d.layout||request||writing)return;
        index=i;present(d);inspect(d);actions(d);
        $('flightChart').querySelector('[aria-pressed=true]')?.focus({preventScroll:true});
      },'flightNode');
      const state=f?(!r?'已移除':r.done?'已完成':active(f,now())&&f.clock.index===i?'专注中':can(f,i)?'可开始':'待前置'):mins(x.minutes);
      b.style.left=loc.x+'%';b.style.top=loc.y+'px';b.setAttribute('aria-pressed',String(i===index));
      if(r?.done)b.classList.add('done');
      b.title=x.title+' · '+x.check;
      b.append(node('b',x.title),small(stamp(s.start)+' · '+state));
      layer.append(b);
    }
    const toggle=btn(gantt?'依赖图':'甘特时间轴',()=>{gantt=!gantt;present(d);$('chartMode').focus()});
    toggle.id='chartMode';
    const controls=line(toggle);
    if(!f&&d.adjustments?.length){
      controls.append(btn('撤销工时',()=>{
        const [i,value]=d.adjustments.pop();p.steps[i].minutes=value;index=i;
        touch();inspect(d);
      }));
    }
    chart.append(controls);
    map.append(gantt?timeline(d,span):layer);chart.append(map);map.scrollLeft=pos;
    if(gantt&&d.refocus!=null){map.querySelectorAll('input')[l.slots.findIndex(s=>s.index===d.refocus)]?.focus({preventScroll:true});delete d.refocus}
    const target=map.querySelector('[aria-pressed=true]');
    if(target&&(target.offsetLeft-82<map.scrollLeft||target.offsetLeft+82>map.scrollLeft+map.clientWidth))
      map.scrollLeft=target.offsetLeft-map.clientWidth/2;
    const legend=node('div','','flightLegend');
    legend.append(small(gantt?(f?'点步骤查看详情':'拖动圆点或按方向键调整工时 · Esc 取消拖动'):'连线表示前置关系 · 点步骤查看详情'),small('斜纹为已有安排 · 每次专注一项'));
    chart.append(legend);
    if(!f){
      const stress=d.stress,test=node('div','','flightStress');
      const desc=stress?'预计 '+date(stress.finish)+' 完成，'+(stress.slack<0?'超时 '+mins(-stress.slack):'余量 '+mins(stress.slack)):'未来四天无法排完';
      test.append(node('b','每步多用 25%'),node('span',desc,stress&&stress.slack>=0?'fit':'risk'));
      if(d.beforeBuffer){
        test.append(btn('恢复原工时',()=>{
          p.steps.forEach((x,i)=>x.minutes=d.beforeBuffer[i]);
          delete d.beforeBuffer;delete d.review;d.dirty=true;draw();
        },'stressAction'));
      }else if(stress?.allowed)test.append(btn('采用预留工时',()=>{
        d.beforeBuffer=p.steps.map(x=>x.minutes);
        p.steps.forEach((x,i)=>x.minutes=stress.minutes[i]);
        delete d.review;d.dirty=true;draw();
      },'stressAction'));
      if(d.beforeBuffer)test.replaceChildren(node('b','已加入 25% 预留工时'),small('每步向上取整到分钟'),test.lastChild);
      chart.append(test);
    }
    if(l.blocks.length){
      const details=node('details');
      details.append(node('summary','避开的时段（'+l.blocks.length+'）'));
      for(const [a,b] of l.blocks)details.append(node('div',date(a)+' — '+date(b)));
      chart.append(details);
    }
  }
  function notebook(panel,f,x){
    const id=f.id+'-'+index;
    const wrap=node('details','','flightNotes'),note=node('textarea'),summary=node('summary','交付记录与本机助理');
    const hint=small('可粘贴成果或草稿。只有点击保存才写入本机数据库。助理只看本步、目标和记录前 1000 字。');
    note.rows=4;note.maxLength=2000;note.placeholder='写下成果、测试结果或卡住的地方…';note.setAttribute('aria-label','交付记录');
    note.value=pendingNotes.get(id)??f.notes[index];
    const out=node('div','','flightOutput'),buttons=line();
    function dirty(){
      summary.textContent='交付记录与本机助理'+(pendingNotes.has(id)?' · 未保存':f.notes[index]?' · 已保存':'');
      save.disabled=!pendingNotes.has(id);
    }
    note.oninput=()=>{
      if(note.value===f.notes[index])pendingNotes.delete(id);else pendingNotes.set(id,note.value);
      dirty();
    };
    async function ask(role){
      if(help)return;
      const current=help=new AbortController();
      const timeout=setTimeout(()=>current.abort(),120000);
      const text=node('div','正在生成…');
      const stop=btn('停止回答',()=>current.abort());
      out.replaceChildren(small(role.toUpperCase()+' · 本机建议，请自行核对'),text,stop);
      try{
        const answer=await coach(role,f.plan.goal,x,note.value,text,current.signal);
        if(current.signal.aborted)return;
        out.append(btn('追加到草稿',()=>{
          const next=[note.value,answer].filter(Boolean).join('\n');
          if(next.length>2000)return toast('记录超过 2000 字，请选取需要的部分。');
          note.value=next;note.oninput();out.replaceChildren();note.focus();
        }));
      }catch(e){text.textContent=current.signal.aborted?'已停止，未改动记录。':e.message}
      finally{stop.remove();clearTimeout(timeout);if(help===current)help=null}
    }
    const save=btn('保存记录',()=>write('note',{note:note.value}),'primary');
    buttons.append(save,btn('JARVIS 帮我起草',()=>ask('jarvis')),btn('FRIDAY 检查成果',()=>ask('friday')));
    dirty();wrap.open=pendingNotes.has(id)||immersed;wrap.append(summary,hint,note,buttons,out);panel.append(wrap);
  }
  function inspect(d){
    help?.abort();help=null;
    const panel=$('flightEdit'),p=d.plan,x=p.steps[index],f=saved();
    panel.replaceChildren();
    if(!f){
      const grid=node('div','','flightFields');
      const [name,t]=field('步骤名称','text',x.title,{maxLength:60});
      const [duration,m]=field('工时（分钟）','number',x.minutes,{min:1,max:240});
      const [criteria,c]=field('完成标准','text',x.check,{maxLength:100});
      t.oninput=()=>{x.title=t.value;touch()};m.oninput=()=>{delete d.adjustments;delete d.beforeBuffer;x.minutes=m.valueAsNumber;touch()};
      c.oninput=()=>{x.check=c.value;touch()};
      grid.append(name,duration,criteria);
      const deps=node('div','','flightDeps');deps.append(small('先完成'));
      p.steps.forEach((s,i)=>{
        if(i===index)return;
        const label=node('label','','inline'),a=node('input');
        a.type='checkbox';a.checked=x.after.includes(i);
        a.onchange=()=>{x.after=a.checked?[...x.after,i]:x.after.filter(n=>n!==i);touch()};
        label.append(a,s.title||'未命名');deps.append(label);
      });
      if(p.steps.length===1)deps.append(small('无'));
      const add=btn('添加步骤',()=>{
        delete d.beforeBuffer;
        const n=p.steps.length;
        p.steps.push({title:'步骤 '+(n+1),minutes:15,check:'核对交付结果',after:[index]});
        index=n;touch();inspect(d);panel.querySelector('input').select();
      });add.disabled=p.steps.length>=8;
      const remove=btn('移除本步',()=>{
        delete d.adjustments;
        if(!confirm('移除「'+x.title+'」以及指向它的依赖？'))return;
        delete d.beforeBuffer;
        p.steps.splice(index,1);
        for(const s of p.steps)s.after=s.after.filter(j=>j!==index).map(j=>j>index?j-1:j);
        index=Math.min(index,p.steps.length-1);touch();inspect(d);
      },'danger');remove.disabled=p.steps.length===1;
      panel.append(grid,deps,line(add,remove));
      return;
    }
    const r=f.records[index],s=f.layout.slots.find(x=>x.index===index);
    panel.append(node('strong',r?.title||'对应待办已移除'),small(date(s.start)+' — '+date(s.end)+'　发布时长 '+mins(x.minutes)),
      node('div','验收 · '+x.check));
    if(!r){
      if(active(f,now()))panel.append(btn('暂停计时',()=>write('pause')));
      return;
    }
    const blocked=x.after.filter(j=>!f.records[j]?.done);
    if(blocked.length)panel.append(node('div','前置未完成 · '+blocked.map(j=>p.steps[j].title).join('、'),'risk'));
    const run=active(f,now()),here=f.clock?.index===index;
    const spent=f.spent[index]+(here?Math.max(0,Math.min(now(),f.clock.until)-f.clock.from):0);
    const detail=node('div','','flightTimer');
    if(run){
      const counter=node('strong',clockText(f.clock.until-now()));counter.id='focusClock';
      if(immersed)panel.prepend(dial(node,counter));
      else detail.append(counter,small('计时中 · '+p.steps[f.clock.index].title));
      detail.append(btn(immersed?'返回任务图':'沉浸专注',()=>{immersed=!immersed;draw();$('modal').scrollTop=0}),
        btn('暂停计时',()=>write('pause')));
    }else if(can(f,index)){
      const [box,time]=field('专注分钟','number',Math.max(1,x.minutes-Math.floor(spent/60)),{min:1,max:240,id:'focusMinutes'});
      detail.append(box,btn(spent?'继续专注':'开始专注',()=>write('start',{minutes:time.valueAsNumber}),'primary'));
    }
    if(!r.done&&!blocked.length)detail.append(btn('确认完成',()=>{
      if(confirm('已达到「'+x.check+'」？确认后同步标记本条待办完成。'))return write('finish');
    }));
    panel.append(detail,small((r.done?'已完成 · ':'')+(run&&here?'计时结束后请核对成果，待办需要手动确认。':'已计时 '+clockText(spent)+' · 计时结束不会自动完成待办。')));
    notebook(panel,f,x);
  }
  function actions(d){
    const bar=$('flightFooter'),f=saved();
    bar.replaceChildren();
    if(f){
      const undo=btn('撤销整批待办',()=>{
        if(confirm('撤销本计划和对应的 '+f.ids.length+' 条待办？只允许撤销尚未开始且未修改的计划。'))return write('undo');
      },'danger');
      undo.disabled=!!f.clock||f.spent.some(Boolean)||f.notes.some(Boolean)||f.records.some((r,i)=>!r||r.repeat||Object.entries(f.original[i]).some(([k,v])=>r[k]!==v));
      bar.append(undo,btn('移除计划记录',()=>{
        if(confirm('移除计划和计时记录？已创建的待办会保留。'))return write('forget');
      },'danger'));
      const n=next(f);
      if(n!=null&&n!==index)bar.append(btn('定位下一步',()=>{index=n;draw()},'primary'));
      return;
    }
    const l=d.layout,p=d.plan;
    const details=node('details');
    details.append(node('summary','试排规则'),node('p','一次限 24 小时，假设每步连续完成。已有待办按截止前的剩余工时、通勤与预留估算，不读取课表、睡眠或外部日历。间隔可与已有安排重合。'));
    bar.append(details);
    if(p.start<=now())bar.append(btn('从现在重新安排',()=>{
      const t=nextStart();p.deadline+=t-p.start;p.start=t;d.dirty=true;draw();
    },'secondary resetStart'));
    if(l.slack<0&&l.finish-p.start<=86400)bar.append(btn('截止改到 '+date(l.finish),()=>{p.deadline=l.finish;d.dirty=true;draw()}));
    const publish=btn('预览并写入待办',()=>{
      if(writing||!d.layout)return;
      const lines=l.slots.map(s=>date(s.end)+'　'+p.steps[s.index].title);
      if(confirm('确认写入 '+lines.length+' 条本机待办？每一步的结束时间为提醒时间。目标和步骤会随计划保留在本机。\n\n'+lines.join('\n')))return write('publish',{...citation(),plan:p,layout:l});
    },'primary ts-button');
    publish.disabled=l.slack<0||p.start<=now();bar.append(publish);
  }
  async function write(op,args={}){
    if(writing)return;
    const f=saved(),id=f?.id||draft.id;
    writing=true;
    root.inert=true;
    try{
      await get(op,{id,confirmed:true,revision:f?.revision,index,title:f?.records[index]?.title,...args});
      if(op==='note')pendingNotes.delete(id+'-'+index);
      if(op==='forget'||op==='undo')for(const k of pendingNotes.keys())if(k.startsWith(id+'-'))pendingNotes.delete(k);
      if(op==='publish'){publishedScope.set(id,scope);draft=newPlan(3);chosen=id}
      if(op==='undo'||op==='forget')chosen='';
      await Promise.all([read(),refresh()]);
      if(!alive())return;
      if((op==='publish'||op==='finish')&&saved())index=next(saved())??0;
      if(!chosen)index=0;
      draw();
      if(op==='publish')toast('待办已写入，指挥舱会同步完成状态。');
    }catch(e){
      if(alive())setStatus(e.message+' 请刷新列表核对。',true);
      else failure(e);
    }finally{writing=false;root.inert=false}
  }
  // Restore the timer only, without opening a dialog or starting any sensors.
  read().catch(()=>{});
  const scopes=new Map(),publishedScope=new Map();
  let scope='';
  function changeScope(name){
    if(scope===name)return;
    cancel();
    scopes.set(scope,draft);scope=name;chosen='';draft=scopes.get(name);index=0;
    $('resumeDraft').hidden=!draft?.dirty;
  }
  function snapshot(){
    const d=saved()?(publishedScope.get(chosen)===scope||!scope&&!publishedScope.has(chosen)?saved():null):draft;
    return d?structuredClone({plan:d.plan,reference:d.reference,layout:d.layout,review:d.review,index}):null;
  }
  return {open,brief,invalidateSource,snapshot,changeScope};
}
