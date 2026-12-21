// Observe naturally executed target lookups only. Never invoke game functions.
(() => {
  'use strict';
  const m=Process.mainModule;
  if(m.name.toLowerCase()!=='drt.exe' || Process.arch!=='ia32') throw new Error('Delta observer requires analyzed drt.exe');
  const target=m.base.add(0x570050-0x400000);
  const signature=[0x55,0x8b,0xec,0x81,0xec,0xf0,0,0,0,0x53,0x56,0x57];
  const bytes=new Uint8Array(target.readByteArray(signature.length));
  if(!signature.every((v,i)=>bytes[i]===v)) throw new Error('Delta target getter signature mismatch');
  const seen=new Set();let errors=0;
  function safe(fn) {return function(...args) {
    const saved=this.lastError;
    try {fn.apply(this,args);} catch(e) {if(errors++<5)send({kind:'delta-observer-error',error:String(e)});}
    finally {this.lastError=saved;}
  };}
  Interceptor.attach(target,{
    onEnter:safe(function(args) {
      this.output=args[0];
      this.snapshot={kind:'delta-target-observation',callerRva:this.returnAddress.sub(m.base).toString()};
      // The same timing manager uses +0x34c -> +0xb80 at 0x57c243.
      const manager=this.context.ecx;
      try {this.snapshot.mode=manager.add(0x34c).readPointer().add(0xb80).readS32();}
      catch(e) {this.snapshot.modeReadError=String(e);}
      // Pointer chain is read directly by 0x57005c..0x5700b9.
      try {
        const service=manager.add(0x364).readPointer().add(0x1f04).readPointer().add(0x13a4).readPointer();
        this.snapshot.servicePresent=!service.isNull();
        if(!service.isNull())this.snapshot.serviceState=service.add(0x2c).readS32();
      } catch(e) {this.snapshot.serviceReadError=String(e);}
    }),
    onLeave:safe(function() {
      if(!this.snapshot)return;
      const low=this.output.readU32(),high=this.output.add(4).readU32();
      const value={...this.snapshot,targetLow:low,targetHigh:high,targetIsZero:low===0&&high===0};
      const key=JSON.stringify(value);
      if(seen.size<256&&!seen.has(key)){seen.add(key);send(value);}
    })
  });
  send({kind:'delta-observer-ready',version:1,limit:256,
    note:'Observation only; does not prevent achievements. Missing observations are inconclusive.'});
})();
