// Only the directory selected by the user is accessible. No project scripts run.
const widths=[390,768,1366];
const start='<!-- JARVIS responsive fix -->';
const decoder=new TextDecoder('utf-8',{fatal:true,ignoreBOM:true});
const safePath=s=>/^(?:[\w-]+\/)*[\w.-]+\.(?:js|css)$/i.test(s)&&!s.includes('..');
async function read(handle){
  const file=await handle.getFile();
  if(file.size>1500000)throw Error('单文件超过 1.5 MB，已停止。');
  return decoder.decode(await file.arrayBuffer());
}
async function linked(root,src){
  const path=src.split(/[?#]/)[0].replace(/^\.\//,'').replace(/^\//,'');
  if(!safePath(path))return null;
  const parts=path.split('/');
  while(parts.length>1)root=await root.getDirectoryHandle(parts.shift());
  return read(await root.getFileHandle(parts[0]));
}
async function parse(root,html){
  const template=document.createElement('template');
  template.innerHTML=html;
  const doc=template.content,styles=[],scripts=[],skipped=[];
  if(doc.querySelectorAll('*').length>6000)throw Error('页面元素过多，无法安全预览。');
  const assets=Array.from(doc.querySelectorAll('style,link[rel~="stylesheet"],script'));
  if(assets.length>40)throw Error('资源过多，请单独选择小型静态项目。');
  let bytes=0;
  for(const el of assets){
    const src=el.getAttribute('src')||el.getAttribute('href');
    let body=el.textContent;
    if(src){
      try{body=await linked(root,src)}catch{body=null}
      if(body==null){skipped.push(src);continue}
    }
    if((bytes+=body.length)>4000000)throw Error('页面资源总量过大。');
    if(el.tagName==='SCRIPT')scripts.push(body);
    else styles.push(body);
  }
  const safe=new Set('a abbr address article aside b blockquote br button caption code dd details div dl dt em fieldset figcaption figure footer form h1 h2 h3 h4 h5 h6 header hr i img input label legend li main nav ol option p picture pre section select small span strong summary table tbody td textarea tfoot th thead time tr ul video'.split(' '));
  for(const el of [...doc.querySelectorAll('*')]){
    if(!safe.has(el.localName)||el.namespaceURI!=='http://www.w3.org/1999/xhtml'||el.hasAttribute('is')){
      el.remove();continue;
    }
    for(const attr of [...el.attributes]){
      if(!['class','id','style','height','width','type','placeholder','alt','lang','dir','role','colspan','rowspan','hidden'].includes(attr.name))
        el.removeAttribute(attr.name);
    }
  }
  const js=scripts.join('\n');
  return {body:doc,css:styles.join('\n'),skipped:skipped.length,styles:styles.length,scripts:scripts.length,
    dynamic:/createElement\(|innerHTML|createRoot\(|\.render\(|createApp\(/.test(js),
    fixed:(styles.join('\n').match(/(?:min-)?width\s*:\s*\d{3,}px/gi)||[]).length,
    guards:doc.querySelectorAll('input,button,select,textarea,a').length};
}

async function measure(host,source,fix=''){
  const frame=document.createElement('iframe');
  frame.title='隔离排版检查';frame.setAttribute('sandbox','allow-same-origin');
  frame.className='layoutSample';frame.tabIndex=-1;frame.inert=true;
  // No scripts, external connections, forms, nested frames, images or navigation.
  const loaded=new Promise(resolve=>frame.onload=resolve);
  frame.srcdoc='<!doctype html><meta http-equiv="Content-Security-Policy" content="default-src &apos;none&apos;; style-src &apos;unsafe-inline&apos;; base-uri &apos;none&apos;; form-action &apos;none&apos;"><body></body>';
  host.append(frame);
  try{
    await Promise.race([loaded,new Promise((_,reject)=>setTimeout(()=>reject(Error('预览加载超时。')),4000))]);
    if(!host.isConnected)throw Error('已停止预览。');
    const d=frame.contentDocument,style=d.createElement('style');
    style.textContent=source.css+'\n'+fix+'\n*{transition:none!important;animation:none!important}';
    d.head.append(style);d.body.append(d.importNode(source.body,true));
    return widths.map(width=>{
      frame.style.width=width+'px';
      const viewport=d.documentElement.clientWidth,overflow=Math.max(0,d.documentElement.scrollWidth-viewport);
      const nodes=[...d.body.querySelectorAll('*')];
      const wide=nodes.filter(el=>el.getBoundingClientRect().right>viewport+1);
      const visible=nodes.filter(el=>el.matches('a,button,input,select,textarea')&&el.getBoundingClientRect().width>0).length;
      const tags=[...new Set(wide.map(el=>el.localName))].slice(0,10);
      return {width,overflow,visible,tags};
    });
  }finally{frame.remove()}
}
export function improves(before,after){
  return before.length===after.length&&before.every((b,i)=>b.width===after[i].width&&
    after[i].overflow<=b.overflow&&after[i].visible>=b.visible)&&before.some((b,i)=>after[i].overflow<b.overflow);
}
function rules(rows,level){
  const tags=[...new Set(rows.flatMap(r=>r.tags))].filter(t=>/^[a-z0-9]+$/.test(t));
  if(!tags.length)return '';
  const max=Math.max(...rows.filter(r=>r.overflow).map(r=>r.width));
  return '@media screen and (max-width: '+max+'px) {\n  '+tags.join(', ')+' { box-sizing: border-box; max-width: 100%; min-width: 0; overflow-wrap: anywhere; }\n'+
    (tags.some(t=>['img','video'].includes(t))?'  img, video { height: auto; }\n':'')+
    (level===2?'  main, section, article, div, nav { flex-wrap: wrap; min-width: 0; }\n  pre, table { display: block; max-width: 100%; overflow-x: auto; }\n':'')+'}';
}
export async function replaceExact(handle,original,next){
  if(await read(handle)!==original)throw Error('文件已有其他更改，已停止，请重新检查。');
  const stream=await handle.createWritable();
  try{
    await stream.write(next);await stream.close();
  }catch(e){await stream.abort().catch(()=>{});throw e}
  if(await read(handle)!==next)throw Error('写入后内容不一致，请检查备份。');
}
function table(node,rows,after){
  const wrap=node('div','','layoutGrid');
  for(const name of ['视口','原溢出','修复后'])wrap.append(node('small',name));
  rows.forEach((r,i)=>{
    for(const text of [r.width+' px',r.overflow+' px',after?after[i].overflow+' px':'—'])wrap.append(node('span',text));
  });
  return wrap;
}

export function projectDesk({node,button,dialog,edit,discuss}){
  return function audit(goal){
    const panel=dialog('FRIDAY · 网页布局检查');
    panel.append(node('div',goal,'jobline'),node('p','选择项目根目录。浏览器只读识别框架，静态 HTML 可在此检查和修复。'));
    const guide=node('details');
    guide.append(node('summary','React / Next.js / Vue / Vite 项目检查'),
      node('p','在 JARVIS 文件夹双击 Review-Project.cmd，粘贴项目路径。首次自动安装检查器依赖。先看组件依赖和建议，可信项目输入 TEST 在副本中构建并比较三种宽度。查看 compare.html 后输入 APPLY 才会写回源文件。'),
      node('small','仅对已安装依赖的可信项目运行。构建脚本拥有当前 Windows 用户权限。测试副本、截图和备份留在 .local-ai/project-runs。'));
    panel.append(guide);
    const result=node('div','','agentForm');
    async function check(){
      if(!window.showDirectoryPicker)throw Error('请选择桌面版 Chrome 或 Edge 打开本机控制台。');
      const root=await window.showDirectoryPicker({mode:'read'});
      if(!panel.contains(result))return;
      try{
        const pkg=JSON.parse(await read(await root.getFileHandle('package.json')));
        const deps={...pkg.dependencies,...pkg.devDependencies};
        const frameworks=['react','next','vue','vite','@vue/cli-service','react-scripts'].filter(k=>deps[k]);
        if(frameworks.length){
          const summary=root.name+' · '+frameworks.join(' / ')+' · '+Object.keys(deps).length+' 项依赖';
          result.replaceChildren(node('strong',summary),node('p','已识别动态项目。请通过本机检查器核对构建与实际渲染效果。'));
          if(discuss)result.append(button('带入工作台制定检查计划',()=>discuss('为 '+summary+' 制定检查计划。仅有框架信息，尚未读取项目代码。'),'secondary'));
          guide.open=true;
          return;
        }
      }catch(e){if(e.name!=='NotFoundError'&&!(e instanceof SyntaxError))throw e}
      let file;
      try{file=await root.getFileHandle('index.html')}catch{throw Error('请选择直接包含 index.html 的项目目录。')}
      const html=await read(file);
      if(html.includes(start)||!/<\/head\s*>/i.test(html)||/http-equiv\s*=\s*["']?content-security-policy/i.test(html))
        throw Error('页面缺少常规 head、存在内容安全策略或已经打过补丁。为避免重复写入，本次跳过。');
      const source=await parse(root,html);
      result.replaceChildren(node('div',root.name+' / index.html'),node('small',
        source.styles+' 份样式 · '+source.scripts+' 份脚本 · '+source.fixed+' 处固定宽度 · 跳过 '+source.skipped+' 项资源'));
      if(source.dynamic||source.skipped)result.append(node('p','存在动态内容或未加载的资源，结果只反映静态页面。','warn'));
      const before=await measure(result,source);
      const overflow=before.filter(r=>r.overflow);
      if(!overflow.length){
        result.append(table(node,before),node('p','三种宽度均未测到横向溢出，没有修改文件。'));
        return;
      }
      let best=null;
      for(const level of [1,2]){
        const css=rules(before,level);
        if(!css)continue;
        const after=await measure(result,source,css);
        const cost=after.reduce((n,r)=>n+r.overflow,0);
        if(improves(before,after)&&(!best||cost<best.cost))best={css,after,cost};
        if(!cost)break;
      }
      result.append(node('div','溢出涉及 '+[...new Set(overflow.flatMap(r=>r.tags))].join('、')),table(node,before,best?.after));
      if(!best)return result.append(node('p','尝试后未能改善布局或减少了可见控件，未写入。'));
      const next=html.replace(/<\/head\s*>/i,tag=>start+'\n<style>\n'+best.css+'\n</style>\n'+tag);
      const preview=node('pre',best.css);
      const apply=button('核对并应用修复',async()=>{
        if(!confirm('在 '+root.name+' 创建 index.html 的原始备份并更新该文件？仅验证静态溢出和可见控件数量，请另行检查交互功能。'))return;
        if(await root.requestPermission({mode:'readwrite'})!=='granted')throw Error('未获得写入权限。');
        apply.disabled=true;
        const backup='index.html.jarvis-'+crypto.randomUUID()+'.bak';
        const copy=await root.getFileHandle(backup,{create:true});
        await replaceExact(copy,'',html);
        result.append(node('small','本地备份 · '+backup));
        const undo=()=>replaceExact(file,next,html);
        try{
          await replaceExact(file,html,next);
          const written=await parse(root,await read(file));
          const verified=await measure(result,written);
          if(!improves(before,verified)||verified.some((r,i)=>r.overflow!==best.after[i].overflow))
            throw Error('复核结果改变。');
        }catch(e){
          if(await read(file)===next){await undo();throw Error('复核未通过，已还原原文件。')}
          throw e;
        }
        const report=root.name+' · 已复核静态布局。'+before.map((r,i)=>r.width+'px 溢出 '+r.overflow+' → '+best.after[i].overflow+'px').join('，');
        const revert=button('撤销本次修改',async()=>{
          if(!confirm('恢复本次修复前的 index.html？'))return;
          await undo();result.replaceChildren(node('p','已核对并还原原文件。'));
        },'secondary');
        result.append(node('p',report),revert,button('记入项目进展',()=>edit('memory',{
          title:report.slice(0,240),owner:'friday',category:'project',project:root.name.slice(0,64)}),'secondary'));
      },'primary');
      result.append(node('small','将在 head 末尾添加以下响应式样式。原有脚本保持不变。'),preview,apply);
    }
    const pick=button('选择项目并只读检查',async()=>{
      pick.disabled=true;
      try{await check()}finally{pick.disabled=false}
    },'primary');
    panel.append(pick,result);
  };
}
