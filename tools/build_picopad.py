#!/usr/bin/env python3
"""The Picopad builds (docs/port-picopad.md).

  tools/build_picopad.py [--out dir]                       the desktop build: build/picopad/bombernet-picopad
  tools/build_picopad.py --device [--test rec.bnr | --no-net] [--board pico_w] [--bmp title.ppm] [--zip file.zip] [--out dir]
                                                           the device build: build/picopad-dev/bombernet.uf2 (plain),
                                                           build/picopad-dev/GAME/BOMBER.UF2, .TXT (.BMP) for the Picopad
  tools/build_picopad.py --semi [--out dir]                the replay on the device's CPU: build/picopad-semi/bombernet-semi.elf

The desktop build is c/platform/picopad with hw_sdl.c (SDL2, from pkg-config),
the software network device over POSIX sockets (tcp_desk.c, the Wi-Fi's file
from an SD card image, then c/platform/host/tcp_posix.c), the test hooks
(ctl.c); it replays a recording at run time (--replay, tools/picopad_test.py)
and plays network matches (tools/picopad_match.py, tools/crossplay.py).
The device build is the same code with hw_pico.c and the official Pico SDK
($PICO_SDK_PATH, else ~/src/pico-sdk; its picotool from $picotool_DIR, else
~/src/picotool-2.2.0/install/picotool) and arm-none-eabi-gcc, through
c/platform/picopad/CMakeLists.txt, with the network on a board with Wi-Fi
(a *_w board: tcp_lwip.c over the CYW43 and lwIP, the Wi-Fi's name and
password from BOMBER/WIFI.TXT on the SD card); --no-net or --test without it
(--test: a recording compiled in, the result on the UART). The Arm GNU
toolchain from $ARM_GNU, else the PATH. An RP2040
board builds twice: bombernet.uf2, plain (at 10000000h, its own boot2), and
GAME/BOMBER.UF2 for the Picopad's Boot3 loader (linked at 10008000h, the
PPAD header filled in, the loader in front: $PICOPAD_LOADER, else
~/src/picopad-loader/LOADER.UF2, PicoLibSDK's !PicoPad10/LOADER.UF2), with
BOMBER.TXT for the loader's menu and, with --bmp, BOMBER.BMP (its 160 x 120
preview, from a desktop screenshot); --zip: GAME/ with them as one zip (the
release's: tools/set_relay.py writes it again the same way). It prints the flash and RAM each build
takes and fails over the budgets (the flash after the loader; 64 KB of the RAM
kept for the heap and the stacks).
--semi: the core and plat_picopad.c by arm-none-eabi-gcc for the Cortex-M0+
with hw_semi.c (newlib's semihosting; $ARM_GNU too), for qemu-arm -cpu cortex-m0: the
replays' hashes from the device's compiler and CPU (tools/picopad_test.py --arm).
CFLAGS_PICOPAD: more flags (the desktop build)."""
import os, re, shutil, subprocess, sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
C = os.path.join(ROOT, 'c')
arg = lambda n, d=None: sys.argv[sys.argv.index(n) + 1] if n in sys.argv else d
device = '--device' in sys.argv
semi = '--semi' in sys.argv
out = os.path.abspath(arg('--out', os.path.join(ROOT, 'build', 'picopad-dev' if device else 'picopad-semi' if semi else 'picopad')))
os.makedirs(out, exist_ok=True)
CORE = [f'{C}/core/{n}.c' for n in ('bomber', 'netplay', 'data', 'map', 'game', 'input', 'video', 'enemy', 'bomb', 'player')]
jobs = str(min(4, os.cpu_count() or 1))

def run(cmd, **kw):
    r = subprocess.run(['nice', '-n', '19', *cmd], capture_output=True, text=True, **kw)
    if r.returncode: sys.exit(' '.join(cmd[:3]) + '...\n' + r.stdout[-3000:] + r.stderr[-3000:])
    return r

