const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict'),path=require('node:path');
const hooks=new Map(),messages=[];const base=0x600000;
class P {
 constructor(n,value=0){this.n=n;this.value=value;}
 add(n){return new P(this.n+n,this.n+n===1004?7:4);}
 sub(p){return new P(this.n-p.n);}
 toInt32(){return this.n;}
 isNull(){return this.n===0;}
 readS32(){return this.value;}
 readByteArray(){return Uint8Array.from(this.n===base+0x54ec0?[0x53,0x8b,0xdc,0x83,0xec,8,0x83,0xe4,0xf0]:[0x55,0x8b,0xec,0x8b,0x55,0x0c,0xb8,2,0,0,0]).buffer;}
}
vm.runInNewContext(fs.readFileSync(path.join(__dirname,'../outputs/dr1-restriction-observer.js'),'utf8'),{
 Process:{arch:'ia32',mainModule:{name:'drt.exe',base:new P(base)}},
 Interceptor:{attach(p,h){hooks.set(p.n-base,h);}},send(v){messages.push(v);}
});
const filter=hooks.get(0x54ec0),getter=hooks.get(0x8bbb70);
const scope={threadId:1,lastError:42};filter.onEnter.call(scope,[new P(1000)]);
function read(isClass,value,result=0,threadId=1){
 const ctx={threadId,lastError:42,returnAddress:new P(base+(isClass?0x54fff:0x55151))};
 getter.onEnter.call(ctx,[new P(1,value),new P(isClass?0x117:0x113),new P(99),new P(isClass?6:0x1b)]);
 getter.onLeave.call(ctx,new P(result));assert.equal(ctx.lastError,42);
}
read(true,77);read(false,490);read(false,490);read(false,491,0,2);
assert.equal(messages.filter(v=>v.kind==='restriction-vehicle-class').length,1);
assert.equal(messages[1].restrictionClassId,77);assert.equal(messages[1].vehicleId,490);
read(true,69,1);read(false,492);assert.equal(messages.length,2);
filter.onLeave.call(scope);read(false,493);assert.equal(messages.length,2);assert.equal(scope.lastError,42);
console.log('Restriction observer: pairing, scope/thread isolation, failed lookup, deduplication and lastError passed.');
