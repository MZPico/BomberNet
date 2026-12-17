#!/usr/bin/env python3
"""Two emulated Amstrad CPCs with an M4 board play a network match through
the relay (tools/cpcemu.py: the M4 at its port interface, real sockets):
A hosts a lasting room (a random code), B joins by code, A starts the match
from the lobby (the relay counts down), then the state hashes of both are
compared frame by frame.

  tools/lockstep_cpc.py [steps]          local relay (127.0.0.1, RELAY_PORT or 8765)
  RELAY=real tools/lockstep_cpc.py       production, api.mzpico.com
  LOCAL_A=2 LOCAL_B=1 ...                local players per machine, as in tools/lockstep_zx.py
  PLAYER_NAME=ANNA ...                       A's player's name (put into its memory): both lobbies show it
"""
import os, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from cpcemu import CPC, sym_from_map, run_together

M = 'build/cpc/bomber.map'
S = lambda n: sym_from_map(M, n)
N = int(sys.argv[1]) if len(sys.argv) > 1 else 60
LOCAL_A, LOCAL_B = int(os.environ.get('LOCAL_A', 1)), int(os.environ.get('LOCAL_B', 1))
relay = None if os.environ.get('RELAY') == 'real' else ('127.0.0.1', int(os.environ.get('RELAY_PORT', 8765)))
F, TM, SH, FN = S('_flush_screen'), S('_title_mode'), S('_state_hash'), S('_frame_no')
MN, MM, MP, ML, NC, NA, NAB, NS, NT, NTOT, NDLY, ND = (S(n) for n in ('_menu_net', '_menu_mode', '_menu_players', '_menu_local',
    '_net_code', '_net_active', '_net_abort', '_net_slot', '_net_table', '_net_total', '_net_delay', '_net_device'))


def inst():
    c = CPC(m4=True, relay=relay)
    c.load('build/cpc/bomber.cpc')
    return c


def frames(n, *ms): run_together(ms, F, n)


def tap(c, key, n=3, *others):
    c.press(key); frames(n, c, *others); c.release(key); frames(1, c, *others)


def start_held(c, main=S('_main')):
    """The start-up code to main with an interrupt pending all the way: none may be taken before
    plat_init has cleared the variables and put its own handler in (z88dk's interposer would call
    whatever the uncleared variables hold; CRT_ENABLE_EIDI=1 keeps interrupts off)"""
    for _ in range(200000):
        if c.m.pc == main: return
        c.int_pending = True
        c._slice(1)
        c._service()                                                 # takes it if interrupts are on
        if not c.int_pending: sys.exit(f'FAIL: an interrupt taken in the start-up code (at {c.m.pc:04x})')
    sys.exit('FAIL: main not reached')


t0 = time.time()
a, b = inst(), inst()
BSS_END = S('__BSS_END_tail')
STACK_TOP = 0xC000
for c in (a, b):
    c.poke(BSS_END, bytes([0xa5]) * (STACK_TOP - BSS_END))           # stack watermark (nothing has run yet)
    c.firmware_stubs()                                               # inside that range: put them back
    c.poke(S('__BSS_head'), bytes([0xa5]) * (BSS_END - S('__BSS_head')))   # the variables: RAM left by others
    start_held(c)
frames(4, a, b)
a.poke(S('_hit_x'), [9]); a.poke(S('_hit_y'), [5])                # A played before (a hit spot), B is fresh
print('network device: A', a.read8(ND), 'B', b.read8(ND), flush=True)
LL = S('_lobby_lines')
def rows(c): d = c.read(LL, 8 * 31); return [d[r * 31:r * 31 + 31].split(b'\0')[0].decode('latin-1') for r in range(8)]
def has(c, t): return any(t in r for r in rows(c))
def until(cond, n, what):
    for _ in range(n):
        if cond(): return
        frames(1, a, b)
    if not cond():
        for nm, c in (('A', a), ('B', b)): print(nm, 'code', c.read(NC, 4), 'rows', ' | '.join(r.strip() for r in rows(c)))
        sys.exit(f'FAIL: {what}')
