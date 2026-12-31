#!/usr/bin/env python3
"""The lasting rooms' lobby (docs/rooms-design.md), played by several
networked machines on the PC (c/platform/host/netsim.c: the whole game with
the software network device, its keys given by this driver) through a
reference relay of its own, with short time limits.

  tools/build_netsim.sh && tools/lobby_test.py [scenario ...]
  tools/lobby_test.py --list               the scenarios' names

Scenarios (default: all): basic, names, chosen, list, pages, sitout, cancel, away,
forfeit, forfeithash, forfeithash_ra, breakhold, hostforfeit, caps, drift, spacecaps, spaceafter, shorttap, heldspace, heldaway, coalesce, deaf, lost, lost_match, members, host,
four, full, mismatch, idle, old_relay, tones, and the gone marker's: gone_cut,
gone_last, gone_stall, gone_coop, gone_ra, gone_p1, coop_switch, coop_switch_ra, decided_break; delay8, predspan, stepsound, stepsound8, owndrop, linetap, localbar, listbar, ra_roundend, tonelen
(a match at the delay's most, one machine stopped a moment: the input window); guess_ra (the run-ahead's
guess of a late machine's player); the title's and the entries' keys: onpress, rename, partial, enter. Every match's
state hashes are compared between the machines that played it.

  RELAY_PORT=18765         the relay's WebSocket port (the TCP one: + 1)
  NETSIM_MS=20             the machines' frame (60 ms on the real ones)
  NETSIM=..., NETSIM_RA=...  other builds of the networked machine (lockstep, run-ahead)
  OLD_NETSIM=c/build/netsim_old   for mismatch: a build with an older BUILD_ID
                                  (tools/build_netsim.sh -DBUILD_ID=0x0604 -o build/netsim_old)
  OLD_RELAY=/path/relay.py        for old_relay: a relay without lasting rooms (v0.3.1's)
  RELAY_SCRIPT=/path/relay.py     every relay of the run is this one (an older release's: the mixed checks); the
                                  relay's log of the diagnostics (BYE, the match's summary) is not checked
  NETSIM_ALT=...                  machines B and D run this build instead (an older release's: a mixed room)
  LOBBY_DIAG=0                    the relay's log of the diagnostics not checked (machines of an older release)
"""
import concurrent.futures, os, random, re, signal, subprocess, sys, threading, time, socket, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, '..')
PORT = int(os.environ.get('RELAY_PORT', 18765))
NETSIM = os.environ.get('NETSIM') or os.path.join(ROOT, 'c', 'build', 'netsim')
NETSIM_RA = os.environ.get('NETSIM_RA') or os.path.join(ROOT, 'c', 'build', 'netsim_ra')    # run-ahead (built by gone_ra when missing or older)
MS = os.environ.get('NETSIM_MS', '20')
RELAY_SCRIPT = os.environ.get('RELAY_SCRIPT')
NETSIM_ALT = os.environ.get('NETSIM_ALT')
DIAG = not RELAY_SCRIPT and os.environ.get('LOBBY_DIAG') != '0'   # the relay of this tree and machines that send
                                              # the diagnostics: its log of them is checked (LOBBY_DIAG=0: not)
SPACE, UP, DOWN, RIGHT, LEFT = 0x10, 0x01, 0x02, 0x04, 0x08
PY = os.path.join(ROOT, 'build', 'venv', 'bin', 'python')
if not os.path.exists(PY): PY = sys.executable


class Relay:
    def __init__(self, port, script=None, **settings):
        self.port = port
        script = script or RELAY_SCRIPT
        env = dict(os.environ, RELAY_TCP_PORT=str(port + 1), RELAY_TRACE='1', **{k: str(v) for k, v in settings.items()})
        rdir = os.path.dirname(script) if script else os.path.join(ROOT, 'relay')
        mod = os.path.splitext(os.path.basename(script))[0] if script else 'relay'
        self.log = open(os.path.join(ROOT, 'build', f'lobby_relay_{port}.log'), 'w')
        self.p = subprocess.Popen([PY, '-m', 'uvicorn', '--app-dir', rdir, f'{mod}:app', '--host', '127.0.0.1',
                                   '--port', str(port)], env=env, stdout=self.log, stderr=subprocess.STDOUT)
        for _ in range(100):
            try:
                socket.create_connection(('127.0.0.1', port), 0.2).close(); return
            except OSError: time.sleep(0.1)
        sys.exit('the relay did not start')

    def close(self):
        self.p.terminate(); self.p.wait()


LIVE = []                                     # the machines of the running scenario: shown when it fails


class Machine:
    def __init__(self, name, port, binary=NETSIM, ms=None, env=None):
        self.name = name
        LIVE.append(self)
        if NETSIM_ALT and binary == NETSIM and name in ('B', 'D'): binary = NETSIM_ALT
        self.p = subprocess.Popen([binary], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, bufsize=1,
                                  env=dict(os.environ, NET_RELAY=f'127.0.0.1:{port}', NETSIM_MS=str(ms or MS),
                                           ASAN_OPTIONS='detect_leaks=0', **(env or {})))
        self.st, self.rows, self.hl = {}, [''] * 8, [0] * 8
        self.lead = 0                         # the run-ahead's largest lead seen (netsim_ra)
        self.aborts = set()                   # every net_abort value seen
        self.brk_at = []                      # brkidle: the frames BREAK went down at
        self.gone = []                        # (the players gone as bits, the frame, the match's seed), as they change
        self.hashes = {}                      # (the match's seed, frame) -> hash
        self.match = 0                        # matches this machine entered
        self.log = []
        self.lock = threading.Lock()
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self):
        for l in self.p.stdout:
            l = l.rstrip('\n')
            with self.lock:
                if l.startswith('S '):
                    p = l.split()[1:]
                    st = dict(zip(p[0::2], p[1::2]))
                    if self.st.get('title') == '1' and st.get('title') == '0': self.match += 1
                    self.st = st
                    if st['title'] == '0' and st['active'] == '1': self.hashes[(st['seed'], int(st['frame']))] = st['hash']
                    self.aborts.add(st.get('abort'))
                    if self.lead < int(st.get('lead', 0)) <= 8: self.lead = int(st['lead'])   # (255: between rounds)
                elif l.startswith('L '):
                    _, r, hl, *t = l.split(' ', 3) + ['']
                    self.rows[int(r)], self.hl[int(r)] = (t[0] if t else ''), int(hl)
                    self.log.append(f'{self.name} row {r}{"*" if hl == "1" else " "}: {self.rows[int(r)]}')
                elif l.startswith('B '):
                    self.brk_at.append(int(l.split()[1])); self.log.append(f'{self.name}: {l}')
                elif l.startswith('G '):
                    _, g, fr, seed = l.split()
                    self.gone.append((int(g, 16), int(fr), seed))
                    self.log.append(f'{self.name}: {l}')
                else:
                    self.log.append(f'{self.name}: {l}')

    def cmd(self, s):
        self.p.stdin.write(s + '\n'); self.p.stdin.flush()

    def keys(self, k): self.cmd(f'keys {k:x}')
    def tap(self, k, t=0.15):
        self.keys(k); time.sleep(t); self.keys(0); time.sleep(t)
    def brk(self, down): self.cmd(f'brk {1 if down else 0}')
    def setv(self, var, v): self.cmd(f'set {var} {v}')
    def get(self, k): return self.st.get(k)
    def title(self): return self.st.get('title') == '1'        # the title or the lobby: not in a match
    def menu(self): return self.st.get('menu') == '1'          # the title's menu: not in a room
    def text(self): return '\n'.join(self.rows)
    def has(self, s): return not self.menu() and any(s in r for r in self.rows)
    def close(self):
        try: self.cmd('quit')
        except (BrokenPipeError, OSError): pass
        try: self.p.wait(3)
        except subprocess.TimeoutExpired: self.p.kill()


def wait(cond, secs, what):
    t = time.monotonic()
    while time.monotonic() - t < secs:
        if cond(): return
        time.sleep(0.05)
    raise AssertionError(f'timed out ({secs} s): {what}')


def host(m, mode=1, local=1, code=None):
    """m creates a room: HOST, the code entry, SPACE (a random code) or the letters first"""
    wait(m.menu, 10, f'{m.name}: on the title')
    m.setv('menu_net', 1); m.setv('menu_mode', mode); m.setv('menu_local', local)
    time.sleep(0.2)
    m.tap(SPACE)
    wait(lambda: m.has('CHOOSE A ROOM CODE'), 5, f'{m.name}: the code entry')
    if code:
        m.cmd(f'type {code}')
        wait(lambda: m.has('SPACE HOST'), 5, f'{m.name}: the code typed')
    m.tap(SPACE)
    wait(lambda: m.has('LEFT RIGHT MODE') or m.has('SPACE START'), 10, f'{m.name}: the lobby as the host')
    return m.get('code')


def join(m, code=None, local=1, expect='MACHINE 1 STARTS'):
    """m joins: JOIN, the code typed (none: the list of rooms)"""
    wait(m.menu, 10, f'{m.name}: on the title')
    m.setv('menu_net', 2); m.setv('menu_local', local)
    time.sleep(0.2)
    m.tap(SPACE)
    wait(lambda: m.has('TYPE THE ROOM CODE'), 5, f'{m.name}: the code entry')
    if code:
        m.cmd(f'type {code}')
        wait(lambda: m.has('SPACE JOIN'), 5, f'{m.name}: the code typed')
    m.tap(SPACE)
    if expect: wait(lambda: m.has(expect), 10, f'{m.name}: "{expect}" in its lobby')


def set_name(m, letters, downs=0, net=1):
    """m's name on the title: the NAME row (the last, DOWN until there), SPACE, the letters typed, then DOWN
    pressed `downs` times on the next place (from blank: 9, 8, ...: the digits have no keys), SPACE"""
    wait(m.menu, 10, f'{m.name}: on the title')
    m.setv('menu_net', net)
    time.sleep(0.2)
    for _ in range(8): m.tap(DOWN, 0.08)
    m.tap(SPACE)
    wait(lambda: m.has('TYPE YOUR NAME'), 5, f'{m.name}: the name entry')
    m.cmd(f'type {letters}')
    wait(lambda: m.rows[3].replace(' ', '').startswith(letters), 5, f'{m.name}: {letters} typed')
    for _ in range(downs): m.tap(DOWN, 0.08)
    shown = m.rows[3].replace(' ', '').rstrip('-')
    m.tap(SPACE)
    wait(m.menu, 5, f'{m.name}: back on the title')
    return shown


def start(hostm, players, secs=15):
    wait(lambda: hostm.has('SPACE START'), 10, f'{hostm.name}: SPACE START')   # (a key before the room is back is not seen)
    hostm.tap(SPACE)
    wait(lambda: all(not m.title() for m in players), secs, 'the match started on ' + ' '.join(m.name for m in players))


WALL = (LEFT, RIGHT, UP, DOWN)               # per player: into the wall of its deathmatch corner (no step)


def seats(m):
    """the players seated on m in this match: (player index, local index)"""
    t, slot = bytes.fromhex(m.get('table')), int(m.get('slot'))
    return [(i, b & 3) for i, b in enumerate(t[:int(m.get('total'))]) if b != 0xFF and b >> 2 == slot]


def end_match(players, secs=120, idle=None, winner=None, result='WINS THE MATCH', tick=None, walk=None):
    """a deathmatch to its end: every player but the winner drops bombs where it stands (its fire also leaves
    the round's box), the winner (the last seated, or the given player) pushes into its corner's wall now and
    then (walk: the winner's keys from walk(n) instead); or the winner is the idle machine's player, and it presses
    nothing (AWAY). In co-op everybody drops bombs, to the game over. Until every machine is back in the lobby."""
    t, n = time.monotonic(), 0
    wait(lambda: all(m.get('total') for m in players), 5, 'the seats')
    if winner is None: winner = seats(idle)[0][0] if idle else int(players[0].get('total')) - 1
    while time.monotonic() - t < secs:
        if all(m.title() for m in players):
            for m in players: m.keys(0); m.cmd('keysb 0')
            h = players[0]                                   # (an AWAY machine's own row 5 says AWAY instead)
            wait(lambda: h.has(result) or h.has('VOID') or h.has('DIFFER'), 10, f'{h.name}: the result')
            assert not (h.has('VOID') or h.has('DIFFER')), 'the match ended without a result: ' + h.rows[5].strip()
            return
        n += 1
        if tick: tick()
        for m in players:
            if m.title() or m is idle: continue
            k = [0, 0]
            for i, local in seats(m):
                if local < 2: k[local] = (walk(n) if walk else WALL[i] if n % 40 < 2 else 0) \
                                         if i == winner and m.get('mode') == '1' else (SPACE if n % 6 < 2 else 0)
            m.cmd(f'mkeys {k[0]:x}'); m.cmd(f'mkeysb {k[1]:x}')   # (a match's keys only: netsim drops them in the lobby)
        time.sleep(0.05)
    raise AssertionError('the match did not end')


def compare(ms, label):
    """the state hashes of every frame two machines both reported in a match"""
    total, bad = 0, 0
    for i, a in enumerate(ms):
        for b in ms[i + 1:]:
            for k in set(a.hashes) & set(b.hashes):
                total += 1
                if a.hashes[k] != b.hashes[k]: bad += 1
    print(f'  {label}: {total} frames compared, {bad} mismatches', flush=True)
    assert total and not bad, 'hash mismatch' if bad else 'no frames compared'


def clear(*ms):
    for m in ms: m.hashes.clear()


def relay_log(port):
    try: return open(os.path.join(ROOT, 'build', f'lobby_relay_{port}.log')).read()
    except OSError: return ''


def logged(port, pattern, secs=5, what=None):
    """the relay's log has a line matching pattern (a regular expression) within secs; the line. Only with the
    relay of this tree (DIAG): an older one logs no diagnostics"""
    if not DIAG: return ''
    found = []
    def look():
        found[:] = [l for l in relay_log(port).splitlines() if re.search(pattern, l)]
        return found
    wait(look, secs, what or f'the relay logged /{pattern}/')
    return found[0]


# ---------------- the scenarios ----------------

