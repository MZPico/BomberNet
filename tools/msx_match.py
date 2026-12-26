#!/usr/bin/env python3
"""Two MSXs (openMSX, headless, in real time), each with the SM-X Wi-Fi
(openMSX's smxwifi: an emulated ESP32 on the host's sockets) and DucaSP's
ESPUNAPI ROM (TCP/IP UNAPI), BOMBER.COM from an MSX-DOS 1 disk, play a
network match through the relay; every game frame's state hash (read by a
Tcl script in each openMSX) is compared.

  tools/msx_match.py [seconds]             default 30
  LOCAL_HOST=2 LOCAL_JOIN=2 ...            local players per machine, as in tools/crossplay.py
  FORFEIT=1                                then the joiner leaves the match (ESC held: its FORFEIT): it is in
                                           its lobby, in the room; the host sees its player gone, plays on and
                                           wins the match: its lobby
  CUT=1                                    then the joiner's link is cut (its openMSX stopped, its sockets left
                                           open and silent, as a Wi-Fi gone dead): the host sees its player gone
                                           (the relay's stall rule) and wins the match; the joiner, resumed,
                                           finds the relay gone: CONNECTION LOST
  MACHINE=C-BIOS_MSX1_EU_DISK              the machine (C-BIOS_MSX2_EU_DISK: an MSX2); SLOT=1 the extension's
                                           cartridge slot (1 or 2; openMSX's first free one by default)
  RELAY=host:port                          the relay (default the local one, 127.0.0.1:$RELAY_PORT, 8765)
  MSX_BUILD=dir                            the build (default build/msx)
  OPENMSX, MSXDOS_FILES as for tools/openmsx.py; ESPUNAPI_ROM (default ~/src/msx-roms/ESPUNAPI_IO.rom:
  tools/ci/msx_roms.sh)

The class MSX is also tools/crossplay.py's machine 'msx'."""
import atexit, os, shutil, signal, subprocess, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import openmsx, set_relay
from check_sizes import z88dk_sym

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
ROM = os.path.expanduser(os.environ.get('ESPUNAPI_ROM', '~/src/msx-roms/ESPUNAPI_IO.rom'))
HP = 16
# the keyboard matrix: (row, bit)
KEYS = {'SPACE': (8, 0x01), 'RIGHT': (8, 0x80), 'LEFT': (8, 0x10), 'UP': (8, 0x20), 'DOWN': (8, 0x40),
        'ESC': (7, 0x04), 'BREAK': (7, 0x04), 'RETURN': (7, 0x80)}
NAMES = {'fire': 'SPACE', 'walk': 'RIGHT', 'right': 'RIGHT', 'left': 'LEFT', 'up': 'UP', 'down': 'DOWN', 'break': 'ESC'}
VARS = {'title_mode': 1, 'state_hash': 2, 'frame_no': 2, 'menu_net': 1, 'menu_mode': 1, 'menu_players': 1, 'menu_local': 1,
        'net_code': 4, 'net_active': 1, 'net_abort': 1, 'net_slot': 1, 'net_delay': 1, 'net_table': 4, 'net_total': 1,
        'lobby_lines': 8 * 31, 'lobby_hl': 1, 'players': 64, 's_state': 1, 'net_device': 1, 'map_layer': 1000,
        'net_win_over': 1, 'tu_found': 1, 'u_kind': 1, 'u_slot': 1}

