import subprocess, sys, threading
from pathlib import Path
sys.path.insert(0, 'work/python-libs')
import frida
child_code = '''
import ctypes,sys
w=ctypes.WinDLL('winhttp',use_last_error=True)
P=ctypes.c_void_p; U=ctypes.c_uint32; S=ctypes.c_wchar_p
w.WinHttpOpen.argtypes=[S,U,S,S,U];w.WinHttpOpen.restype=P
w.WinHttpConnect.argtypes=[P,S,ctypes.c_ushort,U];w.WinHttpConnect.restype=P
w.WinHttpOpenRequest.argtypes=[P,S,S,S,S,P,U];w.WinHttpOpenRequest.restype=P
w.WinHttpAddRequestHeaders.argtypes=[P,S,U,U]
w.WinHttpCloseHandle.argtypes=[P]
print('loaded',flush=True)
input()
s=w.WinHttpOpen('DR1 capture smoke test',1,None,None,0)
c=w.WinHttpConnect(s,'prod.egonet.codemasters.com',443,0)
r=w.WinHttpOpenRequest(c,'POST','/capture-smoke',None,None,None,0x800000)
assert s and c and r
assert w.WinHttpAddRequestHeaders(r,'X-EgoNet-Function: SmokeTest\\r\\n',0xffffffff,0x20000000)
w.WinHttpReceiveResponse.argtypes=[P,P]
w.WinHttpReadData.argtypes=[P,P,U,P]
assert not w.WinHttpReceiveResponse(r,None)
receive_error=ctypes.get_last_error()
buf=ctypes.create_string_buffer(8);n=U()
assert not w.WinHttpReadData(r,buf,8,ctypes.byref(n))
read_error=ctypes.get_last_error()
assert receive_error==12019,(receive_error,read_error)
assert read_error==12019,(receive_error,read_error)
assert w.WinHttpCloseHandle(r)
# Invalid-state calls intentionally occur before sending. No network traffic.

print('done',flush=True)
input()
for h in [c,s]:w.WinHttpCloseHandle(h)
'''
p=subprocess.Popen([sys.executable,'-u','-c',child_code],stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True)
session=None
try:
 assert p.stdout.readline().strip()=='loaded'
 session=frida.attach(p.pid)
 ready=threading.Event(); headers=threading.Event(); closed=threading.Event(); events=[]
 def receive(m,d):
  events.append(m)
  k=m.get('payload',{}).get('kind')
  if k=='ready':ready.set()
  if k=='request-headers':headers.set()
  if k=='close-return':closed.set()
 script=session.create_script(Path('outputs/capture-egonet.js').read_text())
 script.on('message',receive);script.load()
 assert ready.wait(5),events
 p.stdin.write('\n');p.stdin.flush()
 assert p.stdout.readline().strip()=='done'
 assert headers.wait(5),events
 assert closed.wait(5),events
 assert not any(e['type']=='error' or e.get('payload',{}).get('kind')=='capture-error' for e in events),events
 for kind in ['receive-return','read-return']:
  matches=[e['payload'] for e in events if e.get('payload',{}).get('kind')==kind]
  assert matches and matches[0]['lastError']==12019,matches
 assert any(e.get('payload',{}).get('kind')=='close-return' for e in events),events
 print('PASS: receive/read failures report 12019, original caller receives 12019, and close is observed.')
finally:
 if session:session.detach()
 p.communicate('\n',timeout=5)
