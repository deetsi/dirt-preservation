// Read existing event state when the game naturally looks up an event by ID.
(() => {
  'use strict';
  const m=Process.mainModule;
  if(m.name.toLowerCase()!=='drt.exe'||Process.arch!=='ia32') throw new Error('Event observer requires analyzed drt.exe');
  const target=m.base.add(0x61af50-0x400000);
  const signature=[0x55,0x8b,0xec,0x51,0x53,0x57,0x8b,0x7d,0x08];
  const bytes=new Uint8Array(target.readByteArray(signature.length));
  if(!signature.every((v,i)=>bytes[i]===v)) throw new Error('Event lookup signature mismatch');
  const seen=new Set();let errors=0;
  function safe(fn){return function(...args){
    const saved=this.lastError;
    try{fn.apply(this,args);}catch(e){if(errors++<5)send({kind:'event-observer-error',error:String(e)});}
    finally{this.lastError=saved;}
  };}
  function record(snapshot,result){
      const value={...snapshot,present:!result.isNull()};
      if(value.present){
        value.eventId=result.add(4).readS32();
        value.stageIndex=result.add(0x14).readS32();
        value.stageEntered=result.add(0x18).readU8();
        value.totalStages=result.add(0x1c).readS32();
        value.availableStages=result.add(0x20).readS32();
        value.stateRaw=result.add(0x24).readS32();
        value.optionBit1=result.add(0x4538).readU8();
        value.optionBit0=result.add(0x4539).readU8();
        value.competitionType=result.add(0x453c).readS16();
        // Native event vectors populated by 5ffe60. Bound every read; never modify memory.
        value.restrictionVectors={};
        for(const offset of [0x4548,0x455c,0x4570,0x4584,0x4598]){
          const begin=result.add(offset).readPointer(),end=result.add(offset+4).readPointer();
          const bytes=end.sub(begin).toInt32();
          if(bytes<0||bytes>128||bytes%4!==0)throw new Error('Invalid restriction vector length');
          const ids=[];
          for(let i=0;i<bytes;i+=4)ids.push(begin.add(i).readS32());
          value.restrictionVectors['0x'+offset.toString(16)]=ids;
        }
        value.maxBhp=result.add(0x4540).readS32();
      }
      const key=JSON.stringify(value);
      if(seen.size<256&&!seen.has(key)){seen.add(key);send(value);}
  }
  Interceptor.attach(target,{
    onEnter:safe(function(args){
      this.eventSnapshot={kind:'event-state-observation',requestedEventId:args[0].toInt32(),
        callerRva:this.returnAddress.sub(m.base).toString()};
    }),
    onLeave:safe(function(result){
      if(!this.eventSnapshot)return;
      record(this.eventSnapshot,result);
    })
  });
  // Daily slots use manager+0x80 (eight-byte key/pointer entries),
  // independently of the event-ID table at +0xd0. Verified in 0x61ad40.
  for(const [va,sig,source] of [
    [0x61ad40,[0x55,0x8b,0xec,0x83,0xec,0x10,0x53,0x33,0xdb],'catalogue-applied'],
    [0x626680,[0x55,0x8b,0xec,0x8b,0x41,0x74,0x83,0xec,0x10],'active-event-lookup']
  ]){
    const address=m.base.add(va-0x400000);
    const actual=new Uint8Array(address.readByteArray(sig.length));
    if(!sig.every((v,i)=>actual[i]===v))throw new Error('Event slot signature mismatch: '+source);
    Interceptor.attach(address,{
      onEnter:safe(function(){this.manager=this.context.ecx;}),
      onLeave:safe(function(){
        const count=this.manager.add(0x88).readU32();
        if(count>6)throw new Error('Unexpected daily slot count: '+count);
        const entries=this.manager.add(0x80).readPointer();
        for(let i=0;i<count;i++){
          const entry=entries.add(i*8);
          record({kind:'event-state-observation',source,slot:entry.readS32()},entry.add(4).readPointer());
        }
      })
    });
  }
  send({kind:'event-observer-ready',version:3,limit:256});
})();