TCL = r'''
set renderer none
set throttle on
set mute on
set dir {@DIR@}
set pos 0; set n 0; set last -1
set log [open $dir/frames.log a]
proc rd16 {a} { expr {[debug read memory $a] | ([debug read memory [expr {$a + 1}]] << 8)} }
proc dump {} {
  global dir n
  set f [open $dir/state.tmp w]
  foreach {name addr len} {@VARS@} {
    set s ""
    for {set i 0} {$i < $len} {incr i} { append s [format %02x [debug read memory [expr {$addr + $i}]]] }
    puts $f "$name $s"
  }
  puts $f "tv $n"; puts $f "pc [reg pc]"; close $f
  file rename -force $dir/state.tmp $dir/state.txt
}
proc tick {} {
  global dir n pos last log
  incr n
  if {![debug read memory @TITLE@]} {
    set fr [rd16 @FRAME@]
    if {$fr != $last} { set last $fr; puts $log "f $fr [format %04x [rd16 @HASH@]]"; flush $log }
  } else { set last -1 }
  if {$n % 5 == 0} dump
  if {[file exists $dir/cmd.txt]} {
    set c [open $dir/cmd.txt r]; seek $c $pos
    while {[gets $c l] >= 0} {
      set pos [tell $c]
      set w [split $l " "]
      switch -- [lindex $w 0] {
        down { keymatrixdown [lindex $w 1] [lindex $w 2] }
        up { keymatrixup [lindex $w 1] [lindex $w 2] }
        poke { set a [lindex $w 1]; foreach x [lrange $w 2 end] { debug write memory $a $x; incr a } }
        snap { set o [open $dir/vram.bin w]; fconfigure $o -translation binary; puts -nonewline $o [debug read_block VRAM 0 0x4000]; close $o }
        exit { dump; exit }
      }
    }
    close $c
  }
  after time 0.02 tick
}
after time 0.02 tick
'''


def until(cond, secs, step=0.25, *ms):
    t = time.time()
    while time.time() - t < secs:
        for m in ms: m.read()
        if cond(): return True
        time.sleep(step)
    for m in ms: m.read()
    return cond()


def is_code(c): return len(c) == 4 and all(65 <= x <= 90 for x in c)


class MSX:
    """an openMSX with the SM-X Wi-Fi and the ESPUNAPI ROM, in real time: its keys, its memory (read every
    fifth TV frame, every game frame's hash logged) through a Tcl script and files in its folder"""
    kind = 'MSX'
    keys = NAMES

    def __init__(self, role, build_dir=None, relay=None, machine=None):
        build_dir = build_dir or os.environ.get('MSX_BUILD') or os.path.join(ROOT, 'build', 'msx')
        task = os.environ.get('TASK')
        self.dir = os.path.join(ROOT, 'build', 'msxnet', f'match_{task + "_" if task else ""}{role}')
        shutil.rmtree(self.dir, ignore_errors=True); os.makedirs(self.dir)
        com = os.path.join(self.dir, 'bomber.com')
        shutil.copy(os.path.join(build_dir, 'bomber.com'), com)
        relay = relay or os.environ.get('RELAY', '127.0.0.1:' + os.environ.get('RELAY_PORT', '8765'))
        set_relay.main([com, relay])
        mapf = os.path.join(build_dir, 'bomber.map')
        self.sym = {v: z88dk_sym(mapf, '_' + v) for v in VARS}
        self.role, self.flushes, self.read_to, self.state = role, [], 0, {}
        open(os.path.join(self.dir, 'cmd.txt'), 'w').close()
        tcl = (TCL.replace('@DIR@', self.dir).replace('@TITLE@', str(self.sym['title_mode']))
               .replace('@FRAME@', str(self.sym['frame_no'])).replace('@HASH@', str(self.sym['state_hash']))
               .replace('@VARS@', ' '.join(f'{v} {self.sym[v]} {k}' for v, k in VARS.items() if self.sym.get(v) is not None)))
        open(os.path.join(self.dir, 'net.tcl'), 'w').write(tcl)
        roms = os.path.join(self.dir, 'share', 'systemroms')          # the ROM where openMSX looks for it
        os.makedirs(roms); shutil.copy(ROM, roms)
        disk = openmsx.boot_disk(com, os.path.join(self.dir, 'disk'))
        env = dict(os.environ, SDL_AUDIODRIVER='dummy', SDL_VIDEODRIVER='dummy', OPENMSX_USER_DATA=os.path.join(self.dir, 'share'))
        env.pop('WAYLAND_DISPLAY', None)
        env.setdefault('OPENMSX_SYSTEM_DATA', os.path.join(os.path.dirname(os.path.dirname(openmsx.OPENMSX)), 'share'))
        machine = machine or os.environ.get('MACHINE', 'C-BIOS_MSX1_EU_DISK')
        slot = os.environ.get('SLOT')                                     # (exta, extb: the first, the second cartridge slot)
        ext = ['-command', f'ext{"ab"[int(slot) - 1]} smxwifi'] if slot else ['-ext', 'smxwifi']
        self.p = subprocess.Popen(['nice', '-n', '19', openmsx.OPENMSX, '-machine', machine] + ext
                                  + ['-diska', disk, '-script', os.path.join(self.dir, 'net.tcl')],
                                  stdout=open(os.path.join(self.dir, 'openmsx.log'), 'w'), stderr=subprocess.STDOUT,
                                  env=env, cwd=self.dir)
        atexit.register(self.close)
        if signal.getsignal(signal.SIGTERM) == signal.SIG_DFL:
            signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))
        t = time.time()
        while time.time() - t < 60 and self.read().get('net_device', b'\0')[0] != 3: time.sleep(0.5)
        if self.r8('net_device') != 3:
            self.close()
            sys.exit(f'the {role} MSX found no network (net_device {self.r8("net_device")}, UNAPI implementations '
                     f'{self.r8("tu_found")}, kind {self.r8("u_kind")}; {self.dir}/openmsx.log)')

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
    def press(self, k): self.cmd('down %d %d' % KEYS[self.keys.get(k, k)])
    def release(self, k): self.cmd('up %d %d' % KEYS[self.keys.get(k, k)])
    def tap(self, k, secs=0.25): self.press(k); time.sleep(secs); self.release(k); time.sleep(secs)

    def snap(self, png=None):
        """the screen (a VRAM dump, rendered): build/msxnet/match_<role>/screen.png"""
        self.cmd('snap'); time.sleep(0.5)
        try: openmsx.screen2_png(open(os.path.join(self.dir, 'vram.bin'), 'rb').read(), png or os.path.join(self.dir, 'screen.png'))
        except (OSError, ImportError): pass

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

    def close(self):
        if self.p.poll() is None:
            try: os.kill(self.p.pid, signal.SIGCONT)
            except OSError: pass
            self.p.send_signal(signal.SIGTERM)
            try: self.p.wait(5)
            except subprocess.TimeoutExpired: self.p.kill(); self.p.wait()

    def cut(self):
        """the link cut: the whole openMSX stopped (SIGSTOP), its sockets left open and silent, as a Wi-Fi gone
        dead (the others see it gone); resume() goes on"""
        os.kill(self.p.pid, signal.SIGSTOP)

    def resume(self): os.kill(self.p.pid, signal.SIGCONT)


