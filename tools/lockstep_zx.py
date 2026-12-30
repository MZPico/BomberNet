#!/usr/bin/env python3
"""Emulated ZX Spectrums with a Spectranet in a lasting room (docs/rooms-design.md)
through the relay: A hosts (HOST, SPACE in the blank code entry: a random
code), B joins by code, A starts the match from the lobby (the relay counts
down), then the state hashes of the machines are compared frame by frame.

  tools/lockstep_zx.py [steps]           local relay (127.0.0.1, RELAY_PORT or 8765)
  RELAY=real tools/lockstep_zx.py        production, api.mzpico.com
  RELAY=staging tools/lockstep_zx.py     the relay the program names, which must be staging.mzpico.com:80
                                         (a pre-release's: tools/set_relay.py build/zx/bomber staging.mzpico.com:80)
  PLAYERS=3 LOCAL_A=2 LOCAL_B=1 ...      local players per machine (PLAYERS: the old builds' room size)
  B_BUILD=build/v031/build/zx ...        B runs another build (its bomber and bomber.map); an old one
                                         (0.2.0 to 0.3.1, no lasting rooms): both old play a classic
                                         room as before, one old and one new must end with BUILD MISMATCH
  A_BUILD=build/zx128 ...                A too; a build with a bank6 file is a 128K Spectrum,
                                         an eLeMeNt with an ESP-01 when that is its driver
  A_NEXT=1, B_NEXT=1 ...                 that machine is a ZX Spectrum Next with its ESP instead
                                         (NEXT_TIMING=7: its video timing, HDMI; default 0; NEXT_HZ=60: at
                                         60 Hz, nextreg 05h; tools/zxemu.py)
  A_MB03=1, B_MB03=1 ...                 that machine is a plain 128K with an MB03+ instead (3.5 MHz, no turbo)
The run-ahead (docs/rollback-plan.md; the 128K build has it, used on a Next or an eLeMeNt at turbo):
every machine's frames in the match are counted at its frame sync, late ones (three TV frames or more
gone; a Next's tv_need at another rate) apart, and their mean length in ms; a run-ahead build's lead (the frames its picture is ahead of the agreed one) is shown
  RUNAHEAD=0 ...                         A plays lockstep at turbo too (its net_runahead_cap 0)
  LEAD_MIN=50 ...                        fail unless A's lead is above 0 in at least 50 % of its frames
  LEAD_MAX=0 ...                         fail when A's lead is ever above it
  CAP_MAX=0 ...                          fail when A's net_runahead_cap (the lead allowed) is above it
  LATE_MAX=2 ...                         fail when more than 2 % of A's frames are slow (four TV frames or more)
  RA_LOG=build/ra ...                    each run-ahead machine's frames as build/ra.<name>.csv
  KEYLAG=150 ...                         A's player 1 moves now and then on its own keys (the others as
                                         KEYS or walking): the time from a key going down to the step
                                         written on A's screen, shown ahead or not, 150 moves
  KEYLAG=20 B_SLOW=8 READ_MAX=30 ...     fail when the key's step comes to the screen later than that after the key was
                                         read (ms, median): before the wait for the slower B, not after it
(TURBO_MHZ, NEXT_28_MHZ: the emulated speeds, tools/zxemu.py)
  JOY=KEMPSTON KEYLAG=60 B_SLOW=8 ...    A's player 1 on a joystick instead (port 1Fh; JOY=FULLER: 7Fh), at rest for the
                                         first 40 frames, B slower than A: the stick must be seen in A's late frames
                                         too: fail when a move was not made in the delay + 4 frames
  JOY=FLOAT B_SLOW=8 ...                 A's player 1 on a Kempston, but no interface: port 1Fh floats (while the ULA
                                         fetches, four T-states of eight in the picture, a stick's directions; else
                                         FFh): A must see no key; JOY=FLOATFULLER: a Fuller
  LOBBYLAG=24 ...                        the host taps DOWN and UP in the lobby: the time from a key going down to its
                                         cursor bar elsewhere on the screen (LOBBY_MAX=ms: the median at most)
  LINK_MS=6 ...                          the relay through a link 6 ms long each way (a relay on the same machine
                                         answers within a lobby frame's work, which no real link does)
  BOMBS=1 ...                            both machines' players wander and drop bombs at random (PREDDUMP's: own_drop)
  FIRELAG=6 ...                          A's player 1 drops a bomb where it stands and runs from it: the time from fire
                                         going down to its drop pose on the screen (READ_MAX as KEYLAG's), and how long
                                         the pose stays (POSE_MIN, POSE_MAX: ms)
  JOY=FIRE B_SLOW=8 ...                  A's player 1 on a Kempston, fire held, the direction changing every 11 ms: fire
                                         must be one press (a change in the middle of a reading let it go)
  TONELAG=40 ...                         A's player 1 taps a direction now and then, nobody else moves: the
                                         time from the key going down to the step's sound starting, 40 steps
  KEYS=build/ref/dm4.bnr ...             the players' keys from a recording (A's local players
                                         are its players 1 and 2, B's 3 and 4): a busy match
  QUIET=1 ...                            tones off
  TONELEN=1 ...                          (A a 128K) how long A's tones sound: the AY's channel A (the steps), from
                                         its volume set to 0 again, in the match; TONE_MAX=45: fail when one sounds
                                         longer (ms). Waits for late inputs to time them in: B_SLOW=10 B stands
                                         still 10 ms at each of its flushes (slower than A: A waits in each frame),
                                         B_STOP=150 and 150 ms at every 25th; A walks round (12 frames a way)
  SHOTS=5,9,40 ...                       each machine's screen at those frames of a match (at the flush: the
                                         frame before's picture with its colours): build/zx_own_<name>_<frame>.png
  STACK_MIN=100 ...                      fail when the stack watermark leaves fewer bytes unused above the program
  PREDDUMP=build/pd.bin ...              A's predict_players calls (the own-player prediction, the Z80 assembly):
                                         its state before and the picture after, for the C version to redo
                                         (SIM_PREDCHECK=build/pd.bin c/build/sim; a run-ahead machine's with
                                         tools/build_host.sh -DPLAT_RUNAHEAD -o build/sim_ra); PREDFORCE=1: every second
                                         call made a bonus pickup under each figure, two of three with fire in the
                                         keys sent (a test only: the picture changes, not the state)
  PROF=_net_send,_ws_poll,...            A's time per game frame in each of these functions, entry to
                                         return (calls they make included; _flush_screen: without the extra one before a wait)
  MACHINES=4 ...                         four Spectrums (A hosts, B, C, D join; all A_BUILD)
The lasting room's own (the relay drives the lobby; every match is played to its end, a
deathmatch: the losers drop bombs where they stand, the winner pushes into its corner's wall):
  MATCHES=3 ...                          three matches in a row, the hashes compared in each, the
                                         lobby's scores checked after each
  CODE=ANNA ...                          A types a chosen code on its keys, B types it too
  PLAYER_NAME=ANNA ...                     A types its player's name first (the title's NAME row; letters):
                                         its lobby row and B's show it, and with MATCHES A wins each match
                                         and the result line names it
  JOIN=LIST ...                          B joins through the list of open rooms (SPACE, the code blank)
  PERMANENT=PLAY ...                     A JOINs the empty permanent room PLAY (typed) and is its host; B joins it
  SITOUT=1 ...                           B holds BREAK from the countdown past its end: B sits the
                                         match out and stays in the room, then plays the next one
                                         (LOCAL_A=2 by default then, so that A alone can play)
  CANCEL=1 ...                           A holds BREAK in the countdown: cancelled, A stays the host;
                                         then the match starts as usual
  SPACECAPS=1 ...                        A's BREAK with SPACE a frame before CAPS SHIFT in the lobby: SPACE
                                         starts the countdown on press; the BREAK then cancels it or leaves
                                         the room (reported); no match. The run ends there
  AWAY=1 ...                             B presses nothing through a match: AWAY in the lobby, out of
                                         the next match (A plays alone, LOCAL_A=2), back after a key
  BREAK_AT=40 ...                        A forfeits with BREAK held for a second after 40 frames: A is
                                         back in its lobby, still in the room, B plays on; then B
                                         forfeits too (NOBODY LEFT) and a new match starts
  CUT_AT=200 ...                         A's link goes silent after 200 frames, its connection
                                         kept open: A must end with CONNECTION LOST (9) about 10 s
                                         (of A's emulated time) later; the others play on: the relay
                                         marks A gone, A's players die in the same frame on each of
                                         them, within their own 10 s, and they play the match out
  MODE=0 ...                             co-op (default 1, deathmatch)
  CLEAR_AT=60 ...                        the stage cleared after game frame 60 on every machine (stage_cleared
                                         poked at that frame's flush: the same frame everywhere), its bonus count
                                         run: nobody may be marked gone for it (with CUT_AT: before the cut).
                                         The time each machine's clear took is shown in emulated seconds, the
                                         real machines' skew; the relay counts real seconds, and the 48K's tones
                                         (and the ESP-01's emulation) make the emulators' speeds differ by seconds:
                                         alike machines then, or a relay with a long RELAY_GONE_S
  CUT_START=1 ...                        the last machine's link goes silent in the countdown: it never
                                         sends a frame, the others get its gone marker from frame 0; it
                                         notices the dead link (CONNECTION LOST), its close lost too
The wall-time budget (a pacing slowdown fails instead of passing slowly; only hashes are compared):
  WALL_BASE_S=60 WALL_FLUSH_MS=150 ...   fail as soon as the run has taken longer than WALL_BASE_S plus WALL_FLUSH_MS
                                         per flush of A so far, times MACHINES/2 (a CI runner takes 20 to 60 ms a flush
                                         with two machines: the budget is about 4 times the slowest); WALL_FLUSH_MS=0: none
"""
import re, os, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from zxemu import ZX, sym_from_map

N = int(sys.argv[1]) if len(sys.argv) > 1 else 60
E = os.environ.get
relay = None if E('RELAY') in ('real', 'staging') else ('127.0.0.1', int(E('RELAY_PORT', 8765)))
if E('LINK_MS') and relay:                                  # a link LINK_MS ms long each way (tools/ci/delay_proxy.py, at the
    import atexit, subprocess                               # relay's port + 2)
    _px = subprocess.Popen([sys.executable, os.path.join(os.path.dirname(os.path.abspath(__file__)), 'ci', 'delay_proxy.py'),
                            str(relay[1] + 2), str(relay[1]), E('LINK_MS')])
    atexit.register(_px.kill)
    relay = (relay[0], relay[1] + 2)
    for _ in range(50):
        try: __import__('socket').create_connection(relay, 0.2).close(); break
        except OSError: time.sleep(0.1)
