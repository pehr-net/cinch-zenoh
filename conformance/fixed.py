#!/usr/bin/env python3
"""The route cases' inputs as the judge's records (conformance/judge/src/main.rs): python3 -I conformance/fixed.py OUT"""
import json
import sys
from pathlib import Path

routes = Path(__file__).resolve().parent / 'routes'
cases = json.loads((routes / 'cases.json').read_text(encoding='utf-8'))['cases']
args = [c['args'][0] for c in cases if c['export'] == 'validate']
batches = [(routes / a['file']).read_bytes() if 'file' in a else bytes.fromhex(a['hex']) for a in args]
Path(sys.argv[1]).write_bytes(b''.join(len(b).to_bytes(4, 'little') + b for b in batches))
