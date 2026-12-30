#!/usr/bin/env python3
"""Memory budgets: each build's program end against its machine's limit, from
the link maps, so that a change that eats a machine's stack fails here and not
on a player's machine. (A z88dk build over 64 KB fails by itself; one that
grows into the stack does not: the 128K Spectrum once kept 32 bytes, see
docs/net-timing.md.)

  tools/check_sizes.py [build dir ...]     default: whichever of build/c, zx, zx128, cpc, msx, c64, pc, bbc exist

A named folder is told by its files (bomber.mzf: the MZ-800, bomber.cpc: the
CPC, bomber.com: the MSX, bank6.map: the 128K Spectrum, bomber.tap: the 48K, bomber.prg.elf: the
C64, BOMBER.EXE: the PC, bomber.ssd: the BBC Master); one with none of them, with files of two machines,
or without its map fails.

The Spectrum limits: the stack starts at FFFFh. Since the lobby's buffers
are static it does not reach below FF00h in a 4-player match on either model
(tools/lockstep_zx.py's watermark, October 2026: a peak of at most 256
bytes); the program must end by FEA0h, 352 bytes below the top: that peak
and about 100 bytes to spare. The test workflow measures the stack itself
(lockstep_zx.py with STACK_MIN).
"""
import os, re, sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))


def z88dk_sym(mapf, name):
    for l in open(mapf):
        m = re.match(re.escape(name) + r'\s+= \$([0-9A-F]+)', l)
        if m: return int(m.group(1), 16)
    return None


def z88dk_end(mapf): return z88dk_sym(mapf, '__BSS_END_tail')


def check_z80(name, d, limit, what):
    mapf = os.path.join(d, 'bomber.map')
    if not os.path.exists(mapf): return None
    end = z88dk_end(mapf)
    if end is None: return (name, False, 'no __BSS_END_tail in the map')
    return (name, end <= limit, f'program ends at {end:04X}h, {what} {limit:04X}h ({limit - end:+d} bytes)')


CPC_FILE = 0xA67B   # AMSDOS's top of memory with a disc drive: the file (code and data) loads below it
CPC_BSS = 0xBC00    # the variables follow the file (not loaded); the stack starts at C000h, under 256
                    # bytes deep in a match (tools/lockstep_cpc.py, December 2026): 1 KB kept for it


def check_cpc(d):
    """two ends: the file's (__DATA_END_tail) under AMSDOS's top of memory, the variables' after it
    under the stack"""
    mapf = os.path.join(d, 'bomber.map')
    if not os.path.exists(mapf): return None
    data, bss = z88dk_sym(mapf, '__DATA_END_tail'), z88dk_end(mapf)
    if data is None or bss is None: return ('CPC', False, 'no __DATA_END_tail or __BSS_END_tail in the map')
    return ('CPC', data <= CPC_FILE and bss <= CPC_BSS,
            f'the file ends at {data:04X}h, AMSDOS loads under {CPC_FILE:04X}h ({CPC_FILE - data:+d} bytes); '
            f'the variables end at {bss:04X}h, the stack wants them under {CPC_BSS:04X}h ({CPC_BSS - bss:+d})')


C64_STACK = 0xD000 - 256   # llvm-mos's soft stack grows down from __stack (D000h): 146 bytes deep in a
                           # network lobby and match (C64_NETTIME, December 2026), 256 kept for it
C64_RING = C64_STACK - 2048   # under it the network's receive ring (bomber.ld eng_rx, C700h): the variables' limit


def check_c64(d):
    """the end of the variables too (__heap_start in the ELF: the zeroed data is not in the file), under
    the room of the soft stack"""
    elf = os.path.join(d, 'bomber.prg.elf')
    if not os.path.exists(elf): return None
    import subprocess
    sdk = os.environ.get('LLVM_MOS', os.path.expanduser('~/src/llvm-mos-dl/llvm-mos'))
    nm = subprocess.run([os.path.join(sdk, 'bin', 'llvm-nm'), elf], capture_output=True, text=True).stdout
    m = re.search(r'^([0-9a-f]+) \w __heap_start$', nm, re.M)
    if not m: return ('C64', False, 'no __heap_start in the ELF (LLVM_MOS: the SDK)')
    end = int(m.group(1), 16)
    return ('C64', end <= C64_RING, f'program and variables end at {end:04X}h, the receive ring (under the soft stack) '
                                    f'wants it under {C64_RING:04X}h ({C64_RING - end:+d} bytes)')


BBC_STACK = 0xE000 - 1024   # the Master's variables in HAZEL ($C000-$DFFF), the soft stack down from $E000: 1 KB kept
BBC_LOW_SPARE = int(os.environ.get('BBC_LOW_SPARE', 1024))   # free in low memory ($0E00-$2FFF), where the interrupt's code
                            # must be (and what the shadow screen's drawing reads): room kept for it to grow (step 2's RS423
                            # driver is in, docs/port-bbc.md). Code that fits neither main nor sideways RAM comes here too
                            # (bbc.ld .text_low; since #187 some does): this is then all the room the Master has left.
                            # BBC_LOW_SPARE=0 for a test build (BBC_NETTIME, 540 bytes of timing code that no release
                            # has): it has to fit, the room is the release build's to keep


