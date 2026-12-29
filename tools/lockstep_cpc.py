#!/usr/bin/env python3
"""Two emulated Amstrad CPCs with an M4 board play a network match through
the relay (tools/cpcemu.py: the M4 at its port interface, real sockets):
A hosts a lasting room (a random code), B joins by code, A starts the match
from the lobby (the relay counts down), then both play until each has run
the given number of game frames, and their state hashes are compared: the
hash of every 16th frame, per match, in the blocks of 16 frames both machines
have finished. The match must not end on the way: its end reason (net_abort
as run_match returns, a relay's DESYNC - MATCH VOID among them) fails the run.

  tools/lockstep_cpc.py [frames]         local relay (127.0.0.1, RELAY_PORT or 8765)
  RELAY=real tools/lockstep_cpc.py       production, api.mzpico.com
  RELAY=staging tools/lockstep_cpc.py    the relay the program names, which must be staging.mzpico.com:80
                                         (a pre-release's: tools/set_relay.py build/cpc/bomber.cpc staging.mzpico.com:80)
  LOCAL_A=2 LOCAL_B=1 ...                local players per machine, as in tools/lockstep_zx.py
  PLAYER_NAME=ANNA ...                       A's player's name (put into its memory): both lobbies show it
  TONELEN=1 ...                          how long A's tones sound in the match: the AY's channel A (the steps), from its
                                         volume set to 0 again; TONE_MAX=40: fail when one sounds longer (ms)
  B_SLOW=10 B_STOP=150 ...               B stands still 10 ms at each of its flushes in the match (slower than A: A waits
                                         for its inputs in each frame) and 150 ms at every 25th
  SHOTS=5,9,40 ...                       each machine's screen at those frames of the match (at the flush: the
                                         frame before's picture with its colours): build/cpc_own_<name>_<frame>.png
  WALL_BASE_S=60 WALL_FRAME_MS=250 ...   the wall-time budget (a pacing slowdown fails instead of passing slowly): fail
                                         as soon as the run has taken longer than WALL_BASE_S plus WALL_FRAME_MS per
                                         game frame A has played (a CI runner: about 60 ms a frame); WALL_FRAME_MS=0: none
"""
import os, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from cpcemu import CPC, sym_from_map, run_together

M = 'build/cpc/bomber.map'
S = lambda n: sym_from_map(M, n)
N = int(sys.argv[1]) if len(sys.argv) > 1 else 60
LOCAL_A, LOCAL_B = int(os.environ.get('LOCAL_A', 1)), int(os.environ.get('LOCAL_B', 1))
relay = None if os.environ.get('RELAY') in ('real', 'staging') else ('127.0.0.1', int(os.environ.get('RELAY_PORT', 8765)))
STAGING = b'BNRELAY\0' + b'staging.mzpico.com'.ljust(46, b'\0') + (80).to_bytes(2, 'little')
F, TM, SH, FN, MSD = S('_flush_screen'), S('_title_mode'), S('_state_hash'), S('_frame_no'), S('_match_seed')
AGAIN = S('_flush_again')
MN, MM, MP, ML, NC, NA, NAB, NS, NT, NTOT, NDLY, ND = (S(n) for n in ('_menu_net', '_menu_mode', '_menu_players', '_menu_local',
    '_net_code', '_net_active', '_net_abort', '_net_slot', '_net_table', '_net_total', '_net_delay', '_net_device'))


def inst():
    c = CPC(m4=True, relay=relay)
    c.load('build/cpc/bomber.cpc')
    if os.environ.get('RELAY') == 'staging' and c.read(S('_net_relay_cfg'), len(STAGING)) != STAGING:
        sys.exit('build/cpc/bomber.cpc: not staging.mzpico.com:80 (tools/set_relay.py build/cpc/bomber.cpc staging.mzpico.com:80)')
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
RM = S('_run_match')                                             # run_game's call of run_match: what follows it is the
calls = [i for i in range(0x100, 0xBFFD) if a.read(i, 3) == bytes([0xCD, RM & 0xFF, RM >> 8])]   # match's end, net_abort its reason
if len(calls) != 1: sys.exit(f'FAIL: {len(calls)} calls of run_match found, not 1 (the match end is watched after it)')
RET = calls[0] + 3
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
MS_ = {'A': a, 'B': b}
seen = {'A': {}, 'B': {}}                                       # (match seed, frame // HP * HP) -> the hash
last = {'A': {}, 'B': {}}                                       # match seed -> the last frame seen in it
ended = {}                                                      # machine -> (frame, net_abort) as run_match returned
REASON = {0: 'its end', 2: 'the relay ended it', 4: 'DESYNC - MATCH VOID', 5: 'dropped by the relay', 7: 'BREAK (a forfeit)',
          9: 'CONNECTION LOST'}
