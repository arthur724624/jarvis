import {projectDesk} from './project.js';

const categories={preference:'个人偏好',episode:'事件经历',procedure:'操作经验',project:'项目进展'};
const owners={shared:'共享',jarvis:'JARVIS',friday:'FRIDAY'};
const states={paused:'待恢复',waiting:'排队中',running:'处理中',done:'已完成',cancelled:'已取消',failed:'未完成'};
export function entryInfo(e){
  if(e.kind==='memory')return [categories[e.category],e.project,owners[e.owner]].filter(Boolean).join(' · ');
  return [e.effort?'进度 '+e.progress+'%':null,e.travel?'通勤 '+e.travel+' 分钟':null].filter(Boolean).join(' · ');
}

export function addDetails({$,node},kind,e){
  const task=kind==='task',box=node(task?'details':'div','','entryFields'),fields={};
  function add(key,title,options,max){
    const field=node(options?'select':'input'),label=node('label',title);
    if(options)for(const [value,name] of Object.entries(options))field.add(new Option(name,value));
    else if(max){field.type='number';field.min=0;field.max=max;field.value=0}
    else field.maxLength=64;
    if(e[key]!=null)field.value=e[key];
    field.name=key;label.append(field);box.append(label);fields[key]=field;
    return field;
  }
  if(task){
    box.append(node('summary','进度与出发时间（选填）'),node('small','填入截止或到达时间。总工时按进度折算，通勤与预留时间从截止时间倒推。'));
    add('progress','完成进度 %',null,100);add('effort','预计总工时（分钟）',null,30000);
    add('travel','单程路程（分钟）',null,1440);add('buffer','天气或路况预留（分钟）',null,240);
  }else{
    const type=add('category','记忆类型',categories);
    add('owner','供哪位本机助理检索',owners);
    const project=add('project','项目名');
    type.onchange=()=>{project.parentElement.hidden=type.value!=='project';project.required=!project.parentElement.hidden};
    type.onchange();
  }
  $('editor').insertBefore(box,$('edits'));
  return ()=>Object.fromEntries(Object.entries(fields).map(([k,f])=>[k,task?Number(f.value):f.value]));
}

