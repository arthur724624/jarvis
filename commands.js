export const apps={
  wble:'UTAR WBLE',portal:'UTAR Portal',vscode:'VS Code',calculator:'计算器',notepad:'记事本',
  gmail:'Gmail',calendar:'Google 日历',whatsapp:'WhatsApp',teams:'Teams',github:'GitHub',
  claude:'Claude',google:'Google',youtube:'YouTube',music:'YouTube Music',maps:'地图',
  shopee:'Shopee',facebook:'Facebook',news:'新闻',volume_up:'调高音量',volume_down:'调低音量',mute:'切换静音'
};
const aliases={wobble:'wble',utarwble:'wble',utarportal:'portal',visualstudiocode:'vscode',
  油管:'youtube',谷歌:'google',邮件:'gmail',邮箱:'gmail',日历:'calendar',计算器:'calculator',
  记事本:'notepad',微软团队:'teams',microsoftteams:'teams',调高音量:'volume_up',
  调低音量:'volume_down',音量调大:'volume_up',音量调小:'volume_down',静音:'mute',
  volumeup:'volume_up',volumedown:'volume_down',youtubemusic:'music',地图:'maps',新闻:'news'};
export const wake=/^(?:hey\s+)?(?:jarvis\b|贾维斯|贾维丝|加维斯|嘉维斯|佳维斯|家维斯)[,，。!！\s]*/i;

// Guard the direct-command shortcuts too. A mixed request must not be
// partially executed as a single shortcut before the plan is reviewed.
export function toolRoute(text){
  const reminder=/提醒|通知我|喊我|叫我|闹钟|记得|备忘|\b(?:remind|notify|alarm)\b/i;
  const launch=/打开|开启|启动|调出|开个|开一下|拉起|想用|帮我开|\b(?:open|launch|start)\b/i;
  const read=/性能|磁盘|硬盘|内存|处理器|系统负载|占用|卡顿|cpu|\b(?:performance|disk|memory|ram)\b/i;
  const clauses=text.split(/(?:然后|之后再|并且|并|接着|再(?=过|打开|查|看|提醒|启动)|顺便|同时|，|,|；|;|。|\b(?:then|and)\b)/i);
  const kinds=[reminder,launch,read].filter(rx=>rx.test(text));
  if(!kinds.length)return '';
  if(/删[除掉]|付款|转账|支付|下单|清空|卸载|汇款|格式化|\b(?:delete|erase|remove|pay|purchase|transfer|uninstall)\b/i.test(text))return 'blocked';
  if(/不要|不能|不想|不需要|不准|禁止|取消|别(?!忘|让)|\b(?:not|never|don['’]?t|cancel)\b/i.test(text))return 'blocked';
  if(/^(?:记住|记一下|新增任务|添加任务|添加待办|remember\b|add task\b)/i.test(text))return '';
  if(clauses.filter(c=>kinds.some(rx=>rx.test(c))).length>1&&
     (kinds.length>1||clauses.filter(c=>reminder.test(c)).length>1))return 'plan';
  if(kinds.length>1&&/(?:和|以及|还有|再帮我)/.test(text))return 'plan';
  return '';
}
export function commands(input){
  const t=input.toLowerCase().replace(wake,'').replace(/^(?:please\s+|请|帮我)/,'').replace(/[.!。！\s]+$/,'').trim();
  if(/(?:不要|别|不用|不想|取消|不许|禁止|不准|不需要|不可以|不能|\b(?:no|never|not|don['’]?t|cancel|avoid|stop)\b)/i.test(t)&&!/^stop (?:rotation|spinning)$/.test(t))return null;
  const actions=[];
  for(const part of t.split(/\s*(?:然后|接着|并且|同时|和|以及|、|，|,|\band(?:\s+then)?\b|\bthen\b)\s*/)){
    const key=part.replace(/^(?:打开|开启|启动|进入|(?:open|launch|start)\s+(?:the\s+)?)/,'').replace(/[\s-]/g,'');
    const id=Object.hasOwn(aliases,key)?aliases[key]:key;
    if(!Object.hasOwn(apps,id)||actions.length>=5)return null;
    actions.push(id);
  }
  return actions.length?actions:null;
}

export function reminder(text,now=new Date()){
  const rel=text.match(/^(?:请|帮我)?(\d{1,4})\s*(秒钟?|分钟|小时|天)后提醒我\s*(.+)$/)||
    text.match(/^remind me in (\d{1,4}) (seconds?|minutes?|hours?|days?) (?:to )?(.+)$/i);
  if(rel){
    const mul=/秒|second/i.test(rel[2])?1:/分钟|minute/i.test(rel[2])?60:/小时|hour/i.test(rel[2])?3600:86400;
    return {title:rel[3],due:Math.ceil(+now/1000)+Number(rel[1])*mul};
  }
  const abs=text.match(/^(今天|明天|后天)?\s*(早上|上午|下午|晚上)?\s*(\d{1,2})(?:[:：点时](\d{1,2})?分?)\s*提醒我\s*(.+)$/);
  if(!abs)return null;
  let hour=Number(abs[3]),minute=Number(abs[4]||0);
  if(hour>23||minute>59)throw Error('时间无效，请用 24 小时制。');
  if(['下午','晚上'].includes(abs[2])&&hour<12)hour+=12;
  const when=new Date(now);
  when.setDate(now.getDate()+({明天:1,后天:2}[abs[1]]||0));
  when.setHours(hour,minute,0,0);
  if(when<=now){
    if(abs[1])throw Error('这个时间已过，请重新指定提醒时间。');
    when.setDate(when.getDate()+1);
  }
  return {title:abs[5],due:Math.floor(+when/1000)};
}

// Import only single events with unambiguous floating-local or UTC start times.
export function calendar(text){
  const result=[];let skipped=0;
  for(const match of text.replace(/\r?\n[ \t]/g,'').matchAll(/BEGIN:VEVENT([\s\S]*?)END:VEVENT/gi)){
    const event=match[1];
    const title=event.match(/^SUMMARY(?:;[^:\r\n]*)?:(.+)$/mi)?.[1]?.replace(/\\([,;\\])/g,'$1').trim();
    const start=event.match(/^DTSTART(?:;VALUE=DATE)?:(\d{4})(\d\d)(\d\d)(?:T(\d\d)(\d\d)(\d\d)(Z)?)?$/mi);
    if(!start||!title||/^RRULE|^STATUS:CANCELLED/mi.test(event)){skipped++;continue}
    const [,y,m,d,h='00',min='00',s='00',zone='']=start;
    const due=Date.parse(y+'-'+m+'-'+d+'T'+h+':'+min+':'+s+zone)/1000;
    if(!Number.isFinite(due)||due*1000<=Date.now()||title.length>240){skipped++;continue}
    result.push({kind:'task',title,due});
  }
  return {items:result,skipped};
}
