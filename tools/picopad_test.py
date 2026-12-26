#!/usr/bin/env python3
"""The Picopad's desktop build (tools/build_picopad.py): every recording replayed headless, every state
hash checked against it; --shots: also the title and a deathmatch as PNGs in build/picopad/shots.
--arm: the replays by the device's compiler for its CPU instead (build_picopad.py --semi, in qemu-arm
-cpu cortex-m0, $QEMU_ARM or qemu-arm-static / qemu-arm from the PATH).
--unit: instead, the Wi-Fi file: its parser (c/platform/picopad/wifi_cfg_test.c: awkward names, CRLF, a BOM,
too long, missing) and the desktop build with SD card images (mtools): no card, no file, a bad file, a failed
join leave the NETWORK row NONE; a good file (CRLF, a BOM) gives the network.

  tools/picopad_test.py [--shots | --arm | --unit] [recordings ...]   default tests/recordings/*.bnr"""
import glob, os, subprocess, sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
EXE = os.path.join(ROOT, 'build', 'picopad', 'bombernet-picopad')
args = [a for a in sys.argv[1:] if a not in ('--shots', '--arm', '--unit')]
arm = '--arm' in sys.argv
if arm:
    import shutil
    qemu = os.environ.get('QEMU_ARM') or shutil.which('qemu-arm-static') or shutil.which('qemu-arm')
    if not qemu: sys.exit('no qemu-arm: sudo apt install qemu-user-static')
    cmd = lambda r: [qemu, '-cpu', 'cortex-m0', os.path.join(ROOT, 'build', 'picopad-semi', 'bombernet-semi.elf'), r]
else: cmd = lambda r: [EXE, '--headless', '--replay', r]
if os.environ.get('PICOPAD_PREBUILT') != '1':              # (tools/ci/test_picopad.sh: built once, before its tasks run)
    b = subprocess.run([sys.executable, os.path.join(ROOT, 'tools', 'build_picopad.py')] + (['--semi'] if arm else []), capture_output=True, text=True)
    if b.returncode: sys.exit('build failed: ' + b.stdout[-1500:] + b.stderr[-1500:])
env = {k: v for k, v in os.environ.items() if k not in ('DISPLAY', 'WAYLAND_DISPLAY')}   # never a window
fails = 0
if '--unit' in sys.argv:
    import tempfile, time
    sys.path.insert(0, os.path.join(ROOT, 'tools'))
    import picopad_ctl
    pp = os.path.join(ROOT, 'c', 'platform', 'picopad')
    d = tempfile.mkdtemp(prefix='picopad_unit_', dir=os.path.join(ROOT, 'build'))
    exe = os.path.join(d, 'wifi_cfg_test')
    c = subprocess.run(['cc', '-std=c99', '-Wall', '-Wextra', '-Werror', '-DWIFI_CFG_TEST', f'-I{pp}', f'{pp}/wifi_cfg.c', f'{pp}/wifi_cfg_test.c', '-o', exe],
                       capture_output=True, text=True)
    if c.returncode: sys.exit('wifi_cfg_test: ' + c.stderr[-1500:])
    t = subprocess.run([exe], capture_output=True, text=True)
    print(t.stdout.strip()); fails += t.returncode != 0
    # (the card, its file, PICOPAD_SD_FAIL_AFTER: reads after the nth fail; wifi_cfg.h's result, the network)
    OK, NO_CARD, NO_FAT, READ_ERR, NO_FILE, NO_NAME, NAME_LONG, PASS_SHORT, PASS_LONG, BAD_BYTE = range(10)
    good = b'Net\nsecretpass\n'
    cases = [('no card', None, None, NO_CARD, 0), ('a card without FAT (exFAT, unformatted)', 'raw', None, NO_FAT, 0),
             ('a damaged boot sector (0 sectors a cluster)', 'spc0', None, NO_FAT, 0),
             ('a read error finding the file', good, 3, READ_ERR, 0), ('a read error reading it', good, 8, READ_ERR, 0),
             ('no file', 'none', None, NO_FILE, 0), ('an empty file', b'', None, NO_NAME, 0),
             ('a 7-character password', b'Net\nshort12'[:11], None, PASS_SHORT, 0),
             ('a failed join', b'NOJOIN here\nsecret123\n', None, OK, 0),
             ('a good file, a BOM, CRLF', b'\xef\xbb\xbfMy Net \r\n pass word \r\n', None, OK, 1),
             ('a CR as the last byte', b'Net\r\nsecretpass\r', None, OK, 1), ('an open network', b'Cafe\n', None, OK, 1)]
    for what, text, fail, want_state, want in cases:
        img = None if text is None else picopad_ctl.card(os.path.join(d, 'card.img'), None if text == 'none' else good if text == 'spc0' else
                                                         None if text == 'raw' else text)
        if text == 'raw': open(img, 'wb').write(bytes(1024 * 1024))   # (no file system on it)
        if text == 'spc0':                               # (the boot sector's sectors per cluster, byte 13: 0)
            with open(img, 'r+b') as f: f.seek(13); f.write(b'\0')
        m = picopad_ctl.Picopad(card=img, relay='127.0.0.1:1', env={'PICOPAD_SD_FAIL_AFTER': str(fail)} if fail is not None else None)
        try:
            for _ in range(50):                      # (net_detect is before the title: wait until the title runs)
                if m.rd('title_mode')[0] == 1: break
                time.sleep(0.1)
            got, state = m.rd('net_device')[0], m.rd('wifi_state')[0]
        finally: m.close()
        ok = (got != 0) == bool(want) and state == want_state
        print(f'{"ok:  " if ok else "FAIL:"} the card: {what}: the network {"there" if got else "NONE"} (the file: {state})')
        fails += not ok
    import shutil; shutil.rmtree(d, ignore_errors=True)
    sys.exit(1 if fails else 0)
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
