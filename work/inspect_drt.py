import hashlib
import json
import struct
from pathlib import Path

path = Path(r'C:\Program Files (x86)\Steam\steamapps\common\DiRT Rally\drt.exe')
data = path.read_bytes()
u16 = lambda off: struct.unpack_from('<H', data, off)[0]
u32 = lambda off: struct.unpack_from('<I', data, off)[0]
pe = u32(0x3c)
assert data[pe:pe+4] == b'PE\0\0'
opt = pe + 24
assert u16(opt) == 0x10b, 'Expected PE32'
base = u32(opt + 28)
sections = []
for i in range(u16(pe + 6)):
    off = opt + u16(pe + 20) + i * 40
    sections.append(dict(name=data[off:off+8].rstrip(b'\0').decode(),
                         rva=u32(off+12), size=u32(off+16), raw=u32(off+20),
                         executable=bool(u32(off+36) & 0x20000000)))
def va(off):
    for s in sections:
        if s['raw'] <= off < s['raw'] + s['size']:
            return base + s['rva'] + off - s['raw']
def occurrences(needle):
    start = 0
    while True:
        pos = data.find(needle, start)
        if pos < 0:
            return
        yield pos
        start = pos + 1
names = ['PrototypeDeltaTiming.GetDeltaTime', 'PrototypeDeltaTiming.SubmitTimingData',
         'TrackId', 'VehicleClassId', 'WeatherId', 'LightingId', 'OverallTime',
         *['Split'+str(i) for i in range(1,11)], 'X-EgoNet-Function',
         'X-EgoNet-Result', 'X-EgoNet-SessionID', 'prod.egonet.codemasters.com',
         'WinHttpOpen', 'WinHttpSendRequest', 'vdic', 'fp32', 'ui32']
findings = {}
for name in names:
    items = []
    for off in occurrences(name.encode() + b'\0'):
        addr = va(off)
        if addr is None:
            continue
        refs = []
        for ref in occurrences(struct.pack('<I', addr)):
            if any(s['executable'] and s['raw'] <= ref < s['raw']+s['size'] for s in sections):
                refs.append({'operand_va':hex(va(ref)), 'file_offset':hex(ref),
                             'context_hex':data[max(0,ref-16):ref+32].hex(' ')})
        items.append({'file_offset':hex(off), 'va':hex(addr), 'candidate_code_refs':refs})
    findings[name] = items
report = dict(path=str(path), sha256=hashlib.sha256(data).hexdigest().upper(),
              size=len(data), image_base=hex(base), sections=sections,
              caveat='Raw absolute-address matches are candidate xrefs, not validated disassembly. String presence does not establish field types or wire compatibility.',
              strings=findings)
Path('outputs/drt-static-inventory.json').write_text(json.dumps(report, indent=2))
print(json.dumps({k:[{'va':x['va'], 'refs':[r['operand_va'] for r in x['candidate_code_refs']]} for x in v] for k,v in findings.items()}, indent=2))
