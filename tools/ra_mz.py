#!/usr/bin/env python3
"""Run-ahead experiment on the MZ-800 (not a test of the suite): two headless
mz800emu with the MZPico card in a lasting room, A and B of any builds, the
players' keys from a recording, A's frames logged at each frame sync's entry
(the Z80 cycles, the idle the game measured for the frame before, the lead),
the hashes compared.

  RELAY_TCP_PORT=28866 A_BUILD=build/mzra B_BUILD=build/mz0 KEYS=tests/recordings/dm4.bnr MODE=1 \
  RA_LOG=build/ra/mz.csv B_STALL=8,1 tools/ra_mz.py 600
  B_STALL=n,k: every n of A's frames B stands still for k of its frames (jitter on the way)
"""
import sys, os, base64, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
TCP = os.environ.get('RELAY_TCP_PORT', '8766')
cfg = os.path.join(ROOT, 'build', f'emucfg_net_{TCP}')
os.makedirs(cfg, exist_ok=True)
open(os.path.join(cfg, 'mz800emu.ini'), 'w').write(open(os.path.join(ROOT, 'tools', 'ci', 'emucfg_net', 'mz800emu.ini')).read()
                                                   .replace('127.0.0.1:8766', f'127.0.0.1:{TCP}'))
os.environ['MZ800EMU_CFG'] = cfg
os.environ.setdefault('MZ800EMU_REALTIME', '1')             # the match runs both at once, in real time (match())
from emu import Emu, sym_from_map

E = os.environ.get
N = int(sys.argv[1]) if len(sys.argv) > 1 else 600
LOCAL_A, LOCAL_B, MODE = int(E('LOCAL_A', 2)), int(E('LOCAL_B', 2)), int(E('MODE', 1))
B_STALL = [int(x) for x in E('B_STALL', '0,0').split(',')]
UP, DOWN, RIGHT, LEFT, FIRE = 0x01, 0x02, 0x04, 0x08, 0x10
SETS = ({UP: 'UP', DOWN: 'DOWN', RIGHT: 'RIGHT', LEFT: 'LEFT', FIRE: 'SPACE'},
        {UP: 'W', DOWN: 'S', RIGHT: 'D', LEFT: 'A', FIRE: 'E'})
