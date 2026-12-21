"""Exercise DR1's issuer-check API using temporary memory stores only."""
import ctypes as c
import datetime as dt
import json
from pathlib import Path
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID

w=c.WinDLL('crypt32',use_last_error=True)
P=c.c_void_p; U=c.c_uint32
for name,args,result in [
 ('CertOpenStore',[P,U,P,U,P],P),
 ('CertAddEncodedCertificateToStore',[P,U,P,U,U,P],c.c_int),
 ('CertCreateCertificateContext',[U,P,U],P),
 ('CertGetIssuerCertificateFromStore',[P,P,P,c.POINTER(U)],P),
 ('CertFreeCertificateContext',[P],c.c_int),
 ('CertCloseStore',[P,U],c.c_int)]:
 f=getattr(w,name);f.argtypes=args;f.restype=result

def check(label,issuer,leaf,expected):
 store=w.CertOpenStore(P(2),0,None,0,None)
 assert store
 context=None;found=None
 try:
  assert w.CertAddEncodedCertificateToStore(store,0x10001,issuer,len(issuer),3,None)
  context=w.CertCreateCertificateContext(0x10001,leaf,len(leaf));assert context
  flags=U(3)
  found=w.CertGetIssuerCertificateFromStore(store,context,None,c.byref(flags))
  error=c.get_last_error() & 0xffffffff if not found else None
  result=dict(case=label,issuer_found=bool(found),flags=flags.value,error=hex(error) if error else None)
  assert bool(found)==expected,result
  if expected:assert flags.value==0,result
  return result
 finally:
  if found:w.CertFreeCertificateContext(found)
  if context:w.CertFreeCertificateContext(context)
  w.CertCloseStore(store,0)

now=dt.datetime.now(dt.timezone.utc)
key=rsa.generate_private_key(public_exponent=65537,key_size=2048)
name=x509.Name([x509.NameAttribute(NameOID.COMMON_NAME,'DR1 ephemeral test CA')])
ca=(x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
 .serial_number(x509.random_serial_number()).not_valid_before(now-dt.timedelta(days=1))
 .not_valid_after(now+dt.timedelta(days=1)).add_extension(x509.BasicConstraints(ca=True,path_length=0),True)
 .sign(key,hashes.SHA256()))
leafkey=rsa.generate_private_key(public_exponent=65537,key_size=2048)
leaf=(x509.CertificateBuilder().subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME,'localhost')]))
 .issuer_name(name).public_key(leafkey.public_key()).serial_number(x509.random_serial_number())
 .not_valid_before(now-dt.timedelta(days=1)).not_valid_after(now+dt.timedelta(days=1))
 .add_extension(x509.BasicConstraints(ca=False,path_length=None),True).sign(key,hashes.SHA256()))
der=lambda cert:cert.public_bytes(serialization.Encoding.DER)
game=Path(r'C:\Program Files (x86)\Steam\steamapps\common\DiRT Rally\drt.exe').read_bytes()
original=game[0xd84c18:0xd84c18+1003]
results=[check('self-signed certificate, even with itself in store',der(ca),der(ca),False),
 check('new leaf against original game root',original,der(leaf),False),
 check('new leaf against matching development CA',der(ca),der(leaf),True)]
Path('outputs/dr1-issuer-test-results.json').write_text(json.dumps(results,indent=2))
print(json.dumps(results,indent=2))
