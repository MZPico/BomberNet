#!/usr/bin/env python3
"""Which CI jobs a pull request needs, from the files it changes.

  tools/ci/affected.py WORKFLOW [--all] < changed-files
      prints {job: false | true | {"include": [matrix entries]}} for the
      workflow (build, test, emulators); in CI also written to $GITHUB_OUTPUT
      as run=<json>
  tools/ci/affected.py WORKFLOW --all --passed PLAN.json
      every job but those PLAN.json (this output of a run whose jobs all
      passed: a pull request's, for the same tree) ran: a push to main
  tools/ci/affected.py --explain < changed-files
      each file's rule (why) and what it touches, and every job that would run

A changed file touches marks, and a job runs when one of its own marks is
touched. The marks:
  platform/aspect   a platform (PLATFORMS) in one aspect of it (ASPECTS): its builds (the release's files, their
                    size checks), its replays (the recordings played back), its network play (the matches, a relay
                    started); a platform's own code touches all three, the relay only "net", a recording only
                    "replay", the version only "build"
  a path            a script or test one job or a few run (USES): tools/ci/test_z80.sh, tools/lobby_test.py, ...
  wf:NAME           the workflow file: all of that workflow's jobs
  recordings        tests/recordings/ but dm4.bnr: the jobs that replay every recording (the emulators' replay
                    only dm4.bnr)
  build_id          any recording: the lint job's check that a changed one comes with a new BUILD_ID
  lint              the files tools/lint_core.py reads
  all               every job: whatever is shared, and any path no rule knows (a missing rule costs time, never
                    a check)
Docs touch nothing. --all (a push, the nightly run, a manual run, the release, or a pull request labelled full-ci)
runs every job. The matrices of the workflows live here, so that an entry nobody needs does not even start.
"""
import json, os, re, sys

PLATFORMS = ['mz', 'zx', 'cpc', 'msx', 'atari', 'c64', 'apple2', 'amiga', 'st', 'pc', 'web', 'bbc', 'picopad',
             'host',    # the host simulator, the portable replays, the networked machines on the PC (netsim)
             'cross']   # tools/crossplay.py and the emulator modules it loads for every match
ASPECTS = ['build', 'replay', 'net']
ALL = {'all'}


def P(plats, aspects=ASPECTS):
    """the marks of these platforms in these aspects"""
    return {f'{p}/{a}' for p in ([plats] if isinstance(plats, str) else plats) for a in ([aspects] if isinstance(aspects, str) else aspects)}


SOFTNET = ['zx', 'cpc', 'msx', 'atari', 'c64', 'amiga', 'st', 'pc', 'web', 'picopad', 'bbc', 'apple2', 'host']   # c/common/netdev_soft.c's (the MZ-800: its card)
WS = [p for p in SOFTNET if p != 'web']                                        # c/common/ws.c's (the browser: ws_web.c)
TESTBUILD = ['atari', 'c64', 'apple2', 'amiga', 'st', 'pc', 'web', 'bbc', 'picopad']   # their replay builds take c/common/netdev_none.c (--test)

