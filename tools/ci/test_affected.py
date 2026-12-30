#!/usr/bin/env python3
"""tools/ci/affected.py's rules: which files touch which platforms, and the jobs that then run."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import re
from affected import ALL, P, JOBS, USED, entries, plan, touched_by, touches, without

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
             'emulators.mz:mz cpc', 'emulators.mz:cpc zx', 'emulators.cross:picopad web', 'emulators.cross:web picopad',
             'test.picopad'}   # (the Picopad's matches: crossplay.py picopad ...)
check('docs touch nothing', touched_by(['docs/roadmap.md', 'README.md', '.github/ISSUE_TEMPLATE/x.yml', 'LICENSE']), set())
check('docs run nothing', runs(['docs/setup/README.md']), set())
for shared in ['c/core/game.c', 'c/common/new.c', 'c/CMakeLists.txt', 'relay/new.py', 'tests/new.txt', '.github/new.yml',
               'tools/ci/affected.py', 'tools/ci/test_affected.py', 'tools/ci/changes.sh', 'tools/ci/toolchains.env',
               'tools/ci/new.sh', 'tools/new.py', 'something/new.c']:
    check(f'{shared} touches all', touches(shared), ALL)
check('everything is every job', len(every), sum(len(v) if isinstance(v, list) else 1 for wf in JOBS.values() for v in wf.values()))
check('Spectrum', runs(['c/platform/zx/plat_zx.c']), {
    'build.lint', 'build.z80:ZX Spectrum 48K', 'build.z80:ZX Spectrum 128K', 'test.z80',
    'emulators.mz:mz zx', 'emulators.mz:zx mz', 'emulators.mz:cpc zx'})
check('Amiga', runs(['c/platform/amiga/plat_amiga.c', 'tools/amiga_match.py']), {'build.amiga', 'emulators.amiga'})
check('ST', runs(['c/platform/atarist/plat_st.c']), {'build.st', 'emulators.st'})
check('Z80 shared code', runs(['c/cpu/z80/loops.c']), {
    'build.lint', 'build.z80:MZ-800', 'build.z80:ZX Spectrum 48K', 'build.z80:ZX Spectrum 128K', 'build.z80:Amstrad CPC', 'build.z80:MSX', 'test.z80', 'emulators.msx',
    'emulators.mz:replays and a match', 'emulators.mz:mz zx', 'emulators.mz:zx mz', 'emulators.mz:mz cpc', 'emulators.mz:cpc zx'})
check('6502 shared code', runs(['c/cpu/6502/loops.s']), {
    'build.mos:Atari XL/XE', 'build.mos:Commodore 64', 'build.mos:BBC Master', 'build.mos:Apple II', 'emulators.atari', 'emulators.c64', 'emulators.bbc', 'emulators.apple2'})
check('netdev_none.c: not the BBC Master build (its modem since step 2), its replays', ('build.mos:BBC Master' in runs(['c/common/netdev_none.c']),
      'emulators.bbc' in runs(['c/common/netdev_none.c'])), (False, True))
check('st_modem.py: the ST, the BBC Master (its --listen), the PC (modem_test.py)', runs(['tools/st_modem.py']), {'build.st', 'emulators.st', 'build.mos:BBC Master', 'emulators.bbc', 'build.pc', 'emulators.pc', 'emulators.cross:web pc', 'emulators.cross:pc web'})
check('the modem hang-up test: the ST and the PC', runs(['tests/modem_hangup.c']), {'emulators.st', 'emulators.pc', 'emulators.cross:web pc', 'emulators.cross:pc web'})
check('modem_test.py: the ST and the PC', runs(['tools/modem_test.py']), {'build.st', 'emulators.st', 'build.pc', 'emulators.pc', 'emulators.cross:web pc', 'emulators.cross:pc web'})
check('BBC Master', runs(['c/platform/bbc/plat_bbc.c', 'tools/build_bbc.py', 'tools/bbc_test.py', 'tools/make_bbc_tables.py']), {'build.mos:BBC Master', 'emulators.bbc'})
check('bbc_roms.sh: the BBC replays', runs(['tools/ci/bbc_roms.sh']), {'emulators.bbc'})
check('Apple II', runs(['c/platform/apple2/plat_apple2.c', 'tools/build_apple2.py', 'tools/applewin.py', 'tools/apple2_test.py']), {'build.mos:Apple II', 'emulators.apple2'})
check('applewin.sh, the patch: the Apple II replays', runs(['tools/ci/applewin.sh', 'tools/apple2/applewin-akd.patch']), {'emulators.apple2'})
check('applewin_fn.sh, its patch, the fake FujiNet: the Apple II tests', runs(['tools/ci/applewin_fn.sh', 'tools/apple2/applewin-fn.patch', 'tools/apple2/fakefn.py']), {'emulators.apple2'})
check('par.py: the Apple II replays too (no relay)', 'emulators.apple2' in runs(['tools/ci/par.py']), True)
check('Picopad', runs(['c/platform/picopad/plat_picopad.c', 'tools/build_picopad.py', 'tools/picopad_test.py']), {'build.picopad', 'test.picopad', 'emulators.cross:picopad web', 'emulators.cross:web picopad'})
check('test_picopad.sh: the Picopad tests', runs(['tools/ci/test_picopad.sh']), {'test.picopad'})
check('the Picopad: the cross-play with the browser too', {'emulators.cross:picopad web', 'emulators.cross:web picopad'} <= runs(['c/platform/picopad/ctl.c']), True)
check('picopad_toolchain.sh: the Picopad jobs', runs(['tools/ci/picopad_toolchain.sh']), {'build.picopad', 'test.picopad'})
check('tcp_posix.c: the host programs and the Picopad desktop build', {'build.picopad', 'test.picopad', 'build.host'} <= runs(['c/platform/host/tcp_posix.c']), True)
check('browser', runs(['c/platform/web/plat_web.c']), {
    'build.web', 'test.web', 'emulators.web', 'emulators.cross:web pc', 'emulators.cross:pc web', 'emulators.cross:picopad web',
    'emulators.cross:web picopad'})
check('a Spectrum tool', touches('tools/lockstep_zx.py'), P({'zx'}))
check('the Spectrum timing tools', touches('tools/zx_frametime.py') | touches('tools/zx_keylag.py') | touches('tools/fusex-bombernet.patch'), P({'zx'}))
check('the Next bench patch', touches('tools/ci/zesarux-uartbridge.patch'), P({'zx'}))
check('cross-play', runs(['tools/crossplay.py']), cross_all | {'emulators.apple2'})   # (the Apple II's matches run its apple2)
check('host', runs(['c/platform/host/netsim.c']), {'build.host', 'test.portable', 'test.relay'})
check('the host simulator: the Spectrum\'s tests too (SIM_PREDCHECK)', runs(['c/platform/host/sim.c']),
      {'build.host', 'test.portable', 'test.relay', 'test.z80'})
check('docs beside code', runs(['docs/port-amiga.md', 'c/platform/amiga/plat_amiga.c']), {'build.amiga', 'emulators.amiga'})
# what other platforms' builds use (found by the review of #58)
check('the Amiga tables: ST, PC, browser, Picopad too', touches('c/platform/amiga/tables.c'), P({'amiga', 'st', 'pc', 'web', 'picopad'}))
check('an Amiga header: ST, PC, browser, Picopad too', touches('c/platform/amiga/tables.h'), P({'amiga', 'st', 'pc', 'web', 'picopad'}))
check('the Amiga code alone', touches('c/platform/amiga/plat_amiga.c'), P({'amiga'}))
check('the MZ tables: the host too', runs(['c/platform/mz/tables.c']) >= {'build.host', 'test.portable', 'build.z80:MZ-800'}, True)
check('MSX', runs(['c/platform/msx/plat_msx.c', 'c/platform/msx/tcp_unapi.c', 'tools/replay_msx.py', 'tools/openmsx.py', 'tools/make_msx_tables.py', 'tools/msx_match.py']),
      {'build.lint', 'build.z80:MSX', 'emulators.msx'})
check('the openMSX, MSX-DOS and ROM scripts: the MSX replays and matches', runs(['tools/ci/openmsx.sh', 'tools/ci/msxdos_files.sh', 'tools/ci/msx_roms.sh']), {'emulators.msx'})
check('lint on Z80 platform code', 'build.lint' in runs(['c/platform/zx/plat_zx.c']), True)
check('lint on the CPU code', 'build.lint' in runs(['c/cpu/z80/loops.c']), True)
check('no lint for the Amiga', 'build.lint' in runs(['c/platform/amiga/plat_amiga.c']), False)
check('the disk image maker: ST and PC', touches('tools/make_st_disk.py'), P({'st', 'pc'}))
for m in ('tools/crossplay.py', 'tools/emu.py', 'tools/zxemu.py', 'tools/cpcemu.py', 'tools/vice.py'):
    check(f'{m}: every cross-play match', runs([m]) >= cross_all, True)
check('vice.py: the C64 too', 'emulators.c64' in runs(['tools/vice.py']), True)
# a version bump (c/core/version.h): every build, its size check and the host tests; no test of a network or an emulator
builds = {f'build.{j}' for j, v in JOBS['build'].items() if not isinstance(v, list)} | {
    f'build.{j}:{list(e.values())[0]}' for j, v in JOBS['build'].items() if isinstance(v, list) for _, e in v}
check('the version alone', runs(['c/core/version.h']), builds | {'test.portable', 'emulators.c64', 'emulators.bbc'})   # (the size
                                                                    # checks of their network test builds: build/c64nt, build/bbcnt)
check('the version: the C64 network build checked for size', 'emulators.c64' in runs(['c/core/version.h']), True)
check('the version: every build', builds <= runs(['c/core/version.h']) and len(builds) == 16, True)
check('the version with the game code: everything', runs(['c/core/version.h', 'c/core/game.h']), every)
# a push to main: what passed on the pull request for the same tree does not run again
full = plan('emulators', ALL)
spectrum = plan('emulators', touched_by(['c/platform/zx/plat_zx.c']))
rest = without(full, spectrum)
check('main after a Spectrum pull request: its MZ entries gone', [e['test'] for e in rest['mz']['include']], ['replays and a match', 'mz cpc'])
check('main after a Spectrum pull request: the rest stays', {k for k, v in rest.items() if v}, set(full))
check('main after a full pull request: nothing', {k for k, v in without(full, full).items() if v}, set())
check('main after a docs pull request: everything', without(full, plan('emulators', set())), full)
# finer rules for shared files (#134)
emu_matches = {'emulators.pc', 'emulators.web', 'emulators.st', 'emulators.amiga', 'emulators.c64', 'emulators.bbc', 'emulators.apple2'} | cross_all | {
    'emulators.mz:replays and a match'}
check('the relay: the jobs that start one, no build, no replay alone', runs(['relay/relay.py']),
      {'test.relay', 'test.z80', 'emulators.msx'} | emu_matches)
check('the relay: its packages, its names alike', runs(['relay/requirements.txt']) == runs(['relay/names.json']) == runs(['relay/relay.py']), True)
check("the relay's tests: the relay job", runs(['relay/test_relay.py', 'relay/test_rooms.py']), {'test.relay'})
check('dm4.bnr: every replay, the emulators too, the BUILD_ID check', runs(['tests/recordings/dm4.bnr']), {
    'build.lint', 'test.portable', 'test.web', 'test.z80', 'emulators.pc', 'emulators.st', 'emulators.amiga', 'emulators.c64', 'emulators.atari',
    'emulators.mz:replays and a match', 'emulators.bbc', 'emulators.apple2', 'test.picopad', 'emulators.msx'})
check('another recording: the jobs that replay all of them, the BUILD_ID check', runs(['tests/recordings/coop1.bnr']), {
    'build.lint', 'test.portable', 'test.web', 'test.z80', 'emulators.mz:replays and a match', 'emulators.bbc', 'emulators.apple2', 'test.picopad', 'emulators.msx'})
check('a new recording: the same', runs(['tests/recordings/new.bnr']), runs(['tests/recordings/coop1.bnr']))
for wf in JOBS:
    check(f'{wf}.yml: that workflow, all of it', runs([f'.github/workflows/{wf}.yml']), {r for r in every if r.startswith(wf + '.')})
check('release.yml: none of the three (its own dry run)', runs(['.github/workflows/release.yml']), set())
check('check_release.py: none of the three (the release dry run)', runs(['tools/ci/check_release.py']), set())
check('set_relay.py: the matches whose tools import it (and the release dry run)', runs(['tools/set_relay.py']), {
    'emulators.pc', 'emulators.st', 'emulators.amiga', 'emulators.c64', 'emulators.bbc', 'emulators.apple2', 'emulators.msx', 'build.picopad'} | cross_all)   # (build_picopad.py --zip)
check('test_z80.sh: the Z80 tests', runs(['tools/ci/test_z80.sh']), {'test.z80'})
check('test_mz.sh: the MZ-800 entries', runs(['tools/ci/test_mz.sh']) == runs(['tools/ci/mz_cfg.sh']) == runs(['tools/ci/emucfg_net/mz800emu.ini'])
      == {f'emulators.mz:{e["test"]}' for _, e in JOBS['emulators']['mz']}, True)
check('test_relay.sh: the relay job', runs(['tools/ci/test_relay.sh', 'tools/ci/softnet.sh']), {'test.relay'})
check('par.py: the BBC replays and matches too', 'emulators.bbc' in runs(['tools/ci/par.py']), True)
check('par.py, with_relay.sh: the long lists', runs(['tools/ci/par.py']) - {'emulators.apple2'} == runs(['tools/ci/with_relay.sh']) ==
      {'test.relay', 'test.z80', 'emulators.bbc', 'test.picopad', 'emulators.msx'} | {f'emulators.mz:{e["test"]}' for _, e in JOBS['emulators']['mz']}, True)
check('build_z80.sh: the tests that build Z80 code', runs(['tools/ci/build_z80.sh']),
      {'test.z80', 'emulators.msx'} | {f'emulators.mz:{e["test"]}' for _, e in JOBS['emulators']['mz']})
check('the z88dk wrapper: the Z80 builds too', runs(['tools/ci/z88dk/z88dk.zcc']) >= runs(['tools/ci/build_z80.sh']) | {
    'build.z80:MZ-800', 'build.z80:Amstrad CPC'}, True)
check('relay.sh: the emulators that start one', runs(['tools/ci/relay.sh']), {
    'emulators.pc', 'emulators.web', 'emulators.st', 'emulators.amiga', 'emulators.c64', 'emulators.apple2'} | {c for c in cross_all if 'cross' in c})
check('apt.sh: no Z80 build, no Amiga, no relay job', runs(['tools/ci/apt.sh']) & {
    'build.z80:MZ-800', 'build.amiga', 'build.web', 'build.pc', 'build.lint', 'test.relay', 'test.z80', 'test.web'}, set())
check('apt.sh: the C64 build, not the Atari', ('build.mos:Commodore 64' in runs(['tools/ci/apt.sh']),
      'build.mos:Atari XL/XE' in runs(['tools/ci/apt.sh'])), (True, False))
check('lobby_test.py: the relay job', runs(['tools/lobby_test.py', 'tools/softnet_test.sh', 'tools/build_netsim.sh']), {'test.relay'})
check('test_portable.sh: the portable replays', runs(['tools/test_portable.sh']), {'test.portable'})
check('the host build scripts: the host build', runs(['tools/fresh_test.sh']), {'build.host'})
check('the host simulator\'s build: the Spectrum\'s tests too', runs(['tools/build_host.sh', 'tools/host_sources.sh']), {'build.host', 'test.z80'})
check('predcheck.sh: the Spectrum\'s tests', runs(['tools/ci/predcheck.sh']), {'test.z80'})
check('web_test.py: the browser replays', runs(['tools/web_test.py']), {'test.web'})
check('lint_core.py: the lint', runs(['tools/lint_core.py']), {'build.lint'})
check('build_id.py: the lint job (its BUILD_ID check)', runs(['tools/ci/build_id.py']), {'build.lint'})
check('check_sizes.py: the jobs that check sizes', runs(['tools/check_sizes.py']), {
    'build.z80:MZ-800', 'build.z80:ZX Spectrum 48K', 'build.z80:ZX Spectrum 128K', 'build.z80:Amstrad CPC', 'build.z80:MSX',
    'build.mos:Atari XL/XE', 'build.mos:Commodore 64', 'build.mos:BBC Master', 'build.mos:Apple II', 'build.pc', 'emulators.c64',
    'emulators.bbc'})
softnet = runs(['c/common/netdev_soft.c'])
check('netdev_soft.c: no MZ-800 build, no replay alone', softnet & {
    'build.z80:MZ-800', 'test.web', 'emulators.atari', 'emulators.mz:replays and a match'}, set())
check('netdev_soft.c: the soft-network builds and matches', softnet >= {
    'build.lint', 'build.z80:ZX Spectrum 48K', 'build.z80:Amstrad CPC', 'build.mos:Atari XL/XE', 'build.mos:Commodore 64',
    'build.amiga', 'build.st', 'build.pc', 'build.web', 'test.portable', 'test.relay', 'test.z80', 'emulators.pc',
    'emulators.web', 'emulators.st', 'emulators.amiga', 'emulators.c64', 'emulators.mz:mz zx', 'emulators.mz:cpc zx',
    'build.mos:BBC Master', 'emulators.bbc', 'build.mos:Apple II', 'emulators.apple2', 'build.z80:MSX', 'emulators.msx'} | cross_all, True)
check('the MSX: its build and matches from each of netdev_soft.c, ws.c, ws.h, tcp.h, set_relay.py', all(
    {'build.z80:MSX', 'emulators.msx'} <= runs([f]) or (f == 'tools/set_relay.py' and 'emulators.msx' in runs([f]))
    for f in ('c/common/netdev_soft.c', 'c/common/ws.c', 'c/common/ws.h', 'c/common/tcp.h', 'tools/set_relay.py')), True)
check('ws.c: not the browser (ws_web.c)', runs(['c/common/ws.c']) & {'build.web', 'emulators.web', 'test.web'}, set())
check('ws.h, tcp.h: as netdev_soft.c (ws_web.c includes them)', runs(['c/common/ws.h']) == runs(['c/common/tcp.h']) == softnet, True)
check('netdev_card.c: the MZ-800 and the host simulator', runs(['c/common/netdev_card.c']), {
    'build.lint', 'build.host', 'build.z80:MZ-800', 'test.portable'} | {
    f'emulators.mz:{e["test"]}' for m, e in JOBS['emulators']['mz'] if 'mz/net' in m})
check('netdev_none.c: the replay builds and the lint', runs(['c/common/netdev_none.c']), {
    'build.lint', 'test.web', 'emulators.pc', 'emulators.st', 'emulators.amiga', 'emulators.c64', 'emulators.atari',
    'emulators.bbc', 'build.mos:Apple II', 'emulators.apple2', 'build.picopad', 'test.picopad'})   # (the Apple II's and the Picopad's builds have no network yet)
check('every c/common file: the lint', all('build.lint' in runs([f'c/common/{f}']) for f in os.listdir(
    os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'c', 'common'))), True)
# the workflows' tools/ci scripts, and the ones those call, are the uses of the jobs that run them: a job that runs a
# script the rules do not give it would be left out by a change to that script
ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..')
SCRIPT = re.compile(r'tools/ci/[\w.-]+/?')
EVERYONE = {'tools/ci/affected.py', 'tools/ci/test_affected.py', 'tools/ci/changes.sh', 'tools/ci/toolchains.env'}
def calls(path, seen=None):
    """the tools/ci paths a script names, and theirs"""
    seen = set() if seen is None else seen
    full = os.path.join(ROOT, path)
    if path in seen or not os.path.isfile(full): return seen
    for s in set(SCRIPT.findall(open(full).read())) - EVERYONE:
        s = s if os.path.isfile(os.path.join(ROOT, s)) else s.rstrip('/') + '/'
        if s not in seen: seen.add(s); calls(s, seen)
    return seen
for wf, jobs in JOBS.items():
    text = open(os.path.join(ROOT, '.github', 'workflows', f'{wf}.yml')).read()
    blocks = dict(re.findall(r'^  ([\w-]+):\n(.*?)(?=^  [\w-]+:\n|\Z)', text.split('\njobs:\n', 1)[1], re.S | re.M))
    check(f'{wf}.yml: its jobs are those here', set(blocks) - {'changes', 'result'}, set(jobs))
    for job, spec in jobs.items():
        named = set()
        for s in set(SCRIPT.findall(blocks.get(job, ''))) - EVERYONE:
            s = s if os.path.isfile(os.path.join(ROOT, s)) else s.rstrip('/') + '/'
            named |= {s} | calls(s)
        have = set().union(*entries(spec))
        lacking = {s for s in named if s not in have and touches(s) & have == set()}
        check(f'{wf}.{job}: the tools/ci it runs touch it', lacking, set())
# a job whose PAR_END (tools/ci/par.py) comes from JOB_MINUTES: that the very expression of its timeout-minutes
for wf in JOBS:
    text = open(os.path.join(ROOT, '.github', 'workflows', f'{wf}.yml')).read()
    for job, block in re.findall(r'^  ([\w-]+):\n(.*?)(?=^  [\w-]+:\n|\Z)', text.split('\njobs:\n', 1)[1], re.S | re.M):
        if 'PAR_END=' not in block: continue
        val = lambda k: (re.search(rf'^ +{k}: (.+?)(?:\s+#.*)?$', block, re.M) or [None, None])[1]
        check(f'{wf}.{job}: its PAR_END from JOB_MINUTES, its timeout-minutes', (val('JOB_MINUTES'), 'JOB_MINUTES * 60' in block),
              (val('timeout-minutes'), True))
check('every use is a path that exists', {u for u in USED if not os.path.exists(os.path.join(ROOT, u))}, set())
print('affected: ok' if ok else 'affected: FAILED')
sys.exit(0 if ok else 1)
