#!/usr/bin/env python3
"""The Picopad's desktop build (tools/build_picopad.py): every recording replayed headless, every state
hash checked against it; --shots: also the title and a deathmatch as PNGs in build/picopad/shots.
--arm: the replays by the device's compiler for its CPU instead (build_picopad.py --semi, in qemu-arm
-cpu cortex-m0, $QEMU_ARM or qemu-arm-static / qemu-arm from the PATH).

  tools/picopad_test.py [--shots | --arm] [recordings ...]   default tests/recordings/*.bnr"""
import glob, os, subprocess, sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
EXE = os.path.join(ROOT, 'build', 'picopad', 'bombernet-picopad')
args = [a for a in sys.argv[1:] if a not in ('--shots', '--arm')]
arm = '--arm' in sys.argv
if arm:
    import shutil
    qemu = os.environ.get('QEMU_ARM') or shutil.which('qemu-arm-static') or shutil.which('qemu-arm')
    if not qemu: sys.exit('no qemu-arm: sudo apt install qemu-user-static')
    cmd = lambda r: [qemu, '-cpu', 'cortex-m0', os.path.join(ROOT, 'build', 'picopad-semi', 'bombernet-semi.elf'), r]
else: cmd = lambda r: [EXE, '--headless', '--replay', r]
b = subprocess.run([sys.executable, os.path.join(ROOT, 'tools', 'build_picopad.py')] + (['--semi'] if arm else []), capture_output=True, text=True)
if b.returncode: sys.exit('build failed: ' + b.stdout[-1500:] + b.stderr[-1500:])
env = {k: v for k, v in os.environ.items() if k not in ('DISPLAY', 'WAYLAND_DISPLAY')}   # never a window
fails = 0
recs = args or sorted(glob.glob(os.path.join(ROOT, 'tests', 'recordings', '*.bnr')))
if not recs: sys.exit('no recordings to replay')
for r in recs:
    t = subprocess.run(cmd(r), capture_output=True, text=True, timeout=300, env=env)
    print(f'{os.path.basename(r):28} {t.stdout.strip() or t.stderr.strip()[-300:]}')
    fails += t.returncode != 0
if '--shots' in sys.argv and not arm:
    from PIL import Image
    import shutil
    d = os.path.join(ROOT, 'build', 'picopad', 'shots')
    shutil.rmtree(d, ignore_errors=True)                 # fresh: no earlier run's picture taken for this one's
    os.makedirs(d)
    runs = [(['--shot', f'40:{d}/title.ppm', '--exit', '40'], 'title'),   # 40 title frames: the menu drawn
            (['--replay', os.path.join(ROOT, 'tests', 'recordings', 'dm4.bnr'), '--shot', f'300:{d}/dm4.ppm'], 'dm4')]
    for a, n in runs:
        t = subprocess.run([EXE, '--headless', *a], capture_output=True, text=True, timeout=300, env=env)
        if t.returncode or not os.path.exists(f'{d}/{n}.ppm'):
            print(f'{n}: no screenshot (exit {t.returncode}) {t.stderr.strip()[-300:]}'); fails += 1; continue
        Image.open(f'{d}/{n}.ppm').save(f'{d}/{n}.png')   # (title.ppm: the loader's preview, build_picopad.py --bmp)
        print(f'{d}/{n}.png')
sys.exit(1 if fails else 0)
