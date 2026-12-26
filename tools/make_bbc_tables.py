#!/usr/bin/env python3
"""BBC Master tables from the MZ ones (docs/port-bbc.md).

The screen is Mode 2: 40 x 25 cells of 4 x 8 pixels, a pixel any of the 8
colours, which are the MZ-700's eight. Every cell of the game and the title
is one ink on black (a paper colour: the glyph inverted in it), as on the
MZ, so a cell is its glyph's 16 bytes ANDed with the ink's colour mask.

Converting an 8 x 8 MZ character to 4 x 8:
- letters, digits and the punctuation the screens use: a hand-drawn
  3 x 7 font (with a column of space), legible where halved letters are not;
- MZ dot graphics (dots of 3 x 3 pixels): one pixel per dot, the grid kept;
- the title's arrows: drawn by hand too (the MZ's are inverse boxes);
- the two checkers (outer wall, pillars) stay checkers;
- the brick: its own pattern (as the Atari's);
- anything else: two pixels become one (set if either is).
--halved converts everything by the last rule (a comparison).

Tables written to c/platform/bbc/tables.[ch] (or --out dir):
  bbc_glyphs        n x 16 bytes, Mode 2, white (all bits of a lit pixel):
                    the left two pixels' 8 rows, then the right two's; at a
                    page boundary, in low memory (bbc.ld: the flush reads it
                    with the shadow screen paged in)
  bbc_game_glo, bbc_game_ghi   logical code (game) -> its glyph's offset in
                    bbc_glyphs (16 x its number), low and high byte
  bbc_game_ink      logical code (game) -> Mode 2 colour mask (the ink in both pixels)
  bbc_title_glo, bbc_title_ghi, bbc_title_ink   the same for title mode
  bbc_ink           BBC colour (0-7) -> its mask
All in low memory too (.rodata.bbc_low): the flush reads them with the
shadow screen paged in.

  tools/make_bbc_tables.py [--halved] [--out dir]
"""
import os, re, sys

here = os.path.dirname(os.path.abspath(__file__))
CGROM = os.environ.get('MZ_CGROM', os.path.expanduser('~/src/mz-catalog/tools/mzfont/cgrom.bin'))
cg = open(CGROM, 'rb').read()
src = open(os.path.join(here, '..', 'c', 'platform', 'mz', 'tables.c')).read()
HALVED = '--halved' in sys.argv
out = sys.argv[sys.argv.index('--out') + 1] if '--out' in sys.argv else os.path.join(here, '..', 'c', 'platform', 'bbc')


def table(name):
    i = src.index(name + '[512] = {'); j = src.index('};', i)
    return [int(x, 0) for x in re.findall(r'0x[0-9a-fA-F]+', src[i:j])]


gt, tt = table('game_table'), table('title_table')
MZ2BBC = [0, 4, 1, 5, 2, 6, 3, 7]          # MZ ink (black blue red magenta green cyan yellow white) -> BBC colour
# the players' own codes in the game, in the MZ's player colours (plat_mz.c's player_attrs): green, yellow, white, blue
PLAYER_INK = [MZ2BBC[c] for c in (4, 6, 7, 1)]


def player_of(code):
    for p, base in ((0, 0x8a), (1, 0xa0), (2, 0xa4), (3, 0xa8)):
        if base <= code <= base + 3 or base + 0x10 <= code <= base + 0x13: return p
    return None