if __name__ == '__main__':
    SECS = int(sys.argv[1]) if len(sys.argv) > 1 else 30
    LOCAL_H, LOCAL_J = int(os.environ.get('LOCAL_HOST', 1)), int(os.environ.get('LOCAL_JOIN', 1))
    host = MSX('host')
    try: join = MSX('join')
    except SystemExit: host.close(); raise
    both = (host, join)
    ok = True
    try:
        print(f'host: UNAPI in slot {host.r8("u_slot")} (kind {host.r8("u_kind")}); join: slot {join.r8("u_slot")}', flush=True)
        host.wr('menu_mode', [1]); host.wr('menu_net', [1]); host.wr('menu_local', [LOCAL_H])
        time.sleep(0.3)
        host.tap('fire'); time.sleep(1); host.tap('RETURN')       # the code entry, then RETURN (blank): a random code
        if not until(lambda: is_code(host.rd('net_code', 4)), 40, 0.25, host):
            host.snap(); sys.exit(f'host: no room (code {host.rd("net_code", 4)}, s_state {host.r8("s_state")}; {host.dir})')
        code = host.rd('net_code', 4); print(f'host room {code.decode()}', flush=True)
        join.wr('menu_net', [2]); join.wr('menu_local', [LOCAL_J]); time.sleep(0.3)
        join.tap('fire')
        if not until(lambda: join.rd('net_code', 4) == b'----', 20, 0.25, join): sys.exit(f'join: no code entry ({join.rd("net_code", 4)})')
        join.wr('net_code', code)
        if not until(lambda: join.rd('net_code', 4) == code, 5, 0.1, join): sys.exit(f'join: the code not taken ({join.rd("net_code", 4)})')
        for _ in range(5):
            join.tap('RETURN', 0.3)
            if until(lambda: join.r8('s_state') >= 2 and join.rd('net_code', 4) == code, 15, 0.25, join): break
        else:
            ls = join.rd('lobby_lines', 8 * 31)
            join.snap()
            sys.exit(f'join: not in the room (s_state {join.r8("s_state")}, the lines '
                     + ' | '.join(ls[i * 31:(i + 1) * 31].split(b'\0')[0].decode('latin-1').strip() for i in range(8)) + f'; {join.dir})')
        print(f'join in room {code.decode()}, slot {join.r8("net_slot")}', flush=True)
        time.sleep(2)
        for _ in range(12):
            if host.r8('title_mode'): host.tap('fire')
            if until(lambda: host.r8('title_mode') == 0 and join.r8('title_mode') == 0, 8, 0.25, host, join): break
        else: sys.exit('the match did not start')
        print(f'in game: delay host {host.r8("net_delay")} join {join.r8("net_delay")}, seats {host.rd("net_table", 4).hex()}', flush=True)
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
        early = [name for name, m in (('host', host), ('join', join)) if m.r8('title_mode') != 0]   # (a match must not end
        for m in both:                                                                                # before its time)
            for f, h in m.new_frames():
                if f % HP: hashes[id(m)][f // HP * HP] = h
        hh, jh = hashes[id(host)], hashes[id(join)]
        common = sorted(set(hh) & set(jh))
        mism = [f for f in common if hh[f] != jh[f]]
        for name, m, f in (('host', host, f0[0]), ('join', join, f0[1])):
            frames = m.r16('frame_no') - f
            print(f'{name}: {frames} game frames in {secs:.0f} s ({frames / secs:.1f} a second, 16.7 at full speed); abort {m.r8("net_abort")}', flush=True)
        print(f'{len(common)} hashed frames compared, {len(mism)} mismatches' + (f' (first at {mism[0]})' if mism else ''), flush=True)
        if early: print(f'the match ended early, after {secs:.0f} of {SECS} s, on the {" and the ".join(early)}', flush=True)
        ok = not early and bool(common) and not mism and not any(m.r8('net_abort') for m in both) and len(common) >= SECS / 4
        if os.environ.get('FORFEIT') or os.environ.get('CUT'):
            def gone(m):
                p = m.rd('players', 64)
                return sum(1 << i for i in range(4) if p[i * 16] and p[i * 16 + 1] == 0)
            jslot = join.r8('net_slot')
            t1 = time.time()
            if os.environ.get('FORFEIT'):
                join.press('break'); time.sleep(1.2); join.release('break')
                what = 'forfeit'
                jok = until(lambda: join.r8('title_mode') == 1 and join.r8('s_state') >= 2, 20, 0.25, join)
                print(f'forfeit: the joiner {"in its lobby, in the room" if jok else "NOT in its lobby"} '
                      f'(title_mode {join.r8("title_mode")}, s_state {join.r8("s_state")}, abort {join.r8("net_abort")})', flush=True)
            else:
                what = 'cut link'
                join.cut()                                                # the joiner silent: the host sees it gone
            hok = until(lambda: gone(host) & (1 << jslot) and host.r8('title_mode') == 0, 30, 0.25, host)
            t2 = time.time()
            if what == 'cut link':
                join.resume()                                             # back: the relay has dropped it meanwhile
                jok = until(lambda: join.r8('s_state') <= 1, 40, 0.5, join)   # (CONNECTION LOST: out of the room)
                print(f'cut link: the joiner {"CONNECTION LOST after %.1f s" % (time.time() - t2) if jok else "never lost the connection"} '
                      f'once resumed (s_state {join.r8("s_state")})', flush=True)
                join.snap()
            for _ in range(40):
                host.tap('fire', 0.3)
                if until(lambda: host.r8('title_mode') == 1 and host.r8('s_state') >= 2, 3, 0.5, host): break
            on = not host.r8('net_abort') and host.r8('title_mode') == 1 and host.r8('s_state') >= 2
            host.snap()
            print(f'{what}: the host {"sees the joiner gone after %.1f s" % (t2 - t1) if hok else "does NOT see the joiner gone"} '
                  f'and {"wins the match, in its lobby" if on else "does NOT end the match"} (gone {gone(host):04b}, s_state {host.r8("s_state")})', flush=True)
            ok = ok and jok and hok and on
    finally:
        for m in both: m.close()
    sys.exit(0 if ok else 1)
