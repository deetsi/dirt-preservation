// Observe existing platform-ID lookups during achievement initialization.
(() => {
  'use strict';
  const m=Process.mainModule;
  if(m.name.toLowerCase()!=='drt.exe'||Process.arch!=='ia32')throw new Error('Achievement mapping requires analyzed drt.exe');
  const p=m.base.add(0x646810-0x400000);
  const sig=[0x55,0x8b,0xec,0x51,0xa1];
  const bytes=new Uint8Array(p.readByteArray(sig.length));
  if(!sig.every((b,i)=>bytes[i]===b))throw new Error('Achievement mapping signature mismatch');
  const seen=new Set();let errors=0;
  function safe(fn){return function(...args){const saved=this.lastError;
    try{fn.apply(this,args);}catch(e){if(errors++<5)send({kind:'achievement-map-error',error:String(e)});}
    finally{this.lastError=saved;}
  };}
  Interceptor.attach(p,{
    onEnter:safe(function(){this.key=this.context.ecx.add(0x1c).readS32();}),
    onLeave:safe(function(result){
      if(![86,133,156].includes(this.key))return;
      const value={kind:'achievement-map-observation',internalKey:this.key,
        platformId:result.toInt32(),callerRva:this.returnAddress.sub(m.base).toString()};
      const key=JSON.stringify(value);
      if(seen.size<32&&!seen.has(key)){seen.add(key);send(value);}
    })
  });
  send({kind:'achievement-map-ready',version:1});
})();
