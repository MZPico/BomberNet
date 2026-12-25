#!/usr/bin/env python3
"""Candidate looks of the Apple II port (docs/port-apple2.md): one game screen (screen_dm.bin, the
core's 1000 cell codes from the host simulator, 4-player deathmatch) drawn from the Amiga's glyph and
colour tables in hi-res and double hi-res, shown by AppleWin (tools/applewin.py), saved as PNGs.

  tools/apple2/looks.py [out_dir]     (default build/apple2/looks)

a_colour: hi-res, every cell in its colour's artefact phase (green, violet, orange, blue; white as pixels);
b_white_field: hi-res, the field white (its 280 pixels), only the players in colour;
c_dhgr: double hi-res, 16 colours at 140 pixels, every cell its own colour.
Each in AppleWin's composite, TV, RGB and monochrome views."""
import os, re, subprocess, sys
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.join(HERE, '..', '..')
sys.path.insert(0, os.path.join(ROOT, 'tools'))
from applewin import AppleWin
SDK = os.environ.get('LLVM_MOS', os.path.expanduser('~/src/llvm-mos-dl/llvm-mos'))
out = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, 'build', 'apple2', 'looks'))
os.makedirs(out, exist_ok=True)
o, b, hdv = (os.path.join(out, n) for n in ('view.o', 'view.bin', 'view.hdv'))
subprocess.run([f'{SDK}/bin/clang', '--target=mos', '-c', os.path.join(HERE, 'view.s'), '-o', o], check=True)
subprocess.run([f'{SDK}/bin/ld.lld', '--image-base=0', '-Ttext=0x800', '--oformat=binary', o, '-o', b], check=True)
img = bytearray(1600 * 512); code = open(b, 'rb').read(); img[:len(code)] = code; open(hdv, 'wb').write(img)

src = open(os.path.join(ROOT, 'c', 'platform', 'amiga', 'tables.c')).read()
def arr(name): return [int(x, 16) for x in re.findall(r'0x[0-9a-f]+', re.search(name + r'\[\d+\] = \{(.*?)\};', src, re.S).group(1))]
G, GG, GC = arr('amiga_glyphs'), arr('amiga_game_glyph'), arr('amiga_game_colour')
scr = open(os.path.join(HERE, 'screen_dm.bin'), 'rb').read()
def code_at(cx, cy): return scr[(24 if cy == 23 else cy) * 40 + cx]      # the status line over row 23 (PLAT_ROWS 24)
def line_addr(y): return (y & 7) * 0x400 + ((y >> 3) & 7) * 0x80 + (y >> 6) * 40
def glyph7(code, row):                    # 8 -> 7 pixels: the rightmost column dropped
    v = G[GG[code] * 8 + row]
    return [(v >> (7 - i)) & 1 for i in range(7)]
# hi-res colours: (palette bit, phase: 0 the even pixels of the line, 1 the odd ones, None white)
VIOLET, GREEN, BLUE, ORANGE, WHITE = (0, 0), (0, 1), (1, 0), (1, 1), (0, None)
HGR = {1: BLUE, 2: ORANGE, 3: VIOLET, 4: GREEN, 5: BLUE, 6: ORANGE, 8: GREEN, 9: ORANGE, 10: BLUE, 11: VIOLET}
DHGR = {0: 0, 1: 6, 2: 1, 3: 11, 4: 12, 5: 14, 6: 13, 7: 15, 8: 12, 9: 9, 10: 7, 11: 11}   # Amiga colour -> DHGR index


def hgr(colour_of):
    mem = bytearray(0x2000)
    for cy in range(24):
        for cx in range(40):
            code = code_at(cx, cy); pal, ph = colour_of(GC[code])
            for r in range(8):
                px = glyph7(code, r); v = 0
                for i in range(7):
                    x = cx * 7 + i
                    if ph is None: on = px[i]
                    else:                 # a colour pixel is a pair of pixels: lit -> its phase pixel on
                        j = (x & ~1) - cx * 7
                        on = ((0 <= j < 7 and px[j]) or (0 <= j + 1 < 7 and px[j + 1])) and (x & 1) == ph
                    v |= bool(on) << i
                mem[line_addr(cy * 8 + r) + cx] = v | pal << 7
    return mem


def dhgr():
    main, aux = bytearray(0x2000), bytearray(0x2000)
    for cy in range(24):
        for r in range(8):
            dots = [0] * 560
            for cx in range(40):
                code = code_at(cx, cy); px = glyph7(code, r); col = DHGR.get(GC[code], 15)
                for i in range(7):
                    if px[i]:
                        k = (cx * 7 + i) // 2
                        for bit in range(4): dots[4 * k + bit] = (col >> ((bit + 1) % 4)) & 1
            a = line_addr(cy * 8 + r)
            for j in range(80): (aux if j % 2 == 0 else main)[a + j // 2] = sum(dots[j * 7 + i] << i for i in range(7))
    return main, aux


looks = {'a_colour': (hgr(lambda c: HGR.get(c, WHITE)), None),
         'b_white_field': (hgr(lambda c: HGR[c] if c >= 8 else WHITE), None),
         'c_dhgr': dhgr()}
VIEWS = {'': 'Color (Composite Idealized)', '_tv': 'Color TV', '_rgb': 'Color (RGB Card/Monitor)', '_mono': 'Monochrome (White)'}
if 'LOOKS_VIEW' not in os.environ:      # the core is loaded once a process: a process a view
    for suffix in VIEWS:
        subprocess.run([sys.executable, __file__, out], env=dict(os.environ, LOOKS_VIEW=suffix), check=True,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        print(f'{VIEWS[suffix]}: {", ".join(looks)} in {out}')
    sys.exit(0)
suffix = os.environ['LOOKS_VIEW']
a = AppleWin(content=hdv, video=VIEWS[suffix], workdir=os.path.join(out, 'applewin'))
a.run(60)
for name, (main, aux) in looks.items():
    for i in range(0x2000): a.ram[0x2000 + i] = main[i]
    if aux:
        for i in range(0x2000): a.aux[0x2000 + i] = aux[i]
    a.ram[0x300] = 1 if aux else 0
    a.run(3)
    a.screenshot(os.path.join(out, f'{name}{suffix}.png'))
os._exit(0)                              # (the core's exit handlers crash after a shared-library unload)
