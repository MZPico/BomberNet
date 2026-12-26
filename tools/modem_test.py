#!/usr/bin/env python3
"""The Hayes modem drivers' hang-up (#164), without the game: a small
program (tests/modem_hangup.c) with the Atari ST's or the PC's tcp_modem.c
dials, leaves the call with its send buffer full, dials again. It runs in
Hatari or DOSBox-X, its serial port on tools/st_modem.py; the calls end in a
TCP server here.

  tools/modem_test.py st|pc [case ...]    default: every case
    full    the hang-up waits for the buffer, then for the quiet second: the
            first call gets its bytes and no more (no "+++", no ATH, no
            ATDT), and is over before the second is dialled
    deaf    the modem misses the first "+++" (st_modem.py: ST_MODEM_DEAF=1):
            the driver sees that the call is still up and hangs up again
            before it dials (the ATH lost to the old call; no ATDT in it)
    deaf2   it misses the second one too: no dial, the open fails; the third
            hang-up, at the program's end, ends the call
    late    the first dial connects only after the driver gave it up (20 s;
            ST_MODEM_DIAL_HOLD): hung up before the second one
    stardot, oldnet, retro    other firmwares' answers to the hang-up (ST_MODEM_FW)
    closed, closed_stardot, closed_retro    the far end closes the call while
            the driver hangs up (as the relay does when a room is left)
    tail, tail_stardot    the far end closes the call before the last bytes
            sent: the modem takes them for a command begun

No window: SDL's dummy display. Results and logs: build/modem_test/<machine>_<case>/."""
import os, shutil, socket, subprocess, sys, threading, time

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
WATCOM = os.environ.get('WATCOM') or os.path.expanduser('~/src/openwatcom')
TOS = os.path.join(ROOT, 'build', 'st', 'rom', 'etos192uk.img')
CASES = ('late', 'full', 'deaf', 'deaf2', 'stardot', 'oldnet', 'retro', 'closed', 'closed_stardot', 'closed_retro', 'tail', 'tail_stardot')
AT_ONCE = 3                                          # emulators side by side: they run in real time


def build(machine, out, port, tail):
    tail = ['-dTEST_TAIL' if machine == 'pc' else '-DTEST_TAIL'] if tail else []
    src = os.path.join(ROOT, 'tests', 'modem_hangup.c')
    if machine == 'st':
        exe = f'{out}/hd/AUTO/TEST.PRG'
        os.makedirs(os.path.dirname(exe))
        cmds = [['m68k-atari-mint-gcc', '-O2', '-std=gnu99', '-m68000', '-fomit-frame-pointer', '-Wall', '-s', f'-DTEST_PORT={port}', *tail,
                 f'-I{ROOT}/c/common', f'-I{ROOT}/c/core', src, f'{ROOT}/c/platform/atarist/tcp_modem.c', '-o', exe]]
        env = None
    else:
        os.makedirs(f'{out}/hd')
        env = dict(os.environ, WATCOM=WATCOM, INCLUDE=f'{WATCOM}/h', PATH=f'{WATCOM}/binl64:' + os.environ['PATH'])
        wcc = ['wcc', '-q', '-bt=dos', '-ms', '-0', '-ox', '-w3', f'-dTEST_PORT={port}', *tail]
        cmds = [wcc + [f'-fo={out}/test.obj', src], wcc + [f'-fo={out}/modem.obj', f'{ROOT}/c/platform/pc/tcp_modem.c'],
                ['wlink', 'option', 'quiet', 'system', 'dos', 'name', f'{out}/hd/TEST.EXE', 'file', f'{out}/test.obj,{out}/modem.obj']]
    for c in cmds:
        r = subprocess.run(c, capture_output=True, text=True, env=env, cwd=out)
        if r.returncode: raise RuntimeError(f'{c[0]} failed: ' + (r.stdout + r.stderr)[-3000:])   # (sys.exit in a thread says nothing)


def free_port():
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        return s.getsockname()[1]


