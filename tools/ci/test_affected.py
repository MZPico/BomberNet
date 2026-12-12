#!/usr/bin/env python3
"""tools/ci/affected.py's rules: which files touch which platforms, and the jobs that then run."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from affected import ALL, JOBS, plan, touched_by, touches

ok = True


def check(what, got, want):
    global ok
    if got != want:
        print(f'FAIL {what}: {got} != {want}'); ok = False


def runs(files):
    """every job that runs, as workflow.job or workflow.job:entry"""
    t = touched_by(files); r = set()
    for wf in JOBS:
        for job, v in plan(wf, t).items():
            if isinstance(v, dict): r |= {f'{wf}.{job}:{list(e.values())[0]}' for e in v['include']}
            elif v: r.add(f'{wf}.{job}')
    return r


every = runs(['c/core/game.c'])
check('docs touch nothing', touched_by(['docs/roadmap.md', 'README.md', '.github/ISSUE_TEMPLATE/x.yml', 'LICENSE']), set())
check('docs run nothing', runs(['docs/setup/README.md']), set())
for shared in ['c/core/game.c', 'c/common/ws.c', 'c/CMakeLists.txt', 'relay/relay.py', 'tests/recordings/dm4.bnr',
               '.github/workflows/build.yml', 'tools/ci/affected.py', 'tools/ci/toolchains.env', 'tools/check_sizes.py',
               'something/new.c']:
    check(f'{shared} touches all', touches(shared), ALL)
check('everything is every job', len(every), sum(len(v) if isinstance(v, list) else 1 for wf in JOBS.values() for v in wf.values()))
check('Spectrum', runs(['c/platform/zx/plat_zx.c']), {
    'build.z80:ZX Spectrum 48K', 'build.z80:ZX Spectrum 128K', 'test.z80',
    'emulators.mz:mz zx', 'emulators.mz:zx mz', 'emulators.mz:cpc zx'})
check('Amiga', runs(['c/platform/amiga/plat_amiga.c', 'tools/amiga_match.py']), {'build.amiga', 'emulators.amiga'})
check('ST', runs(['c/platform/atarist/plat_st.c']), {'build.st', 'emulators.st'})
check('Z80 shared code', runs(['c/cpu/z80/loops.c']), {
    'build.z80:MZ-800', 'build.z80:ZX Spectrum 48K', 'build.z80:ZX Spectrum 128K', 'build.z80:Amstrad CPC', 'test.z80',
    'emulators.mz:replays and a match', 'emulators.mz:mz zx', 'emulators.mz:zx mz', 'emulators.mz:mz cpc', 'emulators.mz:cpc zx'})
check('6502 shared code', runs(['c/cpu/6502/loops.s']), {
    'build.mos:Atari XL/XE', 'build.mos:Commodore 64', 'emulators.atari', 'emulators.c64'})
check('browser', runs(['c/platform/web/plat_web.c']), {
    'build.web', 'test.web', 'emulators.web', 'emulators.cross:web pc', 'emulators.cross:pc web'})
check('a Spectrum tool', touches('tools/zxemu.py'), {'zx'})
check('the Next bench patch', touches('tools/ci/zesarux-uartbridge.patch'), {'zx'})
check('cross-play', touches('tools/crossplay.py'), {'mz', 'zx', 'cpc', 'web', 'pc'})
check('host', runs(['c/platform/host/sim.c']), {'build.host', 'test.portable', 'test.relay'})
check('docs beside code', runs(['docs/port-amiga.md', 'c/platform/amiga/plat_amiga.c']), {'build.amiga', 'emulators.amiga'})
print('affected: ok' if ok else 'affected: FAILED')
sys.exit(0 if ok else 1)