# the hand-drawn font: MZ display code -> 7 rows of 3 pixels (row 7 blank, column 3 blank)
FONT = {
    'A': '.#. #.# #.# ### #.# #.# #.#', 'B': '##. #.# #.# ##. #.# #.# ##.', 'C': '.## #.. #.. #.. #.. #.. .##',
    'D': '##. #.# #.# #.# #.# #.# ##.', 'E': '### #.. #.. ##. #.. #.. ###', 'F': '### #.. #.. ##. #.. #.. #..',
    'G': '.## #.. #.. #.# #.# #.# .##', 'H': '#.# #.# #.# ### #.# #.# #.#', 'I': '### .#. .#. .#. .#. .#. ###',
    'J': '..# ..# ..# ..# ..# #.# .#.', 'K': '#.# #.# ##. #.. ##. #.# #.#', 'L': '#.. #.. #.. #.. #.. #.. ###',
    'M': '#.# ### ### #.# #.# #.# #.#', 'N': '##. #.# #.# #.# #.# #.# #.#', 'O': '.#. #.# #.# #.# #.# #.# .#.',
    'P': '##. #.# #.# ##. #.. #.. #..', 'Q': '.#. #.# #.# #.# #.# ##. .##', 'R': '##. #.# #.# ##. #.# #.# #.#',
    'S': '.## #.. #.. .#. ..# ..# ##.', 'T': '### .#. .#. .#. .#. .#. .#.', 'U': '#.# #.# #.# #.# #.# #.# ###',
    'V': '#.# #.# #.# #.# #.# .#. .#.', 'W': '#.# #.# #.# #.# ### ### #.#', 'X': '#.# #.# .#. .#. .#. #.# #.#',
    'Y': '#.# #.# #.# .#. .#. .#. .#.', 'Z': '### ..# ..# .#. #.. #.. ###',
    '0': '### #.# #.# #.# #.# #.# ###', '1': '.#. ##. .#. .#. .#. .#. ###', '2': '##. ..# ..# .#. #.. #.. ###',
    '3': '##. ..# ..# .#. ..# ..# ##.', '4': '#.# #.# #.# ### ..# ..# ..#', '5': '### #.. #.. ##. ..# ..# ##.',
    '6': '.## #.. #.. ##. #.# #.# .#.', '7': '### ..# ..# .#. .#. .#. .#.', '8': '.#. #.# #.# .#. #.# #.# .#.',
    '9': '.#. #.# #.# .## ..# ..# ##.',
    ':': '... .#. .#. ... .#. .#. ...', '-': '... ... ... ### ... ... ...', '.': '... ... ... ... ... .#. .#.',
    '?': '##. ..# ..# .#. .#. ... .#.', '(': '..# .#. #.. #.. #.. .#. ..#', ')': '#.. .#. ..# ..# ..# .#. #..',
}
DISPLAY = {0x2a: '-', 0x2e: '.', 0x4f: ':', 0x49: '?', 0x68: '(', 0x69: ')'}
DISPLAY.update({0x01 + i: chr(ord('A') + i) for i in range(26)})
DISPLAY.update({0x20 + i: chr(ord('0') + i) for i in range(10)})
# the title's arrows (its logical codes): on the MZ inverse boxes, which halved are white blocks; plain ones here
ARROWS = {
    0x21: '.#. .#. .#. .#. ### ### .#.', 0x22: '.#. ### ### .#. .#. .#. .#.',      # down, up
    0x23: '... #.. ##. ### ##. #.. ...', 0x24: '... ..# .## ### .## ..# ...',      # right, left
}
BRICK = ['.#.#', '.#.#', '####', '.#.#', '####', '.#.#', '.#.#', '....']
BRICK_CODE = 0x80                          # the logical code of the brick (as tools/make_atari_tables.py)


def bits(b): return [(b >> k) & 1 for k in range(8)]          # MZ: bit 0 is the leftmost pixel


def is_dots(g):
    return g[0] == 0 and g[4] == 0 and g[1] == g[2] == g[3] and g[5] == g[6] == g[7] and \
        all(b in (0, 0x0e, 0xe0, 0xee) for b in g) and any(g)


def four(display, code=None, game=True):
    """the cell as 8 rows of 4 on/off pixels"""
    g = cg[display * 8: display * 8 + 8]
    if not HALVED:
        if game and code == BRICK_CODE: return [[c == '#' for c in r] for r in BRICK]
        if not game and code in ARROWS or display in DISPLAY:
            rows = (ARROWS[code] if not game and code in ARROWS else FONT[DISPLAY[display]]).split() + ['...']
            return [[c == '#' for c in r] + [False] for r in rows]
        if set(g) <= {0x55, 0xaa}: return [[(x + y) % 2 == 0 for x in range(4)] for y in range(8)]
        if is_dots(g): return [[0, (b & 0x0e) != 0, 0, (b & 0xe0) != 0] for b in g]
    return [[bool(bits(b)[2 * i] | bits(b)[2 * i + 1]) for i in range(4)] for b in g]


