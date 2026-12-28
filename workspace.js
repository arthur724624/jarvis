import {projectDesk} from './project.js';
import {extras} from './companion_ui.js';
import {download} from './transfer.js';
import {connectPhone} from './live.js';

const categories={preference:'个人偏好',episode:'事件经历',procedure:'操作经验',project:'项目进展'};
const owners={shared:'共享',jarvis:'JARVIS',friday:'FRIDAY'};
const states={partial:'部分完成',paused:'待恢复',waiting:'排队中',running:'处理中',done:'已完成',cancelled:'已取消',failed:'未完成'};
export function entryInfo(e){
  if(e.kind==='memory')return [categories[e.category],e.project,owners[e.owner],e.inactive?'已停用':e.expires&&e.expires<=Date.now()/1000?'已到期':null].filter(Boolean).join(' · ');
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
    const inactive=add('inactive','暂停检索');inactive.type='checkbox';inactive.checked=!!e.inactive;
    const expiry=add('expires','有效至（留空为长期）');expiry.type='datetime-local';
    if(e.expires){
      const d=new Date(e.expires*1000);expiry.value=new Date(+d-d.getTimezoneOffset()*60000).toISOString().slice(0,16);
    }
    if(e.created_on)box.append(node('small','创建 '+new Date(e.created_on*1000).toLocaleString()+' · 最近复核 '+new Date(e.reviewed*1000).toLocaleString()));
    const type=add('category','记忆类型',categories);
    add('owner','供哪位本机助理检索',owners);
    const project=add('project','项目名或已有完整编号');
    const unique=node('input'),label=node('label','','inline');
    unique.type='checkbox';unique.checked=!e.project;
    label.append(unique,'创建独立项目编号，隔离同名项目。续写请在工作台选择原项目。');
    project.parentElement.append(label);fields.newProject=unique;
    type.onchange=()=>{project.parentElement.hidden=type.value!=='project';project.required=!project.parentElement.hidden};
    type.onchange();
  }
  $('editor').insertBefore(box,$('edits'));
  return ()=>Object.fromEntries(Object.entries(fields).map(([k,f])=>[k,f.type==='checkbox'?f.checked:k==='expires'?(f.value?Date.parse(f.value)/1000:0):task?Number(f.value):f.value]));
}

