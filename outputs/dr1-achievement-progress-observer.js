// Observe natural progress requests only; this does not invoke or grant awards.
(() => {
  'use strict';
  const m=Process.mainModule;
  if(m.name.toLowerCase()!=='drt.exe'||Process.arch!=='ia32')throw new Error('Achievement progress requires analyzed drt.exe');
  const p=m.base.add(0x653270-0x400000);
  // Stop before the relocated absolute operand.
  const sig=[0x55,0x8b,0xec,0x83,0x3d];
  const bytes=new Uint8Array(p.readByteArray(sig.length));
  if(!sig.every((b,i)=>bytes[i]===b))throw new Error('Achievement progress signature mismatch');
  let count=0,errors=0;
  Interceptor.attach(p,{onEnter:function(args){
    const saved=this.lastError;
    try{
      const key=args[0].toInt32();
      if([86,133,156].includes(key)&&count<64){
        count++;
        send({kind:'achievement-progress-request',internalKey:key,increment:args[1].toInt32(),
          callerRva:this.returnAddress.sub(m.base).toString()});
      }
    }catch(e){if(errors++<5)send({kind:'achievement-progress-error',error:String(e)});}
    finally{this.lastError=saved;}
  }});
  send({kind:'achievement-progress-ready',version:1});
})();
