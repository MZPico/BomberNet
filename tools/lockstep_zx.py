#!/usr/bin/env python3
"""Emulated ZX Spectrums with a Spectranet in a lasting room (docs/rooms-design.md)
through the relay: A hosts (HOST, SPACE in the blank code entry: a random
code), B joins by code, A starts the match from the lobby (the relay counts
down), then the state hashes of the machines are compared frame by frame.

  tools/lockstep_zx.py [steps]           local relay (127.0.0.1, RELAY_PORT or 8765)
  RELAY=real tools/lockstep_zx.py        production, api.mzpico.com
  PLAYERS=3 LOCAL_A=2 LOCAL_B=1 ...      local players per machine (PLAYERS: the old builds' room size)
  B_BUILD=build/v031/build/zx ...        B runs another build (its bomber and bomber.map); an old one
                                         (0.2.0 to 0.3.1, no lasting rooms): both old play a classic
                                         room as before, one old and one new must end with BUILD MISMATCH
  A_BUILD=build/zx128 ...                A too; a build with a bank6 file is a 128K Spectrum,
                                         an eLeMeNt with an ESP-01 when that is its driver
  A_NEXT=1, B_NEXT=1 ...                 that machine is a ZX Spectrum Next with its ESP instead
                                         (NEXT_TIMING=7: its video timing, HDMI; default 0)
  KEYS=build/ref/dm4.bnr ...             the players' keys from a recording (A's local players
                                         are its players 1 and 2, B's 3 and 4): a busy match
  QUIET=1 ...                            tones off
  STACK_MIN=100 ...                      fail when the stack watermark leaves fewer bytes unused above the program
  PROF=_net_send,_ws_poll,...            A's time per game frame in each of these functions, entry to
                                         return (calls they make included)
  MACHINES=4 ...                         four Spectrums (A hosts, B, C, D join; all A_BUILD)
The lasting room's own (the relay drives the lobby; every match is played to its end, a
deathmatch: the losers drop bombs where they stand, the winner pushes into its corner's wall):
  MATCHES=3 ...                          three matches in a row, the hashes compared in each, the
                                         lobby's scores checked after each
  CODE=ANNA ...                          A types a chosen code on its keys, B types it too
  JOIN=LIST ...                          B joins through the list of open rooms (SPACE, the code blank)
  SITOUT=1 ...                           B holds BREAK from the countdown past its end: B sits the
                                         match out and stays in the room, then plays the next one
                                         (LOCAL_A=2 by default then, so that A alone can play)
  CANCEL=1 ...                           A holds BREAK in the countdown: cancelled, A stays the host;
                                         then the match starts as usual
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
                                         sends a frame, the others get its gone marker from frame 0
"""
import re, os, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from zxemu import ZX, sym_from_map

N = int(sys.argv[1]) if len(sys.argv) > 1 else 60
E = os.environ.get
relay = None if E('RELAY') == 'real' else ('127.0.0.1', int(E('RELAY_PORT', 8765)))
PLAYERS, LOCAL_B = int(E('PLAYERS', 2)), int(E('LOCAL_B', 1))
MATCHES, CODE, JOIN, SITOUT, CANCEL, AWAY = int(E('MATCHES', 0)), E('CODE', ''), E('JOIN', ''), E('SITOUT'), E('CANCEL'), E('AWAY')
LOCAL_A = int(E('LOCAL_A', 2 if SITOUT or AWAY else 1))
BREAK_AT, CUT_AT, KEYS, CUT_START = int(E('BREAK_AT', 0)), int(E('CUT_AT', 0)), E('KEYS'), E('CUT_START')
NMACH = int(E('MACHINES', 2))
MODE, CLEAR_AT = int(E('MODE', 1)), int(E('CLEAR_AT', 0))
HP = 16
UP, DOWN, RIGHT, LEFT, FIRE = 0x01, 0x02, 0x04, 0x08, 0x10
SETS = ({0x01: 'Q', 0x02: 'A', 0x08: 'O', 0x04: 'P', 0x10: 'SPACE'},      # key set A (local player 1)
        {0x01: '9', 0x02: '8', 0x08: '6', 0x04: '7', 0x10: '0'})          # key set B (local player 2)
WALL = (LEFT, RIGHT, UP, DOWN)            # per player: into the wall of its deathmatch corner (no step)


