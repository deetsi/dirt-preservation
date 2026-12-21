const fs=require('fs'),vm=require('vm'),assert=require('assert');
function run(caller=0x91b0b8,match=true){
 let fallback,adds=0;
 class P{
  constructor(n){this.n=n;} add(n){return new P(this.n+n);} equals(p){return this.n===p.n;} isNull(){return !this.n;}
  readU32(){return 3;} readPointer(){return new P(200);}
  readByteArray(){return Uint8Array.from(this.n===0x912e60?[85,139,236,139,69,12,139,85,8]:[3,4,match?5:6]).buffer;}
  writeByteArray(){}
 }
 const crypt={name:'crypt32.dll',getExportByName:n=>new P(n==='CertGetIssuerCertificateFromStore'?9:10)};
 vm.runInNewContext(fs.readFileSync('outputs/dr1-certificate-store.js','utf8'),{
  Process:{mainModule:{name:'drt.exe',base:new P(0)},arch:'ia32',getModuleByName:()=>crypt,attachModuleObserver:o=>{o.onAdded(crypt);return {}; }},
  DR1_REDIRECT_PORT:8443,DR1_CA_DER:[1,2],DR1_LEAF_DER:[3,4,5],Memory:{alloc:()=>new P(7)},ptr:n=>new P(n),send:()=>{},
  Interceptor:{attach:(p,h)=>{if(p.n===9)fallback=h;}},
  SystemFunction:function(){return (store)=>{assert.equal(store.n,123);adds++;return {value:1};};}
 });
 const ctx={returnAddress:new P(caller),lastError:99};
 fallback.onEnter.call(ctx,[new P(123),new P(100)]);
 assert.equal(ctx.lastError,99);return adds;
}
assert.equal(run(),1);assert.equal(run(42),0);assert.equal(run(0x91b0b8,false),0);
console.log('PASS: fallback adds only for verified caller and exact prepared leaf, preserving last error.');