def check_bbc(d):
    """the variables' end under the soft stack's room, and room in low memory for the serial driver"""
    elf = os.path.join(d, 'bomber.elf')
    if not os.path.exists(elf): return None
    import subprocess
    sdk = os.environ.get('LLVM_MOS', os.path.expanduser('~/src/llvm-mos-dl/llvm-mos'))
    nm = subprocess.run([os.path.join(sdk, 'bin', 'llvm-nm'), elf], capture_output=True, text=True).stdout
    hdr = subprocess.run([os.path.join(sdk, 'bin', 'llvm-readelf'), '-S', '-W', elf], capture_output=True, text=True).stdout
    m = re.search(r'^([0-9a-f]+) \w __heap_start$', nm, re.M)
    if not m: return ('BBC Master', False, 'no __heap_start in the ELF (LLVM_MOS: the SDK)')
    end = int(m.group(1), 16)
    low = sum(int(s, 16) for a, s in re.findall(r'\]\s+\S+\s+(?:PROGBITS|NOBITS)\s+([0-9a-f]+)\s+[0-9a-f]+\s+([0-9a-f]+)', hdr)
              if 0x0e00 <= int(a, 16) < 0x3000)
    spare = 0x3000 - 0x0e00 - low
    return ('BBC Master', end <= BBC_STACK and spare >= BBC_LOW_SPARE,
            f'the variables end at {end:04X}h, the soft stack wants them under {BBC_STACK:04X}h ({BBC_STACK - end:+d} bytes); '
            f'low memory {spare} bytes free, {BBC_LOW_SPARE} kept')


def check_pc(d):
    mapf = os.path.join(d, 'bomber.map')
    if not os.path.exists(mapf): return None
    for l in open(mapf):
        m = re.match(r'DGROUP\s+\S+\s+([0-9a-f]+)', l)
        if m:
            size = int(m.group(1), 16)
            return ('PC', size <= 0xF000, f'DGROUP {size} bytes (the data, the stack among them), at most 61440 of 64 KB ({0xF000 - size:+d})')
    return ('PC', False, 'no DGROUP in the map')


MSX = 0xC000   # an MSX-DOS program: from 0100h to the BDOS (D606h on an MSX1 with one drive under MSX-DOS 1, C-BIOS;
               # lower with more drives, a Nextor or a network ROM), the stack below it: C000h keeps about 5 KB for
               # those and the stack. (The flush's cache of groups, 4 KB, takes what is free there at the start,
               # plat_msx.c tpa_check: no part of the program's end)


Z80 = 'the stack (down from FFFFh) wants it under'
MZ = lambda d: check_z80('MZ-800', d, 0xC000, 'the stack (from D000h) wants it under')
CPC = check_cpc
def check_msx(d):
    """the end under C000h; and tcp_unapi.c's call stub and bounce buffers in page 0 (below 4000h): CALSLT
    switches page 1 to the network ROM's slot for the call (docs/port-msx.md, section 9)"""
    r = check_z80('MSX', d, MSX, 'MSX-DOS 1 (the BDOS from D606h down, the stack under it) wants it under')
    if r is None or not r[1]: return r
    mapf = os.path.join(d, 'bomber.map')
    low = [(n, z88dk_sym(mapf, n)) for n in ('_tu_call', '_tu_discover', '_tu_blk')]
    if any(a is None for _, a in low): return r
    end = max(a for _, a in low) + 16
    if end > 0x4000: return ('MSX', False, f'the UNAPI call stub and buffers end at {end:04X}h, not in page 0 (under 4000h)')
    return ('MSX', True, r[2] + f'; the UNAPI stub and buffers in page 0 (to {end:04X}h)')


MSXC = check_msx
ZX128 = lambda d: check_z80('ZX 128K', d, 0xFEA0, Z80)
ZX48 = lambda d: check_z80('ZX 48K', d, 0xFEA0, Z80)
DEFAULT = [(os.path.join(ROOT, 'build', d), fn) for d, fn in
           (('c', MZ), ('zx', ZX48), ('zx128', ZX128), ('cpc', CPC), ('msx', MSXC), ('c64', check_c64), ('pc', check_pc), ('bbc', check_bbc))]
KINDS = [                                  # a named build told by its files: the machine, its check
    ('bomber.mzf', 'MZ-800', MZ), ('bomber.cpc', 'CPC', CPC), ('bomber.com', 'MSX', MSXC), ('bank6.map', 'ZX 128K', ZX128),
    ('bomber.tap', 'ZX 48K', ZX48), ('bomber.prg.elf', 'C64', check_c64), ('BOMBER.EXE', 'PC', check_pc),
    ('bomber.ssd', 'BBC Master', check_bbc),
]


def check_named(d):
    """a build folder from the command line: its machine from its files, never two"""
    found = [(m, fn) for f, m, fn in KINDS if os.path.exists(os.path.join(d, f))]
    if len(found) == 2 and found[0][0] == 'ZX 128K' and found[1][0] == 'ZX 48K': found = found[:1]   # the 128K's tape too
    name = os.path.relpath(d)
    if not found: return (name, False, 'not a build this knows (no bomber.mzf, .cpc, .com, .tap, bank6.map, .prg.elf, BOMBER.EXE, .ssd)')
    if len(found) > 1: return (name, False, 'files of more than one machine: ' + ', '.join(m for m, _ in found))
    r = found[0][1](d)
    if r is None: return (f'{found[0][0]} ({name})', False, 'its map is missing (bomber.map, or bomber.prg.elf)')
    return (f'{r[0]} ({name})',) + r[1:]


if __name__ == '__main__':
    if sys.argv[1:]: results = [check_named(d) for d in sys.argv[1:]]
    else: results = [r for r in (fn(d) for d, fn in DEFAULT) if r]   # the defaults: whichever exist
    if not results:                       # (the Atari's linker checks its own memory map; Amiga, ST, web: no tight limit)
        print('no build with a budget here'); sys.exit(0)
    fails = 0
    for name, ok, text in results:
        print(f'{"ok  " if ok else "FAIL"} {name:8} {text}')
        fails += not ok
    sys.exit(1 if fails else 0)