def basic(port):
    """random code, join by code, 3 matches in a row with the scores, the delay from the relay"""
    a, b = Machine('A', port), Machine('B', port)
    try:
        code = host(a)
        assert a.has(f'ROOM {code}') and a.has('DEATHMATCH'), a.text()
        join(b, code)
        wait(lambda: a.has('SPACE START') and a.has('2 PC'), 5, 'A sees B')
        for k in range(3):
            clear(a, b)
            start(a, (a, b))
            print(f'  match {k + 1}: seats {a.get("table")} {b.get("table")}, delay {a.get("delay")} {b.get("delay")}, slots {a.get("slot")} {b.get("slot")}', flush=True)
            assert a.get('table') == b.get('table') == '0004ffff', (a.get('table'), b.get('table'))
            end_match((a, b))
            compare((a, b), f'match {k + 1}')
            wait(lambda: a.has('PLAYER 2 WINS THE MATCH') and b.has('PLAYER 2 WINS THE MATCH'), 10, 'the result line')
            l = logged(port, rf'room {code}: MATCH {k + 1} PLAYER 2 WINS THE MATCH after [\d.]+ s delay \d+ \(lobby \d+\) '
                             rf'\| slot 0 pc-dos .* end highest \d+ \| slot 1 pc-dos .* end highest \d+$', 5,
                       f'the relay\'s summary of match {k + 1}: both machines ended it')
            if k == 0 and l: print('  ' + l[:200] + ' ...', flush=True)
            wait(lambda: any(r.startswith('2 PC') and r.endswith(f' {k + 1}') for r in a.rows), 5, 'B scored ' + str(k + 1))
        print('  ' + a.rows[1] + ' | ' + a.rows[2], flush=True)
    finally:
        for m in (a, b): m.close()


def names(port):
    """names: A types ANNA, B types BOB and steps to a 9, C has none; the lobby rows show the names next to
    the machine (C: the machine alone), the result names the winner; the name stays for the next room"""
    a, b, c = Machine('A', port), Machine('B', port), Machine('C', port)
    try:
        assert set_name(a, 'ANNA') == 'ANNA'
        assert set_name(b, 'BOB', downs=1, net=2) == 'BOB9', b.rows[3]
        code = host(a)
        join(b, code); join(c, code)
        wait(lambda: a.has('1 ANNA     PC') and a.has('2 BOB9     PC') and any(r.startswith('3 PC ') for r in a.rows),
             5, 'A: the names in the rows')
        assert c.rows[1:4] == a.rows[1:4], (a.rows, c.rows)
        print('  ' + ' | '.join(a.rows[1:4]), flush=True)
        for winner in (a, c):                             # a winner with a name, then one without
            clear(a, b, c)
            start(a, (a, b, c))
            w = seats(winner)[0][0]
            want = ('ANNA' if winner is a else f'PLAYER {w + 1}') + ' WINS THE MATCH'
            end_match((a, b, c), winner=w, result=want)
            wait(lambda: all(m.has(want) for m in (a, b, c)), 10, f'every machine: {want}')
            compare((a, b, c), 'the match')
            print(f'  {a.rows[5].strip()}', flush=True)
        a.brk(1); time.sleep(0.3); a.brk(0)                # A leaves; its name is kept for the next room
        wait(a.menu, 10, 'A: back on the title')
        host(a)
        wait(lambda: a.has('1 ANNA     PC'), 5, 'A: the name again in a new room')
    finally:
        for m in (a, b, c): m.close()


def chosen(port):
    """a chosen code: the host types ANNA, the joiner types ANNA; a second host choosing ANNA keeps its random code"""
    a, b, c = Machine('A', port), Machine('B', port), Machine('C', port)
    code = host(a, code='ANNA')
    assert code != 'ANNA' and a.has('ROOM ANNA'), (code, a.text())
    join(b, 'ANNA')
    real = host(c, code='ANNA')
    wait(lambda: c.has(f'ANNA TAKEN - ROOM {real}'), 5, 'C: ANNA TAKEN')
    start(a, (a, b))
    end_match((a, b))
    compare((a, b), 'the match')


def listed(port):
    """the list room: B joins A's room from the list (the second room listed); a hidden room is not listed;
    a pick that filled up meanwhile gives ROOM NOT FOUND OR FULL and the list again"""
    a, c = Machine('A', port), Machine('C', port)
    host(a); code_c = host(c, mode=0)
    b = Machine('B', port)
    join(b, None, expect='OPEN ROOMS')
    # (the permanent rooms PLAY and CZSK first, empty: two lines each)
    wait(lambda: sum(1 for r in b.rows[1:7] if r.strip()) == 6 and b.rows[5].strip(), 10, 'B: PLAY, CZSK, then two rooms')
    print('  ' + ' | '.join(r.strip() for r in b.rows[0:7]), flush=True)
    assert b.hl[1] and b.hl[2] and b.rows[1] == 'PLAY  EMPTY' and b.rows[2] == '  JOIN TO HOST' and b.rows[3] == 'CZSK  EMPTY', b.text()
    assert 'DM' in b.rows[5] and b.rows[5].endswith('1P  WAIT') and b.rows[6] == '  PC', b.text()
    for _ in range(3): b.tap(DOWN)
    wait(lambda: 'PAGE 2 OF 2' in b.rows[0] and b.hl[1] and b.hl[2] and 'CO' in b.rows[1], 5, 'B: the highlight on the second room (page 2)')
    c.tap(DOWN)                                             # C hides its room: DOWN to LISTED (alone: past
    wait(lambda: c.hl[6] and not c.hl[0], 5, 'C: the cursor on LISTED')   # MODE no machine), LEFT: LISTED NO
    c.tap(LEFT)
    wait(lambda: c.has('LISTED NO'), 5, 'C: LISTED NO')
    b.tap(SPACE)                                            # B picks C's room (the list it saw)
    wait(lambda: b.has('MACHINE 1 STARTS') and b.has('CO-OP'), 10, 'B in C\'s room')
    assert b.get('code') == code_c, (b.get('code'), code_c)
    d = Machine('D', port)
    join(d, None, expect='OPEN ROOMS')                      # only A's room: C's is hidden
    wait(lambda: d.has('DM  1P') and not d.has('CO  '), 10, 'D: only A\'s room listed')
    e = Machine('E', port)
    join(e, None, expect='OPEN ROOMS')
    f, g = Machine('F', port), Machine('G', port)
    wait(lambda: e.has('DM  1P'), 10, 'E: A\'s room listed')
    for _ in range(2): e.tap(DOWN)                          # past PLAY and CZSK
    wait(lambda: e.hl[5] and e.hl[6], 5, 'E: the highlight on A\'s room (two lines)')
    f, g, h = Machine('F', port), Machine('G', port), Machine('H', port)
    for m in (f, g, h): join(m, a.get('code'))              # A's room full now; E's view is older (RELAY_LIST_S)
    t = int(e.get('tones'))
    e.tap(SPACE)
    wait(lambda: e.has('ROOM NOT FOUND OR FULL'), 10, 'E: ROOM NOT FOUND OR FULL')
    wait(lambda: e.has('OPEN ROOMS'), 10, 'E: the list again')
    time.sleep(0.6)
    assert int(e.get('tones')) == t, 'E: a tone for the pick that failed'


def pages(port):
    """the list room's pages: PLAY and CZSK (empty), then 4 rooms (the last host named), 3 to a page, two lines
    each; DOWN and UP move by room across pages, LEFT and RIGHT turn them, SPACE joins the highlighted room"""
    hs = [Machine(f'H{i}', port) for i in range(4)]
    try:
        set_name(hs[3], 'ANNA')
        codes = [host(h) for h in hs]
        v = Machine('V', port)
        join(v, None, expect='OPEN ROOMS')
        page1 = lambda: ([v.rows[i][:4] for i in (1, 3, 5)] == ['PLAY', 'CZSK', codes[0]]
                         and v.rows[2] == '  JOIN TO HOST' and v.rows[6] == '  PC' and 'PAGE 1 OF 2' in v.rows[0])
        page2 = lambda: ([v.rows[i][:4] for i in (1, 3, 5)] == codes[1:4] and v.rows[6] == '  ANNA PC'
                         and 'PAGE 2 OF 2' in v.rows[0])
        wait(lambda: page1() and v.hl[1] and v.hl[2] and not v.hl[3], 10, 'V: page 1 of 2, PLAY highlighted')
        print('  ' + ' | '.join(r.strip() for r in v.rows), flush=True)
        for _ in range(5): v.tap(DOWN)
        wait(lambda: page2() and v.hl[5] and v.hl[6] and not v.hl[1] and not v.hl[3], 5, 'V: the named host\'s room on page 2 by DOWN')
        print('  ' + ' | '.join(r.strip() for r in v.rows), flush=True)
        v.tap(UP); v.tap(UP); v.tap(UP)
        wait(lambda: page1() and v.hl[5] and v.hl[6] and not v.hl[1] and not v.hl[3], 5, 'V: UP back across the page')
        v.tap(RIGHT)
        wait(lambda: page2() and v.hl[1] and v.hl[2] and not v.hl[5], 5, 'V: RIGHT to page 2')
        v.tap(DOWN); v.tap(DOWN)
        wait(lambda: page2() and v.hl[5] and v.hl[6] and not v.hl[1], 5, 'V: on the named host\'s room')
        v.tap(SPACE)
        wait(lambda: v.has('MACHINE 1 STARTS') and v.get('code') == codes[3], 10, 'V joined the room on page 2')
        wait(lambda: hs[3].has('2 PC'), 5, 'its host sees V')
    finally:
        for m in hs: m.close()


def sitout(port):
    """B sits out with BREAK in the countdown, holding it past the countdown's end: it stays in the room"""
    a, b, c = Machine('A', port), Machine('B', port), Machine('C', port)
    code = host(a); join(b, code); join(c, code)
    a.tap(SPACE)
    wait(lambda: b.has('PRESS BREAK TO SIT OUT'), 10, 'B: the countdown')
    b.brk(True)
    wait(lambda: b.has('YOU SIT OUT THIS MATCH'), 5, 'B: sitting out')
    wait(lambda: not a.title() and not c.title(), 10, 'A and C in the match')
    time.sleep(1.0)
    assert b.title() and b.has('YOU SIT OUT THIS MATCH'), b.text()
    b.brk(False)
    assert a.get('table')[:4] == '0004' and a.get('total') == '2', a.st
    end_match((a, c))
    compare((a, c), 'A and C')
    assert b.title() and b.has('3 PC'), b.text()
    clear(a, b, c)
    start(a, (a, b, c))                                     # B plays the next one
    end_match((a, b, c))
    compare((a, b, c), 'A, B and C')


def aftermatch(port):
    """start-on-release right after a match: a quick SPACE as soon as the lobby is back starts the next one,
    also after a match B sat out (A plays it alone with 2 players)"""
    a, b = Machine('A', port), Machine('B', port)
    code = host(a, local=2); join(b, code)
    for k in range(4):
        wait(lambda: a.has('SPACE START'), 10, 'A: SPACE START')
        if k == 1:                                          # B sits this one out
            a.tap(SPACE)
            wait(lambda: b.has('PRESS BREAK TO SIT OUT'), 10, 'B: the countdown')
            b.brk(True)
            wait(lambda: b.has('YOU SIT OUT THIS MATCH'), 5, 'B: sitting out')
            wait(lambda: not a.title(), 10, 'A in the match alone')
            b.brk(False)
            end_match((a,))
        else:
            clear(a, b)
            a.tap(SPACE, 0.08)                              # a quick tap: a few frames down
            wait(lambda: not a.title() and not b.title(), 15, f'match {k + 1} started by a quick SPACE')
            end_match((a, b))
            compare((a, b), f'match {k + 1}')


def cancel(port):
    """the host's BREAK in the countdown cancels; held on, it does not leave the room"""
    a, b = Machine('A', port), Machine('B', port)
    code = host(a); join(b, code)
    a.tap(SPACE)
    wait(lambda: a.has('BREAK CANCELS'), 10, 'A: the countdown')
    a.brk(True)
    wait(lambda: a.has('START CANCELLED'), 5, 'A: cancelled')
    time.sleep(1.5)
    assert a.has('SPACE START') and a.title() and b.has('START CANCELLED'), a.text()
    a.brk(False); time.sleep(0.3)
    start(a, (a, b))
    end_match((a, b))
    compare((a, b), 'the match after the cancel')


def away(port):
    """B presses nothing through a match: AWAY, out of the next match, back with a key"""
    a, b, c = Machine('A', port), Machine('B', port), Machine('C', port)
    code = host(a); join(b, code); join(c, code)
    start(a, (a, b, c))
    end_match((a, b, c), idle=b)
    wait(lambda: b.has('AWAY - PRESS ANY KEY') and a.has('AWAY'), 10, 'B: AWAY')
    start(a, (a, c))
    time.sleep(0.5)
    assert b.title() and a.get('total') == '2', (b.st, a.st)
    end_match((a, c))
    b.tap(LEFT)
    wait(lambda: not b.has('AWAY'), 5, 'B: AWAY gone')
    start(a, (a, b, c))
    end_match((a, b, c))
    compare((a, b, c), 'the three again')


def forfeit(port):
    """BREAK in a match (held for a second): the machine goes back to the lobby and stays in the room"""
    a, b = Machine('A', port), Machine('B', port)
    code = host(a); join(b, code)
    start(a, (a, b))
    time.sleep(1.0)
    b.brk(True); time.sleep(1.0)
    wait(lambda: b.title() and b.has('MATCH RUNNING - YOU PLAY NEXT'), 10, 'B: in the lobby while A plays on')
    b.brk(False)
    logged(port, rf'room {code}: BYE match 1 slot {b.get("slot")} pc-dos .* forfeit \(7\) at frame [1-9]\d* err \d+$', 5,
           'the relay: B\'s forfeit, its BYE')
    assert not a.title(), 'A plays on'
    a.brk(True); time.sleep(0.5); a.brk(False)              # A forfeits too: nobody left
    wait(lambda: a.title() and a.has('NOBODY LEFT - MATCH VOID'), 10, 'A: back, the match void')
    logged(port, rf'room {code}: MATCH 1 NOBODY LEFT - MATCH VOID .*gone forfeit from frame \d+ highest \d+, bye forfeit \(7\)'
                 rf'.*gone forfeit from frame \d+ highest \d+, bye forfeit \(7\)', 5, 'the relay\'s summary: both forfeits with their BYE')
    clear(a, b)
    start(a, (a, b))
    end_match((a, b))
    compare((a, b), 'the next match')


