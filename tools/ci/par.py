#!/usr/bin/env python3
"""Runs a list of test commands side by side, each one's output kept apart
and shown whole when it ends, so a failure reads as it would alone.

  tools/ci/par.py [-j N] [--shard I/N] [--only REGEX] [--port BASE] [--timeout S] TASKS
      TASKS: a file (- for stdin) of lines "name: shell command" ('#' comments,
      blank lines skipped), the longest first (they start in that order)

Each task runs under bash with its own ports, so that tasks with relays of
their own do not meet:
  PORT, RELAY_PORT    BASE + 100 * (the task's place in the whole list); the
                      task may use up to PORT + 99 (tools/lobby_test.py: +10 .. +70)
  RELAY_TCP_PORT      PORT + 1
  TASK, TASK_LOG      its name, its output file (build/par/NAME.log)
  MZ800EMU_LOG        build/par/NAME.mz800emu.log (tools/emu.py)
-j N      at most N at a time (default: the processors, nproc)
--shard I/N   only every Nth task from the Ith (1-based): the same list split
              between machines (the ports stay those of the whole list)
--only REGEX  only the tasks whose name matches
--timeout S   a task still running after S seconds (default 1200, PAR_TIMEOUT)
              is stopped and fails, its output shown
In GitHub Actions a passed task's output is folded (::group::), a failed one's
is not, and the step summary lists the failures. Exit status 1 when any task
failed. Every 60 s it says which tasks are still running.
"""
import argparse, os, re, signal, subprocess, sys, time

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
GHA = os.environ.get('GITHUB_ACTIONS') == 'true'

ap = argparse.ArgumentParser(description='side-by-side test commands')
ap.add_argument('-j', type=int, default=os.cpu_count() or 2)
ap.add_argument('--shard', default='1/1')
ap.add_argument('--only')
ap.add_argument('--port', type=int, default=int(os.environ.get('PAR_PORT', 20000)))
ap.add_argument('--timeout', type=float, default=float(os.environ.get('PAR_TIMEOUT', 1200)))
ap.add_argument('tasks')
args = ap.parse_args()

text = sys.stdin.read() if args.tasks == '-' else open(args.tasks).read()
tasks = []                                           # (place, name, command)
for line in text.splitlines():
    line = line.strip()
    if not line or line.startswith('#'): continue
    m = re.match(r'([\w.+-]+):\s+(.+)$', line)
    if not m: sys.exit(f'par.py: not "name: command": {line}')
    tasks.append((len(tasks), m.group(1), m.group(2)))
names = [t[1] for t in tasks]
dup = {n for n in names if names.count(n) > 1}
if dup: sys.exit(f'par.py: names twice: {" ".join(sorted(dup))}')
i, n = (int(x) for x in args.shard.split('/'))
tasks = [t for t in tasks if t[0] % n == i - 1 and (not args.only or re.search(args.only, t[1]))]
if not tasks: sys.exit('par.py: no task chosen')

os.makedirs(os.path.join(ROOT, 'build', 'par'), exist_ok=True)
print(f'{len(tasks)} tasks, {args.j} at a time: {" ".join(t[1] for t in tasks)}', flush=True)
pending, running, done = list(tasks), {}, []         # running: Popen -> (task, start, log path)
t_start = last_note = time.monotonic()


def finish(p, rc, why=''):
    (place, name, cmd), t0, log = running.pop(p)
    secs = time.monotonic() - t0
    out = open(log, errors='replace').read()
    ok = rc == 0
    done.append((name, ok, secs))
    head = f'{"passed" if ok else "FAILED"}: {name} ({secs:.0f} s{why})'
    if ok and GHA: print(f'::group::{head}\n$ {cmd}\n{out}::endgroup::', flush=True)
    elif ok: print(f'{head}\n$ {cmd}\n{out}', flush=True)
    else:
        print(f'\n{"=" * 20} {head}\n$ {cmd}\n{out}{"=" * 20} end of {name}', flush=True)
        if GHA: print(f'::error::{name} failed (exit {rc}{why}): {cmd}', flush=True)


def kill(p):
    try: os.killpg(p.pid, signal.SIGTERM)
    except ProcessLookupError: return
    try: p.wait(10)
    except subprocess.TimeoutExpired:
        try: os.killpg(p.pid, signal.SIGKILL)
        except ProcessLookupError: pass
        p.wait()


try:
    while pending or running:
        while pending and len(running) < args.j:
            task = pending.pop(0)
            place, name, cmd = task
            port = args.port + 100 * place
            log = os.path.join(ROOT, 'build', 'par', f'{name}.log')
            env = dict(os.environ, PORT=str(port), RELAY_PORT=str(port), RELAY_TCP_PORT=str(port + 1), TASK=name,
                       TASK_LOG=log, MZ800EMU_LOG=os.path.join(ROOT, 'build', 'par', f'{name}.mz800emu.log'),
                       PYTHONUNBUFFERED='1')
            p = subprocess.Popen(['bash', '-o', 'pipefail', '-c', cmd], cwd=ROOT, env=env, stdin=subprocess.DEVNULL,
                                 stdout=open(log, 'w'), stderr=subprocess.STDOUT, start_new_session=True)
            running[p] = (task, time.monotonic(), log)
        time.sleep(0.2)
        for p in list(running):
            rc = p.poll()
            if rc is not None:
                kill(p)                              # what it left behind (a relay, an emulator)
                finish(p, rc)
            elif time.monotonic() - running[p][1] > args.timeout:
                kill(p); finish(p, -1, f', stopped after {args.timeout:.0f} s')
        if time.monotonic() - last_note > 60:
            last_note = time.monotonic()
            print(f'[{last_note - t_start:.0f} s] running: ' + ', '.join(
                f'{t[1]} ({last_note - s:.0f} s)' for t, s, _ in running.values()), flush=True)
finally:
    for p in list(running): kill(p)

failed = [d for d in done if not d[1]]
print(f'\n{len(done) - len(failed)} of {len(done)} passed in {time.monotonic() - t_start:.0f} s; each one:')
for name, ok, secs in sorted(done, key=lambda d: -d[2]): print(f'  {secs:5.0f} s  {"ok    " if ok else "FAILED"} {name}')
if failed:
    print('FAILED: ' + ' '.join(d[0] for d in failed))
    if GHA and os.environ.get('GITHUB_STEP_SUMMARY'):
        with open(os.environ['GITHUB_STEP_SUMMARY'], 'a') as s:
            s.write(''.join(f'- **failed**: {d[0]} ({d[2]:.0f} s)\n' for d in failed))
sys.exit(1 if failed else 0)
