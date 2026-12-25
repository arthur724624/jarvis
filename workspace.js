import {projectDesk} from './project.js';

const categories={preference:'个人偏好',episode:'事件经历',procedure:'操作经验',project:'项目进展'};
const owners={shared:'共享',jarvis:'JARVIS',friday:'FRIDAY'};
const states={waiting:'排队中',running:'处理中',done:'已完成',cancelled:'已取消',failed:'未完成'};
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
  const audit=projectDesk(ui);
  function chooseProject(name){
    if(name!==activeProject){activeProject=name;ui.reset()}
  }
  function draw(data){
    const count=data.jobs.filter(j=>['waiting','running'].includes(j.status)).length;
    $('queueCount').textContent=count?' · '+count:'';
    if(!listing?.isConnected||last===JSON.stringify(data))return;
    last=JSON.stringify(data);listing.replaceChildren();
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
        item.append(node('small',states[job.status]+(job.kind==='analysis'?(job.mode==='deep'?' · 4B':' · 2B'):' · 本机读取')),node('div',job.text));
        if(job.phase&&job.status==='running')item.append(node('small',job.phase+'…'));
        if(job.log.length)item.append(node('p',job.log.join(' → ')));
        if(['waiting','running'].includes(job.status))item.append(button('取消任务',()=>send({op:'cancel',id:job.id}),'more'));
        if(job.status==='done'){
          const result=node('details');result.append(node('summary','查看结果'),node('div',job.result,'log'));
          item.append(result,button('保存为经验',()=>edit('memory',{title:job.result.slice(0,240),owner:agent,category:'procedure'}),'more'));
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
  async function open(goal=''){
    panel=dialog('双助理工作台');last='';
    const form=node('div','','agentForm'),header=node('div','','row');
    const who=node('select'),mode=node('select');
    who.id='workerRole';who.setAttribute('aria-label','负责助理');mode.setAttribute('aria-label','使用模型');
    for(const name of ['jarvis','friday'])who.add(new Option(owners[name],name));
    who.value=role();
    mode.add(new Option('快速 2B','fast'));mode.add(new Option('深度 4B','deep'));
    mode.value=who.value==='friday'?'deep':'fast';header.append(who,mode);
    const text=node('textarea');text.rows=3;text.maxLength=1200;text.id='workerText';text.placeholder='给这位助理安排一项分析任务…';
    text.value=goal;
    const share=node('input');share.type='checkbox';
    const label=node('label','','inline');label.append(share,'检索共享记忆和该助理的记忆');
    const submit=button('加入队列',async()=>{
      if(!text.value.trim())return text.focus();
      submit.disabled=true;
      try{await send({op:'add',text:text.value,role:who.value,share:share.checked,project:activeProject,deep:mode.value==='deep'});text.value=''}
      finally{submit.disabled=false}
    },'primary');
    const preview=node('div','','agentForm');
    const plan=button('生成多步计划',async()=>{
      const job={op:'add',kind:'workflow',role:who.value,text:text.value.trim(),project:activeProject,
        deep:mode.value==='deep',share:share.checked,confirmed:true};
      const result=await api('agents',{...job,op:'plan'});
      preview.replaceChildren(node('small',owners[job.role]+' · 只读执行'),node('div',job.text,'jobline'));
      result.steps.forEach((step,i)=>preview.append(node('div',(i+1)+'  '+step)));
      const run=button('确认并加入队列',async()=>{
        run.disabled=true;
        try{await send(job);preview.replaceChildren();text.value=''}finally{run.disabled=false}
      },'primary');
      preview.append(run,button('取消计划',()=>preview.replaceChildren(),'secondary'));
    },'secondary');
    for(const field of [who,mode,text,share])field.addEventListener('input',()=>preview.replaceChildren());
    header.append(submit);
    const shortcuts=node('div','','row');
    shortcuts.append(button('规划待办',()=>send({op:'add',role:'jarvis',kind:'schedule',text:'倒推任务与出发时间'}),'secondary'),
      button('检查资源',()=>send({op:'add',role:'friday',kind:'health',text:'分析进程与磁盘空间'}),'secondary'),
      button('检查网页项目',()=>audit('检查网页布局'),'secondary'));
    form.append(header,text,label,plan,preview,shortcuts,node('small','多步计划在勾选记忆时也会检索本机知识库。后台队列只读。两个助理分别保留最近 4 轮分析记录，模型繁忙时会依次推理。关闭页面仍可继续，退出服务后清空。'));
    const scope=node('select');scope.setAttribute('aria-label','当前项目');
    scope.add(new Option('不引用项目记忆',''));
    for(const name of new Set(entries().filter(e=>e.category==='project').map(e=>e.project)))scope.add(new Option(name,name));
    scope.value=activeProject;scope.onchange=()=>{preview.replaceChildren();chooseProject(scope.value)};
    const wrap=node('label','本页项目范围');wrap.append(scope);
    const save=button('新增项目记忆',()=>edit('memory',{category:'project',owner:'shared',project:activeProject}),'secondary');
    listing=node('div','','agentLists');
    panel.append(form,wrap,save,listing);await send({op:'list'});
    if(goal&&preview.isConnected)plan.click();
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
    const trips=entries().filter(e=>e.kind==='task'&&!e.done&&e.travel&&e.due>Date.now()/1000);
    if(trips.length){
      const forecast=node('div','','agentForm');
      content.append(button('联网结合天气估算出发时间',async()=>{
        forecast.textContent='查询设置城市的天气…';
        const w=await ui.weather();
        if(!w.next_days)throw Error('请检查设置中的城市。');
        forecast.replaceChildren(node('small',w.location+' · 预报降雨概率达到 60% 时建议额外留 15 分钟，路况由你填写。'));
        for(const trip of trips){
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
