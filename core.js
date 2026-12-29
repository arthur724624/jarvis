// Software 3D projection keeps the dashboard independent of WebGL and CDNs.
const c=document.querySelector('#core'), g=c.getContext('2d'), tau=Math.PI*2;
// Same 221 paths per ring. Only the phase changes between frames.
const wave=new Float64Array(221*4);
for(let i=0;i<=220;i++){
  const a=tau*i/220;
  wave[i*4]=Math.cos(a);wave[i*4+1]=Math.sin(a);
  wave[i*4+2]=Math.sin(a*4);wave[i*4+3]=Math.cos(a*4);
}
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
  else if(index===0&&document.documentElement.dataset.assistant==='friday'){
    // Interlocking hexagonal latitudes with crossing diagonal supports.
    for(let j=-27;j<=27;j++){
      const y=j/28,r=Math.sqrt(1-y*y),twist=y*.56;
      for(let k=0;k<144;k++){
        const a=tau*Math.floor(k/24)/6+twist,b=a+tau/6,t=(k%24)/24;
        points.push([r*((1-t)*Math.cos(a)+t*Math.cos(b)),y,r*((1-t)*Math.sin(a)+t*Math.sin(b)),k%24===0||j%9===0]);
      }
    }
  }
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
// Tick geometry is static across rotation, role changes and model selection.
const ticks=Array.from({length:3},()=>new Path2D());
for(let i=0;i<180;i++){
  const a=i*tau/180,x=Math.cos(a),y=Math.sin(a);
  const tick=ticks[i%15===0?0:i%5===0?1:2];
  const r=i%15===0?.936:i%5===0?.957:.977;
  tick.moveTo(x*r,y*r);tick.lineTo(x,y);
}
// Full and command views batch the rotating cloud in one draw. Rings, labels
// and picture-in-picture keep using the same final 2D surface.
let cloud,cloudReady=false;
// Draw the first frame with Canvas so driver startup cannot hold up the controls.
function enableCloud(){
  cloudReady=true;
  if(!reduced&&['standard','command'].includes(document.documentElement.dataset.display))invalidate();
}
window.addEventListener('load',()=>setTimeout(()=>{
  if('requestIdleCallback' in window)requestIdleCallback(enableCloud,{timeout:1200});
  else enableCloud();
},1200),{once:true});
function pointCloud(){
  const layer=document.createElement('canvas');
  const gl=layer.getContext('webgl',{alpha:true,antialias:false,depth:false,powerPreference:'low-power'});
  if(!gl)return null;
  layer.addEventListener('webglcontextlost',e=>{e.preventDefault();cloud=null;invalidate()});
  layer.addEventListener('webglcontextrestored',()=>{cloud=undefined;invalidate()});
  const program=gl.createProgram();
  function shader(kind,code){
    const s=gl.createShader(kind);
    gl.shaderSource(s,code);gl.compileShader(s);
    if(!gl.getShaderParameter(s,gl.COMPILE_STATUS))throw Error('shader');
    gl.attachShader(program,s);gl.deleteShader(s);
  }
  shader(gl.VERTEX_SHADER,`
    attribute vec4 pos;
    uniform vec4 rotation,scale;
    uniform vec2 audio;
    varying lowp float intensity;
    void main(){
      vec2 xz=mat2(rotation.x,rotation.y,-rotation.y,rotation.x)*pos.xz;
      vec2 yz=mat2(rotation.z,rotation.w,-rotation.w,rotation.z)*vec2(pos.y,xz.y);
      float depth=clamp(yz.y,-1.0,1.0);
      float wave=1.0+audio.x*0.095*(1.0+cos(pos.y*8.0+audio.y));
      gl_Position=vec4(vec2(xz.x,-yz.x)*scale.xy*wave/(1.06-0.2*depth),0.0,1.0);
      gl_PointSize=scale.z*(1.85+pos.w*1.05)*(1.0+0.38*depth);
      intensity=clamp(0.44+depth*0.44+pos.w*0.22,0.09,1.0);
    }`);
  shader(gl.FRAGMENT_SHADER,`
    precision mediump float;
    varying lowp float intensity;
    uniform vec3 tint;
    void main(){
      float a=intensity*(1.0-smoothstep(0.18,0.5,length(gl_PointCoord-0.5)));
      gl_FragColor=vec4(tint*a,a);
    }`);
  gl.linkProgram(program);
  if(!gl.getProgramParameter(program,gl.LINK_STATUS))return null;
  gl.useProgram(program);
  const attr=gl.getAttribLocation(program,'pos');
  gl.bindBuffer(gl.ARRAY_BUFFER,gl.createBuffer());gl.enableVertexAttribArray(attr);
  gl.vertexAttribPointer(attr,4,gl.FLOAT,false,0,0);
  const uniform=name=>gl.getUniformLocation(program,name);
  const spin=uniform('rotation'),dim=uniform('scale'),mic=uniform('audio'),tint=uniform('tint');
  gl.enable(gl.BLEND);gl.blendFunc(gl.ONE,gl.ONE);
  let current;
  return (size,R,p,scale,busy,friday)=>{
    if(gl.isContextLost())return false;
    if(current!==points){
      const packed=new Float32Array(points.length*4);
      points.forEach(([x,y,z,lit],i)=>{packed.set([x,y,z,lit?1:0],4*i)});
      gl.bufferData(gl.ARRAY_BUFFER,packed,gl.STATIC_DRAW);current=points;
    }
    const side=Math.min(1536,Math.max(2,Math.round(2*R*p)));
    if(layer.width!==side||layer.height!==side){layer.width=layer.height=side;gl.viewport(0,0,side,side)}
    gl.clear(gl.COLOR_BUFFER_BIT);
    gl.uniform4f(spin,Math.cos(angle),Math.sin(angle),Math.cos(pitch),Math.sin(pitch));
    gl.uniform4f(dim,size/R,size/R,scale*side/(2*R),0);
    gl.uniform2f(mic,level,phase*19);
    gl.uniform3fv(tint,busy?[1,.8,.47]:friday?[1,.36,.13]:[.27,.79,1]);
    gl.drawArrays(gl.POINTS,0,points.length);
    g.drawImage(layer,-R,-R,2*R,2*R);
    return true;
  };
}
let constrained=false,batteryMode=false,gpuPressure=false,slow=0,fast=0;
export function powerMode(plugged,pressure=false){
  gpuPressure=pressure;
  if(typeof plugged==='boolean')batteryMode=!plugged;
}
function frame(now){
  raf=0;
  if(document.hidden||document.body.classList.contains('sleep'))return;
  if(document.getElementById('modal')?.open)return;
  // Reading the query right before its change event makes Chrome drop that event. The switch then shows up here only.
  if(reduced!==motion.matches){reduced=!reduced;dirty=true}
  const started=performance.now();
  renderCore(now);
  const cost=performance.now()-started;
  if(cost>11){slow++;fast=0}
  else if(cost<5){slow=0;fast++}
  else{slow=fast=0}
  if(slow>=5)constrained=true;
  if(fast>=120)constrained=false;
  const mode=document.documentElement.dataset.display;
  if(!drag&&(mode==='still'||reduced||(!auto&&!document.body.matches('.busy,.listening,.speaking'))))return;
  const loaded=document.body.matches('.busy,.listening,.speaking')||document.body.dataset.inference==='busy';
  const hz=drag?60:mode==='eco'||gpuPressure||batteryMode||constrained?16:loaded?24:c.clientWidth<120?16:mode==='command'?34:mode==='standard'?58:32;
  const delay=Math.max(0,1000/hz-cost-(hz===16?6:4));
  timer=setTimeout(()=>{timer=0;raf=requestAnimationFrame(frame)},delay);
}
function invalidate(){
  dirty=true;
  clearTimeout(timer);
  if(!raf)raf=requestAnimationFrame(frame);
}
new MutationObserver(()=>{
  if(index===0)build();
  if(!reduced&&document.documentElement.dataset.display!=='still'){
    c.getAnimations().forEach(a=>a.cancel());
    c.animate([{opacity:.36,transform:'scale(.91)'},{opacity:1,transform:'none'}],{duration:720,easing:'ease-out'});
  }
  invalidate();
}).observe(document.documentElement,{attributes:true,attributeFilter:['data-assistant']});
motion.addEventListener('change',()=>{reduced=motion.matches;invalidate()});
document.addEventListener('visibilitychange',invalidate);
new ResizeObserver(invalidate).observe(c);
const changes=new MutationObserver(invalidate);
changes.observe(document.body,{attributes:true,attributeFilter:['class','data-joint','data-progress']});
const modal=document.getElementById('modal');
if(modal)changes.observe(modal,{attributes:true,attributeFilter:['open']});
changes.observe(document.documentElement,{attributes:true,attributeFilter:['data-display','data-assistant']});
// One backing layer per console, replaced in place on resize or theme change.
const backdrop=document.createElement('canvas');
let cached='',split=0;
function paintBackdrop(w,h,R,p,friday){
  const key=[w,h,p,friday].join('/');
  if(key!==cached){
    backdrop.width=c.width;backdrop.height=c.height;
    drawBackdrop(backdrop.getContext('2d'),w,h,R,p,friday);cached=key;
  }
  g.drawImage(backdrop,-w/2,-h*.51,w,h);
}
function drawBackdrop(g,w,h,R,p,friday){
  g.setTransform(p,0,0,p,0,0);g.translate(w/2,h*.51);
  let gradient=g.createRadialGradient(0,0,0,0,0,R*1.33);
  gradient.addColorStop(0,friday?'#cd401556':'#127faf45');gradient.addColorStop(.58,friday?'#b5360a2e':'#1469962a');gradient.addColorStop(1,friday?'#ed420000':'#056f9900');
  g.fillStyle=gradient;g.fillRect(-w/2,-h/2,w,h);
  g.fillStyle=friday?'#f1744e40':'#6bbfde44';
  for(let i=-12;i<=12;i++)for(let j=-10;j<=10;j++){
    if(i*i+j*j<35||i*i+j*j>118)continue;
    g.fillRect(i*R*.124,j*R*.124,1,1);
  }

  g.save();g.scale(R,R);
  ticks.forEach((path,i)=>{
    g.strokeStyle=i===0?(friday?'#ffc583':'#99eaff'):(friday?'#fc765480':'#5cabc27a');
    g.lineWidth=(i===2?1:1.5)/R;g.stroke(path);
  });
  g.restore();
  for(const r of [.91,1.046]){
    g.beginPath();g.arc(0,0,R*r,0,tau);g.strokeStyle=friday?'#ff9f614d':'#5caac545';g.stroke();
  }
}
// Local mesh coordinates are invariant under rotation. Keep both profiles
// in typed arrays, with the same sample order and precision as the live path.
const partners=[];
function partnerMesh(friday){
  const mesh=new Float64Array(23*42*3);
  let offset=0;
  for(let j=-11;j<=11;j++){
    const y=j/12,lat=Math.sqrt(1-y*y);
    for(let k=0;k<42;k++){
      const a=k*tau/42+y*.45;
      const radius=friday?lat*.866/Math.cos((a+tau)% (tau/6)-tau/12):lat;
      mesh[offset++]=Math.cos(a)*radius;
      mesh[offset++]=Math.sin(a)*radius;
      mesh[offset++]=y*.96;
    }
  }
  return mesh;
}
function partner(friday,r,x){
  g.save();g.translate(x,0);
  const cos=Math.cos(-angle),sin=Math.sin(-angle);
  g.fillStyle=friday?'#ff9f59':'#8de9ff';
  const mesh=partners[+friday]??=partnerMesh(friday);
  for(let i=0;i<mesh.length;i+=3){
    const u=mesh[i],v=mesh[i+1],z=u*sin+v*cos;
    g.globalAlpha=.6+z*.36;
    g.fillRect((u*cos-v*sin)*r,(mesh[i+2]-z*.25)*r,1.6,1.6);
  }
  g.globalAlpha=1;arc(r*1.13,0,tau,friday?'#ffac67':'#88deff');g.restore();
}
let lastPose,lastShape;
export function renderCore(now){
  const active=document.body.matches('.busy,.listening,.speaking')||drag;
  if(active)quietSince=now;
  const mode=document.documentElement.dataset.display,still=mode==='still'||reduced;
  // A delayed repaint of a static core must keep the same particle density.
  const idle=still||now-quietSince>1800;
  const eco=mode==='eco'||(!still&&(gpuPressure||constrained||batteryMode||document.body.dataset.inference==='busy'));
  if(document.body.classList.contains('sleep')||(!dirty&&!drag&&(still||now-last<12)))return;
  dirty=false;
  const w=c.clientWidth,h=c.clientHeight;
  const body=document.body;
  // A moving frame never counts as the still one, or a later repaint would make the core jump.
  const pose=still||!drag?[still,w,h,devicePixelRatio,mode,index,zoom,pitch,body.dataset.joint,
    body.dataset.progress,body.classList.contains('busy'),document.documentElement.dataset.assistant].join('/'):'';
  if(still&&!drag&&c.dataset.renderer==='canvas'&&points===lastShape&&lastPose===pose+'/'+angle)return;
  const d=Math.min(160,now-last); last=now;
  if(auto&&!drag&&!still){angle+=d*.00028;phase+=d*.00032}
  if(still)now=0;
  const p=Math.min(eco?1:1.6,devicePixelRatio);
  if(c.width!==Math.round(w*p)||c.height!==Math.round(h*p)){c.width=Math.round(w*p);c.height=Math.round(h*p)}
  g.setTransform(p,0,0,p,0,0);g.clearRect(0,0,w,h);g.translate(w/2,h*.51);
  const R=Math.min(w*.45,h*.455),busy=document.body.classList.contains('busy');
  const friday=document.documentElement.dataset.assistant==='friday';
  if(R<=0){lastPose=null;return}
  lastPose=pose+'/'+angle;lastShape=points;
  paintBackdrop(w,h,R,p,friday);
  const joint=mode==='command'&&document.body.dataset.joint==='on'&&index===0;
  const target=joint?1:0;
  split=still||!auto?target:split+clamp(target-split,-d/650,d/650);
  const mix=split*split*(3-2*split);
  const work=document.body.dataset.progress;
  if(mode==='command'&&work){
    const ratio=Number(work);
    if(Number.isFinite(ratio))arc(R*.96,-Math.PI/2,tau*ratio-Math.PI/2,'#76e7c5',3);
    else arc(R*.96,phase*3,phase*3+.72,friday?'#ffd096':'#b8f6ff',2.5);
  }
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
  if(!still&&level>.012){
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
  const size=R*(1-.49*mix)*(mode==='command'?.712:.61)*zoom*(still?1:busy?.89+.027*Math.sin(now*.008):speaking?1+.04*Math.sin(now*.013):listening?1+level*.06:1+.015*Math.sin(phase*3));
  g.save();
  // Avoid a per-particle clip mask in the default, unzoomed low-power sphere.
  const light=mode==='eco'&&index===0&&zoom<=1&&!mix&&!active;
  if(!light){g.beginPath();g.arc(0,0,R*.866,0,tau);g.clip()}
  if(mix){
    const shift=R*.445*mix*(friday?1:-1);
    g.globalAlpha=mix;
    partner(!friday,R*.326*mix,-shift);
    g.globalAlpha=1;g.translate(shift,0);
  }
  if(!light)g.globalCompositeOperation='lighter';
  const scale=Math.max(.72,R/194);
  g.fillStyle=busy?'#ffcd82':friday?'#ff642d':'#51d3ff';
  const stride=R<=55?19:light&&idle?17:eco&&points.length>4000?(idle?11:7):idle&&points.length>4000?2:1;
  let accelerated=false;
  if(cloudReady&&(mode==='command'||mode==='standard')&&!still&&R>55){
    try{
      if(cloud===undefined)cloud=pointCloud();
      accelerated=cloud?.(size,R,p,scale,busy,friday);
    }catch{cloud=null}
  }
  const backend=accelerated?'webgl':'canvas';
  if(c.dataset.renderer!==backend)c.dataset.renderer=backend;
  if(!accelerated)for(let k=0;k<points.length;k+=stride){
    const [x,y,z,lit]=points[k];
    const x1=x*ca-z*sa,z1=x*sa+z*ca,y1=y*cp-z1*sp,z2=y*sp+z1*cp;
    const response=still||level<.001?1:1+level*.095*(1+Math.cos(y*8+phase*19));
    const perspective=response*size/(1.06-.2*z2),s=scale*(lit?2.15:stride>=5?1.8:1.34)*(.94+z2*.35);
    g.globalAlpha=clamp(.49+.45*z2+(lit?.25:0),.1,1);
    if(light)g.fillRect(Math.round(x1*perspective),Math.round(y1*perspective),2,2);
    else g.fillRect(x1*perspective,y1*perspective,s,s);
  }
  g.globalAlpha=1;
  if(index===0&&friday){
    const y=(phase%1.6-.8)*size;
    g.fillStyle='#ffae6655';g.fillRect(-size,y,size*2,1.5);
    for(let i=0;i<4;i++)arc(R*.81,i*tau/4-phase,i*tau/4-phase+.4,'#ffc985',1.5);
  }else if(index===0){
    for(let j=0;j<6;j+=eco?3:1){
      g.beginPath();
      const offset=phase*2+j*.29,cs=Math.cos(offset),sn=Math.sin(offset);
      for(let k=0;k<wave.length;k+=eco?8:4){
        const r=size*(.91+.074*(wave[k+2]*cs+wave[k+3]*sn));
        g.lineTo(wave[k]*r,wave[k+1]*r);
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
    g.shadowBlur=eco?0:12;g.shadowColor=g.fillStyle=i?'#ffbf73':friday?'#ff512e':'#82edff';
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
