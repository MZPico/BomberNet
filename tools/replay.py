#!/usr/bin/env python3
"""Replay a .bnr recording (from the host simulator) on the Z80 build in
mz800emu and compare the state hash frame by frame.

  tools/replay.py build/replay/dm2s.bnr [build/c/bomber.mzf] [build/c/bomber.map]

It runs at the emulator's top speed, a frame in milliseconds: a frame that takes REPLAY_FRAME_S seconds (default 30)
of wall time, an answer of the emulator EMU_TIMEOUT (default here 30), or a match that has not begun after 500 frames on the title, fails it, saying where it was, with a
picture (build/par/TASK.png under tools/ci/par.py, else build/replay_hung.png): never a replay that hangs.
"""
import sys, os, base64
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ.setdefault('EMU_TIMEOUT', '30')                   # an answer of the emulator: at its top speed, at once
from emu import Emu, EmuTimeout, sym_from_map

rec_path = sys.argv[1]
mzf = sys.argv[2] if len(sys.argv) > 2 else 'build/c/bomber.mzf'
mapf = sys.argv[3] if len(sys.argv) > 3 else 'build/c/bomber.map'
data = open(rec_path, 'rb').read()
assert data[:4] == b'BNR1', 'not a BNR1 file'
seed = data[4] | (data[5] << 8); mode = data[6]; nplayers = data[7]
inputs = data[8:12]; hash_period = data[12]
records = [data[16 + i * 6:22 + i * 6] for i in range((len(data) - 16) // 6)]
print(f'{rec_path}: seed {seed:04x} mode {mode} players {nplayers} inputs {list(inputs)} hash every {hash_period}, {len(records)} frames')

S = lambda n: sym_from_map(mapf, n)
F = S('_flush_screen')
e = Emu()
e.load_mzf(mzf)
def rd(a, n): return base64.b64decode(e.mem(a, n)['data_b64'])
def wr(a, bs): e.call('mem_write', {'addr': a, 'data_hex': bytes(bs).hex()})
STEP = float(os.environ.get('REPLAY_FRAME_S', 30))
k = 0; mismatches = 0; started = False; title = 0; waiting = 'the title'


def stuck(why):
    shot = f'build/par/{os.environ["TASK"]}.png' if os.environ.get('TASK') else 'build/replay_hung.png'
    try: e.screenshot(shot); shot = f', its screen: {shot}'
    except Exception as x: shot = f' (no screenshot: {x})'
    print(f'REPLAY STUCK at game frame {k} of {len(records)} ({mismatches} mismatches so far), waiting for '
          f'{waiting}: {why}{shot}', flush=True)
    sys.exit(3)


try:
    for _ in range(4): e.run_until(F, max_seconds=STEP)
    wr(S('_menu_mode'), [mode]); wr(S('_menu_players'), [nplayers]); wr(S('_menu_inputs'), inputs)
    wr(S('_match_seed'), [seed & 0xff, seed >> 8]); wr(S('_hash_period'), [hash_period])
    wr(S('_joy_type'), [1 if nplayers > 2 else 0]); wr(S('_replay_active'), [1])
    # what an earlier match leaves behind (a hit spot, a network abort): the next match must not depend on it
    wr(S('_hit_x'), [9]); wr(S('_hit_y'), [5]); wr(S('_net_abort'), [7])
    TM, SH, RK, FN = S('_title_mode'), S('_state_hash'), S('_replay_keys'), S('_frame_no')
    e.press('SPACE')
    waiting = 'the match to begin (SPACE held on the title)'
    while k < len(records):
        e.run_until(F, max_seconds=STEP)
        if rd(TM, 1)[0]:
            if started: break                                 # the match is over: back on the title
            title += 1
            if title > 500: stuck('still on the title after 500 frames')
            continue
        if not started: started = True; e.release('SPACE'); waiting = 'the next frame flush'   # first game flush = record 0
        h = rd(SH, 2); h = h[0] | (h[1] << 8)
        rec = records[k]
        fh = rec[4] | (rec[5] << 8)
        if h != fh:
            mismatches += 1
            if mismatches <= 10:
                fn = rd(FN, 2); fn = fn[0] | (fn[1] << 8)
                print(f'HASH MISMATCH at game frame {k} (frame_no {fn}): file {fh:04x}, z80 {h:04x}')
        wr(RK, rec[:4])
        k += 1
        if k % 50 == 0: print(f'  {k} frames, {mismatches} mismatches', flush=True)
    print(f'done: {k} frames compared, {mismatches} mismatches')
    sys.exit(1 if mismatches else 0)
except EmuTimeout as x:
    stuck(x)
finally:
    e.close()