DOCS = re.compile(r'^(docs/|\.github/ISSUE_TEMPLATE/|LICENSE)|\.md$')
# (path pattern, marks, why); the first that matches. None: the platform the pattern's group names, all of it.
RULES = [
    # the CI's own machinery and pins: everything
    (r'^tools/ci/(affected\.py|test_affected\.py|changes\.sh|toolchains\.env)$', ALL, "the CI's rules or its pinned toolchains"),
    (r'^\.github/workflows/(build|test|emulators)\.yml$', None, 'the workflow: its jobs'),
    (r'^\.github/workflows/release\.yml$', {'wf:release'}, "the release: its own dry run (release.yml's pull_request paths)"),
    (r'^tools/ci/check_release\.py$', {'wf:release'}, "the release files' check: the release's dry run alone (release.yml's paths)"),
    (r'^c/core/version\.h$', P(PLATFORMS, 'build'), 'GAME_VERSION alone: every build (the title, the sizes)'),
    # c/common: the platforms that compile each file (c/CMakeLists.txt, tools/build_*.py, the host scripts)
    (r'^c/common/(netdev_soft\.c|ws\.h|tcp\.h)$', P(SOFTNET, ['build', 'net']) | {'lint'},
     'the software network device: the builds and matches of the machines with it (not the MZ-800, not the replays)'),
    (r'^c/common/ws\.c$', P(WS, ['build', 'net']) | {'lint'}, 'WebSocket over TCP: the builds and matches of the machines with it (not the browser, the MZ-800)'),
    (r'^c/common/(netdev_card\.c|uc\.h)$', P('mz') | P('host', 'build') | {'lint'}, "the MZ-800's network card (and the host simulator's stub)"),
    (r'^c/common/netdev_none\.c$', P(TESTBUILD, 'replay') | P(['apple2', 'picopad'], 'build') | {'lint'},
     'no network: the replay builds (and the Apple II\'s, until its step 2; the Picopad\'s --no-net)'),
    # files other platforms' builds use: the Amiga's glyph tables (and any header: its folder is on their
    # include path) in the ST, PC and browser builds; the MZ-800's tables in the host simulator's
    (r'^c/platform/amiga/(tables\.c|[^/]*\.h)$', P(['amiga', 'st', 'pc', 'web', 'picopad']), "the Amiga's tables: the ST, PC, browser and Picopad builds too"),
    (r'^c/platform/mz/(tables\.c|[^/]*\.h)$', P(['mz', 'host']), "the MZ-800's tables: the host simulator too"),
    (r'^c/platform/(mz|zx|cpc|msx|atari|c64|amiga|pc|web|bbc|apple2|picopad)/', None, "the platform's own code"),
    (r'^c/platform/atarist/', P('st'), "the ST's own code"),
    (r'^c/platform/host/tcp_posix\.c$', P(['host', 'picopad']), "tcp.h over POSIX sockets: the host programs, the Picopad's desktop build"),
    (r'^c/platform/host/sim\.c$', P('host') | P('zx', ['replay']), "the host simulator: the host programs, and the Spectrum's tests (it redoes the prediction's calls: SIM_PREDCHECK)"),
    (r'^c/platform/(host|sim6502)/', P('host'), 'the host programs'),
    (r'^c/cpu/z80/', P(['mz', 'zx', 'cpc', 'msx']), 'the Z80 code'),
    (r'^c/cpu/6502/', P(['atari', 'c64', 'bbc', 'apple2']), 'the 6502 code'),
    # the relay and the recordings
    (r'^relay/(relay\.py|names\.json|requirements\.txt)$', P(PLATFORMS, 'net'), 'the relay: every job that starts one'),
    (r'^tests/recordings/dm4\.bnr$', P(PLATFORMS, 'replay') | {'build_id'}, 'the recording every replay plays (the emulators too)'),
    (r'^tests/recordings/[^/]*\.bnr$', {'recordings', 'build_id'}, 'a recording: the jobs that replay all of them'),
    (r'^tests/modem_hangup\.c$', P(['st', 'pc'], 'net'), "the modem drivers' hang-up test (tools/modem_test.py)"),
    (r'^tools/crossplay\.py$', P('cross') | P('apple2', 'net'), 'cross-play: every match of it, the Apple II\'s too (its apple2)'),
    (r'^tools/set_relay\.py$', P(['pc', 'st', 'amiga', 'c64', 'bbc', 'apple2', 'msx', 'cross'], 'net') | P('picopad', 'build') | {'wf:release'},
     "the relay a file names: the matches whose tools import it, the Picopad's zip (build_picopad.py --zip), the release (its dry run: release.yml's paths)"),
]
TOOLS = [    # tools/: (name pattern, platforms); the first that matches; a tool not listed touches everything
    (r'^crossplay\.py$', {'cross'}),
    (r'^zxemu\.py$', {'zx', 'cross'}),             # crossplay.py loads these four for every match
    (r'^cpcemu\.py$', {'cpc', 'cross'}),
    (r'^emu\.py$', {'mz', 'cross'}),
    (r'^vice\.py$', {'c64', 'cross'}),
    (r'^make_st_disk\.py$', {'st', 'pc'}),         # the PC's disk image too (build_pc.py --img)
    (r'^(lockstep_zx|replay_zx|next_|zx128_|zx_|make_zx|fusex)|^ci/zesarux', {'zx'}),
    (r'^(cpcemu|lockstep_cpc|replay_cpc|make_cpc)', {'cpc'}),
    (r'^(replay_msx|make_msx|openmsx|msx_)', {'msx'}),
    (r'^(replay\.py|lockstep_test\.py)$', {'mz'}),
    (r'^(c64|make_c64|build_c64)', {'c64'}),
    (r'^(atari|make_atari|build_atari)', {'atari'}),
    (r'^(bbc_|make_bbc|build_bbc)', {'bbc'}),
    (r'^st_modem\.py$', {'st', 'bbc', 'pc'}),     # the BBC Master's modem too (bbc_match.py: --listen), the PC's in modem_test.py
    (r'^modem_test\.py$', {'st', 'pc'}),          # the modem drivers' hang-up
    (r'^(apple2|make_apple2|build_apple2|applewin)', {'apple2'}),
    (r'^(picopad_|build_picopad)', {'picopad'}),
    (r'^(amiga|make_amiga|build_amiga)', {'amiga'}),
    (r'^(st_|make_st|build_st)', {'st'}),
    (r'^(pc_|build_pc)', {'pc'}),
    (r'^(web|build_web|browser_|webpage)', {'web'}),
    (r'^(sim6502\.py)$', {'host'}),
]