kd = open(E('KEYS', 'tests/recordings/dm4.bnr'), 'rb').read()
krec = [kd[16 + i * 6:20 + i * 6] for i in range((len(kd) - 16) // 6)]


class Inst:
    def __init__(self, name, build):
        self.name, self.map = name, os.path.join(build, 'bomber.map')
        self.e = Emu(); self.e.load_mzf(os.path.join(build, 'bomber.mzf'))
        self.held = set(); self.seen = {}; self.drive = False
        self.F = self.S('_flush_screen')
    def S(self, n): return sym_from_map(self.map, n)
    def rd(self, a, n): return base64.b64decode(self.e.mem(a, n)['data_b64'])
    def r8(self, n): return self.rd(self.S(n), 1)[0]
    def r16(self, n): b = self.rd(self.S(n), 2); return b[0] | b[1] << 8
    def wr(self, n, bs): self.e.call('mem_write', {'addr': self.S(n), 'data_hex': bytes(bs).hex()})
    def rows(self):
        d = self.rd(self.S('_lobby_lines'), 8 * 31)
        return [d[i * 31:(i + 1) * 31].split(b'\0')[0].decode('latin-1') for i in range(8)]
    def has(self, s): return any(s in r for r in self.rows())
    def keys(self, want):
        want = set(want)
        for k in self.held - want: self.e.release(k)
        for k in want - self.held: self.e.press(k)
        self.held = want
    def go(self, addr):                                    # start running to addr (mz800emu has no cycle cap for it)
        for _ in range(200):
            r = self.e.call('run_until_addr', {'addr': addr}, check=False)
            if r.get('success'): return
            time.sleep(0.005)
        raise RuntimeError('run_until_addr refused')
    def pc_when_stopped(self):
        while True:
            s = self.e.call('get_state', check=False)
            if s.get('success') and not s['data'].get('running'):
                r = self.e.call('get_registers', check=False)
                if r.get('success'): return r['data']['PC']
            time.sleep(0.0005)
    def stopped(self):                                     # the PC if stopped, else None
        s = self.e.call('get_state', check=False)
        if s.get('success') and not s['data'].get('running'):
            r = self.e.call('get_registers', check=False)
            if r.get('success'): return r['data']['PC']
        return None
    def flush(self):
        run({self: self.F})
    def after_flush(self):
        if self.r8('_title_mode') != 0: return
        f = self.r16('_frame_no')
        if f >= 16: self.seen[(self.r16('_match_seed'), (f // 16) * 16)] = self.r16('_state_hash')
        if self.drive:
            first = 0 if self is a else 2
            r = krec[(f - 1) % len(krec)]
            self.keys({k for j in range(2) for bit, k in SETS[j].items() if r[first + j] & bit})


a, b = Inst('A', E('A_BUILD', 'build/mzra')), Inst('B', E('B_BUILD', 'build/mz0'))


SLICE = 70_000                                         # cycles a turn, about one TV frame


def run(targets):
    """the machines to their addresses one after the other (as tools/lockstep_test.py: a machine
    never waits for one that is stopped, the keys go d frames ahead)"""
    for m, ad in targets.items():
        m.go(ad)
        m.pc_when_stopped()
        if ad == m.F: m.after_flush()


def match(n, at_sync, stall):
    """the match: both machines run at the same time, in real time (MZ800EMU_REALTIME), A through
    SYNC (at_sync()) and its flush, B through its flushes, until A's n-th flush; stall(i): B stands
    still during A's frame i. Not one machine after the other to its flush (run): a run-ahead
    machine sends its keys for its agreed frame + d, up to its lead later than a lockstep one, so
    the lockstep machine waits for keys the stopped machine has not sent yet. It waited alone,
    and free headless mz800emu runs ~37x real time: 10 s of its clock in a fraction of a second,
    CONNECTION LOST, the card's leave (#82)."""
    path = {a: [SYNC, a.F], b: [b.F]}
    nxt = {a: 0, b: 0}
    running = set()
    done = 0
    while done < n:
        held = stall(done)
        for m in (a, b):
            if m not in running and not (m is b and held):
                m.go(path[m][nxt[m]]); running.add(m)
        for m in list(running):
            pc = m.stopped()
            if pc is None: continue
            running.discard(m)
            ad = path[m][nxt[m]]
            if pc != ad: raise RuntimeError(f'{m.name} stopped at {pc:04x}, not at {ad:04x}')
            nxt[m] = (nxt[m] + 1) % len(path[m])
            if ad == SYNC: at_sync()
            if ad == m.F:
                m.after_flush()
                if m is a: done += 1
        time.sleep(0.0005)
    for m in running: m.e.call('pause')                # the end: both stopped where they are


def frames(n):
    for _ in range(n): run({a: a.F, b: b.F})


def tap(m, key, n=3):
    m.keys(m.held | {key}); frames(n); m.keys(m.held - {key}); frames(1)


def until(cond, secs, what):
    t = time.time()
    while time.time() - t < secs:
        if cond(): return
        frames(1)
    for m in (a, b): print(f'{m.name} lines:', ' | '.join(r.strip() for r in m.rows()), flush=True)
    raise SystemExit(f'FAILED: {what}')


try:
    t0 = time.time()
    frames(4)
    a.wr('_menu_mode', [MODE]); a.wr('_menu_net', [1]); a.wr('_menu_local', [LOCAL_A])
    b.wr('_menu_net', [2]); b.wr('_menu_local', [LOCAL_B])
    frames(2)
    tap(a, 'SPACE', 4)
    until(lambda: a.has('CHOOSE A ROOM CODE') and a.rd(a.S('_net_code'), 4) == b'----', 20, 'A: the code entry')
    tap(a, 'SPACE', 4)
    until(lambda: a.has('ROOM ') and a.has('BREAK LEAVE'), 30, 'A: in its room')
    code = a.rd(a.S('_net_code'), 4)
    tap(b, 'SPACE', 4)
    until(lambda: b.has('TYPE THE ROOM CODE') and b.rd(b.S('_net_code'), 4) == b'----', 20, 'B: the code entry')
    b.wr('_net_code', code); frames(2)
    tap(b, 'SPACE', 4)
    until(lambda: b.has('MACHINE 1 STARTS') and a.has('SPACE START'), 30, 'B in A\'s room')
    until(lambda: a.r8('_lobby_brk') == 0 and a.r8('_lb_held') == 0, 30, 'A: keys up')
    tap(a, 'SPACE')
    until(lambda: a.r8('_title_mode') == 0 and b.r8('_title_mode') == 0, 60, 'the match started')
    print(f'room {code.decode()}: in game, delay {a.r8("_net_delay")} {b.r8("_net_delay")}, seats {a.r8("_net_total")} | {time.time() - t0:.0f} s', flush=True)
    a.drive = b.drive = True
    if E('RA_CAP'): a.wr('_net_runahead_cap', [int(E('RA_CAP'))])   # 0: the run-ahead build in plain lockstep

    def sym(n):
        try: return a.S(n)
        except SystemExit: return None
    SYNC = a.S('_plat_frame_sync')
    LS, NF, SH, ID = sym('_lead_max'), a.S('_net_frame'), sym('_shown'), sym('_plat_frame_idle')
    log = []

    def at_sync():
        cyc = a.e.cycles()
        nf = a.rd(NF, 2); sh = a.rd(SH, 2) if SH else nf
        lead = ((sh[0] | sh[1] << 8) + 1 - (nf[0] | nf[1] << 8)) & 0xffff if SH else 0
        log.append((cyc, a.rd(ID, 1)[0] if ID else 0, a.rd(LS, 1)[0] if LS else 0, lead, a.r8('_net_delay'), a.r16('_frame_no'),
                    a.r8('_title_mode')))
    match(N, at_sync, lambda i: B_STALL[0] and i % B_STALL[0] == B_STALL[0] - 1)
    if E('SHOT'): a.e.screenshot('build/ra/mz_A.png'); b.e.screenshot('build/ra/mz_B.png')
    for m in (a, b): print(m.name, 'net_frame', m.r16('_net_frame'), 'title', m.r8('_title_mode'), 'waiting', m.r8('_net_waiting'), 'delay', m.r8('_net_delay'))
    print(f'frames: A {a.r16("_frame_no")} B {b.r16("_frame_no")} abort {a.r8("_net_abort")}/{b.r8("_net_abort")}', flush=True)
    common = sorted(set(a.seen) & set(b.seen))
    mism = [k for k in common if a.seen[k] != b.seen[k]]
    print(f'the match: {len(common)} hashed frames compared, {len(mism)} mismatches')
    if E('RA_LOG'):
        with open(E('RA_LOG'), 'w') as fo:
            fo.write('sync_in,idle_prev,lead_max,lead,delay,frame_no,title\n')
            for r in log: fo.write(','.join(map(str, r)) + '\n')
    print(f'done {time.time() - t0:.0f} s')
    sys.exit(1 if mism or not common else 0)
finally:
    a.e.close(); b.e.close()
