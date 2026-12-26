#!/usr/bin/env python3
"""Replay a .bnr recording (from the host simulator) on the MSX build in
openMSX and compare the state hash frame by frame, as tools/replay_cpc.py
does on the CPC. BOMBER.COM boots from an MSX-DOS 1 disk on a C-BIOS MSX1
with a disk drive (tools/openmsx.py); the whole replay runs inside openMSX,
in a Tcl breakpoint command on flush_screen (no round trip per frame),
headless and unthrottled.

  tools/replay_msx.py REC [build/msx/bomber.com] [build/msx/bomber.map]
  MACHINE=C-BIOS_MSX1_EU_DISK (50 Hz; C-BIOS_MSX1_DISK: 60 Hz)
  NOHASH=1       no state hash (local play's frames), nothing compared
  SAMPLE=1       the functions' shares of the frames' work (the program counter sampled)
  PROF=1         the flush's composing time
  TIMES=1        the frame's work (from the frame sync's tick to its next call) and the flush, in ms
  SHOT=file.png  the screen at game frame SHOT_AT (default 200, or the last)
"""
import glob, os, re, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from check_sizes import z88dk_sym
import openmsx

rec_path = os.path.abspath(sys.argv[1])
com = os.path.abspath(sys.argv[2] if len(sys.argv) > 2 else 'build/msx/bomber.com')
mapf = sys.argv[3] if len(sys.argv) > 3 else os.path.splitext(com)[0] + '.map'
MACHINE = os.environ.get('MACHINE', 'C-BIOS_MSX1_EU_DISK')
TIMES = os.environ.get('TIMES')
SHOT = os.environ.get('SHOT')
SHOT_AT = int(os.environ.get('SHOT_AT', '200'))
DUMP_EVERY = int(os.environ.get('DUMP_EVERY', '100'))   # the screen checked (and KEEP_SCREENS=DIR: kept) every so many game frames
PROF = os.environ.get('PROF')
SAMPLE = os.environ.get('SAMPLE')
NOHASH = os.environ.get('NOHASH')   # no state hash, none compared: the frame as in local play (for TIMES)   # the program counter every 0.31 ms of MSX time in game frames: the functions' shares   # the flush's parts: from fm_group to fg_send (the composition), to the flush's end

