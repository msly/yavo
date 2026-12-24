#!/usr/bin/env python3
"""Exercise the built lookup CLI. All test processes run under no_network.
Real tests consult the system hosts database. Synthetic labels are only ever
passed to the separately linked --wrap=getaddrinfo fixture binary.
"""
import argparse
import ipaddress
import json
from pathlib import Path
import socket
import subprocess

p = argparse.ArgumentParser()
p.add_argument('guard', type=Path)
p.add_argument('real', type=Path)
p.add_argument('fixture', type=Path)
args = p.parse_args()

def run(binary, name, port, status, expected, error, unordered=False):
    got = subprocess.run([args.guard.resolve(), binary.resolve(), name, port], capture_output=True, timeout=5)
    lines = got.stdout.decode().splitlines()
    assert got.returncode == status and got.stderr.decode() == error, (name, got)
    if unordered:
        assert len(lines) == len(set(lines)) and set(lines) == set(expected), (name, lines, expected)
    else:
        assert got.stdout == (''.join(line+'\n' for line in expected)).encode(), (name, lines, expected)
    print(json.dumps({'path': 'real-libc' if binary == args.real else 'injected', 'input': [name, port],
                      'exit': got.returncode, 'stdout': got.stdout.decode(), 'stderr': got.stderr.decode(), 'pass': True}))

run(args.real, '127.0.0.1', '65535', 0, ['127.0.0.1 65535'], '')
run(args.real, '0:0:0:0:0:0:0:1', '0', 0, ['::1 0'], '')
run(args.real, '[::1]', '9', 2, [], 'invalid host or port\n')
run(args.real, '127.0.0.1', '65536', 2, [], 'invalid host or port\n')
# Exact host-file membership, not an assumption that localhost returns two IPs.
# Require loopback-only entries, with `files` first; never fall back to an
# unguarded lookup if a machine is not eligible for this particular test.
entries = [l.split('#',1)[0].split() for l in Path('/etc/hosts').read_text().splitlines()]
expected = {ipaddress.ip_address(e[0]) for e in entries if len(e)>1 and 'localhost' in e[1:]}
policies = [l.split('#',1)[0].split() for l in Path('/etc/nsswitch.conf').read_text().splitlines()]
assert expected and all(ip.is_loopback for ip in expected) and any(x[:2]==['hosts:', 'files'] for x in policies), 'local hosts fixture unavailable; do not issue a network query'
run(args.real, 'localhost', '17', 0, [f'{ip} 17' for ip in expected], '', unordered=True)
run(args.fixture, 'order.test', '44', 0, ['::1 44','127.0.0.2 44','127.0.0.1 44'], '')
run(args.fixture, 'full.test', '44', 0, [f'127.0.0.{i} 44' for i in range(1,65)], '')
run(args.fixture, 'missing.test', '44', 3, [], 'no usable address\n')
run(args.fixture, 'scoped.test', '44', 3, [], 'no usable address\n')
run(args.fixture, 'temporary.test', '44', 1, [], f'system resolver error: {socket.EAI_AGAIN}\n')
run(args.fixture, 'over.test', '44', 1, [], f'system resolver error: {socket.EAI_OVERFLOW}\n')
# No backend call is valid here: the test provider aborts on this name.
run(args.fixture, 'unreachable.test', '-1', 2, [], 'invalid host or port\n')
