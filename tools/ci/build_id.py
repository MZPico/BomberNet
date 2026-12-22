#!/usr/bin/env python3
"""A recording changed means the simulation changed: then BUILD_ID (c/core/game.h) must change too (#128).

  tools/ci/build_id.py [BASE [HEAD]]     default: origin/main and HEAD (the files changed since their merge base)

A recording (tests/recordings/*.bnr) holds the state hash of every game frame; a change to the simulation or the
hashed state changes those hashes, so its pull request regenerates the recordings (docs/development.md). A machine
of the old build would then desync with one of the new from the first frame: BUILD_ID keeps them out of each
other's rooms, and only a bump does. So a pull request that changes an existing recording (a new one, or one
removed, says nothing) fails here unless it changes BUILD_ID as well.

A deliberate recording-only change (the keys re-recorded, the header's frame count, a recording replaced by a
better one of the same build): label the pull request "recordings-only" and re-run the job, or put the trailer
"Recordings-Only: <why>" in one of its commit messages.

In CI (a pull_request event): GITHUB_EVENT_PATH names the pull request, GH_TOKEN reads its labels and commits
(an API call that fails: no override, the check as it is). Exit 0: fine; 1: the recordings changed without it,
or BUILD_ID is not a "#define BUILD_ID <number>" in c/core/game.h any more (then the script needs its new place).
  tools/ci/build_id.py --self-test     the parser and the diff rules on a scratch repository
"""
import json, os, re, subprocess, sys

LABEL = 'recordings-only'
TRAILER = re.compile(r'^Recordings-Only:[ \t]*(\S.*)$', re.M | re.I)
GAME_H = 'c/core/game.h'
ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))


def git(*a):
    return subprocess.run(['git', '-C', ROOT, *a], check=True, capture_output=True, text=True).stdout


class Unreadable(Exception): pass


def parse_build_id(text):
    """BUILD_ID's value from game.h's text: a literal, in parentheses or not (0x0801, (0x0802), 2049u);
    Unreadable when there is no such define or its value is not a plain number"""
    m = re.search(r'^[ \t]*#[ \t]*define[ \t]+BUILD_ID\b[ \t]*(.*)$', text, re.M)
    if not m: raise Unreadable('no #define BUILD_ID')
    v = re.sub(r'/\*.*?(\*/|$)|//.*$', '', m.group(1)).strip()
    while v.startswith('(') and v.endswith(')'): v = v[1:-1].strip()
    v = re.sub(r'(?i)(?<=[0-9a-f])[ul]+$', '', v)          # C suffixes: 0x0801u, 2049UL
    try: return int(v, 0)
    except ValueError: raise Unreadable(f'#define BUILD_ID {m.group(1).strip()!r}: not a plain number')


def build_id(rev):
    """BUILD_ID's value in game.h at rev; Unreadable when the file or the define is not there or not plain"""
    try: text = git('show', f'{rev}:{GAME_H}')
    except subprocess.CalledProcessError: raise Unreadable(f'no {GAME_H} at {rev}')
    return parse_build_id(text)


def changed_recordings(mb, head):
    """the recordings whose contents changed: modified, retyped, or renamed and changed (a pure rename, R100,
    and a new or removed recording say nothing)"""
    out = []
    for l in git('diff', '--name-status', '-M', '--diff-filter=MRT', mb, head, '--', 'tests/recordings/').splitlines():
        st, *paths = l.split('\t')
        if paths[-1].endswith('.bnr') and st != 'R100': out.append(paths[-1])
    return out


def override(mb, head):
    """why the pull request may change recordings alone, or None"""
    ev = os.environ.get('GITHUB_EVENT_PATH')
    if not ev or os.environ.get('GITHUB_EVENT_NAME') != 'pull_request':     # here: the commits' messages from git
        m = TRAILER.search(git('log', '--format=%B', f'{mb}..{head}'))
        return m and 'a commit\'s trailer Recordings-Only: ' + m.group(1).strip()
    n = json.load(open(ev))['pull_request']['number']
    repo = os.environ.get('GITHUB_REPOSITORY', '')
    def api(path, q):
        r = subprocess.run(['gh', 'api', '--paginate', f'repos/{repo}/{path}', '--jq', q], capture_output=True, text=True)
        if r.returncode: print(f'::warning::gh api {path}: {r.stderr.strip()[:200]} (no override read)'); return ''
        return r.stdout
    if LABEL in api(f'issues/{n}/labels', '.[].name').split('\n'): return f'the label {LABEL}'
    for msg in json.loads('[' + ','.join(l for l in api(f'pulls/{n}/commits', '.[].commit.message | tojson').split('\n') if l) + ']'):
        m = TRAILER.search(msg)
        if m: return 'a commit\'s trailer Recordings-Only: ' + m.group(1).strip()
    return None


def hx(v): return f'{v:#06x}'


