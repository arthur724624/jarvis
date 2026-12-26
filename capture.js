// AudioWorklet runs even when the visual HUD is throttled in a background tab.
// Average source samples per output period, retaining fractional time across buffers.
class MonoSpeech extends AudioWorkletProcessor {
  constructor(){
    super(); this.phase=0;this.sum=0;this.count=0;this.buf=new Int16Array(640);this.i=0;
  }
  process(inputs){
    const mono=inputs[0]?.[0];
    if(!mono)return true;
    for(const value of mono){
      this.sum+=value;this.count++;this.phase+=16000;
      if(this.phase>=sampleRate){
        this.phase-=sampleRate;
        this.buf[this.i++]=Math.round(32767*Math.max(-1,Math.min(1,this.sum/this.count)));
        this.count=this.sum=0;
        if(this.i===640){
          this.port.postMessage(this.buf,[this.buf.buffer]);
          this.buf=new Int16Array(640);this.i=0;
        }
      }
    }
    return true;
  }
}
registerProcessor('mono-speech',MonoSpeech);
