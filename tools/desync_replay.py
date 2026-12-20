#!/usr/bin/env python3
"""A desync replayed offline: which machine's hash is the right one.

The relays write a desync's replay record: relay/relay.py prints a line
`room ABCD: DESYNC replay {...}`, the production relay keeps it in the
desync report's "replay" (net_desyncs.slots). This tool takes that JSON (a
file, the whole line, or stdin), runs the match as every machine should
have run it (c/platform/host/desync_replay.c: the seed, the SETUP, each
frame's inputs as the relay passed them on, gone markers included) and
prints, per hashed frame, the right hash and every machine's.

  tools/desync_replay.py [record.json | -]

A record only reaches the relay's first frames (REPLAY_FRAMES): a desync
past them cannot be replayed."""
import json, os, re, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
C = os.path.join(HERE, '..', 'c')
EXE = os.path.join(C, 'build', 'desync_replay')
SRC = ['platform/host/desync_replay.c', 'platform/mz/tables.c', 'core/video.c', 'core/data.c', 'core/game.c',
       'core/map.c', 'core/enemy.c', 'core/bomb.c', 'core/player.c', 'core/input.c', 'core/netplay.c']
NET_SLOTS, NET_BYTES = 4, 4


def build():
    srcs = [os.path.join(C, s) for s in SRC]
    deps = srcs + [os.path.join(C, 'core', f) for f in os.listdir(os.path.join(C, 'core'))]
    if os.path.exists(EXE) and all(os.path.getmtime(EXE) >= os.path.getmtime(d) for d in deps):
        return
    os.makedirs(os.path.dirname(EXE), exist_ok=True)
    subprocess.run(['cc', '-O1', '-DHOST', '-I' + os.path.join(C, 'core'), '-I' + os.path.join(C, 'common'),
                    '-I' + os.path.join(C, 'platform', 'host'), '-I' + os.path.join(C, 'platform', 'mz'),
                    *srcs, '-o', EXE], check=True)


def load(arg):
    text = sys.stdin.read() if arg == '-' else open(arg).read()
    i = text.find('{')
    if i < 0:
        sys.exit('no JSON record')
    rec = json.loads(text[i:text.rindex('}') + 1])
    return rec.get('replay', rec)                 # (a production report holds the record in "replay")


def program_input(rec):
    setup = bytes.fromhex(rec['setup'])
    if len(setup) < 8 or setup[0] != 2:
        sys.exit(f'not a SETUP: {rec["setup"]}')
    w = 2 * rec.get('bytes', NET_BYTES)
    slots = rec['slots']
    lines = [f'{rec["seed"]} {setup[1]} {setup[2]} {setup[3]} {setup[4]} {setup[5]} {setup[6]} {setup[7]}']
    for f, row in enumerate(rec['inputs']):
        v = bytearray(NET_SLOTS * NET_BYTES)
        for k, s in enumerate(slots):
            part = row[k * w:(k + 1) * w]
            if '-' in part:                       # a slot's input the relay never passed on: the match stops here
                return lines, f
            v[s * NET_BYTES:s * NET_BYTES + w // 2] = bytes.fromhex(part)
        lines.append(v.hex())
    return lines, len(rec['inputs'])


def main(argv):
    rec = load(argv[1] if len(argv) > 1 else '-')
    build()
    lines, n = program_input(rec)
    out = subprocess.run([EXE], input='\n'.join(lines) + '\n', capture_output=True, text=True, check=True).stdout
    right = {int(m.group(1)): int(m.group(2)) for m in re.finditer(r'^hash (\d+) (\d+)$', out, re.M)}
    print(f'seed {rec["seed"]:04x}, setup {rec["setup"]}, {n} frames of inputs'
          + (' (the record stops before the desync)' if rec.get('truncated') else ''))
    for g in rec.get('gone', []):
        print(f'slot {g[0]} gone from frame {g[1]} ({g[2]})')
    for f, hs in sorted(((int(f), hs) for f, hs in rec.get('hashes', {}).items())):
        r = right.get(f)
        cells = ', '.join(f'slot {s} {h:04x}{"" if r is None or h == r else " WRONG"}' for s, h in sorted((int(s), h) for s, h in hs.items()))
        print(f'frame {f}: right {"----" if r is None else f"{r:04x}"} | {cells}')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