STAGING = b'BNRELAY\0' + b'staging.mzpico.com'.ljust(46, b'\0') + (80).to_bytes(2, 'little')
PLAYERS, LOCAL_B = int(E('PLAYERS', 2)), int(E('LOCAL_B', 1))
MATCHES, CODE, JOIN, SITOUT, CANCEL, AWAY = int(E('MATCHES', 0)), E('CODE', ''), E('JOIN', ''), E('SITOUT'), E('CANCEL'), E('AWAY')
PERMANENT = E('PERMANENT', '')
LOCAL_A = int(E('LOCAL_A', 2 if SITOUT or AWAY else 1))
BREAK_AT, CUT_AT, KEYS, CUT_START = int(E('BREAK_AT', 0)), int(E('CUT_AT', 0)), E('KEYS'), E('CUT_START')
NMACH = int(E('MACHINES', 2))
JOY = E('JOY', '').upper()
if JOY and E('TONELAG'): sys.exit('JOY with TONELAG: ToneLag drives the keyboard')
MODE, CLEAR_AT = int(E('MODE', 1)), int(E('CLEAR_AT', 0))
NAME = E('PLAYER_NAME', '')
HP = 16
TASK = E('TASK', '') and E('TASK') + '_'   # tools/ci/par.py's task: its screenshots apart from the others' (build/zx_net_TASK_A.png)
SHOTS = {int(v) for v in E('SHOTS', '').split(',') if v}
UP, DOWN, RIGHT, LEFT, FIRE = 0x01, 0x02, 0x04, 0x08, 0x10
SETS = ({0x01: 'Q', 0x02: 'A', 0x08: 'O', 0x04: 'P', 0x10: 'SPACE'},      # key set A (local player 1)
        {0x01: '9', 0x02: '8', 0x08: '6', 0x04: '7', 0x10: '0'})          # key set B (local player 2)
WALL = (LEFT, RIGHT, UP, DOWN)            # per player: into the wall of its deathmatch corner (no step)


class Mach:
    """One Spectrum: its build's symbols, its memory (the game's variables in page 0), its keys."""
    def __init__(self, name, build, next_=False, mb03=False):
        self.name, self.build = name, build
        self.map = os.path.join(build, 'bomber.map')
        text = open(self.map).read()
        self.old = '_lobby_lines' not in text               # 0.2.0 to 0.3.1: the classic lobby
        b6 = os.path.join(build, 'bank6')
        esp = os.path.exists(b6) and 'stream_rx' in open(b6 + '.map').read()      # the ESP-01 driver in bank 6
        if next_ and not esp: sys.exit(f'{build}: a Next needs the ESP driver in bank 6 (A_NEXT/B_NEXT)')
        if esp and next_: esp = 'next'
        elif esp and mb03: esp = 'mb03'
        self.z = ZX(spectranet=not esp, esp01=esp, relay=relay, bank6=b6 if os.path.exists(b6) else None)
        self.z.load(os.path.join(build, 'bomber'))
        if E('RELAY') == 'staging' and self.z.read(self.S('_net_relay_cfg'), len(STAGING), page=0) != STAGING:
            sys.exit(f'{build}/bomber: not staging.mzpico.com:80 (tools/set_relay.py {build}/bomber staging.mzpico.com:80)')
        self.F = self.S('_flush_screen')
        self.z.set_breakpoint(self.F)
        self.AGAIN = self.S('_flush_again') if re.search(r'^_flush_again\s', text, re.M) else None
        self.held = set()
        self.firsts = 0                                     # own_first's flushes
        self.seen = {}                                      # (seed, frame // HP * HP) -> hash
        self.kpos = 0
        self.last = {}                                      # seed -> the last frame seen
        self.abort = 0                                      # the first abort seen in a match
        self.gone = {}                                      # seed -> [(the players gone as bits, frame, emulated time)]
        self.cleared = set()                                # the matches whose stage CLEAR_AT cleared
        self.shot = set()                                   # (seed, frame) screenshots taken (SHOTS)
        self.SYNC = self.S('_plat_frame_sync')
        t = self.S('_run_match') if re.search(r'^_run_match\s', text, re.M) else -1; binary = open(os.path.join(build, 'bomber'), 'rb').read()   # after run_game's call of run_match:
        i = binary.find(bytes([0xcd, t & 0xff, t >> 8]))   # the match's end, its net_abort the reason
        self.MATCH_RET = 24000 + i + 3 if t >= 0 and i >= 0 and binary.find(bytes([0xcd, t & 0xff, t >> 8]), i + 1) < 0 else None
        self.ra = re.search(r'^_shown\s', text, re.M) is not None   # a run-ahead build: its lead
        self.need = re.search(r'^_tv_need\s', text, re.M) is not None   # a build that counts a Next's video rate
        self.syncs = []                                     # in the match: (late, lead, the delay, the time, the run-ahead's,
                                                            # the TV frames of this game frame, the time into the TV frame)
    def S(self, n):
        c = self.__dict__.setdefault('_syms', {})
        if n not in c: c[n] = sym_from_map(self.map, n)
        return c[n]
    def step(self):
        """the emulator's step; own_first's flush (core/netplay.c: our figures before the wait) is not a frame's: None"""
        pc = self.z.step()
        if pc == self.F and self.AGAIN and self.z.read(self.AGAIN, 1, page=0)[0]: self.firsts += 1; return None
        return pc
    def rd(self, n, k=1): return self.z.read(self.S(n), k, page=0)
    def r8(self, n): return self.rd(n)[0]
    def r16(self, n): return int.from_bytes(self.rd(n, 2), 'little')
    def wr(self, n, data): self.z.poke(self.S(n), bytes(data), page=0)
    def rows(self):
        if self.old: return [''] * 8
        d = self.rd('_lobby_lines', 8 * 31)
        return [d[r * 31:r * 31 + 31].split(b'\0')[0].decode('latin-1') for r in range(8)]
    def has(self, s): return any(s in r for r in self.rows())
    def code(self): return self.rd('_net_code', 4).decode('latin-1')
    def keys(self, want):                                   # the keys down from now on (names)
        want = set(want)
        for k in self.held - want: self.z.release(k)
        for k in want - self.held: self.z.press(k)
        self.held = want
    def in_match(self): return self.r8('_title_mode') == 0


def frames(n, cond=None):
    """n flushes on every machine, the machines side by side (each one TV frame quantum in turn);
    with cond: until cond() holds, at most n; returns cond()'s last value"""
    left = {m: n for m in MS}
    while any(left.values()):
        for m in MS:
            if m.step() == m.F:
                on_flush(m)
                if left[m]: left[m] -= 1
                if cond and cond(): return True
    return cond() if cond else None


def until(cond, n, what):
    if not frames(n, cond):
        for m in MS:
            m.z.screenshot(f'build/zx_net_{TASK}{m.name}.png')
            print(f'{m.name}: title_mode {m.r8("_title_mode")} code {m.code()!r} rows ' + ' | '.join(r.strip() for r in m.rows()), flush=True)
        sys.exit(f'FAIL: {what} (not within {n} frames)')


def tap(m, key, n=3):
    m.z.press(*key) if isinstance(key, tuple) else m.z.press(key)
    frames(n)
    m.z.release(*key) if isinstance(key, tuple) else m.z.release(key)
    frames(2)


def tap_tv(m, key, n=4):
    """key down for n TV frames of m (4: 80 ms, a player's short tap), however few flushes that is: right
    after a match a lobby loop takes 150 ms and more, so the game sees such a tap only by the presses held
    between its reads (core/input.c)"""
    m.z.press(key)
    end = m.z.now() + n * m.z.FL                          # (real time also at turbo: zxemu.now)
    while m.z.now() < end:
        for x in MS:
            if x.step() == x.F: on_flush(x)
    m.z.release(key)
    frames(2)


# ---- what each machine does at its flushes: hashes, and the players' keys in a match ----
DRIVE = {}                     # machine -> function(m, frame) giving the keys (names) in a match
WALL_BASE, WALL_FLUSH = float(E('WALL_BASE_S', 60)), float(E('WALL_FLUSH_MS', 150)) / 1000
a_flushes = 0


def wall_budget():
    """the run's time so far against its budget (A's flushes so far): over it, the run fails here"""
    secs = time.monotonic() - t0
    budget = WALL_BASE + WALL_FLUSH * a_flushes * max(1, NMACH / 2)
    if WALL_FLUSH and secs > budget:
        print(f'FAIL: too slow: {secs:.0f} s for {a_flushes} flushes of A ({1000 * secs / max(1, a_flushes):.0f} ms each), '
              f'over the budget of {budget:.0f} s (WALL_BASE_S {WALL_BASE:g} + WALL_FLUSH_MS {1000 * WALL_FLUSH:g} a flush'
              f'{f" x {NMACH / 2:g}" if NMACH > 2 else ""}): a pacing slowdown?', flush=True)
        sys.exit(1)