class Mach:
    """One Spectrum: its build's symbols, its memory (the game's variables in page 0), its keys."""
    def __init__(self, name, build, next_=False):
        self.name, self.build = name, build
        self.map = os.path.join(build, 'bomber.map')
        text = open(self.map).read()
        self.old = '_lobby_lines' not in text               # 0.2.0 to 0.3.1: the classic lobby
        b6 = os.path.join(build, 'bank6')
        esp = os.path.exists(b6) and 'stream_rx' in open(b6 + '.map').read()      # the ESP-01 driver in bank 6
        if next_ and not esp: sys.exit(f'{build}: a Next needs the ESP driver in bank 6 (A_NEXT/B_NEXT)')
        if esp and next_: esp = 'next'
        self.z = ZX(spectranet=not esp, esp01=esp, relay=relay, bank6=b6 if os.path.exists(b6) else None)
        self.z.load(os.path.join(build, 'bomber'))
        self.F = self.S('_flush_screen')
        self.z.set_breakpoint(self.F)
        self.held = set()
        self.seen = {}                                      # (seed, frame // HP * HP) -> hash
        self.kpos = 0
        self.last = {}                                      # seed -> the last frame seen
        self.abort = 0                                      # the first abort seen in a match
        self.gone = {}                                      # seed -> [(the players gone as bits, frame, emulated time)]
        self.cleared = set()                                # the matches whose stage CLEAR_AT cleared
    def S(self, n): return sym_from_map(self.map, n)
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
            if m.z.step() == m.F:
                on_flush(m)
                if left[m]: left[m] -= 1
                if cond and cond(): return True
    return cond() if cond else None


def until(cond, n, what):
    if not frames(n, cond):
        for m in MS:
            m.z.screenshot(f'build/zx_net_{m.name}.png')
            print(f'{m.name}: title_mode {m.r8("_title_mode")} code {m.code()!r} rows ' + ' | '.join(r.strip() for r in m.rows()), flush=True)
        sys.exit(f'FAIL: {what} (not within {n} frames)')


def tap(m, key, n=3):
    m.z.press(*key) if isinstance(key, tuple) else m.z.press(key)
    frames(n)
    m.z.release(*key) if isinstance(key, tuple) else m.z.release(key)
    frames(2)


