#!/usr/bin/env python3
"""The Apple II build (llvm-mos, the apple2 target's compiler and library, our
own link script): build/apple2/bomber.po, a self-booting ProDOS-order disk
image (docs/port-apple2.md).

  tools/build_apple2.py [--test] [-O2|-Os]

The image: block 0 the boot block (c/platform/apple2/boot.s), which loads the
program from block 1 on to $4000 through the boot device's block driver and
starts it; 800 KB (1600 blocks): a block device (FujiNet, a hard disk card,
AppleWin), not a 5.25" Disk II floppy.
--test: APPLE2_TEST, a recording replayed with its hashes checked and its
frames timed (tools/apple2_test.py writes the recording into auxiliary memory).
CFLAGS_APPLE2: more compiler flags (-DTEST_HASH_OFF: a standalone game).
LLVM_MOS: the SDK (default ~/src/llvm-mos-dl/llvm-mos)."""
import os, re, subprocess, sys

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
SDK = os.environ.get('LLVM_MOS', os.path.expanduser('~/src/llvm-mos-dl/llvm-mos'))
out = os.path.join(ROOT, 'build', 'apple2'); os.makedirs(out, exist_ok=True)
opts = [a for a in sys.argv[1:] if a.startswith('-O')] or ['-Os']
# -finstrument-function-entry-bare: every function of the game polls the vertical blank (apple2.s, a2_poll as
# __cyg_profile_func_enter_bare): the logic has no other place where a TV field's blank could be seen
flags = list(opts) + ['-finstrument-function-entry-bare'] + os.environ.get('CFLAGS_APPLE2', '').split()
if '--test' in sys.argv: flags.append('-DAPPLE2_TEST')
c = os.path.join(ROOT, 'c')
p = f'{c}/platform/apple2'
HOT = os.environ.get('A2_HOT', 'game enemy bomb player').split()   # the game's busiest code at -O2 (time over room)
src = [f'{c}/core/{n}.c' for n in ('bomber', 'netplay', 'data', 'map', 'game', 'input', 'video', 'enemy', 'bomb', 'player') if n not in HOT]
src += [f'{p}/plat_apple2.c', f'{p}/tables.c', f'{p}/apple2.s', f'{c}/common/netdev_none.c']
inc = [f'-I{c}/core', f'-I{c}/common', f'-I{p}']
CC = f'{SDK}/bin/mos-apple2-clang'
name = 'bomber_test' if '--test' in sys.argv else 'bomber'
lo = os.path.join(out, 'loops.o')         # the 6502 loops, their long ones polling the vertical blank (CPU_POLL)
r = subprocess.run([CC, '-c', '-Wa,--defsym,CPU_POLL=1', f'{c}/cpu/6502/loops.s', '-o', lo], capture_output=True, text=True)
if r.returncode: sys.exit(r.stderr[-4000:])
src.append(lo)
for n in HOT:                             # (LTO objects still: compiled at -O2, linked with the rest)
    ho = os.path.join(out, f'hot_{n}.o')
    r = subprocess.run([CC, *[f for f in flags if not f.startswith('-O')], '-O2', *inc, '-c', f'{c}/core/{n}.c', '-o', ho], capture_output=True, text=True)
    if r.returncode: sys.exit(r.stderr[-4000:])
    src.append(ho)
mo = os.path.join(out, 'mem_apple2.o')    # the library's memcpy, memset: a plain object (LTO and libcalls do not mix)
r = subprocess.run([CC, *flags, '-fno-lto', *inc, '-c', f'{p}/mem_apple2.c', '-o', mo], capture_output=True, text=True)
if r.returncode: sys.exit(r.stderr[-4000:])
src.append(mo)
elf = os.path.join(out, name + '.elf'); binf = os.path.join(out, name + '.bin')
r = subprocess.run([CC, *flags, *inc, *src, '-o', binf, '-Wl,--gc-sections', '-Wl,--wrap=composite_frame', '-Wl,--wrap=mark_tile', '-Wl,--wrap=mark_blast', '-Wl,--wrap=mark_rows', '-T', f'{p}/apple2.ld', '-Wl,--Map=' + os.path.join(out, name + '.map')],
                   capture_output=True, text=True)
if r.returncode: sys.exit(r.stderr[-4000:])
os.replace(binf + '.elf', elf) if os.path.exists(binf + '.elf') else None
nm = subprocess.run([f'{SDK}/bin/llvm-nm', elf], capture_output=True, text=True).stdout
sym = lambda n: int(re.search(r'^([0-9a-f]+) \w ' + re.escape(n) + '$', nm, re.M).group(1), 16)
end, low_end = sym('__heap_start'), sym('a2_planes') + 4096
LIMIT = 0xbf00                              # llvm-mos's start-up code writes $BF00-$BFFF (ProDOS's global page)
if end > LIMIT: sys.exit(f'the program ends at ${end:04X}, over its limit ${LIMIT:04X}')
prog = open(binf, 'rb').read()
nblocks = (len(prog) + 511) // 512
# the boot block, its block count and load address patched (boot.s: $0804, $0805)
bo = os.path.join(out, 'boot.o'); bb = os.path.join(out, 'boot.bin')
subprocess.run([f'{SDK}/bin/clang', '--target=mos', '-c', f'{p}/boot.s', '-o', bo], check=True)
subprocess.run([f'{SDK}/bin/ld.lld', '--image-base=0', '-Ttext=0x800', '--oformat=binary', bo, '-o', bb], check=True)
boot = bytearray(open(bb, 'rb').read())
assert len(boot) <= 512 and nblocks < 256
boot[4] = nblocks; boot[5:7] = (0x4000).to_bytes(2, 'little')
img = bytearray(1600 * 512)              # 800 KB: a block device (3.5", SmartPort), not a 5.25" Disk II floppy
img[:len(boot)] = boot
img[512:512 + len(prog)] = prog
po = os.path.join(out, name + '.po')
open(po, 'wb').write(img)
free = LIMIT - end
print(f'{po}: program $4000-${end:04X} ({len(prog)} bytes loaded, {nblocks} blocks), {free} bytes free below $BF00'
      f' ({" ".join(flags)})')