def run(machine, case):
    out = os.path.join(ROOT, 'build', 'modem_test', f'{machine}_{case}')
    shutil.rmtree(out, ignore_errors=True); os.makedirs(out)
    size = 400 if machine == 'st' else 1400          # tests/modem_hangup.c's FILL
    srv = socket.create_server(('127.0.0.1', 0))
    calls = []                                       # each call's bytes, in the order they came in

    def serve(s, got, close):
        while True:
            if close and len(got) >= size: time.sleep(0.3); return s.close()
            try: d = s.recv(4096)
            except OSError: return
            if not d: return s.close()
            got += d

    def accept():
        while True:
            try: s, _ = srv.accept()
            except OSError: return
            calls.append(bytearray()); threading.Thread(target=serve, args=(s, calls[-1], case.startswith(('closed', 'tail')) and len(calls) == 1), daemon=True).start()
    threading.Thread(target=accept, daemon=True).start()
    build(machine, out, srv.getsockname()[1], case.startswith('tail'))
    menv = dict(os.environ, ST_MODEM_DEAF={'deaf': '1', 'deaf2': '2'}.get(case, '0'), ST_MODEM_DIAL_HOLD=f'{out}/hd/GAVEUP.TXT' if case == 'late' else '',
                ST_MODEM_FW=next((f for f in ('stardot', 'oldnet', 'retro') if case.endswith(f)), ''))
    env = dict(os.environ, SDL_VIDEODRIVER='dummy', SDL_AUDIODRIVER='dummy')
    for v in ('DISPLAY', 'WAYLAND_DISPLAY'): env.pop(v, None)
    mlog, tool = f'{out}/modem.log', [sys.executable, f'{ROOT}/tools/st_modem.py']
    procs = []
    try:
        if machine == 'st':
            link = f'{out}/serial'
            procs.append(subprocess.Popen(tool + [link, '--log', mlog], env=menv))
            t = time.time()
            while not os.path.exists(link) and time.time() - t < 5: time.sleep(0.05)
            open(f'{out}/hatari.cfg', 'w').close()
            cmd = ['hatari', '--configfile', f'{out}/hatari.cfg', '--tos', TOS, '--machine', 'st', '--memsize', '1', '--harddrive', f'{out}/hd',
                   '--fast-forward', 'no', '--sound', 'off', '--confirm-quit', 'no', '--window', '--rs232-in', link, '--rs232-out', link]
        else:
            port = free_port()
            procs.append(subprocess.Popen(tool + ['--listen', str(port), '--log', mlog], env=menv))
            t = time.time()
            while time.time() - t < 5 and not (os.path.exists(mlog) and 'listening' in open(mlog).read()): time.sleep(0.05)
            open(f'{out}/dosbox.conf', 'w').write(f"""[sdl]
output=surface
[dosbox]
machine=svga_s3
memsize=1
[cpu]
core=normal
cputype=286
cycles=fixed 3000
[mixer]
nosound=true
[serial]
serial1=nullmodem server:127.0.0.1 port:{port} transparent:1
serial2=disabled
[autoexec]
mount c "{out}/hd"
c:
TEST.EXE
""")
            cmd = ['dosbox-x', '-conf', f'{out}/dosbox.conf', '-fastlaunch', '-nopromptfolder', '-defaultmapper']
        procs.append(subprocess.Popen(cmd, stdout=open(f'{out}/emulator.log', 'w'), stderr=subprocess.STDOUT, env=env, cwd=out))
        res, t = '', time.time()
        while time.time() - t < 150 and 'done' not in res:
            time.sleep(0.25)
            try: res = open(f'{out}/hd/RESULT.TXT').read()
            except FileNotFoundError: pass
        time.sleep(0.3)
    finally:
        for p in reversed(procs):
            p.kill(); p.wait()
        srv.close()
    fill = bytes(97 + i % 26 for i in range(size))
    log = [l.split(' ', 1)[1] for l in open(mlog).read().splitlines()]
    ends = [l.split(':')[0].split(' (')[0] if l.startswith('dial') else 'hung up' for l in log if l.startswith(('dial', 'hung up'))]
    first, second = (bytes(c) for c in (calls + [b'', b''])[:2])
    bad = []
    if res.split()[:6] != ['present', '1', 'first', '4' if case == 'late' else '0', 'second', '4' if case == 'deaf2' else '0']: bad.append(f'the driver said: {res.strip() or "nothing"}')
    n = 1 if case == 'deaf2' else 2
    if len(calls) != n: bad.append(f'{len(calls)} calls, not {n}')
    if case == 'late': fill = b''                    # (it never had the call)
    if not first.startswith(fill): bad.append(f'the first call got {len(first)} bytes, not the {len(fill)} sent to it')
    if b'ATDT' in first: bad.append('the second dial went into the first call')
    if not case.startswith('deaf') and first != fill: bad.append(f'after its bytes the first call got {first[len(fill):]!r}')
    if first.count(b'+++') != {'deaf': 1, 'deaf2': 2}.get(case, 0) and case.startswith('deaf'): bad.append('the modem was not deaf: nothing tested')
    if n == 2 and second != b'SECOND': bad.append(f'the second call got {second!r}')
    if ends != ['dial 127.0.0.1', 'hung up'] * n: bad.append(f'the calls did not end one before the other: {ends}')
    if bad: print(f'{machine} {case}: FAILED'); [print('  ' + b) for b in bad]; print('  the modem\'s log:'); [print('    ' + l) for l in log[-14:]]
    else: print(f'{machine} {case}: ok, {time.time() - t:.0f} s: ' + ('no second dial while the first call is up' if n == 1 else f'the first call over before the second dial, its {len(fill)} bytes whole'))
    return not bad


if __name__ == '__main__':
    machine, cases = sys.argv[1], sys.argv[2:] or CASES
    ok = [None] * len(cases)
    slots = threading.Semaphore(AT_ONCE)
    def one(i):
        with slots: ok[i] = run(machine, cases[i])
    ts = [threading.Thread(target=one, args=(i,)) for i in range(len(cases))]
    for t in ts: t.start()
    for t in ts: t.join()
    sys.exit(0 if all(ok) else 1)