if semi:
    gcc = os.path.join(os.environ['ARM_GNU'], 'bin', 'arm-none-eabi-gcc') if os.environ.get('ARM_GNU') else 'arm-none-eabi-gcc'
    flags = ['-mcpu=cortex-m0plus', '-mthumb', '-O2', '-Wall', '-Wno-main', '-Wno-unused-function', '--specs=rdimon.specs']
    inc = [f'-I{C}/core', f'-I{C}/common', f'-I{C}/platform/picopad', f'-I{C}/platform/amiga']
    src = CORE + [f'{C}/platform/picopad/plat_picopad.c', f'{C}/platform/picopad/hw_semi.c', f'{C}/platform/amiga/tables.c',
                  f'{C}/common/netdev_none.c']
    objs = []
    for s in src:
        o = os.path.join(out, os.path.splitext(os.path.basename(s))[0] + '.o')
        extra = ['-Dmain=bomber_main'] if s.endswith('core/bomber.c') else []
        run([gcc, *flags, *extra, *inc, '-c', s, '-o', o])
        objs.append(o)
    elf = os.path.join(out, 'bombernet-semi.elf')
    run([gcc, *flags, *objs, '-o', elf])
    print(elf)
    sys.exit(0)

if not device:
    sdl = subprocess.run(['pkg-config', '--cflags', '--libs', 'sdl2'], capture_output=True, text=True)
    if sdl.returncode: sys.exit('no SDL2 development files: sudo apt install libsdl2-dev')
    sdl_cflags, sdl_libs = [], []
    for f in sdl.stdout.split(): (sdl_libs if f.startswith('-l') or f.startswith('-L') else sdl_cflags).append(f)
    flags = ['-O2', '-g', '-Wall', '-Wextra', '-Wno-unused-parameter', '-Wno-main', '-Wno-unused-function',
             '-Wno-sign-compare', '-std=gnu99'] + os.environ.get('CFLAGS_PICOPAD', '').split()
    inc = [f'-I{C}/core', f'-I{C}/common', f'-I{C}/platform/picopad', f'-I{C}/platform/amiga']
    src = CORE + [f'{C}/platform/picopad/plat_picopad.c', f'{C}/platform/picopad/hw_sdl.c', f'{C}/platform/amiga/tables.c',
                  f'{C}/common/netdev_soft.c', f'{C}/common/ws.c', f'{C}/platform/host/tcp_posix.c'] + \
          [f'{C}/platform/picopad/{n}' for n in ('ctl.c', 'tcp_desk.c', 'wifi_cfg.c', 'sdfile.c', 'sd_image.c', 'pff/pff.c')]
    inc.append(f'-I{C}/platform/picopad/pff')
    objs = []
    for s in src:
        o = os.path.join(out, os.path.splitext(os.path.basename(s))[0] + '.o')
        extra = ['-Dmain=bomber_main'] if s.endswith('core/bomber.c') else \
                ['-Dtcp_present=posix_tcp_present'] if s.endswith('tcp_posix.c') else []   # (tcp_desk.c's: the Wi-Fi file first)
        r = run(['cc', *flags, *extra, *inc, *sdl_cflags, '-c', s, '-o', o])
        if r.stderr.strip(): print(r.stderr.strip()[-1500:])
        objs.append(o)
    exe = os.path.join(out, 'bombernet-picopad')
    run(['cc', *flags, *objs, '-o', exe, *sdl_libs])
    print(f'{exe}: {os.path.getsize(exe)} bytes')
    sys.exit(0)

# ---- the device ----
sdk = os.environ.get('PICO_SDK_PATH') or os.path.expanduser('~/src/pico-sdk')
if not os.path.exists(os.path.join(sdk, 'pico_sdk_init.cmake')): sys.exit(f'no Pico SDK in {sdk}')
env = dict(os.environ, PICO_SDK_PATH=sdk)
if os.environ.get('ARM_GNU'):                                    # the Arm GNU toolchain unpacked there (CI: toolchains.env)
    env['PICO_TOOLCHAIN_PATH'] = os.environ['ARM_GNU']
    env['PATH'] = os.path.join(os.environ['ARM_GNU'], 'bin') + ':' + env['PATH']
