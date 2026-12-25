#!/usr/bin/env python3
"""The Picopad builds (docs/port-picopad.md).

  tools/build_picopad.py [--out dir]                       the desktop build: build/picopad/bombernet-picopad
  tools/build_picopad.py --device [--test rec.bnr] [--board pico_w] [--wifi] [--out dir]
                                                           the device build: build/picopad-dev/bombernet.uf2, .elf
  tools/build_picopad.py --semi [--out dir]                the replay on the device's CPU: build/picopad-semi/bombernet-semi.elf

The desktop build is c/platform/picopad with hw_sdl.c (SDL2, from pkg-config),
the software network device over POSIX sockets (c/platform/host/tcp_posix.c);
it replays a recording at run time (--replay, tools/picopad_test.py).
The device build is the same code with hw_pico.c and the official Pico SDK
($PICO_SDK_PATH, else ~/src/pico-sdk; its picotool from $picotool_DIR, else
~/src/picotool-2.2.0/install/picotool) and arm-none-eabi-gcc, through
c/platform/picopad/CMakeLists.txt; --test compiles a recording in (the
result on the UART); --wifi the network (tcp_lwip.c over the CYW43 and lwIP;
provisional: the Wi-Fi's name and password from $WIFI_SSID, $WIFI_PASSWORD,
compiled in). It prints the flash and RAM the build takes.
--semi: the core and plat_picopad.c by arm-none-eabi-gcc for the Cortex-M0+
with hw_semi.c (newlib's semihosting), for qemu-arm -cpu cortex-m0: the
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
    flags = ['-mcpu=cortex-m0plus', '-mthumb', '-O2', '-Wall', '-Wno-main', '-Wno-unused-function', '--specs=rdimon.specs']
    inc = [f'-I{C}/core', f'-I{C}/common', f'-I{C}/platform/picopad', f'-I{C}/platform/amiga']
    src = CORE + [f'{C}/platform/picopad/plat_picopad.c', f'{C}/platform/picopad/hw_semi.c', f'{C}/platform/amiga/tables.c',
                  f'{C}/common/netdev_none.c']
    objs = []
    for s in src:
        o = os.path.join(out, os.path.splitext(os.path.basename(s))[0] + '.o')
        extra = ['-Dmain=bomber_main'] if s.endswith('core/bomber.c') else []
        run(['arm-none-eabi-gcc', *flags, *extra, *inc, '-c', s, '-o', o])
        objs.append(o)
    elf = os.path.join(out, 'bombernet-semi.elf')
    run(['arm-none-eabi-gcc', *flags, *objs, '-o', elf])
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
                  f'{C}/common/netdev_soft.c', f'{C}/common/ws.c', f'{C}/platform/host/tcp_posix.c']
    objs = []
    for s in src:
        o = os.path.join(out, os.path.splitext(os.path.basename(s))[0] + '.o')
        extra = ['-Dmain=bomber_main'] if s.endswith('core/bomber.c') else []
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
if not shutil.which('arm-none-eabi-gcc'): sys.exit('no arm-none-eabi-gcc on the PATH')
gen = os.path.join(out, 'gen')
os.makedirs(gen, exist_ok=True)
test = arg('--test')
if test:
    data = open(test, 'rb').read()
    with open(os.path.join(gen, 'rec_data.h'), 'w') as f:
        f.write(f'#define REC_LEN {len(data)}u\nstatic const uint8_t rec[REC_LEN] = {{\n')
        for i in range(0, len(data), 24): f.write('  ' + ', '.join(str(b) for b in data[i:i + 24]) + ',\n')
        f.write('};\n')
env = dict(os.environ, PICO_SDK_PATH=sdk)
pt = os.path.expanduser('~/src/picotool-2.2.0/install/picotool')   # the SDK's picotool, built without USB (docs/port-picopad.md)
if 'picotool_DIR' not in env and os.path.isdir(pt): env['picotool_DIR'] = pt
run(['cmake', '-S', f'{C}/platform/picopad', '-B', out, f'-DPICO_BOARD={arg("--board", "pico_w")}', f'-DBOMBERNET_C={C}',
     f'-DBOMBERNET_GEN={gen}', f'-DBOMBERNET_REPLAY={"ON" if test else "OFF"}',
     f'-DBOMBERNET_WIFI={"ON" if "--wifi" in sys.argv else "OFF"}', f'-DWIFI_SSID={os.environ.get("WIFI_SSID", "")}',
     f'-DWIFI_PASSWORD={os.environ.get("WIFI_PASSWORD", "")}', '-DCMAKE_BUILD_TYPE=Release'], env=env)
run(['cmake', '--build', out, '-j', jobs], env=env)
elf = os.path.join(out, 'bombernet.elf')
sz = subprocess.run(['arm-none-eabi-size', '-A', elf], capture_output=True, text=True).stdout
sec = {m.group(1): (int(m.group(2)), int(m.group(3))) for m in re.finditer(r'^(\.\S+)\s+(\d+)\s+(\d+)', sz, re.M)}
flash = sum(s for n, (s, a) in sec.items() if 0x10000000 <= a < 0x20000000) + \
        sum(sec.get(n, (0, 0))[0] for n in ('.data', '.ram_vector_table', '.time_critical'))   # copied from flash
ram = sum(s for n, (s, a) in sec.items() if 0x20000000 <= a < 0x30000000 and n not in ('.heap', '.stack_dummy', '.stack1_dummy', '.flash_end'))
print(f'{elf}: flash {flash} bytes, RAM {ram} bytes (static, without the heap and the stacks)')
print(f'{os.path.join(out, "bombernet.uf2")}: {os.path.getsize(os.path.join(out, "bombernet.uf2"))} bytes')
