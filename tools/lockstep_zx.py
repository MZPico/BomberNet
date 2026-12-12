#!/usr/bin/env python3
"""Two emulated ZX Spectrums with a Spectranet play a network match through
the relay: A hosts, B joins by code, both ready up, then the state hashes of
both are compared frame by frame.

  tools/lockstep_zx.py [steps]           local relay (127.0.0.1:8765)
  RELAY=real tools/lockstep_zx.py        production, api.mzpico.com
  PLAYERS=3 LOCAL_A=2 LOCAL_B=1 ...      seats as in tools/lockstep_test.py
  B_BUILD=build/v020/build/zx ...        B runs another build (its bomber and bomber.map)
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
  BREAK_AT=40 ...                        A leaves with BREAK after 40 frames: A ends with
                                         MATCH LEFT, B with the other player gone
  CUT_AT=200 ...                         A's link goes silent after 200 frames, its connection
                                         kept open: both must end with CONNECTION LOST (9), about
                                         10 s (of A's emulated time) later
"""
import re, os, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from zxemu import ZX, sym_from_map, run_together

A_BUILD = os.environ.get('A_BUILD', 'build/zx')
M = os.path.join(A_BUILD, 'bomber.map')
S = lambda n: sym_from_map(M, n)
B_BUILD = os.environ.get('B_BUILD', 'build/zx')
SB = lambda n: sym_from_map(os.path.join(B_BUILD, 'bomber.map'), n)
N = int(sys.argv[1]) if len(sys.argv) > 1 else 60
PLAYERS, LOCAL_A, LOCAL_B = int(os.environ.get('PLAYERS', 2)), int(os.environ.get('LOCAL_A', 1)), int(os.environ.get('LOCAL_B', 1))
relay = None if os.environ.get('RELAY') == 'real' else ('127.0.0.1', 8765)
F, SYNC, TM, SH, FN = S('_flush_screen'), S('_plat_frame_sync'), S('_title_mode'), S('_state_hash'), S('_frame_no')
MN, MM, MP, ML, NC, NA, NAB, NS, NT, NTOT, NDLY = (S(n) for n in ('_menu_net', '_menu_mode', '_menu_players', '_menu_local',
    '_net_code', '_net_active', '_net_abort', '_net_slot', '_net_table', '_net_total', '_net_delay'))


# the game's variables are in page 0 (a 128K may stand in bank 6 when it is read)
def gr(z, addr, n): return z.read(addr, n, page=0)
def g8(z, addr): return gr(z, addr, 1)[0]
def g16(z, addr): return int.from_bytes(gr(z, addr, 2), 'little')
def gp(z, addr, data, page=0): z.poke(addr, data, page=page)

def inst(build, next_=False):
    b6 = os.path.join(build, 'bank6')
    esp = os.path.exists(b6) and 'stream_rx' in open(b6 + '.map').read()      # the ESP-01 driver in bank 6
    if next_ and not esp: sys.exit(f'{build}: a Next needs the ESP driver in bank 6 (A_NEXT/B_NEXT)')
    if esp and next_: esp = 'next'
    z = ZX(spectranet=not esp, esp01=esp, relay=relay, bank6=b6 if os.path.exists(b6) else None)
    z.load(os.path.join(build, 'bomber'))
    return z


def frames(n, *ms):                        # n frames on each, the machines running side by side
    run_together(ms, [F if z is a else FB for z in ms], n)


def tap(z, key, n=3, *others):
    z.press(key); frames(n, z, *others); z.release(key); frames(1, z, *others)


t0 = time.time()
stack_short = False                                # STACK_MIN=n: fail when the stack left fewer bytes unused
a, b = inst(A_BUILD, os.environ.get('A_NEXT') == '1'), inst(B_BUILD, os.environ.get('B_NEXT') == '1')
FB, TMB, SHB, FNB, NSB, NAB_B, NDLY_B = (SB(n) for n in ('_flush_screen', '_title_mode', '_state_hash', '_frame_no',
    '_net_slot', '_net_abort', '_net_delay'))
BSS = {a: S('__BSS_END_tail'), b: SB('__BSS_END_tail')}
# stack watermark (page 0 on a 128K): up to 32 bytes under the stack pointer now (the program's stack is at the top)
TOP = {z: (z.sp - 32 if BSS[z] < z.sp - 32 <= 0xffff else 0xff00) for z in (a, b)}
for z in (a, b): z.poke(BSS[z], bytes([0xa5]) * (TOP[z] - BSS[z]), page=0)
frames(4, a, b)
gp(a, MM, [1]); gp(a, MP, [PLAYERS]); gp(a, MN, [1]); gp(a, ML, [LOCAL_A])
gp(b, SB('_menu_net'), [2]); gp(b, SB('_menu_local'), [LOCAL_B])
before = gr(a, NC, 4)
tap(a, 'SPACE', 4, b)                                            # A creates the room
for _ in range(600):                                             # the reply takes real time
    if gr(a, NC, 4) != before: break
    frames(1, a, b)
