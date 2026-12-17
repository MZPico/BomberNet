#!/usr/bin/env python3
"""Time from a key going down to the player's cell changing on the screen,
local play, on FuseX (contended) or tools/zxemu.py.

A recording replays for the other players (the load of a real match);
player 1's keys are ours: rest a few frames, then hold a direction until the
player has moved, then let go. The key is "read" where the game reads it
(input_poll: replay_keys stand in for the keyboard there); the press itself
can have come at any moment since the previous read, so each trial gives a
range of lags, sampled uniformly. "On the screen" = the flush has written
the first group of four cells that holds the player's new position (a
breakpoint after flush_screen's group writer); the TV picture shows it up to
20 ms later still, when the beam passes (not counted).

  tools/zx_keylag.py fusex|zxemu REC [BUILD]
  QUIET=1 no tones; P1=1 only player 1 plays; TRIALS=n moves to time (150);
  FRAMES=n at most this many frames (3000).
Needs the flush's group writer labels fz_group, fz_crow, fz_g3
(c/platform/zx/plat_zx.c).
"""
import os, sys, time, random
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from zxemu import sym_from_map, ORG

backend, rec_path = sys.argv[1], sys.argv[2]
BUILD = sys.argv[3] if len(sys.argv) > 3 else 'build/zx'
is128 = os.path.exists(os.path.join(BUILD, 'bank6'))
FL = 70908 if is128 else 69888
MHZ = 3546.9 if is128 else 3500.0
MAP = os.path.join(BUILD, 'bomber.map')
S = lambda n: sym_from_map(MAP, n)
data = open(rec_path, 'rb').read()
assert data[:4] == b'BNR1', f'{rec_path}: not a BomberNet recording'
seed = data[4] | (data[5] << 8); mode = data[6]; nplayers = data[7]
inputs = data[8:12]; hash_period = data[12]
records = [data[16 + i * 6:22 + i * 6] for i in range((len(data) - 16) // 6)]
binary = open(os.path.join(BUILD, 'bomber'), 'rb').read()
def ret_after_call(name):
    """The return address of the one call to name."""
    target = S(name); pat = bytes([0xcd, target & 0xff, target >> 8]); out = []; i = binary.find(pat)
    while i >= 0: out.append(ORG + i + 3); i = binary.find(pat, i + 1)
    if len(out) != 1: sys.exit(f'{len(out)} calls to {name} found, not one: the code changed')
    return out[0]

F, TM, RK, PL, IP = S('_flush_screen'), S('_title_mode'), S('_replay_keys'), S('_players'), S('_input_poll')
SHADOW = S('_shadow_vram')
MAXF = int(os.environ.get('FRAMES', 3000))
GROUP_RET = ret_after_call('fz_group')
CROW, G3 = S('fz_crow'), S('fz_g3')
def logic_rets():
    """where frame_logic_ is done: after its call in frame(), or, when frame() ends in
    'jp _frame_logic_' (zsdcc), after every call of frame()"""
    name = '_frame_logic_' if '\n_frame_logic_ ' in open(MAP).read() else '_frame_logic'   # (PLAT_RUNAHEAD: frame_logic(guessed))
    t = S(name)
    if binary.find(bytes([0xcd, t & 0xff, t >> 8])) >= 0: return {ret_after_call(name)}
    f = S('_frame'); pat = bytes([0xcd, f & 0xff, f >> 8]); out = set(); i = binary.find(pat)
    while i >= 0: out.add(ORG + i + 3); i = binary.find(pat, i + 1)
    if not out: sys.exit('frame_logic_ found neither called nor at the end of frame(): the code changed')
    return out
LOGIC_RET = logic_rets()
KEYS_A = S('_plat_keys_a')
DIRS = [(0x02, 0, 1), (0x08, -1, 0), (0x04, 1, 0), (0x01, 0, -1)]      # down, left, right, up (KEY_* bits)

if backend == 'fusex':
    from fusex import FuseX
    import atexit
    fx = FuseX(os.path.join(BUILD, 'bomber.tap'), spectranet=False, video='dummy',
               machine='128' if is128 else '48', extra=('--speed', '2000'))
    atexit.register(fx.close)
    fx.attach(); fx.cont(); time.sleep(8); fx.halt()
    def run():
        fx.cont(); fx.wait_stop(120)
        pc = fx.regs()['pc']; fr, ts = map(int, fx.monitor('tstates').split())
        return pc, fr * FL + ts
    read = fx.read; write = fx.write; setbp = fx.bp
else:
    from zxemu import ZX
    z = ZX(bank6=os.path.join(BUILD, 'bank6') if is128 else None); z.load(os.path.join(BUILD, 'bomber'))
    bps = set()
    def setbp(a): z.set_breakpoint(a); bps.add(a)
    def run():
        while True:
            pc = z.step()
            if pc in bps: return pc, z.now()   # (a stop reported twice comes once: zxemu.py step)
    read = lambda a, n: z.read(a, n, page=0); write = lambda a, d: z.poke(a, d, page=0)

setbp(F)
for _ in range(4): run()
write(S('_menu_mode'), [mode]); write(S('_menu_players'), [nplayers]); write(S('_menu_inputs'), inputs)
write(S('_match_seed'), [seed & 0xff, seed >> 8]); write(S('_hash_period'), [hash_period])
write(S('_joy_type'), [1 if nplayers > 2 else 0]); write(S('_replay_active'), [1])
if backend == 'fusex':
    setbp(KEYS_A)
    while True:
        pc, t = run()
        if pc == KEYS_A: fx.return_from_call(hl=0x10)
        elif pc == F and read(TM, 1)[0] == 0: break
    fx.unbp(KEYS_A)
else:
    z.press('SPACE')
    while True:
        pc, t = run()
        if pc == F and read(TM, 1)[0] == 0: break
    z.release('SPACE')
if os.environ.get('QUIET'): write(S('_plat_tone'), b'\xc9')
for a in (IP, GROUP_RET, *LOGIC_RET): setbp(a)
rng = random.Random(1)
k = 0; state = 'rest'; n_rest = 3; dirs = []; trials = []; reads = []; blocked = 0
key = 0; pos0 = None; want = None; t_press_read = None; frames_held = 0; groups = []
t0 = time.time()
while k < MAXF and len(trials) < int(os.environ.get('TRIALS', 150)):
    pc, t = run()
    if pc == IP: reads.append(t); continue
    if pc == GROUP_RET: groups.append((t, read(CROW, 1)[0], read(G3, 1)[0] // 3)); continue
    if pc in LOGIC_RET: continue
    # a flush: the previous frame's logic is done, its picture goes out now
    if read(TM, 1)[0]: break
    p = read(PL, 7); alive = p[0] and p[5] < 6
    xy = (p[3], p[4])
    if state == 'held' and xy != pos0:            # moved in the last frame's logic: find its group in this flush
        groups = []
        while True:
            pc, t2 = run()
            if pc == IP: reads.append(t2); break   # (a flush with no matching group: should not happen)
            if pc == GROUP_RET:
                _, row, g = t2, read(CROW, 1)[0], read(G3, 1)[0] // 3
                if row in (xy[1], xy[1] + 1) and (4 * g <= xy[0] + 1 and xy[0] <= 4 * g + 3):
                    trials.append((t_prev_read, t_press_read, t2, frames_held)); break
        key = 0; state = 'rest'; n_rest = rng.randint(2, 3)
    elif state == 'held':
        frames_held += 1
        if frames_held > 6:                        # blocked: another direction
            blocked += 1; key = 0; state = 'rest'; n_rest = 2
    elif state == 'rest' and alive:
        n_rest -= 1
        if n_rest <= 0:
            sh = read(SHADOW, 960)              # what the screen shows = what move_player tests
            free = [d for d in DIRS if not any(sh[(xy[1] + d[2] + j) * 40 + xy[0] + d[1] + i] in (0x80, 0x88, 0x89)
                                               for i in (0, 1) for j in (0, 1))]
            if free:
                key = rng.choice(free)[0]; state = 'held'; pos0 = xy; frames_held = 0
            else: n_rest = 1
            t_prev_read = reads[-1] if reads else None   # the last read before the press
            t_press_read = None
    r = bytearray(records[k % len(records)][:4])
    if os.environ.get('P1'): r[1:] = b'\0\0\0'
    r[0] = key; write(RK, bytes(r)); k += 1
    if state == 'held' and t_press_read is None:
        pc, t3 = run()                              # the read of this frame: the press is seen here
        while pc != IP:
            if pc == GROUP_RET: pass
            pc, t3 = run()
        reads.append(t3); t_press_read = t3
print(f'{backend} {rec_path} {BUILD}{" QUIET" if os.environ.get("QUIET") else ""}: {len(trials)} trials, {blocked} blocked, '
      f'{k} frames, {time.time() - t0:.0f} s')
samp = []
trials = [x for x in trials if x[3] <= 1]          # a later move: held up by a bomb or a player
# a press lands in a moving frame or in the other one alike (players step every 2nd frame):
# both kinds weigh half, however many trials each had
for h in (0, 1):
    grp = [x for x in trials if x[3] == h]
    if not grp: continue                            # (no trial of this kind: the other weighs alone)
    for i in range(20000):
        tp, tr, tc, fh = grp[i % len(grp)]
        samp.append((tc - rng.uniform(tp, tr)) / MHZ)
samp.sort()
q = lambda v: samp[min(len(samp) - 1, int(len(samp) * v))]
print(f'  key down -> cell written: min {samp[0]:.0f} ms, 10% {q(.1):.0f}, median {q(.5):.0f}, mean {sum(samp) / len(samp):.0f}, '
      f'90% {q(.9):.0f}, max {samp[-1]:.0f}')
rd = sorted((tc - tr) / MHZ for tp, tr, tc, fh in trials)
wt = sorted((tr - tp) / MHZ for tp, tr, tc, fh in trials)
print(f'  read -> written: min {rd[0]:.0f} median {rd[len(rd) // 2]:.0f} max {rd[-1]:.0f} ms;  '
      f'read interval (the uniform wait): median {wt[len(wt) // 2]:.0f} max {wt[-1]:.0f} ms;  '
      f'frames held before the move: ' + str({h: sum(1 for x in trials if x[3] == h) for h in sorted({x[3] for x in trials})}))
for h in (0, 1):
    g = sorted((tc - (tp + tr) / 2) / MHZ for tp, tr, tc, fh in trials if fh == h)
    if not g: continue
    print(f'  pressed {"in a step frame" if h == 0 else "one frame before a step frame"}: {len(g)} trials, mean lag (press in the middle of the read interval) {sum(g) / len(g):.0f} ms, '
          f'read -> written median {sorted((tc - tr) / MHZ for tp, tr, tc, fh in trials if fh == h)[len(g) // 2]:.0f} ms')
