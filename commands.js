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
  text=text.replace(/提醒我不要忘记/g,'提醒我记得').replace(/能不能|可不可以/g,'可以');
  if(/^\s*(?:记住|记一下|新增任务|添加任务|添加待办|remember\b|add task\b)/i.test(text))return '';
  if(/先不打开|没让|不是让|不允许|算了|不必|改成|撤回|\b(?:jangan|tak perlu|batal(?:kan)?|tidak mahu|forget it|never mind|instead)\b/i.test(text))return 'blocked';
  const reminder=/提醒|通知我|喊我|叫我|闹钟|记得|备忘|\b(?:remind|notify|alarm)\b/i;
  const launch=/打开|开启|启动|调出|开个|开一下|拉起|想用|帮我开(?!发)|\b(?:open|launch|start)\b/i;
  const read=/性能|磁盘|硬盘|内存|处理器|系统负载|占用|卡顿|cpu|\b(?:performance|disk|memory|ram)\b/i;
  const clauses=text.split(/(?:然后|之后再|并且|并|接着|再(?=过|打开|查|看|提醒|启动)|顺便|同时|，|,|；|;|。|\b(?:then|and)\b)/i);
  const kinds=[reminder,launch,read].filter(rx=>rx.test(text));
  if(!kinds.length)return '';
  if(/删[除掉]|付款|转账|支付|下单|清空|卸载|汇款|格式化|\b(?:delete|erase|remove|pay|purchase|transfer|uninstall)\b/i.test(text))return 'blocked';
  if(/不要|不能|不想|不需要|不准|禁止|取消|别(?!忘|让)|\b(?:not|never|don['’]?t|cancel)\b/i.test(text))return 'blocked';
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

export function timeNumber(s){
  const digits=s.replace(/[零〇一二两三四五六七八九]/g,c=>'001223456789'['零〇一二两三四五六七八九'.indexOf(c)]);
  const ten=digits.match(/^(\d?)十(\d?)$/);
  return ten?Number(ten[1]||1)*10+Number(ten[2]||0):Number(digits);
}

function localClock(s,now){
  const match=s.match(/^(?:(今天|明天|后天|大后天)|((?:下下|下|本|这)个?(?:周|星期|礼拜))([一二三四五六日天1-7])|(?:(\d{4})年)?(\d{1,2})月(\d{1,2})[日号])?(早上|上午|下午|晚上|中午|凌晨|午夜)?(\d{1,2})(?:[:：](\d{2})|[点时](?:(半|一刻|三刻)|(\d{1,2})分?)?)$/);
  if(!match)return null;
  const [,day,week,weekday,year,month,date,period,h,digital,quarter,m]=match;
  let hour=Number(h);
  const minute=quarter?{'半':30,'一刻':15,'三刻':45}[quarter]:Number(digital||m||0);
  if(hour>23||minute>59||(period&&(hour<1||hour>12)))return null;
  const when=new Date(now);
  if(day)when.setDate(when.getDate()+({今天:0,明天:1,后天:2,大后天:3}[day]));
  if(week){
    const target=/日|天/.test(weekday)?7:timeNumber(weekday);
    const weeks=week.startsWith('下下')?2:week.startsWith('下')?1:0;
    when.setDate(when.getDate()+weeks*7+target-(when.getDay()||7));
  }
  if(month){
    const mo=Number(month)-1,d=Number(date);
    const next=mo<now.getMonth()||(mo===now.getMonth()&&d<now.getDate());
    const y=year?Number(year):now.getFullYear()+Number(next);
    when.setFullYear(y,mo,d);
    if(when.getFullYear()!==y||when.getMonth()!==mo||when.getDate()!==d)return null;
  }
  if(period==='晚上'&&hour===12){
    when.setDate(when.getDate()+1);hour=0;
  }else if(['下午','晚上','中午'].includes(period)&&hour<12)hour+=12;
  else if(['凌晨','午夜','上午'].includes(period)&&hour===12)hour=0;
  when.setHours(hour,minute,0,0);
  if(when<=now&&!day&&!week&&!month)when.setDate(when.getDate()+1);
  return when>now&&when.getFullYear()<2100?Math.floor(+when/1000):null;
}

export function reminder(text,now=new Date()){
  text=text.trim().replace(/[。.]+$/,'').trim();
  if(/\b(?:jangan|batal|tukar|cancel|instead|actually|rather|not)\b|改成|改为|取消/i.test(text))return null;
  const fraction=text.match(/^ingatkan (?:saya|aku) dalam (setengah|suku) jam[,，]? untuk (.+)$/i);
  if(fraction)return {title:fraction[2],due:Math.floor(+now/1000)+(fraction[1].toLowerCase()==='suku'?900:1800)};
  const single=text.match(/^ingatkan (saya|aku) dalam sejam( (?:suku|setengah))? untuk (.+)$/i);
  if(single)text='ingatkan '+single[1]+' dalam satu jam'+(single[2]||'')+' untuk '+single[3];
  const malay=text.trim().match(/^ingatkan (?:saya|aku) dalam (satu|dua|tiga|empat|lima|enam|tujuh|lapan|sembilan|sepuluh) jam(?: (suku|setengah))? untuk (.+)$/i);
  if(malay&&!/\b(?:jangan|batal|tukar)\b/i.test(text)){
    const h='satu dua tiga empat lima enam tujuh lapan sembilan sepuluh'.split(' ').indexOf(malay[1].toLowerCase())+1;
    return {title:malay[3],due:Math.ceil(+now/1000)+3600*h+({suku:900,setengah:1800}[malay[2]?.toLowerCase()]||0)};
  }
  const spoken=text.match(/^remind me in (.+?) to (.+)$/i)||text.match(/^in (.+?)[,，]? remind me to (.+)$/i);
  if(spoken){
    const phrase=spoken[1].toLowerCase();
    const fractional=phrase.match(/^(a quarter|a half|three quarters) (?:of )?an hour$/);
    const hours=phrase.match(/^(a|an|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|\d{1,4})(?: and (a half|a quarter|three quarters))? hours?(?: and (a half|a quarter|three quarters))?$/);
    const extra={['a quarter']:15,'a half':30,'three quarters':45};
    let minutes=fractional?extra[fractional[1]]:0;
    if(hours&&!(hours[2]&&hours[3])){
      const h=Number(hours[1])||(/^(?:an?)$/.test(hours[1])?1:'zero one two three four five six seven eight nine ten eleven twelve'.split(' ').indexOf(hours[1]));
      if(h>0)minutes=60*h+(extra[hours[2]||hours[3]]||0);
    }
    if(minutes>0&&minutes<=366*1440)return {title:spoken[2],due:Math.floor(+now/1000)+minutes*60};
  }
  const english=text.match(/^remind me in (\d{1,4}) (seconds?|minutes?|hours?|days?) (?:to )?(.+)$/i);
  if(english){
    if(/^(?:to$|(?:hours?|minutes?|days?|seconds?)\b)/i.test(english[3]))return null;
    const unit=/second/i.test(english[2])?1:/minute/i.test(english[2])?60:/hour/i.test(english[2])?3600:86400;
    return {title:english[3],due:Number(english[1])&&Number(english[1])*unit<=366*86400?Math.ceil(+now/1000)+Number(english[1])*unit:null};
  }
  const request=text.trim().match(/^(.+?)提醒我\s*(.*)$/);
  if(!request)return null;
  const s=request[1].replace(/\s+/g,'').replace(/^(?:请|帮我|麻烦你|在|再过|过)+/,'')
    .replace(/(?:记得|请|帮我|，|,)+$/,'').replace(/([天日号]|(?:周|星期|礼拜)[一二三四五六1-7])[,，]/,'$1');
  const title=request[2].trim();
  if(!title)return {title,due:null};
  if(!s||/不要|别(?!忘)|取消|禁止|如何|怎么|举例|解释|翻译|假如|如果/.test(s))return null;
  const rel=s.match(/^(\d{1,4}|[零〇一二两三四五六七八九十]{1,3}|半)个?(半)?(秒钟?|分钟|小时|刻钟|天)(半|[\d零〇一二两三四五六七八九十]{1,4}分钟?)?(?:之后|以后|后)$/);
  if(rel){
    const n=rel[1]==='半'?0.5:timeNumber(rel[1]);
    const factor={秒:1,秒钟:1,分钟:60,刻钟:900,小时:3600,天:86400}[rel[3]];
    const extra=rel[2]||rel[4];
    if(extra&&(rel[3]!=='小时'||rel[1]==='半'||(rel[2]&&rel[4])))return {title,due:null};
    const seconds=n*factor+(!extra?0:extra==='半'?1800:timeNumber(extra.replace(/分钟?$/,''))*60);
    return {title,due:seconds>0&&seconds<=366*86400?Math.ceil(+now/1000+seconds):null};
  }
  // Only convert numerals belonging to time fields. Never strip date qualifiers.
  const normalized=s.replace(/^今晚/,'今天晚上').replace(/^(\d{4})-(\d{1,2})-(\d{1,2})(?=[早上下午晚凌夜]|\d{1,2}[:：点时])/, '$1年$2月$3日')
    .replace(/[零〇一二两三四五六七八九十]+(?=月|日|号|点|时|分)/g,n=>String(timeNumber(n)));
  const due=localClock(normalized,now);
  if(due!=null)return {title,due};
  if(/晚一点|早一点|迟一点|晚点|早点|等会|一会|稍后|过会|左右|大概|差不多|[年月日号周]|星期|礼拜|[上下午晚夜晨天]|[:：点时]\d*/.test(s))
    return {title,due:null};
  return null;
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
