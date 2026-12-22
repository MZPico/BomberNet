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
      the platforms each file touches, and every job that would run

A change touches platforms (PLATFORMS); a job runs when it builds, tests or
plays against one of them. Docs touch nothing. Whatever is shared, and any
path no rule knows, touches everything ("all"): a missing rule costs time,
never a check. --all (a push, the nightly run, a manual run, the release,
or a pull request labelled full-ci) runs every job. The matrices of the
workflows live here, so that an entry nobody needs does not even start.
"""
import json, os, re, sys

PLATFORMS = ['mz', 'zx', 'cpc', 'atari', 'c64', 'amiga', 'st', 'pc', 'web',
             'host',    # the host simulator, the portable replays, the software network device's test
             'cross',   # tools/crossplay.py and the emulator modules it loads for every match
             'version']   # c/core/version.h, GAME_VERSION alone: every build (the title's text, the sizes) and the host tests
ALL = set(PLATFORMS) | {'all'}

DOCS = re.compile(r'^(docs/|\.github/ISSUE_TEMPLATE/|LICENSE)|\.md$')
SOURCE = [   # (path pattern, platforms); the first that matches
    (r'^c/core/version\.h$', {'version'}),
    # files other platforms' builds use: the Amiga's glyph tables (and any header: its folder is on their
    # include path) in the ST, PC and browser builds; the MZ-800's tables in the host simulator's
    (r'^c/platform/amiga/(tables\.c|[^/]*\.h)$', {'amiga', 'st', 'pc', 'web'}),
    (r'^c/platform/mz/(tables\.c|[^/]*\.h)$', {'mz', 'host'}),
    (r'^c/platform/(mz|zx|cpc|atari|c64|amiga|pc|web)/', None),   # the folder's own platform
    (r'^c/platform/atarist/', {'st'}),
    (r'^c/platform/(host|sim6502)/', {'host'}),
    (r'^c/cpu/z80/', {'mz', 'zx', 'cpc'}),
    (r'^c/cpu/6502/', {'atari', 'c64'}),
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
    (r'^(replay\.py|lockstep_test\.py)$|^ci/emucfg_net/', {'mz'}),
    (r'^(c64|make_c64|build_c64)', {'c64'}),
    (r'^(atari|make_atari|build_atari)', {'atari'}),
    (r'^(amiga|make_amiga|build_amiga)', {'amiga'}),
    (r'^(st_|make_st|build_st)', {'st'}),
    (r'^(pc_|build_pc)', {'pc'}),
    (r'^(web|build_web|browser_|webpage)', {'web'}),
    (r'^(build_host\.sh|fresh_test\.sh|host_sources\.sh|test_portable\.sh|softnet_test\.sh|sim6502\.py|build_netsim\.sh|lobby_test\.py)$', {'host'}),
]


def touches(path):
    """the platforms a changed file touches: an empty set for docs, ALL for anything shared or unknown"""
    if DOCS.search(path): return set()
    for pat, plats in SOURCE:
        m = re.match(pat, path)
        if m: return plats if plats is not None else {m.group(1)}
    if path.startswith('tools/'):
        for pat, plats in TOOLS:
            if re.search(pat, path[len('tools/'):]): return plats
    return ALL                     # c/core, c/common, c/CMakeLists.txt, relay/, tests/, the workflows, tools/ci, ...


# The jobs: a job key, and the platforms it involves; a matrix job lists its entries, each with its platforms.
# A job of no platform ('all' only) runs when everything does.
JOBS = {
    'build': {
        'lint': {'mz', 'zx', 'cpc'},           # tools/lint_core.py: the shared code and the Z80 platforms' (z88dk)
        'host': {'host'},
        'z80': [({'mz'}, {'name': 'MZ-800', 'platform': 'mz', 'dir': 'c', 'files': 'bomber.mzf'}),
                ({'zx'}, {'name': 'ZX Spectrum 48K', 'platform': 'zx', 'dir': 'zx', 'files': 'bomber.tap'}),
                ({'zx'}, {'name': 'ZX Spectrum 128K', 'platform': 'zx128', 'dir': 'zx128', 'files': 'bomber.tap'}),
                ({'cpc'}, {'name': 'Amstrad CPC', 'platform': 'cpc', 'dir': 'cpc', 'files': 'bomber.cpc bomber.dsk'})],
        'mos': [({'atari'}, {'name': 'Atari XL/XE', 'script': 'build_atari.py --net', 'dir': 'atari'}),   # the FujiNet build is the release
                ({'c64'}, {'name': 'Commodore 64', 'script': 'build_c64.py', 'dir': 'c64'})],
        'amiga': {'amiga'}, 'st': {'st'}, 'pc': {'pc'}, 'web': {'web'},
    },
    'test': {
        'portable': {'host'}, 'web': {'web'}, 'relay': {'host'}, 'z80': {'zx', 'cpc'},
    },
    'emulators': {
        'pc': {'pc'}, 'web': {'web'}, 'st': {'st'}, 'amiga': {'amiga'}, 'c64': {'c64'}, 'atari': {'atari'},
        'cross': [({'web', 'pc', 'cross'}, {'pair': 'web pc'}), ({'web', 'pc', 'cross'}, {'pair': 'pc web'})],   # each one hosting
        'mz': [({'mz'}, {'test': 'replays and a match'}), ({'mz', 'zx', 'cross'}, {'test': 'mz zx'}),
               ({'mz', 'zx', 'cross'}, {'test': 'zx mz'}), ({'mz', 'cpc', 'cross'}, {'test': 'mz cpc'}),
               ({'cpc', 'zx', 'cross'}, {'test': 'cpc zx'})],
    },
}


for _job, _spec in JOBS['build'].items():     # GAME_VERSION's change: every build and its size check
    for _plats in ([p for p, _ in _spec] if isinstance(_spec, list) else [_spec]): _plats.add('version')
JOBS['test']['portable'].add('version')          # and the host simulator's replays (build.host: a build above)


def plan(workflow, touched):
    """{job: bool, or {"include": [...]} / false for a matrix job}"""
    out = {}
    for job, spec in JOBS[workflow].items():
        if isinstance(spec, list):
            inc = [e for plats, e in spec if plats & touched]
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


if __name__ == '__main__':
    args = sys.argv[1:]
    files = [l.strip() for l in sys.stdin if l.strip()] if not sys.stdin.isatty() else []
    if args and args[0] == '--explain':
        for f in files: print(f'{f}: {" ".join(sorted(touches(f))) or "(docs)"}')
        t = touched_by(files)
        for wf in JOBS:
            for job, v in plan(wf, t).items():
                if v: print(f'  {wf}.{job}' + (': ' + ', '.join(next(iter(e.values())) for e in v['include']) if isinstance(v, dict) else ''))
        sys.exit(0)
    wf = args[0]
    t = ALL if '--all' in args else touched_by(files)
    run = plan(wf, t)
    if '--passed' in args:
        run = without(run, json.load(open(args[args.index('--passed') + 1])))
    print(f'touched: {" ".join(sorted(t)) or "docs only"}', file=sys.stderr)
    print(json.dumps(run, indent=1))
    if os.environ.get('GITHUB_OUTPUT'):
        with open(os.environ['GITHUB_OUTPUT'], 'a') as o: o.write(f'run={json.dumps(run)}\n')