if not shutil.which('arm-none-eabi-gcc', path=env['PATH']): sys.exit('no arm-none-eabi-gcc on the PATH (or $ARM_GNU)')
pt = os.path.expanduser('~/src/picotool-2.2.0/install/picotool')   # the SDK's picotool, built without USB (docs/port-picopad.md)
if 'picotool_DIR' not in env and os.path.isdir(pt): env['picotool_DIR'] = pt
board = arg('--board', 'pico_w')
rp2040 = not board.startswith('pico2')
gen = os.path.join(out, 'gen')
os.makedirs(gen, exist_ok=True)
test = arg('--test')
net = board.endswith('_w') and not test and '--no-net' not in sys.argv   # the network: a board with Wi-Fi, not a replay
if test:
    data = open(test, 'rb').read()
    if not 16 <= len(data) <= 0xffff or data[:4] != b'BNR1': sys.exit(f'{test}: not a recording, or over 65535 bytes (REC_LEN is 16-bit)')
    with open(os.path.join(gen, 'rec_data.h'), 'w') as f:
        f.write(f'#define REC_LEN {len(data)}u\nstatic const uint8_t rec[REC_LEN] = {{\n')
        for i in range(0, len(data), 24): f.write('  ' + ', '.join(str(b) for b in data[i:i + 24]) + ',\n')
        f.write('};\n')

# The Picopad's Boot3 loader (PicoLibSDK, Readme "Boot3 loader"; Pajenicko's arduino/template does the same for
# arduino-pico): the loader holds the first 32 KB of flash and the configuration the last 4 KB, 32 bytes of RAM at
# 20041000h are its own; an application starts at 10008000h without a boot2: a vector table and the "PPAD" header
# at word 48 (boot3_header.c's, before the SDK's own table). The linker script: the SDK's memmap_default.ld so
# changed (an RP2040 only: the RP2350's loader is 64 KB and is not done yet).
BOOT3_ORG, LOADER_SIZE = 0x10008000, 0x8000
boot3_ld = None
if rp2040:
    ld = open(os.path.join(sdk, 'src', 'rp2_common', 'pico_crt0', 'rp2040', 'memmap_default.ld')).read()
    subs = [('INCLUDE "pico_flash_region.ld"', 'FLASH(rx) : ORIGIN = 0x10008000, LENGTH = 2048k - 32k - 4k'),
            ('SCRATCH_Y(rwx) : ORIGIN = 0x20041000, LENGTH = 4k', 'SCRATCH_Y(rwx) : ORIGIN = 0x20041020, LENGTH = 4k - 32'),
            ('__logical_binary_start = .;\n        KEEP (*(.vectors))', '__picopad_start = .;\n        KEEP (*(.picopad_vectors))\n        __logical_binary_start = .;\n        KEEP (*(.vectors))')]
    for a, b in subs:
        if ld.count(a) != 1: sys.exit(f'the SDK\'s memmap_default.ld: no single "{a}" (another SDK version?)')
        ld = ld.replace(a, b)
    ld, n = re.subn(r'\.boot2 : \{.*?\} > FLASH\s*ASSERT\(__boot2_end__ - __boot2_start__ == 256,\s*"[^"]*"\)',
                    '/DISCARD/ : { *(.boot2) }   /* the loader set up the flash */', ld, flags=re.S)
    if n != 1: sys.exit("the SDK's memmap_default.ld: its .boot2 section not found")
    ld = ld.replace('ASSERT( __binary_info_header_end', 'ASSERT(__picopad_start == 0x10008000 && __logical_binary_start == __picopad_start + 51 * 4, "boot3_header.c\'s table must come first")\n    ASSERT( __binary_info_header_end', 1)
    boot3_ld = os.path.join(gen, 'memmap_boot3.ld')
    open(boot3_ld, 'w').write(ld)

run(['cmake', '-S', f'{C}/platform/picopad', '-B', out, f'-DPICO_BOARD={board}', f'-DBOMBERNET_C={C}',
     f'-DBOMBERNET_GEN={gen}', f'-DBOMBERNET_REPLAY={"ON" if test else "OFF"}',
     f'-DBOMBERNET_WIFI={"ON" if net else "OFF"}', f'-DBOMBERNET_BOOT3_LD={boot3_ld or ""}',
     '-DCMAKE_BUILD_TYPE=Release'], env=env)
