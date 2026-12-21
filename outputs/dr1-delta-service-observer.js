// Read the naturally executed delta request completion; never call game code.
(() => {
  'use strict';
  const m=Process.mainModule;
  if(m.name.toLowerCase()!=='drt.exe'||Process.arch!=='ia32')throw new Error('Delta service observer requires analyzed drt.exe');
  let records=0,errors=0;
  function safe(fn){return function(...args){const saved=this.lastError;
    try{fn.apply(this,args);}catch(e){if(errors++<5)send({kind:'delta-service-error',error:String(e)});}
    finally{this.lastError=saved;}
  };}
  for(const [va,sig,callback] of [
    [0x41c040,[0x55,0x8b,0xec,0x8b,0x51,0x74,0x33,0xc0],'completion'],
    [0x41c080,[0x55,0x8b,0xec,0x83,0xec,0x70],'failure']
  ]){
  const address=m.base.add(va-0x400000);
  const bytes=new Uint8Array(address.readByteArray(sig.length));
  if(!sig.every((b,i)=>bytes[i]===b))throw new Error('Delta callback signature mismatch: '+callback);
  Interceptor.attach(address,{
    onEnter:safe(function(args){this.service=this.context.ecx;this.resultCode=callback==='completion'?args[0].toInt32():null;}),
    onLeave:safe(function(){
      if(records>=64)return;
      const p=this.service;
      const value={kind:'delta-service-observation',callback,resultCode:this.resultCode,
        serviceState:p.add(0x2c).readS32(),responseValid:p.add(0xf0).readS32(),
        cachedTargetLow:p.add(0x88).readU32(),cachedTargetHigh:p.add(0x8c).readU32(),
        trackId:p.add(0xe0).readS32(),vehicleClassId:p.add(0xe4).readS32(),
        weatherId:p.add(0xe8).readS32(),lightingId:p.add(0xec).readS32()};
      records++;send(value);
    })
  });
  }
  send({kind:'delta-service-ready',version:2,limit:64});
})();
