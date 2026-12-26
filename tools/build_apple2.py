#!/usr/bin/env python3
"""The Apple II build (llvm-mos, the apple2 target's compiler and library, our
own link script): build/apple2/bomber.po, a self-booting ProDOS-order disk
image (docs/port-apple2.md).

  tools/build_apple2.py [--net] [--test] [-O2|-Os]

The image: block 0 the boot block (c/platform/apple2/boot.s), which loads the
program from block 1 on to $4000 through the boot device's block driver and
starts it; 800 KB (1600 blocks): a block device (FujiNet, a hard disk card,
AppleWin), not a 5.25" Disk II floppy.
--net: the network over FujiNet (c/common/netdev_soft.c, ws.c over
c/platform/apple2/tcp_fujinet.c): their code in the language card's RAM
(apple2.ld: the objects net_*.o, at -Os); else no network (netdev_none.c).
--test: APPLE2_TEST, a recording replayed with its hashes checked and its
frames timed (tools/apple2_test.py writes the recording into auxiliary memory).
CFLAGS_APPLE2: more compiler flags (-DTEST_HASH_OFF: a standalone game).
LLVM_MOS: the SDK (default ~/src/llvm-mos-dl/llvm-mos)."""
import os, re, subprocess, sys

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
SDK = os.environ.get('LLVM_MOS', os.path.expanduser('~/src/llvm-mos-dl/llvm-mos'))
out = os.path.join(ROOT, 'build', 'apple2'); os.makedirs(out, exist_ok=True)
NET = '--net' in sys.argv
# the network build at -Oz throughout, no -O2 code: the network takes the room (docs/port-apple2.md, step 2)
opts = [a for a in sys.argv[1:] if a.startswith('-O')] or (['-Oz'] if NET else ['-Os'])
# -finstrument-function-entry-bare: every function of the game polls the vertical blank (apple2.s, a2_poll as
# __cyg_profile_func_enter_bare): the logic has no other place where a TV field's blank could be seen
flags = list(opts) + ['-finstrument-function-entry-bare'] + os.environ.get('CFLAGS_APPLE2', '').split()
if '--test' in sys.argv: flags.append('-DAPPLE2_TEST')
c = os.path.join(ROOT, 'c')
p = f'{c}/platform/apple2'
HOT = os.environ.get('A2_HOT', '' if NET else 'game enemy bomb player').split()   # the game's busiest code at -O2 (time over room)
src = [f'{c}/core/{n}.c' for n in ('bomber', 'netplay', 'data', 'map', 'game', 'input', 'video', 'enemy', 'bomb', 'player') if n not in HOT]
COMPACT = NET or os.environ.get('A2_COMPACT') == '1'   # (A2_COMPACT=1: the network build's screen bytes in a plain build, to time it)
if COMPACT: flags += ['-DA2_COMPACT']           # the screen bytes in 2.5 KB (apple2.s, plat_apple2.c)
src += [f'{p}/plat_apple2.c', f'{p}/tables.c'] + ([] if NET else [f'{c}/common/netdev_none.c'])
inc = [f'-I{c}/core', f'-I{c}/common', f'-I{p}']
CC = f'{SDK}/bin/mos-apple2-clang'
name = ('bomber_net' if NET else 'bomber') + ('_test' if '--test' in sys.argv else '')
lo = os.path.join(out, 'loops.o')         # the 6502 loops, their long ones polling the vertical blank (CPU_POLL)
r = subprocess.run([CC, '-c', '-Wa,--defsym,CPU_POLL=1', f'{c}/cpu/6502/loops.s', '-o', lo], capture_output=True, text=True)
if r.returncode: sys.exit(r.stderr[-4000:])
src.append(lo)
ao = os.path.join(out, 'apple2.o')
r = subprocess.run([CC, '-c', *(['-Wa,--defsym,A2_COMPACT=1'] if COMPACT else []), f'{p}/apple2.s', '-o', ao], capture_output=True, text=True)
if r.returncode: sys.exit(r.stderr[-4000:])
src.append(ao)
for n in HOT:                             # (LTO objects still: compiled at -O2, linked with the rest)
    ho = os.path.join(out, f'hot_{n}.o')
    r = subprocess.run([CC, *[f for f in flags if not f.startswith('-O')], os.environ.get('A2_HOT_OPT', '-O2'), *inc, '-c', f'{c}/core/{n}.c', '-o', ho], capture_output=True, text=True)
    if r.returncode: sys.exit(r.stderr[-4000:])
    src.append(ho)
if NET:                                   # plain objects, named for apple2.ld: the language card's RAM
    for n, f in (('netdev_soft', f'{c}/common/netdev_soft.c'), ('ws', f'{c}/common/ws.c'), ('tcp', f'{p}/tcp_fujinet.c')):
        no = os.path.join(out, f'net_{n}.o')
        r = subprocess.run([CC, *[x for x in flags if not x.startswith('-O')], os.environ.get('A2_NET_OPT', '-Oz'), '-fno-lto', *inc, '-c', f, '-o', no],
                           capture_output=True, text=True)
        if r.returncode: sys.exit(r.stderr[-4000:])
        src.append(no)
