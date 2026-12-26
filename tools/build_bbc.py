#!/usr/bin/env python3
"""The BBC Master 128 build (llvm-mos, mos-common with c/platform/bbc/bbc.ld):
build/bbc/bomber.ssd, a DFS disc that boots with SHIFT+BREAK (docs/port-bbc.md).

  tools/build_bbc.py [--test recording.bnr [--frames n]] [--halved] [-O2|-Os] [--out dir]

The disc: !BOOT (*EXEC'd: *OPT 4,3) loads the code's sideways RAM part S4
into bank 4 (*SRLOAD) and runs BOMBER ($0E00 up: low and main RAM).
--test: BBC_TEST, the recording replayed from the title on, every game
frame's hash checked and its work timed; its records go to sideways RAM
banks 5 and 6 (R5, R6; the header is compiled in). tools/bbc_test.py runs it
in MAME. --frames: only the first n frames. --halved: the MZ glyphs simply
halved (tools/make_bbc_tables.py --halved), for comparison.
CFLAGS_BBC: more compiler flags (-DTEST_HASH_OFF: a standalone game).
LLVM_MOS: the SDK (default ~/src/llvm-mos-dl/llvm-mos)."""
import os, re, subprocess, sys

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
SDK = os.environ.get('LLVM_MOS', os.path.expanduser('~/src/llvm-mos-dl/llvm-mos'))
out = sys.argv[sys.argv.index('--out') + 1] if '--out' in sys.argv else os.path.join(ROOT, 'build', 'bbc')
os.makedirs(out, exist_ok=True)
opts = [a for a in sys.argv[1:] if a.startswith('-O')] or ['-Os']
flags = list(opts) + [os.environ.get('BBC_CPU', '-mcpu=mos65c02'), '-mlto-zp=98', '-Wno-main-return-type'] + os.environ.get('CFLAGS_BBC', '').split()   # 28 bytes of zero page for bbc.s
c = os.path.join(ROOT, 'c')
REC_PER_BANK = 2730
rec_files = []
if '--test' in sys.argv:
    data = open(sys.argv[sys.argv.index('--test') + 1], 'rb').read()
    if '--frames' in sys.argv: data = data[:16 + 6 * int(sys.argv[sys.argv.index('--frames') + 1])]
    recs = data[16:16 + (len(data) - 16) // 6 * 6]
    n = len(recs) // 6
    assert n <= 2 * REC_PER_BANK, f'{n} frames: banks 5 and 6 hold {2 * REC_PER_BANK}'
    with open(os.path.join(out, 'rec_data.h'), 'w') as f:
        f.write(f'#define REC_FRAMES {n}u\nstatic const uint8_t rec_head[16] = {{{", ".join(str(b) for b in data[:16])}}};\n')
    for b in range(2):
        part = recs[b * REC_PER_BANK * 6:(b + 1) * REC_PER_BANK * 6]
        if part: rec_files.append((f'R{5 + b}', 5 + b, part))
    flags.append('-DBBC_TEST')
tables = c + '/platform/bbc'
if '--halved' in sys.argv:
    tables = os.path.join(out, 'halved')
    subprocess.run([sys.executable, os.path.join(ROOT, 'tools', 'make_bbc_tables.py'), '--halved', '--out', tables],
                   check=True, capture_output=True)
src = [f'{c}/core/{n}.c' for n in ('bomber', 'netplay', 'data', 'map', 'game', 'input', 'video', 'enemy', 'bomb', 'player')]
src += [f'{c}/platform/bbc/{n}' for n in ('plat_bbc.c', 'bbc.s')] + [f'{tables}/tables.c']
src += [f'{c}/cpu/6502/loops.s']
if '--test' in sys.argv: src += [f'{c}/common/netdev_none.c']   # a replay needs no network (and the recording takes its room)
else: src += [f'{c}/platform/bbc/tcp_modem.c', f'{c}/common/netdev_soft.c', f'{c}/common/ws.c']   # a Wi-Fi modem on the RS423 port
inc = [f'-I{tables}', f'-I{c}/core', f'-I{c}/common', f'-I{c}/platform/bbc', f'-I{out}']
elf = os.path.join(out, 'bomber.elf')
ld = ['-T', f'{c}/platform/bbc/bbc.ld', '-Wl,--enable-non-contiguous-regions', '-Wl,--gc-sections',
      f'-Wl,-Map={out}/bomber.map']
r = subprocess.run([f'{SDK}/bin/mos-common-clang', *flags, *inc, *src, *ld, '-o', elf], capture_output=True, text=True)
if r.returncode: sys.exit(r.stderr[-4000:])

# the sections' places (the ELF's section headers)
hdr = subprocess.run([f'{SDK}/bin/llvm-readelf', '-S', '-W', elf], capture_output=True, text=True).stdout
secs = {}
for m in re.finditer(r'\]\s+(\S+)\s+(\S+)\s+([0-9a-f]+)\s+[0-9a-f]+\s+([0-9a-f]+)', hdr):
    name, typ, addr, size = m.group(1), m.group(2), int(m.group(3), 16), int(m.group(4), 16)
    if size and addr: secs[name] = (typ, addr, size)

nm = subprocess.run([f'{SDK}/bin/llvm-nm', elf], capture_output=True, text=True).stdout
sym = {m.group(2): int(m.group(1), 16) for m in re.finditer(r'^([0-9a-f]+) \w (\S+)$', nm, re.M)}


def image(names):
    """the loaded sections among names as one block: (start, bytes)"""
    have = [n for n in names if n in secs and secs[n][0] == 'PROGBITS']
    if not have: return None, b''
    lma = lambda n: sym['__zp_data_load_start'] if n == '.zp.data' else secs[n][1]   # (its address is the zero page's)
    lo = min(lma(n) for n in have)
    hi = max(lma(n) + secs[n][2] for n in have)
    raw = os.path.join(out, 'part.bin')
    subprocess.run([f'{SDK}/bin/llvm-objcopy', '-O', 'binary', *[a for n in have for a in ('-j', n)], elf, raw], check=True)
    b = open(raw, 'rb').read()
    os.remove(raw)
    assert len(b) == hi - lo, (names, len(b), hi - lo)
    return lo, b


LOW_MAIN = ['.low', '.data', '.rodata', '.zp.data', '.text_low', '.text', '.rodata_main']
start, main_img = image(LOW_MAIN)
swr_start, swr_img = image(['.text_swr', '.rodata_swr'])
assert start == 0x0e00 and sym['_start'] == 0x0e00, hex(start)


def used(region_lo, region_hi):
    return sum(s for t, a, s in secs.values() if region_lo <= a < region_hi)


low_used, main_used = used(0x0e00, 0x3000), used(0x3000, 0x8000)
swr_used, hazel_used = used(0x8000, 0xc000), used(0xc000, 0xe000)
code = sum(secs[n][2] for n in ('.low', '.text_low', '.text', '.text_swr') if n in secs)

# ---- the disc: DFS, 80 tracks of 10 sectors of 256 bytes ----
boot = ''
files = []
if swr_img:
    assert swr_start == 0x8000
    files.append(('S4', 0x8000, 0x8000, swr_img)); boot += '*SRLOAD S4 8000 4 Q\r'
for name, bank, part in rec_files:
    files.append((name, 0x8000, 0x8000, part)); boot += f'*SRLOAD {name} 8000 {bank} Q\r'
files.append(('BOMBER', start, sym['_start'], main_img)); boot += '*RUN BOMBER\r'
files.insert(0, ('!BOOT', 0, 0, boot.encode()))


def ssd(title, files):
    sectors = 800
    disc = bytearray(sectors * 256)
    cat0, cat1 = bytearray(256), bytearray(256)
    t = title.encode().ljust(12)[:12]
    cat0[0:8], cat1[0:4] = t[:8], t[8:12]
    sector, entries = 2, []
    for name, load, exe, data in files:
        disc[sector * 256: sector * 256 + len(data)] = data
        entries.append((name, load, exe, len(data), sector))
        sector += (len(data) + 255) // 256
    assert sector <= sectors
    for i, (name, load, exe, length, sec) in enumerate(sorted(entries, key=lambda e: -e[4])):
        cat0[8 + 8 * i: 16 + 8 * i] = name.encode().ljust(7) + b'$'
        hi = lambda v: (v >> 16) & 3
        load |= 0x30000; exe |= 0x30000                 # the I/O processor's addresses (&FFxxxx)
        cat1[8 + 8 * i: 16 + 8 * i] = bytes([load & 255, load >> 8 & 255, exe & 255, exe >> 8 & 255,
                                             length & 255, length >> 8 & 255,
                                             hi(exe) << 6 | hi(length) << 4 | hi(load) << 2 | sec >> 8, sec & 255])
    cat1[5] = 8 * len(files)
    cat1[6] = 3 << 4 | sectors >> 8                     # *OPT 4,3: !BOOT is *EXEC'd
    cat1[7] = sectors & 255
    disc[0:256], disc[256:512] = cat0, cat1
    return bytes(disc)


open(os.path.join(out, 'bomber.ssd'), 'wb').write(ssd('BOMBERNET', files))
print(f'{out}/bomber.ssd: BOMBER ${start:04X}-${start + len(main_img):04X} ({len(main_img)} bytes), S4 {len(swr_img)} bytes'
      f'{"".join(f", {n} {len(p)} bytes" for n, _, p in rec_files)} ({" ".join(flags)})')
print(f'  code {code}, low {low_used} of {0x3000 - 0x0e00}, main {main_used} of {0x5000}, '
      f'sideways RAM {swr_used} of {0x4000}, HAZEL {hazel_used} of {0x2000} (the C stack from $E000 down)')