# ---- what each machine does at its flushes: hashes, and the players' keys in a match ----
DRIVE = {}                     # machine -> function(m, frame) giving the keys (names) in a match
def on_flush(m):
    if m.in_match() and (m.old or m.r8('_net_active')):
        f = m.r16('_frame_no')
        sd = m.r16('_match_seed')
        if f >= HP: m.seen[(sd, (f // HP) * HP)] = m.r16('_state_hash').to_bytes(2, 'little').hex()
        m.last[sd] = max(m.last.get(sd, 0), f)
        if CLEAR_AT and f == CLEAR_AT and sd not in m.cleared: m.wr('_stage_cleared', [1]); m.cleared.add(sd); m.t_clear = m.z.now(); m.d_clear = m.r8('_net_delay')
        if CLEAR_AT and sd in m.cleared and not hasattr(m, 't_next') and m.r8('_stage') > 1:
            m.t_next = m.z.now()                            # the next stage's first frame: the bonus count done
            print(f'{m.name}: the stage clear (its delay then {m.d_clear}) and its bonus count took {(m.t_next - m.t_clear) / 3500000:.1f} s (emulated)', flush=True)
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
    tap(hm, 'SPACE', 4)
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
a = Mach('A', A_BUILD, E('A_NEXT') == '1')
MS = [a] + [Mach(n, B_BUILD if n == 'B' else A_BUILD, n == 'B' and E('B_NEXT') == '1') for n in 'BCD'[:NMACH - 1]]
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
        m.z.screenshot(f'build/zx_net_{m.name}.png')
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
    m.z.press('CAPS SHIFT', 'SPACE'); frames(4); m.z.release('CAPS SHIFT', 'SPACE')
    menu = lambda: m.rd('_shadow_vram', 1000)[19 * 40 + 3] == 0x22   # the title menu's SELECT arrow (row 20, 24 rows)
    frames(40)
    check(menu() and not m.has('CONNECTING') and m.code().startswith(letters) and '-' in m.code(),
          f'{m.name}: BREAK cancels the code entry ({"HOST" if net == 1 else "JOIN"}, "{letters}" typed)')


entry_cancel(a, 1, '')
entry_cancel(b, 2, 'K')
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
        play_out(MS)
        common, mism = compare(seed, MS, f'match {k + 1}')
        check(common and not mism, f'match {k + 1}: the hashes agree')
        until(lambda: a.has('WINS THE MATCH') or a.has('GAME OVER'), 300, 'the result in the lobby')
        print(f'after match {k + 1}: ' + ' | '.join(r.strip() for r in a.rows()[1:1 + len(MS)]) + ' | ' + a.rows()[5].strip(), flush=True)
        w = MS[-1]                                          # the last seated player wins (seat 2: B with LOCAL_A=1)
        wrow = a.rows()[1 + MS.index(w)]
        if LOCAL_A == 1 and LOCAL_B == 1: check(wrow.rstrip().endswith(f' {k + 1}'), f'{w.name}\'s score {k + 1} in the lobby')
    finish()

if CUT_START:                                               # the last machine silent from the countdown on
    z = MS[-1]
    until(lambda: a.has('SPACE START'), 300, 'A: SPACE START')
    tap(a, 'SPACE', 4)
    until(lambda: z.has('MATCH STARTS IN') or z.has('SIT OUT'), 300, f'{z.name}: the countdown')
    z.z.cut = True
    rest = MS[:-1]
    until(lambda: all(m.in_match() for m in rest), 1500, 'the match started on ' + ' '.join(m.name for m in rest))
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
    finish()

# ---- one match: N steps of play (or BREAK_AT / CUT_AT) ----
seed = start(a, MS)
if KEYS:
    for m in MS: DRIVE[m] = recorded(0 if m is a else 2)
else:
    DRIVE[a], DRIVE[b] = walker('P'), walker('O')            # both walk: inputs cross the network
IP, UB, SYNC = a.S('_input_poll'), a.S('_update_bombs'), a.S('_plat_frame_sync')
for x in (SYNC, IP, UB): a.z.set_breakpoint(x)
PROF = {a.S(n): n for n in E('PROF', '').split(',') if n}
for x in PROF: a.z.set_breakpoint(x)
prof, pcalls, open_calls, last, work, netw = {}, {}, {}, {}, [], []
RA_LOG = E('RA_LOG')                                       # A's frames as a CSV: the run-ahead experiment
ralog, ra_last = [], {}
if RA_LOG:
    def _sym(n):
        try: return a.S(n)
        except KeyError: return None
    RA_MARK = {x for x in (_sym('_net_runahead_step'), _sym('_sim_frame_begin')) if x}
    RA_LS, RA_NF, RA_SH, RA_ID, RA_DL = (_sym(n) for n in ('_lead_max', '_net_frame', '_shown', '_plat_frame_idle', '_net_delay'))
    for x in RA_MARK: a.z.set_breakpoint(x)
B_STALL = [int(x) for x in E('B_STALL', '0,0').split(',')]  # every n of A's frames B stands still for k TV frames (jitter)
b_until = 0
fa0 = a.r16('_frame_no')
done = {m: 0 for m in MS}
cut_t = cut_after = None
end = a.z.now() + 120 * 3500000
while min(done.values()) < N and a.z.now() < end:
    for m in MS:
        if m is b and a.z.now() < b_until: continue
        pc = m.z.step()
        if m is a and pc == a.F and B_STALL[0] and done[a] % B_STALL[0] == B_STALL[0] - 1:
            b_until = a.z.now() + B_STALL[1] * 70908
        if m is a and pc is not None:                       # A's own quanta, to time its frames
            if pc in PROF and work:
                ret = a.z.read16(a.z.sp)
                if ret not in open_calls:
                    open_calls[ret] = (PROF[pc], a.z.sp, a.z.now()); a.z.set_breakpoint(ret)
            if pc in open_calls and a.z.sp == open_calls[pc][1] + 2:
                n_, _, t = open_calls.pop(pc)
                prof[n_] = prof.get(n_, 0) + a.z.now() - t; pcalls[n_] = pcalls.get(n_, 0) + 1
            if RA_LOG and pc == SYNC: ra_last['sync'] = a.z.now()
            if RA_LOG and pc in RA_MARK and 'sync' in ra_last and a.in_match():   # the first after a sync: its return
                rd = lambda x, k=1: a.z.read(x, k, page=0) if x else bytes(k)
                ralog.append((ra_last.pop('sync'), a.z.now(), rd(RA_ID)[0], rd(RA_LS)[0],
                              (int.from_bytes(rd(RA_SH, 2), 'little') + 1 - int.from_bytes(rd(RA_NF, 2), 'little')) & 0xffff if RA_SH else 0,
                              rd(RA_DL)[0], a.r16('_frame_no')))
            if pc == SYNC:
                if 'flush' in last: work.append((a.z.now() - last.pop('flush')) / 3500.0)
            elif pc == IP: last['ip'] = a.z.now()
            elif pc == UB:
                if 'ip' in last: netw.append((a.z.now() - last.pop('ip')) / 3500.0)
            elif pc == a.F: last['flush'] = a.z.now()
        if pc == m.F:
            on_flush(m); done[m] += 1
            if m is a and BREAK_AT and done[a] == BREAK_AT: DRIVE.pop(a); a.keys(('CAPS SHIFT', 'SPACE'))
            if m is a and BREAK_AT and done[a] == BREAK_AT + 17: a.keys(())
            if m is a and CUT_AT and done[a] == CUT_AT and cut_t is None:
                a.z.cut = True; cut_t = a.z.now(); cut_tm = {x: x.z.now() for x in MS}; abits = bits_of(a)
        if not m.abort and m.r8('_net_abort'): m.abort = m.r8('_net_abort')
        if cut_t is not None and cut_after is None and a.abort:   # when A gave up (before it hangs up)
            cut_after = (a.z.now() - cut_t) / 3500000
    if CUT_AT and cut_after is not None and a.z.now() > cut_t + int((cut_after + 8) * 3500000): break
    if BREAK_AT and done[a] > BREAK_AT + 17 and not a.in_match(): break
aborts = tuple(m.abort or m.r8('_net_abort') for m in MS)
print(f'frames: ' + ' '.join(f'{m.name} {m.r16("_frame_no")}' for m in MS) + f' abort {aborts}', flush=True)
if RA_LOG:
    with open(RA_LOG, 'w') as fo:
        fo.write('sync_in,sync_out,idle,lead_max,lead,delay,frame_no\n')
        for r in ralog: fo.write(','.join(map(str, r)) + '\n')
common, mism = compare(seed, MS, 'the match')
if len(work) > 20:
    w, nw = sorted(work[10:]), sorted(netw[10:]) or [0]
    pc = lambda v, q: v[min(len(v) - 1, int(len(v) * q))]
    print(f'A: flush and colours (flush .. frame sync, not the frame\'s whole work: tools/zx_frametime.py), median {pc(w, .5):.1f} ms, 90th {pc(w, .9):.1f}, max {w[-1]:.1f}; '
          f'over 60 ms {sum(x > 60 for x in w)} of {len(w)} ({sum(x > 60 for x in w) / len(w) * 100:.0f} %); '
          f'network (input_poll) median {pc(nw, .5):.1f} ms, 90th {pc(nw, .9):.1f}')
    for n_, t in sorted(prof.items(), key=lambda x: -x[1]):
        print(f'   {n_:22} {t / len(work) / 3500.0:5.2f} ms per frame, {pcalls[n_] / len(work):5.1f} calls')
for m in MS: DRIVE.pop(m, None); m.keys(())
if BREAK_AT:
    until(lambda: a.has('MATCH RUNNING - YOU PLAY NEXT'), 600, 'A: back in its lobby')
    check(not a.in_match() and b.in_match() and not mism, f'A forfeits with BREAK held at frame {BREAK_AT}: in its lobby, in the room; B plays on')
    frames(30)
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
        waits = [(next(t for gg, f, t in m.gone[seed] if gg & abits == abits) - cut_tm[m]) / 3500000 for m in rest]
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
check(common and not mism and not any(aborts), f'{N} steps of the match: the hashes agree, nobody aborted')
if CLEAR_AT:
    check(all(seed in m.cleared for m in MS) and not any(g[0] for m in MS for g in m.gone.get(seed, [])) and a.r8('_stage') > 1,
          f'the stage cleared after frame {CLEAR_AT} on every machine (stage {a.r8("_stage")} now), nobody marked gone')
if SITOUT:
    check(b.in_match() and b.r8('_net_total') == LOCAL_A + LOCAL_B, 'B, who sat out, plays this match')
finish()