seed0 = a.read16(MSD)
SHOTS = {int(v) for v in os.environ.get('SHOTS', '').split(',') if v}
shot = set()
for c in (a, b): c.set_breakpoint(F); c.set_breakpoint(RET)
end_t = {nm: c.now() + 120 * 4_000_000 for nm, c in MS_.items()}   # emulated time: 300 frames take about 20 s
late = None                                                     # one machine's match over: the other's end within 10 s
B_SLOW, B_STOP = int(os.environ.get('B_SLOW', 0)), int(os.environ.get('B_STOP', 0))
b_hold, b_flushes, t_match = 0, 0, a.now()                       # B still until A's time reaches b_hold
TONELEN, WALK, a_flushes = os.environ.get('TONELEN'), ('RIGHT', 'DOWN', 'LEFT', 'UP'), 0
WALL_BASE, WALL_FRAME = float(os.environ.get('WALL_BASE_S', 60)), float(os.environ.get('WALL_FRAME_MS', 250)) / 1000


def wall_budget():
    """the run's time so far against its budget (A's game frames so far): over it, the run fails here"""
    secs, f = time.time() - t0, a.read16(FN)
    if WALL_FRAME and secs > WALL_BASE + WALL_FRAME * f:
        sys.exit(f'FAIL: too slow: {secs:.0f} s for {f} frames of A, over the budget of {WALL_BASE + WALL_FRAME * f:.0f} s '
                 f'(WALL_BASE_S {WALL_BASE:g} + WALL_FRAME_MS {1000 * WALL_FRAME:g} a frame): a pacing slowdown?')