def breakhold(port):
    """a BREAK held from the countdown into the match does not forfeit; a fresh one does"""
    a, b = Machine('A', port), Machine('B', port)
    code = host(a); join(b, code)
    wait(lambda: a.has('SPACE START'), 10, 'A: SPACE START')
    a.tap(SPACE)
    wait(lambda: b.has('PRESS BREAK TO SIT OUT'), 10, 'B: the countdown')
    b.brk(True)
    wait(lambda: b.has('YOU SIT OUT THIS MATCH'), 5, 'B: sitting out')
    b.brk(False); time.sleep(0.2); b.brk(True)              # in again, and BREAK held on into the match
    wait(lambda: b.has('PRESS BREAK TO SIT OUT'), 5, 'B: playing after all')
    wait(lambda: not a.title() and not b.title(), 10, 'both in the match')
    time.sleep(1.5)
    assert not b.title() and b.get('abort') == '0', ('B left the match with the held BREAK', b.st)
    b.brk(False); time.sleep(0.3); b.brk(True); time.sleep(0.5); b.brk(False)
    wait(lambda: b.title() and b.has('MATCH RUNNING - YOU PLAY NEXT'), 10, 'B: a fresh BREAK forfeits')
    a.brk(True); time.sleep(0.5); a.brk(False)
    wait(lambda: a.title() and a.has('NOBODY LEFT - MATCH VOID'), 10, 'A: back, the match void')


def hostforfeit(port):
    """the host plays alone (B sits out), gives the match up with BREAK held into the lobby; SPACE while
    BREAK is still down starts nothing, a SPACE after it starts the next match with both"""
    a, b = Machine('A', port), Machine('B', port)
    code = host(a, local=2); join(b, code)
    wait(lambda: a.has('SPACE START'), 10, 'A: SPACE START')
    a.tap(SPACE)
    wait(lambda: b.has('PRESS BREAK TO SIT OUT'), 10, 'B: the countdown')
    b.brk(True)
    wait(lambda: b.has('YOU SIT OUT THIS MATCH'), 5, 'B: sitting out')
    wait(lambda: not a.title(), 10, 'A in its match')
    b.brk(False)
    time.sleep(1.0)
    a.brk(True)                                             # held on into the lobby
    wait(lambda: a.title() and a.has('NOBODY LEFT - MATCH VOID'), 10, 'A: back, the match void')
    a.tap(SPACE)                                            # BREAK still down: not a press
    time.sleep(1.0)
    assert a.title() and not a.has('MATCH STARTS'), 'SPACE with BREAK down started: ' + a.text()
    a.brk(False); time.sleep(0.2)
    clear(a, b)
    start(a, (a, b))
    end_match((a, b))
    compare((a, b), 'the next match')


def forfeithash(port, ra=False):
    """BREAK in the frame before a hashed one (frame_no 16k - 1 at its start), both players' keys down, at a
    delay of 4 (the relay takes a hash of a frame the machine has sent its keys for: at a delay of 1 the hash
    was dropped): the forfeiting machine simulates that frame without its vector (net_abort: no keys) and must
    not send its hash, which differs from the others' (both keys missing); before, the match was void as a
    desync. ra: B runs ahead; its BREAK comes at its first look with 47 agreed frames or more (frame_no counts
    agreed frames only, but a catch-up takes several without a look: 47 or a frame or two later), and the check
    is that a run-ahead machine simulates nothing after it gives up (it never did: this passed before too)"""
    if ra: build_ra()
    r = Relay(port + 70, RELAY_COUNTDOWN_S=2, RELAY_DELAY=4)
    try:
        a, b = Machine('A', port + 70), Machine('B', port + 70, binary=NETSIM_RA if ra else NETSIM)
        code = host(a); join(b, code)
        b.cmd('brkat 47')                                   # its frame 47 unagreed: its hash of 48 would differ
        start(a, (a, b))
        a.cmd(f'mkeys {WALL[0]:x}'); b.cmd(f'mkeys {WALL[1]:x}')   # (into the corner's wall: keys down, nobody moves)
        wait(lambda: b.title() and b.has('MATCH RUNNING - YOU PLAY NEXT'), 15, 'B: forfeited, in the lobby while A plays on')
        assert len(b.brk_at) == 1 and (47 <= b.brk_at[0] <= 50 if ra else b.brk_at[0] == 47), f'B: BREAK at {b.brk_at}'
        b.brk(False)
        time.sleep(2.0)
        log = open(os.path.join(ROOT, 'build', f'lobby_relay_{port + 70}.log')).read()
        gone = [l for l in log.splitlines() if 'slot 1 gone' in l]
        print(f'  B forfeited in frame {b.brk_at[0]} ({gone[0].split(": ", 1)[1] if gone else "not gone"}); A at frame {a.get("frame")}', flush=True)
        assert gone and int(gone[0].split()[-1]) > b.brk_at[0] + 1, f'B had not sent its keys past frame {b.brk_at[0] + 1}: the hash would be dropped anyway'
        assert 'DESYNC' not in log and not a.has('DESYNC'), 'the forfeit voided the match as a desync'
        assert not a.title() and a.get('abort') == '0', ('A plays on', a.st)
        a.brk(True); time.sleep(0.5); a.brk(False)
        wait(lambda: a.title() and a.has('NOBODY LEFT - MATCH VOID'), 10, 'A: back, the match void')
        compare((a, b), 'up to the forfeit')
    finally:
        r.close()


def forfeithash_ra(port): forfeithash(port, ra=True)


def caps(port):
    """the Spectrum's BREAK (CAPS SHIFT + SPACE) cancels, CAPS SHIFT let go before SPACE: no new countdown"""
    a, b = Machine('A', port), Machine('B', port)
    code = host(a); join(b, code)
    wait(lambda: a.has('SPACE START'), 10, 'A: SPACE START')
    a.tap(SPACE)
    wait(lambda: a.has('BREAK CANCELS'), 10, 'A: the countdown')
    a.keys(SPACE); a.brk(True)
    wait(lambda: a.has('START CANCELLED'), 5, 'A: cancelled')
    time.sleep(0.5)
    a.brk(False); time.sleep(0.3); a.keys(0)               # CAPS SHIFT first, then SPACE
    time.sleep(1.5)
    assert a.title() and not a.has('BREAK CANCELS') and a.has('SPACE START'), 'the countdown started again: ' + a.text()


def drift(port):
    """a joystick drifting as fire is pressed (the host's lobby is a menu: SPACE starts on press): fire with
    DOWN in one read starts, and DOWN a frame before fire moves the cursor, then fire still starts"""
    a, b = Machine('A', port), Machine('B', port)
    code = host(a); join(b, code)
    wait(lambda: a.has('SPACE START'), 10, 'A: SPACE START')
    a.cmd('keys 12'); time.sleep(0.3); a.keys(0)            # fire and DOWN at once
    wait(lambda: a.has('BREAK CANCELS'), 5, 'A: fire with DOWN starts the countdown')
    a.brk(True); time.sleep(0.3); a.brk(False)
    wait(lambda: a.has('START CANCELLED') and a.hl[0], 5, 'A: cancelled, the cursor still on MODE')
    a.cmd('keys 2'); a.cmd('keys 12'); time.sleep(0.3); a.keys(0)   # (netsim: one key change a frame) DOWN, then fire
    wait(lambda: a.has('BREAK CANCELS') or not a.title(), 5, 'A: DOWN a frame before fire still starts')
    wait(lambda: not a.title() and not b.title(), 10, 'the match started')
    end_match((a, b)); compare((a, b), 'the drifted start')
    wait(lambda: a.has('SPACE START') and a.hl[0] and not a.hl[2], 10, 'A: after the match the cursor is on MODE')


def spacecaps(port):
    """the Spectrum's BREAK with SPACE a frame before CAPS SHIFT: SPACE starts on press, so this starts the
    countdown. The BREAK then leaves the room (FLAGS not there yet), cancels (FLAGS there), or, pressed in the
    very frame FLAGS comes, is ignored until let go (a FLAGS change wants BREAK released first): the countdown
    runs, and a second BREAK cancels it. Either way no match unless nobody presses again"""
    a, b = Machine('A', port), Machine('B', port)
    code = host(a); join(b, code)
    wait(lambda: a.has('SPACE START'), 10, 'A: SPACE START')
    a.cmd('keys 10'); a.cmd('brk 1')                        # SPACE, then CAPS SHIFT the next frame
    time.sleep(0.6)
    a.brk(False); time.sleep(0.3); a.keys(0)
    wait(lambda: a.menu() or a.has('START CANCELLED') or a.has('BREAK CANCELS'), 10, 'A: left, cancelled or counting down')
    how = ('A left the room (the countdown\'s FLAGS not there yet)' if a.menu() else
           'the BREAK cancelled the countdown' if a.has('START CANCELLED') else
           'the BREAK came with FLAGS and was ignored: the countdown runs')
    print('  SPACE a frame before CAPS SHIFT: ' + how, flush=True)
    if a.has('BREAK CANCELS'):
        time.sleep(0.2); a.brk(True); time.sleep(0.3); a.brk(False)
        wait(lambda: a.has('START CANCELLED'), 5, 'A: a second BREAK cancels')
    time.sleep(2.5)
    assert b.title() and not b.has('MATCH STARTS') and (a.menu() or a.has('SPACE START')), 'a match or a countdown: ' + b.text()


def spaceafter(port):
    """SPACE pressed the frame after BREAK is let go (the host's cancel) is a press: the countdown again"""
    a, b = Machine('A', port), Machine('B', port)
    code = host(a); join(b, code)
    wait(lambda: a.has('SPACE START'), 10, 'A: SPACE START')
    a.tap(SPACE)
    wait(lambda: a.has('BREAK CANCELS'), 10, 'A: the countdown')
    a.brk(True)
    wait(lambda: a.has('START CANCELLED'), 5, 'A: cancelled')
    time.sleep(0.5)
    a.cmd('brk 0'); a.cmd('keys 10')                        # (netsim: one key change a frame) SPACE the next frame
    time.sleep(0.3); a.keys(0)
    wait(lambda: a.has('BREAK CANCELS') or not a.title(), 10, 'A: the countdown again')


def localbar(port):
    """the host's cursor bar moves on its own screen with the key, before the relay's lines say so (MENU, lobby version
    2; core/bomber.c lb_pred): A reaches the relay over a link 0.25 s long each way (tools/ci/delay_proxy.py). DOWN
    and UP move the bar within a few frames, the relay's highlight follows half a second later and agrees; past the
    last row it stays; a key in a countdown, which the relay does not take, leaves the bar where the relay has it;
    DOWN then UP, and DOWN, DOWN, UP, before any answer end where the relay will, and stay there through the late
    answers; out of the room, no bar of ours is left in the code entry.
    With a relay of lobby version 1 (RELAY_LOBBY_VERSION) the bar moves only with the relay's lines"""
    def run(k, version):
        p = port + 10 + 10 * k                  # (in the task's own hundred: tools/ci/par.py)
        r = Relay(p, RELAY_COUNTDOWN_S=5, RELAY_LOBBY_VERSION=version)
        px = subprocess.Popen([PY, os.path.join(HERE, 'ci', 'delay_proxy.py'), str(p + 2), str(p), '250'])
        try:
            wait(lambda: socket.socket().connect_ex(('127.0.0.1', p + 2)) == 0, 5, 'the delay proxy')
            a, b = Machine('A', p + 2), Machine('B', p)
            code = host(a); join(b, code)
            wait(lambda: a.has('SPACE START') and a.has('2 PC') and a.hl[0], 15, 'A: its lobby, the cursor on MODE')
            bar = lambda: int(a.get('bar'), 16)
            wait(lambda: bar() == 1, 5, 'A: the bar on row 0')
            out = []
            for key, want in ((DOWN, 0x04), (DOWN, 0x40), (UP, 0x04), (UP, 0x01)):   # MODE, B's row, LISTED and back
                t = time.time(); a.tap(key, 0.1)
                wait(lambda: bar() == want, 3, f'A: the bar at {want:02x} (it is at {bar():02x})')
                t_bar = time.time() - t
                wait(lambda: sum(h << i for i, h in enumerate(a.hl)) == want, 5, f'the relay\'s highlight at {want:02x}')
                out.append((t_bar, time.time() - t))
                time.sleep(0.3)
                assert bar() == want, f'the bar left {want:02x} again: {bar():02x}'
            print(f'  lobby version {version}: key -> the bar on the screen ' + ', '.join(f'{x * 1000:.0f}' for x, _ in out) +
                  ' ms; -> the relay\'s highlight ' + ', '.join(f'{y * 1000:.0f}' for _, y in out) + ' ms', flush=True)
            if version == 2:
                assert all(y - x > 0.25 for x, y in out), 'the bar waited for the relay (or the link had no delay)'   # (0.2 s
                                                            # of the first is the tap itself)
                a.tap(UP, 0.1)                              # past the top: it stays, at once and after the answer's time
                for _ in range(24):
                    assert bar() == 1, f'past the top the bar is at {bar():02x}'
                    time.sleep(0.05)
                a.tap(SPACE, 0.1)                           # the countdown; DOWN in it is not the relay's to take
                time.sleep(0.15); a.tap(DOWN, 0.1)
                wait(lambda: a.has('BREAK CANCELS'), 5, 'A: the countdown')
                time.sleep(1.6)
                assert bar() == 1 and a.hl[0], (f'after a key in the countdown the bar is at {bar():02x}, the relay\'s highlight '
                                                f'{a.hl}, in a match {not a.title()}, rows {a.rows}')
                a.brk(1); time.sleep(0.15); a.brk(0)        # cancelled: the menu again
                wait(lambda: a.has('SPACE START') and bar() == 1, 6, 'A: its menu again, the bar on row 0')
                time.sleep(2.0)                             # (MENU comes after the lines, a window's wait later on this link:
                                                            # until it is there the bar is the relay's to move)
                a.tap(DOWN, 0.06); time.sleep(0.08); a.tap(UP, 0.06)   # DOWN and UP before either answer: the bar
                seen = set()                                # goes to B's row and back, and stays there while the
                t = time.time()                             # relay's highlight goes there and back after it
                trace = []
                while time.time() - t < 1.6:
                    cur = (bar(), sum(h << i for i, h in enumerate(a.hl)))
                    if not trace or trace[-1][1:] != cur: trace.append((round(time.time() - t, 2),) + cur)
                    seen.add(bar()); time.sleep(0.03)
                assert seen == {1}, f'DOWN then UP: the bar followed the relay\'s late answers: {trace}'
                time.sleep(0.5)
                a.tap(DOWN, 0.06); a.tap(DOWN, 0.06); a.tap(UP, 0.06)   # DOWN, DOWN, UP: B's row, LISTED, B's row, and
                t, trace = time.time(), []                  # there it stays while the relay's three answers come
                while time.time() - t < 1.8:
                    cur = (bar(), sum(h << i for i, h in enumerate(a.hl)))
                    if not trace or trace[-1][1:] != cur: trace.append((round(time.time() - t, 2),) + cur)
                    time.sleep(0.03)
                assert all(x[1] == 0x04 for x in trace) and trace[-1][2] == 0x04, f'DOWN, DOWN, UP: the bar left B\'s row: {trace}'
                a.tap(DOWN, 0.06); time.sleep(0.05)         # a move, then BREAK: out of the room with the bar still ours
                a.brk(1); time.sleep(0.15); a.brk(0)
                wait(a.menu, 5, 'A: on the title')
                a.tap(SPACE, 0.1)
                wait(lambda: a.has('CHOOSE A ROOM CODE'), 5, 'A: the code entry')
                for _ in range(10):
                    assert bar() == 0, f'a bar in the code entry: {bar():02x}'
                    time.sleep(0.05)
            else:
                assert min(x for x, _ in out) > 0.4, 'a relay of version 1 and the bar moved without it'
        finally:
            px.kill(); r.close()
            for m in list(LIVE):
                if m.name in ('A', 'B'): m.close()
    run(0, 2); run(1, 1)


