#!/usr/bin/env python3
"""Two headless mz800emu, each with its MZPico card emulated, play in a lasting
room of the local relay (docs/rooms-design.md): A hosts, B joins, A starts,
and the state hashes of both instances are compared at every flush.

  build/venv/bin/uvicorn --app-dir relay relay:app --port 8765 &
  MZ800EMU_CFG=build/emucfg_net tools/lockstep_test.py [frames]

  LOCAL_A=2 LOCAL_B=1      players at each machine (the relay seats them)
  MATCHES=3                three matches in a row, each played to its end (A's player
                           bombs itself, B's wins), the hashes compared in each and
                           B's score checked in the lobby's lines
  CODE=ANNA                A chooses the code ANNA (typed into the entry), B joins by it
  PLAYER_NAME=BOB           B's player's name (put into its memory: the title's NAME row is
                           tools/lockstep_zx.py's): the lobby rows show it, and the results name it
  JOIN=LIST                B joins from the list of open rooms (the code entry left blank)
  SITOUT=1                 (with LOCAL_A=2) B presses BREAK in the countdown and holds it past
                           its end: A's two players play, B stays in the room; A gives the
                           match up with BREAK held for a second (back to the lobby, in the
                           room); then both play
  RELAY_TCP_PORT=18811     the relay's TCP port, if not 8766 (a config of its own is written
                           for the emulators)
  SHOTS=5,9                each machine's screen at those frames of a match (at the flush: the
                           frame before's picture with its colours): build/mz_own_<name>_<frame>.png
"""
import sys, os, base64, time, shutil
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
TCP = os.environ.get('RELAY_TCP_PORT', '8766')
if TCP != '8766':                                        # the emulators' relay: a config of their own
    cfg = os.path.join(ROOT, 'build', f'emucfg_net_{TCP}')
    os.makedirs(cfg, exist_ok=True)
    src = os.path.join(ROOT, 'tools', 'ci', 'emucfg_net', 'mz800emu.ini')
    open(os.path.join(cfg, 'mz800emu.ini'), 'w').write(open(src).read().replace('127.0.0.1:8766', f'127.0.0.1:{TCP}'))
    os.environ['MZ800EMU_CFG'] = cfg
from emu import Emu, sym_from_map
M = 'build/c/bomber.map'
S = lambda n: sym_from_map(M, n)
N = int(sys.argv[1]) if len(sys.argv) > 1 else 40
F, TM, SH, FN, SEED = S('_flush_screen'), S('_title_mode'), S('_state_hash'), S('_frame_no'), S('_match_seed')
AGAIN = S('_flush_again')
MN, MM, NC, NA, NAB, NS, ND = S('_menu_net'), S('_menu_mode'), S('_net_code'), S('_net_active'), S('_net_abort'), S('_net_slot'), S('_net_device')
ML, NT, NTOT, NDLY, LL = S('_menu_local'), S('_net_table'), S('_net_total'), S('_net_delay'), S('_lobby_lines')
LOCAL_A, LOCAL_B = int(os.environ.get('LOCAL_A', 1)), int(os.environ.get('LOCAL_B', 1))
MATCHES = int(os.environ.get('MATCHES', 1))
CODE = os.environ.get('CODE', '')
LIST = os.environ.get('JOIN') == 'LIST'
SITOUT = os.environ.get('SITOUT') == '1'
NAME = os.environ.get('PLAYER_NAME', '')
HP = 16


class Inst:
    def __init__(self, name):
        self.name = name; self.e = Emu(); self.e.load_mzf('build/c/bomber.mzf')
        self.held = set()
    def rd(self, a, n): return base64.b64decode(self.e.mem(a, n)['data_b64'])
    def r8(self, a): return self.rd(a, 1)[0]
    def r16(self, a): b = self.rd(a, 2); return b[0] | b[1] << 8
    def wr(self, a, bs): self.e.call('mem_write', {'addr': a, 'data_hex': bytes(bs).hex()})
    def flush(self):                                     # to the next frame's flush (own_first's, core/netplay.c, is none)
        while True:
            self.e.run_until(F)
            if not self.r8(AGAIN): return
    def rows(self):
        d = self.rd(LL, 8 * 31)
        return [d[i * 31:(i + 1) * 31].split(b'\0')[0].decode('latin-1') for i in range(8)]
    def has(self, s): return any(s in r for r in self.rows())
    def keys(self, want):                                # hold exactly these keys
        for k in self.held - want: self.e.release(k)
        for k in want - self.held: self.e.press(k)
        self.held = set(want)


