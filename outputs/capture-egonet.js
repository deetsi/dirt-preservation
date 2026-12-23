// Observe EgoNet handles. Optional DR1_REDIRECT_PORT changes only connection destination.
'use strict';
const connections = new Map(), requests = new Map(), callbacks = new Set();
let serial = 0, installed = false;
const key = p => p.toString();
const isEgonet = host => ['prod.egonet.codemasters.com','159.153.126.42'].includes(host.toLowerCase());
function wide(p, n) {
  if (p.isNull()) return '';
  return n === undefined || n === 0xffffffff ? p.readUtf16String() : p.readUtf16String(n);
}
function event(kind, r, extra = {}, body = null) {
  send(Object.assign({kind, request: r.id, host:r.host, port:r.port, method:r.method, path:r.path}, extra), body);
}
function bytes(kind, r, p, n) {
  if (n > 16 * 1024 * 1024) { event('capture-error',r,{error:'Body exceeds 16 MiB limit',length:n}); return; }
  event(kind,r,{length:n}, n && !p.isNull() ? p.readByteArray(n) : null);
}
function install(m) {
  if (installed || m.name.toLowerCase() !== 'winhttp.dll') return;
  installed = true;
  const queryOption = new SystemFunction(m.getExportByName('WinHttpQueryOption'),'int',['pointer','uint','pointer','pointer'],Process.arch==='ia32'?'stdcall':'win64');
  const setOption = new SystemFunction(m.getExportByName('WinHttpSetOption'),'int',['pointer','uint','pointer','uint'],Process.arch==='ia32'?'stdcall':'win64');
  function lookup(h) {
    let r=requests.get(key(h));if(r)return r;
    const buf=Memory.alloc(65536),size=Memory.alloc(4);size.writeU32(65536);
    const result=queryOption(h,34,buf,size);
    if(result.value===0)return null;
    const url=buf.readUtf16String();
    const match=/^https?:\/\/(prod\.egonet\.codemasters\.com|159\.153\.126\.42)(?::(\d+))?(\/.*)?$/i.exec(url);
    if(!match)return null;
    r={id:++serial,host:match[1],port:Number(match[2]||(url.startsWith('https:')?443:80)),method:'unknown (existing handle)',path:match[3]||'/'};
    requests.set(key(h),r);event('recovered-handle',r);return r;
  }
  function hook(name, handlers) {
    const safe = {};
    for (const [k,f] of Object.entries(handlers)) safe[k] = function(...args) {
      const originalError=this.lastError;
      try { return f.apply(this,args); } catch(e) { send({kind:'capture-error',api:name,error:String(e)}); }
      finally { this.lastError=originalError; }
    };
    Interceptor.attach(m.getExportByName(name),safe);
  }
  hook('WinHttpConnect',{
    onEnter(a) {
      this.host=wide(a[1]); this.port=a[2].toUInt32();
      send({kind:'connect-attempt',host:this.host,port:this.port});
      if(globalThis.DR1_REDIRECT_PORT && isEgonet(this.host)) {
        this.localHost=Memory.allocUtf16String('127.0.0.1');
        a[1]=this.localHost;a[2]=ptr(globalThis.DR1_REDIRECT_PORT);
        send({kind:'redirect',from:this.host,to:'127.0.0.1',port:globalThis.DR1_REDIRECT_PORT});
      }
    },
    onLeave(ret) { if (!ret.isNull() && isEgonet(this.host)) connections.set(key(ret),{host:this.host,port:this.port}); }
  });
  hook('WinHttpOpenRequest',{
    onEnter(a) { const c=connections.get(key(a[0])); if(c) this.r={...c,id:++serial,method:wide(a[1])||'GET',path:wide(a[2]),flags:a[6].toUInt32()}; },
    onLeave(ret) { if(this.r && !ret.isNull()) {requests.set(key(ret),this.r);event('open',this.r,{flags:this.r.flags});} }
  });
  hook('WinHttpAddRequestHeaders',{
    onEnter(a) { const r=lookup(a[0]);if(r)event('request-headers',r,{headers:wide(a[1],a[2].toUInt32())}); }
  });
  hook('WinHttpSendRequest',{
    onEnter(a) {
      this.r=lookup(a[0]);
      if(this.r){
        if(globalThis.DR1_REDIRECT_PORT && globalThis.DR1_ALLOW_LOCAL_CA) {
          // Only for redirected localhost EgoNet requests; DR1's own crypt32 check
          // still pins our exact leaf cert in dr1-certificate-store.js.
          const secFlags = Memory.alloc(4);
          secFlags.writeU32(0x00001100);
          setOption(a[0], 31, secFlags, 4);
        }
        event('send',this.r,{headers:wide(a[1],a[2].toUInt32()),totalLength:a[5].toUInt32()});
        bytes('request-body',this.r,a[3],a[4].toUInt32());
      }
    },
    onLeave(ret) { if(this.r)event('send-return',this.r,{success:!ret.isNull(),lastError:this.lastError}); }
  });
  hook('WinHttpWriteData',{
    onEnter(a) { this.r=lookup(a[0]);this.length=a[2].toUInt32();if(this.r)bytes('request-body-chunk',this.r,a[1],this.length); },
    onLeave(ret) { if(this.r)event('write-return',this.r,{success:!ret.isNull(),lastError:ret.isNull()?this.lastError:null,length:this.length}); }
  });
  hook('WinHttpReceiveResponse',{
    onEnter(a) { this.r=lookup(a[0]);if(this.r)event('receive-enter',this.r,{thread:Process.getCurrentThreadId()}); },
    onLeave(ret) { if(this.r)event('receive-return',this.r,{success:!ret.isNull(),lastError:ret.isNull()?this.lastError:null}); }
  });
  hook('WinHttpReadData',{
    onEnter(a) { this.r=lookup(a[0]);if(this.r)event('read-enter',this.r,{requested:a[2].toUInt32(),thread:Process.getCurrentThreadId()}); },
    onLeave(ret) { if(this.r)event('read-return',this.r,{success:!ret.isNull(),lastError:ret.isNull()?this.lastError:null}); }
  });
  hook('WinHttpQueryOption',{
    onEnter(a){this.option=a[1].toUInt32();if(this.option===78){this.r=requests.get(key(a[0]));if(this.r)event('certificate-query-enter',this.r);}},
    onLeave(ret){if(this.r)event('certificate-query-return',this.r,{success:!ret.isNull(),lastError:ret.isNull()?this.lastError:null});}
  });
  hook('WinHttpQueryHeaders',{
    onEnter(a) { this.r=lookup(a[0]);this.info=a[1].toUInt32();this.buf=a[3];this.len=a[4]; },
    onLeave(ret) { if(this.r){event('response-header-query',this.r,{infoLevel:this.info,success:!ret.isNull(),lastError:ret.isNull()?this.lastError:null});if(!ret.isNull()&&!this.buf.isNull())bytes('queried-response-header',this.r,this.buf,this.len.readU32());} }
  });
  // The game uses asynchronous WinHTTP. Read the completed bytes at its callback,
  // not immediately after WinHttpReadData returns.
  hook('WinHttpSetStatusCallback',{
    onEnter(a) {
      this.r=lookup(a[0]);
      if(this.r)event('callback-register',this.r,{callback:a[1].toString(),flags:a[2].toUInt32()});
      const cb=a[1];if(cb.isNull()||cb.equals(ptr(-1))||callbacks.has(key(cb)))return;
      callbacks.add(key(cb));
      Interceptor.attach(cb,{onEnter(args){const originalError=this.lastError;try{
        const r=requests.get(key(args[0]));if(!r)return;
        const status=args[2].toUInt32(), length=args[4].toUInt32();
        if(status===0x80000)bytes('response-body-chunk',r,args[3],length);
        else if(status===0x200000){
          if(length>=Process.pointerSize+4&&!args[3].isNull())event('async-error',r,{api:args[3].readPointer().toString(),error:args[3].add(Process.pointerSize).readU32()});
          bytes('request-error',r,args[3],length);
        }
        else event('status',r,{status,length});
      }catch(e){send({kind:'capture-error',error:String(e)});}finally{this.lastError=originalError;}}});
    },
    onLeave(ret){if(this.r)event('callback-register-return',this.r,{success:!ret.equals(ptr(-1)),previous:ret.toString(),lastError:ret.equals(ptr(-1))?this.lastError:null});}
  });
  hook('WinHttpCloseHandle',{
    onEnter(a){this.k=key(a[0]);this.r=requests.get(this.k);if(this.r)event('close-enter',this.r);},
    onLeave(ret){if(this.r)event('close-return',this.r,{success:!ret.isNull(),lastError:ret.isNull()?this.lastError:null});if(!ret.isNull()){requests.delete(this.k);connections.delete(this.k);}}
  });
  hook('WinHttpOpen',{onEnter(a){send({kind:'winhttp-open',accessType:a[1].toUInt32(),flags:a[4].toUInt32()});}});
  send({kind:'ready',pid:Process.id,arch:Process.arch});
}
let certificateHookInstalled=false;
const observer = Process.attachModuleObserver({onAdded(m){
  install(m);
  if(m.name.toLowerCase()==='crypt32.dll'&&!certificateHookInstalled){
    certificateHookInstalled=true;
    Interceptor.attach(m.getExportByName('CertGetIssuerCertificateFromStore'),{
      onEnter(a){const saved=this.lastError;try{this.flags=a[3];this.observe=Process.mainModule.name.toLowerCase()==='drt.exe'&&this.returnAddress.equals(Process.mainModule.base.add(0x91b0b8));if(this.observe)send({kind:'issuer-check-enter',flags:this.flags.readU32()});}finally{this.lastError=saved;}},
      onLeave(ret){const saved=this.lastError;try{if(this.observe)send({kind:'issuer-check-return',success:!ret.isNull(),flags:this.flags.readU32(),lastError:ret.isNull()?saved:null});}finally{this.lastError=saved;}}
    });
  }
}});
// Observe the verified RPC entry point to distinguish a client gate from HTTP failure.
if(Process.mainModule.name.toLowerCase()==='drt.exe' && Process.arch==='ia32') {
  // Passive state snapshots at verified routines; never call game functions or
  // change flags. Emit only changed snapshots, with a session-wide output cap.
  const states=new Map();let stateEvents=0;
  function snapshot(label,p,result) {
    const parent=p.add(8).readPointer();
    const data={kind:'transport-state',routine:label,object:p.toString(),result,
      fields:{},parentFields:{}};
    const words=label==='receive-pump'?[0x40,0x44,0x48,0x5c]:[0x18,0x1c,0x20,0x2c,0x34];
    const flags=label==='receive-pump'?[0x54,0x55,0x56,0x58,0x5a,0x60,0x61]:[0x24,0x25,0x26,0x28,0x30,0x38,0x5a,0x5b];
    for(const offset of words)data.fields['u32_'+offset.toString(16)]=p.add(offset).readU32();
    for(const offset of flags)data.fields['u8_'+offset.toString(16)]=p.add(offset).readU8();
    if(!parent.isNull()){
      data.handle=parent.add(0x14).readPointer().toString();
      data.parentFields={u32_20:parent.add(0x20).readU32(),u8_2f:parent.add(0x2f).readU8(),phase:parent.add(0x34).readU32()};
    }
    const k=label+':'+p,encoded=JSON.stringify(data);
    if(states.get(k)!==encoded&&stateEvents<1024){states.set(k,encoded);stateEvents++;send(data);}
  }
  // The outer pump checks the server certificate between sending and receiving.
  const scheduler=Process.mainModule.base.add(0x918050);
  if(Array.from(new Uint8Array(scheduler.readByteArray(4))).join(',')==='83,86,139,241'){
    function schedulerState(p,stage){
      const request=p.add(0x48).readPointer();if(request.isNull())return;
      const data={kind:'handoff-state',stage,requestObject:request.toString(),phase:request.add(0x34).readU32(),certificateCheck:p.add(0x4d).readU8()};
      const k='handoff:'+stage+':'+p,encoded=JSON.stringify(data);
      if(states.get(k)!==encoded&&stateEvents<1024){states.set(k,encoded);stateEvents++;send(data);}
    }
    Interceptor.attach(scheduler,{
      onEnter(){const saved=this.lastError;this.object=this.context.ecx;try{schedulerState(this.object,'enter');}catch(e){send({kind:'capture-error',error:String(e)});}finally{this.lastError=saved;}},
      onLeave(){const saved=this.lastError;try{schedulerState(this.object,'leave');}catch(e){send({kind:'capture-error',error:String(e)});}finally{this.lastError=saved;}}
    });
    send({kind:'handoff-observer-ready'});
  }else send({kind:'capture-error',error:'Handoff signature mismatch; skipped'});
  for(const [label,offset,signature] of [
    ['send-pump',0x914350,'85,139,236,81,83,86,87'],
    ['write-completion',0x9130d0,'85,139,236,86,139,241'],
    ['receive-pump',0x917bf0,'85,139,236,81,83,86']
  ]) {
    const address=Process.mainModule.base.add(offset);
    if(Array.from(new Uint8Array(address.readByteArray(signature.split(',').length))).join(',')!==signature){send({kind:'capture-error',error:label+' signature mismatch; skipped'});continue;}
    Interceptor.attach(address,{
      onEnter(){this.object=this.context.ecx;},
      onLeave(ret){const originalError=this.lastError;try{snapshot(label,this.object,label==='write-completion'?null:ret.toUInt32());}catch(e){send({kind:'capture-error',error:label+': '+e});}finally{this.lastError=originalError;}}
    });
    send({kind:'transport-observer-ready',routine:label});
  }
  const rpc=Process.mainModule.base.add(0x8e8700);
  const signature=Array.from(new Uint8Array(rpc.readByteArray(5))).join(',');
  if(signature==='85,139,236,83,86') {
    Interceptor.attach(rpc,{
      onEnter(a){try{this.rpcName=a[0].readCString();send({kind:'rpc-start',name:this.rpcName,state:this.context.ecx.add(0x2c).readU32()});}catch(e){send({kind:'capture-error',error:String(e)});}},
      onLeave(ret){send({kind:'rpc-start-return',name:this.rpcName,accepted:!!(ret.toUInt32()&255)});}
    });
    send({kind:'rpc-observer-ready'});
  } else send({kind:'capture-error',error:'RPC signature mismatch; observer skipped'});
}