data = open(rec_path, 'rb').read()
assert data[:4] == b'BNR1', 'not a BNR1 file'
seed = data[4] | (data[5] << 8); mode = data[6]; nplayers = data[7]
inputs = data[8:12]; hash_period = data[12]
records = [data[16 + i * 6:22 + i * 6] for i in range((len(data) - 16) // 6)]
print(f'{rec_path}: seed {seed:04x} mode {mode} players {nplayers} hash every {hash_period}, {len(records)} frames')

names = ['flush_screen', 'menu_mode', 'menu_players', 'menu_inputs', 'match_seed', 'hash_period', 'joy_type',
         'replay_active', 'hit_x', 'hit_y', 'net_abort', 'title_mode', 'state_hash', 'replay_keys', 'frame_no',
         'plat_frame_sync', 'last_tick', 'msx_flush_end', 'msx_groups', 'shadow_vram', 'msx_pcol']
sym = {}
for n in names:
    a = z88dk_sym(mapf, '_' + n)
    assert a is not None, f'_{n} not in {mapf}'
    sym[n] = a

recs = ' '.join(f'{{{r[0]} {r[1]} {r[2]} {r[3]} {r[4] | (r[5] << 8)}}}' for r in records)
w = lambda a, vals: '; '.join(f'debug write memory {a + i} {v}' for i, v in enumerate(vals))
shot_at = min(SHOT_AT, len(records) - 1)
DUMP = 'set o [open $outdir/vram.bin w]; fconfigure $o -translation binary; puts -nonewline $o [debug read_block VRAM 0 0x4000]; close $o'
tcl = f'''
set recs [list {recs}]
proc dump {{name}} {{
  global outdir
  set o [open $outdir/screen_$name.bin w]; fconfigure $o -translation binary
  puts -nonewline $o [debug read_block VRAM 0 0x3800]; puts -nonewline $o [debug read_block memory {sym['shadow_vram']} 1000]; puts -nonewline $o [debug read_block memory {sym['msx_pcol']} 960]
  puts -nonewline $o [binary format c [debug read memory {sym['title_mode']}]]; close $o
}}
set flushes 0; set k 0; set mism 0; set started 0; set msgs ""; set times ""; set t0 0; set tf 0; set flushed 0; set g0 0
proc finish {{}} {{
  global k mism msgs times outdir
  set o [open $outdir/result.txt w]; puts $o "$msgs"; if {{!$::nofast}} {{ puts $o "too fast VRAM accesses: $::toofast" }} else {{ puts $o "too fast VRAM accesses: NOT WATCHED (no VDP.too_fast_vram_access_callback)" }}; puts $o [format "game frames with a tone sounding at the flush: %d (mixer %02x)" $::tones $::mixer]; if {{$::pg}} {{puts $o [format "flush: compared %d, groups %d (composed anew %d) %.1f ms from a group to its output, %.1f ms in all" $::pcmp $::pg $::pnew [expr {{$::tc*1000}}] [expr {{$::tfl*1000}}]]}}; puts $o "done: $k frames compared, $mism mismatches"; close $o
  set o [open $outdir/times.txt w]; puts $o $times; close $o
  set o [open $outdir/trace.txt w]; puts $o $::trace; close $o
  set o [open $outdir/pcs.txt w]; puts $o $::pcs; close $o
  exit
}}
proc rd16 {{a}} {{ expr {{[debug read memory $a] | ([debug read memory [expr {{$a + 1}}]] << 8)}} }}
proc step {{}} {{
  global flushes k mism started recs msgs tf outdir
  set tf [machine_info time]; set ::flushed 1; set ::inflush 1
  incr flushes
  if {{$flushes == 30}} {{ dump title }}
  if {{$flushes == 31}} {{
    {w(sym['menu_mode'], [mode])}; {w(sym['menu_players'], [nplayers])}; {w(sym['menu_inputs'], list(inputs))}
    {w(sym['match_seed'], [seed & 0xff, seed >> 8])}; {w(sym['hash_period'], [0 if NOHASH else hash_period])}
    {w(sym['joy_type'], [1 if nplayers > 2 else 0])}; {w(sym['replay_active'], [1])}
    {w(sym['hit_x'], [9])}; {w(sym['hit_y'], [5])}; {w(sym['net_abort'], [7])}
    keymatrixdown 8 0x01
    return
  }}
  if {{$flushes < 31}} return
  if {{[debug read memory {sym['title_mode']}]}} {{
    if {{$started}} {{ append msgs "back on the title\\n"; finish }}
    return
  }}
  if {{!$started}} {{ set started 1; keymatrixup 8 0x01 }}
  if {{$k % {DUMP_EVERY} == {DUMP_EVERY - 1}}} {{ dump f$k }}
  set r [lindex $recs $k]
  if {{[debug read {{PSG regs}} 8] || [debug read {{PSG regs}} 9] || [debug read {{PSG regs}} 10]}} {{ incr ::tones }}; set ::mixer [debug read {{PSG regs}} 7]
  set h [rd16 {sym['state_hash']}]
  if {{!{1 if NOHASH else 0} && $h != [lindex $r 4]}} {{
    incr mism
    if {{$mism <= 10}} {{ append msgs [format "HASH MISMATCH at game frame %d (frame_no %d): file %04x, msx %04x\\n" $k [rd16 {sym['frame_no']}] [lindex $r 4] $h] }}
  }}
  for {{set i 0}} {{$i < 4}} {{incr i}} {{ debug write memory [expr {{{sym['replay_keys']} + $i}}] [lindex $r $i] }}
  {('if {$k == ' + str(shot_at) + '} { ' + DUMP + ' }') if SHOT else ''}
  incr k
  if {{$k >= [llength $recs]}} finish
}}
proc tick {{}} {{ global t0; set t [machine_info time]; if {{$::started && $t0 > 0}} {{ append ::times "p [expr {{($t - $t0) * 1000}}]\\n" }}; set t0 $t; set ::inwork 1 }}
proc work {{}} {{
  global t0 times started; set ::inwork 0
  if {{$started && $t0 > 0 && $::flushed && ![debug read memory {sym['title_mode']}]}} {{ set ::flushed 0; append times "w [expr {{([machine_info time] - $t0) * 1000}}] $::k\\n" }}
}}
proc fend {{}} {{
  global tf times started; set ::inflush 0
  if {{$started && ![debug read memory {sym['title_mode']}]}} {{ set g [debug read memory {sym['msx_groups']}]; append times "f [expr {{([machine_info time] - $tf) * 1000}}]\\ng [expr {{($g - $::g0) & 255}}]\\n" }}; set ::g0 [debug read memory {sym['msx_groups']}]
}}
set pcs ""; set inwork 0; set inflush 0; set trace ""; set tt 0
proc sample {{}} {{ if {{$::started && $::inwork && (!{1 if os.environ.get("SAMPLE") == "flush" else 0} || $::inflush)}} {{ set pg [expr {{[reg pc] >> 14}}]; append ::pcs "[expr {{(([debug read ioports 0xa8] >> (2 * $pg)) & 3) != ([debug read memory [expr {{0xf341 + $pg}}]] & 3) ? 65535 : [reg pc]}}]:$::k " }}; after time 0.00031 sample }}
{'after time 1 sample' if SAMPLE else ''}
set tones 0; set mixer 0; set nofast 0; set toofast 0; set pcmp 0; set pnew 0; set pg 0; set pc 0; set tc 0; set tfl 0; set tg 0
proc pgroup {{}} {{ incr ::pg; set ::tg [machine_info time] }}
proc psend {{}} {{ if {{$::tg > 0}} {{ incr ::pc; set ::tc [expr {{$::tc + [machine_info time] - $::tg}}]; set ::tg 0 }} }}
proc pcmp {{}} {{ incr ::pcmp }}
proc pend {{}} {{ set ::tfl [expr {{$::tfl + [machine_info time] - $::tf}}] }}
proc toofast {{args}} {{ incr ::toofast; append ::msgs [format "too fast VRAM access at PC %04x, frame %d\\n" [reg pc] $::k] }}
if {{[catch {{set VDP.too_fast_vram_access_callback toofast}}]}} {{ set ::nofast 1 }}
debug set_bp {sym['flush_screen']} {{}} {{step}}
{f"debug set_watchpoint write_mem {sym['last_tick']} {{}} {{tick}}" if TIMES or SAMPLE else ''}
{f"debug set_bp {sym['plat_frame_sync']} {{}} {{work}}" if TIMES or SAMPLE else ''}
{f"debug set_bp {sym['msx_flush_end']} {{}} {{fend}}" if TIMES or SAMPLE else ''}
{('debug set_bp ' + str(z88dk_sym(mapf, 'fm_group')) + ' {} {pgroup}; debug set_bp ' + str(z88dk_sym(mapf, 'fg_send')) + ' {} {psend}; debug set_bp ' + str(z88dk_sym(mapf, 'fg_new')) + ' {} {incr ::pnew}; debug set_bp ' + str(z88dk_sym(mapf, 'fm_cmp')) + ' {} {pcmp}; debug set_bp ' + str(sym['msx_flush_end']) + ' {} {pend}') if PROF else ''}
{''.join('debug set_bp ' + str(z88dk_sym(mapf, n)) + ' {} {if {$::k >= ' + os.environ.get('TRACE', '0') + ' && $::k < ' + os.environ.get('TRACE', '0') + ' + 2} { set t [machine_info time]; append ::trace "' + n + ' [format %.0f [expr {($t - $::tt) * 3579545}]]\\n"; set ::tt $t }}\n' for n in os.environ.get('TRACE_AT', 'fm_group,fg_new,fg_send,fm_out24,fm_rows0,_msx_flush_end,_flush_screen,fg_col,fm_prep').split(',')) if os.environ.get('TRACE') else ''}
after time 3000 {{ global msgs; append msgs "TIMEOUT (3000 s of MSX time)\\n"; finish }}
'''
import tempfile
outdir = tempfile.mkdtemp(prefix='replay_msx')
p, tmp = openmsx.run(f'set outdir {{{outdir}}}\n' + tcl, com, MACHINE)
res_f = os.path.join(outdir, 'result.txt')
if not os.path.exists(res_f):
    print(p.stdout[-2000:], p.stderr[-2000:]); sys.exit(2)
res = open(res_f).read().strip()
print(res)
if TIMES:
    t = open(os.path.join(outdir, 'times.txt')).read().split('\n')
    for kind, name in (('w', 'frame work'), ('f', 'flush'), ('g', 'groups drawn'), ('p', 'frame period')):
        v = sorted(float(l.split()[1]) for l in t if l.startswith(kind + ' '))
        if v:
            q = lambda f: v[min(len(v) - 1, int(f * len(v)))]
            u = '' if kind == 'g' else ' ms'
            print(f'{name}: {len(v)} frames, median {q(0.5):.1f}{u}, 90th {q(0.9):.1f}, 99th {q(0.99):.1f}, max {v[-1]:.1f}'
                  + (f', over 60 ms: {sum(x > 60 for x in v)}' if kind == 'w' else '') + (f', mean of the on-time ones {sum(x for x in v if x < 70) / max(1, sum(x < 70 for x in v)):.1f}' if kind == 'p' else ''))
    fl = [float(l.split()[1]) for l in t if l.startswith('f ')]; gl = [int(l.split()[1]) for l in t if l.startswith('g ')]
    by = {}
    for f_, g_ in zip(fl, gl): by.setdefault(min(g_, 12), []).append(f_)
    if os.environ.get('LATE_LIST'):
        ws = [l.split() for l in t if l.startswith('w ')]
        print('late frames (work, flush, groups):', [(round(float(w_[1])), round(fl[i]) if i < len(fl) else None, gl[i] if i < len(gl) else None) for i, w_ in enumerate(ws) if float(w_[1]) > 60])
    print('flush by groups drawn (median ms): ' + ', '.join(f'{g_}: {sorted(v)[len(v) // 2]:.1f}' for g_, v in sorted(by.items())))
if os.environ.get('TRACE'): print(' | '.join(open(os.path.join(outdir, 'trace.txt')).read().split('\n')))
if os.environ.get('KEEP_SCREENS'):   # the dumps kept, for a comparison of two builds
    import shutil; os.makedirs(os.environ['KEEP_SCREENS'], exist_ok=True)
    for f in glob.glob(os.path.join(outdir, 'screen_*.bin')): shutil.copy(f, os.environ['KEEP_SCREENS'])
if SAMPLE:
    import re, collections
    syms = sorted((int(m.group(2), 16), m.group(1)) for m in (re.match(r'(\S+)\s+= \$([0-9A-F]+) ; addr, \w+, , \S+, code', l) for l in open(mapf)) if m)
    import bisect
    addrs = [a for a, _ in syms]
    pk = [tuple(int(y) for y in x.split(':')) for x in open(os.path.join(outdir, 'pcs.txt')).read().split()]
    late = set()
    if os.environ.get('SAMPLE_LATE'):   # only the frames whose work ran over 60 ms
        for l in open(os.path.join(outdir, 'times.txt')).read().split('\n'):
            if l.startswith('w ') and float(l.split()[1]) > 60: late.add(int(l.split()[2]))
        pk = [x for x in pk if x[1] in late or x[1] - 1 in late]
    pcs = [x[0] for x in pk]
    c = collections.Counter('(another slot: the BIOS, the disk ROM, in the interrupt)' if pc == 65535 else syms[bisect.bisect_right(addrs, pc) - 1][1] if pc >= addrs[0] else f'{pc:04x}' for pc in pcs)
    if os.environ.get('RAWPC'): print(collections.Counter(f'{pc:04x}' for pc in pcs if pc != 65535).most_common(12))
    for n, k in c.most_common(int(os.environ.get("TOP", "25"))): print(f'{k * 100 / len(pcs):5.1f} %  {n}')
if SHOT and os.path.exists(os.path.join(outdir, 'vram.bin')):
    openmsx.screen2_png(open(os.path.join(outdir, 'vram.bin'), 'rb').read(), SHOT)
    print('screenshot:', SHOT)
elif SHOT: print('no screenshot: the replay ended before game frame', shot_at)
# the screen checked against the flush's rule, independently: every 100th game frame and the title, the VRAM's
# pattern and colour bytes of rows 0-23 as c/platform/msx/tables.c renders the cells shadow_vram says are shown. Not
# checked: a group with a cell the own figures' blink forgot (FFh: drawn the next frame), the colours of a group
# with a cell in a player's colour (msx_pcol) and those of the bar's row (the status line's colours after the flush)
tsrc = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'c', 'platform', 'msx', 'tables.c')).read()
def tab(n):
    i = tsrc.index(n + '['); j = tsrc.index('};', i)
    return bytes(int(x, 16) for x in re.findall(r'0x[0-9a-f]{2}', tsrc[tsrc.index('{', i):j]))
