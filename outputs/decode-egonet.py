"""Strict, type-preserving inspection of a candidate little-endian EgoNet body.

Based on the format documented by DirtForever. Does not assume DR1 compatibility;
unrecognized framing, truncation, duplicate keys, and trailing bytes are errors.
"""
import argparse
import base64
import json
import struct
from pathlib import Path

FORMATS = {'si08':'b','si16':'h','si32':'i','si64':'q',
           'ui08':'B','ui16':'H','ui32':'I','ui64':'Q',
           'fp32':'f','fp64':'d','tutc':'I'}

def decode(data):
    pos = 0
    def take(n):
        nonlocal pos
        if n < 0 or pos+n > len(data):
            raise ValueError(f'Truncated at byte {pos}: need {n} bytes')
        result = data[pos:pos+n]
        pos += n
        return result
    def count():
        return struct.unpack('<I',take(4))[0]
    def value(depth=0):
        if depth > 64:
            raise ValueError('Nesting exceeds 64')
        offset = pos
        tag = take(4).decode('ascii')
        if tag in FORMATS:
            fmt = '<'+FORMATS[tag]
            result = struct.unpack(fmt,take(struct.calcsize(fmt)))[0]
        elif tag == 'bool':
            raw = take(1)[0]
            if raw not in (0,1):raise ValueError('Noncanonical bool')
            result = bool(raw)
        elif tag in ('blob','dstr'):
            raw = take(count())
            result = raw.decode('utf-8') if tag=='dstr' else {'base64':base64.b64encode(raw).decode()}
        elif tag in ('vdic','vvtr'):
            n = count()
            if n > (len(data)-pos)//4:raise ValueError('Impossible collection count')
            if tag=='vdic':
                result = {}
                for _ in range(n):
                    key = take(take(1)[0]).decode('ascii')
                    if key in result:raise ValueError('Duplicate key: '+key)
                    result[key] = value(depth+1)
            else:result = [value(depth+1) for _ in range(n)]
        else:raise ValueError(f'Unknown tag {tag!r} at byte {offset}')
        return {'type':tag,'offset':offset,'value':result}
    result = value()
    if pos != len(data):raise ValueError(f'{len(data)-pos} trailing bytes at {pos}')
    return result

if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('body',type=Path)
    args = parser.parse_args()
    print(json.dumps(decode(args.body.read_bytes()),indent=2))
