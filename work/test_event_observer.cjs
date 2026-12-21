const fs=require('fs'),vm=require('vm'),assert=require('assert/strict');
const src=fs.readFileSync('outputs/dr1-event-observer.js','utf8');
function setup(bad=false){const hooks=[],events=[];const sigs=[[0x55,0x8b,0xec,0x51,0x53,0x57,0x8b,0x7d,8],[0x55,0x8b,0xec,0x83,0xec,0x10,0x53,0x33,0xdb],[0x55,0x8b,0xec,0x8b,0x41,0x74,0x83,0xec,0x10]];let i=0;vm.runInNewContext(src,{Uint8Array,Process:{arch:'ia32',mainModule:{name:'drt.exe',base:{add:()=>{const sig=sigs[i++];return{readByteArray:()=>Uint8Array.from(bad?[0]:sig).buffer};}}}},Interceptor:{attach:(p,h)=>hooks.push(h)},send:e=>events.push(e)});return{hook:hooks[0],hooks,events};}
const s=setup();const fields={4:1,0x14:-1,0x18:1,0x1c:1,0x20:1,0x24:4,0x4538:0,0x4539:0,0x453c:0};
let vectorBytes=4;
function vectorPointer(offset){return {sub:()=>({toInt32:()=>offset===0x4560?vectorBytes:0}),add:()=>({readS32:()=>77})};}
function run(present=true,fail=false){const c={lastError:77,returnAddress:{sub:()=>({toString:()=> '0x66d09'})}};const ptr={isNull:()=>!present,add:o=>({readPointer:()=>vectorPointer(o),readS32:()=>{if(fail)throw Error('unreadable');return fields[o];},readU8:()=>fields[o],readS16:()=>fields[o]})};s.hook.onEnter.call(c,[{toInt32:()=>1}]);s.hook.onLeave.call(c,ptr);assert.equal(c.lastError,77);}
run();run();run(false);fields[0x4539]=1;run();for(let i=0;i<8;i++)run(true,true);
const rows=s.events.filter(e=>e.kind==='event-state-observation');assert.equal(rows.length,3);assert.equal(rows[0].stageIndex,-1);assert.equal(rows[0].stageEntered,1);assert.equal(rows[0].stateRaw,4);assert.equal(rows[1].present,false);assert.equal(rows[2].optionBit0,1);assert.equal(s.events.filter(e=>e.kind==='event-observer-error').length,5);assert.throws(()=>setup(true),/signature/);console.log('Event observer checks passed: present/missing/state change, deduplication, bounded errors, lastError, signature guard.');

const t=setup();const event={isNull:()=>false,add:o=>({readPointer:()=>vectorPointer(o),readS32:()=>fields[o],readU8:()=>fields[o],readS16:()=>fields[o]})};let count=1;const entries={add:()=>({readS32:()=>0,add:()=>({readPointer:()=>event})})};const manager={add:o=>o===0x88?{readU32:()=>count}:{readPointer:()=>entries}};for(const hook of t.hooks.slice(1)){const ctx={lastError:42,context:{ecx:manager}};hook.onEnter.call(ctx);hook.onLeave.call(ctx);assert.equal(ctx.lastError,42);}assert.equal(t.events.filter(e=>e.slot===0&&e.eventId===1).length,2);count=7;const ctx={lastError:9,context:{ecx:manager}};t.hooks[1].onEnter.call(ctx);t.hooks[1].onLeave.call(ctx);assert.equal(ctx.lastError,9);assert(t.events.some(e=>e.kind==='event-observer-error'));console.log('Daily slot hooks passed, including count guard.');

assert.deepEqual(Array.from(rows[0].restrictionVectors['0x455c']),[77]);
assert.deepEqual(Array.from(rows[0].restrictionVectors['0x4548']),[]);
vectorBytes=132;const invalid=setup();const badctx={lastError:55,returnAddress:{sub:()=>({toString:()=> '0x66d09'})}};
invalid.hook.onEnter.call(badctx,[{toInt32:()=>1}]);invalid.hook.onLeave.call(badctx,event);
assert(invalid.events.some(e=>e.kind==='event-observer-error'));assert.equal(badctx.lastError,55);
console.log('Restriction vector observations and bounds passed.');
