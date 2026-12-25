#!/usr/bin/env python3
"""zenoh-pico's configured headers and its Linux source list, without cmake: python3 -I configure.py PICO OUT

Fills the `@NAME@`s of PICO's include/zenoh-pico.h.in and config.h.in into OUT/include with the defaults its own
CMakeLists.txt and cmake/ give (`set(NAME VALUE CACHE ...)`), and writes OUT/sources: the files its CMakeLists.txt
compiles for Linux, one a line. A name with no default stops it."""
import re
import sys
from pathlib import Path

pico, out = Path(sys.argv[1]), Path(sys.argv[2])
cmake = '\n'.join(p.read_text(encoding='utf-8') for p in [pico / 'CMakeLists.txt', *sorted((pico / 'cmake').rglob('*.cmake'))])
defaults = {}
for name, value in re.findall(r'\bset\(\s*(\w+)\s+"?([^\s")]+)"?\s+CACHE\b', cmake):
    defaults.setdefault(name, value)
version = re.search(r'\d+\.\d+\.\d+', (pico / 'version.txt').read_text(encoding='utf-8')).group()
defaults |= {'ZENOH_PICO': version, 'ZENOH_PICO_TWEAK': '0',
             **dict(zip(('ZENOH_PICO_MAJOR', 'ZENOH_PICO_MINOR', 'ZENOH_PICO_PATCH'), version.split('.')))}


def value(match):
    if match[1] not in defaults:
        sys.exit(f'configure.py: zenoh-pico gives no default for {match[1]}')
    return defaults[match[1]]


for template in ('zenoh-pico.h.in', 'zenoh-pico/config.h.in'):
    # platform.h picks its Linux header itself when this one is not set.
    text = re.sub(r'^#cmakedefine .*$', '', (pico / 'include' / template).read_text(encoding='utf-8'), flags=re.M)
    to = out / 'include' / template.removesuffix('.in')
    to.parent.mkdir(parents=True, exist_ok=True)
    to.write_text(re.sub(r'@(\w+)@', value, text), encoding='utf-8')

trees = ('api', 'collections', 'net', 'protocol', 'runtime', 'session', 'transport', 'utils', 'system/common')
flat = ('link/config', 'link/multicast', 'link/unicast', 'link/transport/common')
named = ('link/link.c', 'link/endpoint.c', 'link/transport/tcp/address.c', 'link/transport/udp/address.c',
         'link/transport/upper/serial_protocol.c', 'link/transport/upper/tls_stream.c', 'system/unix/system.c',
         'system/unix/network.c', 'link/transport/udp/raweth_unix.c', 'link/transport/tcp/tcp_posix.c',
         'link/transport/udp/udp_posix.c', 'link/transport/serial/tty_posix.c', 'link/transport/udp/udp_multicast_posix.c')
src = pico / 'src'
sources = [p for t in trees for p in sorted((src / t).rglob('*.c'))] + [p for t in flat for p in sorted((src / t).glob('*.c'))]
(out / 'sources').write_text(''.join(f'{p}\n' for p in sources + [src / n for n in named]), encoding='utf-8')
