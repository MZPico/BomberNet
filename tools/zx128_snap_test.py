#!/usr/bin/env python3
"""The 128K's banked run-ahead snapshot (c/platform/zx/snap_bank.c) on its
own, in tools/zxemu.py: snap_parts is replaced in memory by test tables
whose parts start and end on the buffer's edges (64, 128, 256 bytes into
the stream: SB_BUF 64) and off them, a part of 1 byte, parts of more than
256, the stream's end on an edge and off it; each round fills the parts
with random bytes, saves (bank 4 must hold them end to end from C000h),
scribbles over them, restores (the parts back, the gaps between them not
touched), and checks BANKM, the page at C000h and the stack as found.

  tools/zx128_snap_test.py [build/zx128]
"""
import os, random, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from zxemu import ZX, sym_from_map

d = sys.argv[1] if len(sys.argv) > 1 else 'build/zx128'
mapf = os.path.join(d, 'bomber.map')
S = lambda n: sym_from_map(mapf, n)
z = ZX(bank6=os.path.join(d, 'bank6'))
z.load(os.path.join(d, 'bomber'))
F = S('_flush_screen')
for _ in range(4): z.run_until(F)                      # the title: the game running, interrupts on

TAB, SAVE, REST = S('_snap_parts'), S('_snap_bank_save'), S('_snap_bank_restore')
real = z.read(TAB, 4 * 64)
n_real = next(i for i in range(64) if real[i * 4 + 2:i * 4 + 4] == b'\0\0')
AREA = S('_draw_buf')                                  # the parts: in the variables above C000h (draw_buf,
LOW = 0x9000                                           # map_layer, shadow_vram: 3 KB) and some below it, in code
                                                       # that does not run in the test (the game is held at its flush)

def call(addr):
    """the routine from the flush's breakpoint, back to it"""
    sp = z.sp
    z.sp = (sp - 2) & 0xffff; z.poke(z.sp, F.to_bytes(2, 'little'), page=0)
    z.pc = addr
    z.run_until(F)
    assert z.sp == sp, f'stack {z.sp:04x}, was {sp:04x}'

CASES = [   # part sizes; the starts: their running sums
    [64, 64, 128, 1, 63, 300, 20],                     # starts at 64, 128, 256 (edges), 257, 320, 620
    [128, 128, 256, 64],                               # every start on an edge, the end on one (640)
    [1, 2, 61, 1, 63, 64, 65, 63, 1],                  # edges reached by small parts, 1 past, 1 short
    [127, 1, 128, 3],                                  # 127 + 1: the edge at 128 from inside
    [960, 64, 2, 2, 1],                                # the map's size first
    [700] ,                                            # one part over several buffers
    [64],                                              # one buffer exactly
    [5, 59, 32, 32, 300, 4],                           # from the real layout's kind: small scalars around an edge
]
rng = random.Random(1)
fails = 0
for rnd in range(len(CASES) * 6):
    sizes = CASES[rnd % len(CASES)]
    assert len(sizes) < n_real, 'the test table must fit where the real one is'
    parts, at = [], LOW if rnd % 2 else AREA
    for k, n in enumerate(sizes):
        if at < 0xc000 and at + n + 8 > 0xa800: at = AREA       # (the low ones stay in 9000h-A800h)
        parts.append((at, n)); at += n + rng.choice((0, 1, 3, 7))   # gaps (or none) between the parts
    tab = b''.join(a.to_bytes(2, 'little') + n.to_bytes(2, 'little') for a, n in parts) + bytes(4)
    z.poke(TAB, tab, page=0)
    lo, hi = min(a for a, _ in parts) - 8, max(a + n for a, n in parts) + 8
    data = [bytes(rng.randrange(256) for _ in range(n)) for _, n in parts]
    for (a, n), b in zip(parts, data): z.poke(a, b, page=0)
    bm = z.read(0x5b5c, 1)[0]
    call(SAVE)
    stream = b''.join(data)
    ok = z.read(0xc000, len(stream), page=4) == stream
    ok &= z.read(0x5b5c, 1)[0] == bm
    junk = [bytes(rng.randrange(256) for _ in range(n)) for _, n in parts]
    for (a, n), b in zip(parts, junk): z.poke(a, b, page=0)
    before = bytearray(z.read(lo, hi - lo, page=0))
    for (a, n), b in zip(parts, data): before[a - lo:a - lo + n] = b      # what the restore must leave
    call(REST)
    after = z.read(lo, hi - lo, page=0)
    ok &= after == bytes(before)
    ok &= z.read(0x5b5c, 1)[0] == bm and z.read(0xc000, 64) == z.read(0xc000, 64, page=bm & 7)
    if not ok:
        fails += 1
        bad = [i for i, ((a, n), b) in enumerate(zip(parts, data)) if z.read(a, n, page=0) != b]
        print(f'FAIL round {rnd}: sizes {sizes} at {[hex(a) for a, _ in parts]}: parts not restored {bad}')
z.poke(TAB, real[:4 * (n_real + 1)], page=0)
print(f'{len(CASES) * 6} rounds ({len(CASES)} tables), {fails} failed')
sys.exit(1 if fails else 0)
