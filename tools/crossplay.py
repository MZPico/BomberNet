#!/usr/bin/env python3
"""Different machines in one lasting room (docs/rooms-design.md): a Sharp
MZ-800, a ZX Spectrum, an Amstrad CPC, a Commodore 64, an Amiga, an Atari ST, a BBC Master,
an MSX, a PC, the browser, any two to four of them.

The MZ runs in mz800emu with its MZPico card emulated (JSON-lines TCP to the
relay), the Spectrum in tools/zxemu.py with a Spectranet and the CPC in
tools/cpcemu.py with an M4 board (both WebSocket to the relay). They go
through the same relay and meet in one room; the driver advances them side
by side, one TV frame each in turn, and compares their state hashes. The
C64 runs in VICE with a WiC64 (tools/vice.py), in real time on its own: its
TV frame is 20 ms of waiting, and it stands still while it is read.

  tools/crossplay.py [steps] [host] [joiner ...]   machines: mz, zx, cpc, esp, next, c64, amiga, st, pc, web, bbc, apple2, picopad, msx; default mz zx
                                               (esp: build/zx128, an eLeMeNt with its ESP-01;
                                                next: the same build on a ZX Spectrum Next)
                                               (the second argument alone: mz or zx hosts the other)
  The host opens the room (its code entry left blank: a random code), the
  joiners type the code (or take the room from the list), the host starts,
  and the machines' state hashes are compared over steps frames.
  LOCAL_HOST=2 LOCAL_JOIN=1             local players per machine (the relay seats them)
  MATCHES=3                             matches in a row, each played to its end (every player but one bombs
                                        itself, the one left pushes into its corner's wall), the hashes compared
                                        in each (one player per machine)
  LEAVE=1                               (with MATCHES) after the first match the last joiner leaves the room
                                        (BREAK in the lobby) and joins it again for the next
  LIST=mz                               that joiner (mz, zx or cpc) takes the room from the list of open rooms
                                        (its code entry left blank) instead of typing the code
  CUT_AT=150                            the last joiner (mz, zx, cpc or picopad) stops at its game frame 150, its
                                        connection open, as a machine whose link died: the relay marks it gone,
                                        its players die in the same frame on the others, which play the match
                                        out to a result (one match)
  APPLE2_FUJINET=pc FUJINET_PC=...     the Apple IIs on the real FujiNet-PC (fujinet-firmware's APPLE build, its binary)
                                        instead of tools/apple2/fakefn.py
  FORFEIT_AT=150                        the last joiner leaves the match at its game frame 150 (BREAK: a forfeit,
                                        its BYE to the relay), running on in the lobby; its players die in one frame
                                        on the others, which play the match out (one match)
  GONE_TRACE=1                          print each change of the players a machine holds gone (machines read
                                        from memory). The MZ-800 in mz800emu runs far below real time in a room of
                                        three playing a match out: the relay's 6 s stall rule marks it gone (also
                                        on main); CUT_AT with three machines: cpc zx zx
  RELAY_PORT=18810 RELAY_TCP_PORT=18811 the relay's ports, if not 8765 and 8766
  MODE=0                                co-op (default 1, deathmatch)
  GAP=100                               the C64 stops polling the network for 5 s at game frame 100
  C64_NET=uci                           the C64 on an Ultimate's network (else a WiC64)
  STALL=8:25                            (the walk) the last joiner stands still for 8 TV frames in every 25: the others
                                        wait for its inputs
  TONELEN=1                             (the walk) how long an MZ-800's step tones sound: its 8253 gate (mz_tone_on, the
                                        step's RATIO) read after every TV frame; a tone seen in two TV frames or more
                                        sounded 20 ms or more (the step's is 13 ms): fails on any (TONE_FRAMES_MAX=1).
                                        Every machine walks round (right, down, left, up: 40 TV frames each), the
                                        host first stalled with STALL then
Needs the local relay (relay/relay.py) on 8765 (WebSocket) and 8766 (TCP),
and the machines' builds (build/c, build/zx, build/cpc, ...).
"""
import base64, os, subprocess, sys, time
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
WS_PORT = int(os.environ.get('RELAY_PORT', 8765))            # the relay's WebSocket port
TCP_PORT = os.environ.get('RELAY_TCP_PORT', '8766')           # its TCP port (the MZ-800's emulated card)
if TCP_PORT != '8766' and 'MZ800EMU_CFG' not in os.environ:   # the MZ's relay: a config of its own
    _cfg = os.path.join(HERE, '..', 'build', f'emucfg_net_{TCP_PORT}')
    os.makedirs(_cfg, exist_ok=True)
    open(os.path.join(_cfg, 'mz800emu.ini'), 'w').write(open(os.path.join(HERE, 'ci', 'emucfg_net', 'mz800emu.ini')).read()
                                                        .replace('127.0.0.1:8766', f'127.0.0.1:{TCP_PORT}'))
    os.environ['MZ800EMU_CFG'] = _cfg
os.environ.setdefault('MZ800EMU_CFG', os.path.join(HERE, '..', 'build', 'emucfg_net'))
from emu import Emu, sym_from_map
from zxemu import ZX
from cpcemu import CPC
from vice import Vice
import set_relay

N = int(sys.argv[1]) if len(sys.argv) > 1 else 80
HOST = sys.argv[2] if len(sys.argv) > 2 else 'mz'
JOINS = sys.argv[3:] or ['zx' if HOST == 'mz' else 'mz']
JOIN = JOINS[0]
HP = 16
TAP = 24         # TV frames a key is held or released: the Spectrum's title runs at 6 TV frames a frame
NAMES = ('_flush_screen', '_flush_again', '_title_mode', '_state_hash', '_frame_no', '_menu_net', '_menu_mode', '_menu_players',
         '_menu_local', '_net_code', '_net_active', '_net_abort', '_net_slot', '_net_delay', '_net_table', '_net_total',
         '_map_layer', '_players', '_lobby_lines', '_lobby_hl')


class MZ:
    """mz800emu, driven one TV frame at a time."""
    kind = 'MZ'
    keys = {'fire': 'SPACE', 'walk': 'LEFT', 'up': 'UP', 'down': 'DOWN', 'left': 'LEFT', 'right': 'RIGHT', 'break': 'BREAK'}

    def __init__(self):
        self.S = {n: sym_from_map('build/c/bomber.map', n) for n in NAMES}
        self.e = Emu(); self.e.load_mzf('build/c/bomber.mzf')
        self.e.run_until(self.S['_flush_screen'])       # the program is running

    def rd(self, n, k=1): return base64.b64decode(self.e.mem(self.S[n], k)['data_b64'])
    def r8(self, n): return self.rd(n)[0]
    def r16(self, n): b = self.rd(n, 2); return b[0] | b[1] << 8
    def wr(self, n, bs): self.e.call('mem_write', {'addr': self.S[n], 'data_hex': bytes(bs).hex()})
    def tv_frame(self): self.e.data('run', {'frames': 1})
    def press(self, k): self.e.press(self.keys.get(k, k))
    def release(self, k): self.e.release(self.keys.get(k, k))
    def close(self): self.e.close()
    def flush_frame(self): return self.r8('_title_mode') == 0
    def step_tone_on(self):                         # (TONELEN) the gate on with a step's RATIO (core/player.c step_tone)
        if not hasattr(self, 'TONE_ON'): self.TONE_ON = sym_from_map('build/c/bomber.map', '_mz_tone_on')
        on = base64.b64decode(self.e.mem(self.TONE_ON, 1)['data_b64'])[0]
        r = base64.b64decode(self.e.mem(0x11a1, 2)['data_b64'])
        return on and r[0] == 0x0a and r[1] in (2, 3)