code = gr(a, NC, 4).decode(); print('room code', code, flush=True)
gp(b, SB('_net_code'), code.encode())
tap(b, 'SPACE', 4, a); frames(4, a, b); tap(b, 'SPACE', 4, a)  # B: code screen, join
for _ in range(600):
    if g8(b, NSB) == 1 and g8(a, S('_s_members')) >= 2: break
    frames(1, a, b)
print('slots: A', g8(a, NS), 'B', g8(b, NSB), flush=True)
frames(40, a, b)                                                 # lobby: delay measured, seats taken
tap(a, 'SPACE', 4, b); tap(b, 'SPACE', 4, a)                     # both ready (the host goes out last)
for _ in range(200):
    if g8(a, TM) == 0 and g8(b, TMB) == 0: break
    frames(1, a, b)
print('in game: title_mode', g8(a, TM), g8(b, TMB), 'net_active', g8(a, NA), g8(b, SB('_net_active')),
      '| seats', g8(a, NTOT), gr(a, NT, 4).hex(), '| delay', g8(a, NDLY), g8(b, NDLY_B), flush=True)
KEYS = os.environ.get('KEYS')
SETS = ({0x01: 'Q', 0x02: 'A', 0x08: 'O', 0x04: 'P', 0x10: 'SPACE'},      # key set A (local player 1)
        {0x01: '9', 0x02: '8', 0x08: '6', 0x04: '7', 0x10: '0'})          # key set B (local player 2)
