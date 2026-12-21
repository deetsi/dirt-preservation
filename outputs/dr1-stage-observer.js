// Read-only database observations; loaded only by --observe-stage-ids.
(() => {
  'use strict';
  const m = Process.mainModule;
  if (m.name.toLowerCase() !== 'drt.exe' || Process.arch !== 'ia32')
    throw new Error('Stage observer requires analyzed 32-bit drt.exe');
  const address = m.base.add(0xcbe4a0 - 0x400000);
  const signature = [0x55,0x8b,0xec,0x51,0x8b,0x45,0x0c,0x56,0x57,0x8b,0xf1];
  const actual = new Uint8Array(address.readByteArray(signature.length));
  if (!signature.every((v,i) => actual[i] === v))
    throw new Error('Stage database getter signature mismatch');
  const tables = new Set(['track_model','track_model_conditions','track','country',
    'weather','time_of_day','game_mode']);
  const seen = new Set();
  let errors = 0;
  function safe(fn) {
    return function(...args) {
      const saved = this.lastError;
      try { fn.apply(this,args); }
      catch (e) { if (errors++ < 5) send({kind:'stage-observer-error',error:String(e)}); }
      finally { this.lastError = saved; }
    };
  }
  function emit(value) {
    const key = JSON.stringify(value);
    if (seen.size >= 4096 || seen.has(key)) return;
    seen.add(key); send(value);
  }
  Interceptor.attach(address, {
    onEnter: safe(function(args) {
      this.stageLookup = null;
      const table = args[1].readUtf8String();
      if (!tables.has(table)) return;
      const column = args[3].readUtf8String();
      if (!/^[a-zA-Z0-9_]{1,64}$/.test(column)) return;
      // thiscall: output*, table name, row key, column name. No game calls/writes.
      this.stageLookup = {output:args[0],table,column,rowKey:args[2].toInt32(),
        callerRva:this.returnAddress.sub(m.base).toString()};
    }),
    onLeave: safe(function(result) {
      const v = this.stageLookup;
      if (!v || result.toInt32() !== 0) return;
      emit({kind:'stage-db-value',table:v.table,column:v.column,rowKey:v.rowKey,
        value:v.output.readS32(),callerRva:v.callerRva});
    })
  });
  // Correlate successful numeric lookups with track assets the game opens.
  const kernel = Process.getModuleByName('kernel32.dll');
  Interceptor.attach(kernel.getExportByName('CreateFileW'), {
    onEnter: safe(function(args) {
      this.stagePath = null;
      const name = args[0].readUtf16String();
      if (name && /(?:^|[\\/])tracks[\\/]locations[\\/]/i.test(name))
        this.stagePath = name;
    }),
    onLeave: safe(function(result) {
      if (this.stagePath && result.toInt32() !== -1)
        emit({kind:'stage-track-file',path:this.stagePath});
    })
  });
  // Enum-to-database conversions. These return DB IDs, not UI enum numbers.
  // 0x74f5c0 queries table 0x140 weather_id; 0x74f6f0 queries table 0xfe.
  const conversionSignature = [0x53,0x8b,0xdc,0x83,0xec,0x08,0x83,0xe4,0xf0];
  for (const spec of [
    {va:0x74f5c0,domain:'weather',names:['dry','wet','light_rain','heavy_rain','light_snow','heavy_snow','snowy']},
    {va:0x74f6f0,domain:'lighting',names:['day','day_alt','wet','night','night_alt','snowing']}
  ]) {
    const target = m.base.add(spec.va - 0x400000);
    const code = new Uint8Array(target.readByteArray(conversionSignature.length));
    if (!conversionSignature.every((v,i) => code[i] === v))
      throw new Error('Condition converter signature mismatch: '+spec.domain);
    Interceptor.attach(target, {
      onEnter: safe(function(args) {
        this.conditionEnum = args[0].toInt32();
        this.conditionCaller = this.returnAddress.sub(m.base).toString();
      }),
      onLeave: safe(function(result) {
        const n = this.conditionEnum, id = result.toInt32();
        if (n < 0 || n >= spec.names.length || id <= 0) return;
        emit({kind:'stage-condition-id',domain:spec.domain,name:spec.names[n],
          enumValue:n,databaseId:id,callerRva:this.conditionCaller});
      })
    });
  }
  function checkedHook(va, signature, handlers) {
    const target=m.base.add(va-0x400000);
    const bytes=va===0xcbbb70&&globalThis.DR1_DB_GETTER_ORIGINAL
      ?globalThis.DR1_DB_GETTER_ORIGINAL:new Uint8Array(target.readByteArray(signature.length));
    if (!signature.every((v,i)=>bytes[i]===v)) throw new Error('Stage getter signature mismatch: '+va.toString(16));
    Interceptor.attach(target,handlers);
  }
  checkedHook(0xcbbb70,[0x55,0x8b,0xec,0x8b,0x55,0x0c,0xb8,0x02,0,0,0],{
    onEnter:safe(function(args) {
      this.regionRead=null;
      const column=args[3].toInt32();
      if(args[1].toInt32()===0x101 && (column===0x2d || column===8))
        this.regionRead={output:args[0],rowKey:args[2].toInt32(),column};
    }),
    onLeave:safe(function(result) {
      if(this.regionRead && result.toInt32()===0)
        emit({kind:this.regionRead.column===8?'stage-country-id':'stage-region-id',rowKey:this.regionRead.rowKey,value:this.regionRead.output.readS32()});
    })
  });
  // Existing serializer 0x427d9d calls this getter, then copies +0x100
  // to Weather and +0x104 to Lighting in its stage descriptor.
  checkedHook(0xc18720,[0x8b,0x81,0xc4,0,0,0,0xc3],{
    onEnter:safe(function() {
      const object=this.context.ecx;
      this.selectedState={weatherEnum:object.add(0x100).readU8(),lightingEnum:object.add(0x104).readU8()};
    }),
    onLeave:safe(function(result) {
      if(this.selectedState) emit({kind:'stage-object-conditions',rowKey:result.toInt32(),...this.selectedState});
    })
  });
  send({kind:'stage-observer-ready',version:4,limit:4096});
})();
