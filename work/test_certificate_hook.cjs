const fs=require('fs'),vm=require('vm'),assert=require('assert');
const source=fs.readFileSync('outputs/dr1-certificate-store.js','utf8');
function run({caller=0x8ef902,original=1,signature=true}={}){
 let hook,adds=0;const events=[];
 class P{
  constructor(n){this.n=n;}
  add(n){return new P(this.n+n);}
  equals(p){return this.n===p.n;}
  isNull(){return this.n===0;}
  readPointer(){return new P(123);}
  readByteArray(){return Uint8Array.from(signature?[85,139,236,139,69,12,139,85,8]:[0]).buffer;}
  writeByteArray(){}
 }
 const sandbox={Process:{attachModuleObserver:()=>({}),mainModule:{name:'drt.exe',base:new P(0)},arch:'ia32',getModuleByName:()=>({getExportByName:()=>new P(9)})},
  DR1_REDIRECT_PORT:8443,DR1_CA_DER:[1,2],Memory:{alloc:()=>new P(7)},
  Interceptor:{attach:(p,h)=>{hook=h;}},ptr:n=>new P(n),send:e=>events.push(e),
  SystemFunction:function(){return function(store,encoding,bytes,length,mode,out){assert.equal(store.n,123);assert.equal(encoding,0x10001);assert.equal(length,2);assert.equal(mode,3);adds++;return {value:1};};}};
 vm.runInNewContext(source,sandbox);
 const invocation={returnAddress:new P(caller),context:{ecx:new P(100)},lastError:999};
 hook.onEnter.call(invocation);hook.onLeave.call(invocation,new P(original));
 assert.equal(invocation.lastError,999);
 return {adds,events};
}
assert.equal(run().adds,1);
assert.equal(run({caller:42}).adds,0);
assert.equal(run({original:0}).adds,0);
assert.throws(()=>run({signature:false}),/signature mismatch/);
console.log('PASS: certificate hook caller/signature/original-result guards and last-error preservation. Mocked pointers; live game still pending.');
