#!/usr/bin/env python3
"""Run-ahead experiment on the CPC (not a test of the suite): two emulated
CPCs with an M4 in a lasting room, A and B of any builds, the players' keys
from a recording, A's frames logged (sync entry, its return, the idle the
game measured, the lead), the hashes compared.

  A_BUILD=build/cpcra B_BUILD=build/cpc0 KEYS=tests/recordings/dm4.bnr MODE=1 \
  RELAY_PORT=28865 RA_LOG=build/ra/cpc.csv B_STALL=8,1 CPC_SLOW=1.2 tools/ra_cpc.py 600
  CPC_SLOW=1.2: the emulated CPU 20 % slower against the interrupts (the real CPC's
  wait states, which tools/cpcemu.py leaves out)
"""
import os, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cpcemu
from cpcemu import CPC, sym_from_map

E = os.environ.get
SLOW = float(E('CPC_SLOW', '1'))
if SLOW != 1:
    cpcemu.LINE_T = int(round(256 / SLOW)); cpcemu.INT_T = 52 * cpcemu.LINE_T; cpcemu.FRAME_T = 312 * cpcemu.LINE_T
N = int(sys.argv[1]) if len(sys.argv) > 1 else 600
relay = ('127.0.0.1', int(E('RELAY_PORT', 8765)))
LOCAL_A, LOCAL_B, MODE = int(E('LOCAL_A', 2)), int(E('LOCAL_B', 2)), int(E('MODE', 1))
B_STALL = [int(x) for x in E('B_STALL', '0,0').split(',')]
UP, DOWN, RIGHT, LEFT, FIRE = 0x01, 0x02, 0x04, 0x08, 0x10
SETS = ({UP: 'UP', DOWN: 'DOWN', RIGHT: 'RIGHT', LEFT: 'LEFT', FIRE: 'SPACE'},
        {UP: 'W', DOWN: 'S', RIGHT: 'D', LEFT: 'A', FIRE: 'E'})