run(['cmake', '--build', out, '-j', jobs], env=env)

# the budgets: the flash after the loader (or the whole of it), the static RAM with 64 KB kept for the heap and stacks
FLASH_MAX = (2048 - 32 - 4) * 1024 if rp2040 else (4096 - 4) * 1024
RAM_MAX = (264 - 64) * 1024 if rp2040 else (520 - 64) * 1024
def sizes(elf):
    sz = subprocess.run(['arm-none-eabi-size', '-A', elf], capture_output=True, text=True, env=env).stdout
    sec = {m.group(1): (int(m.group(2)), int(m.group(3))) for m in re.finditer(r'^(\.\S+)\s+(\d+)\s+(\d+)', sz, re.M)}
    flash = sum(s for n, (s, a) in sec.items() if 0x10000000 <= a < 0x20000000) + \
            sum(sec.get(n, (0, 0))[0] for n in ('.data', '.ram_vector_table', '.time_critical'))   # copied from flash
    ram = sum(s for n, (s, a) in sec.items() if 0x20000000 <= a < 0x30000000 and n not in ('.heap', '.stack_dummy', '.stack1_dummy', '.flash_end'))
    return flash, ram
over = False
for t in ['bombernet'] + (['bombernet_boot3'] if boot3_ld else []):
    flash, ram = sizes(os.path.join(out, t + '.elf'))
    ok = flash <= FLASH_MAX and ram <= RAM_MAX
    over |= not ok
    print(f'{out}/{t}.elf: flash {flash} bytes of {FLASH_MAX} ({FLASH_MAX - flash:+d}), static RAM {ram} of {RAM_MAX} ({RAM_MAX - ram:+d})'
          + ('' if ok else '  OVER BUDGET'))
print(f'{out}/bombernet.uf2: {os.path.getsize(os.path.join(out, "bombernet.uf2"))} bytes (plain: BOOTSEL, a bare Pico W)')

def crc32_mpeg2(data):                           # the loader's CRC (Pajenicko's copy_build.py; checked against PicoLibSDK's GAME/ANTS.UF2)
    c = 0xffffffff
    for b in data:
        c ^= b << 24
        for _ in range(8): c = ((c << 1) ^ 0x04c11db7 if c & 0x80000000 else c << 1) & 0xffffffff
    return c

def uf2_blocks(blobs, family=0xe48bff56):       # [(address, bytes)] in 256-byte payloads, numbered
    pay = [(a + i, d[i:i + 256]) for a, d in blobs for i in range(0, len(d), 256)]
    return b''.join(struct.pack('<8I', 0x0a324655, 0x9e5d5157, 0x2000, a, 256, n, len(pay), family) +
                    p.ljust(476, b'\0') + struct.pack('<I', 0x0ab16f30) for n, (a, p) in enumerate(pay))