a, b = Inst('A'), Inst('B')


def frames(n):
    for _ in range(n): a.flush(); b.flush()


def tap(m, key, n=3):
    m.keys(m.held | {key}); frames(n); m.keys(m.held - {key}); frames(1)


def until(cond, secs, what):
    t = time.time()
    while time.time() - t < secs:
        if cond(): return
        frames(1)
    for m in (a, b): print(f'{m.name} lines:', ' | '.join(r.strip() for r in m.rows()), flush=True)
    for m in (a, b):                                     # the lobby's key state (statics: in the map as locals)
        st = []
        for n in ('_lobby_keys', '_lobby_brk', '_lb_brk', '_lb_held', '_lb_flags', '_lb_deaf'):
            try: st.append(f'{n} {m.r8(S(n)):02x}')
            except Exception: pass
        print(f'{m.name}:', ', '.join(st), flush=True)
    raise SystemExit(f'FAILED: timed out ({secs} s): {what}')


def in_game(*ms): return all(m.r8(TM) == 0 for m in ms)
def in_lobby(*ms): return all(m.r8(TM) == 1 for m in ms)


def start(players):
    until(lambda: a.has('SPACE START'), 30, 'A: SPACE START')
    # BREAK seen up, and no key held over from it: a SPACE while BREAK is down (a release the emulator
    # has not delivered yet) is not a press, by design, and only a new press would count
    until(lambda: a.r8(S('_lobby_brk')) == 0 and a.r8(S('_lb_held')) == 0, 30, 'A: BREAK let go')
    tap(a, 'SPACE')
    until(lambda: in_game(*players), 60, 'the match started')
    print('in game: net_active', [m.r8(NA) for m in players], '| seats: total', a.r8(NTOT), 'table', a.rd(NT, 4).hex(),
          '| delay', [m.r8(NDLY) for m in players], '| slots', [m.r8(NS) for m in players], flush=True)