mo = os.path.join(out, 'mem_apple2.o')    # the library's memcpy, memset: a plain object (LTO and libcalls do not mix)
r = subprocess.run([CC, *flags, '-fno-lto', *inc, '-c', f'{p}/mem_apple2.c', '-o', mo], capture_output=True, text=True)
if r.returncode: sys.exit(r.stderr[-4000:])
src.append(mo)
elf = os.path.join(out, name + '.elf'); binf = os.path.join(out, name + '.bin')
lay = os.path.join(out, name + '_layout'); os.makedirs(lay, exist_ok=True)
with open(os.path.join(lay, 'apple2_layout.ld'), 'w') as f:     # (apple2.ld INCLUDEs it)
    f.write('    .lowfree (NOLOAD) : { *(.bss.map_layer) } >lowfree\n    __lowfree_used = 1;\n' if COMPACT else '')
r = subprocess.run([CC, *flags, *inc, *src, '-o', binf, '-Wl,--gc-sections', '-Wl,--wrap=composite_frame', '-Wl,--wrap=mark_tile', '-Wl,--wrap=mark_blast', '-Wl,--wrap=mark_rows', '-Wl,--no-check-sections', f'-Wl,-L,{lay}', '-T', f'{p}/apple2.ld', '-Wl,--Map=' + os.path.join(out, name + '.map')],
                   capture_output=True, text=True)
if r.returncode: sys.exit(r.stderr[-4000:])
os.replace(binf + '.elf', elf) if os.path.exists(binf + '.elf') else None
nm = subprocess.run([f'{SDK}/bin/llvm-nm', elf], capture_output=True, text=True).stdout
sym = lambda n: int(re.search(r'^([0-9a-f]+) \w ' + re.escape(n) + '$', nm, re.M).group(1), 16)
end, low_end = sym('__heap_start'), sym('a2_planes') + 4096
LIMIT = 0xbf00                              # llvm-mos's start-up code writes $BF00-$BFFF (ProDOS's global page)
if end > LIMIT: sys.exit(f'the program ends at ${end:04X}, over its limit ${LIMIT:04X}')
prog = open(binf, 'rb').read()
# the segments the boot block loads (boot.s: $0804, (blocks, page) each): the program at $4000 (with the
# code for $E000 after its .data), the language card's tables (bank 1) at $0A00, its bank 2 code at $2000
dump = subprocess.run([f'{SDK}/bin/llvm-objdump', '-h', elf], capture_output=True, text=True).stdout
segs = [(prog, 0x40)]
for sec, page in (('.lc1data', 0x0a), ('.lcetext', 0x15), ('.lc2text', 0x2e)):
    m = re.search(r'^\s*\d+\s+' + re.escape(sec) + r'\s+([0-9a-f]+)', dump, re.M)
    if not m or not int(m.group(1), 16): continue
    sb = f'{binf}{sec}'
    subprocess.run([f'{SDK}/bin/llvm-objcopy', '-O', 'binary', '-j', sec, elf, sb], check=True)
    segs.append((open(sb, 'rb').read(), page))
bo = os.path.join(out, 'boot.o'); bb = os.path.join(out, 'boot.bin')
subprocess.run([f'{SDK}/bin/clang', '--target=mos', '-c', f'{p}/boot.s', '-o', bo], check=True)
subprocess.run([f'{SDK}/bin/ld.lld', '--image-base=0', '-Ttext=0x800', '--oformat=binary', bo, '-o', bb], check=True)
boot = bytearray(open(bb, 'rb').read())
img = bytearray(1600 * 512)              # 800 KB: a block device (3.5", SmartPort), not a 5.25" Disk II floppy
at, nblocks = 512, 0
for k, (data, page) in enumerate(segs):
    nb = (len(data) + 511) // 512
    boot[4 + 2 * k] = nb; boot[5 + 2 * k] = page
    img[at:at + len(data)] = data
    at += nb * 512; nblocks += nb
boot[4 + 2 * len(segs)] = 0
assert len(boot) <= 512 and nblocks < 256 and len(segs) <= 4
img[:len(boot)] = boot
po = os.path.join(out, name + '.po')
open(po, 'wb').write(img)
free = LIMIT - end
lc = {pg: len(d) for d, pg in segs[1:]}
print(f'{po}: program $4000-${end:04X} ({len(prog)} bytes loaded, {nblocks} blocks), {free} bytes free below $BF00, '
      f'language card: tables {lc.get(0x0a, 0)}, $E000 code {lc.get(0x15, 0)}, bank 2 code {lc.get(0x2e, 0)}'
      f' ({" ".join(flags)})')
