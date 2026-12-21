// Pair natural class/vehicle lookups inside the Online Event car filter.
(() => {
  'use strict';
  const m=Process.mainModule;
  if(m.name.toLowerCase()!=='drt.exe'||Process.arch!=='ia32')throw new Error('Restriction observer requires analyzed DR1');
  const scopes=new Map(),seen=new Set();let errors=0;
  const safe=fn=>function(...args){const saved=this.lastError;
    try{fn.apply(this,args);}catch(e){if(errors++<5)send({kind:'restriction-observer-error',error:String(e)});}
    finally{this.lastError=saved;}};
  function check(va,sig){const p=m.base.add(va-0x400000),b=va===0xcbbb70&&globalThis.DR1_DB_GETTER_ORIGINAL
      ?globalThis.DR1_DB_GETTER_ORIGINAL:new Uint8Array(p.readByteArray(sig.length));
    if(!sig.every((v,i)=>b[i]===v))throw new Error('Restriction signature mismatch');return p;}
  const filter=check(0x454ec0,[0x53,0x8b,0xdc,0x83,0xec,8,0x83,0xe4,0xf0]);
  const getter=check(0xcbbb70,[0x55,0x8b,0xec,0x8b,0x55,0x0c,0xb8,2,0,0,0]);
  Interceptor.attach(filter,{
    onEnter:safe(function(args){
      this.previous=scopes.get(this.threadId);
      scopes.delete(this.threadId);
      if(!args[0].isNull())scopes.set(this.threadId,{eventId:args[0].add(4).readS32(),slot:args[0].readS32(),classId:null});
    }),
    onLeave:safe(function(){if(this.previous)scopes.set(this.threadId,this.previous);else scopes.delete(this.threadId);})
  });
  Interceptor.attach(getter,{
    onEnter:safe(function(args){
      this.lookup=null;const scope=scopes.get(this.threadId);if(!scope)return;
      const caller=this.returnAddress.sub(m.base).toInt32();
      const table=args[1].toInt32(),column=args[3].toInt32();
      if((caller===0x54fff&&table===0x117&&column===6)||(caller===0x55151&&table===0x113&&column===0x1b))
        this.lookup={scope,output:args[0],isClass:table===0x117};
    }),
    onLeave:safe(function(result){const r=this.lookup;if(!r)return;
      if(r.isClass)r.scope.classId=null;
      if(result.toInt32()!==0)return;
      const id=r.output.readS32();if(id<0)return;
      if(r.isClass){r.scope.classId=id;return;}
      if(r.scope.classId===null||seen.size>=256)return;
      const value={kind:'restriction-vehicle-class',eventId:r.scope.eventId,slot:r.scope.slot,
        restrictionClassId:r.scope.classId,vehicleId:id};
      const key=JSON.stringify(value);if(!seen.has(key)){seen.add(key);send(value);}
    })
  });
  send({kind:'restriction-observer-ready',version:1,limit:256});
})();
