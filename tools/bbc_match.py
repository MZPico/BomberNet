#!/usr/bin/env python3
"""Two BBC Masters (MAME's bbcm, headless, in real time), each with a Wi-Fi
modem on its RS423 port (tools/st_modem.py --listen: MAME's null modem and
bitbanger, -rs423 null_modem -bitb socket.127.0.0.1:PORT, a TCP client), play
a network match through the relay; every game frame's state hash (read from
memory by MAME's Lua) is compared, and the frames' work timed (a
BBC_NETTIME build: tools/build_bbc.py with CFLAGS_BBC=-DBBC_NETTIME).

  tools/bbc_match.py [seconds]             default 30
  LOCAL_HOST=2 LOCAL_JOIN=2 ...            local players per machine, as in tools/crossplay.py
  FORFEIT=1                                then the joiner leaves the match (ESCAPE held: its FORFEIT): it
                                           is in its lobby, in the room; the host sees its player gone, plays
                                           on and wins the match (its fire through the boxes): its lobby
  CUT=1                                    then the joiner's link is cut (its modem passes nothing more,
                                           silently, the call left open: a Wi-Fi gone dead): the joiner's match
                                           ends after 10 s of silence (CONNECTION LOST), the host sees its
                                           player gone (the relay's stall rule) and wins the match
  STALL=1                                  then the host's line stalls (bbc_cts_hold, a BBC_NETTIME build: as
                                           CTS held off): CONNECTION LOST, its hang-up cannot go out; the line
                                           back, the old call hung up before the new dial, a second match
  ST_MODEM_FW=stardot                      the modems answer the hang-up as stardot's firmware (tools/st_modem.py)
  RELAY=host:port                          the relay (default the local one, 127.0.0.1:$RELAY_PORT, 8765)
  BBC_BUILD=dir                            the build (default build/bbcnt, made with BBC_NETTIME)
  BBC_LINE_PORT=18900                      the two modems' listening ports: this one and the next (default
                                           $PORT + 50 under tools/ci/par.py, else 18900)
  MAME, BBC_ROMS, LLVM_MOS as for tools/bbc_test.py

The class BBC is also tools/crossplay.py's machine 'bbc'."""
import atexit, os, re, shutil, signal, subprocess, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import set_relay

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
MAME = os.environ.get('MAME', 'mame')
ROMS = os.environ.get('BBC_ROMS', os.path.expanduser('~/src/bbc-roms'))
SDK = os.environ.get('LLVM_MOS', os.path.expanduser('~/src/llvm-mos-dl/llvm-mos'))
HP = 16

# MAME's keyboard columns (its ioport fields); the harness's names for them
KEYS = {'SHIFT': ':COL0', 'ESCAPE': ':COL0', 'SPACE': ':COL2', 'RETURN': ':COL9',
        '←': ':COL9', '→': ':COL9', '↑': ':COL9', '↓': ':COL9'}
NAMES = {'fire': 'SPACE', 'walk': '→', 'right': '→', 'left': '←', 'up': '↑', 'down': '↓', 'break': 'ESCAPE'}
VARS = {'title_mode': 1, 'state_hash': 2, 'frame_no': 2, 'menu_net': 1, 'menu_mode': 1, 'menu_players': 1, 'menu_local': 1,
        'net_code': 4, 'net_active': 1, 'net_abort': 1, 'net_slot': 1, 'net_delay': 1, 'net_table': 4, 'net_total': 1,
        'lobby_lines': 8 * 31, 'lobby_hl': 1, 'players': 64, 's_state': 1, 'net_device': 1, 'bbc_modem_tx': 2,
        'bbc_modem_rx': 2, 'bbc_rs_lost': 2, 'bbc_cts_hold': 1, 'bbc_test': 18 + 512, 'map_layer': 1000, 'net_win_over': 1}
FAST = ('title_mode', 'state_hash', 'frame_no')    # every TV frame (the rest every 5th)