GLY, TABS = tab('msx_glyphs'), {0: tab('msx_game_tab'), 1: tab('msx_title_tab')}


def column_colours(tb, cm, co, pm, po):
    """the 8 colour bytes of a column: main cell cm, other co (codes), their parts of it pm, po (8 lines each)"""
    (colm, flm), (colo, flo) = tb[4 * cm:4 * cm + 2], tb[4 * co:4 * co + 2]
    out = []
    for l in range(8):
        if colm == colo or not flo & 3: out.append(colm); continue
        if not flm & 3: out.append(colo); continue
        if not (pm[l] or flm & 1): out.append(colo)
        elif not (po[l] or flo & 1): out.append(colm)
        else: out.append(colo if flo & 0x80 and not flm & 0x80 else colm)
    return out


bad_screens = []; screens = groups = colour_groups = 0
for f in sorted(glob.glob(os.path.join(outdir, 'screen_*.bin'))):
    d = open(f, "rb").read(); vram, pcol, tm = d[:0x3800], d[0x3800 + 1000:0x3800 + 1960], d[-1]
    shadow = d[0x3800:0x3800 + 1000]
    tb = TABS[tm]; screens += 1
    wrong = wrongc = 0
    for r in range(24):
        for g in range(10):
            cells = shadow[r * 40 + g * 4:r * 40 + g * 4 + 4]
            if 0xff in cells: continue
            groups += 1
            w = [[GLY[tb[4 * c + 2] * 8 + l] for l in range(8)] for c in cells]
            for l in range(8):
                bits = (w[0][l] << 16) | (w[1][l] << 10) | (w[2][l] << 4) | (w[3][l] >> 2)
                for b in range(3):
                    if vram[r * 256 + (1 + 3 * g + b) * 8 + l] != (bits >> (16 - 8 * b)) & 255: wrong += 1
            if (r == 23 and not tm) or any(pcol[r * 40 + g * 4 + k] for k in range(4)): continue
            colour_groups += 1
            parts = [([w[0][l] for l in range(8)], [w[1][l] >> 6 for l in range(8)], cells[0], cells[1]),
                     ([(w[1][l] << 2) & 0xf0 for l in range(8)], [w[2][l] >> 4 for l in range(8)], cells[1], cells[2]),
                     ([w[3][l] >> 2 for l in range(8)], [(w[2][l] << 4) & 0xc0 for l in range(8)], cells[3], cells[2])]
            for b, (pm, po, cm, co) in enumerate(parts):
                want = column_colours(tb, cm, co, pm, po)
                got = vram[0x2000 + r * 256 + (1 + 3 * g + b) * 8:][:8]
                wrongc += sum(1 for x, y in zip(want, got) if x != y)
    if wrong or wrongc: bad_screens.append(f'{os.path.basename(f)}: {wrong} pattern bytes, {wrongc} colour bytes wrong')
print(f'screens checked: {screens} ({groups} groups, the colours of {colour_groups})' + (', ' + '; '.join(bad_screens) if bad_screens else ', all as the cells say'))
if not screens or not colour_groups: bad_screens.append('nothing checked')
# recordings that outlast their match: the frame the match ends at (back on the title), every other one to its end
ENDS = {'coop2-score.bnr': 397}
m = re.search(r'done: (\d+) frames compared, (\d+) mismatches', res)
fast = re.search(r'too fast VRAM accesses: (\d+)', res)
ok = (m and (int(m.group(1)) == len(records) or int(m.group(1)) == ENDS.get(os.path.basename(rec_path)) and 'back on the title' in res)
      and m.group(2) == '0' and 'TIMEOUT' not in res
      and fast and fast.group(1) == '0' and not bad_screens)
if not ok: print(f'FAIL: wanted the {ENDS.get(os.path.basename(rec_path), len(records))} frames compared, no mismatch, no timeout, no too fast VRAM access, the screens as their cells')
sys.exit(0 if ok else 1)
