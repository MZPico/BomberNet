#!/usr/bin/env python3
"""Time the game's frames on FuseX or on tools/zxemu.py (both emulate
contended memory, and agree frame by frame) while a .bnr recording replays, and split each frame into
its parts by T-state timestamps at breakpoints:

  flush    flush_screen entry .. its return            (picture to the screen)
  colours  .. plat_frame_sync entry                    (players_colours, hud_colours)
  wait     plat_frame_sync entry .. its return         (idle; ~0 when the frame is late)
  begin    .. sim_frame_begin return                   (timers, HUD, composite_frame)
  input    .. input_poll return
  logic    .. frame_logic_ return                      (bombs, AI, players, drawing into the buffer)
  rest     .. next flush_screen entry

  tools/zx_frametime.py fusex|zxemu REC [BUILD] [OUT.csv]
  BUILD defaults to build/zx; a build with a bank6 file is a 128K.
  FUSEX=path: a FuseX with tools/fusex-bombernet.patch (its GDB server's
  'tstates' monitor command). FUSEX_VIDEO=dummy|xvfb.
  QUIET=1 no tones; NOHASH=1 no state hash (as local play); MACHINE=pentagon
  (FuseX only) no contention; SUB=fn,... time each function's callees.
  The CSV carries the clock (mhz) and the TV frame's length (tv_tstates).
"""
import os, sys, csv, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from zxemu import sym_from_map, ORG

