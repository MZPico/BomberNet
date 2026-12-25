#!/usr/bin/env python3
"""Run an APPLE2_TEST build (tools/build_apple2.py --test) in AppleWin
(tools/applewin.py, headless) on a recording and print its figures: the hashes
checked every game frame, each frame's work (from the frame's start to its
wait) in cycles, as wall time; the pace (game frames against TV fields).

  tools/apple2_test.py tests/recordings/dm4.bnr [build/apple2/bomber_test.po] [--ntsc] [--png out.png]

The recording goes into auxiliary memory at $0800 (plat_apple2.c reads it
through AUXMOVE), the frames' work comes back from auxiliary $6000. PAL (50 Hz)
by default, the reference machine; --ntsc: 60 Hz. The emulator runs as fast as
it can: the figures are emulated cycles. Exit 1 on a hash mismatch or a stall."""
import os, re, subprocess, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from applewin import AppleWin

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
SDK = os.environ.get('LLVM_MOS', os.path.expanduser('~/src/llvm-mos-dl/llvm-mos'))
args = [a for i, a in enumerate(sys.argv[1:], 1) if not a.startswith('--') and sys.argv[i - 1] != '--png']
rec = open(args[0], 'rb').read()
po = args[1] if len(args) > 1 else os.path.join(ROOT, 'build', 'apple2', 'bomber_test.po')
ntsc = '--ntsc' in sys.argv
png = sys.argv[sys.argv.index('--png') + 1] if '--png' in sys.argv else os.path.join(ROOT, 'build', 'apple2', 'test.png')
nm = subprocess.run([f'{SDK}/bin/llvm-nm', po[:-3] + '.elf'], capture_output=True, text=True).stdout
sym = lambda n: int(re.search(r'^([0-9a-f]+) \w ' + re.escape(n) + '$', nm, re.M).group(1), 16)
T, TICKS = sym('a2_test'), sym('a2_ticks')
# a2_test: go, done, ntsc, rec_len (2), bad (2), late (2), n (2), ticks_start (2), ...
records = (len(rec) - 16) // 6

t0 = time.time()
a = AppleWin(content=po, options={'applewin_video_refresh_rate': '60Hz' if ntsc else '50Hz'},
             workdir=os.path.join(ROOT, 'build', 'apple2', 'applewin' + ('-' + os.environ['TASK'] if 'TASK' in os.environ else '')))   # (side by side: tools/ci/par.py)
a.run(30)                                          # booted, the program waits for go
for i, b in enumerate(rec): a.aux[0x0800 + i] = b
a.ram[T + 3] = len(rec) & 0xff; a.ram[T + 4] = len(rec) >> 8
a.ram[T] = 1
w16 = lambda o: a.ram[T + o] | a.ram[T + o + 1] << 8
start_fields = None
while not a.ram[T + 1]:
    a.run(10)
    if start_fields is None and w16(11): start_fields, start_ticks, start_n = a.cycles(), w16(17), w16(9)
    if a.frames > 30 + records * 6 + 3000:
        a.screenshot(png); sys.exit(f'stalled: {w16(9)} frames timed after {a.frames} fields; picture {png}')
a.screenshot(png)
n, late, bad, rntsc = w16(9), w16(7), w16(5), a.ram[T + 2]
fields = (a.cycles() - start_fields) / (17030 if rntsc else 20280)   # TV fields since the first timed frame
counted = w16(17) - start_ticks                                      # the blanks the program counted meanwhile
work = [a.aux[0x6000 + 2 * i] | a.aux[0x6001 + 2 * i] << 8 for i in range(min(n, 3000))]
FL = w16(15); field_ms = 1000 / 59.94 if rntsc else 20.0     # a2_wait's loops a TV field, and its time
ontime = sorted(w for w in work if w != 0xffff)
ms = lambda c: c / FL * field_ms
q = lambda f: ontime[min(len(ontime) - 1, int(len(ontime) * f))] if ontime else 0
per = 3.6 if rntsc else 3.0
print(f'{os.path.basename(args[0])} ({"NTSC" if rntsc else "PAL"}{"" if rntsc == ntsc else ", NOT AS ASKED"}): {n} game frames, '
      f'hashes {"MISMATCH at offset " + str(bad) if bad else "all equal"}, late {late}')
print(f'  work a frame (frames on time): median {ms(q(.5)):.1f} ms, p90 {ms(q(.9)):.1f}, p99 {ms(q(.99)):.1f}, max {ms(ontime[-1]) if ontime else 0:.1f}')
print(f'  pace: {fields:.0f} TV fields for {n - start_n} frames: {fields / max(n - start_n, 1):.2f} a frame ({per} expected); '
      f'blanks counted {counted} of {fields:.0f}; screenshot {png}; {time.time() - t0:.0f} s')
os._exit(1 if bad else 0)
