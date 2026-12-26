// Shared by the desktop and the downloadable offline companion.
const encoder=new TextEncoder();
const bytes=s=>Uint8Array.from(atob(s),c=>c.charCodeAt(0));
function pack(data){
  const v=new Uint8Array(data);let str='';
  for(let i=0;i<v.length;i+=8192)str+=String.fromCharCode(...v.subarray(i,i+8192));
  return btoa(str);
}
async function derive(pass,salt){
  if(!crypto.subtle)throw Error('浏览器无法使用本地加密，请在支持安全上下文的浏览器打开。');
  if(pass.length<12)throw Error('请输入至少 12 个字符的独立同步口令。');
  const key=await crypto.subtle.importKey('raw',encoder.encode(pass),'PBKDF2',false,['deriveKey']);
  return crypto.subtle.deriveKey({name:'PBKDF2',hash:'SHA-256',salt,iterations:600000},key,{name:'AES-GCM',length:256},false,['encrypt','decrypt']);
}
export async function seal(value,pass){
  const random=n=>crypto.getRandomValues(new Uint8Array(n)),salt=random(16),iv=random(12);
  const data=await crypto.subtle.encrypt({name:'AES-GCM',iv},await derive(pass,salt),encoder.encode(JSON.stringify(value)));
  return ['J1',pack(salt),pack(iv),pack(data)].join('.');
}
export async function unpack(raw,pass){
  const [v,s,i,d]=raw.split('.');
  if(v!=='J1'||raw.length>1500000)throw Error('无效的同步文件。');
  try{
    const data=await crypto.subtle.decrypt({name:'AES-GCM',iv:bytes(i)},await derive(pass,bytes(s)),bytes(d));
    return JSON.parse(new TextDecoder().decode(data));
  }catch{throw Error('口令不匹配或文件已损坏。')}
}
export function download(name,data,type='application/octet-stream'){
  const a=document.createElement('a');a.href=URL.createObjectURL(new Blob([data],{type}));a.download=name;
  a.click();setTimeout(()=>URL.revokeObjectURL(a.href),15000);
}
