// Runs inside an opaque-origin sandbox. Receives downsampled frames only in gesture mode.
(async()=>{
  let point=null;
  const send=(label,op='',x=0,y=0,ready=false)=>parent.postMessage({label,op,x,y,ready,point},'*');
  const cdn=new URL('./gesture-assets',location.href).href;
  let previous=null,held=false;
  const distance=(a,b)=>Math.hypot(a.x-b.x,a.y-b.y);
  const analyze=h=>{
    const size=distance(h[0],h[9])||.001;
    const fist=[8,12,16,20].every(i=>distance(h[i],h[0])/size<1.25);
    const pinch=!fist&&distance(h[4],h[8])/size<(held?.47:.35);
    const palm=!pinch&&[8,12,16,20].every(i=>distance(h[i],h[0])/size>1.52);
    return {pinch,fist,palm,x:1-h[8].x,y:h[8].y,size};
  };
  try{
    const {FilesetResolver,HandLandmarker}=await import(cdn+'/vision_bundle.mjs');
    const fallback={wasmLoaderPath:cdn+'/wasm/vision_wasm_nosimd_internal.js',
      wasmBinaryPath:cdn+'/wasm/vision_wasm_nosimd_internal.wasm'};
    const vision=location.hash==='#nosimd'?fallback:await FilesetResolver.forVisionTasks(cdn+'/wasm');
    const create=files=>HandLandmarker.createFromOptions(files,{
      baseOptions:{modelAssetPath:cdn+'/hand_landmarker.task'},
      runningMode:'VIDEO',numHands:2,minHandDetectionConfidence:.6,minHandPresenceConfidence:.6,minTrackingConfidence:.6
    });
    let detector;
    try{detector=await create(vision)}
    catch(error){
      if(vision.wasmBinaryPath===fallback.wasmBinaryPath)throw error;
      detector=await create(fallback);
    }
    addEventListener('pagehide',()=>{window.onmessage=null;detector.close()},{once:true});
    let start=0,grab=null,zoom=0;
    window.onmessage=e=>{
      if(e.source!==parent)return;
      if(e.data==='reset'){previous=grab=point=null;held=false;zoom=start=0;return}
      if(!(e.data instanceof ImageBitmap))return;
      point=null;
      try{
        const now=performance.now(),result=detector.detectForVideo(e.data,now),hands=result.landmarks.map(analyze);
        if(hands.some((p,i)=>!(result.handedness?.[i]?.[0]?.score>=.6)||p.size<=.055||p.size>=.65||result.landmarks[i].length!==21)){
          previous=grab=null;held=false;zoom=start=0;send('手势不确定');return;
        }
        if(hands.length===1){
          const p=hands[0],h=result.landmarks[0];
          p.side=result.handedness?.[0]?.[0]?.categoryName;
          const stable=previous&&previous.side===p.side&&distance(previous,p)<.28&&Math.abs(previous.size-p.size)<.1;
          const valid=p.size>.055&&p.size<.65&&h.length===21&&h.every(k=>k.x>=0&&k.x<=1&&k.y>=0&&k.y<=1);
          if(valid&&stable){
            point={...p,x:p.x*.65+previous.x*.35,y:p.y*.65+previous.y*.35,
              tracked:true};
          }
          previous=valid?p:null;held=!!point?.pinch;
        }else{previous=null;held=false}
        const fingers=hands.filter(h=>h.pinch);
        if(fingers.length!==1)grab=null;
        if(fingers.length!==2)zoom=0;
        if(!hands.some(h=>h.fist))start=0;
        if(fingers.length===2){
          const dist=distance(...fingers)||.01;
          send('双手缩放','zoom',Math.max(.8,Math.min(1.25,dist/(zoom||dist))));zoom=dist;
        }else if(fingers.length){
          const p=fingers[0],prev=grab||p;
          send('捏合旋转','rotate',(p.x-prev.x)*6,(p.y-prev.y)*6);grab=p;
        }else if(hands.some(h=>h.fist)){
          start=start||now;
          if(now-start>850){send('换模型','next');start=Infinity}
          else send('握拳');
        }else send(hands.length?'已检测到手':'手势就绪');
      }catch{previous=grab=null;held=false;zoom=start=0;send('手势检测失败')}
      finally{e.data.close()}
    };
    send('手势就绪','',0,0,true);
  }catch{send('模型加载失败')}
})();