class Spectrum:
    """tools/zxemu.py with a Spectranet, driven one TV frame at a time."""
    kind = 'ZX'
    keys = {'fire': ('SPACE',), 'walk': ('P',), 'up': ('Q',), 'down': ('A',), 'left': ('O',), 'right': ('P',),
            'break': ('CAPS SHIFT', 'SPACE')}

    build = 'build/zx'

    def __init__(self):
        self.S = {n: sym_from_map(self.build + '/bomber.map', n) for n in NAMES}
        if self.kind in ('ESP', 'NEXT'):
            self.z = ZX(esp01='next' if self.kind == 'NEXT' else True, bank6=self.build + '/bank6', relay=('127.0.0.1', WS_PORT))
        else:
            self.z = ZX(spectranet=True, relay=('127.0.0.1', WS_PORT))
        self.z.load(self.build + '/bomber')
        self.z.set_breakpoint(self.S['_flush_screen'])
        self.flushes = []                                # (frame_no, state_hash) at each flush
        # the match's end: after run_game's call of run_match, where its net_abort is the reason (run_game
        # clears it then: at turbo within one TV frame's run, unseen by the checks between frames)
        t = sym_from_map(self.build + '/bomber.map', '_run_match'); b = open(self.build + '/bomber', 'rb').read()
        i = b.find(bytes([0xcd, t & 0xff, t >> 8]))
        self.match_ret = 24000 + i + 3 if i >= 0 else None
        if self.match_ret: self.z.set_breakpoint(self.match_ret)
        self.end_reason = None                           # (net_abort, frame_no) at the match's end

    # the game's variables are in page 0 (a 128K may stand in bank 6 at a frame's end)
    def r8(self, n): return self.z.read(self.S[n], 1, page=0)[0]
    def r16(self, n): return int.from_bytes(self.z.read(self.S[n], 2, page=0), 'little')
    def rd(self, n, k=1): return self.z.read(self.S[n], k, page=0)
    def wr(self, n, bs): self.z.poke(self.S[n], bytes(bs), page=0)
    def tv_frame(self):
        end = (int(self.z.now()) // self.z.FL + 1) * self.z.FL   # the TV frame's end in real time (at turbo a TV
        while self.z.now() < end:                                # frame is several of the package's frames)
            pc = self.z.step()
            if pc == self.S['_flush_screen'] and self.r8('_title_mode') == 0 and not self.r8('_flush_again'):
                self.flushes.append((self.r16('_frame_no'), self.r16('_state_hash')))
            elif pc is not None and pc == self.match_ret and self.r8('_net_active') and self.end_reason is None:
                self.end_reason = (self.r8('_net_abort'), self.r16('_frame_no'))
                print(f'{self.kind}: the match ended at its frame {self.end_reason[1]}, net_abort {self.end_reason[0]}', flush=True)
    def press(self, k): self.z.press(*self.keys.get(k, (k,)))
    def release(self, k): self.z.release(*self.keys.get(k, (k,)))
    def close(self): pass


class Element(Spectrum):
    """The 128K build with its ESP-01 driver, on an emulated eLeMeNt ZX."""
    kind = 'ESP'
    build = os.environ.get('ZX128_BUILD', 'build/zx128')


class Next(Element):
    """The same build on an emulated ZX Spectrum Next with its ESP."""
    kind = 'NEXT'


class Amstrad:
    """tools/cpcemu.py with an M4 board, driven one TV frame at a time."""
    kind = 'CPC'
    keys = {'fire': 'SPACE', 'walk': 'RIGHT', 'up': 'UP', 'down': 'DOWN', 'left': 'LEFT', 'right': 'RIGHT', 'break': 'ESC'}

    def __init__(self):
        self.S = {n: sym_from_map('build/cpc/bomber.map', n) for n in NAMES}
        self.c = CPC(m4=True, relay=('127.0.0.1', WS_PORT)); self.c.load('build/cpc/bomber.cpc')
        self.c.set_breakpoint(self.S['_flush_screen'])
        self.flushes = []

    def r8(self, n): return self.c.read8(self.S[n])
    def r16(self, n): return self.c.read16(self.S[n])
    def rd(self, n, k=1): return self.c.read(self.S[n], k)
    def wr(self, n, bs): self.c.poke(self.S[n], bytes(bs))
    def tv_frame(self):
        start = self.c.frame_count
        while self.c.frame_count == start:
            if self.c.step() == self.S['_flush_screen'] and self.r8('_title_mode') == 0 and not self.r8('_flush_again'):
                self.flushes.append((self.r16('_frame_no'), self.r16('_state_hash')))
    def press(self, k): self.c.press(self.keys.get(k, k))
    def release(self, k): self.c.release(self.keys.get(k, k))
    def close(self): pass


class Commodore:
    """VICE with a WiC64 (tools/vice.py), running in real time; a copy of
    build/c64/bomber.prg pointed at the local relay (tools/set_relay.py)."""
    kind = 'C64'
    keys = {'fire': ('SPACE',), 'walk': ('CRSR_RIGHT',), 'right': ('CRSR_RIGHT',), 'down': ('CRSR_DOWN',),
            'left': ('LSHIFT', 'CRSR_RIGHT'), 'up': ('LSHIFT', 'CRSR_DOWN'), 'break': ('RUNSTOP',)}   # (plat_c64.c's key set A)

    def __init__(self):
        build = os.environ.get('C64_BUILD', 'build/c64')
        out = build + '/net'; os.makedirs(out, exist_ok=True)
        for ext in ('', '.elf'):
            open(f'{out}/bomber.prg{ext}', 'wb').write(open(f'{build}/bomber.prg{ext}', 'rb').read())
        set_relay.main([f'{out}/bomber.prg', f'127.0.0.1:{WS_PORT}'])
        uci = os.environ.get('C64_NET') == 'uci'                    # the Ultimate's network, else a WiC64
        self.v = Vice(f'{out}/bomber.prg', wic64=not uci, uci=uci, log=f'{out}/vice.log')
        self.v.run()

    def rd(self, n, k=1): return self.v.mem(n.lstrip('_'), k)
    def r8(self, n): return self.rd(n)[0]
    def r16(self, n): return int.from_bytes(self.rd(n, 2), 'little')
    def wr(self, n, bs): self.v.poke(n.lstrip('_'), bytes(bs))
    def tv_frame(self): self.v.run(0.02)
    def press(self, k):
        for x in self.keys.get(k, (k,)): self.v.key(x, 1)
    def release(self, k):
        for x in reversed(self.keys.get(k, (k,))): self.v.key(x, 0)
    def close(self): self.v.close()

    def gap(self, secs, *others):
        """the game stops polling the network for secs (as between stages).
        A C64_NETTIME build waits in its next frame sync (c64_gap, poked:
        no PC tricks through the monitor, which can stop the CPU inside an
        interrupt handler); the others run on, their input lines arrive
        meanwhile."""
        if 'c64_gap' not in self.v.sym: sys.exit('GAP needs a C64_NETTIME build (C64_BUILD=build/c64nt)')
        self.v.poke('c64_gap', [min(250, secs * 50)]); self.v.run()
        t = time.monotonic()
        while time.monotonic() - t < secs + 1: run(1, *others)

    def reset_net(self):
        """the counters from the game's start on (a C64_NETTIME build)"""
        if 'c64_frames' in self.v.sym:
            self.v.poke('c64_frames', bytes(12)); self.f0 = self.r16('_frame_no')
            self.c0 = int.from_bytes(self.v.mem('eng_cmds', 4), 'little') if 'eng_cmds' in self.v.sym else 0

    def report(self, frames):
        """the WiC64's commands and the frames' time (a C64_NETTIME build): per game frame"""
        if 'c64_frames' not in self.v.sym: return
        frames -= self.f0
        c = int.from_bytes(self.v.mem('eng_cmds', 4), 'little') if 'eng_cmds' in self.v.sym else 0
        cmds, flags = (c & 0xffff) - (self.c0 & 0xffff), (c >> 16) - (self.c0 >> 16)
        d = self.v.mem('c64_frames', 12)
        busy, idle = int.from_bytes(d[0:4], 'little'), int.from_bytes(d[4:8], 'little')
        n, late = d[8] | d[9] << 8, d[10] | d[11] << 8
        print(f'C64 WiC64 ({frames} frames): {cmds / frames:.2f} commands, {flags / frames:.1f} FLAG2 NMIs '
              f'a frame (background driver); frames: {busy / n / 985.248:.1f} ms of work, {idle / n / 985.248:.1f} ms idle; {late} of {n} late',
              flush=True)


for _n, _f in (('AMIGA_KICKSTART', 'aros-rom.bin'), ('AMIGA_KICKSTART_EXT', 'aros-ext.bin')):   # the AROS nightly ROM in build/amiga/rom
    if os.path.exists(f'{HERE}/../build/amiga/rom/{_f}'): os.environ.setdefault(_n, f'{HERE}/../build/amiga/rom/{_f}')   # (FS-UAE's bundled one crashes on a 68000)
class Amiga:
    """FS-UAE with its bsdsocket.library (the host's network), running in real
    time: a tools/build_amiga.py --net host|join build (the menu preset; a
    joiner takes the room code from DH0:code.txt), pointed at the local
    relay (tools/set_relay.py), its keys by xdotool, its state read from the
    log it writes (DH0:net.log) instead of its memory."""
    kind = 'AMIGA'
    keys = {'fire': 'space', 'walk': 'Right', 'up': 'Up', 'down': 'Down', 'left': 'Left', 'right': 'Right', 'break': 'Escape'}

    def __init__(self):
        import shutil
        role = 'host' if HOST == 'amiga' else 'join'
        out = os.path.abspath(f'build/amiga/net_{role}')
        env = dict(os.environ, PLAYERS=os.environ.get('PLAYERS', '2'),
                   LOCAL=os.environ.get('LOCAL_HOST' if role == 'host' else 'LOCAL_JOIN', '1'))
        env['CFLAGS_AMIGA'] = os.environ.get('CFLAGS_AMIGA', '')
        r = subprocess.run([sys.executable, 'tools/build_amiga.py', '--net', role, '--out', out], capture_output=True, text=True, env=env)
        if r.returncode: sys.exit('Amiga build failed: ' + r.stderr[-2000:])
        set_relay.main([f'{out}/bomber', f'127.0.0.1:{WS_PORT}'])
        self.dh0 = f'{out}/dh0'
        for d in ('C', 'S'): os.makedirs(f'{self.dh0}/{d}', exist_ok=True)
        shutil.copy(f'{out}/bomber', f'{self.dh0}/C/bomber')
        open(f'{self.dh0}/S/Startup-Sequence', 'w').write('C:bomber\n')
        for f in ('net.log', 'code.txt'):
            if os.path.exists(f'{self.dh0}/{f}'): os.remove(f'{self.dh0}/{f}')
        self.env = dict(os.environ, DISPLAY=os.environ.get('AMIGA_DISPLAY', ':97'))   # the invisible display, never the desktop's
        self.p = subprocess.Popen(['fs-uae', f'--base-dir={os.path.abspath("build/amiga/fsuae-base")}', f'--amiga-model={os.environ.get("AMIGA_MODEL", "A500")}', '--chip-memory=1024',
                                   '--fast-memory=8192', f'--hard-drive-0={self.dh0}', '--bsdsocket-library=1', '--fullscreen=0',
                                   '--video-sync=0', '--automatic-input-grab=0', '--joystick-port-1=none', '--window-width=640',
                                   '--window-height=400']
                                  + ([f'--kickstart-file={os.environ["AMIGA_KICKSTART"]}'] if os.environ.get('AMIGA_KICKSTART') else [])
                                  + ([f'--kickstart-ext-file={os.environ["AMIGA_KICKSTART_EXT"]}'] if os.environ.get('AMIGA_KICKSTART_EXT') else []),
                                  stdout=open(f'{out}/fsuae.log', 'w'), stderr=subprocess.STDOUT, env=self.env)
        t = time.monotonic()
        while time.monotonic() - t < 90:                              # until the program logs (the title screen)
            time.sleep(1)
            if os.path.exists(f'{self.dh0}/net.log') and os.path.getsize(f'{self.dh0}/net.log') > 0: break
        else: sys.exit(f'the Amiga did not start its program in 90 s (see {out}/fsuae.log)')
        time.sleep(1)
        wid = subprocess.run(['xdotool', 'search', '--name', 'FS-UAE'], capture_output=True, text=True, env=self.env).stdout.split()
        if wid: subprocess.run(['xdotool', 'windowfocus', '--sync', wid[-1]], env=self.env, capture_output=True)
        self.last, self.cached = {}, None
        self.flushes, self.read_to = [], 0       # (frame, hash) of every game frame logged: collect() takes them
        self.maps = {}                           # frame -> the map, from the log

    def _new_lines(self):                        # the log comes 32 frames at a time: every line read once
        try:
            with open(f'{self.dh0}/net.log', 'rb') as f:
                f.seek(self.read_to); data = f.read()
        except FileNotFoundError: return
        end = data.rfind(b'\n') + 1
        self.read_to += end
        for l in data[:end].decode('latin-1').split('\n'):
            p = l.split()
            if len(p) >= 20 and p[0] == 'frame' and p[3] == '0':
                self.flushes.append((int(p[1]), int(p[17], 16)))
                if len(p[19]) == 2000: self.maps[int(p[1])] = bytes.fromhex(p[19])   # the hashed frames' lines carry the map

    def _state(self):
        """the last complete line of the log: its tail only, once a TV frame"""
        if self.cached is not None: return self.cached
        try:
            with open(f'{self.dh0}/net.log', 'rb') as f:
                f.seek(0, 2); n = f.tell(); f.seek(max(0, n - 8192)); lines = f.read().decode('latin-1').split('\n')
        except FileNotFoundError: lines = []
        for l in reversed(lines):
            p = l.split()
            if len(p) >= 20 and p[0] == 'frame' and (len(p[19]) == 2000 or p[19] == 'none'):
                self.last = dict(zip(p[0:20:2], p[1:20:2])); break
        self.cached = self.last
        return self.last

    def rd(self, n, k=1):
        st = self._state()
        if n == '_net_code': return st.get('code', '    ').encode()
        if n == '_net_table': return bytes.fromhex(st.get('table', 'ffffffff'))
        if n == '_map_layer':                      # the newest line with a map (the hashed frames' lines carry one)
            try: lines = open(f'{self.dh0}/net.log', 'rb').read().decode('latin-1').split('\n')
            except FileNotFoundError: return None
            for l in reversed(lines):
                p = l.split()
                if len(p) >= 20 and p[0] == 'frame' and len(p[19]) == 2000: return bytes.fromhex(p[19])
            return None
        return self.r16(n).to_bytes(2, 'little')[:k]
    def r8(self, n): return self.r16(n) & 0xff
    def r16(self, n):
        st = self._state()
        if n == '_state_hash': return int(st.get('hash', '0'), 16)
        return int(st.get(n.lstrip('_').replace('net_', '').replace('title_mode', 'title').replace('frame_no', 'frame'), '0'))
    def wr(self, n, bs):
        if n == '_net_code': open(f'{self.dh0}/code.txt', 'wb').write(bytes(bs))    # the rest is the build's preset
    def tv_frame(self): time.sleep(0.02); self.cached = None; self._new_lines()
    def press(self, k): subprocess.run(['xdotool', 'keydown', self.keys.get(k, k)], env=self.env)
    def release(self, k): subprocess.run(['xdotool', 'keyup', self.keys.get(k, k)], env=self.env)
    def close(self): self.p.kill()


class AtariST:
    """Hatari with a WiFi modem emulated on its serial port (tools/st_modem.py),
    running in real time: a tools/build_st.py --net host|join build (the menu
    preset; a joiner takes the room code from C:\\CODE.TXT), its keys as scan
    codes through Hatari's command FIFO, its state read from the log it
    writes (C:\\NET.LOG, written out every 32 frames: the state read may be
    a second or two old, which only makes the harness wait)."""
    kind = 'ST'
    keys = {'fire': 0x39, 'walk': 0x4d, 'up': 0x48, 'down': 0x50, 'left': 0x4b, 'right': 0x4d, 'break': 0x01}

    def __init__(self):
        import st_match
        self.m = st_match.ST('host' if HOST == 'st' else 'join', nomap=False)
        self.last, self.cached = {}, None
        self.flushes, self.read_to = [], 0       # (frame, hash) of every game frame logged: collect() takes them
        self.maps = {}                           # frame -> the map, from the log

    def _new_lines(self):
        try:
            with open(f'{self.m.hd}/NET.LOG', 'rb') as f:
                f.seek(self.read_to); data = f.read()
        except FileNotFoundError: return
        end = data.rfind(b'\n') + 1
        self.read_to += end
        for l in data[:end].decode('latin-1').split('\n'):
            p = l.split()
            if len(p) >= 20 and p[0] == 'frame' and p[3] == '0':
                self.flushes.append((int(p[1]), int(p[17], 16)))
                if len(p[19]) == 2000: self.maps[int(p[1])] = bytes.fromhex(p[19])   # the hashed frames' lines carry the map

    def _state(self):
        if self.cached is None: self.cached = self.m.state() or self.last
        self.last = self.cached
        return self.cached

    def rd(self, n, k=1):
        st = self._state()
        if n == '_net_code': return st.get('code', '    ').encode()
        if n == '_net_table': return bytes.fromhex(st.get('table', 'ffffffff'))
        if n == '_map_layer':                      # the newest line with a map (the hashed frames' lines carry one)
            for l in reversed(self.m.lines()):
                p = l.split()
                if len(p) >= 20 and p[0] == 'frame' and len(p[19]) == 2000: return bytes.fromhex(p[19])
            return None
        return self.r16(n).to_bytes(2, 'little')[:k]
    def r8(self, n): return self.r16(n) & 0xff
    def r16(self, n):
        st = self._state()
        if n == '_state_hash': return int(st.get('hash', '0'), 16)
        return int(st.get(n.lstrip('_').replace('net_', '').replace('title_mode', 'title').replace('frame_no', 'frame'), '0'))
    def wr(self, n, bs):
        if n == '_net_code': open(f'{self.m.hd}/CODE.TXT', 'wb').write(bytes(bs))   # the rest is the build's preset
    def tv_frame(self): time.sleep(0.02); self.cached = None; self._new_lines()
    def press(self, k): self.m.key(self.keys.get(k, k), True)
    def release(self, k): self.m.key(self.keys.get(k, k), False)
    def close(self): self.m.close()


class IBMPC:
    """DOSBox-X with its own Hayes modem on COM1, running in real time: a
    tools/build_pc.py --net host|join build (the menu preset; a joiner takes
    the room code from C:\\CODE.TXT), its keys by xdotool to its window
    (PC_DISPLAY, default AMIGA_DISPLAY), its state read from the log it writes
    (C:\\NET.LOG, every 32 frames)."""
    kind = 'PC'
    keys = {'fire': 'space', 'walk': 'Right', 'up': 'Up', 'down': 'Down', 'left': 'Left', 'right': 'Right', 'break': 'Escape'}
    no_fire = True                                   # its test build drops no bomb in a game (the start's SPACE taps)

    def __init__(self):
        import pc_match
        role = 'host' if HOST == 'pc' else 'join'
        self.m = pc_match.PC(role, os.environ.get('PC_DISPLAY') or os.environ.get('AMIGA_DISPLAY', ':97'))
        self.last, self.cached = {}, None
        self.flushes, self.read_to = [], 0       # (frame, hash) of every game frame logged: collect() takes them
        self.maps = {}                           # frame -> the map, from the log

    def _new_lines(self):
        try:
            with open(f'{self.m.cdir}/NET.LOG', 'rb') as f:
                f.seek(self.read_to); data = f.read()
        except FileNotFoundError: return
        end = data.rfind(b'\n') + 1
        self.read_to += end
        for l in data[:end].decode('latin-1').split('\n'):
            p = l.split()
            if len(p) >= 20 and p[0] == 'frame' and p[3] == '0':
                self.flushes.append((int(p[1]), int(p[17], 16)))
                if len(p[19]) == 2000: self.maps[int(p[1])] = bytes.fromhex(p[19])   # the hashed frames' lines carry the map

    def _state(self):
        if self.cached is None: self.cached = self.m.state() or self.last
        self.last = self.cached
        return self.cached

    def rd(self, n, k=1):
        st = self._state()
        if n == '_net_code': return st.get('code', '    ').encode()
        if n == '_net_table': return bytes.fromhex(st.get('table', 'ffffffff'))
        if n == '_map_layer':                      # the newest line with a map (the hashed frames' lines carry one)
            for l in reversed(self.m.lines()):
                p = l.split()
                if len(p) >= 20 and p[0] == 'frame' and len(p[19]) == 2000: return bytes.fromhex(p[19])
            return None
        return self.r16(n).to_bytes(2, 'little')[:k]
    def r8(self, n): return self.r16(n) & 0xff
    def r16(self, n):
        st = self._state()
        if n == '_state_hash': return int(st.get('hash', '0'), 16)
        return int(st.get(n.lstrip('_').replace('net_', '').replace('title_mode', 'title').replace('frame_no', 'frame'), '0'))
    def wr(self, n, bs):
        if n == '_net_code': open(f'{self.m.cdir}/CODE.TXT', 'wb').write(bytes(bs))   # the file exists (made before the start)
    def tv_frame(self): time.sleep(0.02); self.cached = None; self._new_lines()
    def press(self, k): self.m.key(self.keys.get(k, k), True)
    def release(self, k): self.m.key(self.keys.get(k, k), False)
    def close(self): self.m.close()


class BBCMaster:
    """MAME's BBC Master (bbcm, headless) with a Wi-Fi modem on its RS423 port (tools/bbc_match.py's BBC: the
    modem tools/st_modem.py --listen), running in real time: a BBC_NETTIME build (build/bbcnt, made if
    missing), its memory read and written through MAME's Lua (a dump every 5th TV frame; every game frame's
    hash logged), its keys MAME's."""
    kind = 'BBC'
    made = 0                                     # (each one its own folder and modem port: bbc bbc too)

    def __init__(self):
        import bbc_match
        n = BBCMaster.made; BBCMaster.made += 1
        role = 'host' if HOST == 'bbc' and n == 0 else f'join{n}'
        base = os.environ.get('BBC_LINE_PORT') or (int(os.environ['PORT']) + 50 if os.environ.get('PORT') else 18900)
        self.m = bbc_match.BBC(role, line_port=int(base) + n, relay=f'127.0.0.1:{WS_PORT}')
        self.flushes = self.m.flushes

    def rd(self, n, k=1): return self.m.rd(n, k)
    def r8(self, n): return self.m.r8(n)
    def r16(self, n): return self.m.r16(n)
    def wr(self, n, bs): self.m.wr(n, bs)
    def tv_frame(self): self.m.tv_frame()
    def press(self, k): self.m.press(k)
    def release(self, k): self.m.release(k)
    def close(self): self.m.close()


class MSXDos:
    """openMSX (an MSX1 by default, headless) with the SM-X Wi-Fi and the ESPUNAPI ROM, BOMBER.COM on an MSX-DOS
    disk (tools/msx_match.py's MSX), running in real time: its memory read and written through a Tcl script (a
    dump every 5th TV frame; every game frame's hash logged), its keys openMSX's. A cut: openMSX stopped
    (SIGSTOP), its connection open."""
    kind = 'MSX'
    realtime = True                                  # (read at its own pace: the cut's frames compared within its lead)
    made = 0                                         # (each one its own folder, also with $TASK: msx msx, side by side)

    def __init__(self):
        import msx_match
        n = MSXDos.made; MSXDos.made += 1
        self.m = msx_match.MSX('host' if HOST == 'msx' and n == 0 else f'join{n}', relay=f'127.0.0.1:{WS_PORT}')
        self.flushes = self.m.flushes
        self.frozen = False

    def rd(self, n, k=1): return self.m.rd(n, k)
    def r8(self, n): return self.m.r8(n)
    def r16(self, n): return self.m.r16(n)
    def wr(self, n, bs): self.m.wr(n, bs)
    def tv_frame(self):
        if not self.frozen: self.m.tv_frame()
    def press(self, k): self.m.press(k)
    def release(self, k): self.m.release(k)
    def freeze(self): self.m.cut(); self.frozen = True
    def close(self): self.m.close()


class Picopad:
    """The Picopad's desktop build (tools/build_picopad.py), headless in real time, driven through its test hooks
    (c/platform/picopad/ctl.c, tools/picopad_ctl.py): its variables read and written as in memory, its buttons
    pressed, its hashes and maps every 16th frame on its stdout; its SD card an image with a WIFI.TXT. A cut:
    the program stopped (SIGSTOP), its connection open."""
    kind = 'PICOPAD'
    realtime = True                                  # (read at its own pace: the cut's frames compared within its lead)
    keys = {'fire': 'a', 'walk': 'right', 'up': 'up', 'down': 'down', 'left': 'left', 'right': 'right', 'break': 'b'}
    built = False

    def __init__(self):
        import picopad_ctl, tempfile
        if not Picopad.built: picopad_ctl.build(); Picopad.built = True
        import atexit, shutil
        self.dir = tempfile.mkdtemp(prefix='picopad_', dir=os.path.join(HERE, '..', 'build'))
        atexit.register(shutil.rmtree, self.dir, True)   # (also when the test fails before close)
        self.m = picopad_ctl.Picopad(card=picopad_ctl.card(os.path.join(self.dir, 'card.img'), 'BomberNet test\n\n'),
                                     relay=f'127.0.0.1:{WS_PORT}')
        self.cache, self.flushes, self.maps, self.frozen = {}, [], {}, False

    def rd(self, n, k=1):
        key = (n, k)
        if self.frozen: return self.snap.get(key, bytes(k))   # (stopped: what it showed when it stopped)
        if key not in self.cache: self.cache[key] = self.m.rd(n.lstrip('_'), 1000 if n == '_map_layer' else k)
        return self.cache[key]
    def r8(self, n): return (self.rd(n, 1) or b'\0')[0]
    def r16(self, n): return int.from_bytes((self.rd(n, 2) or b'\0\0').ljust(2, b'\0'), 'little')
    def wr(self, n, bs): self.m.wr(n.lstrip('_'), bs); self.cache.clear()
    def tv_frame(self):
        time.sleep(0.02); self.cache.clear()
        f, m = self.m.take()
        self.flushes += f; self.maps.update(m)
    def press(self, k): self.m.press(self.keys.get(k, k))
    def release(self, k): self.m.release(self.keys.get(k, k))
    def freeze(self):
        self.snap = {(n, k): self.rd(n, k) for n, k in (('_frame_no', 2), ('_net_abort', 1), ('_title_mode', 1), ('_net_slot', 1),
                                                         ('_net_table', 4), ('_net_total', 1), ('_net_active', 1))}
        self.frozen = True
        self.m.stop()
    def close(self):
        self.m.close()
        import shutil; shutil.rmtree(self.dir, ignore_errors=True)


class WebPage:
    """The browser build (tools/build_web.py) in a Chromium tab (tools/webpage.py), in real time: its menu set
    and its state read through the page's hooks (web_poke, web_state), its hashes and maps every 16th frame
    from the page (?trace=1), its keys as the browser's."""
    kind = 'WEB'
    keys = {'fire': 'Space', 'walk': 'Right', 'up': 'Up', 'down': 'Down', 'left': 'Left', 'right': 'Right', 'break': 'Escape'}
    POKE = {'_menu_mode': 0, '_menu_players': 1, '_menu_net': 2, '_menu_local': 3}

    def __init__(self):
        import webpage
        self.webpage = webpage
        r = subprocess.run([sys.executable, os.path.join(HERE, 'build_web.py')], capture_output=True, text=True)
        if r.returncode: sys.exit('web build failed: ' + r.stdout[-1500:] + r.stderr[-1500:])
        port = webpage.serve(os.path.join(HERE, '..', 'build', 'web'))
        self.t = webpage.Tab(f'http://127.0.0.1:{port}/bombernet.html?trace=1&relay=ws://127.0.0.1:{WS_PORT}'
                             + (f"&runahead={os.environ['RUNAHEAD']}" if os.environ.get('RUNAHEAD') else ''))   # RUNAHEAD=0: plain lockstep
        for _ in range(100):
            try:
                if self.t.eval('!!(window.Module && Module._web_state)'): break
            except RuntimeError: pass
            time.sleep(0.2)
        self.cached, self.flushes, self.maps, self.taken = None, [], {}, 0

    def _state(self):
        if self.cached is None:
            p = (self.t.eval('UTF8ToString(Module._web_state())') or '').split()
            self.cached = dict(zip(p[0::2], p[1::2]))
        return self.cached

    def rd(self, n, k=1):
        st = self._state()
        if n == '_net_code': return st.get('code', '    ').encode()
        if n == '_net_table': return bytes.fromhex(st.get('table', 'ffffffff'))
        if n == '_map_layer':
            m = self.t.eval('(() => { const m = Module.bombernetMaps || {}, k = Object.keys(m).map(Number); '
                            'return k.length ? m[Math.max(...k)] : null; })()')
            return bytes(m) if m else None
        return self.r16(n).to_bytes(2, 'little')[:k]
    def r8(self, n): return self.r16(n) & 0xff
    def r16(self, n):
        st = self._state()
        if n == '_state_hash': return int(st.get('hash', '0'), 16)
        return int(st.get(n.lstrip('_').replace('net_', '').replace('title_mode', 'title').replace('frame_no', 'frame'), '0'))
    def wr(self, n, bs):
        if n == '_net_code':
            for i, b in enumerate(bytes(bs)[:4]): self.t.eval(f'Module._web_poke({4 + i}, {b})')
        elif n in self.POKE: self.t.eval(f'Module._web_poke({self.POKE[n]}, {bs[0]})')
    def tv_frame(self):
        time.sleep(0.02); self.cached = None
        new = self.t.eval(f'(Module.bombernetHashes || []).slice({self.taken})') or []
        self.taken += len(new)
        self.flushes += [(f, h) for f, h in new]                 # (frame f, f - 1's hash): as the PC's log lines
        if new:
            mp = self.t.eval('Module.bombernetMaps || {}') or {}
            for f, v in mp.items(): self.maps[int(f)] = bytes(v)
            self.t.eval('Module.bombernetMaps = {}')
    def press(self, k): self.t.key(self.keys.get(k, k), True)
    def release(self, k): self.t.key(self.keys.get(k, k), False)
    def close(self): self.t.close()


def run(n, *ms):
    for _ in range(n):
        for m in ms: m.tv_frame()


def until(cond, limit, *ms):
    for _ in range(limit):
        if cond(): return True
        run(1, *ms)
    return cond()


t0 = time.monotonic()
class AppleII:
    """FujiNetWIFI/AppleWin's libretro core (its SmartPort over SLIP card, tools/ci/applewin_fn.sh) with a fake
    FujiNet (tools/apple2/fakefn.py, TCP to the relay), driven one TV frame at a time; a copy of
    build/apple2/bomber_net.po pointed at the local relay. Each one loads its own copy of the core (a libretro
    core is one machine a process) and listens on its own port (APPLEWIN_SP_PORT)."""
    kind = 'APPLE'
    keys = {'fire': 'SPACE', 'walk': 'RIGHT', 'up': 'UP', 'down': 'DOWN', 'left': 'LEFT', 'right': 'RIGHT', 'break': 'ESCAPE'}
    count = 0

    def __init__(self):
        import shutil, re as _re
        sys.path.insert(0, os.path.join(HERE, 'apple2'))
        from applewin import AppleWin
        from fakefn import FakeFujiNet
        AppleII.count += 1
        n = AppleII.count
        build = os.environ.get('APPLE2_BUILD', 'build/apple2')
        out = f'{build}/net{n}'; os.makedirs(out, exist_ok=True)
        shutil.copy(f'{build}/bomber_net.po', f'{out}/bomber.po')
        set_relay.main([f'{out}/bomber.po', f'127.0.0.1:{WS_PORT}'])
        core = os.environ.get('APPLEWIN_FN_CORE', os.path.expanduser('~/src/applewin-fn-core/applewin_libretro.so'))
        shutil.copy(core, f'{out}/core.so')
        port = int(os.environ.get('APPLE2_SP_PORT', WS_PORT + 40)) + n
        os.environ['APPLEWIN_SP_PORT'] = str(port)
        nm = subprocess.run([os.path.expanduser(os.environ.get('LLVM_MOS', '~/src/llvm-mos-dl/llvm-mos')) + '/bin/llvm-nm',
                             f'{build}/bomber_net.elf'], capture_output=True, text=True).stdout
        self.S = {m.group(2): int(m.group(1), 16) for m in _re.finditer(r'^([0-9a-f]+) \w (\S+)$', nm, _re.M)}
        self.a = AppleWin(content=f'{out}/bomber.po', workdir=out, core=os.path.abspath(f'{out}/core.so'), options={
            'applewin_slot5': 'SmartPort over SLIP', 'applewin_slot7': 'Hard Disk Controller',
            'applewin_machine': 'Enhanced Apple //e', 'applewin_video_refresh_rate': os.environ.get('APPLE2_RATE', '50Hz')})
        self.fn = self.fnpc = None
        if os.environ.get('APPLE2_FUJINET') == 'pc':     # the real FujiNet-PC (its Apple build) instead of the fake
            cfg = open(os.path.join(os.path.dirname(os.environ['FUJINET_PC']), '..', 'distfiles', 'fnconfig.ini')).read()
            cfg = cfg.replace('configenabled=1', 'configenabled=0').replace(
                '[BOIP]\nenabled=1\nhost=localhost\nport=', f'[BOIP]\nenabled=1\nhost=127.0.0.1\nport={port}')
            os.makedirs(f'{out}/fn/SD', exist_ok=True); open(f'{out}/fn/fnconfig.ini', 'w').write(cfg)
            fnd = os.path.abspath(f'{out}/fn')
            self.fnpc = subprocess.Popen([os.environ['FUJINET_PC'], '-c', f'{fnd}/fnconfig.ini', '-s', f'{fnd}/SD',
                                          '-u', f'http://127.0.0.1:{port + 1000}'], cwd=f'{out}/fn',
                                         stdout=open(f'{out}/fn/fujinet.log', 'w'), stderr=subprocess.STDOUT)
            t = time.monotonic()
            while time.monotonic() - t < 4: time.sleep(0.1)   # its connection and INIT exchange (the card's thread), the game not booted yet
        else:
            for _ in range(50):                          # the card's listener is up once the core is
                try: self.fn = FakeFujiNet(port, verbose=os.environ.get('FAKEFN_LOG') == '1'); break
                except OSError: time.sleep(0.1)
            else: sys.exit(f'APPLE: no SmartPort over SLIP listener on {port}')
            time.sleep(0.3)                              # (its INIT exchange, before the game looks for the FujiNet)

    def rd(self, n, k=1):
        a = self.S.get(n.lstrip('_'))
        if a is None: return None
        return bytes(self.a.cpu_view()[a:a + k])
    def r8(self, n): d = self.rd(n); return d[0] if d else 0
    def r16(self, n): d = self.rd(n, 2); return int.from_bytes(d, 'little') if d else 0
    def wr(self, n, bs):
        a, m = self.S[n.lstrip('_')], self.a.cpu_view()
        for i, b in enumerate(bytes(bs)): m[a + i] = b
    def tv_frame(self):                                  # in real time at most (the relay's rules count seconds)
        self.a.run(1)
        self.t = getattr(self, 't', None) or time.monotonic()
        self.t += 1 / 60                                 # (a run is 1/60 s of the machine, at 50 Hz too: the core's)
        lag = self.t - time.monotonic()
        if lag > 0: time.sleep(lag)
        elif lag < -0.5: self.t = time.monotonic()      # (far behind: no catching up in a burst)
    def press(self, k): self.a.key_down(self.keys.get(k, k))
    def release(self, k): self.a.key_up(self.keys.get(k, k))
    def close(self):
        if self.fn: self.fn.close()
        if self.fnpc: self.fnpc.terminate(); self.fnpc.wait(5)


MACHINES = {'mz': MZ, 'zx': Spectrum, 'cpc': Amstrad, 'esp': Element, 'next': Next, 'c64': Commodore, 'amiga': Amiga, 'st': AtariST, 'pc': IBMPC, 'web': WebPage, 'bbc': BBCMaster, 'apple2': AppleII,
            'picopad': Picopad, 'msx': MSXDos}
host = MACHINES[HOST]()
joins = [MACHINES[j]() for j in JOINS]
everyone = (host, *joins)
NAME = {}                                         # each machine's name in the results, apart also when two are of one kind
for m in everyone:
    n = m.kind if sum(x.kind == m.kind for x in everyone) == 1 else f'{m.kind} {"host" if m is host else "join" + (str(joins.index(m) + 1) if len(joins) > 1 else "")}'
    NAME[id(m)] = n
nm = lambda m: NAME[id(m)]
run(90, *everyone)                                                # the titles up and settled
LOCAL_H, LOCAL_J = int(os.environ.get('LOCAL_HOST', 1)), int(os.environ.get('LOCAL_JOIN', 1))
MATCHES = int(os.environ.get('MATCHES', 1))
LEAVE = os.environ.get('LEAVE') == '1'
LIST = os.environ.get('LIST', '')
CUT_AT = int(os.environ.get('CUT_AT', 0))
FORFEIT_AT = int(os.environ.get('FORFEIT_AT', 0))   # the last joiner leaves the match there (BREAK: a forfeit, its BYE)
READABLE = ('MZ', 'ZX', 'ESP', 'NEXT', 'CPC', 'BBC', 'APPLE', 'PICOPAD', 'MSX')          # the lobby's lines read from memory


def code_of(m): return bytes(m.rd('_net_code', 4) or b'    ')
def entry_open(m): return code_of(m) == b'----' and shows(m, 'ROOM CODE')
def has_code(m): c = code_of(m); return len(c) == 4 and all(65 <= x <= 90 for x in c)


def lines(m):
    if m.kind not in READABLE: return None
    d = bytes(m.rd('_lobby_lines', 8 * 31))
    return [d[i * 31:(i + 1) * 31].split(b'\0')[0].decode('latin-1') for i in range(8)]


def shows(m, text):                               # True when the lines say it, or cannot be read
    r = lines(m)
    return r is None or any(text in x for x in r)


def tap(m, key):
    m.press(key); run(TAP, *everyone); m.release(key); run(TAP, *everyone)


def joined(m, slot):
    if m.kind == 'C64': return m.r8('_s_state') >= 2 and has_code(m)            # (LTO keeps no net_slot)
    return (slot is None or m.r8('_net_slot') == slot) and has_code(m) and (lines(m) is None or shows(m, 'BREAK LEAVE'))


def open_room():
    host.wr('_menu_mode', [int(os.environ.get('MODE', 1))]); host.wr('_menu_net', [1]); host.wr('_menu_local', [LOCAL_H])
    run(3, *everyone)
    tap(host, 'fire')                                                   # the code entry, blank
    if not until(lambda: entry_open(host), 1500, *everyone): sys.exit(f'{nm(host)}: no code entry (code {code_of(host)})')
    tap(host, 'fire')                                                   # blank: a random code
    if not until(lambda: has_code(host) and shows(host, 'ROOM'), 1500, *everyone): sys.exit(f'{nm(host)}: no room')
    return code_of(host)


def join_room(m, slot, code, from_list=False):
    m.wr('_menu_net', [2]); m.wr('_menu_local', [LOCAL_J])
    run(3, *everyone)
    tap(m, 'fire')                                                      # the code entry, blank
    if not until(lambda: entry_open(m), 1500, *everyone): sys.exit(f'{nm(m)}: no code entry (code {code_of(m)})')
    if not from_list:
        m.wr('_net_code', code)                                         # (the PC, ST and Amiga read it from a file in the entry)
        if not until(lambda: code_of(m) == code, 1500, *everyone): sys.exit(f'{nm(m)}: the code not taken ({code_of(m)})')
        # and counted by the entry: written into memory while the entry counts its letters, it is a code of one to
        # three for that frame, and the fire below gets the error tone (where a TV frame ends in the program moves
        # with every build: #192's MZ-800 failed here every time)
        if not until(lambda: shows(m, 'SPACE JOIN'), 1500, *everyone): sys.exit(f'{nm(m)}: the code not shown: {lines(m)}')
    tap(m, 'fire')
    if from_list:
        if not until(lambda: shows(m, 'OPEN ROOMS') and shows(m, code.decode()), 1500, *everyone):
            sys.exit(f'{nm(m)}: no list with {code.decode()}: {lines(m)}')
        print(f'{nm(m)} lists: ' + ' | '.join(x.strip() for x in lines(m) if x.strip()), flush=True)
        for _ in range(25):                                             # the highlight on the room, by its code
            hl = m.r8('_lobby_hl'); r = lines(m)                        # (never by its place: a shared relay lists others)
            if any(hl >> i & 1 and r[i].startswith(code.decode() + ' ') for i in range(1, 7)): break
            tap(m, 'down')
        else: sys.exit(f'{nm(m)}: {code.decode()} never highlighted in the list')
        tap(m, 'fire')
    if not until(lambda: joined(m, slot), 1500, *everyone):
        if hasattr(m, 'z'): m.z.screenshot('build/cross_join.png')
        sys.exit(f'{nm(m)}: join failed: title_mode {m.r8("_title_mode")} code {code_of(m)} slot {m.r8("_net_slot")} lines {lines(m)}')
    print(f'{nm(m)} joins room {code.decode()}' + (' from the list' if from_list else '') + f' (slot {slot if slot is not None else "-"})', flush=True)


def leave_room(m):
    m.press('break'); run(TAP, *everyone); m.release('break'); run(TAP, *everyone)
    if not until(lambda: m.r8('_title_mode') == 1 and (lines(host) is None or not any(x.startswith(f'{len(everyone)} ') for x in lines(host))),
                 1500, *everyone):
        sys.exit(f'{nm(m)} did not leave: {lines(host)}')
    run(60, *everyone)
    print(f'{nm(m)} left the room', flush=True)


def start_match():
    started = lambda: all(m.r8('_title_mode') == 0 for m in everyone)
    until(lambda: shows(host, 'SPACE START'), 1500, *everyone)
    for _ in range(12):                                                 # the host's fire (again until all are in: a
        tap(host, 'fire')                                               # machine read from its log is seen late)
        if until(started, 300, *everyone): break
    if not started():
        sys.exit('did not start: title_mode ' + ' '.join(f'{nm(m)} {m.r8("_title_mode")}' for m in everyone))
    print('in game: ' + ', '.join(f'{nm(m)} active {m.r8("_net_active")} delay {m.r8("_net_delay")} seats {m.rd("_net_table", 4).hex()}'
                                  for m in everyone), flush=True)
    for m in everyone:
        if m.kind == 'C64': m.reset_net()


seen = {nm(m): {} for m in everyone}
maps = {nm(m): {} for m in everyone}       # frame -> the map: compared at a frame both have (the logs give them every 16th)
match = [0]


def collect(m):
    """The hash of each 16-frame bucket of the current match: from the flushes the machine
    recorded, or (the MZ, read between TV frames) from its current frame."""
    k = nm(m)
    if hasattr(m, 'flushes'):
        for f, h in m.flushes:
            if f % HP: seen[k][(match[0], (f // HP) * HP)] = h
        m.flushes.clear()
    elif m.r8('_title_mode') == 0:
        f = m.r16('_frame_no')
        if f % HP: seen[k][(match[0], (f // HP) * HP)] = m.r16('_state_hash')
    if hasattr(m, 'maps'):
        maps[k].update({(match[0], f): v for f, v in m.maps.items()}); m.maps.clear()
    elif m.r8('_title_mode') == 0:         # read from memory: the map at the frames the logs keep (f % 16 == 1)
        f = m.r16('_frame_no')
        if f % HP == 1 and (match[0], f) not in maps[k]:
            mp = m.rd('_map_layer', 1000)
            if mp: maps[k][(match[0], f)] = bytes(mp)


GAP = int(os.environ.get('GAP', 0))       # GAP=n: at game frame n the C64 stops polling for 5 s
WALL = ('left', 'right', 'up', 'down')    # per seat: into the wall of its deathmatch corner (no step)


def gone_bits(m):
    """the players m holds gone (input INPUT_NONE in a network match; machines read from memory)"""
    if m.kind not in READABLE or m.r8('_title_mode') or not m.r8('_net_active'): return 0
    p = m.rd('_players', 64)
    return sum(1 << i for i in range(4) if p[i * 16] and p[i * 16 + 1] == 0)


def play(end):
    """N frames walking (inputs cross between the machines), or (end) the match to its end: every player
    but one bombs itself where it stands (and its fire leaves a round's box), the one left (a PC if there is
    one: its test build drops no bombs) pushes into its corner's wall now and then. CUT_AT: the last joiner
    stops there (no more TV frames for it), and the others play on"""
    global GAP, TONE_FAIL
    ms = list(everyone)
    cut, gone_at, forfeiter, fn_left = None, {}, None, 0
    if not end and not os.environ.get('NOWALK'):
        for m in ms: m.press('walk')
    winner = next((m for m in ms if getattr(m, 'no_fire', False)), ms[-1])
    start = [m.r16('_frame_no') for m in ms]
    still, last, n = 0, None, 0
    stall = [int(x) for x in os.environ['STALL'].split(':')] if os.environ.get('STALL') and not end else None
    tl = [m for m in ms if m.kind == 'MZ'] if os.environ.get('TONELEN') and not end else []
    staller = ms[0] if tl else ms[-1]                 # (STALL: the last joiner; with TONELEN the host)
    turn = ('right', 'down', 'left', 'up')
    if tl:
        for m in ms: m.release('walk'); m.press(turn[0])
    runs = {id(m): [] for m in tl}; cur = {id(m): 0 for m in tl}
    while True:
        if end:
            if all(m.r8('_title_mode') == 1 for m in ms): break
        elif min(m.r16('_frame_no') - s0 for m, s0 in zip(ms, start)) >= N: break
        n += 1
        if end:
            for i, m in enumerate(ms):
                k = WALL[i] if m is winner else 'fire'
                if (n % 80 < 4) if m is winner else (n % 12 < 4): m.press(k)
                else: m.release(k)
        ran = [m for m in ms if m is not staller] if stall and n % stall[1] < stall[0] else ms
        run(1, *ran)
        if forfeiter is not None:                     # (FORFEIT_AT) it runs on apart, its BREAK held a while
            forfeiter.tv_frame(); fn_left += 1
            if fn_left == TAP: forfeiter.release('break')
        if tl and n % 40 == 0:
            for m in ms: m.release(turn[n // 40 % 4 - 1]); m.press(turn[n // 40 % 4])
        for m in tl:                                  # (TONELEN) the TV frames each step tone was seen in
            if m not in ran: continue                 # (stalled: no TV frame of its own, no sample)
            if m.step_tone_on(): cur[id(m)] += 1
            elif cur[id(m)]: runs[id(m)].append(cur[id(m)]); cur[id(m)] = 0
        if FORFEIT_AT and forfeiter is None and ms[-1].r16('_frame_no') >= FORFEIT_AT:
            forfeiter = cut = ms.pop()                # out of the match (BREAK), but running on
            t = cut.rd('_net_table', 4); sl = cut.r8('_net_slot')
            cut_bits = sum(1 << i for i, b in enumerate(t[:cut.r8('_net_total')]) if b != 0xFF and b >> 2 == sl)
            cut_t = time.monotonic()
            for k in ('walk', 'fire') + WALL: cut.release(k)
            cut.press('break')
            winner = next((m for m in ms if getattr(m, 'no_fire', False)), ms[-1])
            print(f'{nm(cut)} forfeits at its frame {cut.r16("_frame_no")} (players {cut_bits:x})', flush=True)
        if CUT_AT and cut is None and ms[-1].r16('_frame_no') >= CUT_AT:
            cut = ms.pop()                            # no more TV frames for it: its link dead, its connection open
            t = cut.rd('_net_table', 4); sl = cut.r8('_net_slot')
            cut_bits = sum(1 << i for i, b in enumerate(t[:cut.r8('_net_total')]) if b != 0xFF and b >> 2 == sl)
            cut_t = time.monotonic()
            for k in ('walk', 'fire') + WALL: cut.release(k)
            winner = next((m for m in ms if getattr(m, 'no_fire', False)), ms[-1])
            print(f'{nm(cut)} stops at its frame {cut.r16("_frame_no")} (players {cut_bits:x})', flush=True)
            if hasattr(cut, 'freeze'): cut.freeze()   # (a machine in real time: stopped, its connection open)
        if os.environ.get('GONE_TRACE'):
            for m in ms:
                g = gone_bits(m)
                if g != getattr(m, 'gone_seen', 0):
                    m.gone_seen = g; print(f'{nm(m)}: gone {g:x} at frame {m.r16("_frame_no")}', flush=True)
        if cut is not None:
            for m in ms:
                if m not in gone_at and gone_bits(m) & cut_bits == cut_bits:
                    gone_at[m] = (m.r16('_frame_no'), time.monotonic() - cut_t)
                    print(f'{nm(m)}: {nm(cut)}\'s players gone at frame {gone_at[m][0]}, {gone_at[m][1]:.1f} s after the stop', flush=True)
        now_frames = tuple(m.r16('_frame_no') for m in ms)
        still = still + 1 if now_frames == last else 0
        last = now_frames
        if still == 300 and (not end or cut is not None):   # no game frame for a while: a message waiting for fire (a round
                                          # won; after the cut a lone survivor's boxes): fire, as players would
            print(f'no progress at frames {now_frames}: fire on all', flush=True)
            if os.environ.get('STALL_SHOT'):
                for m in ms:
                    if m.kind == 'APPLE': m.a.screenshot(f'build/stall_{nm(m).split()[-1].lower()}.png')
            for m in ms: m.press('fire')
            run(TAP, *ms)
            for m in ms: m.release('fire')
            still = 0
        for m in ms:
            if GAP and m.kind == 'C64' and m.r16('_frame_no') >= GAP:
                print(f'C64 at frame {m.r16("_frame_no")}: 5 s without polling', flush=True)
                m.gap(5, *[o for o in ms if o is not m]); GAP = 0
        for m in ms: collect(m)
        if any(m.r8('_net_abort') for m in ms) and not end: break
        out = [m for m in ms if m.r8('_title_mode') == 1 and not end]   # back in the lobby before the end: the match ended
        if out: print('left the match early: ' + ', '.join(nm(m) for m in out) + f' at frames {now_frames}', flush=True); break
        if n % 500 == 0: print(f'frames {now_frames}', flush=True)
        if end and n > 30000: sys.exit('the match did not end')
    for m in tl:
        r = runs[id(m)] + ([cur[id(m)]] if cur[id(m)] else []); most = int(os.environ.get('TONE_FRAMES_MAX', 1))   # (and one still on)
        hist = {k: r.count(k) for k in sorted(set(r))}
        ok = bool(r) and max(r) <= most
        print(('ok:   ' if ok else 'FAIL: ') + f'TONELEN: {nm(m)}\'s step tones, {len(r)} seen: in how many TV frames '
              + ', '.join(f'{k}: {v}' for k, v in hist.items()) + f' (20 ms each; {most} allowed)', flush=True)
        if not ok: TONE_FAIL = True
    for m in ms:
        for k in ('walk', 'fire') + WALL + (turn if tl else ()): m.release(k)
    if end: run(150, *ms)                  # the logs' last lines
    for m in ms: collect(m)
    if FORFEIT_AT:
        back = forfeiter is not None and forfeiter.r8('_title_mode') == 1
        print(('ok:   ' if back else 'FAIL: ') + f'{nm(forfeiter) if forfeiter else "the last joiner"} back in the lobby '
              f'after its forfeit', flush=True)
        if not back: return False
    if CUT_AT or FORFEIT_AT:
        rd = [m for m in ms if m.kind in READABLE]
        frames_ = {gone_at[m][0] for m in rd if m in gone_at}
        # (read between TV frames: the deal is at a frame's start and frame_no counts at its end, so a read in
        # the frame shows F, one after it F + 1; the hashes after it, compared below, tell the frame exactly)
        # (a machine in real time, read at its own pace while it runs ahead of the agreed frame, is seen a few
        # frames off: within its lead, at most the input delay; the hashes still tell the frame exactly)
        tol = 1 + (max([3] + [m.r8('_net_delay') for m in rd]) if any(getattr(m, 'realtime', False) for m in rd) else 0)
        ok = cut is not None and all(m in gone_at for m in rd) and (not frames_ or max(frames_) - min(frames_) <= tol)
        print(('ok:   ' if ok else 'FAIL: ') + f'{nm(cut) if cut else "the last joiner"}\'s players gone (seen within {tol} frame{"s" if tol > 1 else ""}) on '
              + ', '.join(f'{nm(m)} {gone_at.get(m, ("never",))[0]}' for m in rd), flush=True)
        return ok
    return True


def compare(label):
    """every pair of machines over the frames both hashed in this match"""
    total, bad = 0, 0
    for i, x in enumerate(everyone):
        for y in everyone[i + 1:]:
            X, Y = seen[nm(x)], seen[nm(y)]
            common = sorted(k for k in set(X) & set(Y) if k[0] == match[0] and k[1])
            mism = [k for k in common if X[k] != Y[k]]
            for k in mism[:10]: print(f'frame {k[1]}: {nm(x)} {X[k]:04x} {nm(y)} {Y[k]:04x} MISMATCH')
            total += len(common); bad += len(mism)
            mx = sorted(k for k in set(maps[nm(x)]) & set(maps[nm(y)]) if k[0] == match[0])
            if mx:
                print(f'{label}, {nm(x)} - {nm(y)}: fields identical: {maps[nm(x)][mx[-1]] == maps[nm(y)][mx[-1]]} (at frame {mx[-1][1]}, '
                      f'{len(mx)} frames with both maps, {sum(maps[nm(x)][g] != maps[nm(y)][g] for g in mx)} differ)', flush=True)
                bad += sum(maps[nm(x)][g] != maps[nm(y)][g] for g in mx)
            if not common: bad += 1
    print(f'{label}: {total} hashed frames compared, {bad} mismatches', flush=True)
    return total, bad


code = open_room()
print(f'{nm(host)} hosts room {code.decode()}, ' + ', '.join(nm(m) for m in joins) + ' join', flush=True)
for i, m in enumerate(joins):
    join_room(m, i + 1, code, from_list=(LIST == JOINS[i] and m.kind in READABLE))
run(60, *everyone)
fail = False
TONE_FAIL = False
for k in range(MATCHES):
    match[0] = k
    start_match()
    gone_ok = play(end=MATCHES > 1 or bool(CUT_AT or FORFEIT_AT))
    total, bad = compare(f'match {k + 1}')
    fail = fail or TONE_FAIL or bad or not total or not gone_ok or (MATCHES == 1 and not (CUT_AT or FORFEIT_AT) and any(m.r8('_title_mode') == 1 for m in everyone))
    if MATCHES > 1 or CUT_AT or FORFEIT_AT:
        rd = next((m for m in (everyone[:-1] if CUT_AT or FORFEIT_AT else everyone) if m.kind in READABLE), None)   # the result as the relay
        if rd is None and (CUT_AT or FORFEIT_AT): print('(no survivor whose lobby can be read: the result not checked)', flush=True)   # tells it
        if rd is not None:
            res = lambda: next((x.strip() for x in lines(rd) if any(w in x for w in ('WINS', 'GAME OVER', 'VOID', 'DIFFER'))), None)
            until(lambda: res() is not None, 1500, *(everyone[:-1] if CUT_AT or FORFEIT_AT else everyone))
            print(f'match {k + 1} result ({nm(rd)}): {res()}', flush=True)
            if res() is None or 'VOID' in res() or 'DIFFER' in res(): print('FAIL: no proper result'); fail = True
        r = lines(host)
        if r: print('lobby: ' + ' | '.join(x.strip() for x in r if x.strip()), flush=True)
        if k == 0 and LEAVE and joins:
            m = joins[-1]
            leave_room(m)
            # the relay gives a joiner the lowest slot no member holds; the members keep the slots dealt for the
            # match just played (#127: slot 0 to the first seated machine that can adapt its delay, so a Spectrum
            # host can hold 1 and the rejoiner gets 0). The lobby's slot is only that number: the host is the
            # first in join order and each match deals the slots anew (bomber.c lobby: net_slot = the status's)
            held = {o.r8('_net_slot') for o in everyone if o is not m and o.kind != 'C64'}
            free = None if any(o.kind == 'C64' for o in everyone if o is not m) else min(set(range(4)) - held)
            join_room(m, free, code, from_list=(LIST == JOINS[-1] and m.kind in READABLE))
            run(60, *everyone)
aborts = tuple((getattr(m, 'end_reason', None) or (m.r8('_net_abort'),))[0] for m in everyone)
print(f'done: frames ' + ' '.join(f'{nm(m)} {m.r16("_frame_no")}' for m in everyone) + f', abort flags {aborts}; {time.monotonic() - t0:.0f} s')
for m in everyone:
    if m.kind == 'C64': m.report(m.r16('_frame_no'))
    if m.kind == 'C64' and os.environ.get('C64_DUMP'):
        print('C64 at the end:', m.v.cmd('r').split('.;')[1].split('\n')[0], '| engine', m.v.mem('eng_state', 20).hex(' '),
              '| frame_no', m.r16('_frame_no'), '| title_mode', m.r8('_title_mode'), flush=True)
for m in everyone:
    if hasattr(m, 'z'): m.z.screenshot(f'build/cross_{m.kind.lower()}.png')
    elif m.kind == 'C64': m.v.screenshot('build/cross_c64.png')
    elif m.kind == 'AMIGA': subprocess.run(['ffmpeg', '-loglevel', 'error', '-y', '-f', 'x11grab', '-video_size', '1024x768', '-i',
                                            m.env['DISPLAY'], '-frames:v', '1', 'build/cross_amiga.png'], env=m.env)
    elif m.kind == 'PC':
        subprocess.run(['ffmpeg', '-loglevel', 'error', '-y', '-f', 'x11grab', '-video_size', '1024x768', '-i', m.m.env['DISPLAY'],
                        '-frames:v', '1', 'build/cross_pc.png'], env=m.m.env)
    elif m.kind == 'ST':
        import st_match
        subprocess.run(['ffmpeg', '-loglevel', 'error', '-y', '-f', 'x11grab', '-video_size', '1024x768', '-i', st_match.DISPLAY,
                        '-frames:v', '1', 'build/cross_st.png'], env=dict(os.environ, DISPLAY=st_match.DISPLAY))
    elif m.kind == 'CPC': m.c.screenshot('build/cross_cpc.png')
    elif m.kind == 'WEB': m.t.screenshot('build/cross_web.png')
    elif m.kind == 'BBC': m.m.snap(); time.sleep(0.5)          # (MAME's: build/bbc/match_<role>/snap)
    elif m.kind == 'MSX':
        if not m.frozen: m.m.snap()                          # (build/msxnet/match_<task>_<role>/screen.png)
    elif m.kind == 'APPLE': m.a.screenshot(f'build/cross_apple2_{nm(m).split()[-1].lower()}.png')
    elif m.kind == 'PICOPAD':
        if not m.frozen:   # (named by the task too: tools/ci/test_picopad.sh runs matches side by side in one tree)
            tag = (f'_{os.environ["TASK"]}' if os.environ.get('TASK') else '') + (f'_{everyone.index(m)}' if sum(x.kind == 'PICOPAD' for x in everyone) > 1 else '')
            m.m.screenshot(f'build/cross_picopad{tag}.png')
    else: m.e.screenshot('build/cross_mz.png')
for m in everyone: m.close()
if any(m.kind == 'APPLE' for m in everyone): sys.stdout.flush(); os._exit(1 if fail or (MATCHES == 1 and any(aborts[:-1] if CUT_AT or FORFEIT_AT else aborts)) else 0)   # (a libretro core's exit handlers crash)
sys.exit(1 if fail or (MATCHES == 1 and any(aborts[:-1] if CUT_AT or FORFEIT_AT else aborts)) else 0)