def listbar(port):
    """the list's bar moved by the machine (MENU: entries of two rows), the viewer on a link 0.25 s long each way: DOWN
    moves it to the next room at once; DOWN and then RIGHT, which turns the page, leave no bar of the machine's on the
    new page's lines (they come well before MENU): the bar is the relay's highlight from that press on, and SPACE joins
    the room under it"""
    p = port + 30
    r = Relay(p)
    px = subprocess.Popen([PY, os.path.join(HERE, 'ci', 'delay_proxy.py'), str(p + 2), str(p), '250'])
    hs = []
    try:
        wait(lambda: socket.socket().connect_ex(('127.0.0.1', p + 2)) == 0, 5, 'the delay proxy')
        hs = [Machine(f'H{i}', p) for i in range(4)]
        codes = [host(h) for h in hs]                       # PLAY, CZSK and the first on page 1, three on page 2
        v = Machine('V', p + 2)
        join(v, None, expect='OPEN ROOMS')
        bar, hl = lambda: int(v.get('bar'), 16), lambda: sum(h << i for i, h in enumerate(v.hl))
        wait(lambda: 'PAGE 1 OF 2' in v.rows[0] and v.rows[5][:4] == codes[0] and hl() == 0x06 and bar() == 0x06, 15,
             'V: page 1 of 2, its first room highlighted')
        time.sleep(2.0)                                     # (MENU: after the lines)
        t = time.time(); v.tap(DOWN, 0.06)
        wait(lambda: bar() == 0x18, 0.3, f'V: the bar on the second room at once ({bar():02x})')
        assert hl() == 0x06, 'the relay answered at once: no link delay, nothing shown'
        wait(lambda: hl() == 0x18, 3, 'the relay\'s highlight on the second room')
        time.sleep(1.0)
        v.tap(DOWN, 0.06); v.tap(RIGHT, 0.06)               # the third room, then the next page: its first room
        t, off, worst = time.time(), 0, 0
        while time.time() - t < 2.5:
            off = off + 1 if bar() != hl() else 0           # (two looks in a row: the S and L lines are not one read)
            worst = max(worst, off); time.sleep(0.04)
        assert worst < 2, 'after RIGHT the bar was not the relay\'s highlight'
        assert 'PAGE 2 OF 2' in v.rows[0] and hl() == 0x06 and bar() == 0x06 and v.rows[1][:4] == codes[1], \
            f'page 2, its first room: {v.rows}, highlight {hl():02x}, bar {bar():02x}'
        v.tap(SPACE)
        wait(lambda: v.has('MACHINE 1 STARTS') and v.get('code') == codes[1], 10, 'V joined the room that was under the bar')
    finally:
        px.kill(); r.close()
        for m in hs: m.close()


def linetap(port):
    """a tap that comes and goes while the lobby takes a line of the relay's (netsim's ltap; on a Z80 a line is 10 to 20
    ms, a room's rows a burst of them): held for the lobby's next read (netdev_soft.c line, input_hold), the host's
    DOWN moves its cursor bar. (A lobby that showed its picture between taking the lines and reading the keys lost
    it: present_frame drops what is held)"""
    a, b = Machine('A', port), Machine('B', port)
    code = host(a); join(b, code)
    wait(lambda: a.has('SPACE START') and a.has('2 PC'), 10, 'A: SPACE START')
    time.sleep(1)
    moved = 0
    for i in range(6):
        hl0, n0 = list(a.hl), len(a.log)
        a.cmd(f'ltap {DOWN:x}' if i % 2 == 0 else f'ltap {UP:x}')
        t = time.time()
        while time.time() - t < 4 and not any('T linetap' in x for x in a.log[n0:]):
            if time.time() - t > 0.5: b.tap(DOWN, 0.1)      # (a key of B's: lines for A from the relay)
            time.sleep(0.05)
        assert any('T linetap' in x for x in a.log[n0:]), 'no line of the relay\'s came for the tap'
        time.sleep(0.8)
        moved += hl0 != list(a.hl)
    print(f'  {moved} of 6 taps within a line moved the bar', flush=True)
    assert moved == 6, f'{6 - moved} of 6 taps within a relay\'s line lost'


def shorttap(port):
    """taps shorter than a frame (netsim's tap: down and up within one frame's wait, never down when the game
    reads its keys), as a lobby loop slower than a tap sees a real one: SPACE confirms the code, UP in the code
    entry steps no letter (a held UP is the Spectrum's Q), and SPACE right after a match starts the next one"""
    a, b = Machine('A', port), Machine('B', port)
    code = host(a)
    wait(b.menu, 10, 'B: on the title')
    b.setv('menu_net', 2); time.sleep(0.2)
    b.tap(SPACE)
    wait(lambda: b.has('TYPE THE ROOM CODE'), 5, 'B: the code entry')
    b.cmd('tap 1'); time.sleep(0.3)                         # a short UP: no letter in the code entry
    assert b.get('code') == '----', 'a short UP stepped a letter: ' + b.get('code')
    b.cmd(f'type {code}')
    wait(lambda: b.has('SPACE JOIN'), 5, 'B: the code typed')
    b.cmd('tap 10')
    wait(lambda: b.has('MACHINE 1 STARTS'), 10, 'B joined with a short SPACE')
    for k in range(2):
        clear(a, b)
        wait(lambda: a.has('SPACE START') and a.has('2 PC'), 10, 'A: SPACE START')
        if k: a.cmd('tap 10')                               # right after the match: a short SPACE
        else: a.tap(SPACE)
        wait(lambda: not a.title() and not b.title(), 10, f'match {k + 1} started' + (' with a short SPACE' if k else ''))
        end_match((a, b))
        compare((a, b), f'match {k + 1}')


def heldspace(port):
    """SPACE held into the lobby is no press; let go and pressed again within one frame's wait (never up when
    the game reads its keys) it is one: the match starts"""
    a, b = Machine('A', port), Machine('B', port)
    wait(a.menu, 10, 'A: on the title')
    a.setv('menu_net', 1); time.sleep(0.2)
    a.tap(SPACE)
    wait(lambda: a.has('CHOOSE A ROOM CODE'), 5, 'A: the code entry')
    a.keys(SPACE)                                           # SPACE confirms the code, and stays down
    wait(lambda: a.has('LEFT RIGHT MODE') or a.has('SPACE START'), 10, 'A: the lobby as the host')
    join(b, a.get('code'))
    wait(lambda: a.has('SPACE START'), 10, 'A: SPACE START')
    time.sleep(0.5)
    assert a.title() and b.title(), 'the held SPACE started a match'
    a.cmd('gap 10'); time.sleep(0.3)
    a.keys(0)
    wait(lambda: not a.title() and not b.title(), 10, 'the match started with SPACE let go and pressed in one wait')


def heldaway(port):
    """B's player plays on key set B and presses nothing: AWAY. B's SPACE (key set A, no key of its match)
    went down during the match and stays down into the lobby: no press there, B stays AWAY; a new one ends it"""
    a, b, c = Machine('A', port), Machine('B', port), Machine('C', port)
    code = host(a); join(b, code); join(c, code)
    b.setv('input1', 2)                                     # INPUT_KBD_B
    start(a, (a, b, c))
    time.sleep(0.5)
    b.keys(SPACE)
    end_match((a, c), idle=b, result='AWAY')                # (B not among them: its SPACE is not let go)
    wait(lambda: b.title() and b.has('AWAY - PRESS ANY KEY') and a.has('AWAY'), 10, 'B: AWAY')
    time.sleep(1.0)
    assert b.has('AWAY - PRESS ANY KEY'), 'SPACE held from the match cleared AWAY: ' + b.text()
    b.keys(0); time.sleep(0.3)
    assert b.has('AWAY - PRESS ANY KEY'), 'SPACE let go cleared AWAY'
    b.tap(SPACE)
    wait(lambda: not b.has('AWAY'), 5, 'B: AWAY gone after a new SPACE')


def coalesce(port):
    """a machine that runs late (descheduled for half a second) still sees a short BREAK"""
    a, b = Machine('A', port), Machine('B', port)
    code = host(a); join(b, code)
    wait(lambda: a.has('2 PC'), 5, 'A sees B')
    os.kill(b.p.pid, signal.SIGSTOP)
    b.brk(True); time.sleep(0.3); b.brk(False)
    time.sleep(0.2); os.kill(b.p.pid, signal.SIGCONT)
    wait(lambda: not a.has('2 PC'), 5, 'B gone from A\'s list')


class PongOnly:
    """a TCP proxy to the relay that can turn deaf (deaf = True): from then on the relay's WebSocket frames to the
    machine are dropped but its pongs, so its link stays alive to netdev_soft.c (#120) while the lobby hears
    nothing; the machine's own frames go up as before"""
    def __init__(self, port, target):
        self.deaf = False
        self.srv = socket.create_server(('127.0.0.1', port))
        threading.Thread(target=self._accept, args=(target,), daemon=True).start()

    def _accept(self, target):
        while True:
            try: c, _ = self.srv.accept()
            except OSError: return
            r = socket.create_connection(('127.0.0.1', target))
            threading.Thread(target=self._pipe, args=(c, r), daemon=True).start()
            threading.Thread(target=self._down, args=(r, c), daemon=True).start()

    @staticmethod
    def _pipe(a, b):
        while True:
            try:
                d = a.recv(65536)
                if not d: b.shutdown(socket.SHUT_WR); return
                b.sendall(d)
            except OSError: return

    def _down(self, a, b):
        buf, head = b'', True
        while True:
            try: d = a.recv(65536)
            except OSError: d = b''
            if not d:
                try: b.shutdown(socket.SHUT_WR)
                except OSError: pass
                return
            buf += d
            if head:                                   # the HTTP upgrade's answer, as it is
                if b'\r\n\r\n' not in buf: continue
                k = buf.index(b'\r\n\r\n') + 4
                b.sendall(buf[:k]); buf, head = buf[k:], False
            while len(buf) >= 2:                       # whole frames (the relay's: unmasked)
                n, k = buf[1] & 0x7f, 2
                if n == 126: n, k = int.from_bytes(buf[2:4], 'big'), 4
                elif n == 127: n, k = int.from_bytes(buf[2:10], 'big'), 10
                if len(buf) < k + n: break
                f, buf = buf[:k + n], buf[k + n:]
                if not self.deaf or b'"pong"' in f[k:]:
                    try: b.sendall(f)
                    except OSError: return

    def close(self): self.srv.close()


def deaf(port):
    """the relay deaf to B in the countdown, its pongs still coming (the link alive): BREAK, which goes to the relay,
    does nothing at first; once nothing has come for 170 lobby frames (LB_DEAF) it leaves the room. (A relay
    silent altogether is the lost link: see lost)"""
    r = Relay(port + 30, RELAY_COUNTDOWN_S=30)
    px = PongOnly(port + 35, port + 30)
    try:
        a, b = Machine('A', port + 30), Machine('B', port + 35)
        code = host(a); join(b, code)
        wait(lambda: a.has('SPACE START'), 10, 'A: SPACE START')
        a.tap(SPACE)
        wait(lambda: b.has('PRESS BREAK TO SIT OUT'), 10, 'B: the countdown')
        px.deaf = True                                      # nothing but pongs from here on
        time.sleep(0.5)
        b.brk(True); time.sleep(0.3); b.brk(False)           # BREAK goes to the relay: nothing comes back
        time.sleep(0.5)
        assert not b.menu(), 'B left at once'
        time.sleep(4)
        assert not b.menu() and not b.has('CONNECTION LOST'), 'B left without BREAK: its pongs did not keep the link'
        b.brk(True); time.sleep(0.3); b.brk(False)           # nothing heard for 170 frames: BREAK leaves
        wait(b.menu, 5, 'B on the title after BREAK with the relay deaf')
        assert not any('CONNECTION LOST' in l for l in b.log), 'B took the deaf relay for a lost link'
        logged(port + 30, rf'room {code}: BYE in the lobby slot 1 pc-dos .* deaf-break \(18\) heard (1[7-9]\d|2\d\d) frames ago', 5,
               'the relay: B\'s BYE, BREAK in a deaf countdown')
    finally:
        px.close(); r.close()


def lost(port):
    """a link that dies without an error in a quiet lobby (the relay stopped, its sockets open: a transparent
    ESP-01 or a modem whose network went): the heartbeats go unanswered, ROOM CLOSED OR CONNECTION LOST and
    the title on both (netdev_soft.c, #120); a quiet lobby with the relay there never trips it"""
    r = Relay(port + 90)
    try:
        a, b = Machine('A', port + 90), Machine('B', port + 90)
        code = host(a); join(b, code)
        wait(lambda: a.has('2 PC'), 5, 'A sees B')
        time.sleep(4 * 64 * int(MS) / 1000 + 2)              # quiet, the relay answering: four heartbeats and more
        assert a.has('2 PC') and b.has(f'ROOM {code}') and not (a.menu() or b.menu()), 'a quiet lobby left: ' + a.text()
        os.kill(r.p.pid, signal.SIGSTOP)                    # silent, its sockets open
        t = time.monotonic()
        wait(lambda: a.has('CONNECTION LOST') and b.has('CONNECTION LOST'), 4 * 64 * int(MS) / 1000 + 5, 'CONNECTION LOST on both')
        print(f'  lost after {time.monotonic() - t:.1f} s (heartbeat {64 * int(MS) / 1000:.2f} s)', flush=True)
        wait(lambda: a.menu() and b.menu(), 10, 'both on the title')
        os.kill(r.p.pid, signal.SIGCONT)                    # it reads what came meanwhile: the BYEs
        for s in (0, 1):
            logged(port + 90, rf'room {code}: BYE in the lobby slot {s} pc-dos .* lobby-lost \(21\) heard \d+ frames ago', 5,
                   f'the relay: slot {s}\'s BYE, the lobby\'s dead link')
        assert not DIAG or "'op': 'leave'" not in relay_log(port + 90), 'a leave line after the BYE (netdev_soft.c: only the close)'
    finally:
        try: os.kill(r.p.pid, signal.SIGCONT)
        except OSError: pass
        r.close()


