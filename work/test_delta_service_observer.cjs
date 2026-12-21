const fs=require('fs'),vm=require('vm'),assert=require('assert/strict');
const src=fs.readFileSync('outputs/dr1-delta-service-observer.js','utf8');
function setup(bad=false){let hook;const hooks=[];const events=[];vm.runInNewContext(src,{Uint8Array,Process:{arch:'ia32',mainModule:{name:'drt.exe',base:{add:r=>({readByteArray:()=>Uint8Array.from(bad?[0]:r===0x1c040?[0x55,0x8b,0xec,0x8b,0x51,0x74,0x33,0xc0]:[0x55,0x8b,0xec,0x83,0xec,0x70]).buffer})}}},Interceptor:{attach:(p,h)=>{hooks.push(h);hook=hooks[0];}},send:e=>events.push(e)});return{hook,hooks,events};}
const s=setup();const fields={0x2c:3,0xf0:0,0x88:500,0x8c:0,0xe0:132,0xe4:1,0xe8:1,0xec:1};
function run(result){const p={add:o=>({readS32:()=>fields[o],readU32:()=>fields[o]})};const c={lastError:77,context:{ecx:p}};s.hook.onEnter.call(c,[{toInt32:()=>result}]);s.hook.onLeave.call(c);assert.equal(c.lastError,77);}
run(5);fields[0xf0]=1;run(0);for(let i=0;i<70;i++)run(0);
const rows=s.events.filter(e=>e.kind==='delta-service-observation');assert.equal(rows.length,64);assert.equal(rows[0].responseValid,0);assert.equal(rows[0].cachedTargetLow,500);assert.equal(rows[1].responseValid,1);assert.equal(rows[0].trackId,132);assert.throws(()=>setup(true),/signature/);console.log('Delta service observer checks passed: validity independent of cached time, IDs, cap, lastError, signature.');

const f=setup();const ctx={lastError:19,context:{ecx:{add:o=>({readS32:()=>o===0xf0?2:0,readU32:()=>0})}}};f.hooks[1].onEnter.call(ctx,[]);f.hooks[1].onLeave.call(ctx);assert.equal(ctx.lastError,19);const row=f.events.find(e=>e.kind==='delta-service-observation');assert.equal(row.callback,'failure');assert.equal(row.resultCode,null);assert.equal(row.responseValid,2);console.log('Failure callback observation passed.');
