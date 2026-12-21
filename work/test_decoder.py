import importlib.util
import struct
spec=importlib.util.spec_from_file_location('decoder','outputs/decode-egonet.py')
module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
# Hand-constructed boundary values, no encoder under test.
payload=b'vdic'+struct.pack('<I',2)+b'\x07TrackIdsi32'+struct.pack('<i',-2147483648)+b'\x0bOverallTimesi64'+struct.pack('<q',4294967297)
decoded=module.decode(payload)['value']
assert decoded['TrackId']['value']==-2147483648
assert decoded['OverallTime']['type']=='si64'
assert decoded['OverallTime']['value']==4294967297
for bad in [payload[:-1],payload+b'\0',b'vdic\xff\xff\xff\xff']:
 try:module.decode(bad)
 except ValueError:pass
 else:raise AssertionError('Malformed input accepted')
print('PASS: signed boundaries, 64-bit preservation, truncation, trailing bytes, bad count')