loops = 0
while not all(nm in ended or c.read16(FN) >= N + HP for nm, c in MS_.items()):
    if ended and late is None: late = {nm: c.now() + 10 * 4_000_000 for nm, c in MS_.items()}
    if late and any(c.now() > late[nm] for nm, c in MS_.items()): break
    if any(c.now() > end_t[nm] for nm, c in MS_.items()): break
    loops += 1
    if loops % 200 == 0: wall_budget()
    for nm, c in MS_.items():
        if c is b and a.now() < b_hold: continue
        pc = c.step()
        if pc == F and c.read8(AGAIN): continue                 # own_first's flush (core/netplay.c): not a frame's
        if c is a and pc == F and TONELEN and not c.read8(TM):  # (TONELEN) A turns every 24 flushes: more steps
            a_flushes += 1
            if a_flushes % 24 == 0:
                a.release(WALK[a_flushes // 24 % 4 - 1]); a.press(WALK[a_flushes // 24 % 4])
        if c is b and pc == F and (B_SLOW or B_STOP) and not c.read8(TM):
            b_flushes += 1
            b_hold = a.now() + (B_SLOW + (B_STOP if b_flushes % 25 == 0 else 0)) * 4000
        if pc == F and not c.read8(TM) and c.read8(NA):         # a flush in the match: the frame before it is done
            f, sd = c.read16(FN), c.read16(MSD)
            if f >= HP: seen[nm][(sd, f // HP * HP)] = c.read16(SH).to_bytes(2, 'little').hex()
            last[nm][sd] = max(last[nm].get(sd, 0), f)
            if f in SHOTS and (nm, sd, f) not in shot:          # the screen as it is at this flush (the frame before's)
                shot.add((nm, sd, f)); c.screenshot(f'build/cpc_own_{nm}_{f:03d}.png')
        elif pc == RET and nm not in ended and c.read8(NA):     # run_game reads net_abort here and clears it
            ended[nm] = (c.read16(FN), c.read8(NAB))
for c in (a, b): c.clear_breakpoint(RET)
why = ''
if ended:                                                       # the lobby's line says why (a desync reads as the relay's
    for _ in range(150):                                        # end: the room message follows its DESYNC at once)
        why = ' / '.join(r.strip() for r in rows(a)[4:6] if 'MATCH' in r or 'DIFFER' in r or 'WINS' in r)
        if why: break
        frames(1, a, b)
print(f'frames: A {a.read16(FN)} B {b.read16(FN)}, delay {a.read8(NDLY)} {b.read8(NDLY)}', flush=True)
for nm in ended: print(f'{nm}: the match ended at frame {ended[nm][0]}: {REASON.get(ended[nm][1], ended[nm][1])}', flush=True)
common = sorted(k for k in set(seen['A']) & set(seen['B']) if all(last[m].get(k[0], 0) >= k[1] + HP - 1 for m in 'AB'))   # whole blocks
mism = [k for k in common if seen['A'][k] != seen['B'][k]]
for k in common: print(f'frame {k[1]}: A {seen["A"][k]} B {seen["B"][k]} {"MISMATCH" if k in mism else "ok"}')
want = max(1, N // HP - 2)                                      # (300 frames: 17 blocks whole on both)
wall_budget()
print(f'done: {N} frames, {len(common)} hashed frames compared (at least {want}), {len(mism)} mismatches; '
      f'match seed {seed0:04x}; {time.time() - t0:.0f} s')
a.screenshot('build/cpc_net_A.png'); b.screenshot('build/cpc_net_B.png')
for name, c in (('A', a), ('B', b)):
    m = c.read(BSS_END, STACK_TOP - BSS_END)
    used_from = next((BSS_END + i for i, v in enumerate(m) if v != 0xa5 and BSS_END + i not in (0xBCCB, 0xBD16)), STACK_TOP)
    print(f'{name}: lowest stack use {used_from:04x} ({STACK_TOP - used_from} bytes deep), '
          f'{used_from - BSS_END} bytes above the variables left unused')
fails = ([f'{len(mism)} hash mismatches'] if mism else []) + [f'{nm}: the match ended at frame {ended[nm][0]}: '
         f'{REASON.get(ended[nm][1], ended[nm][1])}' for nm in ended] + ([f'A\'s lobby: {why}'] if why else []) + ([f'only {len(common)} hashed frames compared'] if len(common) < want else []) \
        + [f'{nm} not at frame {N + HP} (at {c.read16(FN)})' for nm, c in MS_.items() if nm not in ended and c.read16(FN) < N + HP]
if TONELEN:                                                     # A's channel A: volume up .. volume 0, in the match
    on, ends, every, cut = None, [], [], 0                      # every: the ended, the cut and the one still on
    for t, r, v in a.tones:
        if r != 8 or t < t_match: continue
        if v and on is not None: cut += 1; every.append((t - on) / 4000); on = t   # (a cut one sounded so long too)
        elif v: on = t
        elif on is not None: ends.append((t - on) / 4000); on = None
    if on is not None: every.append((a.now() - on) / 4000)       # (still sounding at the end: as long as so far)
    every += ends
    ends.sort(); every.sort()
    tmax = float(os.environ.get('TONE_MAX', 40))
    if ends:
        print(f'TONELEN: A\'s channel A, {len(ends)} tones ended ({cut} cut by the next, {int(on is not None)} still on): '
              f'min {ends[0]:.1f} ms, median {ends[len(ends) // 2]:.1f}, 90% {ends[int(len(ends) * .9)]:.1f}, max {ends[-1]:.1f}; '
              f'the longest of all {every[-1]:.1f}; over {tmax:.0f} ms: {sum(x > tmax for x in every)}', flush=True)
    if not ends or every[-1] > tmax: fails.append(f'TONELEN: a tone over {tmax:.0f} ms' if ends else 'TONELEN: no tones')
if fails: sys.exit('FAIL: ' + '; '.join(fails))
print('passed')
