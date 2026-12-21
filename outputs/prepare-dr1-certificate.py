"""Create a DR1-only leaf signed by the installed DirtForever CA; no trust changes."""
import datetime as dt
import ipaddress
import os
from pathlib import Path
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

def main():
    source = Path(os.environ['APPDATA']) / 'DirtForever/certs'
    target = Path(__file__).resolve().parent / 'dr1-certs'
    paths = [target / n for n in ('server-cert.pem', 'server-key.pem', 'issuer.der', 'issuer.pem')]
    if any(p.exists() for p in paths):
        raise SystemExit('DR1 certificate files already exist; refusing to overwrite. Validate and reuse them.')
    ca = x509.load_pem_x509_certificate((source / 'dr2server-cert.pem').read_bytes())
    key = serialization.load_pem_private_key((source / 'dr2server-key.pem').read_bytes(), password=None)
    public = lambda k: k.public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
    if public(key.public_key()) != public(ca.public_key()):
        raise SystemExit('Installed CA certificate and key do not match.')
    if not ca.extensions.get_extension_for_class(x509.BasicConstraints).value.ca:
        raise SystemExit('Installed certificate is not a CA.')
    now = dt.datetime.now(dt.timezone.utc)
    if not ca.not_valid_before_utc <= now < ca.not_valid_after_utc:
        raise SystemExit('Installed CA is outside its validity period.')
    leaf_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    leaf = (x509.CertificateBuilder()
        .subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, 'prod.egonet.codemasters.com')]))
        .issuer_name(ca.subject).public_key(leaf_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(max(now - dt.timedelta(minutes=5), ca.not_valid_before_utc))
        .not_valid_after(min(now + dt.timedelta(days=365), ca.not_valid_after_utc))
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .add_extension(x509.SubjectAlternativeName([
            x509.DNSName('prod.egonet.codemasters.com'), x509.DNSName('localhost'),
            x509.IPAddress(ipaddress.ip_address('127.0.0.1')),
            x509.IPAddress(ipaddress.ip_address('159.153.126.42'))]), critical=False)
        .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
        .add_extension(x509.KeyUsage(True, False, True, False, False, False, False, False, False), critical=True)
        .add_extension(x509.SubjectKeyIdentifier.from_public_key(leaf_key.public_key()), critical=False)
        .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(ca.public_key()), critical=False)
        .sign(key, hashes.SHA256()))
    target.mkdir(exist_ok=True)
    contents = [leaf.public_bytes(serialization.Encoding.PEM),
        leaf_key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()),
        ca.public_bytes(serialization.Encoding.DER), ca.public_bytes(serialization.Encoding.PEM)]
    for path, content in zip(paths, contents):
        with path.open('xb') as f:
            f.write(content)
    print('Created DR1 certificate in', target)
    print('Issuer SHA256:', ca.fingerprint(hashes.SHA256()).hex())
    print('Existing DirtForever files and Windows trust stores were not modified.')

if __name__ == '__main__':
    main()
