// Exercise opt-in hook boundaries without a game process or Frida installation.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');
const source = fs.readFileSync(path.join(__dirname, '../outputs/dr1-single-event-delta.js'), 'utf8');
function fixture({badSignature=false, badLabel=false, badVtable=false, arch='ia32'}={}) {
  const base=0x600000, address=base+0x56dd0, vtable=base+0xc42ce0, object=0x900000;
  const messages=[]; let hook;
  class Pointer {
    constructor(n) { this.n=n; }
    add(n) { return new Pointer(this.n+n); }
    equals(p) { return this.n===p.n; }
    readByteArray() { return Uint8Array.from([badSignature?0:0x33,0xc0,0x38,0x81,0,1,0,0,0x0f,0x95,0xc0,0x83,0xc0,2,0xc3]).buffer; }
    readPointer() {
      if(this.n===vtable+0x68)return new Pointer(address+(badVtable?1:0));
      if(this.n===object)return new Pointer(vtable);
      if(this.n===object+4)return new Pointer(vtable+4);
      return new Pointer(this.n);
    }
    readUtf8String() {
      const i=(this.n-base-0xc42780)/4;
      return badLabel?'wrong':['lng_se_results_type_ai','lng_personal_best','lng_se_results_type_delta'][i];
    }
    readU8() { return 0; }
  }
  vm.runInNewContext(source, {Process:{mainModule:{name:'drt.exe',base:new Pointer(base)},arch},
    Interceptor:{attach(p,h){assert.equal(p.n,address);hook=h;}},send(m){messages.push(m);}});
  function call(count, matching=true) {
    const context={lastError:123,context:{ecx:new Pointer(object+(matching?0:4))}};
    const result={value:count,toInt32(){return this.value;},replace(n){this.value=n;}};
    hook.onEnter.call(context,[]);hook.onLeave.call(context,result);
    assert.equal(context.lastError,123);return result.value;
  }
  return {call,messages};
}
const f=fixture();
assert.equal(f.call(2),3);
assert.equal(f.call(3),3);
assert.equal(f.call(2,false),2);
assert.equal(f.call(7),7);
for(let i=0;i<100;i++)f.call(2);
assert.equal(f.messages.filter(m=>m.kind==='single-event-delta-menu').length,32);
for(const options of [{badSignature:true},{badLabel:true},{badVtable:true},{arch:'x64'}])
  assert.throws(()=>fixture(options));
console.log('Single Event hook: count, type guard, relocation, signature, labels, error-state preservation and log cap passed.');