def enc(l, r):
    """a Mode 2 byte: the left pixel's colour in bits 7, 5, 3, 1, the right one's in 6, 4, 2, 0"""
    b = 0
    for i in range(4):
        b |= ((l >> (3 - i)) & 1) << (7 - 2 * i)
        b |= ((r >> (3 - i)) & 1) << (6 - 2 * i)
    return b


def glyph_bytes(rows, inverse):
    px = [[(not p) if inverse else p for p in r] for r in rows]
    return bytes([enc(15 if r[0] else 0, 15 if r[1] else 0) for r in px] +
                 [enc(15 if r[2] else 0, 15 if r[3] else 0) for r in px])


glyphs, index = [bytes(16)], {bytes(16): 0}
INK_MASK = [enc(c, c) for c in range(8)]


def glyph(rows, inverse=False):
    b = glyph_bytes(rows, inverse)
    if b not in index:
        index[b] = len(glyphs); glyphs.append(b)
    return index[b]


codes, inks = {}, {}
for name, t in (('game', gt), ('title', tt)):
    codes[name], inks[name] = [], []
    for c in range(256):
        disp, attr = t[2 * c], t[2 * c + 1]
        paper, ink = attr & 7, (attr >> 4) & 7
        codes[name].append(glyph(four(disp, c, name == 'game'), inverse=paper != 0))
        colour = MZ2BBC[paper or ink]
        if name == 'game' and player_of(c) is not None: colour = PLAYER_INK[player_of(c)]
        inks[name].append(INK_MASK[colour])
    if name == 'game':
        for p, c in enumerate((0xae, 0xaf, 0xbc, 0xbd)):   # the status line's '1'..'4' (core/game.c: player_digit_codes)
            inks[name][c] = INK_MASK[PLAYER_INK[p]]
assert len(glyphs) <= 256, len(glyphs)


LOW = ' __attribute__((section(".rodata.bbc_low.tables")))'


def carray(name, data, per=16, attr=LOW):
    lines = [f'const uint8_t {name}[{len(data)}]{attr} = {{']
    for i in range(0, len(data), per): lines.append('  ' + ', '.join(f'0x{b:02x}' for b in data[i:i + per]) + ',')
    return '\n'.join(lines + ['};', ''])


os.makedirs(out, exist_ok=True)
open(os.path.join(out, 'tables.c'), 'w').write('\n'.join([
    '/* Generated by tools/make_bbc_tables.py from the MZ tables - do not edit. */',
    '#include <stdint.h>', '#include "tables.h"', '',
    '/* the glyphs: in low memory (bbc.ld), page-aligned (bbc.s computes a glyph\'s address from its number) */',
    carray('bbc_glyphs', b''.join(glyphs), attr=' __attribute__((used, aligned(256), section(".rodata.bbc_low.glyphs")))'),
    carray('bbc_game_glo', bytes(g * 16 & 255 for g in codes['game'])), carray('bbc_game_ghi', bytes(g * 16 >> 8 for g in codes['game'])),
    carray('bbc_game_ink', bytes(inks['game'])),
    carray('bbc_title_glo', bytes(g * 16 & 255 for g in codes['title'])), carray('bbc_title_ghi', bytes(g * 16 >> 8 for g in codes['title'])),
    carray('bbc_title_ink', bytes(inks['title'])),
    carray('bbc_ink', bytes(INK_MASK))]))
open(os.path.join(out, 'tables.h'), 'w').write(
    '/* Generated by tools/make_bbc_tables.py - do not edit. */\n#ifndef TABLES_H\n#define TABLES_H\n#include <stdint.h>\n'
    f'#define BBC_GLYPHS {len(glyphs)}\n'
    f'extern const uint8_t bbc_glyphs[{16 * len(glyphs)}];\n'
    'extern const uint8_t bbc_game_glo[256], bbc_game_ghi[256], bbc_game_ink[256];\n'
    'extern const uint8_t bbc_title_glo[256], bbc_title_ghi[256], bbc_title_ink[256], bbc_ink[8];\n#endif\n')
print(f'{len(glyphs)} glyphs ({16 * len(glyphs)} bytes){" (halved)" if HALVED else ""}')