# The jobs: a job key, and its marks (J); a matrix job lists its entries, each with its marks. Every job also has
# 'all' and its workflow's wf:NAME. USES: the scripts and tests a job runs that no rule above gives a platform:
# a change to one runs just the jobs that list it (test_affected.py checks the workflows' tools/ci/ against them).
def J(plats, aspects, uses=()):
    return frozenset(P(plats, aspects)) | frozenset(uses)


B = ['build']
RN = ['replay', 'net']
APT, DISP, RELAY, RETRY = 'tools/ci/apt.sh', 'tools/ci/displays.sh', 'tools/ci/relay.sh', 'tools/ci/retry.sh'
PAR = ('tools/ci/par.py', 'tools/ci/with_relay.sh')                       # the long lists, a relay each
Z80B = ('tools/ci/build_z80.sh', 'tools/ci/z88dk/')                       # the Z80 builds of the tests
SIZES = 'tools/check_sizes.py'
MZ = ('tools/ci/test_mz.sh', 'tools/ci/mz_cfg.sh', 'tools/ci/emucfg_net/', APT, DISP, RETRY) + PAR + Z80B
JOBS = {
    'build': {
        'lint': J(['mz', 'zx', 'cpc', 'msx'], B, ['lint', 'tools/lint_core.py',    # the shared code and the Z80 platforms';
                                          'build_id', 'tools/ci/build_id.py']),   # a recording: its BUILD_ID check
        'host': J('host', B, ['tools/build_host.sh', 'tools/host_sources.sh', 'tools/fresh_test.sh']),
        'z80': [(J(p, B, ['tools/ci/z88dk/', SIZES]), e) for p, e in [
                ('mz', {'name': 'MZ-800', 'platform': 'mz', 'dir': 'c', 'files': 'bomber.mzf'}),
                ('zx', {'name': 'ZX Spectrum 48K', 'platform': 'zx', 'dir': 'zx', 'files': 'bomber.tap'}),
                ('zx', {'name': 'ZX Spectrum 128K', 'platform': 'zx128', 'dir': 'zx128', 'files': 'bomber.tap'}),
                ('cpc', {'name': 'Amstrad CPC', 'platform': 'cpc', 'dir': 'cpc', 'files': 'bomber.cpc bomber.dsk'}),
                ('msx', {'name': 'MSX', 'platform': 'msx', 'dir': 'msx', 'files': 'bomber.com'})]],
        'mos': [(J('atari', B, [SIZES]), {'name': 'Atari XL/XE', 'script': 'build_atari.py --net', 'dir': 'atari'}),   # the FujiNet build is the release
                (J('c64', B, [SIZES, APT]), {'name': 'Commodore 64', 'script': 'build_c64.py', 'dir': 'c64'}),
                (J('bbc', B, [SIZES]), {'name': 'BBC Master', 'script': 'build_bbc.py', 'dir': 'bbc'}),   # the modem build is the release
                (J('apple2', B, [SIZES]), {'name': 'Apple II', 'script': 'build_apple2.py --net', 'dir': 'apple2',   # the FujiNet build
                                           'files': 'bomber_net.*'})],   # is the release (the build checks its size)
        'amiga': J('amiga', B), 'st': J('st', B, [APT]), 'pc': J('pc', B, [SIZES]), 'web': J('web', B),
        'picopad': J('picopad', B, [APT, 'tools/ci/picopad_toolchain.sh']),   # the desktop build, the device builds (Pico SDK) and their budgets
    },
    'test': {
        'portable': J('host', ['build', 'replay'], ['recordings', 'tools/test_portable.sh', APT]),   # (it builds netsim too)
        'web': J('web', 'replay', ['recordings', 'tools/web_test.py']),
        'picopad': J('picopad', RN, ['recordings', APT, 'tools/ci/picopad_toolchain.sh', 'tools/ci/test_picopad.sh', *PAR])
                   | P('cross', 'net'),   # every recording (the desktop build, the Cortex-M0+ code in qemu-arm), the Wi-Fi
                                          # file, the desktop build's matches (tools/crossplay.py picopad ...)
        'relay': J('host', 'net', ['tools/ci/test_relay.sh', 'tools/ci/softnet.sh', 'tools/softnet_test.sh', 'tools/build_netsim.sh',
                                   'tools/lobby_test.py', 'relay/test_relay.py', 'relay/test_rooms.py', *PAR]),
        'z80': J(['zx', 'cpc'], RN, ['recordings', 'tools/ci/test_z80.sh', *PAR, *Z80B,   # and the host simulators that redo the
                                     'tools/ci/predcheck.sh', 'tools/build_host.sh', 'tools/host_sources.sh']),   # prediction's calls (its pred_ tasks)
    },
    'emulators': {   # each one builds what it plays, replays dm4.bnr and plays a match through tools/ci/relay.sh
        'pc': J('pc', RN, [APT, DISP, RELAY, RETRY]),
        'web': J('web', 'net', [APT, DISP, RELAY, RETRY]),                  # a match only
        'st': J('st', RN, [APT, DISP, RELAY, RETRY]),
        'amiga': J('amiga', RN, [APT, DISP, RELAY, RETRY]),
        'c64': J('c64', ['build', *RN], [APT, RELAY, RETRY, SIZES]),   # build too: the size check of its network build
                                                                      # (build/c64nt, the biggest C64 build: a longer GAME_VERSION)
        'atari': J('atari', 'replay', [APT, DISP, RETRY]),                  # a replay only
        'bbc': J('bbc', ['build', *RN], ['recordings', 'tools/ci/bbc_roms.sh', *PAR, APT, RETRY, SIZES]),   # every recording, in MAME;
                                                                      # the matches (BBC_NETTIME: build/bbcnt, its size checked)
        'apple2': J('apple2', RN, ['recordings', 'tools/ci/applewin.sh', 'tools/ci/applewin_fn.sh', 'tools/apple2/', 'tools/ci/par.py',
                                    APT, RELAY, RETRY]),   # every recording, PAL and NTSC; matches over the fake FujiNet
        'msx': J('msx', RN, ['recordings', 'tools/ci/openmsx.sh', 'tools/ci/msxdos_files.sh', 'tools/ci/msx_roms.sh', 'tools/ci/par.py',
                             'tools/ci/with_relay.sh', APT, RETRY, *Z80B]),   # every recording, in openMSX; the matches
        'cross': [(J(['web', 'pc', 'cross'], 'net', [APT, DISP, RELAY, RETRY]), {'pair': 'web pc'}),   # each one hosting
                  (J(['web', 'pc', 'cross'], 'net', [APT, DISP, RELAY, RETRY]), {'pair': 'pc web'}),
                  (J(['web', 'picopad', 'cross'], 'net', [APT, DISP, RELAY, RETRY]), {'pair': 'picopad web'}),
                  (J(['web', 'picopad', 'cross'], 'net', [APT, DISP, RELAY, RETRY]), {'pair': 'web picopad'})],
        'mz': [(J('mz', RN, ['recordings', *MZ]), {'test': 'replays and a match'}),   # every recording, the matches
               (J(['mz', 'zx', 'cross'], 'net', MZ), {'test': 'mz zx'}),
               (J(['mz', 'zx', 'cross'], 'net', MZ), {'test': 'zx mz'}),
               (J(['mz', 'cpc', 'cross'], 'net', MZ), {'test': 'mz cpc'}),
               (J(['cpc', 'zx', 'cross'], 'net', MZ), {'test': 'cpc zx'})],
    },
}
for _wf, _jobs in JOBS.items():          # every job: 'all' and its workflow's file
    for _job, _spec in _jobs.items():
        _jobs[_job] = [(m | {'all', f'wf:{_wf}'}, e) for m, e in _spec] if isinstance(_spec, list) else _spec | {'all', f'wf:{_wf}'}


