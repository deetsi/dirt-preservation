const fs=require('fs'),vm=require('vm'),assert=require('assert/strict');
const stage=fs.readFileSync('outputs/dr1-stage-observer.js','utf8');
const restriction=fs.readFileSync('outputs/dr1-restriction-observer.js','utf8');
const getter=0xcbbb70-0x400000;
const original=[0x55,0x8b,0xec,0x8b,0x55,0x0c,0xb8,2,0,0,0];
function run(snapshot,bad=false){
 let patched=false;const hooks=[],events=[];
 const base={add:rva=>({rva,readByteArray:()=>{
 let bytes=rva===getter?original:rva===0xcbe4a0-0x400000?[0x55,0x8b,0xec,0x51,0x8b,0x45,0x0c,0x56,0x57,0x8b,0xf1]:rva===0xc18720-0x400000?[0x8b,0x81,0xc4,0,0,0,0xc3]:[0x53,0x8b,0xdc,0x83,0xec,8,0x83,0xe4,0xf0];
 if(rva===getter&&(patched||bad))bytes=[0xe9,...bytes.slice(1)];
 return Uint8Array.from(bytes).buffer;
 }})};
 const context=vm.createContext({Uint8Array,Process:{arch:'ia32',mainModule:{name:'drt.exe',base},getModuleByName:()=>({getExportByName:()=>123})},Interceptor:{attach:(p,h)=>{hooks.push(p);if(p.rva===getter)patched=true;}},send:e=>events.push(e)});
 if(snapshot)vm.runInContext('globalThis.DR1_DB_GETTER_ORIGINAL=Array.from(new Uint8Array(Process.mainModule.base.add(0xcbbb70-0x400000).readByteArray(11)));',context);
 vm.runInContext(stage+'\n'+restriction,context);
 return hooks;
}
assert.throws(()=>run(false),/Restriction signature mismatch/);
assert.equal(run(true).filter(p=>p.rva===getter).length,2);
assert.throws(()=>run(true,true),/signature mismatch/);
console.log('Combined observers: original collision reproduced, shared snapshot permits both hooks, invalid original bytes rejected.');
