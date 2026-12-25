#!/usr/bin/env python3
"""Write the route cases of cinch-zenoh.cinch: conformance/routes/cases.json.

    python3 conformance/route-cases.py

The inputs and their answers are written here by hand from upstream's layouts
(commons/zenoh-protocol/src/transport/ at the commit upstream.json pins). `parts` takes each
accepted input to pieces a second way, in Python, and stops when the two forms of one message do
not say the same. Nothing here asks this library or upstream's. The long inputs are files beside it.
"""
import hashlib
import json
from pathlib import Path

OUT = Path(__file__).resolve().parent / 'routes'

# name, as sent, as `normalize` writes it
GOOD = (('init-syn', '0109312030ff14', '0109312030ff14'), ('init-syn-sizes', '4109001405ff1f', '4109001405ff1f'),
        ('init-default-sizes', '410900140affff', '01090014'), ('init-ack', '210911203003aabbcc', '210911203003aabbcc'),
        ('id-ending-in-zero', '0109312030ff00', '0109212030ff'), ('extensions', '810911203085a70142020102', '810911203085a70142020102'),
        ('open-syn', '420aac0203aabbcc', '420aac0203aabbcc'), ('open-ack-milliseconds', '22e80700', '22e80700'),
        ('padded-integer', '228a800000', '220a00'), ('nine-byte-integer', '02ffffffffffffffffff0000', '02ffffffffffffffffff0000'),
        ('close', '2307', '2307'), ('keep-alive-reserved-flags', '64', '04'), ('several', '0404230004', '0404230004'))

# name, input, code
BAD = (('id-cut-short', '0109312030ff', 1), ('length-past-end', '420a00ffffffffffffffffff00', 1), ('extension-absent', '84', 1), ('unknown', '08', 2),
       ('frame', '2500', 3), ('push', '1d', 3), ('role', '01090314', 4), ('zero-id', '0109100000', 5), ('reserved-body', '8461', 6),
       ('mandatory', '8411', 7), ('long-cookie', '21090014808004', 8), ('empty', '', 9), ('good-then-bad', '0408', 2))

# name, the start of a stream, the bytes its first batch takes
NEED = (('nothing', '', 2), ('half-a-length', '04', 2), ('length', '0401', 258 + 4), ('whole', '02000404ff', 4), ('longest', 'ffff', 65537))

# name, input: a million bytes of the smallest items, which a reader that kept stack for each one could not
# finish on a Rust thread's. `normalize` refuses them, since no batch of Zenoh's is longer than 65535 bytes.
MANY = 1_000_000
LONG = (('many-keep-alives', b'\x04' * MANY), ('many-closes', b'\x23\x07' * (MANY // 2)),
        ('many-reserved-flags', b'\x64' * MANY), ('many-extensions', b'\x84' + b'\x85' * (MANY - 2) + b'\x05'))

# name, input, what `normalize` writes: the longest batch, and one byte more; and the longest input found that
# comes to that batch, each of its integers written in nine bytes for a value that takes one
PADDED = b'\x22' + (b'\x80' * 8 + b'\x00') * 2
FULL = (('full-keep-alives', b'\x04' * 65535, b'\x04' * 65535), ('one-past-full', b'\x04' * 65536, None),
        ('full-from-padded', PADDED * 21845, b'\x22\x00\x00' * 21845))


def parts(data):
    """The messages of a batch as plain values: what a reader must learn from the bytes."""
    at = 0

    def take(n):
        nonlocal at
        if n > len(data) - at:
            raise ValueError('ends early')
        at += n
        return data[at - n:at]

    def number():
        value = 0
        for i in range(9):
            x = take(1)[0]
            if i == 8 or x < 128:
                return value | x << 7 * i
            value |= (x & 127) << 7 * i

    def extensions(more):
        found = []
        while more:
            h = take(1)[0]
            more = h >= 128
            body = (lambda: None, number, lambda: take(number()))[h >> 5 & 3]()
            found.append((h & 127, body))
        return found

    out = []
    while at < len(data):
        h = take(1)[0]
        kind, a, s, z = h & 31, bool(h & 32), bool(h & 64), h >= 128
        if kind == 1:
            version, f = take(2)
            m = ['init', a, version, f & 3, int.from_bytes(take((f >> 4) + 1), 'little')]
            m += [take(1)[0] & 63, int.from_bytes(take(2), 'little')] if s else [10, 65535]
            m += [take(number())] if a else []
        elif kind == 2:
            m = ['open', a, s, number(), number()] + ([] if a else [take(number())])
        elif kind == 3:
            m = ['close', a, take(1)[0]]
        elif kind == 4:
            m = ['keep-alive']
        else:
            raise ValueError(f'message {kind}')
        out.append([*m, extensions(z)])
    return out


def main():
    cases = []

    def add(name, export, data, answer):
        if isinstance(data, bytes):
            (OUT / f'{name}.bin').write_bytes(data)
        arg = {'file': f'{name}.bin'} if isinstance(data, bytes) else {'hex': data}
        cases.append({'name': f'{export}/{name}', 'export': export, 'args': [arg], **answer})

    OUT.mkdir(parents=True, exist_ok=True)
    for name, sent, short in (*GOOD, *(x for x in FULL if x[2])):
        given, want = (x if isinstance(x, bytes) else bytes.fromhex(x) for x in (sent, short))
        if parts(given) != parts(want):
            raise SystemExit(f'{name}: the two forms do not say the same')
        add(name, 'validate', sent, {'accepted': True})
        add(name, 'normalize', sent, {'output_len': len(want), 'output_sha256': hashlib.sha256(want).hexdigest()})
    for name, data, code in BAD:
        for export in ('validate', 'normalize'):
            add(name, export, data, {'error': code})
    for name, sent in LONG:
        parts(sent)
        add(name, 'validate', sent, {'accepted': True})
        add(name, 'normalize', sent, {'error': 8})
    add('one-past-full', 'validate', FULL[1][1], {'accepted': True})
    add('one-past-full', 'normalize', FULL[1][1], {'error': 8})
    add('many-then-cut-short', 'validate', LONG[0][1] + b'\x84', {'error': 1})
    add('many-then-cut-short', 'normalize', LONG[0][1] + b'\x84', {'error': 1})
    add('many-batches', 'stream_batch_len', b'\x01\x00\x04' * (MANY // 3), {'returns': 3})
    for name, data, n in NEED:
        add(name, 'stream_batch_len', data, {'returns': n})
    note = ('DO NOT CHANGE - Autogenerated by conformance/route-cases.py. Edit it instead. Route cases for cinch-zenoh.cinch, run from '
            "Rust and Python alike by the kit's exports step (cinch-ports README, m11). An error is the code the module's header gives.")
    rows = ',\n'.join('  ' + json.dumps(x) for x in cases)
    (OUT / 'cases.json').write_text(f'{{\n "_": {json.dumps(note)},\n "cases": [\n{rows}\n ]\n}}\n', encoding='utf-8')
    print(f'{len(cases)} cases')


if __name__ == '__main__':
    main()