LUA = r'''
local sp = manager.machine.devices[":maincpu"].spaces["program"]
local ports = manager.machine.ioport.ports
local keys = {@KEYS@}
local vars = {@VARS@}
local n, pos, last_frame = 0, 0, -1
local log = io.open("@DIR@/frames.log", "a")
local function dump()
  local f = io.open("@DIR@/state.tmp", "w")
  for _, v in ipairs(vars) do
    local s = {}
    for i = 0, v[3] - 1 do s[#s + 1] = string.format("%02x", sp:read_u8(v[2] + i)) end
    f:write(v[1] .. " " .. table.concat(s) .. "\n")
  end
  f:write("tv " .. n .. "\n")
  f:write("pc " .. manager.machine.devices[":maincpu"].state["PC"].value .. "\n")
  f:close()
  os.rename("@DIR@/state.tmp", "@DIR@/state.txt")
end
emu.register_frame_done(function()
  n = n + 1
  if n == 1 then keys["SHIFT"]:set_value(1) end           -- SHIFT+BREAK: the disc's !BOOT
  if n == 100 then keys["SHIFT"]:clear_value() end
  local tm = sp:read_u8(@TITLE@)
  if tm == 0 then                                          -- a game frame: its number and the hash as it stands
    local fr = sp:read_u8(@FRAME@) | (sp:read_u8(@FRAME@ + 1) << 8)
    if fr ~= last_frame then
      last_frame = fr
      log:write(string.format("f %d %04x\n", fr, sp:read_u8(@HASH@) | (sp:read_u8(@HASH@ + 1) << 8)))
      log:flush()
    end
  else last_frame = -1 end
  if n % 5 == 0 then dump() end
  local c = io.open("@DIR@/cmd.txt", "r")
  if c then
    c:seek("set", pos)
    for l in c:lines() do
      pos = pos + #l + 1
      local a, b = l:match("^(%S+) ?(.*)$")
      if a == "down" then keys[b]:set_value(1)
      elseif a == "up" then keys[b]:clear_value()
      elseif a == "poke" then
        local addr, rest = b:match("^(%d+) (.*)$")
        local i = 0
        for x in rest:gmatch("%d+") do sp:write_u8(tonumber(addr) + i, tonumber(x)); i = i + 1 end
      elseif a == "snap" then manager.machine.video:snapshot()
      elseif a == "exit" then dump(); manager.machine:exit() end
    end
    c:close()
  end
end)
'''


def symbols(elf):
    nm = subprocess.run([f'{SDK}/bin/llvm-nm', elf], capture_output=True, text=True).stdout
    return {m.group(2): int(m.group(1), 16) for m in re.finditer(r'^([0-9a-f]+) \w (\S+)$', nm, re.M)}


def build(out, cflags='-DBBC_NETTIME'):
    """a network build (BBC_NETTIME: its frames timed) in out"""
    env = dict(os.environ, CFLAGS_BBC=(os.environ.get('CFLAGS_BBC', '') + ' ' + cflags).strip())
    r = subprocess.run(['nice', '-n', '19', sys.executable, os.path.join(ROOT, 'tools', 'build_bbc.py'), '--out', out],
                       capture_output=True, text=True, env=env)
    if r.returncode: sys.exit('the BBC build failed: ' + r.stdout[-2000:] + r.stderr[-2000:])


