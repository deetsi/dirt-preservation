const fs=require('fs'),vm=require('vm'),assert=require('assert/strict');
const src=fs.readFileSync('outputs/dr1-delta-observer.js','utf8');
function setup(bad=false){let hook;const events=[];vm.runInNewContext(src,{Uint8Array,Process:{arch:'ia32',mainModule:{name:'drt.exe',base:{add:()=>({readByteArray:()=>Uint8Array.from(bad?[0]:[0x55,0x8b,0xec,0x81,0xec,0xf0,0,0,0,0x53,0x56,0x57]).buffer})}}},Interceptor:{attach:(p,h)=>hook=h},send:e=>events.push(e)});return{hook,events};}
const s=setup();let low=0;
const output={readU32:()=>low,add:()=>({readU32:()=>0})};
const service={isNull:()=>false,add:()=>({readS32:()=>3})};
const mode={add:()=>({readS32:()=>4})};
const inner={add:()=>({readPointer:()=>service})};
const outer={add:()=>({readPointer:()=>inner})};
const manager={add:o=>({readPointer:()=>o===0x34c?mode:outer})};
function run(){const c={lastError:77,context:{ecx:manager},returnAddress:{sub:()=>({toString:()=> '0x17c3df'})}};s.hook.onEnter.call(c,[output]);s.hook.onLeave.call(c);assert.equal(c.lastError,77);}
run();run();low=500;run();
const observations=s.events.filter(e=>e.kind==='delta-target-observation');assert.equal(observations.length,2);assert.equal(observations[0].mode,4);assert.equal(observations[0].serviceState,3);assert.equal(observations[0].targetIsZero,true);assert.equal(observations[1].targetIsZero,false);assert.throws(()=>setup(true),/signature/);
console.log('Delta observer mock checks passed: zero/nonzero, mode, service state, deduplication, last-error and signature guard.');