a.poke(MM, [1]); a.poke(MN, [1]); a.poke(ML, [LOCAL_A])
NAME = os.environ.get('PLAYER_NAME', '')
if NAME: a.poke(S('_menu_name'), (NAME + '--------')[:8].encode())
b.poke(MN, [2]); b.poke(ML, [LOCAL_B])
tap(a, 'SPACE', 4, b)                                            # A: the code entry (blank)
until(lambda: a.read(NC, 4) == b'----' and has(a, 'CHOOSE A ROOM CODE'), 300, 'A: the code entry')
tap(a, 'SPACE', 4, b)                                            # a random code: A creates the room
until(lambda: has(a, 'LEFT RIGHT MODE'), 600, 'A: its lobby')
code = a.read(NC, 4).decode(); print('room code', code, f'{time.time() - t0:.1f} s, CPC time A {a.now() / 4e6:.1f} s B {b.now() / 4e6:.1f} s', flush=True)
tap(b, 'SPACE', 4, a)                                            # B: the code entry, the code put in, join
until(lambda: b.read(NC, 4) == b'----' and has(b, 'TYPE THE ROOM CODE'), 300, 'B: the code entry')
b.poke(NC, code.encode())
until(lambda: has(b, 'SPACE JOIN'), 50, 'B: the code in the entry')
tap(b, 'SPACE', 4, a)
until(lambda: has(b, 'MACHINE 1 STARTS') and has(a, 'SPACE START'), 900, 'B joined')
if NAME:
    until(lambda: rows(a)[1].startswith(f'1 {NAME:<8} CPC') and rows(b)[1:3] == rows(a)[1:3], 300, f'A\'s name {NAME} in both lobbies')
    print('names:', rows(a)[1].strip(), '|', rows(a)[2].strip(), flush=True)
print('slots: A', a.read8(NS), 'B', b.read8(NS), f'{time.time() - t0:.1f} s, CPC time A {a.now() / 4e6:.1f} s B {b.now() / 4e6:.1f} s', flush=True)
tap(a, 'SPACE', 4, b)                                            # A starts: the relay counts down
until(lambda: a.read8(TM) == 0 and b.read8(TM) == 0, 1500, 'the match started')
print('in game: title_mode', a.read8(TM), b.read8(TM), 'net_active', a.read8(NA), b.read8(NA),
      '| seats', a.read8(NTOT), a.read(NT, 4).hex(), '| delay', a.read8(NDLY), b.read8(NDLY), flush=True)
a.press('RIGHT'); b.press('LEFT')                                # both walk: inputs cross the network
HP = 16
seen = {'A': {}, 'B': {}}
def on_flush(i, c):
    f = c.read16(FN)
    if f >= HP: seen['AB'[i]][(f // HP) * HP] = c.read16(SH).to_bytes(2, 'little').hex()
run_together((a, b), F, N, on_hit=on_flush, max_seconds=600)
print(f'frames: A {a.read16(FN)} B {b.read16(FN)} abort {a.read8(NAB)}/{b.read8(NAB)}', flush=True)
common = sorted(set(seen['A']) & set(seen['B']))
mism = [f for f in common if seen['A'][f] != seen['B'][f]]
for f in common: print(f'frame {f}: A {seen["A"][f]} B {seen["B"][f]} {"MISMATCH" if f in mism else "ok"}')
aborts = (a.read8(NAB), b.read8(NAB))
print(f'done: {N} steps, {len(common)} hashed frames compared, {len(mism)} mismatches; abort flags {aborts}; {time.time() - t0:.0f} s')
a.screenshot('build/cpc_net_A.png'); b.screenshot('build/cpc_net_B.png')
for name, c in (('A', a), ('B', b)):
    m = c.read(BSS_END, STACK_TOP - BSS_END)
    used_from = next((BSS_END + i for i, v in enumerate(m) if v != 0xa5 and BSS_END + i not in (0xBCCB, 0xBD16)), STACK_TOP)
    print(f'{name}: lowest stack use {used_from:04x} ({STACK_TOP - used_from} bytes deep), '
          f'{used_from - BSS_END} bytes above the variables left unused')
sys.exit(1 if mism or any(aborts) or not common else 0)
