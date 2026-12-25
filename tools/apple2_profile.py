#!/usr/bin/env python3
"""Where an APPLE2_TEST build's time goes (docs/port-apple2.md): the recording
replayed in AppleWin (tools/applewin.py) and the 6502's program counter
sampled every STEP cycles (default 97, a prime: no beat with the frame), mapped
to the functions of the build's symbols, while the game frames are timed.

  tools/apple2_profile.py tests/recordings/dm4.bnr [build/apple2/bomber_test.po] [--ntsc] [--frames n]

Prints each function's share of the cycles and its cycles a game frame (the
frame's wait, a2_wait, included: the idle time). --missed: the vertical blanks
the program did not count (a2_ticks unchanged from a blank's first line to its
last), with the functions the CPU was in during them: the stretches without a poll."""
import bisect, collections, os, re, subprocess, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from applewin import AppleWin

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
SDK = os.environ.get('LLVM_MOS', os.path.expanduser('~/src/llvm-mos-dl/llvm-mos'))
args = [a for i, a in enumerate(sys.argv[1:], 1) if not a.startswith('--') and sys.argv[i - 1] != '--frames']
rec = open(args[0], 'rb').read()
po = args[1] if len(args) > 1 else os.path.join(ROOT, 'build', 'apple2', 'bomber_test.po')
frames = int(sys.argv[sys.argv.index('--frames') + 1]) if '--frames' in sys.argv else 300
STEP = int(os.environ.get('STEP', '97'))
nm = subprocess.run([f'{SDK}/bin/llvm-nm', '-n', po[:-3] + '.elf'], capture_output=True, text=True).stdout
syms = [(int(p[0], 16), p[2]) for p in (l.split() for l in nm.splitlines()) if len(p) == 3 and p[1] in 'tTW']
addrs = [x for x, _ in syms]
T = next(x for x, n in ((int(p[0], 16), p[2]) for p in (l.split() for l in nm.splitlines()) if len(p) == 3) if n == 'a2_test')
a = AppleWin(content=po, options={'applewin_video_refresh_rate': '60Hz' if '--ntsc' in sys.argv else '50Hz'},
             workdir=os.path.join(ROOT, 'build', 'apple2', 'applewin'))
a.run(30)
for i, b in enumerate(rec): a.aux[0x0800 + i] = b
a.ram[T + 3] = len(rec) & 0xff; a.ram[T + 4] = len(rec) >> 8
a.ram[T] = 1
w16 = lambda o: a.ram[T + o] | a.ram[T + o + 1] << 8
while w16(9) < 20: a.run(5)
acc = collections.Counter(); n0 = w16(9); total = 0
missed_at = collections.Counter(); nmiss = nblank = 0
import ctypes as C
vblbar = getattr(a.lib, '_Z14NTSC_GetVblBarv'); vblbar.restype = C.c_bool   # the flag $C019 shows: not in the blank
TK = next(x for x, n in ((int(p[0], 16), p[2]) for p in (l.split() for l in nm.splitlines()) if len(p) == 3) if n == 'a2_ticks')
in_blank = False; blank_pcs = []; tk0 = None
steps = 0
while w16(9) < n0 + frames and not a.ram[T + 1]:
    total += a.step(STEP); steps += 1
    if steps % 200 == 0: a.sync()
    pc = a.pc(); i = bisect.bisect_right(addrs, pc) - 1
    name = syms[i][1] if i >= 0 and pc < 0xc000 else (f'${pc:04X}' if pc >= 0xc000 else '?')
    acc[name] += 1
    if '--missed' in sys.argv:
        b = not vblbar()
        if b and not in_blank: blank_pcs = []
        if b: blank_pcs.append(name)
        if in_blank and not b:                    # (the count changes only in a blank: compared at their ends)
            a.sync(); nblank += 1
            if tk0 is not None and a.ram[TK] == tk0:
                nmiss += 1
                for nme in set(blank_pcs): missed_at[nme] += 1
            tk0 = a.ram[TK]
        in_blank = b
n = w16(9) - n0
samples = sum(acc.values())
print(f'{os.path.basename(args[0])}: {n} game frames, {total} cycles, {total / max(n, 1):.0f} a frame, {samples} samples')
for name, c in acc.most_common(int(os.environ.get('TOP', '30'))):
    print(f'  {name:28} {100 * c / samples:5.1f} %  {c / samples * total / max(n, 1):7.0f} cycles a frame')
if '--missed' in sys.argv:
    print(f'blanks {nblank}, not counted {nmiss}; the functions run during them:')
    for name, c in missed_at.most_common(15): print(f'  {name:28} {c}')
os._exit(0)