if boot3_ld:
    import struct
    loader = os.environ.get('PICOPAD_LOADER') or os.path.expanduser('~/src/picopad-loader/LOADER.UF2')
    if not os.path.exists(loader): sys.exit(f'no Picopad loader at {loader} (PicoLibSDK\'s !PicoPad10/LOADER.UF2; $PICOPAD_LOADER)')
    lu = open(loader, 'rb').read()
    lmem = bytearray(LOADER_SIZE)                # the loader's image, 10000000h..10008000h, zeros after it (as Pajenicko's copy_build.py)
    nblocks = len(lu) // 512
    if not nblocks or len(lu) % 512: sys.exit(f'{loader}: not whole UF2 blocks (a partial download?)')
    for i in range(0, len(lu), 512):
        m0, m1, flags, a, n, bno, total = struct.unpack('<7I', lu[i:i + 28])
        if m0 != 0x0a324655 or not 0x10000000 <= a < 0x10000000 + LOADER_SIZE: sys.exit(f'{loader}: not the RP2040 loader')
        if bno != i // 512 or total != nblocks or struct.unpack('<I', lu[i + 508:i + 512])[0] != 0x0ab16f30:
            sys.exit(f'{loader}: block {i // 512} of {nblocks} says {bno} of {total} (truncated?)')
        lmem[a - 0x10000000:a - 0x10000000 + n] = lu[i + 32:i + 32 + n]
    binf = os.path.join(out, 'bombernet_boot3.bin')
    run(['arm-none-eabi-objcopy', '-O', 'binary', os.path.join(out, 'bombernet_boot3.elf'), binf], env=env)
    app = bytearray(open(binf, 'rb').read())
    if struct.unpack('<3I', app[48 * 4:51 * 4]) != (0x44415050, 0x01234567, 0x89abcdef): sys.exit('bombernet_boot3.bin: no PPAD header at word 48')
    length = len(app) - 51 * 4
    app[49 * 4:51 * 4] = struct.pack('<2I', length, crc32_mpeg2(app[51 * 4:]))
    pkg = os.path.join(out, 'GAME')                # the SD card's folder: copy it to the card's root
    os.makedirs(pkg, exist_ok=True)
    open(os.path.join(pkg, 'BOMBER.UF2'), 'wb').write(uf2_blocks([(0x10000000, bytes(lmem)), (BOOT3_ORG, bytes(app))]))
    shutil.copy(os.path.join(C, 'platform', 'picopad', 'BOMBER.TXT'), pkg)
    print(f'{pkg}/BOMBER.UF2: {os.path.getsize(os.path.join(pkg, "BOMBER.UF2"))} bytes (the loader and the game: the SD card or BOOTSEL), '
          f'application {length} bytes, CRC {crc32_mpeg2(app[51 * 4:]):08x}')
    shot = arg('--bmp')                            # the loader's preview: 160 x 120 RGB565 of a 320 x 240 PPM (tools/picopad_test.py --shots)
    if shot:
        d = open(shot, 'rb').read()
        hdr = d.split(b'\n', 3)
        if hdr[0] != b'P6' or hdr[1] != b'320 240' or hdr[2] != b'255': sys.exit(f'{shot}: not a 320 x 240 PPM')
        px = bytearray(hdr[3])
        px[:20 * 320 * 3] = bytes(20 * 320 * 3)   # the top band black: the Wi-Fi's line there is the screenshot's, not the game's
        bmp = bytearray()
        for y in range(0, 240, 2):
            for x in range(0, 320, 2):
                q = [px[((y + j) * 320 + x + i) * 3 + k] for k in range(3) for j in (0, 1) for i in (0, 1)]   # 2 x 2 averaged
                r, g, b = (sum(q[k * 4:k * 4 + 4]) // 4 for k in range(3))
                bmp += struct.pack('<H', (r >> 3) << 11 | (g >> 2) << 5 | b >> 3)
        bmp += b'\0\0'                            # (LOADER.BMP's 2 bytes after the pixels: its image size 38402)
        head = struct.pack('<2sIHHI', b'BM', 70 + len(bmp), 0, 0, 70) + struct.pack('<IiiHHIIiiII', 56, 160, -120, 1, 16, 3, len(bmp), 2834, 2834, 0, 0) \
            + struct.pack('<4I', 0xf800, 0x07e0, 0x001f, 0)   # as PicoLibSDK's LOADER.BMP: V3 header, top-down, the 565 masks
        open(os.path.join(pkg, 'BOMBER.BMP'), 'wb').write(head + bmp)
        print(f'{pkg}/BOMBER.BMP')
    zp = arg('--zip')
    if zp:
        sys.path.insert(0, os.path.join(ROOT, 'tools'))
        import set_relay
        names = ['BOMBER.UF2', 'BOMBER.TXT'] + (['BOMBER.BMP'] if shot else [])
        set_relay.write_zip(zp, [(f'GAME/{n}', open(os.path.join(pkg, n), 'rb').read()) for n in names])
        print(f'{zp}: {os.path.getsize(zp)} bytes ({", ".join(names)} in GAME/)')
sys.exit(1 if over else 0)
