#!/usr/bin/env python3
"""The CPC's frame parts while a recording replays (the run-ahead experiment):
  tools/ra_cpc_frametime.py REC [build dir]   CPC_SLOW=1.2: the CPU 20 % slower (wait states)
begin = sim_frame_begin (timers, HUD, composite), logic = frame_logic_ (and frame_break),
flush = flush .. sync entry (flush, colours), wait = the sync."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cpcemu
SLOW = float(os.environ.get('CPC_SLOW', '1'))
if SLOW != 1:
    cpcemu.LINE_T = int(round(256 / SLOW)); cpcemu.INT_T = 52 * cpcemu.LINE_T; cpcemu.FRAME_T = 312 * cpcemu.LINE_T
from cpcemu import CPC, sym_from_map
rec_path = sys.argv[1]; d = sys.argv[2] if len(sys.argv) > 2 else 'build/cpc0'
mapf = os.path.join(d, 'bomber.map'); S = lambda n: sym_from_map(mapf, n)
data = open(rec_path, 'rb').read()
seed = data[4] | (data[5] << 8); mode = data[6]; nplayers = data[7]; inputs = data[8:12]; hash_period = data[12]
records = [data[16 + i * 6:22 + i * 6] for i in range((len(data) - 16) // 6)]
F, SYNC, SFB, IP, FL = S('_flush_screen'), S('_plat_frame_sync'), S('_sim_frame_begin'), S('_input_poll'), S('_frame_logic_')
z = CPC(); z.load(os.path.join(d, 'bomber.cpc'))
for _ in range(4): z.run_until(F)
z.poke(S('_menu_mode'), [mode]); z.poke(S('_menu_players'), [nplayers]); z.poke(S('_menu_inputs'), inputs)
z.poke(S('_match_seed'), [seed & 0xff, seed >> 8]); z.poke(S('_hash_period'), [hash_period])
z.poke(S('_joy_type'), [1 if nplayers > 2 else 0]); z.poke(S('_replay_active'), [1])
z.poke(S('_hit_x'), [9]); z.poke(S('_hit_y'), [5]); z.poke(S('_net_abort'), [7])
TM, SH, RK = S('_title_mode'), S('_state_hash'), S('_replay_keys')
z.press('SPACE')
k = 0; mism = 0; started = False
for x in (F, SYNC, SFB, IP, FL): z.set_breakpoint(x)
ev = []
while k < len(records):
    pc = z.step()
    if pc is None: continue
    if pc != F: ev.append((pc, z.now())); continue
    ev.append((F, z.now()))
    if z.read8(TM):
        if started: break
        continue
    if not started: started = True; z.release('SPACE'); ev = [(F, z.now())]
    if z.read16(SH) != (records[k][4] | records[k][5] << 8): mism += 1
    z.poke(RK, records[k][:4]); k += 1
if os.environ.get("DEBUG"): print([(hex(p), t) for p, t in ev[100:130]])
mhz = 4000.0 / SLOW
fr = []; cur = {}
for pc, t in ev:
    if pc == F:
        if {'F', 'SYNC', 'SFB', 'IP', 'FL'} <= set(cur): fr.append(dict(flush=(cur['SYNC'] - cur['F']) / mhz, begin=(cur['IP'] - cur['SFB']) / mhz,
                                                                    logic=(t - cur['FL']) / mhz, work=(t - cur['SYNCOUT']) / mhz + (cur['SYNC'] - cur['F']) / mhz))
        cur = {'F': t}
    elif pc == SYNC and 'SYNC' not in cur: cur['SYNC'] = t
    elif pc == SFB and 'SFB' not in cur: cur['SFB'] = t; cur['SYNCOUT'] = t
    elif pc == IP: cur['IP'] = t
    elif pc == FL: cur['FL'] = t
def pct(v, q): v = sorted(v); return v[min(len(v) - 1, int(len(v) * q))]
print(f'{rec_path} {d} slow {SLOW}: {k} frames, {mism} mismatches, {len(fr)} timed')
for key in ('flush', 'begin', 'logic', 'work'):
    v = [f[key] for f in fr]; print(f'  {key:6} mean {sum(v) / len(v):5.1f} median {pct(v, .5):5.1f} p90 {pct(v, .9):5.1f} max {max(v):5.1f} ms')