def entries(spec):
    """a job's marks, each entry's for a matrix"""
    return [m for m, _ in spec] if isinstance(spec, list) else [spec]


USED = {u for jobs in JOBS.values() for spec in jobs.values() for m in entries(spec) for u in m if '/' in u and ':' not in u
        and not re.match(r'^[a-z0-9]+/(build|replay|net)$', u)}


def rule(path):
    """(marks, why) of a changed file"""
    if DOCS.search(path): return set(), 'docs'
    for pat, marks, why in RULES:
        m = re.match(pat, path)
        if m:
            if marks is not None: return set(marks), why
            if path.startswith('.github/'): return {f'wf:{m.group(1)}'}, why
            return P(m.group(1)), why
    for u in sorted(USED):
        if path == u or (u.endswith('/') and path.startswith(u)): return {u}, 'a script or test of the jobs that run it'
    if path.startswith('tools/'):
        for pat, plats in TOOLS:
            if re.search(pat, path[len('tools/'):]): return P(plats), 'a tool of its platforms'
    return set(ALL), 'shared, or no rule knows it'     # c/core, c/CMakeLists.txt, tools/check_sizes.py's kin, ...


def touches(path):
    """the marks a changed file touches: an empty set for docs, ALL for anything shared or unknown"""
    return rule(path)[0]


