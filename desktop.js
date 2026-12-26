// Windows actions use local app IDs and UI Automation controls, never shell text.
import {toolRoute} from './commands.js';
const clean=s=>s.normalize('NFKC').toLowerCase().replace(/[^\p{L}\p{N}]+/gu,'');
const alias={记事本:['notepad'],计算器:['calculator'],计算器应用:['calculator'],画图:['paint'],vscode:['visualstudiocode','code'],
  谷歌浏览器:['googlechrome'],浏览器:['googlechrome','microsoftedge'],chrome:['googlechrome'],edge:['microsoftedge','msedge'],
  文件资源管理器:['fileexplorer','explorer'],资源管理器:['fileexplorer','explorer'],微信:['wechat','weixin'],
  teams:['microsoftteams','msteams'],word:['microsoftword','winword'],ppt:['powerpoint','powerpnt'],
  calculator:['calculatorapp'],discord:['discord'],whatsapp:['whatsapp']};
export function matches(entries,query){
  const key=clean(query);
  if(!key)return [];
  const names=[key,...(Object.hasOwn(alias,key)?alias[key]:[])];
  const words=r=>[r.name,r.app,r.title].filter(Boolean).map(clean);
  const exact=entries.filter(r=>words(r).some(n=>names.includes(n)));
  return exact.length?exact:entries.filter(r=>words(r).some(n=>names.some(q=>q&&n.includes(q))));
}
const verbs={最大化:'maximize',最小化:'minimize',切换到:'focus',切到:'focus',激活:'focus',还原:'restore',恢复窗口:'restore',
  maximize:'maximize',minimize:'minimize',restore:'restore',focus:'focus','switch to':'focus'};