kd = open(E('KEYS', 'tests/recordings/dm4.bnr'), 'rb').read()
krec = [kd[16 + i * 6:20 + i * 6] for i in range((len(kd) - 16) // 6)]


class M:
    def __init__(self, name, build):
        self.name, self.map = name, os.path.join(build, 'bomber.map')
        self.c = CPC(m4=True, relay=relay); self.c.load(os.path.join(build, 'bomber.cpc'))
        self.held = set(); self.seen = {}
        self.F = self.S('_flush_screen')
        self.c.set_breakpoint(self.F)
    def S(self, n): return sym_from_map(self.map, n)
    def r8(self, n): return self.c.read8(self.S(n))
    def r16(self, n): return self.c.read16(self.S(n))
    def rows(self):
        d = self.c.read(self.S('_lobby_lines'), 8 * 31); return [d[r * 31:r * 31 + 31].split(b'\0')[0].decode('latin-1') for r in range(8)]
    def has(self, t): return any(t in r for r in self.rows())
    def keys(self, want):
        want = set(want)
        if self.held - want: self.c.release(*(self.held - want))
        if want - self.held: self.c.press(*(want - self.held))
        self.held = want


a, b = M('A', E('A_BUILD', 'build/cpcra')), M('B', E('B_BUILD', 'build/cpc0'))
MS = (a, b)
for m in MS:
    m.bss_end = m.S('__BSS_END_tail')
    m.c.poke(m.bss_end, bytes([0xa5]) * (0xC000 - 0x100 - m.bss_end)); m.c.firmware_stubs()
DRIVE = {}


def on_flush(m):
    if m.r8('_title_mode') != 0: return
    f = m.r16('_frame_no')
    if f >= 16: m.seen[(m.r16('_match_seed'), (f // 16) * 16)] = m.r16('_state_hash')
    if m in DRIVE:
        first = 0 if m is a else 2
        r = krec[(f - 1) % len(krec)]
        m.keys({k for j in range(2) for bit, k in SETS[j].items() if r[first + j] & bit})


def frames(n, cond=None):
    left = {m: n for m in MS}
    while any(left.values()):
        for m in MS:
            if m.c.step() == m.F:
                on_flush(m)
                if left[m]: left[m] -= 1
                if cond and cond(): return True
    return cond() if cond else None


def until(cond, n, what):
    if not frames(n, cond):
        for m in MS: print(m.name, ' | '.join(r.strip() for r in m.rows()))
        sys.exit(f'FAIL: {what}')


def tap(m, key, n=4):
    m.c.press(key); frames(n); m.c.release(key); frames(1)


t0 = time.time()
frames(4)
a.c.poke(a.S('_menu_mode'), [MODE]); a.c.poke(a.S('_menu_net'), [1]); a.c.poke(a.S('_menu_local'), [LOCAL_A])
b.c.poke(b.S('_menu_net'), [2]); b.c.poke(b.S('_menu_local'), [LOCAL_B])
tap(a, 'SPACE')
until(lambda: a.c.read(a.S('_net_code'), 4) == b'----' and a.has('CHOOSE A ROOM CODE'), 300, 'A: the code entry')
tap(a, 'SPACE')
until(lambda: a.has('LEFT RIGHT MODE') or a.has('SPACE START'), 600, 'A: its lobby')
code = a.c.read(a.S('_net_code'), 4)
tap(b, 'SPACE')
until(lambda: b.c.read(b.S('_net_code'), 4) == b'----' and b.has('TYPE THE ROOM CODE'), 300, 'B: the code entry')
b.c.poke(b.S('_net_code'), code)
until(lambda: b.has('SPACE JOIN'), 50, 'B: the code in the entry')
tap(b, 'SPACE')
until(lambda: b.has('MACHINE 1 STARTS') and a.has('SPACE START'), 900, 'B joined')
tap(a, 'SPACE')
until(lambda: a.r8('_title_mode') == 0 and b.r8('_title_mode') == 0, 1500, 'the match started')
print(f'room {code.decode()}: in game, delay {a.r8("_net_delay")} {b.r8("_net_delay")}, seats {a.r8("_net_total")} | {time.time() - t0:.0f} s', flush=True)
DRIVE[a] = DRIVE[b] = True


def sym(m, n):
    try: return m.S(n)
    except Exception: return None


SYNC = a.S('_plat_frame_sync')
MARK = {x for x in (sym(a, '_net_runahead_step'), a.S('_sim_frame_begin')) if x}
LS, NF, SH, ID, DL = (sym(a, n) for n in ('_lead_max', '_net_frame', '_shown', '_plat_frame_idle', '_net_delay'))
for x in MARK | {SYNC}: a.c.set_breakpoint(x)
log, last = [], {}
done = {a: 0, b: 0}
b_until = 0
while min(done.values()) < N:
    for m in MS:
        if m is b and a.c.now() < b_until: continue
        pc = m.c.step()
        if m is a and pc is not None:
            if pc == SYNC and 'sync' not in last: last['sync'] = a.c.now()
            elif pc in MARK and 'sync' in last and a.r8('_title_mode') == 0:
                r8 = lambda x: a.c.read8(x) if x else 0
                lead = (a.c.read16(SH) + 1 - a.c.read16(NF)) & 0xffff if SH else 0
                log.append((last.pop('sync'), a.c.now(), r8(ID), r8(LS), lead, r8(DL), a.r16('_frame_no')))
        if pc == m.F:
            on_flush(m); done[m] += 1
            if m is a and B_STALL[0] and done[a] % B_STALL[0] == B_STALL[0] - 1: b_until = a.c.now() + B_STALL[1] * cpcemu.FRAME_T
print(f'frames: A {a.r16("_frame_no")} B {b.r16("_frame_no")} abort {a.r8("_net_abort")}/{b.r8("_net_abort")}', flush=True)
common = sorted(set(a.seen) & set(b.seen))
mism = [k for k in common if a.seen[k] != b.seen[k]]
print(f'the match: {len(common)} hashed frames compared, {len(mism)} mismatches')
for m in MS:
    mem = m.c.read(m.bss_end, 0xC000 - m.bss_end)
    used = next((m.bss_end + i for i, v in enumerate(mem) if v != 0xa5 and m.bss_end + i not in (0xBCCB, 0xBD16)), 0xC000)
    print(f'{m.name}: lowest stack use {used:04x}, {used - m.bss_end} bytes above the variables unused')
if E('RA_LOG'):
    with open(E('RA_LOG'), 'w') as fo:
        fo.write('sync_in,sync_out,idle,lead_max,lead,delay,frame_no\n')
        for r in log: fo.write(','.join(map(str, r)) + '\n')
print(f'done {time.time() - t0:.0f} s')
sys.exit(1 if mism or not common else 0)
