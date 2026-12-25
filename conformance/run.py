#!/usr/bin/env python3
"""Both judges over the testee's answers, and over false copies of them each judge must refuse:

    python3 -I conformance/run.py WORK CODEC_JUDGE PICO_JUDGE RESULT

WORK holds `batches` and `answers`. RESULT takes the counts of both (the kit's conformance result). Exits 1 when a
judge finds a fault, or passes a false copy."""
import json
import os
import subprocess
import sys
from pathlib import Path

work, result = Path(sys.argv[1]), Path(sys.argv[4])
JUDGES = {'zenoh-codec': [sys.argv[2], 'check'], 'zenoh-pico': [sys.argv[3]]}

# A batch, a wrong answer to it (code of reading, code of writing, what was written), and the judges that can see it:
# zenoh-codec drops an extension it does not know.
BOTH = tuple(JUDGES)
INIT, OPEN = '0109312030ff14', '420aac0203aabbcc'
EXTENDED = '810911203085a70142020102'
FALSE = {
    'a Close with another reason': ('2307', (0, 0, '2308'), BOTH),
    'an InitSyn from another node': (INIT, (0, 0, '0109312030ff15'), BOTH),
    'an InitSyn with another role': (INIT, (0, 0, '0109322030ff14'), BOTH),
    'an OpenSyn with another lease': (OPEN, (0, 0, '420bac0203aabbcc'), BOTH),
    'an OpenSyn with another cookie': (OPEN, (0, 0, '420aac0203aabbcd'), BOTH),
    'an extension with other bytes': (EXTENDED, (0, 0, '810911203085a70142020103'), ('zenoh-pico',)),
    'an extension left out': (EXTENDED, (0, 0, '8109112030850142020102'), ('zenoh-pico',)),
    'a message left out': ('0404230004', (0, 0, '04042300'), BOTH),
    'a good batch refused': (INIT, (1, 1, ''), BOTH),
    'a bad batch accepted': ('08', (0, 0, ''), BOTH),
    'a batch cut short accepted': ('0109312030ff', (0, 0, ''), BOTH),
    'a Frame accepted': ('2500', (0, 0, ''), BOTH),
}


def judged(judge, answers, sections):
    return subprocess.run([*JUDGES[judge], str(work / 'batches'), str(answers), str(sections)], capture_output=True, text=True)


def records(data):
    at, out = 0, []
    while at < len(data):
        n = int.from_bytes(data[at:at + 4], 'little')
        out.append(data[at + 4:at + 4 + n])
        at += 4 + n
    return out


bad = False
sections, sums = {}, {'passed': 0, 'total': 0}
for judge in JUDGES:
    run = judged(judge, work / 'answers', work / f'{judge}.json')
    print(run.stdout + run.stderr, end='')
    bad |= run.returncode != 0
    if not (work / f'{judge}.json').exists():
        sys.exit(f'{judge} gave no counts')
    for name, count in json.loads((work / f'{judge}.json').read_text()).items():
        sections[f'{judge}, {name}'] = count
        for key in sums:
            sums[key] += count.get(key, 0)
        bad |= count.get('passed') != count.get('total')

# The false copies are judged beside the fixed batches only, which come first.
batches, answers = records((work / 'batches').read_bytes())[:200], records((work / 'answers').read_bytes())[:200]
frame = lambda items: b''.join(len(x).to_bytes(4, 'little') + x for x in items)
(work / 'batches').rename(work / 'all-batches')
(work / 'batches').write_bytes(frame(batches))
refused = 0
for judge in JUDGES:
    (work / 'copy').write_bytes(frame(answers))
    if not bad and judged(judge, work / 'copy', work / 'copy.json').returncode != 0:
        sys.exit(f'{judge} refuses the true answers to the first batches')
for name, (batch, (reads, writes, out), judges) in FALSE.items():
    at = batches.index(bytes.fromhex(batch))
    (work / 'copy').write_bytes(frame([*answers[:at], bytes([reads, writes]) + bytes.fromhex(out), *answers[at + 1:]]))
    for judge in judges:
        if judged(judge, work / 'copy', work / 'copy.json').returncode == 1:
            refused += 1
        else:
            print(f'FAULT {judge} does not refuse a false copy: {name}')
            bad = True
print(f'{refused} of {sum(len(j) for _, _, j in FALSE.values())} false copies refused')

result.write_text(json.dumps({
    'suite': "two implementations read what this library reads and writes: zenoh-codec 1.10.2 (Rust) and zenoh-pico 1.10.2 (C)",
    **sums, 'date': os.environ['JUDGE_DATE'], 'port_commit': os.environ.get('PORT_COMMIT', ''), 'sections': sections}, indent=1) + '\n')
print(result.read_text(), end='')
sys.exit(bad)