export function makeWorkspace(ui){
  const {$,api,node,button,dialog,toast,failure,edit,role,entries}=ui;
  let activeProject='',panel=null,listing=null,last='',polling=false;
  const project=()=>activeProject;
  const audit=projectDesk({...ui,discuss:goal=>open(goal,false)});
  function chooseProject(name){
    if(name!==activeProject){activeProject=name;ui.reset()}
  }
  function draw(data){
    const count=data.jobs.filter(j=>['waiting','running'].includes(j.status)).length;
    $('queueCount').textContent=count?' · '+count:'';
    if(!listing?.isConnected||last===JSON.stringify(data))return;
    last=JSON.stringify(data);listing.replaceChildren();
    $('runtimePolicy').textContent=data.runtime?.policy||'按需调度';
    for(const agent of ['jarvis','friday']){
      const jobs=data.jobs.filter(j=>j.role===agent);
      const section=node('section','','agentColumn'),header=node('div','','row');
      header.append(node('strong',owners[agent]),node('small',data.turns[agent]+' 轮工作记忆'),
        button('清空',async()=>{
          if(confirm('清空该助理的队列和工作记忆？未完成任务将取消。'))await send({op:'clear',role:agent});
        },'more'));
      section.append(header);
      if(!jobs.length)section.append(node('p',agent==='jarvis'?'安排生活、日程和优先级':'分析技术问题、系统和项目'));
      for(const job of jobs){
        const item=node('div','','jobline');
        item.append(node('small',states[job.status]+(job.kind==='team'?' · 联合复核':job.kind==='analysis'?(job.mode==='deep'?' · 4B':' · 2B'):' · 本机读取')+(job.persist?' · 本机保留':'')),node('div',job.text));
        if(job.phase&&job.status==='running')item.append(node('small',job.phase+'…'));
        if(job.log.length)item.append(node('p',job.log.join(' → ')));
        if(job.status==='paused')item.append(button('恢复任务',()=>{
          if(confirm('从头重新分析？'+(job.share?'将重新检索授权资料。':'')))return send({op:'resume',id:job.id,confirmed:true});
        },'more'));
        if(['waiting','running','paused'].includes(job.status))item.append(button('取消任务',()=>send({op:'cancel',id:job.id}),'more'));
        if(job.status==='done'){
          const result=node('details');result.append(node('summary','查看结果'),node('div',job.result,'log'));
          item.append(result,button('核实有效并保存经验',()=>edit('memory',{title:('经验 · '+job.text.slice(0,60)+' — '+job.result).slice(0,240),owner:agent,
            category:job.project?'project':'procedure',project:job.project}),'more'));
          item.append(button('未解决 · 制定改进方案',()=>{
            $('workerText').value=('上次目标 '+job.text.slice(0,340)+'\n以下是未解决的旧结果，仅作参考。分析可能失败原因，给出不同方案和验证步骤。\n'+job.result.slice(0,720));
            $('workerText').dispatchEvent(new Event('input'));$('workerText').focus();
          },'more'));
        }else if(job.status==='failed')item.append(node('p',job.result));
        if(['failed','cancelled'].includes(job.status))item.append(button('重新编辑',()=>{
          $('workerRole').value=agent;$('workerText').value=job.text;
          $('workerText').dispatchEvent(new Event('input'));$('workerText').focus();
        },'more'));
        section.append(item);
      }
      listing.append(section);
    }
  }
  async function send(data){
    const result=await api('agents',data);draw(result);
    if(data.op==='add')toast('已加入 '+owners[data.role]+' 的本机队列。');
  }
  async function open(goal='',autoPlan=true){
    panel=dialog('双助理工作台');last='';
    const form=node('div','','agentForm'),header=node('div','','row');
    const who=node('select'),mode=node('select');
    who.id='workerRole';who.setAttribute('aria-label','负责助理');mode.setAttribute('aria-label','使用模型');
    for(const name of ['jarvis','friday'])who.add(new Option(owners[name],name));
    who.value=role();
    mode.add(new Option('自动分层','auto'));mode.add(new Option('快速 2B','fast'));mode.add(new Option('深度 4B','deep'));
    header.append(who,mode);
    const text=node('textarea');text.rows=3;text.maxLength=1200;text.id='workerText';text.placeholder='给这位助理安排一项分析任务…';
    text.value=goal;
    const share=node('input');share.type='checkbox';
    const label=node('label','','inline');label.append(share,'检索共享记忆和该助理的记忆');
    const persist=node('input');persist.type='checkbox';
    const keep=node('label','','inline');keep.append(persist,'将任务和结果保留在本机数据库，重启后手动恢复');
    const runtime=node('small');runtime.id='runtimePolicy';
    const options=()=>({role:who.value,project:activeProject,text:text.value.trim(),persist:persist.checked,auto:mode.value==='auto',deep:mode.value==='deep'});
    const team=button('双助理联合复核',async()=>{
      if(!text.value.trim())return text.focus();
      if(!confirm('两位助理将共享这次输入并独立分析，再由所选助理核对分歧。不会读取私人记忆或操作电脑。'))return;
      team.disabled=true;
      try{await send({op:'add',...options(),kind:'team',confirmed:true});text.value='';preview.replaceChildren()}finally{team.disabled=false}
    },'secondary');
    const submit=button('加入队列',async()=>{
      if(!text.value.trim())return text.focus();
      submit.disabled=true;
      try{await send({op:'add',...options(),share:share.checked});text.value='';preview.replaceChildren()}
      finally{submit.disabled=false}
    },'primary');
    const preview=node('div','','agentForm');
    const plan=button('生成多步计划',async()=>{
      const job={op:'add',kind:'workflow',...options(),share:share.checked,confirmed:true};
      const result=await api('agents',{...job,op:'plan'});
      preview.replaceChildren(node('small',owners[job.role]+' · 只读执行'),node('div',job.text,'jobline'));
      result.steps.forEach((step,i)=>preview.append(node('div',(i+1)+'  '+step)));
      const run=button('确认并加入队列',async()=>{
        run.disabled=true;
        try{await send(job);preview.replaceChildren();text.value=''}finally{run.disabled=false}
      },'primary');
      preview.append(run,button('取消计划',()=>preview.replaceChildren(),'secondary'));
    },'secondary');
    for(const field of [who,mode,text,share,persist])field.addEventListener('input',()=>preview.replaceChildren());
    header.append(submit);
    const shortcuts=node('div','','row');
    shortcuts.append(button('规划待办',()=>send({op:'add',role:'jarvis',kind:'schedule',text:'倒推任务与出发时间'}),'secondary'),
      button('检查资源',()=>send({op:'add',role:'friday',kind:'health',text:'分析进程与磁盘空间'}),'secondary'),
      button('检查网页项目',()=>audit('检查网页布局'),'secondary'));
    const actions=node('div','','row');actions.append(plan,team);
    form.append(header,text,label,keep,actions,preview,shortcuts,runtime,node('small','只读分析。勾选检索后参考已审核经验，多步计划也会查知识库。最近 4 轮工作记忆随服务退出清空。队列最多保留 36 项。'));
    const scope=node('select');scope.setAttribute('aria-label','当前项目');
    scope.add(new Option('不引用项目记忆',''));
    for(const name of new Set(entries().filter(e=>e.category==='project').map(e=>e.project)))scope.add(new Option(name,name));
    scope.value=activeProject;scope.onchange=()=>{preview.replaceChildren();chooseProject(scope.value)};
    const wrap=node('label','本页项目范围');wrap.append(scope);
    const save=button('新增项目记忆',()=>edit('memory',{category:'project',owner:'shared',project:activeProject}),'secondary');
    listing=node('div','','agentLists');
    panel.append(form,wrap,save,listing);await send({op:'list'});
    if(goal&&autoPlan&&preview.isConnected)plan.click();
  }
  async function insights(){
    const body=dialog('工作状态与建议'),content=node('div','','agentForm');
    content.textContent='正在本机汇总…';body.append(content);
    const d=await api('insight',{details:true});
    if(!content.isConnected)return;
    const c=d.context;
    content.replaceChildren(node('small','前台活动'),node('div',c.state?[c.app,c.state,'空闲 '+c.idle+' 秒'].filter(Boolean).join(' · '):
      d.enabled?'暂时无法读取':'未开启，可在设置 → 主动提醒与后台唤醒中选择。'),
      node('small','JARVIS · 日程建议'));
    if(!d.schedule.length)content.append(node('p','请为待办填写截止时间及预计工时或通勤时间。'));
    for(const s of d.schedule)content.append(node('div',s.text,'jobline'));
    const trips=entries().filter(e=>e.kind==='task'&&!e.done&&e.due>Date.now()/1000);
    if(trips.length){
      const box=node('details','','agentForm');
      box.append(node('summary','实时交通 · Google Maps'),node('small','按现在出发估算。仅在确认后将起点和目的地发送至 Google Routes，可能计费。密钥与地址不写入数据库。'));
      const dest=node('select');
      for(const t of trips)dest.add(new Option(t.title+' · '+new Date(t.due*1000).toLocaleString(),t.id));
      const field=(name,type='text')=>{
        const label=node('label',name),input=node('input');input.type=type;input.autocomplete='off';
        if(type==='number'){input.min=0;input.max=180;input.value=0}
        label.append(input);box.append(label);return input;
      };
      box.append(dest);
      const origin=field('起点'),destination=field('目的地'),key=field('本次 Google Routes API Key','password'),
        parking=field('停车分钟','number'),walk=field('步行分钟','number');
      const check=title=>{const input=node('input'),label=node('label','','inline');input.type='checkbox';label.append(input,title);box.append(label);return input};
      const rain=check('一并联网查设置城市天气，降雨概率 ≥60% 时多留 15 分钟');
      const watch=check('本次服务期间在预计出发前最多再查 3 次并提醒，关闭网页仍有效');
      const report=node('p'),watches=node('div');
      async function refresh(){
        const {active}=await api('traffic',{op:'status'});
        watches.replaceChildren();
        for(const t of trips.filter(t=>active.includes(t.id)))watches.append(button('停止路线跟踪 · '+t.title,async()=>{
          await api('traffic',{op:'stop',id:t.id});await refresh();
        },'secondary'));
      }
      const query=button('核对并查询路线',async()=>{
        const t=trips.find(t=>t.id===Number(dest.value));
        const data={op:'query',id:t.id,origin:origin.value,destination:destination.value,key:key.value,
          parking:parking.valueAsNumber,walk:walk.valueAsNumber,rain:0,watch:watch.checked,confirmed:true};
        if(!data.origin||!data.destination||!data.key)throw Error('请填写起点、目的地和 Routes API Key。');
        if(!confirm('发送给 Google Maps 查询路线？\n'+data.origin+' → '+data.destination+'\n'+(data.watch?'含后台刷新最多 4 次请求。':'仅查询一次。')))return;
        query.disabled=true;report.textContent='正在查询…';key.value='';
        try{
          let note='';
          if(rain.checked){
            const day=new Date(t.due*1000);
            const date=new Date(+day-day.getTimezoneOffset()*60000).toISOString().slice(0,10);
            const w=await ui.weather();
            const chance=w.next_days?.find(x=>x.date===date)?.rain_chance_pct;
            note=chance==null?'暂无对应预报。':w.location+' 降雨概率 '+chance+'%。';
            if(chance>=60)data.rain=15;
          }
          if(!box.isConnected)return;
          const r=await api('traffic',data);
          report.textContent=note+r.text+(r.active?' 已开启本次跟踪。':'');
          await refresh();
        }catch(e){report.textContent=e.message}finally{query.disabled=false}
      },'primary');
      box.append(query,report,watches);content.append(box);await refresh();
      const forecast=node('div','','agentForm');
      content.append(button('联网结合天气估算出发时间',async()=>{
        forecast.textContent='查询设置城市的天气…';
        const w=await ui.weather();
        if(!w.next_days)throw Error('请检查设置中的城市。');
        forecast.replaceChildren(node('small',w.location+' · 预报降雨概率达到 60% 时建议额外留 15 分钟，路况由你填写。'));
        for(const trip of trips){
          if(!trip.travel)continue;
          const arrival=new Date(trip.due*1000);
          const date=new Date(+arrival-arrival.getTimezoneOffset()*60000).toISOString().slice(0,10);
          const day=w.next_days.find(x=>x.date===date);
          if(day?.rain_chance_pct==null)continue;
          const extra=day.rain_chance_pct>=60?15:0;
          const leave=new Date((trip.due-60*(trip.buffer+trip.travel+extra))*1000);
          forecast.append(node('div',trip.title+' · 降雨概率 '+day.rain_chance_pct+'% · 建议 '+leave.toLocaleString('zh-CN',{hourCycle:'h23'})+' 出发。'));
          if(extra)forecast.append(button('核对并调整预留时间',()=>edit('task',{...trip,buffer:Math.min(240,trip.buffer+extra)}),'secondary'));
        }
        if(forecast.children.length===1)forecast.append(node('p','暂无对应日期的天气预报。'));
      },'secondary'),forecast);
    }
    content.append(button('添加待办',()=>edit('task'),'secondary'),node('small','FRIDAY · 工作集占用靠前的程序（含共享内存）'));
    for(const p of d.top)content.append(node('div',p.app+' · '+p.mb+' MB'));
    if(!d.top.length)content.append(node('p','暂时无法读取进程。'));
    content.append(node('p',d.storage),button('查看安全建议',ui.review,'secondary'));
  }
  async function poll(){
    if(polling||document.hidden||!$('sleeping').hidden)return;
    polling=true;
    try{
      const [d,jobs]=await Promise.all([api('insight'),api('agents',{op:'count'})]);
      $('queueCount').textContent=jobs.active?' · '+jobs.active:'';
      $('contextState').textContent=d.context.state|| (d.schedule.length?d.schedule.length+' 条日程建议':'查看建议');
    }catch{}finally{polling=false}
  }
  $('agentHub').onclick=()=>open().catch(failure);
  $('contextTile').onclick=()=>insights().catch(failure);
  poll();setInterval(poll,12000);
  setInterval(()=>{if(listing?.isConnected&&!document.hidden)send({op:'list'}).catch(()=>{})},2200);
  return {open,insights,audit,project};
}