def lost_match(port):
    """a link that dies without an error in a match (the relay stopped, its sockets open): no frame for the
    machines' silence (NETSIM_LOST_MS, 10 s on a real one), CONNECTION LOST on both, and their BYE (silence)
    reaches the relay once it goes on; the match's summary has them"""
    r = Relay(port + 60)
    try:
        env = {'NETSIM_LOST_MS': '2500'}
        a, b = Machine('A', port + 60, env=env), Machine('B', port + 60, env=env)
        code = host(a); join(b, code)
        start(a, (a, b))
        time.sleep(1.5)
        os.kill(r.p.pid, signal.SIGSTOP)                    # silent, its sockets open
        t = time.monotonic()
        wait(lambda: a.get('active') == '0' and b.get('active') == '0', 15, 'the match over on both')
        print(f'  over after {time.monotonic() - t:.1f} s', flush=True)
        dismiss((a, b), 'CONNECTION LOST dismissed')
        os.kill(r.p.pid, signal.SIGCONT)                    # it reads what came meanwhile: the BYEs, the leaves
        for s in (0, 1):
            logged(port + 60, rf'room {code}: BYE match 1 slot {s} pc-dos .* silence \(9\) at frame [1-9]\d* err \d+$', 5,
                   f'the relay: slot {s}\'s BYE, the silence')
        l = logged(port + 60, rf'room {code}: MATCH 1 (NOBODY|EVERYBODY) LEFT.* \| slot 0 .*gone closed .*, bye silence \(9\) '
                              rf'.*\| slot 1 .*gone closed .*, bye silence \(9\) ', 5, 'the relay\'s summary: both BYEs')
        if l: print('  ' + l[:200] + ' ...', flush=True)
        assert not DIAG or "'op': 'leave'" not in relay_log(port + 60), 'a leave line after the BYE (netdev_soft.c: only the close)'
    finally:
        try: os.kill(r.p.pid, signal.SIGCONT)
        except OSError: pass
        for m in LIVE: m.close()
        LIVE.clear()
        r.close()


def members(port):
    """B leaves between matches, C joins, then B again: three play"""
    a, b, c = Machine('A', port), Machine('B', port), Machine('C', port)
    code = host(a); join(b, code)
    start(a, (a, b)); end_match((a, b))
    b.brk(True); time.sleep(0.3); b.brk(False)
    wait(lambda: not a.has('2 PC'), 5, 'B gone from A\'s list')
    join(c, code)
    clear(a, c)
    start(a, (a, c)); end_match((a, c)); compare((a, c), 'A and C')
    join(b, code)
    clear(a, b, c)
    start(a, (a, b, c))
    assert a.get('total') == '3', a.st
    end_match((a, b, c)); compare((a, b, c), 'A, C and B')


def permanent(port):
    """the permanent room PLAY: a machine that JOINs it empty is its host (the lobby, the mode, LISTED that
    stays, the start, removing a machine), the host passes on, and the room empties and is made afresh"""
    a, b, c = Machine('A', port), Machine('B', port), Machine('C', port)
    join(a, 'PLAY', expect='ROOM PLAY')
    wait(lambda: a.has('LEFT RIGHT MODE') and a.has('ALWAYS LISTED') and a.hl[0] and not a.hl[1], 10,
         'A, a joiner, is the host: its cursor on MODE')
    assert a.has('CO-OP'), a.text()                          # (its title's mode: co-op)
    a.tap(LEFT)
    wait(lambda: a.has('DEATHMATCH'), 5, 'A changes the mode')
    a.tap(UP); a.tap(DOWN); time.sleep(0.5)
    assert a.has('ALWAYS LISTED') and a.hl[0] and not a.hl[6], 'UP or DOWN hid the permanent room, or stopped on LISTED: ' + a.text()
    join(b, 'PLAY'); join(c, 'PLAY')
    wait(lambda: a.has('SPACE START') and a.has('3 PC'), 5, 'A sees B and C')
    a.tap(DOWN); a.tap(DOWN)
    wait(lambda: a.hl[3] and a.has('LEFT OR RIGHT TO REMOVE'), 5, 'A: the cursor on C')
    a.tap(RIGHT)
    wait(lambda: a.rows[3].endswith('REMOVE') and a.has('REMOVE MACHINE 3'), 5, 'A arms C\'s removal')
    time.sleep(0.5)                                          # (FLAGS: BREAK goes to the relay now)
    a.brk(True); time.sleep(0.3); a.brk(False)
    wait(lambda: a.has('SPACE START') and not a.rows[3].endswith('REMOVE'), 5, 'A\'s BREAK disarms it')
    time.sleep(0.5)
    assert a.title() and not a.menu() and a.has('3 PC') and not c.menu(), 'the BREAK left, or removed C: ' + a.text()
    a.tap(LEFT)
    wait(lambda: a.rows[3].endswith('REMOVE'), 5, 'A arms it again')
    a.tap(LEFT)
    wait(lambda: c.has('ROOM CLOSED') or c.menu(), 10, 'C is removed: ROOM CLOSED OR CONNECTION LOST')
    wait(lambda: not a.has('3 PC') and a.has('2 PC'), 5, 'C is gone from A\'s lobby')
    start(a, (a, b))
    assert a.get('slot') == '0' and b.get('slot') == '1', (a.st, b.st)
    end_match((a, b)); compare((a, b), 'A and B in PLAY')
    a.brk(True); time.sleep(0.3); a.brk(False)
    wait(lambda: b.has('LEFT RIGHT MODE') and b.has('ALWAYS LISTED'), 5, 'B is the host')
    b.brk(True); time.sleep(0.3); b.brk(False)
    wait(b.menu, 10, 'B left: PLAY is empty')
    d = Machine('D', port)
    join(d, 'PLAY', expect='ROOM PLAY')
    wait(lambda: d.has('LEFT RIGHT MODE') and d.has('CO-OP') and d.hl[0], 10, 'D makes PLAY afresh, as its host, co-op again')


def permhost(port):
    """PLAY's host that starts nothing for RELAY_PERMANENT_HOST_S (here 6 s) with 2 machines passes the role on:
    the next machine starts, the old host plays as a member"""
    r = Relay(port + 50, RELAY_COUNTDOWN_S=2, RELAY_PERMANENT_HOST_S=6)
    try:
        a, b = Machine('A', port + 50), Machine('B', port + 50)
        join(a, 'PLAY', expect='ROOM PLAY')
        wait(lambda: a.has('ALWAYS LISTED'), 10, 'A hosts PLAY')
        join(b, 'PLAY')
        wait(lambda: b.has('SPACE START') and b.has('IS HOST NOW') and b.hl[0] and not b.hl[1], 12, 'B is the host after 6 s')
        wait(lambda: a.has('MACHINE 1 STARTS') and a.has('IS HOST NOW') and a.hl[2], 5, 'A is a member, told')
        start(b, (a, b))
        assert b.get('slot') == '0' and a.get('slot') == '1', (a.st, b.st)
        end_match((b, a), result='GAME OVER'); compare((a, b), 'B hosting A')
    finally:
        for m in LIVE: m.close()
        LIVE.clear()
        r.close()


def hostleave(port):
    """the host leaves: the next in join order is host and starts"""
    a, b, c = Machine('A', port), Machine('B', port), Machine('C', port)
    code = host(a); join(b, code); join(c, code)
    a.brk(True); time.sleep(0.3); a.brk(False)
    wait(lambda: b.has('SPACE START'), 5, 'B is the host')
    start(b, (b, c))
    assert b.get('slot') == '0' and c.get('slot') == '1', (b.st, c.st)
    end_match((b, c)); compare((b, c), 'B and C')


def four(port):
    """four machines, then two with two players each"""
    ms = [Machine(n, port) for n in 'ABCD']
    code = host(ms[0])
    for m in ms[1:]: join(m, code)
    start(ms[0], ms)
    assert ms[0].get('table') == '0004080c', ms[0].get('table')
    end_match(ms); compare(ms, 'four machines')
    for m in ms[2:]: m.brk(True); time.sleep(0.3); m.brk(False)
    for m in ms[:2]: m.setv('menu_local', 2)               # (the next HELLO: a new room)
    ms[0].brk(True); ms[1].brk(True); time.sleep(0.3); ms[0].brk(False); ms[1].brk(False)
    time.sleep(0.5)
    code = host(ms[0], local=2); join(ms[1], code, local=2)
    clear(*ms)
    start(ms[0], ms[:2])
    assert ms[0].get('table') == '00010405' and ms[0].get('total') == '4', ms[0].st
    end_match(ms[:2]); compare(ms[:2], 'two machines, four players')


def full(port):
    """a fifth machine, and an unknown code: ROOM NOT FOUND OR FULL"""
    ms = [Machine(n, port) for n in 'ABCD']
    code = host(ms[0])
    for m in ms[1:]: join(m, code)
    e = Machine('E', port)
    join(e, code, expect='ROOM NOT FOUND OR FULL')
    unknown = 'ZZZZ' if code != 'ZZZZ' else 'YYYY'
    join(e, unknown, expect='ROOM NOT FOUND OR FULL')


def mismatch(port):
    """a build with another BUILD_ID joins: BUILD MISMATCH, UPDATE TO THE LATEST VERSION (both ways)"""
    old = os.environ.get('OLD_NETSIM', os.path.join(ROOT, 'c', 'build', 'netsim_old'))
    if not os.environ.get('OLD_NETSIM') and (not os.path.exists(old) or os.path.getmtime(old) < os.path.getmtime(NETSIM)):
        subprocess.run([os.path.join(HERE, 'build_netsim.sh'), '-DBUILD_ID=0x0604', '-o', 'build/netsim_old'], check=True)
    a, b = Machine('A', port), Machine('B', port, binary=old)
    code = host(a)
    join(b, code, expect='BUILD MISMATCH')
    assert b.has('UPDATE TO THE LATEST VERSION'), b.text()
    code = host(b)
    c = Machine('C', port)
    join(c, code, expect='BUILD MISMATCH')


def idle(port):
    """a relay that closes idle rooms after 6 s: the warning, then ROOM CLOSED and the title"""
    r = Relay(port + 10, RELAY_IDLE_S=6, RELAY_COUNTDOWN_S=2)
    try:
        a, b = Machine('A', port + 10), Machine('B', port + 10)
        code = host(a); join(b, code)
        wait(lambda: a.has('ROOM CLOSES IN 1 MIN'), 10, 'the warning')
        wait(lambda: a.has('ROOM CLOSED') and b.has('ROOM CLOSED'), 10, 'ROOM CLOSED')
        wait(lambda: a.menu() and b.menu(), 10, 'the title')
    finally:
        r.close()


def old_relay(port):
    """a relay without lasting rooms (v0.3.1's): RELAY TOO OLD"""
    script = os.environ.get('OLD_RELAY')
    if not script:
        d = tempfile.mkdtemp(prefix='oldrelay')
        script = os.path.join(d, 'relay_old.py')
        open(script, 'wb').write(subprocess.run(['git', 'show', 'v0.3.1:relay/relay.py'], cwd=ROOT, capture_output=True, check=True).stdout)
    r = Relay(port + 20, script=script)
    try:
        a = Machine('A', port + 20)
        a.setv('menu_net', 1); time.sleep(0.2); a.tap(SPACE)
        wait(lambda: a.has('CHOOSE A ROOM CODE'), 5, 'the entry')
        a.tap(SPACE)
        wait(lambda: a.has('RELAY TOO OLD'), 15, 'RELAY TOO OLD')
    finally:
        r.close()

# ---- the gone marker (docs/rooms-design.md, "The gone marker"): a machine lost or forfeiting in a match ----

def gone_on(ms, bits, secs, what):
    """every machine of ms has seen the players of bits gone, in the same frame of the same match; the frame"""
    wait(lambda: all(any(g & bits == bits for g, _, _ in m.gone) for m in ms), secs, what)
    firsts = [next((fr, seed) for g, fr, seed in m.gone if g & bits == bits) for m in ms]
    print(f'  gone {bits:x} at ' + ', '.join(f'{m.name} frame {fr}' for m, (fr, _) in zip(ms, firsts)), flush=True)
    assert len(set(firsts)) == 1, f'not in the same frame: {firsts}'
    return firsts[0][0]


def dismiss(ms, what):
    """fire on each machine until it is on the title's menu (a box after the match: CONNECTION LOST)"""
    t = time.monotonic()
    while time.monotonic() - t < 15:
        left = [m for m in ms if not m.menu()]
        if not left: return
        for m in left: m.keys(SPACE)
        time.sleep(0.1)
        for m in left: m.keys(0)
        time.sleep(0.2)
    raise AssertionError(what + ': ' + str([m.st for m in ms]))


def bits_of(m):
    return sum(1 << i for i, _ in seats(m))


def gone_cut(port):
    """C's machine dies in a deathmatch of three (its socket closes): its player dies in the same frame on A and
    B, who play on to a result"""
    a, b, c = Machine('A', port), Machine('B', port), Machine('C', port)
    code = host(a); join(b, code); join(c, code)
    start(a, (a, b, c))
    time.sleep(1.5)
    cb = bits_of(c)
    c.p.kill(); c.p.wait()
    gone_on((a, b), cb, 15, "C's player gone on A and B")
    assert not a.title() and not b.title() and a.get('abort') == b.get('abort') == '0', (a.st, b.st)
    end_match((a, b), winner=1)
    compare((a, b), 'A and B')
    wait(lambda: a.has('PLAYER 2 WINS THE MATCH') and not a.has('3 PC'), 10, 'B won, C gone from the room')


