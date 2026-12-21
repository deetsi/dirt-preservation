import subprocess, sys, threading
from pathlib import Path
sys.path.insert(0, 'work/python-libs')
import frida
child_code = '''
import ctypes,sys
w=ctypes.WinDLL('winhttp')
P=ctypes.c_void_p; U=ctypes.c_uint32; S=ctypes.c_wchar_p
w.WinHttpOpen.argtypes=[S,U,S,S,U];w.WinHttpOpen.restype=P
w.WinHttpConnect.argtypes=[P,S,ctypes.c_ushort,U];w.WinHttpConnect.restype=P
w.WinHttpOpenRequest.argtypes=[P,S,S,S,S,P,U];w.WinHttpOpenRequest.restype=P
w.WinHttpAddRequestHeaders.argtypes=[P,S,U,U]
w.WinHttpCloseHandle.argtypes=[P]
s=w.WinHttpOpen('DR1 capture smoke test',1,None,None,0)
c=w.WinHttpConnect(s,'prod.egonet.codemasters.com',443,0)
r=w.WinHttpOpenRequest(c,'POST','/capture-smoke',None,None,None,0x800000)
assert s and c and r
print('loaded',flush=True)
input()
assert w.WinHttpAddRequestHeaders(r,'X-EgoNet-Function: SmokeTest\\r\\n',0xffffffff,0x20000000)
# No SendRequest: this test generates no network traffic.
print('done',flush=True)
input()
for h in [r,c,s]:w.WinHttpCloseHandle(h)
'''
p=subprocess.Popen([sys.executable,'-u','-c',child_code],stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True)
session=None
try:
 assert p.stdout.readline().strip()=='loaded'
 session=frida.attach(p.pid)
 ready=threading.Event(); headers=threading.Event(); events=[]
 def receive(m,d):
  events.append(m)
  k=m.get('payload',{}).get('kind')
  if k=='ready':ready.set()
  if k=='request-headers':headers.set()
 script=session.create_script(Path('outputs/capture-egonet.js').read_text())
 script.on('message',receive);script.load()
 assert ready.wait(5),events
 p.stdin.write('\n');p.stdin.flush()
 assert p.stdout.readline().strip()=='done'
 assert headers.wait(5),events
 assert not any(e['type']=='error' or e.get('payload',{}).get('kind')=='capture-error' for e in events),events
 assert any(e.get('payload',{}).get('kind')=='recovered-handle' for e in events),events
 print('PASS: recovered pre-existing WinHTTP handle and captured header; no network request sent.')
finally:
 if session:session.detach()
 p.communicate('\n',timeout=5)