def play(players, steps, seen, end=False, idle_keys=None):
    """steps frames of the match (or, end: until it is over, A's player bombing itself and B's pushing
    into its corner's wall now and then), the hashes of every 16th frame keyed by the match's seed"""
    n = 0
    while (n < steps) if not end else not in_lobby(*players):
        n += 1
        if end:
            a.keys({'SPACE'} if n % 6 < 2 else set())
            b.keys({'RIGHT'} if n % 40 < 2 else set())
        for m in (a, b):                                           # (both run: one sitting out stays linked)
            m.flush()
            if m not in players: continue
            f = m.r16(FN)
            if f >= HP and m.r8(TM) == 0: seen[m.name][(m.r16(SEED), (f // HP) * HP)] = m.rd(SH, 2).hex()
            if f in SHOTS and (m.name, m.r16(SEED), f) not in shot and m.r8(TM) == 0:   # the screen at this flush
                shot.add((m.name, m.r16(SEED), f)); m.e.screenshot(f'build/mz_own_{m.name}_{f:03d}.png')
        if n > 20000: raise SystemExit('FAILED: the match did not end')
    for m in players: m.keys(set())


SHOTS = {int(v) for v in os.environ.get('SHOTS', '').split(',') if v}   # SHOTS=5,9: the screens at those frames
shot = set()


def compare(seen, label):
    common = sorted(set(seen['A']) & set(seen['B']))
    mism = [k for k in common if seen['A'][k] != seen['B'][k]]
    for k in mism[:10]: print(f'frame {k[1]}: A {seen["A"][k]} B {seen["B"][k]} MISMATCH')
    print(f'{label}: {len(common)} hashed frames compared, {len(mism)} mismatches; abort flags {a.r8(NAB)}/{b.r8(NAB)}', flush=True)
    return common, mism


try:
    frames(4)
    print('net_device', a.r8(ND), b.r8(ND), '(3 = MZPico with NET)')
    a.wr(MM, [1]); a.wr(MN, [1]); a.wr(ML, [LOCAL_A])             # A: deathmatch, HOST
    b.wr(MN, [2]); b.wr(ML, [LOCAL_B])                             # B: JOIN
    frames(2)
    tap(a, 'SPACE', 4)                                             # A: the code entry
    until(lambda: a.has('CHOOSE A ROOM CODE') and a.rd(NC, 4) == b'----', 20, 'A: the code entry')
    if CODE: a.wr(NC, CODE.encode()); frames(2)
    tap(a, 'SPACE', 4)                                             # A: the room
    until(lambda: a.has('ROOM ') and a.has('BREAK LEAVE'), 30, 'A: in its room')
    code = a.rd(NC, 4).decode()
    print('room code', code, '| A:', a.rows()[0].strip(), flush=True)
    if CODE: assert a.has(f'ROOM {CODE}'), a.rows()[0]
    if NAME: b.wr(S('_menu_name'), (NAME + '--------')[:8].encode())
    tap(b, 'SPACE', 4)                                             # B: the code entry
    until(lambda: b.has('TYPE THE ROOM CODE') and b.rd(NC, 4) == b'----', 20, 'B: the code entry')
    if not LIST: b.wr(NC, (CODE or code).encode()); frames(2)
    tap(b, 'SPACE', 4)
    if LIST:
        until(lambda: b.has('OPEN ROOMS') and b.has(CODE or code), 30, 'B: the list with A\'s room')
        print('B lists:', ' | '.join(r.strip() for r in b.rows() if r.strip()), flush=True)
        for _ in range(25):                                        # by its code, never by its place (a shared relay)
            r = b.rows(); hl = b.r8(S('_lobby_hl'))
            if any(hl >> i & 1 and r[i].startswith((CODE or code) + ' ') for i in range(1, 7)): break
            tap(b, 'DOWN')
        else: sys.exit(f'B: {CODE or code} never highlighted in the list')
        tap(b, 'SPACE')
    until(lambda: b.has('MACHINE 1 STARTS') and a.has('SPACE START'), 30, 'B in A\'s room')
    print('B slot', b.r8(NS), 'A slot', a.r8(NS), '| B:', b.rows()[0].strip(), flush=True)
    if NAME:
        until(lambda: a.rows()[2].startswith(f'2 {NAME:<8} MZ800') and b.rows()[1:3] == a.rows()[1:3], 10, f'B\'s name {NAME} in the rows')
        print('names:', a.rows()[1].strip(), '|', a.rows()[2].strip(), flush=True)
    seen = {'A': {}, 'B': {}}
    ok = True
    if SITOUT:
        until(lambda: a.has('SPACE START'), 30, 'A: SPACE START')
        tap(a, 'SPACE')
        until(lambda: b.has('PRESS BREAK TO SIT OUT'), 30, 'B: the countdown')
        b.keys({'BREAK'})
        until(lambda: b.has('YOU SIT OUT THIS MATCH'), 20, 'B: sits out')
        until(lambda: in_game(a), 60, 'A in its match')
        frames(100)                                                # B holds BREAK past the countdown's end
        assert b.r8(TM) == 1 and b.has('YOU SIT OUT THIS MATCH'), b.rows()
        b.keys(set())
        print('B sat out and stayed: A plays alone, seats', a.r8(NTOT), a.rd(NT, 4).hex(), flush=True)
        play((a,), 200, seen)
        a.keys({'BREAK'}); frames(60); a.keys(set())               # A gives the match up, BREAK held a while
        until(lambda: in_lobby(a) and a.has('NOBODY LEFT'), 30, 'A back in the lobby')
        assert a.has('2 MZ-800') and b.has('MACHINE 1 STARTS'), (a.rows(), b.rows())
        print('A gave up and stayed in the room:', a.rows()[5].strip(), flush=True)
        seen = {'A': {}, 'B': {}}
    for k in range(MATCHES):
        start((a, b))
        if MATCHES == 1:                                           # walking: inputs cross the network
            a.keys({'LEFT'}); b.keys({'RIGHT'})
            play((a, b), N, seen)
            common, mism = compare(seen, f'match {k + 1}')
            aborts = (a.r8(NAB), b.r8(NAB))
            ok = ok and not mism and not any(aborts) and bool(common)
        else:
            play((a, b), 0, seen, end=True)
            common, mism = compare(seen, f'match {k + 1}')
            ok = ok and not mism and bool(common)
            until(lambda: a.has(f'{NAME} WINS THE MATCH' if NAME else 'WINS THE MATCH')
                  and any(r.startswith('2 ') and r.rstrip().endswith(f' {k + 1}') for r in a.rows()),
                  30, f'B\'s score {k + 1} in A\'s lines')
            print('lobby:', ' | '.join(r.strip() for r in a.rows() if r.strip()), flush=True)
            seen = {'A': {}, 'B': {}}
    print(f'done: {"passed" if ok else "FAILED"}')
    sys.exit(0 if ok else 1)
finally:
    a.e.close(); b.e.close()