def gone_last(port):
    """B forfeits a deathmatch of two: B stays in the room, its player dies on A, A takes the round and at the
    next round's start the match, which the relay counts"""
    a, b = Machine('A', port), Machine('B', port)
    code = host(a); join(b, code)
    start(a, (a, b))
    time.sleep(1.0)
    b.brk(True); time.sleep(0.5); b.brk(False)
    wait(lambda: b.title() and b.has('MATCH RUNNING - YOU PLAY NEXT'), 10, 'B: in the lobby')
    gone_on((a,), bits_of(a) ^ 3, 10, "B's player gone on A")
    time.sleep(2.0)                                         # (its death and the round's end)
    t = time.monotonic()
    while not a.title() and time.monotonic() - t < 30: a.tap(SPACE, 0.2)   # the boxes: the round, then the match
    wait(lambda: a.title() and a.has('PLAYER 1 WINS THE MATCH'), 10, 'A: the result')
    wait(lambda: any(r.startswith('1 PC') and r.endswith(' 1') for r in a.rows), 5, 'A scored 1')
    assert b.has('2 PC'), b.text()
    clear(a, b)
    start(a, (a, b))                                        # and both play the next one
    end_match((a, b))
    compare((a, b), 'the next match')


def gone_stall(port):
    """C's machine stops in a deathmatch of three, its socket open: the relay marks it gone after its silence
    rule (5 s), A and B play on after a stall shorter than their 10 s; C, going on, is dropped"""
    a, b, c = Machine('A', port), Machine('B', port), Machine('C', port)
    code = host(a); join(b, code); join(c, code)
    start(a, (a, b, c))
    time.sleep(1.5)
    cb, cs = bits_of(c), c.get('slot')
    os.kill(c.p.pid, signal.SIGSTOP)
    t = time.monotonic()
    gone_on((a, b), cb, 15, "C's player gone on A and B")
    stall = time.monotonic() - t
    print(f'  A and B waited {stall:.1f} s', flush=True)
    assert 4 <= stall < 9, f'the stall took {stall:.1f} s (the relay waits 5 s for the others to stall)'
    os.kill(c.p.pid, signal.SIGCONT)
    wait(lambda: c.get('active') == '0', 15, 'C: dropped')
    logged(port, rf'room {code}: BYE match 1 slot {cs} pc-dos .* dropped \(5\) at frame [1-9]\d* err \d+$', 5,
           'the relay: C\'s BYE after its drop (it closes C a moment later: RELAY_BYE_WAIT_S)')
    dismiss((c,), 'C: CONNECTION LOST dismissed')
    assert not a.title() and not b.title(), (a.st, b.st)
    end_match((a, b), winner=1)
    compare((a, b), 'A and B')
    l = logged(port, rf'room {code}: MATCH 1 .*\| slot {cs} pc-dos .* gone stall from frame \d+ highest \d+, bye dropped \(5\) ', 5,
               'the relay\'s summary: C lost to the stall rule, its BYE')
    if l: print('  ' + l[l.index(f'slot {cs} '):][:180] + ' ...', flush=True)


def gone_coop(port):
    """co-op, three machines of different speeds: a stage cleared with its bonus count marks nobody; then C's
    machine dies, its player in the same frame on A and B, and they play on to the game over"""
    a, b, c = Machine('A', port, ms=20), Machine('B', port, ms=40), Machine('C', port, ms=20)
    code = host(a, mode=0); join(b, code); join(c, code)
    for m in (a, b, c): m.cmd('clearat 40')
    start(a, (a, b, c))
    wait(lambda: all(m.get('stage') == '2' for m in (a, b, c)), 30, 'stage 2 on every machine')
    time.sleep(1.0)
    assert not any(m.gone for m in (a, b, c)), 'marked gone after the stage clear: ' + str([m.gone for m in (a, b, c)])
    cb = bits_of(c)
    c.p.kill(); c.p.wait()
    gone_on((a, b), cb, 15, "C's player gone on A and B")
    assert not a.title() and not b.title(), (a.st, b.st)
    end_match((a, b), secs=180, result='GAME OVER')
    compare((a, b), 'A and B')


def build_ra():
    if not os.environ.get('NETSIM_RA') and (not os.path.exists(NETSIM_RA) or os.path.getmtime(NETSIM_RA) < os.path.getmtime(NETSIM)):
        subprocess.run([os.path.join(HERE, 'build_netsim.sh'), '-DPLAT_RUNAHEAD', '-o', 'build/netsim_ra'], check=True)


def predspan(port):
    """the own-player prediction on a run-ahead machine: the frames it predicts past the one shown
    (core/netplay.c pred_span) never wrap when the picture is past what was sent (a guess ahead, then
    the delay lowered: 255 steps before), and stay within the key ring"""
    build_ra()
    r = subprocess.run([NETSIM_RA], env=dict(os.environ, NETSIM_PREDSPAN='1', ASAN_OPTIONS='detect_leaks=0'),
                       capture_output=True, text=True, timeout=30)
    print('  ' + r.stdout.strip(), flush=True)
    assert r.returncode == 0 and '0 wrong' in r.stdout, r.stdout + r.stderr


def gone_ra(port):
    """a run-ahead machine (the browser's and the PC's way) and a lockstep one survive a third, run-ahead,
    machine's death: its player goes in the same agreed frame on both, and their hashes agree"""
    build_ra()
    a, b, c = Machine('A', port, binary=NETSIM_RA), Machine('B', port), Machine('C', port, binary=NETSIM_RA)
    code = host(a); join(b, code); join(c, code)
    start(a, (a, b, c))
    time.sleep(2.0)
    cb = bits_of(c)
    c.p.kill(); c.p.wait()
    gone_on((a, b), cb, 15, "C's player gone on A and B")
    end_match((a, b), winner=1)
    print(f'  the run-ahead lead: A {a.lead} frames', flush=True)   # (0 when every agreed frame came in time:
                                                                    # its agreed frames still go through the run-ahead)
    compare((a, b), 'A and B')


class Lag:
    """a TCP proxy to the relay adding ms each way: a machine behind it is late on the others"""
    def __init__(self, port, target, ms):
        self.srv = socket.create_server(('127.0.0.1', port))
        threading.Thread(target=self._accept, args=(target, ms / 1000), daemon=True).start()

    def _accept(self, target, lag):
        while True:
            try: c, _ = self.srv.accept()
            except OSError: return
            r = socket.create_connection(('127.0.0.1', target))
            for a, b in ((c, r), (r, c)):
                q = []
                cv = threading.Condition()
                def rd(a=a, q=q, cv=cv):
                    while True:
                        try: d = a.recv(65536)
                        except OSError: d = b''
                        with cv: q.append((time.monotonic() + lag, d)); cv.notify()
                        if not d: return
                def wr(b=b, q=q, cv=cv):
                    while True:
                        with cv:
                            while not q: cv.wait()
                            t, d = q.pop(0)
                        time.sleep(max(0, t - time.monotonic()))
                        try:
                            if not d: b.shutdown(socket.SHUT_WR); return
                            b.sendall(d)
                        except OSError: return
                threading.Thread(target=rd, daemon=True).start(); threading.Thread(target=wr, daemon=True).start()

    def close(self): self.srv.close()


def guess_ra(port):
    """a run-ahead machine (A) against a lockstep one (B) 90 ms further from the relay, whose player walks, turns
    and stops at random: A guesses B's player standing, so the picture never shows it in a cell the agreed game
    did not have it in (past a stop, round a turn: the cell taken back when the keys arrive); a player shown late
    catches up instead. The counts are netsim's ra_* (shown as a guess, wrong, off the agreed path)"""
    import random
    build_ra()
    lag = Lag(port + 10, port, 90)
    try:
        a, b = Machine('A', port, binary=NETSIM_RA, ms=60), Machine('B', port + 10, ms=60)
        code = host(a); join(b, code)
        start(a, (a, b))
        rnd = random.Random(1)
        t = time.monotonic()
        while time.monotonic() - t < 30:
            b.cmd(f'mkeys {rnd.choice([0, 0, UP, DOWN, LEFT, RIGHT]):x}')
            a.cmd(f'mkeys {rnd.choice([0, UP, DOWN, LEFT, RIGHT]):x}')
            time.sleep(rnd.uniform(0.06, 0.5))
        st = a.st
        print(f'  A: delay {st.get("delay")}, lead up to {a.lead}; frames shown as a guess {st.get("ra_shown")}, '
              f'B\'s player wrong in {st.get("ra_wrong")}, off the agreed path in {st.get("ra_off")}', flush=True)
        assert a.lead > 0 and int(st.get('ra_shown', 0)) > 100, 'A did not run ahead'
        assert st.get('ra_off') == '0', "B's player guessed off the agreed path"
        compare((a, b), 'A and B')
    finally:
        lag.close()


def coop_switch(port, ra=False):
    """co-op at the real 60 ms frame, the stage cleared in frame 97, while the delay's switch from the lobby's
    2 to 1 at the window ending in frame 95 is in flight (the host switches first, the joiner D frames later:
    their highest frames sent differ by one). The bonus count is a lockstep step too, so nobody goes silent,
    and the relay marks nobody gone (it marked the host after 5 s when the count exchanged nothing)"""
    if ra: build_ra()
    a, b = Machine('A', port, binary=NETSIM_RA if ra else NETSIM, ms=60), Machine('B', port, ms=60)
    code = host(a, mode=0); join(b, code)
    for m in (a, b): m.cmd('clearat 97')
    start(a, (a, b))
    d0 = (a.get('delay'), b.get('delay'))
    wait(lambda: all(m.get('stage') == '2' for m in (a, b)), 40, 'stage 2 on both')
    print(f'  delay at the start {d0}, after the clear ({a.get("delay")}, {b.get("delay")})', flush=True)
    time.sleep(3.0)
    assert not a.gone and not b.gone, f'marked gone: A {a.gone} B {b.gone}'
    assert a.get('active') == b.get('active') == '1' and a.get('abort') == b.get('abort') == '0', (a.st, b.st)
    compare((a, b), 'A and B')


def decided_break(port):
    """BREAK held from the decided match's last idle frames (a deathmatch's last round, a co-op game over)
    into the lobby: no forfeit, the END goes out, the relay counts the result; the machines stay"""
    a, b = Machine('A', port), Machine('B', port)
    code = host(a); join(b, code)
    start(a, (a, b))
    def last_round():                                        # B (player 2) has 2 rounds: the next decides
        if not a.brk_at and (a.get('wins') or '')[1:2] == '2' and not getattr(a, 'armed', False):
            a.armed = True
            for m in (a, b): m.cmd('brkidle')
    end_match((a, b), winner=1, tick=last_round)
    wait(lambda: a.has('PLAYER 2 WINS THE MATCH') and b.has('PLAYER 2 WINS THE MATCH'), 10, 'the result line')
    wait(lambda: any(r.startswith('2 PC') and r.endswith(' 1') for r in a.rows), 5, 'B scored 1')
    print(f'  deathmatch: BREAK down at A {a.brk_at}, B {b.brk_at}; aborts seen A {a.aborts} B {b.aborts}', flush=True)
    assert a.brk_at and b.brk_at and '7' not in a.aborts | b.aborts, 'BREAK not pressed, or a forfeit'
    for m in (a, b): m.brk(False)
    time.sleep(0.5)
    assert not a.menu() and not b.menu(), 'a machine left the room'
    clear(a, b)
    for m in (a, b): m.brk_at.clear(); m.aborts.clear()
    a.setv('menu_mode', 0)
    a.tap(LEFT)                                              # the host's mode: co-op
    wait(lambda: a.has('CO-OP'), 5, 'co-op in the lobby')
    start(a, (a, b))
    for m in (a, b): m.cmd('brkidle')                        # (co-op: the first idle frames are the game over's)
    end_match((a, b), secs=180, result='GAME OVER')
    print(f'  co-op: BREAK down at A {a.brk_at}, B {b.brk_at}; aborts seen A {a.aborts} B {b.aborts}', flush=True)
    assert a.brk_at and b.brk_at and '7' not in a.aborts | b.aborts, 'BREAK not pressed, or a forfeit'
    wait(lambda: a.has('GAME OVER') and b.has('GAME OVER'), 10, 'the result line')
    for m in (a, b): m.brk(False)
    compare((a, b), 'the co-op match')


def coop_switch_ra(port):
    """coop_switch with a run-ahead host and a lockstep joiner"""
    coop_switch(port, ra=True)


def gone_p1(port):
    """player 1's machine (the host's) stops: gone on B and C; then their relay dies: CONNECTION LOST, which
    their keys dismiss though player 1 is gone"""
    r = Relay(port + 40, RELAY_COUNTDOWN_S=2)
    try:
        a, b, c = Machine('A', port + 40), Machine('B', port + 40), Machine('C', port + 40)
        code = host(a); join(b, code); join(c, code)
        start(a, (a, b, c))
        time.sleep(1.5)
        os.kill(a.p.pid, signal.SIGSTOP)
        gone_on((b, c), 1, 15, 'player 1 gone on B and C')
        r.close()
        wait(lambda: b.get('active') == '0' and c.get('active') == '0', 15, 'B and C: the link lost')
        dismiss((b, c), 'CONNECTION LOST dismissed on B and C')
    finally:
        try: os.kill(a.p.pid, signal.SIGCONT)
        except (OSError, UnboundLocalError): pass
        r.close()


def delay8(port):
    """a match at the input delay's most (8, the relay's RELAY_DELAY): A stops for a moment in its first
    frames, B runs on the 8 frames its keys allow and sends its keys 8 further: up to frame A's next + 17
    (before 0.4.0 the input window kept 16: B's keys for frame F + 16 took frame F's place on A, a desync
    voided the match at its first hash); A catches up and the match ends with a result, the hashes agree"""
    r = Relay(port + 60, RELAY_COUNTDOWN_S=2, RELAY_DELAY=8)
    try:
        a, b = Machine('A', port + 60), Machine('B', port + 60)
        code = host(a); join(b, code)
        start(a, (a, b))
        wait(lambda: a.get('active') == '1' and 2 <= int(a.get('frame')) < 20, 5, 'A: its first frames')
        assert a.get('delay') == b.get('delay') == '8', (a.get('delay'), b.get('delay'))
        b.cmd(f'mkeys {LEFT:x}')                            # B walks: its keys from now on are not the start's none
        os.kill(a.p.pid, signal.SIGSTOP)
        time.sleep(1.0)                                     # (B: 50 frames' time, under the relay's 5 s stall rule)
        fa, fb = int(a.get('frame')), int(b.get('frame'))
        os.kill(a.p.pid, signal.SIGCONT)
        print(f'  A stopped at frame {fa}, B ran on to frame {fb}', flush=True)
        b.cmd('mkeys 0')
        assert fb - fa >= 7, f'B only {fb - fa} frames ahead'
        wait(lambda: int(a.get('frame')) >= 40 or a.title(), 10, 'A: past the first hashes')
        assert a.get('winover') == b.get('winover') == '0', ('inputs past the window', a.get('winover'), b.get('winover'))
        assert not (a.title() or b.title()), 'the match ended early (a desync voids it): ' + ' | '.join(r.strip() for r in a.rows if r.strip())
        end_match((a, b))
        compare((a, b), 'the match')
    finally:
        try: os.kill(a.p.pid, signal.SIGCONT)
        except (OSError, UnboundLocalError): pass
        r.close()


