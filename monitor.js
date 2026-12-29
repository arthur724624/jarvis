export const measure={
  sample(name,ms){
    if(!Number.isFinite(ms)||ms<0)return;
    const values=((this.timings??={})[name]??=[]);
    values.push(ms);if(values.length>100)values.shift();
  },
  latency(name){
    const v=[...(this.timings?.[name]||[])].sort((a,b)=>a-b);
    return v.length?'n='+v.length+' · '+[.5,.95].map(q=>v[Math.ceil(q*v.length)-1]).join(' / ')+' ms':'n=0';
  },
  level(rms){
    this.peak=Math.max(this.peak||0,rms);
    this.rms=rms;
  },
  reset(){for(const k of Object.keys(this))if(typeof this[k]!=='function')delete this[k]}
};
const ms=v=>v==null?'—':v+' ms';
const percent=v=>v==null?'—':v+'%';
const db=v=>!v?'—':Math.round(20*Math.log10(v))+' dBFS';

export function diagnostics({api,node,button,dialog,answer,toast,isListening}){
  return async function show(say=false,pc=false,signal){
    const data=await api('pulse',{op:pc?'computer':'report'},signal);
    if(signal?.aborted)return;
    const {stats:s,recent,tips,top}=data,r=recent.at(-1);
    if(measure.peak&&measure.peak<.012)tips.unshift('输入峰值偏低，检查所选麦克风并靠近一点。');
    if(measure.stt>1300)tips.unshift('本机转写耗时较长，试试指定常用语言。');
    const state='CPU '+percent(s.cpu)+' · GPU '+(s.gpuAsleep?'休眠':percent(s.gpu))+' · 内存 '+percent(s.ram)+' · 磁盘 '+percent(s.disk);
    const detail=pc?(top?.length?'内存工作集较大的应用有 '+top.map(x=>x.app+' '+x.mb+' MB').join('、')+'。':'未读取到应用工作集。'):
      (r?'最近 '+r.model+' 首字等待 '+ms(r.first)+'，排队 '+ms(r.queue)+'。':'还没有本地模型计时样本。');
    const advice=(tips.join(' ')||'这次采样未发现明确瓶颈，建议在卡顿发生时再测一次。')+
      (pc?' 单次采样无法判断持续卡顿或磁盘读写延迟，工作集可能含共享内存。没有结束任何进程。':'');
    if(say){
      answer('FRIDAY · '+state+'\n'+detail+'\nJARVIS · '+advice);
      document.getElementById('response').append(button('查看计时',()=>show(),'evidence'));
      return;
    }
    const box=dialog('响应诊断'),panel=node('div','','agentForm');box.append(panel);
    const client=document.querySelector('meta[name="genesis-build"]')?.content;
    const build=node('small','页面 '+(client||'未知')+' · 服务 '+(data.build||'未知')+
      (client&&data.build===client?'':' · 请先核对旧窗口与服务，再重启并刷新'));
    const permissions=node('small','正在核对浏览器权限…');
    panel.append(build,permissions);
    const devices=node('details'),status=node('p'),choice=node('select');
    const modes={legacy:'沿用原策略',cpu:'仅 CPU',auto:'自动加速',gpu:'GPU 优先'};
    choice.setAttribute('aria-label','推理设备');
    for(const [key,name] of Object.entries(modes))choice.add(new Option(name,key));
    let sample=0;
    const refresh=async()=>{
      const id=++sample;
      status.textContent='正在读取本机硬件…';
      try{
        const d=await api('pulse',{op:'device'});
        if(id!==sample||!devices.isConnected)return;
        const gpu=d.gpu||{},path={cpu:'CPU',gpu:'全部 GPU 驻留',mixed:'CPU + GPU 混合',idle:'空闲',
          offline:'服务未连接',unavailable:'读取失败',stale:'已过期','not-loaded':'模型已卸载'};
        choice.value=d.pending;
        status.textContent=[
          new Date(d.at*1000).toLocaleTimeString()+' · 当前 '+modes[d.mode]+' · 下次启动 '+modes[d.pending],
          (d.service==='accelerator'?'加速服务':d.service==='main'?'主服务':'尚无服务请求')+' · '+(path[d.path]||'未知')+
          (d.model?' · '+d.model+' · '+(d.quant||'未知')+' · 上下文 '+(d.context??'未知'):''),
          '上次请求 '+(d.role||'角色未知')+' · '+(d.lastModel||'—')+' · Ollama '+(d.version||'未知'),
          '可用内存 '+(d.freeMiB??'未知')+' / '+(d.totalMiB??'未知')+' MiB',
          (gpu.name||gpu.reason||'独显未知')+' · 已用 '+(gpu.usedMiB??'未知')+' / '+(gpu.totalMiB??'未知')+' MiB',
          '该模型显存驻留 '+(d.vramBytes==null?'未知':Math.round(d.vramBytes/1048576)+' MiB'),
          ...(d.whole?.length?['这张显卡放得下整个 '+d.whole.map(m=>m.split(':')[1].toUpperCase()).join('、')+'，可选自动加速']:[]),
          '推理中 '+d.active+' · 排队 '+d.queued,
          '最近一次计时 '+(d.generation.model||'—')+' · 首字 '+ms(d.generation.first)+' · '+(d.generation.rate??'—')+' tok/s',
          '最近暂缓或降级 '+(d.reason||'无记录')].join(' · ');
        setTimeout(()=>{if(id===sample&&status.isConnected)status.textContent='采样已过期，请刷新。'},30000);
      }catch{if(id===sample)status.textContent='无法读取，请核对本机服务版本。'}
    };
    const apply=button('保存到下次启动',async()=>{
      const selected=choice.value;
      if(!confirm('下次启动使用「'+modes[selected]+'」？自动与 GPU 优先在余量不足时可使用 CPU。'+
        (['auto','gpu'].includes(selected)?'首次使用显卡要准备一次，约 1 到 2 分钟，之后不用再等。':'')+'当前推理 '+data.active+'，排队 '+data.queued+'。本次不重启，请先核对任务。'))return;
      try{await api('pulse',{op:'compute',mode:selected,confirmed:true});await refresh()}
      catch{status.textContent='保存状态未知，请刷新核对。'}
    });
    devices.append(node('summary','推理设备与实际驻留'),status,choice,button('刷新设备',refresh),apply,
      node('small','模型驻留取自上一次请求的服务。整机显存包含其他应用。切换设置后需手动退出本机服务再启动。'));
    devices.ontoggle=()=>{if(devices.open)refresh()};
    panel.append(devices);
    async function readAccess(name){
      try{
        const {state}=await navigator.permissions.query({name});
        return ({prompt:'需询问',denied:'已拒绝',granted:'已允许'})[state]||'未知';
      }catch{return '未知'}
    }
    Promise.all(['microphone','camera'].map(readAccess)).then(([mic,camera])=>{
      if(permissions.isConnected)permissions.textContent='网页权限 · 麦克风 '+mic+' · 摄像头 '+camera+'。此检查不会采集。';
    });
    const unresolved=node('div','','agentForm');
    async function review(ack){
      const {items}=await api('pulse',ack?{op:'unresolved',ack,confirmed:true}:{op:'unresolved'});
      if(!unresolved.isConnected)return;
      unresolved.replaceChildren(node('p',items.length?'先检查实际待办、设备或窗口。人工结束不重发指令，也不代表成功。':'当前没有待核对的操作。'));
      for(const item of items){
        const kind=({reminder:'提醒',deadline:'倒排提醒',desktop:'电脑操作',home:'家居',action:'快捷操作'})[item.route]||'本机操作';
        unresolved.append(node('strong',kind+' · '+item.created+' · '+item.id.slice(0,8)),
          node('small',item.due?'待办 #'+item.entry+' · '+item.due:'请核对该时刻的目标状态。'),
          button('已核对，结束旧记录',async()=>{
            if(confirm('确认已人工核对 '+kind+' '+item.id.slice(0,8)+'？本次只结束记录。'))await review(item.id);
          },'secondary'));
      }
    }
    panel.append(button('核对未确认结果',()=>review(),'secondary'),unresolved);
    const report=node('div','','agentForm');
    panel.append(button('只读自检',async()=>{
      report.textContent='检查中…';
      try{
        const {checks}=await api('pulse',{op:'health'});
        report.replaceChildren(...checks.map(c=>node('small',[c.name,c.code,ms(c.ms),c.hint].join(' '))));
      }catch{report.textContent='自检未完成，请检查服务并重启到当前版本。'}
    }),button('预览脱敏诊断包',async()=>{
      const data=await api('pulse',{op:'diagnostic'});
      const preview=node('textarea');preview.readOnly=true;preview.rows=7;
      preview.setAttribute('aria-label','诊断 JSON');
      preview.value=JSON.stringify(data,null,2);
      report.replaceChildren(node('small','只含本次启动的排队、耗时及近 24 小时内最近 64 条故障时间和类型。'),preview,
        button('下载本机诊断',()=>{
          const a=node('a');a.download='jarvis-diagnostic.json';
          a.href=URL.createObjectURL(new Blob([preview.value],{type:'application/json'}));a.click();
          setTimeout(()=>URL.revokeObjectURL(a.href),1500);
        }));
    }),report);
    panel.append(node('strong',state),node('small',data.runtime.policy+' · 推理中 '+data.active+' · 排队 '+data.queued+' · 活跃任务 '+data.jobs));
    for(const [title,value] of [
      ['停止调用到软件队列清空 · performance.now · p50 / p95',measure.latency('软件停播')],
      ['估计停声至定稿 p50 / p95',measure.latency('定稿')],
      ['估计停声至模型首字 p50 / p95',measure.latency('首字')],
      ['麦克风峰值 · 当前',db(measure.peak)+' · '+db(measure.rms)],
      ['离线引擎准备 · 断句 · 转写', [measure.load,measure.pause,measure.stt].map(ms).join(' / ')],
      ['网页识别开始至定稿',ms(measure.asr)],
      ['上次唤醒 · 朗读声音',[measure.wake||'—',measure.voice||'—'].join(' / ')],
      ['唤醒命中 / 收到的定稿',(measure.hits||0)+' / '+(measure.total||0)],
      ['网页请求至首字 · 朗读启动',ms(measure.first)+' / '+ms(measure.tts)],
      ['最近模型 · 加载',r?r.model+' · '+ms(r.load):'—'],
      ['请求 · 上下文',r?(r.request||'—')+' / '+(r.context??'—'):'—'],
      ['请求前驻留 CPU / GPU · MiB',r?(r.beforeCpuMiB??'未知')+' / '+(r.beforeGpuMiB??'未知'):'—'],
      ['预约内存 / 额外上下文 · MiB',r?(r.reservedMiB??'未知')+' / '+(r.extraContextMiB??'未知'):'—'],
      ['加载 · 预填充 · 生成 · 总耗时',r?[r.load,r.prefill,r.generate,r.elapsed].map(v=>v==null?'—':ms(v)).join(' / '):'—'],
      ['推理排队 · 首字 · 生成速度',r?ms(r.queue)+' / '+ms(r.first)+' / '+(r.rate??'—')+' tok/s':'—']
    ]){
      const line=node('div','','reading');line.append(node('span',title),node('strong',value));panel.append(line);
    }
    panel.append(node('p',advice),node('small','分别显示各阶段最近一次样本。未采样显示 —。定稿包含追问，无法统计没收到的语音。只在内存保存计时。'));
    const guide=node('details');
    guide.append(node('summary','真人语音验收步骤'),node('p','耳机和外放分组，先在安静处说 Hey Jarvis，播报中唤醒 Friday 改问时间。检查无回声触发，再说 Hey Friday，检查 memory 使用率。断开蓝牙后应停听。最后关闭麦克风。定稿和模型首字以最后有声帧估算，保留最近 100 次。首段可听声音和打断至静音需外部同步计时，未实测。'));
    guide.append(node('p','后台 SAPI 独立管理音色。这里仅登记外部计时器实测值，单位 ms。关闭页面清除记录。'));
    const script=node('select');script.setAttribute('aria-label','真人脚本');
    for(const task of ['安静 · Hey Jarvis 现在几点','中英混说 · 检查 memory 使用率','马来语 · pukul berapa sekarang','轻声 · 现在几点','背景噪声 · 现在几点','连续打断 · 停，改成四分钟英文稿','切换蓝牙 · 断开应停播停听'])script.add(new Option(task));
    guide.append(script);
    const output=node('p'),device=node('select'),metric=node('select'),value=node('input');
    device.setAttribute('aria-label','放音设备');metric.setAttribute('aria-label','实测指标');
    for(const name of ['耳机','外放','蓝牙'])device.add(new Option(name));
    for(const name of ['末字到定稿','首段可听','实际静音','误唤醒','漏识别','识别正确','识别错误','回声','重复提交'])metric.add(new Option(name));
    value.type='number';value.min='0';value.placeholder='外部计时 ms';value.setAttribute('aria-label',value.placeholder);
    function displaySamples(){
      const key=device.value+' · '+script.value+' · '+metric.value,count=metric.selectedIndex>=3;
      value.hidden=count;
      output.textContent=key+' · '+(count?'次数 '+(measure.timings?.[key]?.length||0):'p50 / p95 '+measure.latency(key));
    }
    script.onchange=device.onchange=metric.onchange=displaySamples;displaySamples();
    guide.append(device,metric,value,button('登记一次',()=>{
      if(!value.hidden&&(!Number.isFinite(value.valueAsNumber)||value.valueAsNumber<0))return toast('请填写实测毫秒数');
      measure.sample(device.value+' · '+script.value+' · '+metric.value,value.hidden?1:value.valueAsNumber);
      value.value='';displaySamples();
    }),output);
    panel.append(guide);
    if(isListening()){
      const progress=node('p','每轮按一次测试，然后说 Hey Jarvis 或 Hey Friday。测试时不会执行指令。');
      const stats=new Map(),scenario=document.createElement('select');
      scenario.setAttribute('aria-label','真人测量场景');
      for(const label of ['Hey Jarvis','Hey Friday','中英马混说','轻声','蓝牙切换后重新唤醒','后台交接后重新唤醒','播放中改口','回声 · 不应唤醒','双人交谈 · 不应唤醒'])scenario.add(new Option(label,label));
      const trial=button('测试一次唤醒',()=>{
        if(!isListening())return toast('请先开启麦克风。');
        const name=scenario.value,negative=name.includes('不应');
        const started=performance.now(),sample=stats.get(name)||{hits:0,total:0,times:[],timeouts:0};
        trial.disabled=scenario.disabled=true;
        progress.textContent=negative?'8 秒内保持背景声，不说唤醒词。':'请说 '+name+'，等待最多 8 秒。';
        const finish=(hit,role,expired=false,aborted=false)=>{
          if(negative&&!hit&&!expired&&!aborted)return;
          if(name.startsWith('Hey '))hit=hit&&name.toLowerCase().endsWith(role);
          clearTimeout(timeout);
          if(measure.trial!==finish)return;
          delete measure.trial;
          if(!trial.isConnected)return;
          if(aborted){progress.textContent='设备或连接变化，本轮中止。重新开启后再测。';return}
          if(hit)sample.times.push(Math.round(performance.now()-started));
          if(expired&&!negative)sample.timeouts++;
          sample.hits+=Number(hit);sample.total++;
          stats.set(name,sample);
          trial.disabled=scenario.disabled=false;
          const sorted=sample.times.slice().sort((a,b)=>a-b);
          progress.textContent=name+' · '+(negative?'误唤醒 ':'命中 ')+sample.hits+' / '+sample.total+' 轮 · 超时 '+sample.timeouts+
            (sorted.length?' · 按键至识别命中 p95 '+sorted[Math.ceil(sorted.length*.95)-1]+' ms':'');
        };
        const timeout=setTimeout(()=>finish(false,null,true),8000);
        measure.trial=finish;
      },'secondary');
      panel.append(scenario,trial,progress);
    }else panel.append(node('small','先点麦克风，再打开本页，可逐次测量唤醒命中率。'));
    if(recent.length){
      const history=node('details');history.append(node('summary','最近 '+recent.length+' 次本机生成'));
      for(const x of recent.slice().reverse())history.append(node('p',x.model+' · 首字 '+ms(x.first)+' · 总计 '+ms(x.elapsed)));
      panel.append(history);
    }
    panel.append(button('刷新',()=>show(),'primary'),button('预热本机 2B',async()=>{
      const t=await api('pulse',{op:'warm'});toast('模型已准备 · '+ms(t.ms));
    },'secondary'),button('重置网页测量',()=>{measure.reset();return show()},'secondary'));
  };
}

export function reviewMemories({entries,dialog,button,node,edit,role}){
  const box=dialog('记忆复查'),rows=entries().filter(e=>e.kind==='memory'&&['shared',role()].includes(e.owner));
  const groups=new Map();
  for(const e of rows){
    const key=JSON.stringify([e.owner,e.project,e.title.toLowerCase().replace(/\s+/g,'')]);
    groups.set(key,(groups.get(key)||0)+1);
  }
  box.append(node('p','显示当前助理和共享范围的记忆，项目记忆仅限当前项目。打开条目可修改或删除，保存后重新计时。'));
  let count=0;
  for(const e of rows.sort((a,b)=>a.reviewed-b.reviewed)){
    const key=JSON.stringify([e.owner,e.project,e.title.toLowerCase().replace(/\s+/g,'')]);
    const reason=groups.get(key)>1?'疑似重复':!e.reviewed?'旧版未标注日期':Date.now()/1000-e.reviewed>90*86400?'超过 90 天':'';
    if(!reason)continue;
    count++;
    box.append(node('small',[reason,e.owner,e.project].filter(Boolean).join(' · ')),button(e.title,()=>edit('memory',e),'secondary'));
  }
  if(!count)box.append(node('p','没有需要复查的记忆。'));
}
