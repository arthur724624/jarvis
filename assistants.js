import {wake} from './commands.js';

// Keep ordinary references to the day of the week intact.
const fridayWake=/^(?:hey\s+)?(?:friday\b(?=$|[,，。!！]|[\u3400-\u9fff]|\s+(?:switch|open|stop|please|run|show|check|what|how|can|help)\b|\s+[\u3400-\u9fff])|弗莱迪|芙莱蒂|弗莱蒂|星期五(?=[,，。!！]))[,，。!！\s]*/i;
export function stripWake(text,assistant){
  return text.replace(assistant==='friday'?fridayWake:wake,'').trim();
}

// Browser transcripts may insert punctuation, filler words and spaces in a name.
// Only consume a name at the beginning. Never remove an initial negation.
export function speechInput(text,assistant){
  const raw=text.trim(),prefix=/^(?:hey|hi|hello|嘿|嗨|你好|哈喽)[，,。.!！、\s]*/i;
  const candidate=raw.replace(prefix,'').replace(/^賈\s*維\s*斯/,'贾维斯').replace(/^弗\s*萊\s*迪/,'弗莱迪');
  // Approximate sounds can resolve only a closed list of read-only questions.
  // Never pass an unmatched suffix into the command parser.
  const simple=candidate.replace(/[\s，,。.?？！!、：:]/g,'');
  const near=simple.match(assistant==='friday'?/^[弗芙福佛符伏夫付傅富][来來莱萊][迪蒂笛第弟]/:/^[贾賈佳加嘉家假甲脚腳架][维維威唯圍围韦韋偉伟][斯丝絲思史司]/);
  if(near){
    const what=simple.slice(near[0].length);
    if(/^(?:现在|現在)?(?:几点|幾點)(?:钟|鐘)?$/.test(what))return {woke:true,q:'现在几点'};
    if(/^(?:电脑|電腦|系统|系統)(?:状态|狀態)$/.test(what))return {woke:true,q:'电脑状态'};
    if(/^(?:响应诊断|響應診斷)$/.test(what))return {woke:true,q:'响应诊断'};
  }
  const jarvis=/^(?:jar[\s-]*vis\b|贾\s*维\s*[斯丝思]|贾\s*威\s*斯|[加嘉佳家假]\s*维\s*斯|贾\s*维\s*史|贾\s*韦\s*斯)[，,。.!！?？、：:\s]*/i;
  const friday=/^(?:friday\b(?=$|[\s，,。.!！?？、：:\u3400-\u9fff])|弗\s*莱\s*[迪蒂]|芙\s*莱\s*[迪蒂]|佛莱迪|星期五(?=[，,。.!！?？、：:]))[，,。.!！?？、：:\s]*/i;
  const match=candidate.match(assistant==='friday'?friday:jarvis);
  if(!match)return {woke:false,q:raw};
  if(assistant==='friday'&&candidate===raw&&/^friday\s+[a-z]/i.test(raw)&&stripWake(raw,assistant)===raw)
    return {woke:false,q:raw};
  return {woke:true,q:candidate.slice(match[0].length).trim()};
}

export function isRecentEcho(text,spoken,reading,elapsed){
  const clean=s=>s.toLowerCase().replace(/[\s\p{P}\p{S}]/gu,'');
  const input=clean(text);
  return !!input&&(reading||elapsed<950)&&clean(spoken).includes(input);
}

export const speechProfiles={
  sensitive:{gain:2.1,follow:20000,gap:520},
  normal:{gain:1,follow:12000,gap:850},
  noisy:{gain:.9,follow:8000,gap:1050}
};
export function switchRequest(raw){
  const text=raw.trim().replace(/[，。！.!]+$/,'').trim();
  const command=text.replace(wake,'').replace(fridayWake,'');
  const target=command.match(/^(?:请|帮我)?(?:切换(?:到|至|回)?|换到|换成|进入|启用|启动|切回|(?:please\s+)?switch (?:back )?to\s+)\s*(friday|星期五|弗莱迪|芙莱蒂|弗莱蒂|jarvis|贾维斯|贾维丝)\s*(?:模式|mode)?$/i)
    ||text.match(/^(friday|jarvis|贾维斯|星期五)\s*(?:模式|mode)$/i);
  if(target)return /^(jarvis|贾维斯|贾维丝)$/i.test(target[1])?'jarvis':'friday';
}

export function chooseVoice(voices,assistant,zh,local){
  const match=voices.filter(v=>(!local||v.localService)&&(zh?/^zh\b/i:/^en\b/i).test(v.lang.replace('_','-')));
  const preferred=assistant==='friday'
    ? (zh?/Huihui|Yaoyao|Xiaoxiao|Xiaoyi|Tingting|Meijia|晓晓|慧慧|瑶瑶/i:/Zira|Sonia|Aria|Jenny|Samantha|Hazel|Victoria|Female/i)
    : (zh?/Kangkang|Yunxi|Yunjian|Yunyang|康康/i:/Ryan|Thomas|David|Mark|Daniel|George/i);
  return match.find(v=>preferred.test(v.name))||match.find(v=>(zh?/zh[-_]CN/i:/en[-_]GB/i).test(v.lang))||match[0];
}

