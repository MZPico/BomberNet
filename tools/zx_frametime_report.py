#!/usr/bin/env python3
"""Summarise the CSVs of tools/zx_frametime.py.

  tools/zx_frametime_report.py build/ft/fusex_dm4_zx.csv [build/ft/zxemu_dm4_zx.csv ...]
Times in ms, at the clock the CSV records (mhz, tv_tstates).
  work    sync return .. next sync entry (everything the frame does)
  period  sync return .. next sync return (60 ms when on time)
  late    the game's own test: 3 or more TV frames gone at the sync's entry
"""
import sys, csv

def pct(v, q):
    v = sorted(v); return v[min(len(v) - 1, int(len(v) * q))]

def load(path):
    rows = [{k: (float(v) if k == 'mhz' else int(v)) if v not in ('', None) else None for k, v in r.items()}
            for r in csv.DictReader(open(path))]
    if not rows or rows[0].get('mhz') is None: sys.exit(f'{path}: no mhz column (written by an older zx_frametime.py)')
    mhz = rows[0]['mhz']; tv = rows[0]['tv_tstates'] / mhz
    fr = []
    for a, b in zip(rows, rows[1:]):
        if a['sync'] is None or a['sync_ret'] is None or b['sync'] is None: continue
        d = {'k': a['k'], 'game': a.get('logic_ret') is not None}
        d['flush'] = (a['flush_ret'] - a['flush']) / mhz if a.get('flush_ret') is not None and a.get('flush') is not None else 0
        d['colours'] = (a['sync'] - a['flush_ret']) / mhz if a.get('flush_ret') is not None else 0
        d['wait'] = (a['sync_ret'] - a['sync']) / mhz
        d['parts'] = d['game'] and all(a.get(c) is not None for c in ('begin_ret', 'input_ret')) and b.get('flush') is not None
        if d['parts']:
            d['begin'] = (a['begin_ret'] - a['sync_ret']) / mhz
            d['input'] = (a['input_ret'] - a['begin_ret']) / mhz
            d['logic'] = (a['logic_ret'] - a['input_ret']) / mhz
            d['rest'] = (b['flush'] - a['logic_ret']) / mhz
        d['work'] = (b['sync'] - a['sync_ret']) / mhz        # this frame's logic + the next picture's flush
        d['period'] = (b['sync_ret'] - a['sync_ret']) / mhz
        d['late'] = ((b['f_in'] - a['f_out']) & 0xff) >= 3
        d['lost'] = max(0, ((b['f_in'] - a['f_out']) & 0xff) - 3)
        d['flushwork'] = (b['sync'] - b['flush']) / mhz if b.get('flush') is not None else 0   # flush + colours
        fr.append(d)
    total = sum(d['period'] for d in fr)
    return fr, total, tv

def show(path):
    fr, total, tv = load(path)
    g = [d for d in fr if d['game']]
    late = [d for d in fr if d['late']]
    over = sum(max(0, d['period'] - 3 * tv) for d in fr)
    mins = total / 60000
    w = [d['work'] for d in fr]
    print(f"{path}: {len(fr)} frames ({len(g)} with logic), {total / 1000:.1f} s of play")
    print(f"  work ms: median {pct(w, .5):.1f}  90% {pct(w, .9):.1f}  99% {pct(w, .99):.1f}  max {max(w):.1f}")
    print(f"  late (>=3 TV frames at the sync): {len(late)} = {len(late) / mins:.0f}/min ({len(late) / len(fr) * 100:.1f} %); "
          f"TV frames lost (game's count) {sum(d['lost'] for d in fr)}; time over 60 ms {over:.0f} ms = {over / total * 100:.1f} % slower")
    hist = [0] * 8
    for x in w: hist[min(7, int(x // 10))] += 1
    print('  work histogram (10 ms bins, last 70+): ' + ' '.join(str(h) for h in hist))
    parts = ['flush', 'colours', 'begin', 'input', 'logic', 'rest']
    g = [d for d in g if d['parts']]                     # (a CSV without the per-part points: no split)
    if g:
        print('  game frames, mean ms: ' + '  '.join(f"{p} {sum(d[p] for d in g) / len(g):.1f}" for p in parts)
              + f"   | median: " + '  '.join(f"{p} {pct([d[p] for d in g], .5):.1f}" for p in parts))
    else:
        print('  game frames: no per-part times in this CSV')
    lg = [d for d in g if d['late']]
    if lg:
        print('  late game frames, mean ms: ' + '  '.join(f"{p} {sum(d[p] for d in lg) / len(lg):.1f}" for p in parts))
    fw = [d['flushwork'] for d in fr]
    print(f"  flush+colours only (what lockstep_zx.py calls work): median {pct(fw, .5):.1f} 90% {pct(fw, .9):.1f} max {max(fw):.1f}")
    return fr

res = {p: show(p) for p in sys.argv[1:]}
if len(sys.argv) == 3:                                   # two runs of one recording: frame by frame
    a, b = (res[p] for p in sys.argv[1:])
    n = min(len(a), len(b))
    r = sorted(a[i]['work'] / b[i]['work'] for i in range(n) if a[i]['k'] == b[i]['k'])
    rf = sorted(a[i]['flush'] / b[i]['flush'] for i in range(n) if a[i]['flush'] and b[i]['flush'])
    print(f"ratio {sys.argv[1]} / {sys.argv[2]}: work median {pct(r, .5):.2f} (10% {pct(r, .1):.2f}, 90% {pct(r, .9):.2f}); "
          + (f"flush median {pct(rf, .5):.2f}" if rf else "flush: not in both"))
