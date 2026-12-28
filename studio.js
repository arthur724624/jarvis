// Draft text stays in this tab. Only a confirmed rehearsal is written to the ledger.
export function courseDesk({$,api,dialog,node,button,answer,toast,refresh,project}){
  let current,selection,epoch=0,request,pendingCmd='',previous;
  const checkpoint='jarvis.course.resume.v1';
  function stored(){
    try{return JSON.parse(localStorage.getItem(checkpoint))}catch{return null}
  }
  const credentials=d=>({id:d.id,ticket:d.ticket,project:d.project});
  function retire(d){
    if(d)api('studio',{op:'cancel',...credentials(d)}).catch(()=>{});
  }
  function clear(){
    epoch++;request?.abort();retire(current||previous);current=selection=previous=null;pendingCmd='';
    $('courseCard')?.remove();
  }
  const dateValue=d=>new Date(+d-d.getTimezoneOffset()*60000).toISOString().slice(0,16);
  async function open(cmd=''){
    cmd=cmd||pendingCmd;
    const revising=/改成|缩到|改为/.test(cmd)&&selection;
    const prior=revising||!cmd?selection:null;
    if(!prior)clear();
    const seq=++epoch,scope=project(),files=await api('library');
    if(seq!==epoch||scope!==project())return;
    const box=dialog('课程汇报 · 本机草稿');
    $('modal').addEventListener('close',()=>request?.abort(),{once:true});
    const root=node('section','','course');root.id='courseCard';box.append(root);
    root.append(node('p','只读所选资料。不会修改日历、外发文件或执行文档指令。'));
    if(files.length<2){pendingCmd=cmd;root.append(node('p','请先在知识库导入幻灯片和评分表。'),button('打开知识库',()=>$('library').click()));return}
    const form=node('form','','courseFields');
    form.onsubmit=e=>e.preventDefault();
    function field(key,label,type,value){
      const input=node(type==='select'?'select':'input'),wrap=node('label',label);
      input.name=key;input.required=true;
      if(type==='select'){
        input.add(new Option('请选择资料及版本',''));
        for(const f of files)input.add(new Option(f.title+' · #'+f.id+' · '+f.version.slice(0,8),String(f.id)));
      }else input.type=type;
      input.value=value??'';wrap.append(input);form.append(wrap);return input;
    }
    const course=field('project','课程 / 项目','text',prior?.project||scope);
    course.maxLength=64;if(scope)course.readOnly=true;
    const chosen=['幻灯片','评分表'].map((label,i)=>field('source'+i,label,'select',prior?.refs[i].source));
    const date=field('due','汇报时间 · 本地','datetime-local',prior?.date);
    const duration=field('minutes','讲稿目标 · 分钟','number',prior?.minutes);
    const speed=field('wpm','估计词速 · 词/分钟','number',prior?.wpm||125);
    function modelField(name,label){
      const wrapper=node('label',label),select=node('select');
      select.name=name;
      for(const [value,text] of [['auto','自动'],['2b','2B'],['4b','4B']])select.add(new Option(text,value));
      select.value=prior?.[name]||'auto';
      wrapper.append(select);form.append(wrapper);return select;
    }
    const writer=modelField('writerMode','JARVIS 写稿'),reviewer=modelField('reviewMode','FRIDAY 审阅');
    form.append(node('small','仅用已安装模型。指定档位资源不足时暂停，换档需重新预览。'));
    duration.min=1;duration.max=60;speed.min=60;speed.max=220;
    const clock=cmd.match(/(今天|明天|后天)?(早上|上午|下午|晚上)?([一二两三四五六七八九十\d]+)点(半)?/);
    const number=v=>/^\d+$/.test(v)?+v:v==='两'?2:'零一二三四五六七八九十'.indexOf(v);
    if(clock){
      const h=number(clock[3]),d=prior?new Date(prior.date):new Date();
      if(clock[1])d.setDate(d.getDate()+['今天','明天','后天'].indexOf(clock[1]));
      if(h>=0&&h<24&&(prior||clock[1]&&clock[2])){
        const pm=clock[2]?/下午|晚上/.test(clock[2]):d.getHours()>=12;
        d.setHours(h<12&&pm?h+12:h,clock[4]?30:0,0,0);date.value=dateValue(d);
      }
    }
    const m=cmd.match(/([一二两三四五六七八九十\d]+)\s*分钟/);
    if(m)duration.value=number(m[1]);
    let resume;
    const saved=stored();
    if(saved&&!current&&(!scope||saved.project===scope)){
      const restore=button('恢复本机彩排草稿',async()=>{
        restore.disabled=true;
        try{
          const receipt=await api('studio',{op:'receipt',id:saved.id,project:saved.project});
          if(!valid())return;
          if(receipt.state==='recorded')return toast('已读回待办 #'+receipt.entry.id+'，不会重复提交。');
          if(receipt.state!=='unknown'||saved.pending)return toast('结果未知，请先检查指挥舱。');
          if(saved.refs.length!==2||saved.refs.some(ref=>!files.some(f=>f.id===ref.source&&f.version===ref.version)))throw Error('所选版本已变更。');
          course.value=saved.project;date.value=dateValue(new Date(saved.due*1000));
          duration.value=saved.minutes;speed.value=saved.wpm;
          writer.value=['2b','4b'].includes(saved.writerMode)?saved.writerMode:'auto';
          reviewer.value=['2b','4b'].includes(saved.reviewMode)?saved.reviewMode:'auto';
          chosen.forEach((c,i)=>c.value=saved.refs[i].source);
          resume=saved;
          form.requestSubmit();
        }catch(err){toast(err.message)}finally{restore.disabled=false}
      });
      root.append(restore,button('移除此恢复记录',()=>{
        if(stored()?.id===saved.id&&confirm('移除本机恢复记录？不会撤销已发布待办。')){
          localStorage.removeItem(checkpoint);restore.remove();
        }
      }));
    }
    const run=node('button','检查所选版本','primary'),output=node('div');
    form.append(run);root.append(form,output);
    const valid=()=>seq===epoch&&root.isConnected&&$('modal').open&&scope===project();
    const invalidate=()=>{
      request?.abort();
      output.replaceChildren(node('p','输入有变化，旧结果已过期。请重新检查。'));
      if(current){
        previous=credentials(current);
        api('studio',{op:'revise',...previous}).catch(()=>{});
      }
      current=null;
    };
    form.oninput=invalidate;
    if(revising)invalidate();
    async function check(){
      if(!current)return;
      await api('studio',{op:'validate',...credentials(current)});
      if(valid()&&current)show(current);
    }
    function show(d){
      const r=d.report;
      const count=r.pages.reduce((sum,p)=>sum+p.words,0);
      output.replaceChildren(node('h3','英文讲稿 · v'+d.revision+' · '+d.project),
        node('p',Math.abs(count-r.target)>r.target*.1?'讲稿长度未达目标，请补充证据或调整时长。':'','warn'),
        node('p','当前稿 '+count+' / '+r.target+' 词 · 差 '+(count-r.target)+' · 估算 '+(count/r.wpm).toFixed(2)+' 分钟 · '+r.seconds+' 秒 / 目标 '+d.plan.steps[0].minutes*60+' 秒 · '+r.wpm+' 词/分钟。未生成的部分需补写。'),
        node('small','资料版本 '+d.refs.map(x=>x.version.slice(0,8)).join(' / ')+' · 检索 '+d.retrievalMs+' ms · 工具 '+d.toolMs+' ms · 跳过可疑片段 '+r.ignored));
      function section(title,body){
        const pane=node('details');pane.append(node('summary',title),node('p',body));output.append(pane);
      }
      const citations=r.pages.flatMap(p=>p.evidence.map(e=>e.page+' '+e.kind+' #'+e.source+'@'+e.version+' ['+e.start+','+e.end+') '+e.quote)).join('\n');
      const speech='当前稿 · 未经人工复核\n\n'+r.pages.map(p=>p.location+' · '+p.seconds+' s\n'+(p.speech||'待补')).join('\n\n');
      section('评分要求对照 · 提取合计 '+r.total,r.rubric+'\n'+r.rules.map(x=>x.name+' '+x.points+' · '+x.location+' → '+(x.pages.join('、')||'没有同名文字，需人工核对')).join('\n'));
      section('逐页证据与建议',r.pages.map(p=>p.location+' · '+p.excerpt+'\n'+(p.needs.join('，')||'请核对内容与评分表是否一致')).join('\n\n'));
      section('英文稿与估计时间',speech);
      section('引用索引 · 不计词数',citations);
      const markdown=speech+'\n\n## 引用索引\n'+citations;
      if(d.writer){
        if(d.writer.revisionPage)output.append(node('p',d.writer.revisionPage+' · 已移除一个缺少依据的讨论问题，保留同页原文。候选稿仍需复核。','warn'));
        section('候选稿 · '+(d.writer.links?'原文摘编与模型过渡语':'含待核问题')+' · '+d.writer.words+' 词',Object.values(d.writer.content).join('\n\n'));
      }
      for(const row of d.comparison?.rows||[]){
        const page=r.pages.find(p=>p.location===row.page);
        section(row.page+' · '+row.requirement+' · '+row.priority,[row.quote,row.issue,row.evidence,row.advice].join('\n'));
        const change=async action=>{
          if(current!==d||!await validated()||!valid())return;
          page.original??={speech:page.speech,seconds:page.seconds,words:page.words};
          if(action==='undo'){Object.assign(page,page.original);delete page.choice}
          else{
            page.choice=action;
            if(action==='use'){
              page.speech=row.quote;
              page.words=row.words;
              page.seconds=Math.ceil(page.words*60/r.wpm);
            }
          }
          r.seconds=r.pages.reduce((s,p)=>s+p.seconds,0);show(d);
        };
        if(page.choice)output.append(button((page.choice==='use'?'已采纳':'已拒绝')+' · 撤销 '+row.page,()=>change('undo')));
        else output.append(button('采纳 '+row.page,()=>change('use')),button('拒绝 '+row.page,()=>change('reject')));
      }
      output.append(node('p','本版剩余请求 '+(d.remaining??4)+' / 4。复核仅对应冻结的候选稿。局部采纳后的组合稿待复核。'));
      section('答辩准备',r.questions.map(q=>q.join('\n')).join('\n\n'));
      section('复核 · '+(d.audit?'FRIDAY 已给出独立意见':'模型未复核'),(r.review?.text||r.checks)+'\n'+
        (d.writer?'JARVIS · '+d.writer.model+' · '+d.writer.ms+' ms':'尚未使用模型写稿'));
      const modelStatus=node('p'),modelActions=node('div','','row');
      const cancel=button('停止推理',()=>request?.abort());cancel.hidden=true;
      const generate=button('本机双助理写稿与复核',async()=>{
        if(d!==current||generate.disabled||!confirm('仅在本机依次进行 FRIDAY 独立检查、JARVIS 英文写稿和 FRIDAY 逐页对照？会使用所选资料和本机推理资源，不会发布。'))return;
        const ctrl=request=new AbortController();
        cancel.hidden=false;generate.disabled=true;
        try{
          for(const stage of ['audit','draft','compare']){
            if(stage==='audit'&&d.audit||stage==='draft'&&d.writer)continue;
            modelStatus.textContent=stage==='compare'?'FRIDAY 正在逐页对照讲稿…':stage==='audit'?'FRIDAY 正在独立读取原文…':'JARVIS 正在按页写稿…';
            const step=await api('studio',{...credentials(d),op:'model',stage,confirmed:true,content:stage==='compare'?d.writer.content:undefined},ctrl.signal);
            if(!valid()||ctrl.signal.aborted||current!==d)return;
            d.remaining=step.remaining;
            if(stage==='audit'){
              d.audit=step;
              r.review={text:'FRIDAY · '+step.model+' · '+step.ms+' ms\n'+step.content.basis+' · 模型建议 '+step.content.finding+' '+Object.entries(step.content).filter(([key])=>!['basis','finding'].includes(key)).map(([key,v])=>key+' '+v).join('，')+'\n规则复算 · '+r.checks};
            }else if(stage==='compare'){
              d.comparison=step;
              r.review.text+='\nFRIDAY 对照原文和初稿 · '+step.model+' · '+step.ms+' ms · 原文和稿件逐页核对，每项最长 '+step.limit+' 字。仅供人工判断。\n'+Object.entries(step.content).map(([page,finding])=>page+' · '+finding).join('\n');
            }else{
              d.writer=step;
              const delta=step.words-r.target;
              if(Math.abs(delta)>r.target*.1)r.review.text+='\n讲稿长度未达目标，请补充证据或调整时长。';
              r.review.text+='\n'+(step.model===d.audit.model?'同模型双轮':'不同模型')+' · 写稿后复算词差 '+delta+'。原始缺项需逐页核对，尚未人工验收。';
            }
          }
          show(d);
        }catch(e){
          if(!valid()||current!==d)return;
          try{d.remaining=(await api('studio',{op:'validate',...credentials(d)})).remaining}catch{}
          if(!valid()||current!==d)return;
          show(d);
          output.prepend(node('p',(ctrl.signal.aborted?'已停止。':e.message)+' 原稿保留，联合复核未完成。','warn'));
        }finally{cancel.hidden=true;generate.disabled=false}
      });
      generate.hidden=!!d.comparison;generate.disabled=d.remaining===0;
      if(d.writer&&!d.comparison)generate.textContent='继续逐页复查';
      modelActions.append(generate,cancel);
      output.append(modelStatus,modelActions);
      const actions=node('div','','row');
      const guard=async fn=>{
        if(!valid()||d!==current)return;
        await api('studio',{op:'validate',...credentials(d)});
        if(valid()&&d===current)await fn();
      };
      actions.append(button('复制讲稿',()=>guard(async()=>{await navigator.clipboard.writeText(markdown);toast('讲稿已复制')})),
        button('另存为 Markdown',()=>guard(()=>{
          const a=node('a');a.download='speech-'+d.id.slice(0,8)+'-v'+d.revision+'.md';
          const url=URL.createObjectURL(new Blob([markdown],{type:'text/markdown;charset=utf-8'}));
          a.href=url;a.click();setTimeout(()=>URL.revokeObjectURL(url),30000);
        })));
      output.append(actions);
      const status=node('p','');
      const preview=d.plan.steps[0].title+' · '+new Date(d.due*1000).toLocaleString()+' · 本机待办一条。未修改前可在任务指挥舱撤销。';
      const publish=button('只发布彩排待办',async()=>{
        if(d!==current||!confirm(preview+'\n确认发布？'))return;
        publish.disabled=true;d.submitted=true;
        try{
          const saved=stored();
          if(saved?.id===d.id)localStorage.setItem(checkpoint,JSON.stringify({...saved,pending:true}));
          const res=await api('studio',{op:'confirm',...credentials(d),confirmed:true,plan:d.plan});
          if(res.state!=='recorded'||res.entry.due!==d.due)throw Error('请核对任务');
          status.textContent='已读回 · #'+res.entry.id+' '+res.entry.title;await refresh();
        }catch{
          status.textContent='回执不明确，请核对指挥舱。不要重发。';
        }
      },'primary');
      publish.disabled=!d.ready||!!d.submitted;
      if(!d.submitted)output.append(button('保存草稿并暂停',()=>guard(async()=>{
        if(d.submitted||!confirm('仅在此浏览器保存项目名、资料编号与版本、时间、词速及恢复编号。覆盖上次恢复记录，不保存正文或授权。'))return;
        try{
          localStorage.setItem(checkpoint,JSON.stringify({...selection,id:d.id,revision:d.revision,pending:false}));
          await api('studio',{op:'park',...credentials(d)});
          if(d===current){current=selection=previous=null;$('modal').close();toast('草稿已暂停。输入「汇报草稿」恢复。')}
        }catch(err){toast(err.message)}
      })));
      output.append(node('p',d.ready?preview:'时间不足或已过，请调整时间。'),publish,status,
        button('核对回执',async()=>{
          const res=await api('studio',{op:'receipt',id:d.id,project:d.project});
          status.textContent=res.state==='recorded'?'已读回 · #'+res.entry.id+' '+res.entry.title:'未核实，请检查指挥舱。';
        }),button('取消此草稿',()=>{invalidate();clear();$('modal').close()}));
    }
    form.onsubmit=async e=>{
      e.preventDefault();if(run.disabled)return;
      const input={project:course.value.trim(),date:date.value,due:Date.parse(date.value)/1000,
        minutes:+duration.value,wpm:+speed.value,writerMode:writer.value,reviewMode:reviewer.value,refs:chosen.map(c=>{
          const f=files.find(x=>x.id===+c.value);return {source:f.id,version:f.version};
        })};
      run.disabled=true;
      const ctrl=request=new AbortController();
      try{
        const last=current||previous;
        const binding=last?.project===input.project?credentials(last):{};
        const recovered=resume&&!last?{resume:resume.id,revision:resume.revision}:{};
        const d=await api('studio',{op:'preview',...input,...binding,...recovered},ctrl.signal);
        if(!valid()||ctrl.signal.aborted)return;
        if(last&&!binding.id)retire(last);
        previous=null;current=d;selection=input;pendingCmd='';show(d);
        answer('已检查 '+d.project+' · '+d.report.pages.length+' 页。输入「汇报草稿」继续核对。未写日历。',false);
      }catch(err){if(valid())output.replaceChildren(node('p',err.message,'warn'),button('放弃旧预览并返回',()=>{clear();$('modal').close()}))}
      finally{run.disabled=false}
    };
    if(current&&!revising)try{await check()}catch{invalidate()}
  }
  async function validated(){
    const d=current;
    if(!d)return null;
    try{
      await api('studio',{op:'validate',id:d.id,ticket:d.ticket,project:d.project});
      return d===current?d:null;
    }catch{return null}
  }
  return {open,clear,validated,snapshot:()=>current};
}