def plan(workflow, touched):
    """{job: bool, or {"include": [...]} / false for a matrix job}"""
    out = {}
    for job, spec in JOBS[workflow].items():
        if isinstance(spec, list):
            inc = [e for marks, e in spec if marks & touched]
            out[job] = {'include': inc} if inc else False
        else:
            out[job] = bool(spec & touched)
    return out


def without(run, passed):
    """run minus what passed: a job that ran there is off here, a matrix keeps the entries that did not run there"""
    out = {}
    for job, v in run.items():
        p = passed.get(job)
        if isinstance(v, dict):
            inc = [e for e in v['include'] if not (isinstance(p, dict) and e in p['include'])]
            out[job] = {'include': inc} if inc else False
        else:
            out[job] = v and p is not True
    return out


def touched_by(files):
    t = set()
    for f in files: t |= touches(f)
    return t


def show(marks):
    """marks, short: platform/aspect pairs grouped by aspect"""
    if not marks: return '(nothing)'
    if 'all' in marks: return 'everything'
    out = []
    for a in ASPECTS:
        ps = [p for p in PLATFORMS if f'{p}/{a}' in marks]
        if ps: out.append(f'{a}: {" ".join(ps) if len(ps) < len(PLATFORMS) else "every platform"}')
    out += sorted(m for m in marks if not re.match(r'^[a-z0-9]+/(build|replay|net)$', m))
    return '; '.join(out)


if __name__ == '__main__':
    args = sys.argv[1:]
    files = [l.strip() for l in sys.stdin if l.strip()] if not sys.stdin.isatty() else []
    if args and args[0] == '--explain':
        for f in files:
            marks, why = rule(f)
            print(f'{f}: {why} -> {show(marks)}')
        t = touched_by(files)
        for wf in JOBS:
            for job, v in plan(wf, t).items():
                if v: print(f'  {wf}.{job}' + (': ' + ', '.join(next(iter(e.values())) for e in v['include']) if isinstance(v, dict) else ''))
        sys.exit(0)
    wf = args[0]
    t = set(ALL) if '--all' in args else touched_by(files)
    run = plan(wf, t)
    if '--passed' in args:
        run = without(run, json.load(open(args[args.index('--passed') + 1])))
    print(f'touched: {show(t) if t else "docs only"}', file=sys.stderr)
    print(json.dumps(run, indent=1))
    if os.environ.get('GITHUB_OUTPUT'):
        with open(os.environ['GITHUB_OUTPUT'], 'a') as o: o.write(f'run={json.dumps(run)}\n')
