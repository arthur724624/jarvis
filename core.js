// Software 3D projection keeps the dashboard independent of WebGL and CDNs.
const c=document.querySelector('#core'), g=c.getContext('2d'), tau=Math.PI*2;
const motion=matchMedia('(prefers-reduced-motion: reduce)');
let reduced=motion.matches,dirty=true,raf=0,timer=0;
const names=['SYNAPSE','TORUS KNOT','ICOSPHERE','CRYSTAL','ARC RING'];
let index=0, imported=[], points=[], angle=0, pitch=.32, zoom=1, auto=!reduced, drag, phase=0, last=0;
const clamp=(v,a,b)=>Math.min(b,Math.max(a,v));
let level=0,quietSince=0;
const meter=document.getElementById('micLevel');
function build(){
  dirty=true;
  points=[];
  if(index===5) points=imported;
  else if(index===0||index===2){
    for(let j=1;j<72;j++){
      const t=Math.PI*j/72,n=Math.round(180*Math.sin(t));
      for(let i=0;i<n;i++){
        const a=i*tau/n+.05*j, b=index===2?t:t+.034*Math.sin(6*a+4*t)*Math.sin(t);
        const r=index===2?1:1+.105*Math.sin(a*3+5*t)*Math.sin(t)+.035*Math.sin(a*8-7*t);
        points.push([r*Math.sin(b)*Math.cos(a),r*Math.cos(b),r*Math.sin(b)*Math.sin(a),j%8===0]);
      }
    }
  }else if(index===3){
    for(let j=-46;j<=46;j++){
      const y=j/46;
      for(let i=0;i<4;i++){
        const a=i*tau/4,r=1-Math.abs(y);
        for(let k=0;k<32;k++){
          let x=r*k/32,z=r-x;
          points.push([x*Math.cos(a)-z*Math.sin(a),y*1.22,z*Math.cos(a)+x*Math.sin(a),k===0]);
        }
      }
    }
  }else{
    for(let j=0;j<300;j++)for(let i=0;i<36;i++){
      let a=tau*j/300,b=tau*i/36,k=index===1?3:0;
      const r=(k?.63:.8)+(k?.31:0)*Math.cos(a*k)+.19*Math.cos(b);
      points.push([r*Math.cos(a*(k?2:1)),.19*Math.sin(b)+.42*Math.sin(a*k),r*Math.sin(a*(k?2:1)),j%10===0]);
    }
  }
  document.querySelector('#model').textContent=names[index];
}
function arc(r,a,b,color,w=1){
  g.beginPath();g.arc(0,0,r,a,b);g.strokeStyle=color;g.lineWidth=w;g.stroke();
}
function frame(now){
  raf=0;
  if(document.hidden||document.body.classList.contains('sleep'))return;
  renderCore(now);
  const mode=document.documentElement.dataset.display;
  if(!drag&&(mode==='still'||reduced))return;
  const delay=drag?0:mode==='eco'?105:now-quietSince>1800?52:16;
  timer=setTimeout(()=>{timer=0;raf=requestAnimationFrame(frame)},delay);
}
function invalidate(){
  dirty=true;
  clearTimeout(timer);
  if(!raf)raf=requestAnimationFrame(frame);
}
motion.addEventListener('change',()=>{reduced=motion.matches;invalidate()});
document.addEventListener('visibilitychange',invalidate);
new ResizeObserver(invalidate).observe(c);
const changes=new MutationObserver(invalidate);
changes.observe(document.body,{attributes:true,attributeFilter:['class']});
changes.observe(document.documentElement,{attributes:true,attributeFilter:['data-display','data-assistant']});
export function renderCore(now){
  const active=document.body.matches('.busy,.listening,.speaking')||drag;
  if(active)quietSince=now;
  const idle=now-quietSince>1800;
  const mode=document.documentElement.dataset.display,eco=mode==='eco',still=mode==='still'||reduced;
  if(document.body.classList.contains('sleep')||(!dirty&&!drag&&(still||now-last<12)))return;
  dirty=false;
  const d=Math.min(160,now-last); last=now;
  if(auto&&!drag&&!still){angle+=d*.00028;phase+=d*.00032}
  if(still)now=0;
  const w=c.clientWidth,h=c.clientHeight,p=Math.min(eco?1:2,devicePixelRatio);
  if(c.width!==Math.round(w*p)||c.height!==Math.round(h*p)){c.width=Math.round(w*p);c.height=Math.round(h*p)}
  g.setTransform(p,0,0,p,0,0);g.clearRect(0,0,w,h);g.translate(w/2,h*.51);
  const R=Math.min(w*.45,h*.455),busy=document.body.classList.contains('busy');
  const friday=document.documentElement.dataset.assistant==='friday';
  let gradient=g.createRadialGradient(0,0,0,0,0,R*1.33);
  gradient.addColorStop(0,friday?'#cd401556':'#127faf45');gradient.addColorStop(.58,friday?'#b5360a2e':'#1469962a');gradient.addColorStop(1,friday?'#ed420000':'#056f9900');
  g.fillStyle=gradient;g.fillRect(-w/2,-h/2,w,h);
  g.fillStyle=friday?'#f1744e40':'#6bbfde44';
  for(let i=-12;i<=12;i++)for(let j=-10;j<=10;j++){
    if(i*i+j*j<35||i*i+j*j>118)continue;
    g.fillRect(i*R*.124,j*R*.124,1,1);
  }
  for(let i=0;i<180;i++){
    let a=i*tau/180,co=Math.cos(a),si=Math.sin(a),r=R*(i%15===0?.936:i%5===0?.957:.977);
    g.beginPath();g.moveTo(co*r,si*r);g.lineTo(co*R,si*R);
    g.strokeStyle=i%15===0?(friday?'#ffc583':'#99eaff'):(friday?'#fc765480':'#5cabc27a');g.lineWidth=i%5===0?1.5:1;g.stroke();
  }
  arc(R*.91,0,tau,friday?'#f357335c':'#409fbc5c');arc(R*1.046,0,tau,friday?'#ff9f6133':'#5caac533');
  for(let i=0;i<3;i++){
    let a=i*tau/3+phase*.5;
    arc(R*.908,a,a+.45,friday?'#ff9f51':'#83dfff',2);
    arc(R*.908,a+.5,a+.62,friday?'#ff482c':'#4ab9e6',2);
    arc(R*1.048,-a,-a+.14,'#ebb375',2.4);
    arc(R*.79,a+.6,a+1.7,friday?'#f9734457':'#53b7d457');
  }
  const ca=Math.cos(angle),sa=Math.sin(angle),cp=Math.cos(pitch),sp=Math.sin(pitch);
  const speaking=document.body.classList.contains('speaking'),listening=document.body.classList.contains('listening');
  level=level*.67+(meter?.value||0)*.33;
  if(!reduced&&level>.012){
    for(let i=0;i<54;i++){
      const a=i*tau/54+phase*.3;
      const v=.5+.5*Math.sin(i*.81+phase*13);
      const r=R*(.719+.072*v*level);
      arc(r,a,a+.052,friday?'#ffa864':'#a5f6ff',1+level*2);
    }
  }
  if(!reduced&&(speaking||listening)){
    const a=now*.002;
    for(let i=0;i<3;i++)arc(R*(.82+.018*i),a+i*tau/3,a+i*tau/3+(speaking?1.55:.75),friday?'#ff925f':'#7ee3ff',2);
  }
  const size=R*.61*zoom*(reduced?1:busy?1+.04*Math.sin(now*.008):speaking?1+.064*Math.sin(now*.013):listening?1.07:1);
  g.save();g.beginPath();g.arc(0,0,R*.866,0,tau);g.clip();
  g.globalCompositeOperation='lighter';
  const scale=Math.max(.72,R/194);
  g.fillStyle=busy?'#ffcd82':friday?'#ff642d':'#51d3ff';
  const stride=eco&&points.length>4000?3:idle&&points.length>4000?2:1;
  for(let k=0;k<points.length;k+=stride){
    const [x,y,z,lit]=points[k];
    const x1=x*ca-z*sa,z1=x*sa+z*ca,y1=y*cp-z1*sp,z2=y*sp+z1*cp;
    const response=still||level<.001?1:1+level*.095*(1+Math.cos(y*8+phase*19));
    const perspective=response*size/(1.06-.2*z2),s=scale*(lit?2.15:1.34)*(.94+z2*.35);
    g.globalAlpha=clamp(.49+.45*z2+(lit?.25:0),.1,1);
    g.fillRect(x1*perspective,y1*perspective,s,s);
  }
  g.globalAlpha=1;
  if(index===0){
    for(let j=0;j<6;j++){
      g.beginPath();
      for(let i=0;i<=220;i++){
        const a=tau*i/220,r=size*(.91+.074*Math.sin(a*4+phase*2+j*.29));
        g.lineTo(Math.cos(a)*r,Math.sin(a)*r);
      }
      g.strokeStyle=busy?'#ffbf7d70':friday?'#ff955073':'#4fcfff64';g.lineWidth=1;g.stroke();
    }
  }
  g.restore();
  for(let i=0;i<2;i++){
    g.save();g.rotate((i?-1:1)*(.36+.08*Math.cos(phase)));
    g.beginPath();g.ellipse(0,0,R*1.126,R*.33,0,0,tau);g.strokeStyle=friday?'#ffa66d52':'#8edbf547';g.stroke();
    let a=phase*(i?1.4:-1.1)+i*3.5;
    g.translate(Math.cos(a)*R*1.126,Math.sin(a)*R*.33);
    g.shadowBlur=12;g.shadowColor=g.fillStyle=i?'#ffbf73':friday?'#ff512e':'#82edff';
    g.beginPath();g.arc(0,0,3.2,0,tau);g.fill();g.restore();
  }
}
export function control(op,x=0,y=0){
  invalidate();
  if(op==='next'||op==='previous'){index=(index+(op==='next'?1:names.length-1))%names.length;zoom=1;build()}
  if(op==='spin')auto=!auto;
  if(op==='play')auto=true;
  if(op==='pause')auto=false;
  if(op==='reset'){pitch=.32;angle=0;zoom=1}
  if(op==='zoom')zoom=clamp(zoom*x,.32,2.6);
  if(op==='rotate'){angle+=x;pitch=clamp(pitch+y,-Math.PI,Math.PI)}
  return auto;
}
export function loadModel(text,name){
  const vertices=[];
  for(const line of text.split(/\r?\n/)){
    if(!/^v\s/.test(line))continue;
    const xyz=line.trim().split(/\s+/).slice(1,4).map(Number);
    if(xyz.length===3&&xyz.every(Number.isFinite))vertices.push(xyz);
  }
  if(vertices.length<3)throw Error('文件中没有足够的 OBJ 顶点。');
  const avg=[0,1,2].map(i=>vertices.reduce((a,b)=>a+b[i],0)/vertices.length);
  const r=vertices.reduce((a,b)=>Math.max(a,Math.hypot(...b.map((v,i)=>v-avg[i]))),0);
  if(!Number.isFinite(r)||r===0)throw Error('模型大小无效。');
  imported=vertices.filter((_,i)=>i%Math.ceil(vertices.length/14000)===0).map(v=>v.map((n,i)=>(n-avg[i])/r));
  names[5]=name;index=5;zoom=1;build();invalidate();
}
c.onpointerdown=e=>{drag=[e.clientX,e.clientY];c.setPointerCapture(e.pointerId)};
c.onpointermove=e=>{if(drag){control('rotate',(e.clientX-drag[0])*.012,(e.clientY-drag[1])*.012);drag=[e.clientX,e.clientY]}};
c.onlostpointercapture=()=>drag=null;
c.onwheel=e=>{e.preventDefault();control('zoom',Math.exp(-e.deltaY*.001))};
c.ondblclick=()=>control('reset');
c.onkeydown=e=>{
  const v={ArrowUp:[0,-.15],ArrowDown:[0,.15],ArrowLeft:[-.15,0],ArrowRight:[.15,0]}[e.key];
  if(v){e.preventDefault();control('rotate',...v)}
};
build();invalidate();
