#!/usr/bin/env python3
"""tools/ci/affected.py's rules: which files touch which platforms, and the jobs that then run."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from affected import ALL, JOBS, plan, touched_by, touches, without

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
cross_all = {'emulators.cross:web pc', 'emulators.cross:pc web', 'emulators.mz:mz zx', 'emulators.mz:zx mz',
             'emulators.mz:mz cpc', 'emulators.mz:cpc zx'}
check('docs touch nothing', touched_by(['docs/roadmap.md', 'README.md', '.github/ISSUE_TEMPLATE/x.yml', 'LICENSE']), set())
check('docs run nothing', runs(['docs/setup/README.md']), set())
for shared in ['c/core/game.c', 'c/common/ws.c', 'c/CMakeLists.txt', 'relay/relay.py', 'tests/recordings/dm4.bnr',
               '.github/workflows/build.yml', 'tools/ci/affected.py', 'tools/ci/toolchains.env', 'tools/check_sizes.py',
               'something/new.c']:
    check(f'{shared} touches all', touches(shared), ALL)
check('everything is every job', len(every), sum(len(v) if isinstance(v, list) else 1 for wf in JOBS.values() for v in wf.values()))
check('Spectrum', runs(['c/platform/zx/plat_zx.c']), {
    'build.lint', 'build.z80:ZX Spectrum 48K', 'build.z80:ZX Spectrum 128K', 'test.z80',
    'emulators.mz:mz zx', 'emulators.mz:zx mz', 'emulators.mz:cpc zx'})
check('Amiga', runs(['c/platform/amiga/plat_amiga.c', 'tools/amiga_match.py']), {'build.amiga', 'emulators.amiga'})
check('ST', runs(['c/platform/atarist/plat_st.c']), {'build.st', 'emulators.st'})
check('Z80 shared code', runs(['c/cpu/z80/loops.c']), {
    'build.lint', 'build.z80:MZ-800', 'build.z80:ZX Spectrum 48K', 'build.z80:ZX Spectrum 128K', 'build.z80:Amstrad CPC', 'test.z80',
    'emulators.mz:replays and a match', 'emulators.mz:mz zx', 'emulators.mz:zx mz', 'emulators.mz:mz cpc', 'emulators.mz:cpc zx'})
check('6502 shared code', runs(['c/cpu/6502/loops.s']), {
    'build.mos:Atari XL/XE', 'build.mos:Commodore 64', 'emulators.atari', 'emulators.c64'})
check('browser', runs(['c/platform/web/plat_web.c']), {
    'build.web', 'test.web', 'emulators.web', 'emulators.cross:web pc', 'emulators.cross:pc web'})
check('a Spectrum tool', touches('tools/lockstep_zx.py'), {'zx'})
check('the Spectrum timing tools', touches('tools/zx_frametime.py') | touches('tools/zx_keylag.py') | touches('tools/fusex-bombernet.patch'), {'zx'})
check('the Next bench patch', touches('tools/ci/zesarux-uartbridge.patch'), {'zx'})
check('cross-play', runs(['tools/crossplay.py']), cross_all)
check('host', runs(['c/platform/host/sim.c']), {'build.host', 'test.portable', 'test.relay'})
check('docs beside code', runs(['docs/port-amiga.md', 'c/platform/amiga/plat_amiga.c']), {'build.amiga', 'emulators.amiga'})
# what other platforms' builds use (found by the review of #58)
check('the Amiga tables: ST, PC, browser too', touches('c/platform/amiga/tables.c'), {'amiga', 'st', 'pc', 'web'})
check('an Amiga header: ST, PC, browser too', touches('c/platform/amiga/tables.h'), {'amiga', 'st', 'pc', 'web'})
check('the Amiga code alone', touches('c/platform/amiga/plat_amiga.c'), {'amiga'})
check('the MZ tables: the host too', runs(['c/platform/mz/tables.c']) >= {'build.host', 'test.portable', 'build.z80:MZ-800'}, True)
check('lint on Z80 platform code', 'build.lint' in runs(['c/platform/zx/plat_zx.c']), True)
check('lint on the CPU code', 'build.lint' in runs(['c/cpu/z80/loops.c']), True)
check('no lint for the Amiga', 'build.lint' in runs(['c/platform/amiga/plat_amiga.c']), False)
check('the disk image maker: ST and PC', touches('tools/make_st_disk.py'), {'st', 'pc'})
for m in ('tools/crossplay.py', 'tools/emu.py', 'tools/zxemu.py', 'tools/cpcemu.py', 'tools/vice.py'):
    check(f'{m}: every cross-play match', runs([m]) >= cross_all, True)
check('vice.py: the C64 too', 'emulators.c64' in runs(['tools/vice.py']), True)
# a version bump (c/core/version.h): every build, its size check and the host tests; no test of a network or an emulator
builds = {f'build.{j}' for j, v in JOBS['build'].items() if not isinstance(v, list)} | {
    f'build.{j}:{list(e.values())[0]}' for j, v in JOBS['build'].items() if isinstance(v, list) for _, e in v}
check('the version alone', runs(['c/core/version.h']), builds | {'test.portable'})
check('the version: every build', builds <= runs(['c/core/version.h']) and len(builds) == 12, True)
check('the version with the game code: everything', runs(['c/core/version.h', 'c/core/game.h']), every)
# a push to main: what passed on the pull request for the same tree does not run again
full = plan('emulators', ALL)
spectrum = plan('emulators', touched_by(['c/platform/zx/plat_zx.c']))
rest = without(full, spectrum)
check('main after a Spectrum pull request: its MZ entries gone', [e['test'] for e in rest['mz']['include']], ['replays and a match', 'mz cpc'])
check('main after a Spectrum pull request: the rest stays', {k for k, v in rest.items() if v}, set(full))
check('main after a full pull request: nothing', {k for k, v in without(full, full).items() if v}, set())
check('main after a docs pull request: everything', without(full, plan('emulators', set())), full)
print('affected: ok' if ok else 'affected: FAILED')
sys.exit(0 if ok else 1)