def main(argv):
    base = argv[0] if argv else 'origin/main'
    head = argv[1] if len(argv) > 1 else 'HEAD'
    mb = git('merge-base', base, head).strip()
    changed = changed_recordings(mb, head)
    if not changed:
        print('build_id: no recording changed'); return 0
    try: old, new = build_id(mb), build_id(head)
    except Unreadable as e:
        print(f'::error file={GAME_H}::recordings changed ({", ".join(changed)}), and BUILD_ID could not be read: {e}. '
              f'tools/ci/build_id.py reads "#define BUILD_ID <number>" in {GAME_H}; if it moved, update the script.')
        return 1
    if old != new:
        print(f'build_id: {len(changed)} recording(s) changed, BUILD_ID {hx(old)} -> {hx(new)}: ok'); return 0
    why = override(mb, head)
    if why:
        print(f'build_id: {len(changed)} recording(s) changed with BUILD_ID {hx(new)} as it was, allowed by {why}'); return 0
    print(f'::error file={GAME_H}::recordings changed ({", ".join(changed)}) but BUILD_ID stays {hx(new)}. A changed '
          'recording means changed hashes: the simulation or the hashed state changed, and the old and the new build '
          'would desync in a room. Bump BUILD_ID in c/core/game.h (docs/development.md). A deliberate recording-only '
          f'change: label the pull request "{LABEL}" and re-run this job, or add the trailer "Recordings-Only: <why>" '
          'to a commit message.')
    return 1


def self_test():
    """the parser, and changed_recordings / main on a scratch repository: exit 0 when right"""
    import contextlib, io, tempfile
    global ROOT
    for k in ('GITHUB_EVENT_PATH', 'GITHUB_EVENT_NAME'):   # hermetic: the scratch repository's own commits, never the API
        os.environ.pop(k, None)
    bad = []
    def check(what, got, want):
        if got != want: bad.append(f'{what}: {got!r} != {want!r}')
    for text, want in [('#define BUILD_ID  0x0801          /* bump ... */', 0x0801), ('# define BUILD_ID (0x0802)', 0x0802),
                       ('#define BUILD_ID ( 2049u ) // x', 2049), ('#ifndef BUILD_ID\n#define BUILD_ID 0x0803\n#endif', 0x0803)]:
        check(text, parse_build_id(text), want)
    for text in ['#define BUILD_ID (BASE + 1)', '#define BUILD_IDX 5', '/* none */', '#define BUILD_ID']:
        try: parse_build_id(text); bad.append(f'{text!r}: no Unreadable')
        except Unreadable: pass
    def quiet_main(base):                        # (its ::error lines would annotate the pull request)
        with contextlib.redirect_stdout(io.StringIO()): return main([base, 'HEAD'])
    with tempfile.TemporaryDirectory() as d:
        ROOT = d
        def sh(*a): git(*a)
        def write(path, data):
            os.makedirs(os.path.dirname(os.path.join(d, path)), exist_ok=True)
            with open(os.path.join(d, path), 'wb') as f: f.write(data)
        def commit(msg): sh('add', '-A'); sh('-c', 'user.name=t', '-c', 'user.email=t@t', 'commit', '-q', '--allow-empty', '-m', msg)
        def rev(): return git('rev-parse', 'HEAD').strip()
        sh('init', '-q'); write(GAME_H, b'#define BUILD_ID 0x0801\n'); write('tests/recordings/a.bnr', bytes(range(200)) * 5)
        commit('base'); base = rev()
        def case(what, want, steps):
            sh('checkout', '-q', '-B', 't', base)
            for s in steps: s()
            commit(what); check(what, quiet_main(base), want)
        mv = lambda: sh('mv', 'tests/recordings/a.bnr', 'tests/recordings/b.bnr')
        case('a recording modified', 1, [lambda: write('tests/recordings/a.bnr', bytes(range(200)) * 5 + b'x')])
        case('renamed only', 0, [mv])
        case('renamed and modified', 1, [mv, lambda: write('tests/recordings/b.bnr', bytes(range(200)) * 5 + b'x')])
        case('a new recording', 0, [lambda: write('tests/recordings/n.bnr', b'new')])
        case('modified with a bump', 0, [lambda: write('tests/recordings/a.bnr', b'y'), lambda: write(GAME_H, b'#define BUILD_ID (0x0802)\n')])
        case('modified, BUILD_ID gone', 1, [lambda: write('tests/recordings/a.bnr', b'y'), lambda: write(GAME_H, b'/* moved */\n')])
        case('modified, BUILD_ID an expression', 1, [lambda: write('tests/recordings/a.bnr', b'y'), lambda: write(GAME_H, b'#define BUILD_ID (B + 1)\n')])
        sh('checkout', '-q', '-B', 't', base); write('tests/recordings/a.bnr', b'y'); commit('modified\n\nRecordings-Only: keys re-recorded')
        check('modified with the trailer', quiet_main(base), 0)
    print('build_id self-test: ' + ('ok' if not bad else 'FAILED\n  ' + '\n  '.join(bad)))
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(self_test() if sys.argv[1:] == ['--self-test'] else main(sys.argv[1:]))
