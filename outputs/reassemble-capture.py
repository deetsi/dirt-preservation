"""Reassemble one request's WinHTTP writes; remove explicit HTTP chunk framing."""
import argparse
import json
from pathlib import Path

def dechunk(raw):
    pos=0
    body=bytearray()
    while True:
        end=raw.find(b'\r\n',pos)
        if end<0:raise ValueError('Truncated chunk-size line')
        size=int(raw[pos:end].split(b';')[0],16)
        if size<0:raise ValueError('Negative chunk size')
        pos=end+2
        if size==0:
            # No trailers expected for these requests; reject rather than ignore them.
            if raw[pos:] != b'\r\n':raise ValueError('Unexpected trailer or incomplete terminator')
            return bytes(body)
        if pos+size+2>len(raw) or raw[pos+size:pos+size+2]!=b'\r\n':
            raise ValueError('Truncated or malformed chunk')
        body.extend(raw[pos:pos+size]);pos+=size+2

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('capture',type=Path)
    parser.add_argument('--request',type=int,default=1)
    args=parser.parse_args()
    chunks=[];headers=[]
    for line in (args.capture/'events.jsonl').read_text().splitlines():
        e=json.loads(line);p=e.get('payload',{})
        if p.get('request')!=args.request:continue
        if p.get('headers'):headers.append(p['headers'])
        if p.get('kind') in ('request-body','request-body-chunk') and e.get('binary_file'):
            chunks.append((args.capture/e['binary_file']).read_bytes())
    raw=b''.join(chunks)
    if not raw:raise SystemExit('No request bytes captured')
    body=dechunk(raw) if any('transfer-encoding: chunked' in h.lower() for h in headers) else raw
    out=args.capture/f'request-{args.request}-body.bin'
    out.write_bytes(body)
    print(out,':',len(body),'bytes')
