const fs = require('fs'), vm = require('vm'), assert = require('assert/strict');
const source = fs.readFileSync('outputs/dr1-stage-observer.js','utf8');
const sig = [0x55,0x8b,0xec,0x51,0x8b,0x45,0x0c,0x56,0x57,0x8b,0xf1];
function setup(bad=false) {
  const hooks=[],events=[];
  const base={add:rva=>({readByteArray:()=>{
    const bytes=rva===0xcbe4a0-0x400000?sig:rva===0xcbbb70-0x400000?[0x55,0x8b,0xec,0x8b,0x55,0x0c,0xb8,2,0,0,0]:rva===0xc18720-0x400000?[0x8b,0x81,0xc4,0,0,0,0xc3]:[0x53,0x8b,0xdc,0x83,0xec,0x08,0x83,0xe4,0xf0];
    return Uint8Array.from(bad?[0,...bytes.slice(1)]:bytes).buffer;
  }})};
  vm.runInNewContext(source, {Uint8Array,Process:{arch:'ia32',mainModule:{name:'drt.exe',base},
    getModuleByName:()=>({getExportByName:()=>123})},Interceptor:{attach:(p,h)=>hooks.push(h)},send:e=>events.push(e)});
  return {hooks,events};
}
const s=setup(), p=n=>({toInt32:()=>n}), str=s=>({readUtf8String:()=>s,readUtf16String:()=>s});
const ctx=()=>({lastError:42,returnAddress:{sub:()=>({toString:()=> '0x27dba'})}});
function lookup(table,status=0,value=17) {
  const c=ctx();s.hooks[0].onEnter.call(c,[{readS32:()=>value},str(table),p(3),str('id')]);
  s.hooks[0].onLeave.call(c,p(status));assert.equal(c.lastError,42);
}
lookup('track_model');lookup('track_model');lookup('track_model',2,99);lookup('accounts');
assert.equal(s.events.filter(e=>e.kind==='stage-db-value').length,1);
assert.equal(s.events.find(e=>e.kind==='stage-db-value').value,17);
const c=ctx();s.hooks[0].onEnter.call(c,[null,{readUtf8String:()=>{throw Error('unreadable')} }]);
assert.equal(c.lastError,42);
const f=ctx();s.hooks[1].onEnter.call(f,[str('C:\\game\\tracks\\locations\\uk\\route.pak')]);
s.hooks[1].onLeave.call(f,p(-1));
assert.equal(s.events.filter(e=>e.kind==='stage-track-file').length,0);
s.hooks[1].onLeave.call(f,p(8));
assert.equal(s.events.filter(e=>e.kind==='stage-track-file').length,1);
assert.throws(()=>setup(true),/signature mismatch/);
for (const [index,input,result] of [[2,0,10],[3,1,20],[2,0,10],[3,99,20],[2,1,-1]]) {
  const c=ctx();s.hooks[index].onEnter.call(c,[p(input)]);
  s.hooks[index].onLeave.call(c,p(result));assert.equal(c.lastError,42);
}
const conditions=s.events.filter(e=>e.kind==='stage-condition-id');
assert.equal(conditions.length,2);
assert.equal(conditions[0].name,'dry');assert.equal(conditions[0].databaseId,10);
assert.equal(conditions[1].name,'day_alt');assert.equal(conditions[1].enumValue,1);
console.log('Stage observer: filtering, success-only reads, deduplication, error preservation and signature guard pass.');
const region=ctx();s.hooks[4].onEnter.call(region,[{readS32:()=>5},p(0x101),p(123),p(0x2d)]);
s.hooks[4].onLeave.call(region,p(2));assert.equal(s.events.filter(e=>e.kind==='stage-region-id').length,0);
s.hooks[4].onLeave.call(region,p(0));assert.equal(s.events.find(e=>e.kind==='stage-region-id').value,5);
const selected=ctx();selected.context={ecx:{add:o=>({readU8:()=>o===0x100?0:1})}};
s.hooks[5].onEnter.call(selected);s.hooks[5].onLeave.call(selected,p(123));
assert.equal(s.events.find(e=>e.kind==='stage-object-conditions').lightingEnum,1);
assert.equal(selected.lastError,42);console.log('Version 3 region and object observations pass.');
const country=ctx();s.hooks[4].onEnter.call(country,[{readS32:()=>8},p(0x101),p(123),p(8)]);
s.hooks[4].onLeave.call(country,p(0));assert.equal(s.events.find(e=>e.kind==='stage-country-id').value,8);
assert.equal(country.lastError,42);console.log('Country and region records remain distinct.');
