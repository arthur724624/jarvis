import {download} from './transfer.js';

export function connectPhone({$,dialog,api,node,button,entries,refresh,close,toast}){
  const badge=$('phoneLink');
  let current=null;
  function disconnect(){
    const s=current;if(!s)return;
    if(s.lease)api('portable',{op:'unpair',lease:s.lease}).catch(()=>{});
    current=null;clearTimeout(s.limit);clearInterval(s.timer);s.aborter.abort();s.peer.close();
    s.box.replaceChildren();
    badge.hidden=true;
    if(s.box.isConnected)close();
    toast('手机连接已结束。');
  }
  window.addEventListener('pagehide',disconnect);
  window.addEventListener('offline',disconnect);
  badge.onclick=live;
  function live(){
    const body=dialog('手机直连 · 本次浏览器会话');
    if(current){body.append(node('small','一次仅允许一台手机。更换设备前请先断开并撤销当前配对。'),current.box);return}
    const box=node('div','','agentForm'),list=node('details'),choices=[];
    list.append(node('summary','选择共享待办（默认不共享，最多 40 项）'));
    for(const r of entries().filter(r=>r.kind==='task'&&!r.repeat)){
      const c=node('input'),label=node('label','','inline');c.type='checkbox';label.append(c,r.title);
      choices.push([r.id,c]);list.append(label);
    }
    box.append(node('small','手机和电脑需能在同一网络直接通信。将配对页传到自己的手机，再将回执传回电脑。仅发送所选待办标题、到期时间、完成状态、版本、进度和本轮聊天回复。记忆、附件与原始资料仅在电脑上。每次改动需在电脑确认，不允许远程操作软件。配对信息包含临时连接地址，请勿公开。'),list);
    const follow=node('input'),option=node('label','','inline');
    follow.type='checkbox';option.append(follow,'同步双助理工作状态（仅角色、状态、步数，不含任务文字）');
    box.append(option);
    const start=button('创建一次性配对页',async()=>{
      const ids=choices.filter(([,c])=>c.checked).map(([id])=>id);
      if(ids.length>40)throw Error('每次最多 40 项。');
      start.disabled=true;
      try{await pair(box,ids,follow.checked)}catch(e){if(current?.box===box)disconnect();throw e}finally{start.disabled=false}
    },'primary');
    box.append(start);body.append(box);
  }
  async function pair(box,ids,follow){
    if(current||!box.isConnected)throw Error('请先结束现有配对。');
    if(!window.RTCPeerConnection)throw Error('当前浏览器不支持 WebRTC。');
    const peer=new RTCPeerConnection({iceServers:[]}),channel=peer.createDataChannel('jarvis');
    const s=current={peer,box,aborter:new AbortController(),lastSeen:0};
    const valid=()=>current===s&&Date.now()<s.expires;
    const setLimit=ms=>{s.expires=Date.now()+ms;clearTimeout(s.limit);s.limit=setTimeout(()=>{if(current===s)disconnect()},ms)};
    setLimit(300000);
    const status=node('p','正在准备配对信息…'),panel=node('div','','agentForm'),pending=node('div','','agentForm');
    const label=t=>{badge.textContent=t+' · 管理';badge.hidden=false};
    label('手机配对中');
    box.replaceChildren(status,panel,pending,button('断开并撤销配对',disconnect,'secondary'));
    const send=data=>{if(valid()&&channel.readyState==='open')channel.send(JSON.stringify(data))};
    let approved=false,loading=false,working=false,review=false,last='',rows=[],answerCode='';
    const receipts=new Set(),info=node('small');
    let lastJobs='';
    box.append(info);
    const sync=async()=>{
      if(!approved||loading||!valid())return;
      loading=true;
      try{
        const {items}=await api('portable',{op:'live-snapshot',lease:s.lease},s.aborter.signal);
        if(!valid())return;
        info.textContent='已授权 '+items.length+' 项待办及进度 · '+new Date(s.expires).toLocaleTimeString()+' 到期 · 最近同步 '+new Date().toLocaleTimeString();
        rows=items;
        const value=JSON.stringify(items);
        if(last!==value){send({type:'tasks',items});last=value}
        if(follow){
          const state=await api('agents',{op:'station'},s.aborter.signal);
          if(!valid())return;
          const jobs=state.items.slice(0,4).map(({role,status,steps})=>({
            role,status,total:steps.length,passed:steps.filter(x=>x==='done'||x==='verified').length
          }));
          const snapshot=JSON.stringify(jobs);
          if(lastJobs!==snapshot){send({type:'jobs',jobs});lastJobs=snapshot}
        }
      }catch{if(valid())disconnect()}finally{loading=false}
    };
    const describe=r=>[r.title,r.due?new Date(r.due*1000).toLocaleString():'无时间',r.done?'已完成':'待办','进度 '+(r.progress??0)+'%'].join(' · ');
    function request(d){
      if(review||!(d.id===null||ids.includes(d.id))||typeof d.title!=='string'||!d.title.trim()||d.title.length>240||
         typeof d.done!=='boolean'||!(d.due===null||Number.isSafeInteger(d.due)&&d.due>0&&d.due<4102444800))
        return send({type:'notice',text:'变更无效或已有待审核事项。'});
      const row=rows.find(r=>r.id===d.id);
      const extended=Object.hasOwn(d,'progress');
      const validProgress=v=>Number.isInteger(v)&&v>=0&&v<=100;
      const base=row?[row.title,row.due,row.done,row.revision,...(extended?[row.progress]:[])]:null;
      if((d.id!==null&&!row)||(!row&&(ids.length>=40||d.base!==null))||
         (extended&&!validProgress(d.progress))||
         (row&&(!Array.isArray(d.base)||d.base.length!==base.length||!Number.isSafeInteger(d.base[3])||
           (extended&&!validProgress(d.base[4])))))
        return send({type:'notice',text:'原记录已变化或已达上限，请刷新核对。'});
      review=true;label('手机变更待审核');toast('手机有待办变更，请在手机连接中核对。');
      const cid=d.cid;
      if(typeof cid!=='string'||!/^[0-9a-f]{32}$/.test(cid)||receipts.has(cid)||receipts.size>=200){
        review=false;label('手机已连接');return send({type:'notice',text:'请求重复或无效，请核对同步状态。'});
      }
      receipts.add(cid);
      const item={id:d.id,base,cid,title:d.title.trim(),due:d.due,done:d.done};
      const keys=['title','due','done'];
      if(extended){item.progress=d.progress;keys.push('progress')}
      const fields=node('div','','agentForm');
      if(row){
        const format=(key,v)=>key==='progress'?v+'%':key==='done'?(v?'已完成':'待办'):key==='due'?(v?new Date(v*1000).toLocaleString():'无提醒'):v;
        for(const [i,key] of keys.entries()){
          if(item[key]===row[key])continue;
          const proposed=item[key],label=node('label',['标题','提醒','完成状态','进度'][i]),select=node('select');
          select.setAttribute('aria-label',label.textContent);
          select.add(new Option('电脑 · '+format(key,row[key]),'pc'));
          select.add(new Option('手机 · '+format(key,proposed),'phone'));
          const stale=d.base[key==='progress'?4:i]!==row[key]||d.base[3]!==row.revision;
          if(stale)label.append(node('small','版本冲突，默认保留电脑值。'));
          select.value=stale?'pc':'phone';
          select.onchange=()=>{item[key]=select.value==='pc'?row[key]:proposed};
          select.onchange();label.append(select);fields.append(label);
        }
      }
      const finish=text=>{review=false;pending.replaceChildren();label('手机已连接');send({type:'notice',text,cid})};
      const accept=button('确认写入电脑',async()=>{
        if(!valid()||pending.inert||!review||channel.readyState!=='open')return;
        if(row&&keys.every(k=>item[k]===row[k]))return finish('保留电脑版本，未写入。');
        pending.inert=true;
        try{
          const result=await api('portable',{op:'live-merge',lease:s.lease,confirmed:true,changes:[item]},s.aborter.signal);
          if(!valid())return;
          ids.push(...result.created);finish('电脑已确认。');await sync();await refresh();
        }catch(e){if(valid()&&review)finish('未确认写入结果，请在电脑核对，勿重复提交。');throw e}finally{pending.inert=false}
      },'primary');
      pending.replaceChildren(node('strong','核对手机变更'),node('p',row?describe(row):'新增 '+describe(item),'jobline'),fields,accept,
        button('拒绝变更',()=>finish('电脑已拒绝。'),'secondary'));
      send({type:'notice',text:'等候电脑确认。'});
    }
    channel.onmessage=async e=>{
      if(!valid()||!approved||typeof e.data!=='string'||e.data.length>5000)return;
      let d;try{d=JSON.parse(e.data)}catch{return}
      if(d?.type==='pong'){s.lastSeen=Date.now();return}
      if(d?.type==='change')return request(d);
      if(d?.type!=='question'||working||typeof d.text!=='string'||d.text.length>600)return;
      working=true;
      const role=d.role==='friday'?'friday':'jarvis';
      try{const r=await api('portable',{op:'question',lease:s.lease,text:d.text,role},s.aborter.signal);send({type:'reply',text:r.text,role})}
      catch{send({type:'reply',text:'本机模型暂不可用。'})}finally{working=false}
    };
    channel.onclose=()=>{if(valid())disconnect()};
    peer.onconnectionstatechange=()=>{if(valid()&&['failed','disconnected','closed'].includes(peer.connectionState))disconnect()};
    channel.onopen=()=>{
      if(!valid())return;
      status.textContent='请在手机核对编号 '+answerCode+'，一致后再允许连接。'+(follow?'将共享工作状态。':'');
      panel.replaceChildren(button('编号一致，允许连接',async()=>{
        if(!valid()||approved||s.pairing)return;
        s.pairing=true;
        try{
          const result=await api('portable',{op:'pair',confirmed:true,ids,follow},s.aborter.signal);
          if(!valid()){api('portable',{op:'unpair',lease:result.lease}).catch(()=>{});return}
          s.lease=result.lease;
        }finally{s.pairing=false}
        approved=true;setLimit(3600000);label('手机已连接');
        status.textContent='连接有效期 1 小时。关闭面板仍保持连接，休眠或关闭控制台会断开。'+(follow?'工作状态已共享。':'');
        panel.replaceChildren(node('small','已配对设备 1 · 手机 '+answerCode+' · 聊天仅使用本机 2B。失联后须重新配对。'));
        s.lastSeen=Date.now();
        s.timer=setInterval(()=>{
          if(!valid()||Date.now()-s.lastSeen>18000){if(current===s)disconnect();return}
          send({type:'ping'});sync();
        },2200);await sync();
      },'primary'));
    };
    await peer.setLocalDescription(await peer.createOffer());
    for(let i=0;i<80&&valid()&&peer.iceGatheringState!=='complete';i++)await new Promise(r=>setTimeout(r,100));
    if(!valid())return;
    if(!peer.localDescription.sdp.includes('a=candidate:'))throw Error('未获取直连地址，请检查浏览器网络权限。');
    const template=await api('portable',{op:'live-template'},s.aborter.signal);
    if(!valid())return;
    const offer=btoa(JSON.stringify(peer.localDescription.toJSON()));
    const html=template.html.replace('__OFFER__',offer);
    status.textContent='5 分钟内完成配对。请用手机浏览器打开下载的 HTML，点「生成回执」，将回执文件传回此处。';
    const file=node('input');file.type='file';file.accept='.jpair';
    panel.append(button('下载配对页',()=>download('Jarvis-Pair.html',html,'text/html;charset=utf-8'),'primary'),
      button('Android 应用配对文件',()=>download('Jarvis.joffer',offer,'application/octet-stream'),'secondary'),
      node('small','仅选择你自己手机刚生成的回执'),file,
      button('读取配对回执',async()=>{
        const f=file.files[0];if(!f||f.size>32000)throw Error('请选择回执文件。');
        if(!valid()||approved||peer.signalingState!=='have-local-offer')throw Error('配对已失效或已使用。');
        const d=JSON.parse(await f.text());
        if(!valid()||approved||peer.signalingState!=='have-local-offer')return;
        const fp=typeof d.sdp==='string'&&d.sdp.match(/a=fingerprint:sha-256 ([0-9A-F:]{95})/i);
        if(!fp||d.type!=='answer'||/^m=(audio|video)/m.test(d.sdp))throw Error('不是有效的数据通道回执。');
        await peer.setRemoteDescription({type:'answer',sdp:d.sdp});
        if(!valid())return;
        answerCode=fp[1].replaceAll(':','').slice(-10);
        if(!approved&&channel.readyState!=='open')status.textContent='正在建立点对点连接…';
      },'secondary'));
  }
  return {live,disconnect};
}
