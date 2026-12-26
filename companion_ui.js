import {seal,unpack,download} from './transfer.js';

export function extras({node,button,dialog,api,refresh,entries,toast,close}){
  const describe=([title,due,done])=>[title,due?new Date(due*1000).toLocaleString():'无期限',done?'已完成':'待办'].join(' · ');
  function mobile(){
    const body=dialog('手机助手 · 离线同步'),box=node('div','','agentForm');
    const pass=node('input'),label=node('label','独立同步口令（至少 12 个字符）');
    pass.type='password';pass.autocomplete='off';label.append(pass);
    box.append(node('small','只带走勾选的待办。用手机浏览器打开下载的 HTML，输入口令。修改后将 .jvs 文件传回这里。请单独保管口令。'),label);
    const list=node('details'),choices=[];
    list.append(node('summary','选择待办（默认不带出任何记录）'));
    for(const {kind,id,title,due,done} of entries()){
      if(kind!=='task')continue;
      const check=node('input'),row=node('label','','inline');
      check.type='checkbox';row.append(check,describe([title,due,done]));list.append(row);
      choices.push({check,item:{id,title,due,done:!!done}});
    }
    if(!choices.length)list.append(node('small','目前没有任务，可以在手机新增。'));
    box.append(list,button('下载加密手机页',async()=>{
      const items=choices.filter(c=>c.check.checked).map(c=>c.item);
      if(items.length>100)throw Error('一次最多 100 条。');
      const packet=await seal({type:'agenda',items},pass.value);
      const {html}=await api('portable',{op:'template'});
      if(box.isConnected)download('Jarvis-Mobile.html',html.replace('__SEALED__',packet),'text/html;charset=utf-8');
    },'primary'));
    const file=node('input'),view=node('div','','agentForm');
    file.type='file';file.accept='.jvs';file.onchange=pass.oninput=()=>view.replaceChildren();
    box.append(node('strong','导入手机变更'),file,button('解密并预览',async()=>{
      view.replaceChildren();
      const f=file.files[0];
      if(!f||f.size>1500000)throw Error('请选择有效的 .jvs 文件。');
      const data=await unpack(await f.text(),pass.value);
      const changes=data.changes;
      if(data.type!=='changes'||!Array.isArray(changes)||!changes.length||changes.length>100)throw Error('无效的变更包。');
      for(const r of changes)view.append(node('div',(r.base?'修改 #'+r.id+' '+describe(r.base)+' → ':'新增 ')+describe([r.title,r.due,r.done]),'jobline'));
      view.append(button('确认合并 '+changes.length+' 项',async()=>{
        if(!confirm('将所列变更写入本机待办？有冲突时整批取消。'))return;
        const {count}=await api('portable',{op:'merge',changes,confirmed:true});
        close();await refresh();toast('已同步 '+count+' 项，请重新下载手机页。');
      },'primary'));
    },'secondary'),view);
    body.append(box);
  }
  async function home(){
    const body=dialog('智能家居'),box=node('div','','agentForm');body.append(box);
    const {devices}=await api('home',{op:'list'});
    if(!devices.length)box.append(node('p','尚未配置设备。启动服务前设置 JARVIS_HA_URL、JARVIS_HA_TOKEN 和 JARVIS_HOME_ENTITIES。设备 ID 用英文逗号隔开，支持灯、风扇和只读传感器。'));
    for(const device of devices){
      const wrap=node('section','','jobline'),status=node('p','未读取'),actions=node('div','','row'),level=node('input');
      level.type='number';level.min=1;level.max=100;level.placeholder='开灯亮度 1–100 %（选填）';
      async function run(op){
        const value=op==='turn_on'&&device.startsWith('light.')&&level.value?Number(level.value):null;
        if(value!==null&&(!Number.isInteger(value)||value<1||value>100))throw Error('请填写 1 到 100 的整数。');
        if(op!=='state'&&!confirm((op==='turn_on'?'开启 ':'关闭 ')+device+(value?' · '+value+'%':'')+'？'))return;
        actions.inert=true;status.textContent='正在核对状态…';
        try{
          const r=await api('home',{device,op,level:value,confirmed:op!=='state'});
          status.textContent=(r.verified===false?'未确认生效 · ':r.verified?'已读回确认 · ':'')+r.state+r.unit+(r.level==null?'':' · '+r.level+'%');
        }catch(e){status.textContent='状态未知';throw e}finally{actions.inert=false}
      }
      wrap.append(node('strong',device),status);actions.append(button('读取状态',()=>run('state'),'secondary'));
      if(device.startsWith('light.'))wrap.append(level);
      if(!device.startsWith('sensor.'))actions.append(button('开启',()=>run('turn_on'),'secondary'),button('关闭',()=>run('turn_off'),'secondary'));
      wrap.append(actions);box.append(wrap);
    }
  }
  return {mobile,home};
}
