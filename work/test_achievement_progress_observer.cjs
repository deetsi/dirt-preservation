const fs=require('fs'),vm=require('vm'),assert=require('assert/strict');
const source=fs.readFileSync('outputs/dr1-achievement-progress-observer.js','utf8');
let hook;const events=[];
const env={Uint8Array,Process:{arch:'ia32',mainModule:{name:'drt.exe',base:{add:()=>({readByteArray:()=>Uint8Array.from([0x55,0x8b,0xec,0x83,0x3d]).buffer})}}},Interceptor:{attach:(p,h)=>hook=h},send:e=>events.push(e)};
vm.runInNewContext(source,env);
function run(key,amount){const c={lastError:42,returnAddress:{sub:()=>({toString:()=> '0x26094d'})}};hook.onEnter.call(c,[{toInt32:()=>key},{toInt32:()=>amount}]);assert.equal(c.lastError,42);}
run(1,1);run(156,1);run(133,2);run(86,1);
assert.equal(events.length,4);assert.equal(events[1].internalKey,156);assert.equal(events[2].increment,2);
for(let i=0;i<100;i++)run(156,1);
assert.equal(events.filter(e=>e.kind==='achievement-progress-request').length,64);
env.Process.mainModule.base.add=()=>({readByteArray:()=>new Uint8Array(5).buffer});
assert.throws(()=>vm.runInNewContext(source,env),/signature mismatch/);
console.log('Progress observer mock: filtering, arguments, lastError, record cap and signature rejection passed.');
