// Explicit opt-in: add a public CA only to DR1's verified private memory store.
'use strict';
if (Process.mainModule.name.toLowerCase() !== 'drt.exe' || Process.arch !== 'ia32')
  throw new Error('Certificate compatibility requires the verified 32-bit drt.exe.');
if (!globalThis.DR1_REDIRECT_PORT || !Array.isArray(globalThis.DR1_CA_DER))
  throw new Error('Certificate compatibility requires localhost redirect and public CA bytes.');
const addRootRoutine = Process.mainModule.base.add(0x912e60);
const rootSignature = Array.from(new Uint8Array(addRootRoutine.readByteArray(9))).join(',');
if (rootSignature !== '85,139,236,139,69,12,139,85,8')
  throw new Error('Certificate-store routine signature mismatch.');
const caBytes = Memory.alloc(globalThis.DR1_CA_DER.length);
caBytes.writeByteArray(globalThis.DR1_CA_DER);
Interceptor.attach(addRootRoutine, {
  onEnter() {
    // Only the verified startup configuration caller may select a store.
    this.allowed = this.returnAddress.equals(Process.mainModule.base.add(0x8ef902));
    if (this.allowed) this.store = this.context.ecx.add(0x78).readPointer();
  },
  onLeave(ret) {
    if (!this.allowed) return;
    const saved = this.lastError;
    try {
      if (ret.isNull() || this.store.isNull()) throw new Error('Original root insertion failed.');
      const crypt = Process.getModuleByName('crypt32.dll');
      const add = new SystemFunction(crypt.getExportByName('CertAddEncodedCertificateToStore'),
        'int', ['pointer','uint','pointer','uint','uint','pointer'], 'stdcall');
      const result = add(this.store, 0x10001, caBytes, globalThis.DR1_CA_DER.length, 3, ptr(0));
      send({kind:'compat-ca-added',success:result.value !== 0,lastError:result.value ? null : result.lastError});
    } catch(e) { send({kind:'capture-error',error:'Certificate compatibility: '+e}); }
    finally { this.lastError = saved; }
  }
});
send({kind:'compat-ca-hook-ready'});
// Startup can finish before Frida attaches. At the verified issuer-check caller,
// add the CA only when the presented leaf exactly matches our prepared leaf.
let issuerFallbackInstalled=false;
const issuerFallbackObserver=Process.attachModuleObserver({onAdded(crypt){
  if(crypt.name.toLowerCase()!=='crypt32.dll'||issuerFallbackInstalled)return;
  issuerFallbackInstalled=true;
  const add=new SystemFunction(crypt.getExportByName('CertAddEncodedCertificateToStore'),
    'int',['pointer','uint','pointer','uint','uint','pointer'],'stdcall');
  Interceptor.attach(crypt.getExportByName('CertGetIssuerCertificateFromStore'),{
    onEnter(args){
      if(!this.returnAddress.equals(Process.mainModule.base.add(0x91b0b8)))return;
      const saved=this.lastError;
      try{
        if(args[0].isNull()||args[1].isNull()||!Array.isArray(globalThis.DR1_LEAF_DER))return;
        // CERT_CONTEXT layout for the verified 32-bit process: encoding, DER*, size.
        const length=args[1].add(8).readU32();
        if(length!==globalThis.DR1_LEAF_DER.length)return;
        const actual=new Uint8Array(args[1].add(4).readPointer().readByteArray(length));
        if(!actual.every((b,i)=>b===globalThis.DR1_LEAF_DER[i]))return;
        const result=add(args[0],0x10001,caBytes,globalThis.DR1_CA_DER.length,3,ptr(0));
        send({kind:'compat-ca-added',source:'verified-issuer-check',success:result.value!==0,lastError:result.value?null:result.lastError});
      }catch(e){send({kind:'capture-error',error:'Issuer compatibility: '+e});}
      finally{this.lastError=saved;}
    }
  });
}});
