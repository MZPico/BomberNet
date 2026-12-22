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
(an API call that fails: no override, the check as it is). Exit 0: fine; 1: the recordings changed without it.
"""
import json, os, re, subprocess, sys

LABEL = 'recordings-only'
TRAILER = re.compile(r'^Recordings-Only:[ \t]*(\S.*)$', re.M | re.I)
GAME_H = 'c/core/game.h'
ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))


def git(*a):
    return subprocess.run(['git', '-C', ROOT, *a], check=True, capture_output=True, text=True).stdout


def build_id(rev):
    """BUILD_ID's value in game.h at rev (None: no such line)"""
    try: text = git('show', f'{rev}:{GAME_H}')
    except subprocess.CalledProcessError: return None
    m = re.search(r'^\s*#\s*define\s+BUILD_ID\s+(\S+)', text, re.M)
    return int(m.group(1), 0) if m else None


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


def hx(v): return 'none' if v is None else f'{v:#06x}'


def main(argv):
    base = argv[0] if argv else 'origin/main'
    head = argv[1] if len(argv) > 1 else 'HEAD'
    mb = git('merge-base', base, head).strip()
    changed = [l.split('\t', 1)[1] for l in git('diff', '--name-status', '--diff-filter=M', mb, head, '--', 'tests/recordings/').splitlines()
               if l.endswith('.bnr')]
    if not changed:
        print('build_id: no recording changed'); return 0
    old, new = build_id(mb), build_id(head)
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


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