class BBC:
    """an instance of MAME's bbcm with the Wi-Fi modem on its RS423 port, in real time: its keys, its memory
    (read every TV frame or every fifth, written) through a Lua script and files in its folder"""
    kind = 'BBC'
    keys = NAMES

    def __init__(self, role, line_port=None, build_dir=None, relay=None):
        build_dir = build_dir or os.environ.get('BBC_BUILD') or os.path.join(ROOT, 'build', 'bbcnt')
        if not os.path.exists(os.path.join(build_dir, 'bomber.ssd')): build(build_dir)
        task = os.environ.get('TASK')                                   # (tools/ci/par.py: each task its own)
        self.dir = os.path.join(ROOT, 'build', 'bbc', f'match_{task + "_" if task else ""}{role}')   # (kept: its logs)
        shutil.rmtree(self.dir, ignore_errors=True); os.makedirs(self.dir)
        self.ssd = os.path.join(self.dir, 'bomber.ssd')
        shutil.copy(os.path.join(build_dir, 'bomber.ssd'), self.ssd)
        relay = relay or os.environ.get('RELAY', '127.0.0.1:' + os.environ.get('RELAY_PORT', '8765'))
        set_relay.main([self.ssd, relay])
        self.sym = symbols(os.path.join(build_dir, 'bomber.elf'))
        base = os.environ.get('BBC_LINE_PORT') or (int(os.environ['PORT']) + 50 if os.environ.get('PORT') else 18900)
        self.port = line_port or int(base) + (0 if role == 'host' else 1)
        self.role, self.flushes, self.read_to, self.cmd_n, self.state = role, [], 0, 0, {}
        open(os.path.join(self.dir, 'cmd.txt'), 'w').close()
        os.makedirs(os.path.join(self.dir, 'cfg'))
        open(os.path.join(self.dir, 'cfg', 'bbcm.cfg'), 'w').write(   # the null modem at 19200 baud, 8N1 (its defaults
            '<?xml version="1.0"?>\n<mameconfig version="10">\n    <system name="bbcm">\n        <input>\n'   # but the speed)
            '            <port tag=":rs423:null_modem:RS232_RXBAUD" type="CONFIG" mask="255" defvalue="7" value="9" />\n'
            '            <port tag=":rs423:null_modem:RS232_TXBAUD" type="CONFIG" mask="255" defvalue="7" value="9" />\n'
            '        </input>\n    </system>\n</mameconfig>\n')
        lua = (LUA.replace('@DIR@', self.dir).replace('@TITLE@', str(self.sym['title_mode']))
               .replace('@FRAME@', str(self.sym['frame_no'])).replace('@HASH@', str(self.sym['state_hash']))
               .replace('@KEYS@', ', '.join(f'["{k}"] = ports["{p}"].fields["{k}"]' for k, p in KEYS.items()))
               .replace('@VARS@', ', '.join(f'{{"{v}", {self.sym[v]}, {k}}}' for v, k in VARS.items() if v in self.sym)))
        open(os.path.join(self.dir, 'net.lua'), 'w').write(lua)
        self.modem_log = os.path.join(self.dir, 'modem.log')
        self.modem = subprocess.Popen(['nice', '-n', '19', sys.executable, os.path.join(ROOT, 'tools', 'st_modem.py'),
                                       '--listen', f'127.0.0.1:{self.port}', '--log', self.modem_log]
                                      + (['--trace'] if os.environ.get('BBC_MODEM_TRACE') else []))
        t = time.time()
        while time.time() - t < 10 and 'listening' not in (open(self.modem_log).read() if os.path.exists(self.modem_log) else ''):
            time.sleep(0.1)
        env = dict(os.environ, SDL_VIDEODRIVER='dummy', SDL_AUDIODRIVER='dummy')
        env.pop('WAYLAND_DISPLAY', None); env.pop('DISPLAY', None)
        self.p = subprocess.Popen(['nice', '-n', '19', MAME, 'bbcm', '-rompath', ROMS, '-flop1', self.ssd,
                                   '-rs423', 'null_modem', '-bitb', f'socket.127.0.0.1:{self.port}',
                                   '-video', 'none', '-sound', 'none', '-skip_gameinfo', '-seconds_to_run', '36000',
                                   '-nvram_directory', os.path.join(self.dir, 'nvram'), '-cfg_directory', os.path.join(self.dir, 'cfg'),
                                   '-snapshot_directory', os.path.join(self.dir, 'snap'), '-snapsize', '640x512',
                                   '-autoboot_script', os.path.join(self.dir, 'net.lua')],
                                  stdout=open(os.path.join(self.dir, 'mame.log'), 'w'), stderr=subprocess.STDOUT, env=env, cwd=self.dir)
        atexit.register(self.close)              # (a harness that stops on an error, or is stopped: no emulator left
        if signal.getsignal(signal.SIGTERM) == signal.SIG_DFL:                                         # running)
            signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))
        t = time.time()
        while time.time() - t < 120 and self.read().get('net_device', b'\0')[0] != 3: time.sleep(0.5)
        if self.r8('net_device') != 3:
            self.close()
            sys.exit(f'the {role} BBC found no modem (net_device {self.r8("net_device")}; {self.dir}/mame.log, modem.log)')

    # ---- memory ----
    def read(self):
        try:
            st = {}
            for l in open(os.path.join(self.dir, 'state.txt')):
                k, _, v = l.strip().partition(' ')
                st[k] = bytes.fromhex(v) if k not in ('tv', 'pc') else int(v)
            self.state = st
        except (FileNotFoundError, ValueError): pass
        return self.state

    def rd(self, n, k=1): return self.state.get(n.lstrip('_'), bytes(k))[:k]
    def r8(self, n): return self.rd(n)[0] if self.rd(n) else 0
    def r16(self, n): return int.from_bytes(self.rd(n, 2).ljust(2, b'\0'), 'little')

    def cmd(self, line):
        with open(os.path.join(self.dir, 'cmd.txt'), 'a') as f: f.write(line + '\n')

    def wr(self, n, bs): self.cmd(f'poke {self.sym[n.lstrip("_")]} ' + ' '.join(str(b) for b in bs))
    def press(self, k): self.cmd(f'down {self.keys.get(k, k)}')
    def release(self, k): self.cmd(f'up {self.keys.get(k, k)}')
    def tap(self, k, secs=0.25): self.press(k); time.sleep(secs); self.release(k); time.sleep(secs)
    def snap(self): self.cmd('snap')

    def new_frames(self):
        """(frame, hash) of the game frames logged since the last call"""
        try:
            with open(os.path.join(self.dir, 'frames.log'), 'rb') as f:
                f.seek(self.read_to); data = f.read()
        except FileNotFoundError: return []
        end = data.rfind(b'\n') + 1
        self.read_to += end
        out = []
        for l in data[:end].decode().split('\n'):
            p = l.split()
            if len(p) == 3 and p[0] == 'f': out.append((int(p[1]), int(p[2], 16)))
        return out

    def tv_frame(self):                       # (tools/crossplay.py: real time, the state read again)
        time.sleep(0.02); self.read(); self.flushes += [x for x in self.new_frames()]

    def timing(self):
        """the BBC_NETTIME figures: late, n, flush (unused), work (us), longest (1/4 ms), the histogram"""
        t = self.rd('bbc_test', 18 + 512)
        hist = [t[18 + 2 * i] | t[19 + 2 * i] << 8 for i in range(256)] if len(t) >= 530 else [0] * 256
        def pct(p):
            total, acc = sum(hist), 0
            for i, h in enumerate(hist):
                acc += h
                if acc * 100 >= total * p: return (i + 0.5) * 0.256
            return 0
        return {'late': t[4] | t[5] << 8, 'n': t[6] | t[7] << 8, 'work': int.from_bytes(t[12:16], 'little'),
                'longest': t[16] | t[17] << 8, 'median': pct(50), 'p90': pct(90), 'p99': pct(99)}

    def close(self):
        for p in (self.p, self.modem):
            if p.poll() is None: p.send_signal(signal.SIGTERM)
        for p in (self.p, self.modem):
            try: p.wait(3)
            except subprocess.TimeoutExpired: p.kill(); p.wait()

    def cut(self):
        """the link cut, silently: the modem passes nothing more either way (SIGUSR1), its call left open, as a
        Wi-Fi gone dead (killing it instead would close MAME's bitbanger socket, which stalls MAME)"""
        self.modem.send_signal(signal.SIGUSR1)


