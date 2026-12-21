// Opt-in experiment: expose the native third Single Event results option.
// No target/time, service-state, save, or achievement writes.
(() => {
  'use strict';
  const m = Process.mainModule;
  if (m.name.toLowerCase() !== 'drt.exe' || Process.arch !== 'ia32')
    throw new Error('Single Event experiment requires analyzed 32-bit drt.exe');
  const address = m.base.add(0x56dd0);
  const vtable = m.base.add(0xc42ce0);
  const signature = [0x33,0xc0,0x38,0x81,0x00,0x01,0x00,0x00,0x0f,0x95,0xc0,0x83,0xc0,0x02,0xc3];
  const bytes = new Uint8Array(address.readByteArray(signature.length));
  if (!signature.every((b, i) => bytes[i] === b) ||
      !vtable.add(0x68).readPointer().equals(address))
    throw new Error('Single Event results-count signature/vtable mismatch');
  const labels = m.base.add(0xc42780);
  ['lng_se_results_type_ai','lng_personal_best','lng_se_results_type_delta'].forEach((label, i) => {
    if (labels.add(i * 4).readPointer().readUtf8String() !== label)
      throw new Error('Single Event results label mismatch');
  });
  let records = 0, errors = 0;
  function safe(fn) { return function(...args) {
    const saved = this.lastError;
    try { fn.apply(this, args); }
    catch (e) { if (errors++ < 5) send({kind:'single-event-delta-error', error:String(e)}); }
    finally { this.lastError = saved; }
  }; }
  Interceptor.attach(address, {
    onEnter: safe(function() {
      this.matches = false;
      const object = this.context.ecx;
      this.matches = object.readPointer().equals(vtable);
      if (this.matches) this.nativeGate = object.add(0x100).readU8();
    }),
    onLeave: safe(function(result) {
      if (!this.matches) return;
      const original = result.toInt32();
      // Unexpected counts fail closed. Never alter another type's option count.
      if (original !== 2 && original !== 3) return;
      if (original === 2) result.replace(3);
      if (records++ < 32) send({kind:'single-event-delta-menu', originalCount:original,
        effectiveCount:3, nativeGate:this.nativeGate});
    })
  });
  send({kind:'single-event-delta-ready', version:1, experimental:true, limit:32});
})();