const verbNames={maximize:'最大化',minimize:'最小化',restore:'还原',focus:'切换到'};
const open=/^(?:打开|启动|运行|开启|(?:open|launch|start)\s+(?:the\s+)?)/i;
const connector=/\s*(?:，?然后|并且|接着|并|再|,?\s+and(?:\s+then)?\s+|,?\s+then\s+)\s*/i;
export const emergency=t=>/^(?:停|停止|停止操作|全部停止|紧急停止|停止所有操作|(?:等一下|算了)[，, ]*(?:取消|不要打开|停下)|stop(?: everything| all| now)?|cancel all)[。.!！]?$/i.test(t.trim());
export function parseDesktop(input){
  if(toolRoute(input)==='blocked'||/^(?:打开|启动|开启)(?:它|那个|这个|刚才那个软件)$|^(?:open|launch|start) (?:it|that|something)$/i.test(input.trim()))return null;
  const text=input.trim().replace(/^(?:请帮我|请|帮我|please\s+)/i,'').trim();
  if(!text||/不要|不用|不想|取消|禁止|不许|不需要|不可以|不能|别打开|别启动|\b(?:no|never|not|don['’]?t|cancel|avoid|stop)\b/i.test(text))return null;
  const cmd=text.replace(/[。！.!]$/,'').trim();
  if(/^(?:电脑控制|软件列表|已安装软件|打开软件列表|list apps|desktop control)$/i.test(cmd))return {type:'apps'};
  if(/^(?:已打开的窗口|窗口列表|查看窗口|list windows)$/i.test(cmd))return {type:'windows'};
  const append=text.match(/^(?:在|向|给)?(?:记事本|notepad)\s*(?:里|中)?\s*(?:追加|添加一行|append)\s*[:：]?\s*(.+)$/i);
  if(append)return {type:'append',text:append[1],query:'notepad'};
  const draft=text.match(/^(?:打开|启动|用|open\s+|launch\s+)?\s*(记事本|notepad|word|微软word)\s*(?:，?然后|并且|并|接着|再|and(?: then)?|then|,)?\s*(输入|写入|写下|写上|写一份|写一篇|写一封|起草|write(?: a| an)?|type|draft)\s*[:：]?\s*([\s\S]+)$/i);
  if(draft)return {type:'draft',app:/word/i.test(draft[1])?'word':'notepad',text:draft[3],generate:/写一|起草|draft|write a/i.test(draft[2])};
  const win=cmd.match(/^(最大化|最小化|切换到|切到|激活|还原|恢复窗口|maximize|minimize|restore|focus|switch to)\s*(.+)$/i);
  if(win)return {type:'window',verb:verbs[win[1].toLowerCase()],query:win[2]};
  const inspect=cmd.match(/^(?:操作|控制|查看控件|control\s+)(.+)$/i);
  if(inspect)return {type:'controls',query:inspect[1].trim()};
  const click=cmd.match(/^在(.+?)(?:中|里)?(?:点击|选择)(.+)$/);
  if(click)return {type:'controls',query:click[1],filter:click[2]};
  if(!open.test(cmd))return null;
  const web=cmd.match(/^打开(?:浏览器|谷歌浏览器|Chrome|Edge)\s*(?:然后|并)?搜索\s*(.+)$/i);
  if(web)return {type:'search',query:web[1]};
  const parts=cmd.replace(open,'').split(connector);
  if(parts.length===2){
    const next=parts[1].match(/^(?:点击|选择|click\s+|select\s+)(.+)$/i);
    if(next)return {type:'launch',query:parts[0],filter:next[1].trim()};
  }
  if(parts.length===2&&/^(?:浏览器|谷歌浏览器|chrome|google chrome|edge)$/i.test(parts[0])){
    const search=parts[1].match(/^(?:搜索|查找|search(?: for)?\s+)(.+)$/i);
    if(search)return {type:'search',query:search[1].trim()};
  }
  if(parts.length===2&&Object.hasOwn(verbs,parts[1].toLowerCase())){
    return {type:'launch',query:parts[0],verb:verbs[parts[1].toLowerCase()]};
  }
  const items=parts.flatMap(p=>p.split(/\s*(?:和|以及|、|，|,)\s*/)).map(s=>s.replace(open,'').trim());
  if(items.length>5||items.some(x=>!x||x.length>85))return null;
  return items.length===1?{type:'launch',query:items[0]}:{type:'multiple',items};
}

export function setupDesktop({$,node,button,dialog,close,api,toast,failure,answer,stopAudio,runTool,feedback}){
  const call=(op,fields={})=>api('desktop',{op,...fields});
  const trusted=new Set();
  let job=null,request=0,waiting=false;
  function cancel(){
    request++;
    if(waiting){waiting=false;if($('modal').open)close()}
    if(!job)return;
    const task=job.task;
    job.abort();job=null;
    call('stop',{task}).catch(()=>{});
    if($('modal').open)close();
    answer('已停止后续步骤。已发出的操作不会撤回。',false);
  }
  const active=()=>!!job||waiting;
  $('modal').addEventListener('cancel',()=>{if(active())cancel()});
  $('close').addEventListener('click',()=>{if(active())cancel()});
  async function execute(steps){
    if(job)return;
    waiting=false;
    stopAudio();
    const controller=job=new AbortController();
    controller.task=crypto.randomUUID().replaceAll('-','');
    const box=dialog('正在操作电脑');
    box.append(node('p','按住 F8 或点击停止，可取消后续步骤。已完成的操作不会撤回。'),
      button('停止全部操作',cancel,'danger secondary','stop'));
    const messages=[];
    const outcomes=[];
    let target;
    try{
      for(const [position,step] of steps.entries()){
        const meta={task:controller.task,position};
        controller.signal.throwIfAborted();
        const line=node('div',step.label+'…','jobline');
        box.append(line);
        const data=step.local?await runTool(step.local,controller.signal,meta):
          step.legacy?await api('action',{name:step.legacy,confirmed:true,...meta},controller.signal):
          await api('desktop',{op:'execute',confirmed:true,step:step.action,...meta},controller.signal);
        controller.signal.throwIfAborted();
        line.textContent=step.label+' · '+data.message;
        messages.push(line.textContent);
        outcomes.push(data.verified===true);
        if(data.window)target=data.window;
        if(data.verified===false&&step.action?.op!=='search'){
          if(messages.length<steps.length)messages.push('当前步骤未能验证，已停止后续操作。');
          break;
        }
      }
      if(job!==controller)return;
      job=null;answer(messages.join('\n'),false);
      const filter=steps.at(-1).filter;
      if(target&&filter)return await controls(target,filter).catch(failure);
      close();
      feedback?.(steps,outcomes.length===steps.length&&outcomes.every(Boolean),outcomes.length);
      if(target)$('response').append(button('继续操作此窗口',()=>windowMenu(target),'evidence','grid'));
    }catch(err){
      if(job!==controller)return;
      job=null;close();answer([...messages,err.message,'后续步骤已停止。'].join('\n'),false);
      feedback?.(steps,false,messages.length);
    }
  }
  function confirmSteps(steps,title='确认电脑操作'){
    if(job||!steps.length)return;
    waiting=true;
    const box=dialog(title);
    box.append(node('p','按顺序执行。请核对目标和内容，敏感操作请在软件中手动完成。'));
    for(const step of steps){
      box.append(node('div',step.label,'jobline'));
      if(step.action?.text)box.append(node('pre',step.action.text));
    }
    let trust=null;
    const first=steps[0];
    if(steps.length===1&&first.action?.op==='launch'&&!first.action.verb&&!first.filter){
      const line=node('label','','inline');
      trust=node('input');trust.type='checkbox';trust.checked=trusted.has(first.action.app);
      line.append(trust,node('span','本页内再次按完整名称打开此软件时免确认'));box.append(line);
    }
    const expires=performance.now()+60000;
    box.append(button('取消',()=>{waiting=false;close();answer('已取消，未执行电脑操作。',false)},'secondary'),
      button('确认执行',()=>{
        if(!waiting||job)return;
        if(performance.now()>=expires){cancel();return answer('操作预览已过期，请重新核对。',false)}
        if(trust){
          if(trust.checked)trusted.add(first.action.app);
          else trusted.delete(first.action.app);
        }
        return execute(steps);
      },'primary'));
  }
  function windowMenu(w,filter=''){
    const box=dialog('操作窗口');
    box.append(node('div',w.title,'jobline'),node('small',w.app));
    const row=node('div','','actions');box.append(row);
    for(const [verb,label] of Object.entries(verbNames)){
      row.append(button(label,()=>confirmSteps([{label:label+' · '+w.title,action:{op:'window',window:w.id,verb}}]),'secondary'));
    }
    if(w.app.toLowerCase()==='notepad'){
      box.append(button('追加文字到当前文档',()=>inputFor(w),'secondary'));
    }
    box.append(button('查看可操作控件',()=>controls(w,filter),'primary'),button('返回窗口列表',()=>browse('windows'),'secondary'));
  }
  function inputFor(w,c=null,content=''){
    const box=dialog(c?'填写空白输入框':'追加到记事本');
    const title=c?(c.name||'空白输入框'):'文末追加，不会自动保存';
    box.append(node('div',w.title,'jobline'),node('p',title));
    const field=node(c?'input':'textarea');field.maxLength=c?1000:4000;field.value=content;
    field.placeholder='输入普通文字，不要填密码或验证码。';
    if(!c)field.rows=5;
    box.append(field,button('预览',()=>{
      if(!field.value.trim())throw Error('请输入文字。');
      confirmSteps([{label:w.title+' · '+title,action:{op:c?'control':'append',window:w.id,control:c?.id,text:field.value}}]);
    },'primary'));field.focus();
  }
  async function controls(w,filter=''){
    const id=++request;
    const box=dialog('读取可操作控件','<p>正在读取所选窗口的按钮、标签页和空白输入框…</p>');
    const rows=await call('controls',{window:w.id});
    if(id!==request||!$('modal').open)return;
    box.replaceChildren(node('div',w.title,'jobline'),node('p','选择控件后会再次确认。受保护、不可见或不支持的控件不会列出。'));
    const labels={fill:'填写',invoke:'点击',select:'切换标签'};
    const choose=c=>{
      if(c.action==='fill')return inputFor(w,c);
      confirmSteps([{label:w.title+' · '+labels[c.action]+'「'+c.name+'」',action:{op:'control',window:w.id,control:c.id}}]);
    };
    const exact=rows.filter(r=>filter&&clean(r.name)===clean(filter)&&r.action!=='fill');
    if(exact.length===1)return choose(exact[0]);
    list(box,rows,filter,c=>labels[c.action]+' · '+(c.name||'空白输入框'),choose);
  }
  function list(box,items,query,label,onchoose){
    const search=node('input');search.placeholder='输入名称筛选';search.value=query;
    search.setAttribute('aria-label','筛选名称');
    const result=node('div','','desktopList');box.append(search,result);
    const show=()=>{
      const term=clean(search.value);
      const rows=items.filter(item=>!term||clean(label(item)).includes(term)||matches([item],search.value).length);
      result.replaceChildren();
      for(const item of rows)result.append(button(label(item),()=>onchoose(item),'desktopItem'));
      if(!rows.length)result.append(node('p','没有匹配项。请换一个名称，或清空输入查看列表。'));
    };
    search.oninput=show;show();search.focus();
  }
  function launchStep(app,verb,filter){
    return {label:'启动 '+app.name+(verb?' → '+verbNames[verb]:'')+(filter?' → 查找「'+filter+'」':''),action:{op:'launch',app:app.id,verb},filter};
  }
  async function reviewPlan(steps,text,signal){
    if(active()||!Array.isArray(steps)||steps.length<2||steps.length>5)throw Error('请将请求拆成 2 至 5 步。');
    const rows=steps.some(step=>step.tool==='launch')?await api('desktop',{op:'apps'},signal):[];
    signal.throwIfAborted();
    if(active()||$('modal').open)throw Error('当前有其他操作，已取消本次计划。');
    const box=dialog('确认多步计划');
    box.append(node('div',text,'log'),node('p','按下方顺序执行。请核对每一步，若有错误可以直接取消。'));
    const fields=[];
    for(const [i,step] of steps.entries()){
      const block=node('div','','planStep');
      const add=(title,permission)=>{
        const line=node('div','','row');
        line.append(node('span',(i+1)+'　'+title),node('small',permission));block.append(line);
      };
      if(step.tool==='performance'){
        add('检查电脑性能','只读');
        fields.push(()=>({label:'检查电脑性能',local:{tool:'performance'}}));
      }else if(step.tool==='reminder'){
        add('保存提醒','需确认');
        const title=node('input');title.maxLength=240;title.value=step.title;title.setAttribute('aria-label','提醒内容');
        if(!step.title)block.append(node('p','这一步缺少提醒事项，请补充内容。','warn'));
        const date=node('input');date.type='datetime-local';date.step='1';date.required=true;date.setAttribute('aria-label','提醒时间');
        if(step.due){
          const d=new Date(step.due*1000);
          date.value=new Date(+d-d.getTimezoneOffset()*60000).toISOString().slice(0,19);
        }else block.append(node('p','这一步要在哪一天、几点提醒你？请补充具体时间。','warn'));
        block.append(title,date);
        fields.push(()=>{
          const due=Date.parse(date.value)/1000;
          if(!title.value.trim()||!Number.isFinite(due)||due*1000<=Date.now()||due>=4102444800)
            throw Error('请核对第 '+(i+1)+' 步的提醒内容，并选择未来的时间。');
          return {label:'提醒 · '+title.value.trim(),local:{tool:'reminder',title:title.value.trim(),due}};
        });
      }else if(step.tool==='launch'){
        add('打开 '+step.query,'需确认');
        const hits=matches(rows,step.query),select=node('select');
        select.setAttribute('aria-label','选择已安装软件');
        select.add(new Option(hits.length?'选择匹配的软件':'未匹配，请手动选择已安装软件',''));
        const options=hits.length?hits:rows;
        for(const item of options)select.add(new Option(item.name,item.id));
        if(hits.length===1)select.selectedIndex=1;
        block.append(select);
        fields.push(()=>{
          const chosen=options.find(item=>item.id===select.value);
          if(!chosen)throw Error('请核对第 '+(i+1)+' 步的软件名称。');
          return launchStep(chosen);
        });
      }else{close();throw Error('不支持的工具，整组操作未执行。')}
      box.append(block);
    }
    waiting=true;
    const expires=performance.now()+60000;
    box.append(node('small','请在 60 秒内确认。执行中可按 Esc 或点停止。已完成的操作不会撤回。'),
      button('取消全部',()=>{waiting=false;close();answer('已取消计划，未执行任何步骤。',false)},'secondary'),
      button('确认执行 '+steps.length+' 步',()=>{
        if(!waiting||job)return;
        const validated=fields.map(get=>get());
        if(performance.now()>=expires){cancel();return answer('多步计划已过期，请重新核对。',false)}
        return execute(validated);
      },'primary'));
  }
  function selectWindow(w,command){
    if(command.type==='append')return inputFor(w,null,command.text);
    if(command.type==='controls')return controls(w,command.filter);
    if(command.verb)return confirmSteps([{label:verbNames[command.verb]+' · '+w.title,action:{op:'window',window:w.id,verb:command.verb}}]);
    return windowMenu(w);
  }
  async function browse(tab='apps',cmd={},refresh=false){
    if(job)return;
    const id=++request;
    const appTab=tab==='apps';
    const box=dialog('电脑控制','<p>正在读取 Windows 列表…</p>');
    const rows=await call(tab,{refresh});
    if(id!==request||!$('modal').open)return;
    if(cmd.type==='multiple'){
      const choices=cmd.items.map(q=>matches(rows,q));
      if(choices.every(opts=>opts.length===1))return confirmSteps(choices.map(opts=>launchStep(opts[0])));
      box.replaceChildren(node('p','有软件名称无法唯一匹配，整组操作均未执行。请使用完整的软件名称。'));
      box.append(button('查看软件列表',()=>browse(),'secondary'));return;
    }
    if(cmd.query){
      const hits=matches(rows,cmd.query);
      if(hits.length===1){
        if(!appTab)return selectWindow(hits[0],cmd);
        const hit=hits[0],step=launchStep(hit,cmd.verb,cmd.filter);
        if(!cmd.proposed&&!cmd.verb&&!cmd.filter&&trusted.has(hit.id)&&clean(hit.name)===clean(cmd.query))return execute([step]);
        return confirmSteps([step]);
      }
    }
    const nav=node('div','','row');
    nav.append(button('已安装',()=>browse(),'secondary'+(appTab?' active':'')),
      button('已打开',()=>browse('windows'),'secondary'+(!appTab?' active':'')),
      button('刷新',()=>browse(tab,{},true),'more'));
    box.replaceChildren(nav);
    if(appTab){
      const actions=node('div','','actions');
      actions.append(button('记事本草稿',()=>draft('notepad'),'secondary'),button('Word 草稿',()=>draft('word'),'secondary'));
      box.append(actions);
      if(trusted.size)box.append(button('撤销本页免确认启动权限',()=>{trusted.clear();return browse()},'more'));
    }
    box.append(node('p',appTab?'找到 '+rows.length+' 个启动项。可输入开始菜单中的名称。':'选择一个窗口来切换、调整大小或检查可用控件。'));
    list(box,rows,cmd.query||'',r=>appTab?r.name:r.app+' · '+r.title,
      r=>appTab?confirmSteps([launchStep(r,cmd.verb,cmd.filter)]):selectWindow(r,cmd));
  }
  async function draft(app,text='',generate=false){
    const name=app==='word'?'Word':'记事本';
    const box=dialog('新建 '+name+' 草稿');
    const field=node('textarea');field.rows=8;field.maxLength=12000;field.value=text;
    field.placeholder='填写正文，或输入主题后让本地 AI 起草。';
    const hint=node('p','新建文件保存在 Jarvis Drafts 文件夹，不覆盖已有文件。');
    const save=button('预览并打开',()=>{
      if(!field.value.trim())throw Error('请先填写正文。');
      confirmSteps([{label:'新建 '+name+' 草稿并打开',action:{op:'draft',app,text:field.value}}]);
    },'primary');
    const write=button('本地 AI 起草',async()=>{
      if(!field.value.trim())throw Error('请先输入主题。');
      if(field.value.length>1800)throw Error('请将主题缩短至 1800 字以内。');
      if(job)return;
      const controller=job=new AbortController();
      field.disabled=save.disabled=write.disabled=true;
      hint.textContent='正在用本机 4B 起草… 可按 Esc 停止。';
      try{
        const res=await fetch('/chat',{method:'POST',headers:{'Content-Type':'application/json','X-Jarvis':'1'},
          body:JSON.stringify({provider:'local',assistant:document.documentElement.dataset.assistant,mode:'deep',review:false,document:true,text:'请根据以下要求写一篇简短的纯文本草稿。只给正文，不执行操作，不声称已保存文件。要求：'+field.value}),
          signal:controller.signal});
        const parts=(await res.text()).trim().split('\n').map(s=>JSON.parse(s));
        if(parts.some(p=>p.error)||!parts.at(-1)?.done)throw Error(parts.find(p=>p.error)?.error||'起草失败。');
        field.value=parts.map(p=>p.text||'').join('');
        hint.textContent='请校对草稿。确认前不会写入文件。';
      }catch(e){if(!controller.signal.aborted)throw e}
      finally{if(job===controller)job=null;field.disabled=save.disabled=write.disabled=false}
    },'secondary');
    box.append(field,hint,write,save);field.focus();if(generate)write.click();
  }
  async function route(cmd){
    switch(cmd.type){
      case 'apps':return browse();
      case 'windows':return browse('windows');
      case 'controls':case 'append':case 'window':return browse('windows',cmd);
      case 'draft':return draft(cmd.app,cmd.text,cmd.generate);
      case 'search':return confirmSteps([{label:'在默认浏览器搜索 · '+cmd.query,action:{op:'search',query:cmd.query}}]);
      default:return browse('apps',cmd);
    }
  }
  $('desktop').onclick=()=>browse().catch(failure);
  return {active,cancel,confirmSteps,route,browse,reviewPlan};
}