def is_code(c): return len(c) == 4 and all(65 <= x <= 90 for x in c)


def until(cond, secs, step=0.25, *ms):
    t = time.time()
    while time.time() - t < secs:
        for m in ms: m.read()
        if cond(): return True
        time.sleep(step)
    for m in ms: m.read()
    return cond()


def lines(m):
    ls = m.rd('lobby_lines', 8 * 31)
    return [ls[i * 31:(i + 1) * 31].split(b'\0')[0].decode('latin-1') for i in range(8)]


def meet(host, join, LOCAL_H, LOCAL_J):
    """the host opens a room (a random code), the joiner joins it, the host starts: the match on"""
    host.wr('menu_mode', [1]); host.wr('menu_net', [1]); host.wr('menu_local', [LOCAL_H])   # (the menu as crossplay.py
    time.sleep(0.3)                                                                              # sets it)
    host.tap('fire'); time.sleep(1); host.tap('RETURN')   # the code entry, then RETURN (blank): a random code (RETURN,
                                                          # not SPACE: with key set B in use key set A fires with COPY)
    if not until(lambda: is_code(host.rd('net_code', 4)) and host.r8('s_state') >= 2, 40, 0.25, host):
        sys.exit(f'host: no room (code {host.rd("net_code", 4)}, s_state {host.r8("s_state")})')
    code = host.rd('net_code', 4); print(f'host room {code.decode()}', flush=True)
    join.wr('menu_net', [2]); join.wr('menu_local', [LOCAL_J]); time.sleep(0.3)
    join.tap('fire')                                      # the code entry: blank, the code poked into it
    if not until(lambda: join.rd('net_code', 4) == b'----', 20, 0.25, join): sys.exit(f'join: no code entry ({join.rd("net_code", 4)})')
    join.wr('net_code', code)
    if not until(lambda: join.rd('net_code', 4) == code, 5, 0.1, join): sys.exit(f'join: the code not taken ({join.rd("net_code", 4)})')
    for _ in range(5):                                    # RETURN: join (again if a tap went unseen)
        join.tap('RETURN', 0.3)
        if until(lambda: join.r8('s_state') >= 2 and join.rd('net_code', 4) == code, 15, 0.25, join): break
    else:
        ls = join.rd('lobby_lines', 8 * 31)
        join.snap(); time.sleep(0.5)
        sys.exit(f'join: not in the room (s_state {join.r8("s_state")}, the lines '
                 + ' | '.join(ls[i * 31:(i + 1) * 31].split(b'\0')[0].decode('latin-1').strip() for i in range(8)) + f'; {join.dir}/snap)')
    print(f'join in room {code.decode()}, slot {join.r8("net_slot")}', flush=True)
    time.sleep(2)
    for _ in range(12):                                   # the host starts (SPACE once both are in); the relay counts down
        if host.r8('title_mode'): host.tap('fire')
        if until(lambda: host.r8('title_mode') == 0 and join.r8('title_mode') == 0, 8, 0.25, host, join): break
    else: sys.exit('the match did not start')
    print(f'in game: delay host {host.r8("net_delay")} join {join.r8("net_delay")}, seats {host.rd("net_table", 4).hex()}', flush=True)