backend, rec_path = sys.argv[1], sys.argv[2]
BUILD = sys.argv[3] if len(sys.argv) > 3 else 'build/zx'
OUT = sys.argv[4] if len(sys.argv) > 4 else None
is128 = os.path.exists(os.path.join(BUILD, 'bank6'))
MACHINE = os.environ.get('MACHINE')                 # FuseX machine instead (e.g. pentagon: no contention)
if MACHINE and backend != 'fusex': sys.exit('MACHINE= needs fusex (zxemu has only the 48K and the 128K)')
FL = 71680 if MACHINE == 'pentagon' else 70908 if is128 else 69888
MHZ = 3500.0 if MACHINE == 'pentagon' else 3546.9 if is128 else 3500.0
MAP = os.path.join(BUILD, 'bomber.map')
S = lambda n: sym_from_map(MAP, n)
data = open(rec_path, 'rb').read()
assert data[:4] == b'BNR1'
seed = data[4] | (data[5] << 8); mode = data[6]; nplayers = data[7]
inputs = data[8:12]; hash_period = data[12]
records = [data[16 + i * 6:22 + i * 6] for i in range((len(data) - 16) // 6)]

binary = open(os.path.join(BUILD, 'bomber'), 'rb').read()
def ret_after_call(name, caller=None):
    """The return address of the one call to name (inside caller's first 64 bytes if given)."""
    target = S(name); pat = bytes([0xcd, target & 0xff, target >> 8]); out = []; i = binary.find(pat)
    while i >= 0:
        a = ORG + i + 3
        if caller is None or caller <= a < caller + 64: out.append(a)
        i = binary.find(pat, i + 1)
    if len(out) != 1: sys.exit(f'{len(out)} calls to {name} found{" in " + hex(caller) if caller else ""}, not one: the code changed')
    return out[0]
def call_before(ret, name):
    """ret's call is preceded by a call to name: that call's return address"""
    t = S(name); i = ret - ORG - 6
    if binary[i:i + 3] != bytes([0xcd, t & 0xff, t >> 8]):
        sys.exit(f'no call to {name} right before {hex(ret - 3)}: frame() changed (core/bomber.c)')
    return ret - 3

F, SYNC = S('_flush_screen'), S('_plat_frame_sync')
PF = S('_present_frame')
FLUSH_RET = ret_after_call('_flush_screen', PF)
SYNC_RET = ret_after_call('_plat_frame_sync', PF)
# frame(): present_frame, sim_frame_begin, input_poll, frame_logic_ in a row
LOGIC_RET = ret_after_call('_frame_logic_')
INPUT_RET = call_before(LOGIC_RET, '_input_poll')
BEGIN_RET = call_before(INPUT_RET, '_sim_frame_begin')
POINTS = {F: 'flush', FLUSH_RET: 'flush_ret', SYNC: 'sync', SYNC_RET: 'sync_ret',
          BEGIN_RET: 'begin_ret', INPUT_RET: 'input_ret', LOGIC_RET: 'logic_ret'}
TM, SH, RK = S('_title_mode'), S('_state_hash'), S('_replay_keys')
KEYS_A = S('_plat_keys_a')
FRAMES = 0x5c78


class FX:
    def __init__(self):
        from fusex import FuseX
        tap = os.path.join(BUILD, 'bomber.tap')
        self.fx = FuseX(tap, spectranet=False, video=os.environ.get('FUSEX_VIDEO', 'xvfb'),
                        machine=MACHINE or ('128' if is128 else '48'), extra=('--speed', '2000'))
        import atexit; atexit.register(self.fx.close)
        self.fx.attach(); self.fx.cont()
        time.sleep(8)                               # the tape loads (traps) and the title runs
    def setbp(self, a): self.fx.bp(a)
    def clearbp(self, a): self.fx.unbp(a)
    def run(self):
        """Continue to the next breakpoint: (pc, absolute T-states)."""
        self.fx.cont(); self.fx.wait_stop(120)
        pc = self.fx.regs()['pc']
        fr, ts = map(int, self.fx.monitor('tstates').split())
        return pc, fr * FL + ts
    def read(self, a, n): return self.fx.read(a, n)
    def write(self, a, d): self.fx.write(a, d)
    def ret_key(self, mask): self.fx.return_from_call(hl=mask)
    def halt(self): self.fx.halt()


class ZE:
    def __init__(self):
        from zxemu import ZX
        self.z = ZX(bank6=os.path.join(BUILD, 'bank6') if is128 else None)
        self.z.load(os.path.join(BUILD, 'bomber'))
        self.bps = set(); self.last = None
    def setbp(self, a): self.z.set_breakpoint(a); self.bps.add(a)
    def clearbp(self, a): self.bps.discard(a)          # the package cannot clear them: ignored instead
    def run(self):
        while True:
            pc = self.z.step()
            if pc in self.bps and (pc, self.z.now()) != self.last:
                self.last = (pc, self.z.now()); return pc, self.z.now()
    def read(self, a, n): return self.z.read(a, n, page=0)
    def write(self, a, d): self.z.poke(a, d, page=0)
    def ret_key(self, mask):                           # the pressed key instead of an answered call
        self.z.press('SPACE') if mask else self.z.release('SPACE')
    def halt(self): pass


m = FX() if backend == 'fusex' else ZE()
if backend == 'fusex':
    m.halt()
r16 = lambda a: (lambda b: b[0] | b[1] << 8)(m.read(a, 2))
# the title: four flushes, then the menu settings and SPACE (as tools/replay_zx.py)
m.setbp(F)
for _ in range(4):
    pc, t = m.run()
    if os.environ.get('DEBUG'): print('title flush', hex(pc), t, flush=True)
m.write(S('_menu_mode'), [mode]); m.write(S('_menu_players'), [nplayers]); m.write(S('_menu_inputs'), inputs)
m.write(S('_match_seed'), [seed & 0xff, seed >> 8]); m.write(S('_hash_period'), [hash_period])
m.write(S('_joy_type'), [1 if nplayers > 2 else 0]); m.write(S('_replay_active'), [1])
m.write(S('_hit_x'), [9]); m.write(S('_hit_y'), [5]); m.write(S('_net_abort'), [7])
if backend == 'fusex':
    m.setbp(KEYS_A)
    while True:
        pc, t = m.run()
        if os.environ.get("DEBUG"): print(hex(pc), t, m.read(TM, 1)[0], flush=True)
        if pc == KEYS_A: m.ret_key(0x10)
        elif pc == F and m.read(TM, 1)[0] == 0: break
    m.clearbp(KEYS_A)
else:
    m.ret_key(1)
    while True:
        pc, t = m.run()
        if pc == F and m.read(TM, 1)[0] == 0: break
    m.ret_key(0)
for a in POINTS: m.setbp(a)
if os.environ.get('QUIET'): m.write(S('_plat_tone'), b'\xc9')
NOHASH = os.environ.get('NOHASH')                   # NOHASH=1: no state hash, as in local play (not compared then)
if NOHASH: m.write(S('_hash_period'), [0])     # QUIET=1: no tones (plat_tone returns at once)
# SUB=_frame_logic_,_sim_frame_begin: also a breakpoint after every call these
# functions make; the time since the previous breakpoint goes to the callee
import re
code_syms = sorted((int(mm.group(2), 16), mm.group(1)) for mm in
                   (re.match(r'(_\w+)\s+= \$([0-9A-F]+) ; addr, \w+, [^,]*, [^,]*, code', l) for l in open(MAP)) if mm)
name_at = {a: n for a, n in code_syms}
SUBRET = {}
for fn in filter(None, os.environ.get('SUB', '').split(',')):
    a0 = S(fn); a1 = min(a for a, _ in code_syms if a > a0)
    for i in range(a0 - ORG, a1 - ORG - 2):
        if binary[i] == 0xcd:
            tgt = binary[i + 1] | binary[i + 2] << 8
            if tgt in name_at: SUBRET[ORG + i + 3] = name_at[tgt]
for a in SUBRET: m.setbp(a)
sub_t, sub_n, sub_max = {}, {}, {}
last_t = None
# now at the first game flush = record 0
frames = []                                         # one dict per flush
cur = {'flush': t, 'k': 0}
k = 0; mism = 0
def at_flush():
    global k, mism
    h = r16(SH); fh = records[k][4] | records[k][5] << 8
    if h != fh and not NOHASH:
        mism += 1
        if mism <= 5: print(f'HASH MISMATCH at record {k}: file {fh:04x}, here {h:04x}', flush=True)
    m.write(RK, records[k][:4]); k += 1
at_flush()
t0 = time.time()
while k < len(records):
    pc, t = m.run()
    name = POINTS.get(pc)
    if pc in SUBRET and last_t is not None:
        n = SUBRET[pc]; d = t - last_t
        sub_t[n] = sub_t.get(n, 0) + d; sub_n[n] = sub_n.get(n, 0) + 1; sub_max[n] = max(sub_max.get(n, 0), d)
    last_t = t
    if name == 'flush':
        if m.read(TM, 1)[0]: break
        frames.append(cur); cur = {'flush': t, 'k': k}
        at_flush()
    elif name == 'sync':
        cur['sync'] = t; cur['f_in'] = m.read(FRAMES, 1)[0]
    elif name == 'sync_ret':
        cur['sync_ret'] = t; cur['f_out'] = m.read(FRAMES, 1)[0]
    elif name: cur[name] = t
frames.append(cur)
print(f'{backend} {rec_path} {BUILD}: {k} records, {mism} mismatches, {time.time() - t0:.0f} s', flush=True)
if SUBRET:
    nf = len(frames); mhz = MHZ
    print('time after the previous breakpoint, per callee (ms per frame over all frames, calls per frame, max ms):')
    for n, v in sorted(sub_t.items(), key=lambda x: -x[1]):
        print(f'   {n:24} {v / nf / mhz:6.2f}  {sub_n[n] / nf:5.2f}  {sub_max[n] / mhz:6.1f}')
if OUT:
    cols = ['k', 'flush', 'flush_ret', 'sync', 'f_in', 'sync_ret', 'f_out', 'begin_ret', 'input_ret', 'logic_ret',
            'mhz', 'tv_tstates']
    with open(OUT, 'w', newline='') as f:
        w = csv.DictWriter(f, cols); w.writeheader()
        for fr in frames: w.writerow({**{c: fr.get(c, '') for c in cols}, 'mhz': MHZ, 'tv_tstates': FL})
sys.exit(1 if mism else 0)