if KEYS:
    kd = open(KEYS, 'rb').read(); krec = [kd[16 + i * 6:20 + i * 6] for i in range((len(kd) - 16) // 6)]
    kpos, held = {a: 0, b: 0}, {a: set(), b: set()}
else:
    a.press('P'); b.press('O')                                   # both walk: inputs cross the network
def drive(z, first):                               # at each flush: the next record's keys for z's local players
    if not KEYS: return
    r = krec[kpos[z] % len(krec)]; kpos[z] += 1
    want = {k for j in range(2) for bit, k in SETS[j].items() if r[first + j] & bit}
    for k in held[z] - want: z.release(k)
    for k in want - held[z]: z.press(k)
    held[z] = want
if os.environ.get('QUIET'):
    gp(a, S('_plat_tone'), b'\xc9'); gp(b, SB('_plat_tone'), b'\xc9')   # plat_tone returns at once
HP = 16
seen = {'A': {}, 'B': {}}
work, netw = [], []                                # A: flush and colours (flush .. frame sync), network (input_poll)
IP, UB = S('_input_poll'), S('_update_bombs')
for x in (SYNC, IP, UB): a.set_breakpoint(x)
PROF = {S(n): n for n in os.environ.get('PROF', '').split(',') if n}
for x in PROF: a.set_breakpoint(x)
prof, pcalls, open_calls = {}, {}, {}             # name -> T-states; return address -> (name, sp, start)
last = {}
def on_flush(i, z):                                # every frame of each machine
    name = 'AB'[i]
    f = g16(z, FN if z is a else FNB)
    if f >= HP: seen[name][(f // HP) * HP] = g16(z, SH if z is a else SHB).to_bytes(2, 'little').hex()
    drive(z, 0 if z is a else 2)
def step_a():                                      # A's own quanta, to time its frames
    pc = a.step()
    if pc in PROF and work:                         # an entry, in the game: its return is the address on the stack
        ret = a.read16(a.sp)
        if ret not in open_calls:
            open_calls[ret] = (PROF[pc], a.sp, a.now()); a.set_breakpoint(ret)
    if pc in open_calls and a.sp == open_calls[pc][1] + 2:
        n, _, t = open_calls.pop(pc)
        prof[n] = prof.get(n, 0) + a.now() - t; pcalls[n] = pcalls.get(n, 0) + 1
    if pc == SYNC:
        if 'flush' in last: work.append((a.now() - last.pop('flush')) / 3500.0)
    elif pc == IP: last['ip'] = a.now()
    elif pc == UB:
        if 'ip' in last: netw.append((a.now() - last.pop('ip')) / 3500.0)
    elif pc == F: last['flush'] = a.now(); on_flush(0, a); return 1
    return 0
done_a = done_b = 0
BREAK_AT = int(os.environ.get('BREAK_AT', 0))
CUT_AT = int(os.environ.get('CUT_AT', 0))
cut_t = cut_after = None
end = a.now() + 120 * 3500000
while (done_a < N or done_b < N) and a.now() < end:
    done_a += step_a()
    if BREAK_AT and done_a == BREAK_AT: a.press('CAPS SHIFT', 'SPACE')
    if CUT_AT and done_a == CUT_AT and cut_t is None: a.cut = True; cut_t = a.now()
    if cut_t is not None and cut_after is None and g8(a, NAB):   # when A gave up (before it hangs up)
        cut_after = (a.now() - cut_t) / 3500000
    if b.step() == FB: on_flush(1, b); done_b += 1
print(f'frames: A {g16(a, FN)} B {g16(b, FNB)} abort {g8(a, NAB)}/{g8(b, NAB_B)}', flush=True)
common = sorted(set(seen['A']) & set(seen['B']))
mism = [f for f in common if seen['A'][f] != seen['B'][f]]
for f in common: print(f'frame {f}: A {seen["A"][f]} B {seen["B"][f]} {"MISMATCH" if f in mism else "ok"}')
aborts = (g8(a, NAB), g8(b, NAB_B))
if len(work) > 20:
    w, nw = sorted(work[10:]), sorted(netw[10:])
    pc = lambda v, q: v[min(len(v) - 1, int(len(v) * q))]
    print(f'A: flush and colours (flush .. frame sync, not the frame\'s whole work: tools/zx_frametime.py), median {pc(w, .5):.1f} ms, 90th {pc(w, .9):.1f}, max {w[-1]:.1f}; '
          f'over 60 ms {sum(x > 60 for x in w)} of {len(w)} ({sum(x > 60 for x in w) / len(w) * 100:.0f} %); '
          f'network (input_poll) median {pc(nw, .5):.1f} ms, 90th {pc(nw, .9):.1f}')
    if PROF:
        for n, t in sorted(prof.items(), key=lambda x: -x[1]):
            print(f'   {n:22} {t / len(work) / 3500.0:5.2f} ms per frame, {pcalls[n] / len(work):5.1f} calls')
print(f'done: {N} steps, {len(common)} hashed frames compared, {len(mism)} mismatches; abort flags {aborts}; '
      f'{a.sn_calls + b.sn_calls} Spectranet calls; {time.time() - t0:.0f} s')
a.screenshot('build/zx_net_A.png'); b.screenshot('build/zx_net_B.png')
for name, z in (('A', a), ('B', b)):
    if z.esp: z.esp._deliver()
    if z.esp: print(f'{name}: ESP receive FIFO, bytes lost: {z.esp.lost}' + (f', sent with the UART set wrong: {z.esp.garbled}' if hasattr(z.esp, 'garbled') else ''))
    m = z.read(BSS[z], TOP[z] - BSS[z], page=0)
    used_from = next((BSS[z] + i for i, v in enumerate(m) if v != 0xa5), TOP[z])
    print(f'{name}: stack reached {used_from:04x} (marked up to {TOP[z]:04x}), {used_from - BSS[z]} bytes above the program left unused')
    if os.environ.get('STACK_MIN') and used_from - BSS[z] < int(os.environ['STACK_MIN']):
        print(f'{name}: FAIL: fewer than STACK_MIN={os.environ["STACK_MIN"]} bytes left unused'); stack_short = True
    if os.environ.get('STACK_DUMP'):                  # the deepest calls: the code addresses left in the stack's lowest part
        mp = os.path.join(A_BUILD if z is a else B_BUILD, 'bomber.map')
        code = sorted((int(m.group(2), 16), m.group(1)) for m in
                      (re.match(r'(_\w+)\s+= \$([0-9A-F]+) ; addr, public, [^,]*, \S+, code', l) for l in open(mp)) if m)
        top = z.read(used_from, 0x10000 - used_from, page=0)
        for off in range(0, min(len(top) - 1, 160), 2):
            w = top[off] | top[off + 1] << 8
            fn = max((c for c in code if c[0] <= w), default=None)
            if fn and w - fn[0] < 3000 and w > 0x5dc0: print(f'   {used_from + off:04x}: {w:04x} {fn[1]}+{w - fn[0]}')
if BREAK_AT:
    print(f'BREAK at frame {BREAK_AT}: A abort {aborts[0]} (7 = left), B abort {aborts[1]}, A title_mode {g8(a, TM)}')
    a.release('CAPS SHIFT', 'SPACE'); frames(30, a, b)
    if a.esp: print(f'A ESP-01 after it: transparent {a.esp.transparent}, connected {a.esp.sock is not None}, '
                    f'last commands {a.esp.commands[-3:]}')
    before = gr(a, NC, 4); tap(a, 'SPACE', 4, b)                # A hosts again (the menu kept its settings)
    for _ in range(600):
        if gr(a, NC, 4) != before: break
        frames(1, a, b)
    again = gr(a, NC, 4) != before
    print('A hosts again: room', gr(a, NC, 4).decode() if again else 'none')
    sys.exit(0 if aborts[0] == 7 and aborts[1] and not mism and again else 1)
for z in (a, b):
    if z.esp: z.esp._deliver()                                    # bytes due since the last read: into the FIFO, or lost
lost = any(z.esp and z.esp.lost for z in (a, b))                 # an ESP receive buffer overflowed
if CUT_AT:
    print(f'link cut at frame {CUT_AT}: A abort {aborts[0]} after {cut_after if cut_after is None else round(cut_after, 1)} s, '
          f'B abort {aborts[1]} (9 = CONNECTION LOST)')
    sys.exit(0 if aborts == (9, 9) and cut_after and 9 <= cut_after <= 12 and not mism and not lost else 1)
sys.exit(1 if mism or any(aborts) or not common or stack_short or lost else 0)