def play(host, join, SECS):
    """SECS of the match (walking at first), every hash bucket compared; True: it held"""
    both = (host, join)
    for m in both: m.press('walk')
    hashes = {id(m): {} for m in both}
    f0 = [m.r16('frame_no') for m in both]
    t0 = time.time()
    while time.time() - t0 < SECS and all(m.r8('title_mode') == 0 for m in both):
        time.sleep(0.5)
        for m in both:
            m.read()
            for f, h in m.new_frames():
                if f % HP: hashes[id(m)][f // HP * HP] = h
        if time.time() - t0 > 6:
            for m in both: m.release('walk')
    secs = time.time() - t0
    for m in both: m.release('walk')
    early = [name for name, m in (('host', host), ('join', join)) if m.r8('title_mode') != 0]   # (a match must not end
    for m in both:                                                                                # before its time)
        for f, h in m.new_frames():
            if f % HP: hashes[id(m)][f // HP * HP] = h
    hh, jh = hashes[id(host)], hashes[id(join)]
    common = sorted(set(hh) & set(jh))
    mism = [f for f in common if hh[f] != jh[f]]
    for name, m, f in (('host', host, f0[0]), ('join', join, f0[1])):
        t = m.timing()
        frames = m.r16('frame_no') - f
        print(f'{name}: {frames} game frames in {secs:.0f} s ({frames / secs:.1f} a second, 16.7 at full speed); '
              f'work median {t["median"]:.1f} ms, 90th {t["p90"]:.1f}, 99th {t["p99"]:.1f}, '
              f'mean {t["work"] / max(t["n"], 1) / 1000:.1f} (the network\'s waits included), '
              f'longest {t["longest"] * 0.256:.1f} ms, {t["late"]} of {t["n"]} over 60 ms; '
              f'modem {m.r16("bbc_modem_tx")} bytes out, {m.r16("bbc_modem_rx")} in, lost {m.rd("bbc_rs_lost", 2)[0]} (ring full) {m.rd("bbc_rs_lost", 2)[1]} (overrun); abort {m.r8("net_abort")}', flush=True)
    print(f'{len(common)} hashed frames compared, {len(mism)} mismatches' + (f' (first at {mism[0]})' if mism else ''), flush=True)
    if early: print(f'the match ended early, after {secs:.0f} of {SECS} s, on the {" and the ".join(early)}', flush=True)
    lost = [m.rd('bbc_rs_lost', 2) for m in both]
    if any(any(x) for x in lost): print(f'bytes lost on the line (ring full, overrun): host {tuple(lost[0])}, join {tuple(lost[1])}', flush=True)
    return (not early and not any(any(x) for x in lost) and bool(common) and not mism and not any(m.r8('net_abort') for m in both)
            and len(common) >= SECS / 4)   # (a quarter of full speed at least: a starved emulator slows, it must not stop)


if __name__ == '__main__':
    SECS = int(sys.argv[1]) if len(sys.argv) > 1 else 30
    LOCAL_H, LOCAL_J = int(os.environ.get('LOCAL_HOST', 1)), int(os.environ.get('LOCAL_JOIN', 1))
    host = BBC('host')
    try: join = BBC('join')
    except SystemExit: host.close(); raise
    both = (host, join)
    ok = True
    try:
        meet(host, join, LOCAL_H, LOCAL_J)
        ok = play(host, join, SECS)
        if os.environ.get('STALL'):
            # the host's line stalled (BBC_NETTIME's bbc_cts_hold: as CTS held off, nothing goes out; MAME's null
            # modem has no CTS of its own to drop): its send gives up after 2 s, the link lost, CONNECTION LOST;
            # its hang-up cannot go out either (bounded), the modem stays in its call. The line back, a new room:
            # the hang-up then, the dial, a second match
            t1 = time.time()
            host.wr('bbc_cts_hold', [1])
            hl = until(lambda: host.r8('s_state') <= 1, 60, 0.25, host)
            print(f'stall: the host {"lost its link after %.1f s (CONNECTION LOST)" % (time.time() - t1) if hl else "did NOT lose its link"}', flush=True)
            time.sleep(8)                                    # (its hang-up tried and given up meanwhile)
            up = 'hung up' not in open(host.modem_log).read().split('dial ')[-1]
            print(f'stall: the hang-up {"could not go out: the call still up" if up else "went out (unexpected)"}', flush=True)
            host.wr('bbc_cts_hold', [0]); time.sleep(0.5)
            host.tap('fire'); time.sleep(1)                   # (CONNECTION LOST / PRESS FIRE)
            for _ in range(40):                              # the joiner wins the match (alone), its lobby; then leaves
                if join.r8('title_mode') == 1 and join.r8('s_state') >= 2: break
                join.tap('fire', 0.3); join.read()
            join.press('break'); time.sleep(0.6); join.release('break')
            jt = until(lambda: join.r8('s_state') <= 1, 20, 0.25, join)
            print(f'stall: the joiner {"back on the title" if jt else "NOT back on the title"} (title_mode {join.r8("title_mode")}, '
                  f's_state {join.r8("s_state")}, the lines ' + ' | '.join(x.strip() for x in lines(join) if x.strip()) + ')', flush=True)
            meet(host, join, LOCAL_H, LOCAL_J)
            log = [l.strip().split(' ', 1)[1] for l in open(host.modem_log) if ' ' in l and ('dial ' in l or 'hung up' in l or "'ATDT" in l)]
            dials = [i for i, l in enumerate(log) if l.startswith("command 'ATDT")]
            hung = len(dials) >= 2 and any(l.startswith('hung up') for l in log[dials[-2]:dials[-1]])   # (no dial within a call)
            print(f'stall: the old call {"ended before the new dial" if hung else "NOT ended before the new dial"}: '
                  + ' / '.join(log[dials[-2]:] if len(dials) >= 2 else log), flush=True)
            ok = ok and hl and up and jt and hung and play(host, join, 15)
        if os.environ.get('FORFEIT') or os.environ.get('CUT'):
            def gone(m):                                        # the players m holds gone (core: input INPUT_NONE)
                p = m.rd('players', 64)
                return sum(1 << i for i in range(4) if p[i * 16] and p[i * 16 + 1] == 0)
            jslot = join.r8('net_slot')
            t1 = time.time()
            if os.environ.get('FORFEIT'):
                join.press('break'); time.sleep(1.2); join.release('break')   # ESCAPE held: the FORFEIT, then the lobby
                what = 'forfeit'
                jok = until(lambda: join.r8('title_mode') == 1 and join.r8('s_state') >= 2, 20, 0.25, join)
                print(f'forfeit: the joiner {"in its lobby, in the room" if jok else "NOT in its lobby"} '
                      f'(title_mode {join.r8("title_mode")}, s_state {join.r8("s_state")}, abort {join.r8("net_abort")})', flush=True)
            else:
                join.cut(); what = 'cut link'
                def lost():
                    if os.environ.get('BBC_TRACE'): print('  join', join.state.get('tv'), hex(join.state.get('pc', 0)), join.r16('frame_no'), join.r8('net_abort'), flush=True)
                    return join.r8('s_state') <= 1             # out of the room (core/bomber.c: CONNECTION LOST, the
                jok = until(lost, 90, 0.5, join)                  # room left; net_abort cleared by then)
                print(f'cut link: the joiner {"CONNECTION LOST after %.1f s" % (time.time() - t1) if jok else "never lost the connection"} '
                      f'(s_state {join.r8("s_state")})', flush=True)
                time.sleep(1); join.snap()                         # (its screen: build/bbc/match_join/snap)
            hok = until(lambda: gone(host) & (1 << jslot) and host.r8('title_mode') == 0, 30, 0.25, host)
            t2 = time.time()                                               # the host plays the match out: the survivor wins
            for _ in range(40):                                            # the round (its box waits for a fire) and then the
                host.tap('fire', 0.3)                                      # match, at the next round's start (one player
                if until(lambda: host.r8('title_mode') == 1 and host.r8('s_state') >= 2, 3, 0.5, host): break   # left)
            on = not host.r8('net_abort') and host.r8('title_mode') == 1 and host.r8('s_state') >= 2
            host.snap(); time.sleep(1)                                     # (build/bbc/match_host/snap)
            print(f'{what}: the host {"sees the joiner gone after %.1f s" % (t2 - t1) if hok else "does NOT see the joiner gone"} '
                  f'and {"wins the match, in its lobby" if on else "does NOT end the match"} (gone {gone(host):04b}, s_state {host.r8("s_state")})', flush=True)
            ok = ok and jok and hok and on
        sys.exit(0 if ok else 1)
    finally:
        for m in both: m.close()
