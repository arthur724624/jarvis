// Runs inside an opaque-origin sandbox. Receives downsampled frames only in gesture mode.
(async()=>{
  let point=null;
  const send=(label,op='',x=0,y=0,ready=false)=>parent.postMessage({label,op,x,y,ready,point},'*');
  const cdn='https://cdn.jsdelivr.net/npm/@mediapipe/tasks-vision@0.10.14';
  const distance=(a,b)=>Math.hypot(a.x-b.x,a.y-b.y);
  const analyze=h=>{
    const size=distance(h[0],h[9])||.001;
    const fist=[8,12,16,20].every(i=>distance(h[i],h[0])/size<1.25);
    const pinch=!fist&&distance(h[4],h[8])/size<.4;
    const palm=!pinch&&[8,12,16,20].every(i=>distance(h[i],h[0])/size>1.52);
    return {pinch,fist,palm,x:1-h[8].x,y:h[8].y};
  };
  try{
    const {FilesetResolver,HandLandmarker}=await import(cdn+'/vision_bundle.mjs');
    const vision=await FilesetResolver.forVisionTasks(cdn+'/wasm');
    const detector=await HandLandmarker.createFromOptions(vision,{
      baseOptions:{modelAssetPath:'https://storage.googleapis.com/mediapipe-models/hand_landmarker/hand_landmarker/float16/1/hand_landmarker.task'},
      runningMode:'VIDEO',numHands:2
    });
    let start=0,grab=null,zoom=0;
    window.onmessage=e=>{
      if(e.source!==parent||!(e.data instanceof ImageBitmap))return;
      point=null;
      try{
        const now=performance.now(),result=detector.detectForVideo(e.data,now),hands=result.landmarks.map(analyze);
        if(hands.length===1)point={...hands[0],score:result.handedness?.[0]?.[0]?.score||0};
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
      }catch{send('手势检测失败')}
      finally{e.data.close()}
    };
    send('手势就绪','',0,0,true);
  }catch{send('模型加载失败')}
})();