export function makeWorkspace(ui){
  const {$,api,node,button,dialog,toast,failure,edit,role,entries}=ui;
  let activeProject='',includeProjects=false,panel=null,listing=null,last='',polling=false;
  const project=()=>activeProject;
  const audit=projectDesk({...ui,discuss:goal=>open(goal,false)});
  const {home,mobile}=extras(ui);
  const {live,disconnect}=connectPhone(ui);
  let learning=false;
  async function learn(op='status',version,group){
    const box=dialog('本机学习偏好'),form=node('div','','agentForm');box.append(form);
    const data=await api('learning',{op,version,role:group?.role,topic:group?.topic,confirmed:op!=='status'});
    learning=data.enabled;
    form.append(node('strong',learning?'已启用 · 本机统计':'未启用'),
      node('p','按助理和类别统计近 90 天最近 20 次结果。快速回答多次不满意时，自动模式优先深度分析。只参考一条经验时，满意度可调整同等匹配经验的顺序。统计最多保留 200 项，关联记忆编号和版本，不复制问答。关闭后停止记录和使用。'),
      button(learning?'关闭学习':'开启学习',()=>learn(learning?'off':'on'),'primary'));
    for(const g of data.groups){
      const name=owners[g.role]+' · '+g.topic;
      const row=node('div',[name+' · '+g.count+' 次',g.verified+' 次应用验证成功，'+g.failures+' 次未完成',
        g.style,g.hint,g.deepen?'自动偏好深度推理':''].filter(Boolean).join(' / '),'jobline');
      row.append(button('忘记这组反馈',()=>{
        if(confirm('清除 '+name+' 的全部统计和反馈？保留任务、记忆及其他类别。'))return learn('forget',g.version,g);
      },'more'));
      form.append(row);
    }
    if(data.undo){
      const u=data.undo,names={good:'满意',bad:'不满意',short:'简短',steps:'分步骤',detail:'详细'};
      const label=u.role.toUpperCase()+' · '+u.topic+' · '+names[u.chosen]+' → '+(names[u.previous]||'无评分');
      form.append(node('small',label),button('撤销最近反馈',()=>{
        if(confirm('确认回退这次反馈？'+label))return learn('undo',u.seq);
      },'secondary'));
    }
    form.append(button('清空学习统计',()=>{if(confirm('删除学习统计和回答偏好？保留任务和记忆。'))return learn('clear')},'secondary'),
      button('返回工作台',()=>open(),'secondary'));
  }
  async function build(goal='',fields=[],persist=false,old={}){
    const box=dialog('开发离线应用'),form=node('div','','agentForm');box.append(form);
    const plan=await api('agents',{op:'plan',kind:'builder'});
    const prompt=node('textarea'),must=node('input'),keep=node('input'),label=node('label','','inline');
    prompt.rows=4;prompt.maxLength=600;prompt.value=goal;prompt.placeholder='例：做一个学生记账本，记录项目、金额、消费日期与类别。';
    must.placeholder='必需字段，用逗号分隔，例如 项目，金额';must.value=fields.join('，');
    const type=node('select'),action=node('input'),expected=node('input'),info=node('small'),steps=node('div','','agentForm');
    type.add(new Option('记录管理 · 单表与统计','table'));type.add(new Option('交互网页 · 模型编写 HTML / CSS / JS','web'));
    type.value=old.interactive?'web':'table';type.setAttribute('aria-label','开发类型');
    action.placeholder='验收按钮名称，例如 加一';expected.placeholder='点击后新出现的独立一行文字，例如 1';
    [action.value,expected.value]=old.accept||['',''];action.maxLength=expected.maxLength=80;
    type.onchange=()=>{
      const web=type.value==='web';must.hidden=web;action.hidden=expected.hidden=!web;
      info.textContent=web?'编写独立交互页并在临时浏览器的隔离框架中运行。只提交可信需求，不输入隐私。可填一项点击验收条件。':'模型设计 2 至 9 个字段，生成可搜索、编辑、汇总和备份的独立 HTML。';
      prompt.placeholder=web?'例：制作计数器，初始为 0，点击加一后单独显示数字 1。':'例：做一个学生记账本，记录项目、金额、消费日期与类别。';
      const list=web?['根据需求编写前端代码','检查基础控件和脚本限制','断网测试页面、脚本、宽度与指定交互','根据失败反馈重写，最多三版']:plan.steps;
      steps.replaceChildren(...list.map((s,i)=>node('div',(i+1)+'  '+s)));
    };
    type.onchange();
    form.append(type,info,prompt,must,action,expected,steps,node('small','需要本机模型、Node.js、Playwright 和 Chrome 或 Edge。'));
    keep.type='checkbox';keep.checked=persist;label.append(keep,'将需求、设计和测试检查点保留在本机');
    const run=button('确认开发并测试',async()=>{
      if(!prompt.value.trim())return prompt.focus();
      const interactive=type.value==='web',accept=interactive?[action.value.trim(),expected.value.trim()].filter(Boolean):[];
      if(accept.length===1)throw Error('请同时填写验收按钮与结果，或同时留空。');
      run.disabled=true;
      try{
        await send({op:'add',role:'friday',kind:'builder',text:prompt.value.trim(),confirmed:true,persist:keep.checked,
          interactive,accept,fields:interactive?[]:must.value.split(/[,，]/).map(s=>s.trim()).filter(Boolean)});
        if(form.isConnected)await open();
      }finally{run.disabled=false}
    },'primary');
    form.append(label,run,button('返回工作台',()=>open(),'secondary'));
  }
  const study=(query='')=>special('research',query);
  async function special(kind,goal='',source='',agent=role(),persist=false){
    const online=kind==='research',title=online?'公开资料研究':'生成离线课表';
    const body=dialog(title),box=node('div','','agentForm');body.append(box);
    const plan=await api('agents',{op:'plan',kind,text:title});
    const query=node('input'),courses=node('textarea'),keep=node('input'),label=node('label','','inline');
    query.placeholder='只输入公开关键词，例如 solar cell';query.value=goal;query.maxLength=160;
    courses.value=source||plan.example||'';courses.rows=6;courses.maxLength=4000;
    box.append(node('small',online?'向 Wikipedia、Crossref 和 Europe PMC 查询公开关键词。报告包含资料摘录和书目核对，请打开原文核实结论。':
      '以下为可编辑的课程数据。每行填课程 | 星期 | 起止时间 | 地点。同名课程只选一个时段。讲座和实验课请用不同名称。'),online?query:courses);
    plan.steps.forEach((step,i)=>box.append(node('div',(i+1)+'  '+step)));
    const review=node('input'),gate=node('label','','inline');review.type='checkbox';
    if(!online){gate.append(review,'初排后暂停，先查看冲突再继续');box.append(gate)}
    else{review.checked=true;gate.append(review,'本机模型解读摘录并逐条匹配原文引句（耗时较长）');box.append(gate)}
    keep.type='checkbox';keep.checked=persist;label.append(keep,'保留本机检查点与结果，重启后手动恢复');
    const run=button(online?'确认检索范围':'确认并生成课表',async()=>{
      const text=online?query.value.trim():goal||title;
      if(!text)return query.focus();
      if(online&&!confirm('将以下关键词发送给 Wikipedia、Crossref 和 Europe PMC 并读取相关资料？\n'+text))return;
      run.disabled=true;
      try{
        await send({op:'add',kind,role:agent,text,source:online?undefined:courses.value,online,extended:online,digest:online&&review.checked,confirmed:true,persist:keep.checked,reviewFirst:review.checked});
        if(box.isConnected)await open();
      }finally{run.disabled=false}
    },'primary');
    box.append(label,run,button('返回工作台',()=>open(),'secondary'));
  }
  function chooseProject(name){
    if(name!==activeProject){activeProject=name;last='';listing?.replaceChildren();ui.reset();send({op:'list'}).catch(failure)}
  }
  function lanes(roles={}){
    for(const role of ['jarvis','friday']){
      const lane=$(role+'Lane'),state=roles[role];
      lane.dataset.working=String(state==='running'||state==='waiting');
      lane.textContent=role[0].toUpperCase()+' · '+(state==='idle'?'空闲':states[state]||'—');
      lane.title=role.toUpperCase()+' 工作队列';
    }
  }
  let latest=0;
  function draw(data){
    if(data.revision&&data.revision<=latest)return;
    latest=data.revision||latest;
    delete data.revision;delete data.at;
    lanes(Object.fromEntries(['jarvis','friday'].map(role=>[role,data.jobs.find(j=>j.role===role&&['running','waiting'].includes(j.status))?.status||'idle'])));
    const count=data.jobs.filter(j=>['waiting','running'].includes(j.status)).length;
    $('queueCount').textContent=count?' · '+count:'';
    if(!listing?.isConnected||last===JSON.stringify(data))return;
    last=JSON.stringify(data);listing.replaceChildren();
    $('runtimePolicy').textContent=data.runtime?.policy||'按需调度';
    for(const agent of ['jarvis','friday']){
      const jobs=data.jobs.filter(j=>j.role===agent&&(includeProjects||(j.project||'')===activeProject));
      const section=node('section','','agentColumn'),header=node('div','','row');
      header.append(node('strong',owners[agent]),node('small',data.turns[agent]+' 轮工作记忆'),
        button('清空',async()=>{
          if(confirm('清空该助理在所有项目的队列和工作记忆？未完成任务将取消。'))await send({op:'clear',role:agent});
        },'more'));
      section.append(header);
      if(!jobs.length)section.append(node('p',agent==='jarvis'?'安排生活、日程和优先级':'分析技术问题、系统和项目'));
      for(const job of jobs){
        const item=node('div','','jobline');
        const tag={team:'联合复核',analysis:job.mode==='deep'?'深度':'2B',research:'公开检索',timetable:'离线生成',builder:'应用开发'}[job.kind]||'本机读取';
        item.append(node('small',[states[job.status],tag,job.persist?'本机保留':'本次会话'].join(' · ')),node('div',job.text));
        if(job.phase&&job.status==='running')item.append(node('small',job.phase+'…'));
        if(job.bibliography)item.append(node('small',job.bibliography.total?
          '书目信息一致 '+job.bibliography.verified+' / '+job.bibliography.total+' · 结论需读原文核实':'没有可回查的匹配书目'));
        if(job.handoff){
          const h=job.handoff;
          if(job.opinions){
            const other=agent==='jarvis'?'friday':'jarvis',models=job.models||{};
            const same=models.jarvis&&models.jarvis===models.friday;
            item.append(node('small',same?'共享模型档位 · '+models.jarvis:
              'JARVIS '+(models.jarvis||'未报告')+' · FRIDAY '+(models.friday||'未报告')));
            for(const [label,value] of [
              ['方案 · '+owners[agent],job.opinions[agent]],['复核意见 · '+owners[other],job.opinions[other]],
              ['分歧',job.review==='分歧'?job.verdict:job.review],['最终建议',job.verdict],
              ['依据',job.opinions.sample||'仅依据本次输入，未采样。\n'+job.text]]){
              const fold=node('details');
              fold.append(node('summary',label),node('div',value||'缺失 · 请核对后恢复','log'));item.append(fold);
            }
          }
          item.append(node('p','JARVIS · '+h.jarvis+'　FRIDAY · '+h.friday+'　复核 · '+h.review));
          if(job.missing?.length)item.append(node('small','恢复时仅补缺项，已过期的资源采样与相关意见会重新获取。'));
        }
        if(job.sources?.length){
          const refs=node('details');refs.append(node('summary','参考经验 · '+job.sources.length+' 条'));
          for(const s of job.sources){
            const saved=entries().find(e=>e.id===s.id&&e.kind==='memory'&&e.revision===s.revision&&
              [agent,'shared'].includes(e.owner)&&(e.category==='procedure'||(e.category==='project'&&e.project===job.project)));
            refs.append(node('p','#'+s.id+' · v'+s.revision+' · '+(saved?.title||'当前版本不可用')));
          }
          item.append(refs);
        }
        if(job.log.length)item.append(node('p',job.log.join(' → ')));
        for(const s of Object.values(job.graph||{}))
          item.append(node('small',s.tool+' · '+s.state+' · 本轮及连续失败尝试 '+s.attempts+' · '+s.evidence));
        if(job.status==='paused'&&job.preview)item.append(node('div',job.preview,'log'));
        if(['waiting','running'].includes(job.status)&&['team','workflow','research','timetable','builder'].includes(job.kind))
          item.append(job.pause?node('small','本步结束后暂停'):button('暂停任务',()=>send({op:'pause',id:job.id}),'more'));
        if(['paused','partial'].includes(job.status))item.append(button('恢复任务',()=>{
          const online=job.kind==='research';
          if(confirm('从有效检查点继续？过期信息将重新读取。'+(online?'\n允许再次向 Wikipedia、Crossref'+(job.extended?' 和 Europe PMC':'')+' 查询 '+job.text:'')+(job.share?'将检索授权资料。':'')))return send({op:'resume',id:job.id,confirmed:true,online});
        },'more'));
        if(['waiting','running','paused'].includes(job.status))item.append(button('取消任务',()=>send({op:'cancel',id:job.id}),'more'));
        if(job.lesson&&job.status!=='done')item.append(node('small',job.lesson));
        if(job.lesson&&job.status==='done')item.append(button('审核经验草稿',()=>{
          if(!confirm('请先独立复测并核对实际结果。已复测通过，继续审核草稿？'))return;
          edit('memory',{title:job.lesson,owner:agent,
          category:job.project?'project':'procedure',project:job.project})},'more'));
        if(learning&&job.lesson){
          const rating=node('select');rating.setAttribute('aria-label','本次反馈');
          for(const [value,name] of Object.entries({'':'给本次反馈…',good:'有帮助',bad:'没解决',short:'同类回答更简短',steps:'同类回答分步骤',detail:'同类回答更详细'}))
            rating.add(new Option(name,value));
          rating.onchange=async()=>{
            if(!rating.value)return;
            try{await api('agents',{op:'feedback',id:job.id,rating:rating.value});toast('已更新本机学习偏好。')}catch(e){failure(e)}
          };
          item.append(rating);
        }
        if(['done','partial'].includes(job.status)){
          const result=node('details');result.append(node('summary','查看结果'),node('div',job.result,'log'));
          item.append(result);
          for(const [i,url] of (job.links||[]).entries()){
            if(!/^https:\/\/(?:(?:en|zh)\.wikipedia\.org|doi\.org|europepmc\.org)\//.test(url))continue;
            const link=node('a','原文 ['+(i+1)+'] ');link.href=url;link.target='_blank';link.rel='noopener noreferrer';result.append(link);
          }
          if(job.kind==='research')item.append(button('下载研究报告',()=>download('Research.txt',job.result,'text/plain;charset=utf-8'),'secondary'));
          if(job.kind==='builder')item.append(button('下载验收版应用',async()=>{
            const file=await api('agents',{op:'download',id:job.id});
            download('Jarvis-App.html',file.html,'text/html;charset=utf-8');
          },'primary'));
          if(job.kind==='builder'&&!job.interactive&&job.status==='done')item.append(button('验证并下载 Python + SQLite 项目',async()=>{
            const file=await api('agents',{op:'project',id:job.id});
            download('Jarvis-Project.zip',Uint8Array.from(atob(file.zip),c=>c.charCodeAt(0)),'application/zip');
          },'secondary'));
          if(job.kind==='timetable')item.append(button('下载课表应用',async()=>{
            const file=await api('agents',{op:'download',id:job.id});
            download('Timetable.html',file.html,'text/html;charset=utf-8');
          },'primary'));
          item.append(button('未解决 · 制定改进方案',()=>{
            $('workerText').value=('上次目标 '+job.text.slice(0,340)+'\n以下是未解决的旧结果，仅作参考。分析可能失败原因，给出不同方案和验证步骤。\n'+job.result.slice(0,720));
            $('workerText').dispatchEvent(new Event('input'));$('workerText').focus();
          },'more'));
        }else if(job.status==='failed')item.append(node('p',job.result));
        if(['failed','cancelled'].includes(job.status))item.append(button('重新编辑',()=>{
          if(job.kind==='builder')return build(job.text,job.fields,job.persist,job);
          if(['research','timetable'].includes(job.kind))return special(job.kind,job.text,job.source,agent,job.persist);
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
    if(autoPlan&&/(?:课表|时间表系统|timetable)/i.test(goal))return special('timetable',goal);
    panel=dialog('双助理工作台');last='';
    const form=node('div','','agentForm'),header=node('div','','row');
    const who=node('select'),mode=node('select');
    who.id='workerRole';who.setAttribute('aria-label','负责助理');mode.setAttribute('aria-label','使用模型');
    for(const name of ['jarvis','friday'])who.add(new Option(owners[name],name));
    who.value=role();
    mode.add(new Option('自动分层','auto'));mode.add(new Option('快速 2B','fast'));mode.add(new Option('深度','deep'));
    header.append(who,mode);
    const text=node('textarea');text.rows=3;text.maxLength=1200;text.id='workerText';text.placeholder='给这位助理安排一项分析任务…';
    text.value=goal;
    const share=node('input');share.type='checkbox';
    const label=node('label','','inline');label.append(share,'检索共享记忆和该助理的记忆');
    const persist=node('input');persist.type='checkbox';
    const keep=node('label','','inline');keep.append(persist,'将任务和结果保留在本机数据库，重启后手动恢复');
    const runtime=node('small');runtime.id='runtimePolicy';
    const options=()=>({role:who.value,project:activeProject,text:text.value.trim(),persist:persist.checked,auto:mode.value==='auto',deep:mode.value==='deep'});
    const drafts=new Map();
    let editVersion=0;
    function changed(){
      editVersion++;
      preview.replaceChildren();
    }
    function submitted(version){
      if(editVersion!==version||!text.isConnected)return;
      text.value='';evidence.checked=false;changed();
    }
    const team=button('双助理联合复核',async()=>{
      if(!text.value.trim())return text.focus();
      const resources=evidence.checked;
      if(!confirm('两位助理将共享这次输入并独立分析，再由所选助理核对分歧。不会读取私人记忆或操作电脑。'+
        (resources?'将读取 CPU、内存、磁盘和占用靠前的程序名称。若开启保留任务，采样也会随结果保存。':'')))return;
      const version=editVersion;
      team.disabled=true;
      try{await send({op:'add',...options(),kind:'team',resources,confirmed:true});submitted(version)}finally{team.disabled=false}
    },'secondary');
    const submit=button('加入队列',async()=>{
      if(!text.value.trim())return text.focus();
      const version=editVersion;
      submit.disabled=true;
      try{await send({op:'add',...options(),share:share.checked});submitted(version)}
      finally{submit.disabled=false}
    },'primary');
    const preview=node('div','','agentForm');
    const plan=button('生成多步计划',async()=>{
      changed();
      const version=editVersion;
      const job={op:'add',kind:'workflow',...options(),share:share.checked,confirmed:true};
      const result=await api('agents',{...job,op:'plan'});
      if(version!==editVersion||!preview.isConnected)return;
      if(result.kind==='timetable')return special('timetable',job.text,'',job.role,job.persist);
      preview.replaceChildren(node('small',owners[job.role]+' · 只读执行'),node('div',job.text,'jobline'));
      result.steps.forEach((step,i)=>preview.append(node('div',(i+1)+'  '+step)));
      const run=button('确认并加入队列',async()=>{
        run.disabled=true;
        try{await send(job);submitted(version)}finally{run.disabled=false}
      },'primary');
      preview.append(run,button('取消计划',()=>preview.replaceChildren(),'secondary'));
    },'secondary');
    for(const field of [who,mode,text,share,persist])field.addEventListener('input',changed);
    header.append(submit);
    const shortcuts=node('div','','row');
    shortcuts.append(button('规划待办',()=>send({op:'add',project:activeProject,role:'jarvis',kind:'schedule',text:'倒推任务与出发时间'}),'secondary'),
      button('检查资源',()=>send({op:'add',project:activeProject,role:'friday',kind:'health',text:'分析进程与磁盘空间'}),'secondary'),
      button('检查网页项目',()=>audit('检查网页布局'),'secondary'));
    const tools=node('div','','row');
    tools.append(button('生成课表',()=>special('timetable','','',who.value,persist.checked),'secondary'),
      button('公开研究',()=>special('research','','',who.value,persist.checked),'secondary'),
      button('手机同步',mobile,'secondary'),button('智能家居',home,'secondary'));
    const actions=node('div','','row');actions.append(plan,team);
    const extra=node('div','','row');
    extra.append(button('开发应用',()=>build(text.value,[],persist.checked),'secondary'),
      button('手机直连',live,'secondary'),button('学习偏好',()=>learn(),'secondary'));
    form.append(tools,extra);
    const evidence=node('input'),resourceLabel=node('label','','inline');evidence.type='checkbox';
    resourceLabel.append(evidence,'联合复核时附上电脑资源和进程采样');form.append(resourceLabel);
    form.append(header,text,label,keep,actions,preview,shortcuts,runtime,node('small','只读分析。勾选检索后参考已审核经验，多步计划也会查知识库。最近 4 轮工作记忆随服务退出清空。队列最多保留 36 项。'));
    const scope=node('select');scope.setAttribute('aria-label','当前项目');
    scope.add(new Option('不引用项目记忆',''));
    for(const name of new Set(entries().filter(e=>e.category==='project').map(e=>e.project)))scope.add(new Option(name,name));
    includeProjects=false;
    const all=node('input'),history=node('label','','inline');
    all.type='checkbox';history.hidden=!!activeProject;
    history.append(all,'同时查看其他项目的任务记录');
    all.onchange=()=>{
      includeProjects=!activeProject&&all.checked;
      last='';listing.replaceChildren();send({op:'list'}).catch(failure);
    };
    scope.value=activeProject;scope.onchange=()=>{
      drafts.set(activeProject,text.value);
      text.value=drafts.get(scope.value)||'';
      share.checked=persist.checked=evidence.checked=all.checked=includeProjects=false;
      history.hidden=!!scope.value;changed();chooseProject(scope.value);
    };
    const wrap=node('label','本页项目范围');wrap.append(scope);
    const save=button('新增项目记忆',()=>edit('memory',{category:'project',owner:'shared',project:activeProject}),'secondary');
    listing=node('div','','agentLists');
    panel.append(form,wrap,history,save,listing);
    learning=(await api('learning')).enabled;
    await send({op:'list'});
    if(goal&&autoPlan&&preview.isConnected)plan.click();
  }
  async function insights(period='今日'){
    async function brief(panel,change={}){
      const data=await api('brief',{period,...change});
      if(!panel.isConnected)return;
      panel.replaceChildren(node('strong',period+' · 建议收件箱'),node('small','前 3 项 · '+new Date(data.now*1000).toLocaleString()+' · 仅预览，不播报或修改日程'));
      const configure=(label,op,params={})=>button(label,async()=>{
        if(confirm(label+'？仅影响建议收件箱。'))await brief(panel,{op,confirmed:true,...params});
      },'secondary');
      if(!data.items.length)panel.append(node('p',data.disabled?'建议已关闭':'暂无当前规则命中的事项。'));
      for(const item of data.items){
        const why=node('details');
        why.append(node('summary','为什么提醒我'),node('p',item.reason),node('small','有效至 '+new Date(item.until*1000).toLocaleString()));
        panel.append(node('div',item.kind+' · '+item.action),why,
          configure('稍后 30 分钟','snooze',{event:item.event}),configure('关闭此类建议','disable',{kind:item.kind}));
      }
      if(!data.disabled){
        const rules=node('details');
        rules.open=period==='这个周末别提醒这门课';
        rules.append(node('summary','规则与周末静默'),node('p','未来 24 小时 · 先看已到建议时间的事项。晚间优先补资料和解决冲突，其他时段优先看出发和截止。前台提示每天最多 3 次，间隔至少 2 分钟。沿用安静时段，专注计时、弹窗或演示时暂停。'));
        rules.append(configure(data.notifications?'关闭前台提示':'开启前台提示（不显示正文）','notifications',{enabled:!data.notifications}));
        const selected=data.projects.filter(name=>!project()||project()===name);
        for(const name of selected)rules.append(configure('这个周末静默彩排建议 · '+name,'weekend',{project:name}));
        rules.append(node('small',selected.length?'仅影响选中的课程彩排，吉隆坡时间周六零时至 '+new Date(data.until*1000).toLocaleString('zh-CN',{timeZone:'Asia/Kuala_Lumpur'})+'。独立闹钟不变。':'没有可选的课程彩排。独立闹钟不变。'));
        panel.append(rules,configure('关闭建议收件箱','disable',{kind:'全部'}));
      }
      panel.append(configure('恢复全部建议','reset'));
    }
    const body=dialog('工作状态与建议'),content=node('div','','agentForm');
    content.textContent='正在本机汇总…';body.append(content);
    const panel=node('section','','agentForm');
    body.prepend(panel);
    await brief(panel);
    const d=await api('insight',{details:true});
    if(!content.isConnected)return;
    const c=d.context;
    content.replaceChildren(node('small','前台活动'),node('div',c.state?[c.app,c.state,'空闲 '+c.idle+' 秒'].filter(Boolean).join(' · '):
      d.enabled?'暂时无法读取':'未开启，可在设置 → 主动提醒与后台唤醒中选择。'),
      node('small','JARVIS · 日程建议'));
    if(!d.schedule.length)content.append(node('p','请为待办填写截止时间及预计工时或通勤时间。'));
    if(d.plan){
      const {slots,warnings,missing}=d.plan;
      const time=t=>new Date(t*1000).toLocaleString('zh-CN',{day:'numeric',hour:'2-digit',minute:'2-digit',hour12:false});
      content.append(node('strong','接下来 24 小时 · 任务试排'),
        node('small','只纳入这段时间内到期的待办，按最早截止优先分配剩余工时。允许分段，避开通勤和预留时段。未扣除休息和未录入的课程，不会改动待办。'));
      for(const warning of warnings)content.append(node('p',warning,'warn'));
      if(missing)content.append(node('small',missing+' 项没有预计工时，未分配工作时间。'));
      for(const s of slots)content.append(node('div',time(s.start)+' – '+time(s.end)+' · '+s.title,'jobline'));
    }
    for(const s of d.schedule)content.append(node('div',s.text,'jobline'));
    for(const r of d.predictions||[])content.append(node('small',r.reason),
      button('核对建议 · '+r.title+' · '+new Date(r.due*1000).toLocaleString(),()=>edit('task',{title:r.title,due:r.due}),'secondary'));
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
  // Leave startup to the initial view and its status requests.
  let nextBrief=performance.now()+10000;
  const canSignal=()=>!document.hidden&&document.hasFocus()&&$('sleeping').hidden&&!$('modal').open;
  async function signalBrief(){
    if(!canSignal()||performance.now()<nextBrief)return;
    nextBrief=performance.now()+60000;
    const data=await api('brief',{op:'notify'});
    if(data.notify&&canSignal())toast('有新的建议，请查看工作状态。');
  }
  async function poll(){
    if(polling||document.hidden||!$('sleeping').hidden)return;
    polling=true;
    try{
      const [d,jobs]=await Promise.all([api('insight'),api('agents',{op:'count',roles:true})]);
      $('queueCount').textContent=jobs.active?' · '+jobs.active:'';
      if(!inStation())lanes(jobs.roles);
      signalBrief().catch(()=>{});
      $('contextState').textContent=d.context.state|| (d.schedule.length?d.schedule.length+' 条日程建议':'查看建议');
    }catch{lanes();$('queueCount').textContent=' · —'}finally{polling=false}
  }
  $('agentHub').onclick=()=>open().catch(failure);
  $('taskStation').onclick=$('agentHub').onclick;
  let loadingStation=false,shown='',stationRevision=0;
  const inStation=()=>document.documentElement.dataset.display==='command'&&!document.hidden&&$('sleeping').hidden;
  async function station(){
    if(!inStation()||loadingStation)return;
    loadingStation=true;
    try{
      const report=await api('agents',{op:'station'});
      if(!inStation())return;
      if(report.revision&&report.revision<=stationRevision)return;
      stationRevision=report.revision||stationRevision;
      delete report.revision;delete report.at;
      const snapshot=JSON.stringify(report);
      if(snapshot===shown&&document.body.dataset.inference)return;
      shown=snapshot;
      const {items,roles,inference}=report;
      document.body.dataset.inference=inference.active||inference.queued?'busy':'idle';
      lanes(roles);
      const joint=items.find(j=>j.kind==='team'&&j.status==='running');
      document.body.dataset.joint=joint?'on':'off';
      const current=items.find(j=>j.status==='running');
      const completed=current?.steps.filter(s=>s==='verified'||s==='done').length;
      document.body.dataset.progress=current?(current.steps.length?String(completed/current.steps.length):'unknown'):'';
      $('handoff').hidden=!joint;
      if(joint)$('handoff').textContent='JARVIS  ⇄  FRIDAY · '+(joint.phase||'联合复核')+(inference.queued?' · 推理排队中':'');
      $('agentStates').replaceChildren(...['jarvis','friday'].map(r=>{
        const line=node('div','','reading');
        line.append(node('span',owners[r]),node('strong',states[roles[r]]||'空闲'));
        return line;
      }));
      const names={workflow:'分步检查',team:'联合复核',builder:'应用开发',analysis:'本机分析',research:'研究报告',timetable:'排课',schedule:'日程',health:'资源检查'};
      const feed=$('jobFeed');
      feed.replaceChildren();
      if(!items.length)feed.hidden=true;else feed.hidden=false;
      for(const j of items){
        const entry=node('div','','stationEntry');
        entry.dataset.status=j.status;
        entry.append(node('strong',names[j.kind]||'本机任务'),node('small',owners[j.role]+' · '+states[j.status]));
        if(j.steps.length){
          const bar=node('div','','stepLine');
          bar.setAttribute('aria-label',j.steps.filter(s=>s==='verified'||s==='done').length+' / '+j.steps.length+' 步通过');
          for(const state of j.steps){
            const part=node('i');part.dataset.step=state;bar.append(part);
          }
          const current=j.steps.findIndex(s=>!['verified','done'].includes(s));
          entry.append(bar,node('small',current<0?'全部步骤已通过':'第 '+(current+1)+' 步 · '+(states[j.steps[current]]||j.steps[current])));
          if(j.steps.some(s=>['blocked','failed'].includes(s)))entry.append(button('检查阻塞',()=>open().catch(failure),'more'));
        }
        if(j.missing||j.review)entry.append(node('small',j.missing?j.missing+' 项待补充':j.review));
        feed.append(entry);
      }
      const all=inference.recent,r=all.at(-1),ms=v=>Number.isFinite(v)?v+' ms':'—';
      $('engineModel').textContent=r?'最近使用 · '+r.model:'暂无采样';
      const max=Math.max(1,...all.map(v=>v.elapsed||0));
      $('engineChart').replaceChildren(...all.map(v=>{
        const bar=node('i');bar.title='总耗时 '+ms(v.elapsed);
        bar.style.height=Math.max(2,100*v.elapsed/max)+'%';return bar;
      }));
      $('engineStats').textContent=(r?'首字 '+ms(r.first)+' · 总计 '+ms(r.elapsed)+'\n':'')+
        '推理中 '+inference.active+' · 排队 '+inference.queued;
    }catch{
      if(!inStation())return;
      shown='';lanes();delete document.body.dataset.inference;delete document.body.dataset.joint;
      delete document.body.dataset.progress;$('handoff').hidden=true;
      for(const id of ['engineChart','engineStats','agentStates','jobFeed'])$(id).replaceChildren();
      $('engineModel').textContent='暂时无法读取本机状态';
    }finally{loadingStation=false}
  }
  setInterval(station,2400);
  document.addEventListener('visibilitychange',station);
  $('contextTile').onclick=()=>insights().catch(failure);
  poll();setInterval(poll,12000);
  let fetchingList=false;
  setInterval(async()=>{
    if(fetchingList||!listing?.isConnected||document.hidden||!$('sleeping').hidden)return;
    fetchingList=true;
    try{await send({op:'list'})}catch{}finally{fetchingList=false}
  },2200);
  return {open,insights,audit,project,study,mobile,home,live,disconnect,learn,build,station};
}