def on_flush(m):
    global a_flushes
    if m is MS[0]:
        a_flushes += 1
        if a_flushes % 25 == 0: wall_budget()
    if m.in_match() and (m.old or m.r8('_net_active')):
        f = m.r16('_frame_no')
        sd = m.r16('_match_seed')
        if f >= HP: m.seen[(sd, (f // HP) * HP)] = m.r16('_state_hash').to_bytes(2, 'little').hex()
        m.last[sd] = max(m.last.get(sd, 0), f)
        if f in SHOTS and (sd, f) not in m.shot:              # the screen as it is at this flush (the frame before's)
            m.shot.add((sd, f)); m.z.screenshot(f'build/zx_own_{m.name}_{f:03d}.png')
        if CLEAR_AT and f == CLEAR_AT and sd not in m.cleared and not m.ra: m.wr('_stage_cleared', [1]); m.cleared.add(sd); m.t_clear = m.z.now(); m.d_clear = m.r8('_net_delay')
        if CLEAR_AT and sd in m.cleared and not hasattr(m, 't_next') and m.r8('_stage') > 1:
            m.t_next = m.z.now()                            # the next stage's first frame: the bonus count done
            print(f'{m.name}: the stage clear (its delay then {m.d_clear}) and its bonus count took {(m.t_next - m.t_clear) / (m.z.FL * 50):.1f} s (emulated)', flush=True)
        pl = m.rd('_players', 64)                           # gone: input INPUT_NONE (0) in a network match
        g = sum(1 << i for i in range(4) if pl[i * 16] and pl[i * 16 + 1] == 0)
        gl = m.gone.setdefault(sd, [])
        if g != (gl[-1][0] if gl else 0): gl.append((g, f, m.z.now()))
        d = DRIVE.get(m)
        m.kpos += 1
        if d: m.keys(d(m, m.kpos))                          # (by flushes: frame_no stands still in a round's box)
    elif m.held and DRIVE.get(m):
        m.keys(())                                          # back in the lobby: hands off


def seats(m):
    """the players seated on m in this match: (player index, local index)"""
    t, slot, total = m.rd('_net_table', 4), m.r8('_net_slot'), m.r8('_net_total')
    return [(i, b & 3) for i, b in enumerate(t[:total]) if b != 0xFF and b >> 2 == slot]


def ender(winner):
    """a deathmatch to its end: every player but the winner drops bombs where it stands (its fire also
    leaves the round's box), the winner pushes into its corner's wall now and then (or presses nothing:
    winner idle, AWAY)"""
    def drive(m, f):
        want = set()
        for i, local in seats(m):
            if local > 1: continue
            k = (WALL[i] if f % 40 < 2 else 0) if i == winner else (FIRE if f % 6 < 2 else 0)
            if i == winner and m in IDLE: k = 0
            want |= {SETS[local][b] for b in SETS[local] if k & b}
        return want
    return drive


def walker(key):
    return lambda m, f: {key}


krec = None
if KEYS:
    kd = open(KEYS, 'rb').read(); krec = [kd[16 + i * 6:20 + i * 6] for i in range((len(kd) - 16) // 6)]
def recorded(first):
    def drive(m, f):
        r = krec[(f - 1) % len(krec)]
        return {k for j in range(2) for bit, k in SETS[j].items() if r[first + j] & bit}
    return drive


# ---- the lobby, the new builds' ----
def host(m, local, code=''):
    m.wr('_menu_mode', [MODE]); m.wr('_menu_net', [1]); m.wr('_menu_local', [local])
    tap(m, 'SPACE', 4)
    until(lambda: m.code() == '----' and m.has('CHOOSE A ROOM CODE'), 200, f'{m.name}: the code entry')
    for ch in code: tap(m, ch, 3)                          # typed on its keys
    if code: until(lambda: m.has('SPACE HOST'), 50, f'{m.name}: the code typed ({m.code()})')
    tap(m, 'SPACE', 4)
    until(lambda: m.has('LEFT RIGHT MODE') or m.has('SPACE START'), 600, f'{m.name}: its lobby as the host')
    return m.code()


def join(m, local, code='', typed=False, expect='MACHINE 1 STARTS'):
    m.wr('_menu_net', [2]); m.wr('_menu_local', [local])
    tap(m, 'SPACE', 4)
    until(lambda: m.code() == '----' and m.has('TYPE THE ROOM CODE'), 200, f'{m.name}: the code entry')
    if typed:
        for ch in code: tap(m, ch, 3)
    elif code: m.wr('_net_code', code.encode())
    if code: until(lambda: m.has('SPACE JOIN'), 50, f'{m.name}: the code in the entry ({m.code()})')
    tap(m, 'SPACE', 4)
    if expect: until(lambda: m.has(expect), 600, f'{m.name}: "{expect}" in its lobby')


def start(hm, players, others=()):
    until(lambda: hm.has('SPACE START'), 300, f'{hm.name}: SPACE START')
    for m in players: m.kpos = 0
    # SPACE starts when it is let go: one short tap (80 ms), as a player's; right after a match the lobby
    # loop is slower than that, and the game must see it by the presses held between its reads
    tap_tv(hm, 'SPACE', 4)
    until(lambda: all(m.in_match() for m in players), 1500, 'the match started on ' + ' '.join(m.name for m in players))
    for m in others: assert not m.in_match(), f'{m.name} plays but should not'
    print(f'in game: {" ".join(m.name for m in players)}: seats {hm.r8("_net_total")} {hm.rd("_net_table", 4).hex()} '
          f'| delay {" ".join(str(m.r8("_net_delay")) for m in players)} | slots {" ".join(str(m.r8("_net_slot")) for m in players)} '
          f'| seed {hm.r16("_match_seed"):04x} | {time.monotonic() - t0:.0f} s', flush=True)
    return hm.r16('_match_seed')


def play_out(players, winner_machine=None, limit=6000):
    """the match to its end on every machine (back in the lobby)"""
    w = (seats(winner_machine)[0][0] if winner_machine else players[0].r8('_net_total') - 1)
    for m in players: DRIVE[m] = ender(w)
    until(lambda: not any(m.in_match() for m in players), limit, 'the match ended')
    for m in players: DRIVE.pop(m, None); m.keys(())


def compare(seed, players, label):
    keys = [set(k for k in m.seen if k[0] == seed) for m in players]
    common = sorted(k for k in set.intersection(*keys) if all(m.last[seed] >= k[1] + HP - 1 for m in players))   # whole buckets
    mism = [k for k in common if len({m.seen[k] for m in players}) > 1]
    for k in mism: print(f'frame {k[1]}: ' + ' '.join(f'{m.name} {m.seen[k]}' for m in players) + ' MISMATCH')
    print(f'{label}: {len(common)} hashed frames compared, {len(mism)} mismatches', flush=True)
    return common, mism


def gone_check(seed, ms, bits, label):
    """every machine of ms saw the players of bits gone in the same frame of the match: that frame"""
    firsts = [next(((f, t) for g, f, t in m.gone.get(seed, []) if g & bits == bits), None) for m in ms]
    print(f'{label}: players {bits:x} gone at ' + ', '.join(f'{m.name} frame {x[0] if x else None}' for m, x in zip(ms, firsts)), flush=True)
    ok = all(firsts) and len({x[0] for x in firsts}) == 1
    check(ok, f'{label}: the gone players die in the same frame on ' + ' '.join(m.name for m in ms))
    return firsts[0] if ok else None


def bits_of(m):
    return sum(1 << i for i, _ in seats(m))


def fire_out(players, limit=3000):
    """the match to its end with fire now and then (the last player left: its boxes)"""
    for m in players: DRIVE[m] = lambda m, f: {'SPACE'} if f % 8 < 2 else set()
    until(lambda: not any(m.in_match() for m in players), limit, 'the match ended')
    for m in players: DRIVE.pop(m, None); m.keys(())


IDLE = set()
t0 = time.monotonic()
stack_short = False
A_BUILD, B_BUILD = E('A_BUILD', 'build/zx'), E('B_BUILD', 'build/zx')
a = Mach('A', A_BUILD, E('A_NEXT') == '1', E('A_MB03') == '1')
MS = [a] + [Mach(n, B_BUILD if n == 'B' else A_BUILD, n == 'B' and E('B_NEXT') == '1', n == 'B' and E('B_MB03') == '1')
            for n in 'BCD'[:NMACH - 1]]
b = MS[1]
for m in MS:                      # stack watermark (page 0 on a 128K): up to 32 bytes under the stack pointer now
    m.bss = m.S('__BSS_END_tail')
    m.top = m.z.sp - 32 if m.bss < m.z.sp - 32 <= 0xffff else 0xff00
    m.z.poke(m.bss, bytes([0xa5]) * (m.top - m.bss), page=0)
frames(4)
if E('QUIET'):
    for m in MS: m.wr('_plat_tone', b'\xc9')                 # plat_tone returns at once
fails = []


def check(ok, what):
    print(('ok:   ' if ok else 'FAIL: ') + what, flush=True)
    if not ok: fails.append(what)


def finish(extra_ok=True):
    for m in MS:
        m.z.screenshot(f'build/zx_net_{TASK}{m.name}.png')
        if m.z.esp: m.z.esp._deliver()
        if m.z.esp: print(f'{m.name}: ESP receive FIFO, bytes lost: {m.z.esp.lost}' + (f', sent with the UART set wrong: {m.z.esp.garbled}' if hasattr(m.z.esp, 'garbled') else ''))
        mem = m.z.read(m.bss, m.top - m.bss, page=0)
        used_from = next((m.bss + i for i, v in enumerate(mem) if v != 0xa5), m.top)
        print(f'{m.name}: stack reached {used_from:04x} (marked up to {m.top:04x}), {used_from - m.bss} bytes above the program left unused')
        if E('STACK_MIN') and used_from - m.bss < int(E('STACK_MIN')):
            print(f'{m.name}: FAIL: fewer than STACK_MIN={E("STACK_MIN")} bytes left unused'); fails.append('stack')
        if E('STACK_DUMP'):              # the deepest calls: the code addresses left in the stack's lowest part
            code = sorted((int(x.group(2), 16), x.group(1)) for x in
                          (re.match(r'(_\w+)\s+= \$([0-9A-F]+) ; addr, public, [^,]*, \S+, code', l) for l in open(m.map)) if x)
            top = m.z.read(used_from, 0x10000 - used_from, page=0)
            for off in range(0, min(len(top) - 1, 160), 2):
                w = top[off] | top[off + 1] << 8
                fn = max((c for c in code if c[0] <= w), default=None)
                if fn and w - fn[0] < 3000 and w > 0x5dc0: print(f'   {used_from + off:04x}: {w:04x} {fn[1]}+{w - fn[0]}')
    lost = any(m.z.esp and m.z.esp.lost for m in MS)
    if lost: fails.append('ESP receive FIFO overflowed')
    print(f'pace: {a_flushes} flushes of A, {1000 * (time.monotonic() - t0) / max(1, a_flushes):.0f} ms each')
    wall_budget()
    print(f'done: {time.monotonic() - t0:.0f} s, {sum(m.z.sn_calls for m in MS)} Spectranet calls; ' + ('passed' if not fails and extra_ok else 'FAILED: ' + '; '.join(fails)))
    sys.exit(0 if not fails and extra_ok else 1)


# ================= old builds: the classic room (0.2.0 to 0.3.1) =================
def old_host(m):
    m.wr('_menu_mode', [1]); m.wr('_menu_players', [PLAYERS]); m.wr('_menu_net', [1]); m.wr('_menu_local', [LOCAL_A])
    before = m.code()
    tap(m, 'SPACE', 4)
    until(lambda: m.code() != before, 600, f'{m.name}: a room')
    return m.code()


def old_join(m, code):
    m.wr('_menu_net', [2]); m.wr('_menu_local', [LOCAL_B]); m.wr('_net_code', code.encode())
    tap(m, 'SPACE', 4); frames(4); tap(m, 'SPACE', 4)


if a.old or b.old:
    if a.old and b.old:                                     # classic, as before the lasting rooms
        code = old_host(a); print('room code', code, flush=True)
        old_join(b, code)
        until(lambda: b.r8('_net_slot') == 1 and a.r8('_s_members') >= 2, 600, 'B joined')
        frames(40)
        tap(a, 'SPACE', 4); tap(b, 'SPACE', 4)              # both ready (the host goes out last)
        until(lambda: a.in_match() and b.in_match(), 400, 'the classic match started')
        a.z.press('P'); b.z.press('O')
        until(lambda: min(a.r16('_frame_no'), b.r16('_frame_no')) >= N, N * 3, f'{N} frames')
        common = sorted(set(a.seen) & set(b.seen)); mism = [k for k in common if a.seen[k] != b.seen[k]]
        print(f'classic room: {len(common)} hashed frames compared, {len(mism)} mismatches; abort flags {a.r8("_net_abort")}/{b.r8("_net_abort")}')
        check(common and not mism and not a.r8('_net_abort') and not b.r8('_net_abort'), 'two old builds play a classic room on this relay')
    elif b.old:                                             # a new host, an old joiner
        code = host(a, LOCAL_A); print('room code', code, flush=True)
        old_join(b, code)
        refused = []                                        # the old build's own screen (its shadow cells, title codes = ASCII)
        frames(300, lambda: refused.append(1) if b'BUILD MISMATCH' in b.rd('_shadow_vram', 1000) else False)
        check(refused and a.has('WAITING FOR PLAYERS') and not a.has('2 ZX') and b.r8('_title_mode') == 1 and not b.r8('_net_active'),
              'the old joiner tried, was refused (its screen said BUILD MISMATCH), the new host waits alone')
    else:                                                   # an old host, a new joiner
        code = old_host(a); print('room code', code, flush=True)
        join(b, LOCAL_B, code, expect='BUILD MISMATCH')
        check(b.has('UPDATE TO THE LATEST VERSION'), 'the new joiner shows BUILD MISMATCH, UPDATE TO THE LATEST VERSION')
    finish()


# ================= the lasting room =================
def entry_cancel(m, net, letters):
    """BREAK (CAPS SHIFT + SPACE) in the code entry cancels, blank or partly typed: back on the title
    menu, no room (its SPACE must not confirm the code)"""
    m.wr('_menu_net', [net]); m.wr('_menu_local', [1])
    tap(m, 'SPACE', 4)
    until(lambda: m.code() == '----' and m.has('ROOM CODE'), 200, f'{m.name}: the code entry')
    for ch in letters: tap(m, ch, 3)
    until(lambda: m.code().startswith(letters), 50, f'{m.name}: "{letters}" typed')
    m.z.press('CAPS SHIFT', 'SPACE'); frames(4); m.z.release('CAPS SHIFT', 'SPACE')
    menu = lambda: m.rd('_shadow_vram', 1000)[19 * 40 + 3] == 0x22   # the title menu's SELECT arrow (row 20, 24 rows)
    frames(40)
    check(menu() and not m.has('CONNECTING') and m.code() == '----',      # (BREAK puts the code back as it was)
          f'{m.name}: BREAK cancels the code entry ({"HOST" if net == 1 else "JOIN"}, "{letters}" typed)')


def set_name(m, name):
    """the title's NAME row (the last: DOWN until there), SPACE, the name typed on its keys, SPACE: back on
    the title menu, the cursor on its top row (the next SPACE hosts)"""
    m.wr('_menu_net', [1]); m.wr('_menu_local', [LOCAL_A])
    for _ in range(8): tap(m, 'A', 3)                     # DOWN (key set A)
    tap(m, 'SPACE', 4)
    until(lambda: m.has('TYPE YOUR NAME'), 200, f'{m.name}: the name entry')
    for ch in name: tap(m, ch, 3)
    until(lambda: m.rows()[3].replace(' ', '').startswith(name), 50, f'{m.name}: {name} typed')
    tap(m, 'SPACE', 4)
    frames(20)
    check(m.rd('_shadow_vram', 1000)[19 * 40 + 3] == 0x22 and not m.has('CONNECTING'), f'{m.name}: the name {name} set, back on the title')


entry_cancel(a, 1, '')
entry_cancel(b, 2, 'K')
if NAME: set_name(a, NAME)
if PERMANENT:                                               # a joiner that finds the permanent room empty hosts it
    a.wr('_menu_mode', [MODE])
    join(a, LOCAL_A, PERMANENT, typed=True, expect='ROOM ' + PERMANENT)
    until(lambda: (a.has('LEFT RIGHT MODE') or a.has('SPACE START')) and a.has('ALWAYS LISTED'), 600,
          f'A, a joiner, hosts {PERMANENT}')
    CODE = code = PERMANENT
else:
    code = host(a, LOCAL_A, CODE)
print('room code', code, (f'(chosen {CODE}: ' + a.rows()[0].strip() + ')') if CODE else '', f'{time.monotonic() - t0:.0f} s', flush=True)
if CODE: check(a.has(f'ROOM {CODE}'), f'A\'s lobby names the chosen code {CODE}')
if JOIN == 'LIST':
    join(b, LOCAL_B, expect='OPEN ROOMS')
    until(lambda: any(code in r or (CODE and CODE in r) for r in b.rows()[1:7]), 300, 'B: A\'s room in the list')
    print('B\'s list: ' + ' | '.join(r.strip() for r in b.rows() if r.strip()), flush=True)
    mine = lambda: next((i for i, r in enumerate(b.rows()) if 1 <= i <= 6 and r.startswith((CODE or code) + ' ')), None)
    for _ in range(25):                                     # the highlight onto A's room, by its code (other rooms may be listed)
        if mine() is not None and b.r8('_lobby_hl') & (1 << mine()): break
        tap(b, 'A', 3)                                      # DOWN
    check(mine() is not None and bool(b.r8('_lobby_hl') & (1 << mine())), 'A\'s room highlighted in B\'s list')
    tap(b, 'SPACE', 4)
    until(lambda: b.has('MACHINE 1 STARTS'), 600, 'B joined from the list')
    check(b.code() == code, f'B joined A\'s room from the list ({b.code()})')
else:
    join(b, LOCAL_B, CODE or code, typed=bool(CODE))
for m in MS[2:]: join(m, 1, code)
until(lambda: a.has(f'{len(MS)} ZX'), 300, f'A sees {len(MS)} machines')
print('A\'s lobby: ' + ' | '.join(r.strip() for r in a.rows() if r.strip()), flush=True)
if NAME:
    until(lambda: b.rows()[1] == a.rows()[1], 100, 'B: A\'s row')
    check(a.rows()[1].startswith(f'1 {NAME:<8} ') and b.rows()[1] == a.rows()[1] and a.rows()[2].startswith('2 ZX'),
          f'the name in A\'s row on both machines ({a.rows()[1]!r}), B\'s row the machine ({a.rows()[2].strip()!r})')

if E('LOBBYLAG'):                                           # the host's cursor bar: key down -> the bar elsewhere on the screen
    def lobby_lag(n):
        rng = __import__('random').Random(1)
        mp = open(a.map).read()                             # the lobby's read of its keys (0.4.0: at lobby_frame's start)
        IR = a.S('_lobby_read' if re.search(r'^_lobby_read\s', mp, re.M) else '_lobby_frame')
        a.z.set_breakpoint(IR)
        bar = lambda: tuple(r_ for r_ in range(8) if a.rd('_draw_buf', 1000)[(10 + r_) * 40 + 4] == 0xa9)   # (T_INV_SPACE in the
                                                            # box's rows, MENU_Y + 1 on, column MENU_X + 1: at a flush, its picture)
        reads, trials, shown, key, rest, t_press, was, frames_, held = [], [], None, None, 6, None, None, [], 0
        while len(trials) < n:
            for m in MS:
                pc = m.step()
                if m is not a: continue
                if pc == IR:
                    reads.append(a.z.now())
                    if key and t_press[1] is None: t_press = (t_press[0], a.z.now())
                elif pc == a.F:
                    frames_.append(a.z.now()); now = bar()
                    if key and t_press[1] is not None and now != was:
                        trials.append((t_press[0], t_press[1], a.z.now())); a.z.release(key); key, rest = None, rng.randint(5, 9)
                    elif key:
                        held += 1
                        if held > 40: sys.exit(f'FAIL: LOBBYLAG: the bar did not move in 40 frames (rows {a.rows()})')
                    else:
                        rest -= 1
                        if rest <= 0:                       # down at a flush: a press any time since the read before acts the same
                            key, was, held = ('A', 'Q')[len(trials) % 2], now, 0   # DOWN, then UP
                            t_press = (reads[-1], None); a.z.press(key)
        samp = sorted((tw - rng.uniform(tp, tr)) / 3546.9 for i in range(20000) for tp, tr, tw in [trials[i % len(trials)]])
        loop = sorted((y - x) / 3546.9 for x, y in zip(frames_, frames_[1:]))
        med = samp[len(samp) // 2]
        print(f'LOBBYLAG: {len(trials)} presses, key down -> the bar moved on the screen: min {samp[0]:.0f} ms, median {med:.0f}, '
              f'90% {samp[int(len(samp) * .9)]:.0f}, max {samp[-1]:.0f}; a lobby frame {loop[len(loop) // 2]:.0f} ms', flush=True)
        if E('LOBBY_MAX'): check(med <= float(E('LOBBY_MAX')), f'LOBBY_MAX: the bar moves in {med:.0f} ms (median; {E("LOBBY_MAX")} at most)')
    lobby_lag(int(E('LOBBYLAG')))

if CANCEL:
    until(lambda: a.has('SPACE START'), 300, 'A: SPACE START')
    tap(a, 'SPACE', 4)
    until(lambda: a.has('BREAK CANCELS'), 300, 'A: the countdown')
    a.z.press('CAPS SHIFT', 'SPACE')
    until(lambda: a.has('START CANCELLED'), 300, 'A: cancelled')
    frames(60)                                              # held on (about 4 s)
    check(not a.in_match() and a.has('SPACE START') and b.has('START CANCELLED'), 'the host\'s held BREAK cancels; it stays the host')
    a.z.release('CAPS SHIFT'); frames(3); a.z.release('SPACE')   # CAPS SHIFT let go first: SPACE alone for 3 frames
    frames(60)
    check(not a.has('BREAK CANCELS') and not a.in_match() and a.has('SPACE START'), 'letting go of CAPS SHIFT before SPACE starts nothing')

if E('SPACECAPS'):                                          # the host's BREAK with SPACE a frame before CAPS SHIFT
    until(lambda: a.has('SPACE START'), 300, 'A: SPACE START')
    a.z.press('SPACE'); frames(1); a.z.press('CAPS SHIFT')  # (SPACE starts on press: the countdown, then the BREAK)
    frames(10); a.z.release('CAPS SHIFT', 'SPACE')
    until(lambda: a.has('START CANCELLED') or b.has('HOST LEFT') or a.has('BREAK CANCELS'), 300, 'A: cancelled, out of the room, or counting down')
    left = b.has('HOST LEFT')
    how = ('A left the room (BREAK came before the countdown\'s FLAGS)' if left else 'the BREAK cancelled the countdown'
           if a.has('START CANCELLED') else 'the BREAK came with FLAGS and was ignored: the countdown runs')
    print('SPACE a frame before CAPS SHIFT: ' + how, flush=True)
    if a.has('BREAK CANCELS'):
        frames(4); tap(a, ('CAPS SHIFT', 'SPACE'), 4)
        until(lambda: a.has('START CANCELLED'), 300, 'A: a second BREAK cancels')
    frames(60)
    check(not a.in_match() and not b.in_match() and (left or a.has('SPACE START')) and not b.has('MATCH STARTS'),
          'SPACE a frame before CAPS SHIFT: no match, no countdown left running')
    finish()

if SITOUT:
    until(lambda: a.has('SPACE START'), 300, 'A: SPACE START')
    tap(a, 'SPACE', 4)
    until(lambda: b.has('PRESS BREAK TO SIT OUT'), 300, 'B: the countdown')
    b.z.press('CAPS SHIFT', 'SPACE')
    until(lambda: b.has('YOU SIT OUT THIS MATCH'), 300, 'B: sitting out')
    until(lambda: a.in_match(), 1500, 'A in the match')
    frames(40)                                              # B still holds BREAK
    check(not b.in_match() and b.has('YOU SIT OUT THIS MATCH') and a.r8('_net_total') == LOCAL_A, 'B sits out, holding BREAK past the start, and stays in the room')
    b.z.release('CAPS SHIFT', 'SPACE')
    seed = a.r16('_match_seed')
    play_out([a])
    check(b.has('MATCH') or b.has('WINS'), 'B in the lobby after A\'s match: ' + b.rows()[5].strip())

if AWAY:
    seed = start(a, MS)
    IDLE.add(b)
    play_out(MS, winner_machine=b)
    IDLE.discard(b)
    until(lambda: b.has('AWAY - PRESS ANY KEY') and a.has('AWAY'), 300, 'B AWAY')
    check(True, 'B pressed nothing through the match: AWAY')
    start(a, [a], others=[b])
    frames(30)
    check(not b.in_match() and a.r8('_net_total') == LOCAL_A, 'the AWAY machine is out of the next match')
    play_out([a])
    tap(b, 'O', 3)
    until(lambda: not b.has('AWAY'), 300, 'B back after a key')
    check(True, 'a key clears AWAY')

if MATCHES:
    for k in range(MATCHES):
        seed = start(a, MS)
        play_out(MS, winner_machine=a if NAME else None)
        common, mism = compare(seed, MS, f'match {k + 1}')
        check(common and not mism, f'match {k + 1}: the hashes agree')
        until(lambda: a.has('WINS THE MATCH') or a.has('GAME OVER'), 300, 'the result in the lobby')
        print(f'after match {k + 1}: ' + ' | '.join(r.strip() for r in a.rows()[1:1 + len(MS)]) + ' | ' + a.rows()[5].strip(), flush=True)
        w = a if NAME else MS[-1]                           # the last seated player wins (seat 2: B with LOCAL_A=1)
        wrow = a.rows()[1 + MS.index(w)]
        if NAME and LOCAL_A == 1:
            frames(100, lambda: b.has(f'{NAME} WINS THE MATCH'))
            check(a.has(f'{NAME} WINS THE MATCH') and b.has(f'{NAME} WINS THE MATCH'), f'match {k + 1}: the result names {NAME}')
        if LOCAL_A == 1 and LOCAL_B == 1: check(wrow.rstrip().endswith(f' {k + 1}'), f'{w.name}\'s score {k + 1} in the lobby')
    finish()

if CUT_START:                                               # the last machine silent from the countdown on
    z = MS[-1]
    until(lambda: a.has('SPACE START'), 300, 'A: SPACE START')
    tap(a, 'SPACE', 4)
    until(lambda: z.has('MATCH STARTS IN') or z.has('SIT OUT'), 300, f'{z.name}: the countdown')
    z.z.cut = True                                          # (its close lost too: zxemu.drop)
    rest = MS[:-1]
    lost = []                                               # the silent machine notices: CONNECTION LOST (netdev_soft.c)
    until(lambda: (z.has('CONNECTION LOST') and lost.append(1)) or all(m.in_match() for m in rest), 1500,
          'the match started on ' + ' '.join(m.name for m in rest))
    seed = a.r16('_match_seed')
    t = a.z.now()
    for m in rest: DRIVE[m] = walker('P')
    until(lambda: all(any(g for g, _, _ in m.gone.get(seed, [])) for m in rest), 1500, f'{z.name}\'s players gone')
    zb = sum(1 << i for i, b_ in enumerate(a.rd('_net_table', 4)[:a.r8('_net_total')]) if b_ != 0xFF and b_ >> 2 not in
             {m.r8('_net_slot') for m in rest})
    g = gone_check(seed, rest, zb, f'{z.name} silent from the countdown')
    check(g is not None and g[0] <= 1 and not any(m.r8('_net_abort') for m in rest),
          f'{z.name} never sent a frame: gone from frame 0 (seen after frame {g[0] if g else None}), {(g[1] - t) / 3500000 if g else 0:.1f} s '
          'into the match, nobody else aborted')
    fire_out(rest) if len(rest) == 1 else play_out(rest, winner_machine=rest[-1])   # (the last seated is the silent one)
    common, mism = compare(seed, rest, 'the match')
    check(common and not mism, 'the others played the match out')
    if not lost: frames(600, lambda: z.has('CONNECTION LOST'))
    check(lost or z.has('CONNECTION LOST') or z.r8('_s_unheard') > 2,      # (> 2: link_lost called, netdev_soft.c)
          f'{z.name} noticed its dead link in the lobby (ROOM CLOSED OR CONNECTION LOST)')
    finish()

def on_sync(m):
    """a frame sync in the match: late (three TV frames or more since the last), the lead"""
    fr, lt = m.z.read(0x5c78, 1, page=0)[0], m.r8('_last_tick')       # FRAMES, the sync's count
    lead = (m.r16('_shown') + 1 - m.r16('_net_frame')) & 0xffff if m.ra else 0
    z = m.z
    nominal = z.tv() == (z.FL, z.FL)
    m.syncs.append(((fr - lt) & 0xff, lead, m.r8('_net_delay'), z.now(),
                    (m.r8('_lead_max'), m.r8('_plat_frame_idle'), m.r8('_ra_hold')) if m.ra else (),
                    m.r8('_tv_need') if m.need else 3,
                    z.now() % z.FL if nominal or not z._tb else z.now() - z._tb_T0))   # (now() counts whole TV frames)


def ra_summary():
    for m in MS:
        sy = m.syncs[10:]                                   # (the match's first frames: the start's)
        if len(sy) < 2: continue
        n, late = len(sy), sum(x[0] >= x[5] for x in sy)   # the TV frames gone since the last sync's end
        slow = sum(x[0] > x[5] for x in sy)                 # a TV frame lost: the frame took 80 ms or more (at 50 Hz)
        fl = m.z.tv()[1]                                    # the frame's work: from the sync's end (a TV frame's start)
        work = sorted((x[0] * fl + x[6]) / 3546.9 for x in sy)   # to the next sync
        mean = (sy[-1][3] - sy[0][3]) / (n - 1) / 3500      # a game frame, sync to sync, in ms (3.5 MHz T-states)
        leads = {}
        for x in sy: leads[x[1]] = leads.get(x[1], 0) + 1
        sp = m.z.turbo()
        print(f'{m.name}: {n} frames, at the sync {late} late ({late / n * 100:.1f} %: three TV frames gone, the run-ahead\'s '
              f'idle 0), {slow} slow ({slow / n * 100:.1f} %: 80 ms or more); work median {work[n // 2]:.1f} ms, 90 % '
              f'{work[n * 9 // 10]:.1f}, 99 % {work[n * 99 // 100]:.1f}; frames of {mean:.2f} ms' +
              (f' (TV frames {"/".join(map(str, sorted({x[5] for x in sy})))})' if m.need else '') +
              (f'; CPU {sp * 3.5:.1f} MHz' if sp > 1 else '') +
              ('; lead ' + ', '.join(f'{k} {v / n * 100:.0f} %' for k, v in sorted(leads.items())) +
               f' (cap {m.r8("_net_runahead_cap")}); delay {"/".join(map(str, sorted({x[2] for x in sy})))}' if m.ra else ''), flush=True)
        m.slow = slow / n * 100
        if E('RA_LOG') and m.ra:                            # its frames as a CSV, one per sync
            with open(f'{E("RA_LOG")}.{m.name}.csv', 'w') as fo:
                fo.write('t_ms,tv_frames,lead,delay,lead_max,idle_before,ra_hold\n')
                for x in m.syncs: fo.write(f'{x[3] / 3546.9:.1f},{x[0]},{x[1]},{x[2]},' + ','.join(map(str, x[4])) + '\n')
    sy = a.syncs[10:]
    if sy and E('LEAD_MIN'):
        k = sum(x[1] > 0 for x in sy) / len(sy) * 100
        check(k >= float(E('LEAD_MIN')), f'A\'s lead above 0 in {k:.0f} % of its frames (LEAD_MIN {E("LEAD_MIN")})')
    if E('CAP_MAX'):
        k = a.r8('_net_runahead_cap') if a.ra else 0
        check(k <= int(E('CAP_MAX')), f'A\'s net_runahead_cap {k} (CAP_MAX {E("CAP_MAX")})')
    if sy and E('LEAD_MAX'):
        k = max(x[1] for x in sy)
        check(k <= int(E('LEAD_MAX')), f'A\'s lead at most {k} (LEAD_MAX {E("LEAD_MAX")})')
    if sy and E('LATE_MAX'):
        check(a.slow <= float(E('LATE_MAX')), f'A\'s slow frames {a.slow:.1f} % (LATE_MAX {E("LATE_MAX")})')


class KeyLag:
    """KEYLAG: A's player 1 (key set A) rests until its figure stands where the agreed game has it, then
    holds a free direction until the player has moved, then lets go; the time from the key going down to
    the first flush that writes a group of four cells the figure steps into: the step as it is shown, ahead
    of the agreed game (the own-player prediction). The key goes down at a flush; the game sees it at its next read
    (input_read: the keys pressed during the frame's wait are held for it), so a key pressed
    any time since the read before would have acted the same: each move gives a range of lags,
    sampled uniformly."""
    DIRS = [(0x02, 0, 1, 'A'), (0x08, -1, 0, 'O'), (0x04, 1, 0, 'P'), (0x01, 0, -1, 'Q')]   # down, left, right, up

    def __init__(self, m, n):
        self.m, self.n = m, n
        mp = open(m.map).read()
        binary = open(os.path.join(m.build, 'bomber'), 'rb').read()
        t = m.S('fz_group'); pat = bytes([0xcd, t & 0xff, t >> 8]); i = binary.find(pat)
        self.GROUP_RET = 24000 + i + 3                      # after the flush's one call of its group writer
        self.IR = m.S('_input_read')
        for x in (self.GROUP_RET, self.IR): m.z.set_breakpoint(x)
        self.rng = __import__('random').Random(1)
        self.state, self.rest, self.key, self.held = 'rest', 3, None, 0
        self.reads, self.trials, self.blocked, self.want = [], [], 0, None
        self.player = seats(m)[0][0]

    def pos(self):
        p = self.m.rd('_players', 64)[self.player * 16:self.player * 16 + 7]
        return (p[3], p[4]), p[0] and p[5] < 6

    def drive(self, m, f):
        """at a flush (the previous frame's state is what it shows): the keys from now on"""
        xy, alive = self.pos()
        if self.state == 'held' and xy != self.pos0:
            self.state, self.rest, self.key = 'rest', m.r8('_net_delay') + self.rng.randint(4, 6), None   # (the keys sent run out)
        elif self.state == 'held':
            self.held += 1
            if self.held > (m.r8('_net_delay') + 4 if JOY else 6): self.blocked += 1; self.want = None; self.state, self.rest, self.key = 'rest', m.r8('_net_delay') + 4, None
        elif alive:
            self.rest -= 1
            if self.rest <= 0:
                sh = m.rd('_shadow_vram', 960)              # what the screen shows: what the move tests
                free = [d for d in self.DIRS if xy[1] + d[2] < 22 and    # (row 23, the bottom wall: the status line is shown
                        not any(sh[(xy[1] + d[2] + j) * 40 + xy[0] + d[1] + i] in (0x80, 0x88, 0x89)   # on it, PLAT_ROWS 24)
                                for i in (0, 1) for j in (0, 1))]
                if free:
                    d = self.rng.choice(free); self.key, self.state, self.pos0, self.held = d[3], 'held', xy, 0
                    self.press = (self.reads[-1] if self.reads else m.z.now(), None)   # (the read before, the read after)
                    new = {(xy[0] + d[1] + i, xy[1] + d[2] + j) for i in (0, 1) for j in (0, 1)}
                    old = {(xy[0] + i, xy[1] + j) for i in (0, 1) for j in (0, 1)}
                    self.want = {(x // 4, y) for x, y in new - old}   # the groups it steps into: any written now is the step
                else: self.rest = 1
        if JOY == 'KEMPSTON': m.z.ports[0x1f] = {'P': 1, 'O': 2, 'A': 4, 'Q': 8, None: 0}[self.key]   # 1: right, left, down, up
        if JOY == 'FULLER': m.z.ports[0x7f] = 0xff ^ {'Q': 1, 'A': 2, 'O': 4, 'P': 8, None: 0}[self.key]   # 0: up, down, left, right
        if JOY:
            return set()
        return {self.key} if self.key else set()

    def hit(self, pc):
        m = self.m
        if pc == self.IR:
            self.reads.append(m.z.now())
            if self.state == 'held' and self.press[1] is None: self.press = (self.press[0], m.z.now())
        elif pc == self.GROUP_RET and self.want:
            if self.press[1] is not None and (m.r8('fz_g3') // 3, m.r8('fz_crow')) in self.want:
                self.trials.append((self.press[0], self.press[1], m.z.now())); self.want = None

    def done(self): return len(self.trials) >= self.n

    def report(self, label):
        rng, samp = self.rng, []
        for i in range(20000):
            tp, tr, tw = self.trials[i % len(self.trials)]
            samp.append((tw - rng.uniform(tp, tr)) / 3546.9)
        samp.sort()
        q = lambda v: samp[min(len(samp) - 1, int(len(samp) * v))]
        rd = sorted((tw - tr) / 3546.9 for tp, tr, tw in self.trials); self.read_ms = rd[len(rd) // 2]
        print(f'{label}: {len(self.trials)} moves, {self.blocked} blocked; key down -> cell written: min {samp[0]:.0f} ms, '
              f'median {q(.5):.0f}, mean {sum(samp) / len(samp):.0f}, 90% {q(.9):.0f}, max {samp[-1]:.0f}; '
              f'read -> written median {rd[len(rd) // 2]:.0f} ms', flush=True)


class FireLag(KeyLag):
    """FIRELAG: A's player 1 rests, taps fire where it stands (the drop pose there: the first flush that writes its
    cells is timed, as KeyLag's step), then runs to a cell out of the bomb's reach and rests again"""
    REACH = 6                                               # (chars: the blast's 5 and one more)

    def __init__(self, m, n):
        KeyLag.__init__(self, m, n); self.path = []; self.wait = 0
        self.PC = m.S('_players_colours'); m.z.set_breakpoint(self.PC)   # (after every flush, own_first's too)
        self.pose_on, self.poses = None, []

    def hit(self, pc):
        KeyLag.hit(self, pc)
        if pc != self.PC: return
        on = self.m.r8('_player_flash') >> self.player & 1   # the picture just flushed has the drop pose
        if on and self.pose_on is None: self.pose_on = self.m.z.now()
        elif not on and self.pose_on is not None: self.poses.append((self.m.z.now() - self.pose_on) / 3546.9); self.pose_on = None

    def pos(self):                                          # (as shown, the keys sent in it: no turn missed)
        xy, alive = KeyLag.pos(self)
        r = self.m.rd('_own_rec', 32)[self.player * 8:]
        return ((r[0], r[1]) if alive and self.state == 'flee' else xy), alive

    def flee(self, sh, xy):
        """the way (keys) to the nearest cell out of a bomb's reach at xy: around a corner or far off"""
        q, seen = [(xy, [])], {xy}
        for at, way in q:
            if not (abs(at[0] - xy[0]) < 2 and abs(at[1] - xy[1]) < self.REACH or abs(at[1] - xy[1]) < 2 and abs(at[0] - xy[0]) < self.REACH): return way
            if len(way) > 14: continue
            for _, dx, dy, k in self.DIRS:
                to = (at[0] + dx, at[1] + dy)
                if to not in seen and 0 <= to[0] < 39 and 0 <= to[1] < 22 and not any(sh[(to[1] + j) * 40 + to[0] + i] in (0x80, 0x88, 0x89) for i in (0, 1) for j in (0, 1)):
                    seen.add(to); q.append((to, way + [(k, to)]))
        return []

    def drive(self, m, f):
        xy, alive = self.pos()
        if not alive: self.state, self.rest, self.key, self.want = 'rest', 12, None, None
        elif self.state == 'held':                          # fire down for two flushes, then away
            self.held += 1
            if self.held >= 2: self.state, self.wait = 'flee', 45
        elif self.state == 'flee':
            self.wait -= 1
            while self.path and xy == self.path[0][1]: self.path.pop(0)
            self.key = self.path[0][0] if self.path else None
            if self.wait <= 0: self.state, self.rest, self.want = 'rest', self.rng.randint(3, 6), None
        else:
            self.rest -= 1
            if self.rest <= 0:
                sh = m.rd('_shadow_vram', 960); self.path = self.flee(sh, xy)
                if self.path:
                    self.key, self.state, self.pos0, self.held = 'SPACE', 'held', xy, 0
                    self.press = (self.reads[-1] if self.reads else m.z.now(), None)
                    self.want = {((xy[0] + i) // 4, xy[1] + j) for i in (0, 1) for j in (0, 1)}
                else: self.blocked += 1; self.rest = 10
        return {self.key} if self.key else set()


class ToneLag:
    """TONELAG: A's player 1 (key set A) waits until all is still (2 x delay + 8 frames), then taps a
    free direction: down at a flush, up after the game's next key read (one frame's keys: one step);
    the time from the key going down to the step's sound starting (plat_tone with the step's length
    and ratio, core/player.c step_tone). Nobody else moves: every step sound is its."""
    def __init__(self, m, n):
        self.m, self.n = m, n
        self.IR, self.TONE = m.S('_input_read'), m.S('_plat_tone')
        for x in (self.IR, self.TONE): m.z.set_breakpoint(x)
        self.rng = __import__('random').Random(1)
        self.state, self.rest, self.key, self.press, self.last_read = 'rest', 8, None, None, None
        self.trials, self.silent, self.extra = [], 0, 0
        self.player = seats(m)[0][0]

    def drive(self, m, f):
        if self.state == 'wait':
            self.rest -= 1
            if self.rest <= 0:
                if self.press: self.silent += 1             # (a step the game did not take: no sound)
                self.state, self.press, self.rest = 'rest', None, 1
        elif self.state == 'rest':
            self.rest -= 1
            p = m.rd('_players', 64)[self.player * 16:self.player * 16 + 7]
            if self.rest <= 0 and p[0] and p[5] < 6:
                sh, (x, y) = m.rd('_shadow_vram', 960), (p[3], p[4])
                free = [d for d in KeyLag.DIRS if not any(sh[(y + d[2] + j) * 40 + x + d[1] + i] in (0x80, 0x88, 0x89)
                                                          for i in (0, 1) for j in (0, 1))]
                if free:
                    self.key, self.state = self.rng.choice(free)[3], 'down'
                    self.press = [self.last_read if self.last_read else m.z.now(), None]
                else: self.rest = 1
        return {self.key} if self.key else set()

    def hit(self, pc):
        m = self.m
        if pc == self.IR:
            self.last_read = m.z.now()
            if self.state == 'down':                        # read: let go (the next flush's keys: none)
                self.press[1] = m.z.now(); self.key = None; m.keys(())
                self.state, self.rest = 'wait', 2 * m.r8('_net_delay') + 8
        elif pc == self.TONE:
            ln, ratio = m.z.read16(m.z.sp + 2) & 0xff, m.z.read16(m.z.sp + 4)
            if ln != 14 or ratio & 0xff != 0x0a or not m.in_match(): return
            if self.press and self.press[1] is not None:
                self.trials.append((self.press[0], self.press[1], m.z.now())); self.press = None
            else: self.extra += 1                          # (a sound with no tap waiting for it)

    def done(self): return len(self.trials) >= self.n

    def report(self, label):
        rng, samp = self.rng, []
        for i in range(20000):
            tp, tr, tw = self.trials[i % len(self.trials)]
            samp.append((tw - rng.uniform(tp, tr)) / 3546.9)
        samp.sort()
        q = lambda v: samp[min(len(samp) - 1, int(len(samp) * v))]
        rd = sorted((tw - tr) / 3546.9 for tp, tr, tw in self.trials)
        print(f'{label}: {len(self.trials)} steps, {self.silent} taps without a sound, {self.extra} sounds without a tap; '
              f'key down -> step sound: min {samp[0]:.0f} ms, median {q(.5):.0f}, mean {sum(samp) / len(samp):.0f}, '
              f'90% {q(.9):.0f}, max {samp[-1]:.0f}; read -> sound median {rd[len(rd) // 2]:.0f} ms', flush=True)


# ---- one match: N steps of play (or BREAK_AT / CUT_AT) ----
if E('RUNAHEAD') == '0' and a.ra: a.wr('_net_runahead_cap', [0])   # (tcp_present set it at the start)
for m in MS:
    m.z.set_breakpoint(m.SYNC)
    if m.MATCH_RET: m.z.set_breakpoint(m.MATCH_RET)
for m in MS:                      # CLEAR_AT on a run-ahead machine: its live state may be a guess at the flush, which the
    if m.ra: m.FL_LOGIC = m.S('_frame_logic'); m.z.set_breakpoint(m.FL_LOGIC)   # next snap_restore undoes: at an agreed frame's logic
seed = start(a, MS)
if KEYS:
    for m in MS: DRIVE[m] = recorded(0 if m is a else 2)
else:
    DRIVE[a], DRIVE[b] = walker('P'), walker('O')            # both walk: inputs cross the network
    if E('BOMBS'):
        def wanderer(seed):
            g, k = __import__('random').Random(seed), [set()]
            def drive(m, f):
                if f % 5 == 0: k[0] = {g.choice('PAQO')} | ({'SPACE'} if g.random() < .3 else set())
                return k[0]
            return drive
        DRIVE[a], DRIVE[b] = wanderer(1), wanderer(2)
    if E('TONELEN'): DRIVE[a] = lambda m, f: {'PAQO'[f // 12 % 4]}   # (A walks round: right, down, left, up; more steps)
if JOY:                                                     # A's player 1: joystick 1
    if JOY not in ('KEMPSTON', 'FULLER', 'FLOAT', 'FLOATFULLER', 'FIRE'): sys.exit('JOY: KEMPSTON, FULLER, FLOAT, FLOATFULLER or FIRE')
    joy_seen, joy_reads, joy_ret, fuller = 0, 0, None, 'FULLER' in JOY
    def floating():
        """the port with nothing on it: the byte the ULA fetches (the worst: a stick's direction, the same all over
        the picture, another every frame), FFh between the fetches and in the border"""
        t = int(a.z.now()); line, x = divmod(t % a.z.FL, a.z.FL // 312)
        if not 64 <= line < 256 or x >= 128 or x % 8 >= 4: return 0xff
        v = (1, 2, 4, 8)[t // a.z.FL % 4]
        return 0xff ^ v if fuller else v
    a.z.ports[0x7f if fuller else 0x1f] = floating if 'FLOAT' in JOY else 0xff if fuller else 0
    if JOY == 'FIRE': a.z.ports[0x1f] = lambda: 0x10 | (1, 0, 2, 0)[int(a.z.now()) // 40009 % 4]   # held; right, none, left: 11 ms each
    JOY_IR = a.S('_input_read'); a.z.set_breakpoint(JOY_IR)
    a.wr('_joy_type', [2 if fuller else 1]); a.wr('_menu_inputs', [3])   # (JOY_FULLER, JOY_KEMPSTON; INPUT_JOY1, core/game.h)
    if 'FLOAT' in JOY or JOY == 'FIRE': DRIVE[a] = lambda m, f: set()
kl = None
if E('KEYLAG'):
    kl = KeyLag(a, int(E('KEYLAG'))); kl.rest = 40 if JOY else kl.rest; DRIVE[a] = kl.drive
elif E('FIRELAG'):
    kl = FireLag(a, int(E('FIRELAG'))); DRIVE[a] = kl.drive
elif E('TONELAG'):
    kl = ToneLag(a, int(E('TONELAG'))); DRIVE[a] = kl.drive
    for m in MS:
        if m is not a: DRIVE[m] = lambda m, f: set()     # (only A's player 1 steps)
if kl: N = 100000                                           # until the moves are timed (KEYLAG or TONELAG)
IP, UB, SYNC = a.S('_input_poll'), a.S('_update_bombs'), a.S('_plat_frame_sync')
for x in (SYNC, IP, UB): a.z.set_breakpoint(x)
PROF = {a.S(n): n for n in E('PROF', '').split(',') if n}
PDF = open(E('PREDDUMP'), 'wb') if E('PREDDUMP') else None     # PREDDUMP=file: A's predict_players calls (below)
PD_AT = a.S('_predict_players') if PDF else None
pd_open, pd_n, pd_bonus, pd_again = None, 0, 0, 0
if PDF: a.z.set_breakpoint(PD_AT)
def pd_state(m):
    return m.rd('_draw_buf', 1000) + m.rd('_dirty', 96) + m.rd('_player_flash', 1) + m.rd('_pred_owed', 4) \
        + m.rd('_own_rec', 32) + m.rd('_pred_moved', 1) + m.rd('_pred_at', 8)
for x in PROF: a.z.set_breakpoint(x)
prof, pcalls, open_calls, last, work, netw = {}, {}, {}, {}, [], []
fa0 = a.r16('_frame_no')
done = {m: 0 for m in MS}
cut_t = cut_after = None
end = a.z.now() + 120 * 3500000
t_start = {m: m.z.now() for m in MS}                       # (the machines' clocks drifted apart in the lobby)
if E('TONELEN'): a.z.log_ay()
B_SLOW, B_STOP, b_flushes = int(E('B_SLOW', 0)), int(E('B_STOP', 0)), 0
t_match = None                                              # (TONELEN) A's first flush in the match: its tones from then on
while min(done.values()) < N and a.z.now() < end:
    t_min = min(m.z.now() - t_start[m] for m in MS)
    for m in MS:
        if m.z.now() - t_start[m] > t_min + 70908: continue   # a TV frame ahead of the slowest: the machines side by side
                                                            # in emulated time (a breakpoint ends a quantum early)
        pc = m.step()
        if PDF and m is a and pc == PD_AT and pd_open is None:   # PREDDUMP: the state the assembly takes, the picture after
            if a.ra:                                        # (c/platform/host/sim.c SIM_PREDCHECK runs the C on the same)
                sh, st, dr = a.r16('_shown'), a.r16('_sent_to'), a.r8('_ra_dropped')
                fr, n, ring = (sh + 1) & 255, (st - sh) & 255, a.rd('_own_keys', 64)
            else:
                dr, fr, n, ring = 0, a.r16('_net_frame') & 255, (a.r8('_ahead') + 1) & 255, a.rd('_pred_ring', 64)
            pd_bonus = a.r8('_bonus_present')
            pd_ring = None
            if E('PREDFORCE') and pd_n % 3 != 2:            # and fire in every key sent, or in every second one (own_drop:
                pd_ring = ('_own_keys' if a.ra else '_pred_ring', ring)   # one read sent twice is one bomb); put back after
                ring = bytes(v | 0x10 if pd_n % 3 == 0 or i // 4 % 2 == 0 else v for i, v in enumerate(ring))
                a.wr(pd_ring[0], ring)
            if E('PREDFORCE') and pd_n & 1 and not a.ra:    # PREDFORCE=1: every second call as if each figure stood on a
                a.wr('_under', [0x0a, 0x0b, 0x1a, 0x1b] * 4)   # bonus, picked up in the frame (the assembly's rare branch)
                a.wr('_bonus_present', [pd_n & 2])          # or not (bonus_present is put back after the call: it is hashed)
            hdr = bytes([1 if a.ra else 0, a.r8('_net_abort'), dr, fr, n, a.r8('_net_slot')]) + a.rd('_net_table', 4) \
                + a.rd('_players', 64) + ring + a.rd('_under', 16) + a.rd('_bonus_present', 1) \
                + (a.rd('_tone_played', 1) if re.search(r'^_tone_played\s', open(a.map).read(), re.M) else b'\xff')   # (the 48K: a tone this
                                                                                    # frame; ff: a 128K, no such rule)
            hdr += a.rd('_heard_to', 2) if a.ra else b'\0\0'      # (the run-ahead: the newest frame played aloud)
            hdr += a.rd('_own_again', 1)                    # (1: own_first's call, before the wait)
            pd_again += hdr[-1]
            hdr += a.rd('_bombs', 40) + a.rd('_bomb_anim', 1) + a.rd('_map_layer', 1000)   # (own_drop: may a bomb go there)
            pd_open = (a.z.read16(a.z.sp), a.z.sp, hdr + pd_state(a)); a.z.set_breakpoint(pd_open[0])
        elif PDF and m is a and pd_open is not None and pc == pd_open[0] and a.z.sp == pd_open[1] + 2:
            PDF.write(pd_open[2] + pd_state(a)); pd_n += 1; pd_open = None
            a.wr('_bonus_present', [pd_bonus])
            if pd_ring: a.wr(*pd_ring)
        if m is a and pc is not None:                       # A's own quanta, to time its frames
            if pc in PROF and work:
                ret = a.z.read16(a.z.sp)
                if ret not in open_calls:
                    open_calls[ret] = (PROF[pc], a.z.sp, a.z.now()); a.z.set_breakpoint(ret)
            if pc in open_calls and a.z.sp == open_calls[pc][1] + 2:
                n_, _, t = open_calls.pop(pc)
                prof[n_] = prof.get(n_, 0) + a.z.now() - t; pcalls[n_] = pcalls.get(n_, 0) + 1
            if pc == SYNC:
                if 'flush' in last: work.append((a.z.now() - last.pop('flush')) / 3500.0)
            elif pc == IP: last['ip'] = a.z.now()
            elif pc == UB:
                if 'ip' in last: netw.append((a.z.now() - last.pop('ip')) / 3500.0)
            elif pc == a.F: last['flush'] = a.z.now()
        if pc == m.SYNC and m.in_match() and m.r8('_net_active'): on_sync(m)
        if CLEAR_AT and m.ra and pc == m.FL_LOGIC and m.r8('_net_active') and not m.r8('_sim_guessed') and m.r16('_frame_no') == CLEAR_AT:
            sd = m.r16('_match_seed')
            if sd not in m.cleared: m.wr('_stage_cleared', [1]); m.cleared.add(sd); m.t_clear = m.z.now(); m.d_clear = m.r8('_net_delay')
        if kl and m is a and pc is not None: kl.hit(pc)
        if JOY and m is a and pc == JOY_IR:                 # input_read: what it gives the game, at its return
            joy_ret = a.z.read16(a.z.sp); a.z.set_breakpoint(joy_ret)
            if 'FLOAT' in JOY: joy_seen += bool(a.rd('_input_held', 6)[3] | a.rd('_input_last', 6)[3])   # (and what the wait caught)
        elif JOY and m is a and pc is not None and pc == joy_ret:
            k = a.z.hl & 0xff; joy_reads += 1; joy_ret = None
            joy_seen += bool(k) if 'FLOAT' in JOY else bool(k & 0x10)
        if pc == m.F:
            on_flush(m); done[m] += 1
            if m is a and t_match is None and a.in_match() and a.r8('_net_active'): t_match = a.z.now()
            if m is b and (B_SLOW or B_STOP) and m.in_match():   # B stands still a while (t_start back: it seems ahead,
                b_flushes += 1                                   # and waits while the others run on)
                t_start[b] -= int((B_SLOW + (B_STOP if b_flushes % 25 == 0 else 0)) * 3546.9)
            if m is a and BREAK_AT and done[a] == BREAK_AT: DRIVE.pop(a); a.keys(('CAPS SHIFT', 'SPACE'))
            if m is a and BREAK_AT and done[a] == BREAK_AT + 17: a.keys(())
            if m is a and CUT_AT and done[a] == CUT_AT and cut_t is None:
                a.z.cut = True; cut_t = a.z.now(); cut_tm = {x: x.z.now() for x in MS}; abits = bits_of(a)
        if pc == m.MATCH_RET and m.r8('_net_active') and not m.abort: m.abort = m.r8('_net_abort')   # (run_game reads it
                                                    # there and clears it: at turbo within the same quantum, unseen by the poll below)
        if not m.abort and m.r8('_net_abort'): m.abort = m.r8('_net_abort')
        if cut_t is not None and cut_after is None and a.abort:   # when A gave up (before it hangs up)
            cut_after = (a.z.now() - cut_t) / (a.z.FL * 50)                    # (T-states a second: FL x 50)
    if CUT_AT and cut_after is not None and a.z.now() > cut_t + int((cut_after + 8) * a.z.FL * 50): break
    if BREAK_AT and done[a] > BREAK_AT + 17 and not a.in_match(): break
    if kl and (kl.done() or not a.in_match()): break
aborts = tuple(m.abort or m.r8('_net_abort') for m in MS)
print(f'frames: ' + ' '.join(f'{m.name} {m.r16("_frame_no")}' for m in MS) + f' abort {aborts}', flush=True)
common, mism = compare(seed, MS, 'the match')
if PDF: PDF.close(); print(f'PREDDUMP: {pd_n} calls of predict_players written, {pd_again} of them before a wait', flush=True)
if len(work) > 20:
    w, nw = sorted(work[10:]), sorted(netw[10:]) or [0]   # (a run-ahead step: no input_poll)
    pc = lambda v, q: v[min(len(v) - 1, int(len(v) * q))]
    print(f'A: flush and colours (flush .. frame sync, not the frame\'s whole work: tools/zx_frametime.py), median {pc(w, .5):.1f} ms, 90th {pc(w, .9):.1f}, max {w[-1]:.1f}; '
          f'over 60 ms {sum(x > 60 for x in w)} of {len(w)} ({sum(x > 60 for x in w) / len(w) * 100:.0f} %); '
          f'network (input_poll) median {pc(nw, .5):.1f} ms, 90th {pc(nw, .9):.1f}')
    for n_, t in sorted(prof.items(), key=lambda x: -x[1]):
        print(f'   {n_:22} {t / len(work) / 3500.0:5.2f} ms per frame, {pcalls[n_] / len(work):5.1f} calls')
ra_summary()
if E('TONELEN'):                                            # A's channel A: volume up .. volume 0 (in the match)
    on, lens = None, []
    for t, r, v in a.z.ay_log:
        if r != 8 or t_match is None or t < t_match: continue
        if v and on is None: on = t
        elif v and on is not None: lens.append((t - on, 'cut')); on = t   # (a new step: the old one cut)
        elif not v and on is not None: lens.append((t - on, 'end')); on = None
    if on is not None: lens.append((a.z.now() - on, 'open'))   # (still sounding at the end: as long as so far)
    ends = sorted(x / 3546.9 for x, k in lens if k == 'end')
    every = sorted(x / 3546.9 for x, k in lens)                # (a cut one sounded as long as it did too)
    if ends:
        tmax = float(E('TONE_MAX', 45))
        print(f'TONELEN: A\'s channel A, {len(ends)} tones ended ({sum(k == "cut" for x, k in lens)} cut by the next, '
              f'{sum(k == "open" for x, k in lens)} still on): min {ends[0]:.1f} ms, median {ends[len(ends) // 2]:.1f}, '
              f'90% {ends[int(len(ends) * .9)]:.1f}, max {ends[-1]:.1f}; the longest of all {every[-1]:.1f}; '
              f'over {tmax:.0f} ms: {sum(x > tmax for x in every)}', flush=True)
        check(every[-1] <= tmax, f'TONELEN: every tone {tmax:.0f} ms or less (cut and still on too)')
    else: check(False, 'TONELEN: tones on channel A')
if kl:
    sp = a.z.turbo() * 3.5
    kl.report(f'A ({sp:.1f} MHz, {"run-ahead" if a.ra and a.r8("_net_runahead_cap") else "lockstep"}, delay {a.r8("_net_delay")})')
    if isinstance(kl, FireLag) and (E('POSE_MIN') or E('POSE_MAX')): check(kl.poses, 'POSE_MIN, POSE_MAX: a drop pose timed')
    if isinstance(kl, FireLag) and kl.poses:
        print(f'A: {len(kl.poses)} drop poses on the screen for min {min(kl.poses):.0f} ms, median {sorted(kl.poses)[len(kl.poses) // 2]:.0f}, max {max(kl.poses):.0f}', flush=True)
        if E('POSE_MIN'): check(min(kl.poses) >= float(E('POSE_MIN')), f'POSE_MIN: every drop pose stays {E("POSE_MIN")} ms or more (the shortest {min(kl.poses):.0f})')
        if E('POSE_MAX'): check(max(kl.poses) <= float(E('POSE_MAX')), f'POSE_MAX: no drop pose stays over {E("POSE_MAX")} ms (the longest {max(kl.poses):.0f})')
    if E('READ_MAX'): check(kl.read_ms <= float(E('READ_MAX')), f'READ_MAX: a key read is on the screen in {kl.read_ms:.0f} ms (median; {E("READ_MAX")} at most)')
    if JOY: check(not kl.blocked, f'the joystick: {kl.blocked} moves not made in the delay + 4 frames, {kl.n} made')
    check(kl.done(), f'{"KEYLAG" if isinstance(kl, KeyLag) else "TONELAG"}: {kl.n} moves timed')
if 'FLOAT' in JOY: check(joy_reads and not joy_seen, f'JOY={JOY}: no key from a joystick that is not there ({joy_seen} of {joy_reads} reads)')
if JOY == 'FIRE': check(joy_reads and joy_seen == 1, f'JOY=FIRE: fire held all along is one press ({joy_seen} in {joy_reads} reads)')
for m in MS: DRIVE.pop(m, None); m.keys(())
if BREAK_AT:
    until(lambda: a.has('MATCH RUNNING - YOU PLAY NEXT'), 600, 'A: back in its lobby')
    check(not a.in_match() and b.in_match() and not mism, f'A forfeits with BREAK held at frame {BREAK_AT}: in its lobby, in the room; B plays on')
    frames(5)                      # (B's BREAK must come before its match is decided, A's players out and B
                                   # the winner, at about B's frame 100: after 30 here B pressed it at 97 to 100)
    check(a.has('MATCH RUNNING'), 'A still in the room')
    b.keys(('CAPS SHIFT', 'SPACE')); frames(17); b.keys(())        # B forfeits too: nobody left
    until(lambda: a.has('NOBODY LEFT') and b.has('NOBODY LEFT'), 600, 'both back: NOBODY LEFT - MATCH VOID')
    check(True, 'both forfeited: the match void, both in the lobby')
    seed = start(a, MS)
    DRIVE[a], DRIVE[b] = walker('P'), walker('O')
    f0 = a.r16('_frame_no')
    frames(100)
    common, mism = compare(seed, MS, 'the next match')
    check(common and not mism, 'the next match after the forfeits')
    finish()
if CUT_AT:
    print(f'link cut at frame {CUT_AT}: A abort {aborts[0]} after {cut_after if cut_after is None else round(cut_after, 1)} s, '
          f'B abort {aborts[1]} (9 = CONNECTION LOST), B in the match {b.in_match()}')
    check(aborts[0] == 9 and cut_after and 9 <= cut_after <= 12 and not mism, 'A: CONNECTION LOST about 10 s after its link went silent')
    rest = MS[1:]
    g = gone_check(seed, rest, abits, 'A cut')
    if g:
        waits = [(next(t for gg, f, t in m.gone[seed] if gg & abits == abits) - cut_tm[m]) / (m.z.FL * 50) for m in rest]
        print('A cut -> its players gone: ' + ', '.join(f'{m.name} {w:.1f} s' for m, w in zip(rest, waits)) + ' (emulated)', flush=True)
        check(all(w < 10 for w in waits), 'the others saw A gone within their own 10 s')
    check(not any(aborts[1:]) and all(m.in_match() or m.has('WINS') or m.has('GAME OVER') for m in rest),   # (co-op: over already)
          'the others play on (the relay gave up on A): frames ' + ' '.join(f'{m.name} {m.r16("_frame_no")}' for m in rest))
    if any(m.in_match() for m in rest): (fire_out if len(rest) == 1 else play_out)(rest)
    if CLEAR_AT:
        early = [(m.name, g[:2]) for m in MS for g in m.gone.get(seed, []) if g[0] and g[2] < cut_tm[m]]   # before the cut
        check(all(seed in m.cleared for m in MS) and not early,
              f'the stage cleared after frame {CLEAR_AT} on every machine, its bonus count marked nobody gone ({early})')
    until(lambda: b.has('WINS THE MATCH') or b.has('GAME OVER'), 600, 'the result in B\'s lobby')
    check(not b.has('VOID') and not b.has('DIFFER'), 'the match after the cut ended with a result: ' + b.rows()[5].strip())
    common, mism = compare(seed, rest, 'the match, the others')
    check(common and not mism, 'their hashes agree to the end')
    finish()
check(common and not mism and not any(aborts), f'{min(N, done[a])} steps of the match: the hashes agree, nobody aborted')
if CLEAR_AT:
    check(all(seed in m.cleared for m in MS) and not any(g[0] for m in MS for g in m.gone.get(seed, [])) and a.r8('_stage') > 1,
          f'the stage cleared after frame {CLEAR_AT} on every machine (stage {a.r8("_stage")} now), nobody marked gone')
if SITOUT:
    check(b.in_match() and b.r8('_net_total') == LOCAL_A + LOCAL_B, 'B, who sat out, plays this match')
finish()