// Only complete, read-only requests can trigger a local tool. Leave reminders,
// quotes, negations and multi-action commands to the existing command parser.
export function toolRequest(input){
  const q=input.trim().replace(/[。，！!?？.]+$/,'').replace(/^(?:请帮我|麻烦你|请你|帮我|请|please\s+)\s*/i,'');
  if(/^(?:(?:检查|看看|看一下|分析|诊断|查查|检测|查)(?:一下|下)?\s*)?(?:我的?|这台)?(?:电脑|系统|笔记本|计算机|电脑运行)(?:的?性能(?:怎么样|如何)?|(?:为什么|怎么|为何)?(?:会|变得|这么|那么|很|特别|有点|总是|最近|一直)*(?:慢|卡|卡顿|变慢)(?:了|啊|呢)?)$/u.test(q)
    || /^(?:(?:检查|分析|看看|查查|诊断|查)(?:一下|下)?)?(?:为什么|怎么|为何)(?:我的?)?(?:电脑|笔记本|系统)(?:这么|那么|很|会|变得)?(?:慢|卡|卡顿)(?:了|啊|呢)?$/.test(q)
    || /^(?:性能分析|分析性能|check (?:my )?(?:pc )?performance|why is my (?:computer|pc|laptop) (?:so )?slow)$/i.test(q))return 'performance';
  if(/^(?:(?:运行|做一次|开始|进行)?(?:故障诊断|系统诊断|诊断故障|电脑诊断)|检查(?:一下)?(?:系统|电脑)(?:故障|有没有问题)|(?:run )?diagnostics)$/i.test(q))return 'diagnostics';
  if(/^(?:代码排错|编程与\s*debug|调试(?:一下)?代码|检查代码|分析报错|debug(?: code)?)$/i.test(q))return 'debug';
  if(/^(?:数据分析|分析(?:一下)?(?:表格|数据|csv|excel(?:表格)?)|analyze data)$/i.test(q))return 'table';
}

export function performanceDetails(stats,samples){
  const {cpu,ram,total,disk,free}=stats;
  const lines=[],tips=[];
  if(cpu!=null){
    let line='处理器 '+cpu+'%';
    if(samples.length>1){
      const mean=samples.reduce((sum,[,v])=>sum+v,0)/samples.length;
      const seconds=Math.round((samples.at(-1)[0]-samples[0][0])/1000);
      if(seconds>0)line+=' · 近 '+seconds+' 秒平均 '+Math.round(mean)+'%，峰值 '+Math.max(...samples.map(s=>s[1]))+'%';
      if(seconds>=10&&mean>=85)tips.push('处理器平均负载较高，可在任务管理器按 CPU 占用排序，检查耗时进程。');
    }
    lines.push(line);
  }
  if(ram!=null)lines.push('内存 '+ram+'%'+(total?' · 共 '+total+' GB':''));
  if(disk!=null)lines.push('程序所在磁盘已用 '+disk+'%'+(free!=null?' · 剩余 '+free+' GB':''));
  if(ram>=85)tips.push('内存占用偏高，可先保存工作，再关闭闲置应用。');
  if(disk>=90||(free!=null&&free<10))tips.push('磁盘空间紧张，建议先在 Windows 存储设置中查看大文件和临时文件。');
  if(!lines.length)return {facts:'暂时读不到系统指标。',advice:'请检查本机服务。'};
  const advice=tips.length?tips.join('\n'):'当前可用指标未触发预警。短时采样无法排除间歇性卡顿，建议在卡顿时重新检查。';
  return {facts:lines.join('\n'),advice};
}
export function performanceReport(stats,samples){
  const {facts,advice}=performanceDetails(stats,samples);
  return facts+'\n'+advice;
}

export function safeSpeech(text){
  if(/密码|验证码|密钥|令牌|口令|password|passcode|api[_ -]?key|bearer\s|token\s*[:=]|sk-[a-z0-9]{12}/i.test(text))return '';
  return text.replace(/\x60{3}[\s\S]*?(?:\x60{3}|$)|\x60[^\x60]*\x60/g,'').replace(/https?:\/\/\S+/g,'').replace(/[*#_~·]/g,'').slice(0,420);
}

export function interruption(text){
  return text.trim().match(/^(?:停(?:一下|止)?|stop|berhenti)[，,。.!！\s]+(.+)$/i)?.[1]?.trim()||'';
}

export function holdKey(e,code='Space'){
  if(e.isComposing||e.keyCode===229||e.repeat||e.metaKey||e.altKey||e.shiftKey)return false;
  return code==='F8'?e.code==='F8'&&!e.ctrlKey:code==='Space'&&e.code==='Space'&&!!e.ctrlKey;
}

// Continuous engines advance the index. Some engines reuse zero across phrases.
export function finalPacket(){
  let last=-1,previous;
  return (index,phrase)=>{
    if(!Number.isInteger(index)||index<0||index<last||(index===last&&phrase===previous))return false;
    last=index;previous=phrase;return true;
  };
}