def stepsound(port):
    """the own-player prediction's step sound: a lockstep machine (B) and a run-ahead one (A), both walking, in a
    room at delay 1 and at 3 (the host lowers it as it measures); each sounds its own player's steps when the
    prediction takes them, ahead of the agreed frames (netsim's steps, its own players': core/player.c host_step;
    the lead in frames shown), and the other's when they are made; every sound a step's, none twice (each own
    sound names its step's frame, and no frame is named twice: netsim's doubles; no frame played aloud twice on
    the run-ahead machine); the own sounds no more than the own steps but for a few that did not come (deaths);
    under the ZX 48K's rule (the first tone of a game frame heard only, which the host keeps: the step ahead
    waits for a frame with none) as many own steps heard as before at least"""
    build_ra()
    for k, room in enumerate((1, 3)):
        r = Relay(port + 70 + 4 * k, RELAY_COUNTDOWN_S=2, RELAY_DELAY=room)
        try:
            a, b = Machine('A', port + 70 + 4 * k, binary=NETSIM_RA), Machine('B', port + 70 + 4 * k)
            code = host(a); join(b, code)
            start(a, (a, b))
            steps0 = {m: [int(v) for v in m.get('steps').split(',')] for m in (a, b)}
            for n in range(24):                             # about 7 s: each walks a direction for 0.3 s, then the next
                for i, m in enumerate((a, b)): m.cmd(f'mkeys {(DOWN, LEFT, RIGHT, UP)[(n + 2 * i) % 4]:x}')
                time.sleep(0.3)
            for m in (a, b): m.cmd('mkeys 0')
            time.sleep(1.0)
            mine = []
            for m in (a, b):
                shown, early, heard, lead, late, extra, sounds, audible, before, double = \
                    (v - w for v, w in zip((int(v) for v in m.get('steps').split(',')), steps0[m]))
                own = early + late                          # (netsim's sounds: the other machine's steps' too)
                print(f'  room delay {room}, {m.name} ({"run-ahead" if m is a else "lockstep"}, delay now {m.get("delay")}): '
                      f'{shown} own steps shown, {own} own sounds: {early} ahead ({heard} came, {lead / max(heard, 1):.2f} '
                      f'frames early; {extra} did not come), {late} when made, {double} twice; {sounds - own} for the '
                      f'other\'s steps; heard by the 48K\'s rule {audible}, with 0.4.0-rc3 {before}', flush=True)
                assert shown >= 20, f'{m.name}: only {shown} steps'
                assert own <= shown + extra and extra <= 2, f'{m.name}: {own} own sounds for {shown} steps ({extra} not come)'
                assert double == 0, f'{m.name}: {double} own steps sounded twice'
                if m is a: assert a.get('ra_reloud') == '0', f'A: {a.get("ra_reloud")} frames played aloud twice'
                assert audible >= before, f'{m.name}: {audible} own steps heard, {before} before'
                assert audible >= early, f'{m.name}: a step sounded ahead not heard'   # (it waits for a free frame)
                mine.append((shown, sounds - own))
                if m is b:                                  # lockstep: steps ahead but a stage's first and those whose
                    if room > 1:                            # frames had a sound (the other's step first; at delay 1
                        assert heard >= shown // 2, f'{m.name}: its steps not sounded ahead'   # often: no floor)
                    lo = 0.75
                else:                                       # run-ahead: a frame its lead guessed as far as was sent
                    lo = 0.4                                # sounds when shown (made: nothing past it to predict)
                assert heard and lo <= lead / heard <= room + 1, f'{m.name}: the sounds {lead / max(heard, 1):.2f} frames early (room {room})'
            for (shown, others), m, o in zip(mine, (a, b), (b, a)):   # the others' sounds: the other machine's steps, as
                n = mine[o is b][0]                                     # made (A: in the frames shown, the run-ahead's
                assert abs(others - n) <= (1 if m is b else n // 4), \
                    f'{m.name}: {others} sounds for {o.name}\'s {n} steps'   # guesses theirs: its others go on walking)
            end_match((a, b))
            compare((a, b), 'the match')
        finally:
            r.close()
        for m in (a, b): m.close()


def owndrop(port):
    """our own bomb shown before its frame is agreed (core/player.c own_drop): a run-ahead machine (A) and a lockstep
    one (B, slower: A waits in its frames) walk and drop bombs at delay 2, then 8. Nearly every bomb is in a picture
    before its frame, none is gone again for a picture until it explodes, one that does not come is rare (a death, a
    round's end), and each has one drop pose, two pictures long at most (the one before a wait and the one after it).
    (Early: A always waits for B here. A run-ahead machine whose lead is the whole delay shows the bomb with the
    frame it guesses, which is not counted as early)"""
    build_ra()
    def play(k, room):
        r = Relay(port + 88 + 4 * k, RELAY_COUNTDOWN_S=2, RELAY_DELAY=room)
        try:
            a, b = Machine('A', port + 88 + 4 * k, binary=NETSIM_RA), Machine('B', port + 88 + 4 * k, ms=60)
            code = host(a); join(b, code)
            start(a, (a, b))
            rng, t = random.Random(3 + k), time.time()
            while time.time() - t < 45 and not a.title() and min(int(m.get('drops').split(',')[0]) for m in (a, b)) < 5:
                for m in (a, b): m.cmd(f'mkeys {rng.choice((UP, DOWN, LEFT, RIGHT)) | (SPACE if rng.random() < .3 else 0):x}')
                time.sleep(rng.choice((.13, .25, .4)))
            res = []
            for m in (a, b):
                own, early, extra, gaps, blinks, longest = (int(x) for x in m.get('drops').split(','))
                print(f'  room delay {room}, {m.name}: {own} own bombs, {early} shown before their frame, {extra} shown that did '
                      f'not come, {gaps} cells gone for a picture, {blinks} drop poses, {longest} pictures the longest', flush=True)
                res.append((m.name, room, own, early, extra, gaps, blinks, longest))
            try: compare((a, b), 'the match')
            except AssertionError:                          # (a look at a round's start: its hash anew on one machine,
                time.sleep(1); compare((a, b), 'the match, a second look')   # not yet on the other)
            return res
        finally:
            r.close()
    with concurrent.futures.ThreadPoolExecutor() as ex: runs = list(ex.map(play, (0, 1), (2, 8)))   # (side by side)
    for run in runs:
        for name, room, own, early, extra, gaps, blinks, longest in run:
            assert own >= 3, f'{name}: only {own} bombs'
            assert early >= own - 1 and extra <= 2, f'{name}, delay {room}: {early} of {own} bombs shown early, {extra} not come'
            assert gaps == 0, f'{name}, delay {room}: {gaps} bomb cells gone for a picture'
            assert own - 1 <= blinks <= own + extra + 1, f'{name}, delay {room}: {blinks} drop poses for {own} bombs'
            assert longest <= 2, f'{name}, delay {room}: a drop pose {longest} pictures long'


def stepsound8(port):
    """the step shown before the wait (netplay.c own_first) at the input delay's most, 8: a frame more is predicted
    there than after a frame, 9, all of them in the key ring (game.h PRED_WIN; with 8 places the key just sent stood
    in for the oldest too: a figure a cell off, steps sounded twice). A waits for a slower B and changes its
    direction at odd times: none of its steps is sounded twice"""
    r = Relay(port + 84, RELAY_COUNTDOWN_S=2, RELAY_DELAY=8)
    try:
        a, b = Machine('A', port + 84), Machine('B', port + 84, ms=70)
        code = host(a); join(b, code)
        start(a, (a, b))
        rng, t, at8, n = random.Random(5), time.time(), 0, 0
        while time.time() - t < 16 and not a.title():
            a.cmd(f'mkeys {rng.choice((0, UP, DOWN, LEFT, RIGHT)):x}'); b.cmd(f'mkeys {rng.choice((UP, DOWN, LEFT, RIGHT)):x}')
            time.sleep(rng.choice((.07, .13, .25, .4))); n += 1; at8 += a.get('delay') == '8'
        v = [int(x) for x in a.get('steps').split(',')]
        print(f'  A: {v[0]} own steps, {v[9]} sounded twice, {v[5]} did not come; the delay at 8 in {at8} of {n} looks', flush=True)
        assert at8 >= 10 and v[0] >= 20, 'too few steps, or not at delay 8'
        assert v[9] == 0 and v[5] <= 1, f'{v[9]} own steps sounded twice, {v[5]} sounded that did not come'
        end_match((a, b))
        compare((a, b), 'the match')
    finally:
        r.close()


def ra_roundend(port):
    """a run-ahead machine (A) at a round's end with a lead of 2 frames or more (B, lockstep, stopped now and then:
    it runs on behind, A guesses its keys): the guess that ends the round is dropped and the picture goes back to the
    agreed frame, as many frames as the lead; those frames shown again are quiet, none played aloud twice (netplay.c
    heard_to; netsim's ra_reloud, ra_deep). A's player walks to and fro meanwhile: a step of a frame shown again is
    not predicted and sounded once more (netsim's doubles, by the steps' frames; the prediction counts no step of
    a frame up to heard_to)"""
    build_ra()
    r = Relay(port + 80, RELAY_COUNTDOWN_S=2, RELAY_DELAY=8)
    try:
        a, b = Machine('A', port + 80, binary=NETSIM_RA), Machine('B', port + 80)
        code = host(a); join(b, code)
        start(a, (a, b))
        n = [0]
        def tick():                                         # every 1.5 s B stops for 0.15 s: about 2.5 frames behind
            n[0] += 1
            if n[0] % 30 == 0:
                os.kill(b.p.pid, signal.SIGSTOP); time.sleep(0.15); os.kill(b.p.pid, signal.SIGCONT)
        wa = seats(a)[0][0]
        end_match((a, b), tick=tick, winner=wa, walk=lambda n: (LEFT, RIGHT)[n // 6 % 2])
        reloud, deep = int(a.get('ra_reloud')), int(a.get('ra_deep'))
        st = [int(v) for v in a.get('steps').split(',')]
        print(f'  A: the lead up to {a.lead}; {deep} guesses dropped 2 frames back or more, {reloud} frames played aloud twice; '
              f'its steps: {st[0]} shown, {st[1] + st[4]} sounds, {st[9]} twice', flush=True)
        assert deep >= 1, 'no guess dropped 2 frames back (the lead too low)'
        assert reloud == 0, f'{reloud} frames played aloud twice'
        assert st[0] >= 20, f'A: only {st[0]} steps'
        assert st[9] == 0, f'A: {st[9]} own steps sounded twice'
        compare((a, b), 'the match')
    finally:
        try: os.kill(b.p.pid, signal.SIGCONT)
        except (OSError, UnboundLocalError): pass
        r.close()


def tonelen(port):
    """a step's sound as long as ever while a late input keeps the frame waiting: A (run-ahead) and B (lockstep)
    walk, C (lockstep, still) is slower (30 ms frames, theirs 20) and stops for 0.15 s now and then: A and B wait
    for its inputs in every frame, their frame syncs late (no wait there). The prediction's step sounds at the end
    of a frame, before the next frame's network wait: where only the program ends a tone (the MZ-800, the AY of
    the 128K and the CPC, POKEY) that wait must end it too (PLAT_TONES_DUE, core/platform.h), or it sounds to the
    next frame sync, a frame or a stop long. netsim times each tone (tonelen: timed, 15 ms or more past its
    time, the longest)"""
    build_ra()
    r = Relay(port + 84, RELAY_COUNTDOWN_S=2, RELAY_DELAY=3)
    try:
        a, b, c = Machine('A', port + 84, binary=NETSIM_RA), Machine('B', port + 84), Machine('C', port + 84, ms=30)
        code = host(a); join(b, code); join(c, code)
        start(a, (a, b, c))
        t0 = {m: [float(v) for v in m.get('tonelen').split(',')] for m in (a, b)}
        for n in range(28):                                 # about 8 s: each walks a direction for 0.3 s, then the next
            for i, m in enumerate((a, b)): m.cmd(f'mkeys {(DOWN, LEFT, RIGHT, UP)[(n + 2 * i) % 4]:x}')
            if n % 2:
                os.kill(c.p.pid, signal.SIGSTOP); time.sleep(0.15); os.kill(c.p.pid, signal.SIGCONT); time.sleep(0.15)
            else: time.sleep(0.3)
        for m in (a, b): m.cmd('mkeys 0')
        time.sleep(1.0)
        for m in (a, b):
            timed, long_, longest = [float(v) for v in m.get('tonelen').split(',')]
            timed, long_ = timed - t0[m][0], long_ - t0[m][1]
            st = [int(v) for v in m.get('steps').split(',')]
            print(f'  {m.name} ({"run-ahead" if m is a else "lockstep"}): {timed:.0f} tones, {long_:.0f} of them 15 ms '
                  f'or more too long, the longest {longest:.0f} ms (cut ones too); {st[1]} own steps sounded ahead', flush=True)
            assert timed >= 20, f'{m.name}: only {timed:.0f} tones'
            assert long_ * 10 <= timed, f'{m.name}: {long_:.0f} tones sounded on in a wait (the longest {longest:.0f} ms)'
                                                            # (a few: a frame late on a busy host, no wait in it: the tone
                                                            # ends in the next frame's sync, as always; the waits' gave 60 %)
        end_match((a, b, c))
        compare((a, b, c), 'the match')
    finally:
        try: os.kill(c.p.pid, signal.SIGCONT)
        except (OSError, UnboundLocalError): pass
        r.close()


def tones(port):
    """the menu's tone for a key the relay acts on in the lobby and the list (its next line answers the press),
    none for one it does not: UP on the list's first room, a joiner's arrows, SPACE in the countdown"""
    a, b = Machine('A', port), Machine('B', port)
    code = host(a)
    join(b, None, expect='OPEN ROOMS')
    wait(lambda: b.has('DM  1P'), 10, "B: A's room listed")
    n = lambda m: int(m.get('tones'))
    def tone(m, k, what, more=1):
        t = n(m)
        m.tap(k)
        if more: wait(lambda: n(m) == t + 1, 3, f'{m.name}: the tone for {what}')
        time.sleep(0.6)
        assert n(m) == t + more, f'{m.name}: {n(m) - t} tones for {what}'
    tone(b, UP, 'UP on the first room', 0)
    tone(b, DOWN, 'DOWN on the list')
    tone(b, UP, 'UP on the list')
    tone(b, DOWN, 'DOWN on the list')
    tone(b, DOWN, 'DOWN to A\'s room')
    tone(b, SPACE, 'SPACE: the room picked')
    wait(lambda: b.has('MACHINE 1 STARTS') and b.get('code') == code, 10, "B in A's room")
    time.sleep(0.5)
    for k, what in ((UP, 'UP'), (DOWN, 'DOWN'), (LEFT, 'LEFT'), (SPACE, 'SPACE')):
        tone(b, k, f"a joiner's {what}", 0)
    wait(lambda: a.has('SPACE START'), 5, 'A: SPACE START')
    tone(a, DOWN, "DOWN to B's row")
    tone(a, LEFT, 'LEFT: the removal armed')
    tone(a, UP, 'UP: disarmed, on MODE')
    tone(a, RIGHT, 'RIGHT: the mode')
    ta = n(a)                                              # (the countdown is 2 s: no waits between)
    a.tap(SPACE)
    wait(lambda: b.has('PRESS BREAK TO SIT OUT'), 5, 'B: the countdown')
    tb = n(b)
    b.tap(SPACE); time.sleep(0.3)                          # nothing (the count's lines come meanwhile)
    assert n(b) == tb, f'B: {n(b) - tb} tones for SPACE in the countdown'
    b.brk(True); time.sleep(0.15); b.brk(False)
    wait(lambda: b.has('YOU SIT OUT THIS MATCH'), 5, 'B: sitting out')
    wait(lambda: a.has('NOT ENOUGH PLAYERS'), 10, 'A: the start cancelled')
    assert (n(a), n(b)) == (ta + 1, tb + 1), f'tones for the start {n(a) - ta}, for SPACE and BREAK {n(b) - tb}'
    wait(lambda: b.has('MACHINE 1 STARTS'), 5, 'B: the lobby again')
    b.tap(UP)                                              # silent, then BREAK at once: the next room gives no
    b.brk(True); time.sleep(0.15); b.brk(False)            # tone for it as it opens
    wait(b.menu, 5, 'B: left for the title')
    b.setv('menu_net', 2); time.sleep(0.2)
    b.tap(SPACE)
    wait(lambda: b.has('TYPE THE ROOM CODE'), 5, 'B: the code entry')
    b.cmd(f'type {code}')
    wait(lambda: b.has('SPACE JOIN'), 5, 'B: the code typed')
    time.sleep(0.3); tb = n(b)
    b.tap(SPACE)
    wait(lambda: b.has('MACHINE 1 STARTS'), 10, "B back in A's room")
    time.sleep(0.6)
    assert n(b) == tb, f'B: {n(b) - tb} tones as the room opened (a press from before the leave)'
    wait(lambda: a.has('SPACE START'), 5, 'A: SPACE START again')
    a.tap(SPACE)                                           # keys that do nothing just before the start: FLAGS
    wait(lambda: b.has('MATCH STARTS IN 1'), 5, 'B: 1 s left')   # off and SETUP must not answer them
    time.sleep(0.9); ta, tb = n(a), n(b)
    a.keys(DOWN); b.keys(DOWN); time.sleep(0.05); a.keys(0); b.keys(0)
    wait(lambda: not a.title() and not b.title(), 6, 'the match started')
    time.sleep(0.3)
    assert (n(a), n(b)) == (ta, tb), f'tones for DOWN as the match started: A {n(a) - ta}, B {n(b) - tb}'


SCENARIOS = {'basic': basic, 'names': names, 'chosen': chosen, 'list': listed, 'pages': pages, 'sitout': sitout, 'cancel': cancel, 'away': away,
             'forfeit': forfeit, 'forfeithash': forfeithash, 'forfeithash_ra': forfeithash_ra, 'breakhold': breakhold, 'hostforfeit': hostforfeit, 'caps': caps, 'drift': drift, 'spacecaps': spacecaps, 'spaceafter': spaceafter, 'shorttap': shorttap, 'heldspace': heldspace, 'heldaway': heldaway, 'coalesce': coalesce, 'deaf': deaf, 'lost': lost, 'lost_match': lost_match, 'members': members, 'host': hostleave, 'four': four, 'full': full,
             'mismatch': mismatch, 'idle': idle, 'old_relay': old_relay,
             'gone_cut': gone_cut, 'gone_last': gone_last, 'gone_stall': gone_stall, 'gone_coop': gone_coop,
             'gone_ra': gone_ra, 'gone_p1': gone_p1, 'coop_switch': coop_switch, 'coop_switch_ra': coop_switch_ra,
             'guess_ra': guess_ra,
             'decided_break': decided_break, 'permanent': permanent, 'permhost': permhost,
             'aftermatch': aftermatch, 'delay8': delay8, 'tones': tones, 'predspan': predspan, 'stepsound': stepsound, 'stepsound8': stepsound8, 'linetap': linetap, 'localbar': localbar, 'listbar': listbar, 'owndrop': owndrop, 'ra_roundend': ra_roundend,
             'tonelen': tonelen}

# ---------------- the title's and the entries' keys ----------------

def name_entry(m):
    """m opens its name entry: the NAME row (the last, DOWN until there), SPACE"""
    wait(m.menu, 10, f'{m.name}: on the title')
    m.setv('menu_net', 1); time.sleep(0.2)
    for _ in range(8): m.tap(DOWN, 0.08)
    m.tap(SPACE)
    wait(lambda: m.has('TYPE YOUR NAME') and m.has('BREAK CANCEL'), 5, f'{m.name}: the name entry, BREAK CANCEL')


def entered(m): return m.rows[3].replace(' ', '')


def onpress(port):
    """with the network on, SPACE opens the code entry as it goes down, and the press held is no SPACE there;
    player 1 on key set B (netsim's stand-in for a joystick) opens it with its fire"""
    a, b = Machine('A', port), Machine('B', port)
    try:
        wait(a.menu, 10, 'A: on the title')
        a.setv('menu_net', 1); time.sleep(0.2)
        a.keys(SPACE)
        wait(lambda: a.has('CHOOSE A ROOM CODE'), 3, 'A: the code entry with SPACE still down')
        time.sleep(0.6)
        assert a.has('CHOOSE A ROOM CODE'), 'the held SPACE confirmed the code: ' + a.text()
        a.keys(0); time.sleep(0.4)
        assert a.has('CHOOSE A ROOM CODE'), 'SPACE let go confirmed the code: ' + a.text()
        a.tap(SPACE)
        wait(lambda: a.has('LEFT RIGHT MODE') or a.has('SPACE START'), 10, 'A: the lobby after a fresh SPACE')
        wait(b.menu, 10, 'B: on the title')
        b.setv('menu_net', 2); b.setv('input1', 2); time.sleep(0.2)
        b.cmd('keysb 10'); time.sleep(0.3); b.cmd('keysb 0')
        wait(lambda: b.has('TYPE THE ROOM CODE'), 5, "B: the code entry from player 1's fire")
        b.cmd(f'type {a.get("code")}')
        wait(lambda: b.has('SPACE JOIN'), 5, 'B: the code typed')
        b.cmd('keysb 10'); time.sleep(0.3); b.cmd('keysb 0')
        wait(lambda: b.has('MACHINE 1 STARTS'), 10, "B: joined with player 1's fire")
    finally:
        for m in (a, b): m.close()


def rename(port):
    """the name entry opens on the first blank, so letters typed append to the old name (digits typed too);
    BREAK puts the old name back"""
    a = Machine('A', port)
    try:
        assert set_name(a, 'ANNA') == 'ANNA'
        name_entry(a)
        assert entered(a) == 'ANNA----', entered(a)
        a.cmd('type XY')
        wait(lambda: entered(a) == 'ANNAXY--', 5, 'A: XY after ANNA')
        a.tap(SPACE)
        wait(a.menu, 5, 'A: back on the title')
        name_entry(a)
        a.cmd('type Z9')
        wait(lambda: entered(a) == 'ANNAXYZ9', 5, 'A: Z9 typed')
        a.brk(1)
        wait(a.menu, 5, 'A: BREAK, back on the title')
        a.brk(0)
        name_entry(a)
        assert entered(a) == 'ANNAXY--', 'BREAK kept the edit: ' + entered(a)
        a.brk(1); wait(a.menu, 5, 'A: BREAK again'); a.brk(0)
        host(a)
        wait(lambda: a.has('1 ANNAXY   PC'), 5, 'A: the name in the room')
    finally:
        a.close()


def partial(port):
    """the code entry: SPACE with one to three letters, and a digit, get the error tone and change nothing;
    BREAK cancels; UP with SPACE in one frame on the blank code hosts a random code (not the stepped A---)"""
    a = Machine('A', port)
    try:
        wait(a.menu, 10, 'A: on the title')
        a.setv('menu_net', 1); time.sleep(0.2)
        a.tap(SPACE)
        wait(lambda: a.has('CHOOSE A ROOM CODE') and a.has('BREAK CANCEL'), 5, 'A: the code entry')
        a.cmd('type AB')
        wait(lambda: a.get('code') == 'AB--', 5, 'A: AB typed')
        t = int(a.get('errtones'))
        a.tap(SPACE)
        wait(lambda: int(a.get('errtones')) == t + 1, 3, 'A: the tone for SPACE with two letters')
        assert a.has('CHOOSE A ROOM CODE') and a.get('code') == 'AB--', a.text()
        a.cmd('type 7')
        wait(lambda: int(a.get('errtones')) == t + 2, 3, 'A: the tone for a digit')
        time.sleep(0.3)
        assert a.has('CHOOSE A ROOM CODE') and a.get('code') == 'AB--', a.get('code')
        a.brk(1)
        wait(a.menu, 5, 'A: BREAK, back on the title')
        a.brk(0)
        time.sleep(0.3)
        a.tap(SPACE)
        wait(lambda: a.has('CHOOSE A ROOM CODE'), 5, 'A: the code entry again')
        a.keys(UP | SPACE); time.sleep(0.15); a.keys(0)     # one frame: SPACE confirms the blank code, before the step
        wait(lambda: a.has('LEFT RIGHT MODE') or a.has('SPACE START'), 10, 'A: hosting a random code')
        time.sleep(0.5)
        assert not a.has('TAKEN') and a.has(f'ROOM {a.get("code")}'), 'UP with SPACE sent a stepped code: ' + a.text()
    finally:
        a.close()


def enter(port):
    """RETURN/ENTER is SPACE in the entries and the lobby: A ends its name and its code with ENTER, B joins with
    ENTER; ENTER held from the code entry into the lobby is no press; a fresh ENTER starts the match"""
    a, b = Machine('A', port), Machine('B', port)
    try:
        name_entry(a)
        a.cmd('type ANNA')
        wait(lambda: entered(a) == 'ANNA----', 5, 'A: ANNA typed')
        a.cmd('ret 1'); wait(a.menu, 5, 'A: the name ended with ENTER'); a.cmd('ret 0')
        time.sleep(0.3)
        a.setv('menu_mode', 1)
        a.tap(SPACE)
        wait(lambda: a.has('CHOOSE A ROOM CODE'), 5, 'A: the code entry')
        a.cmd('ret 1')                                        # held until the match
        wait(lambda: a.has('LEFT RIGHT MODE') or a.has('SPACE START'), 10, 'A: hosting after ENTER')
        wait(lambda: a.has('1 ANNA     PC'), 5, 'A: the name in the room')
        code = a.get('code')
        wait(b.menu, 10, 'B: on the title')
        b.setv('menu_net', 2); time.sleep(0.2)
        b.tap(SPACE)
        wait(lambda: b.has('TYPE THE ROOM CODE'), 5, 'B: the code entry')
        b.cmd(f'type {code}')
        wait(lambda: b.has('SPACE JOIN'), 5, 'B: the code typed')
        b.cmd('ret 1'); time.sleep(0.15); b.cmd('ret 0')
        wait(lambda: b.has('MACHINE 1 STARTS'), 10, 'B: joined with ENTER')
        wait(lambda: a.has('SPACE START'), 10, 'A: SPACE START')
        time.sleep(1.2)
        assert a.title() and not a.has('BREAK CANCELS'), 'the ENTER held from the code entry started: ' + a.text()
        a.cmd('ret 0'); time.sleep(0.3)
        clear(a, b)
        a.cmd('ret 1'); time.sleep(0.15); a.cmd('ret 0')
        wait(lambda: not a.title() and not b.title(), 15, 'the match started with ENTER')
        end_match((a, b))
        compare((a, b), 'the match')
    finally:
        for m in (a, b): m.close()


SCENARIOS.update({'onpress': onpress, 'rename': rename, 'partial': partial, 'enter': enter})


if __name__ == '__main__':
    if sys.argv[1:] == ['--list']:                # every scenario's name (tools/ci/test_relay.sh runs them side by side)
        print('\n'.join(SCENARIOS)); sys.exit(0)
    names = sys.argv[1:] or list(SCENARIOS)
    unknown = [n for n in names if n not in SCENARIOS]
    if unknown: sys.exit(f'no such scenario: {" ".join(unknown)}')
    relay = Relay(PORT, RELAY_COUNTDOWN_S=2, RELAY_LIST_S=60)
    failed = []
    try:
        for n in names:
            print(f'== {n}', flush=True)
            t = time.monotonic()
            try:
                SCENARIOS[n](PORT)
                print(f'  passed ({time.monotonic() - t:.0f} s)', flush=True)
            except AssertionError as e:
                print(f'  FAILED: {e}', flush=True); failed.append(n)
                for m in LIVE:
                    print(f'  {m.name}: {m.st}\n' + ''.join(f'  {m.name} |{r:30}|{"*" if h else ""}\n' for r, h in zip(m.rows, m.hl))
                          + ''.join(f'    {x}\n' for x in m.log[-15:]), flush=True)
            for m in LIVE: m.close()
            LIVE.clear()
    finally:
        relay.close()
    print('all passed' if not failed else f'FAILED: {" ".join(failed)}')
    sys.exit(1 if failed else 0)
