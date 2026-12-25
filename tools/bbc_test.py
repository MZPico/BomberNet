#!/usr/bin/env python3
"""Replay recordings on the BBC Master 128 in MAME (docs/port-bbc.md): each is
built with tools/build_bbc.py --test, booted from its disc (SHIFT held at
power-on), replayed from the title on with every game frame's hash checked;
the figures are read from the machine's memory (plat_bbc.c's bbc_test) by a
Lua script once it is done, and a screenshot is saved.

  tools/bbc_test.py [recording.bnr ...] [--frames n] [--shots dir]

Default: every recording in tests/recordings. MAME (MAME, default mame) runs
headless (-video none) and as fast as it can; the figures are emulated time.
The ROMs: BBC_ROMS (default ~/src/bbc-roms), a MAME rompath with bbcm/
(mos320.ic24, mos320.cmos) and saa5050/ (docs/port-bbc.md: from b-em).
CFLAGS_BBC goes to the build (-DTEST_HASH_OFF: a standalone game)."""
import glob, os, re, shutil, subprocess, sys, tempfile

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
MAME = os.environ.get('MAME', 'mame')
ROMS = os.environ.get('BBC_ROMS', os.path.expanduser('~/src/bbc-roms'))
SDK = os.environ.get('LLVM_MOS', os.path.expanduser('~/src/llvm-mos-dl/llvm-mos'))

LUA = r'''
local sp = manager.machine.devices[":maincpu"].spaces["program"]
local shift = manager.machine.ioport.ports[":COL0"].fields["SHIFT"]
local n = 0
local function u16(a) return sp:read_u8(a) | (sp:read_u8(a + 1) << 8) end
local function u32(a) return u16(a) | (u16(a + 2) << 16) end
emu.register_frame_done(function()
  n = n + 1
  if n == 1 then shift:set_value(1) end           -- SHIFT+BREAK: the disc's !BOOT
  if n == 100 then shift:clear_value() end
  if n % 25 == 0 and sp:read_u8(@ADDR@) == 0x5a then
    local f = io.open("@OUT@", "w")
    f:write(string.format("bad %d %d late %d n %d flush %d work %d longest %d\nhist", sp:read_u8(@ADDR@ + 1),
      u16(@ADDR@ + 2), u16(@ADDR@ + 4), u16(@ADDR@ + 6), u32(@ADDR@ + 8), u32(@ADDR@ + 12), u16(@ADDR@ + 16)))
    for i = 0, 255 do f:write(" " .. u16(@ADDR@ + 18 + 2 * i)) end
    f:write(string.format("\nmismatch got %04x want %04x n %d\n", u16(@ADDR@ + 530), u16(@ADDR@ + 532), u16(@ADDR@ + 534)))
    f:close()
    manager.machine.video:snapshot()
    manager.machine:exit()
  end
end)
'''


def pct(hist, p):
    total, acc = sum(hist), 0
    for i, h in enumerate(hist):
        acc += h
        if acc * 100 >= total * p: return (i + 0.5) * 0.256
    return 0


def run(rec, frames, shots):
    name = os.path.basename(rec).rsplit('.', 1)[0]
    tmp = tempfile.mkdtemp(prefix='bbc_test_')
    try:
        b = ['--test', rec, '--out', tmp] + (['--frames', str(frames)] if frames else [])
        r = subprocess.run([sys.executable, os.path.join(ROOT, 'tools', 'build_bbc.py'), *b], capture_output=True, text=True)
        if r.returncode: print(r.stdout, r.stderr); return False
        nm = subprocess.run([f'{SDK}/bin/llvm-nm', os.path.join(tmp, 'bomber.elf')], capture_output=True, text=True).stdout
        addr = int(re.search(r'^([0-9a-f]+) \w bbc_test$', nm, re.M).group(1), 16)
        n_frames = int(re.search(r'REC_FRAMES (\d+)', open(os.path.join(tmp, 'rec_data.h')).read()).group(1))
        res = os.path.join(tmp, 'result.txt')
        lua = os.path.join(tmp, 'test.lua')
        open(lua, 'w').write(LUA.replace('@ADDR@', str(addr)).replace('@OUT@', res))
        env = dict(os.environ, SDL_VIDEODRIVER='dummy', SDL_AUDIODRIVER='dummy')
        env.pop('WAYLAND_DISPLAY', None); env.pop('DISPLAY', None)
        secs = 20 + n_frames * 0.07                       # emulated: the boot, 60 ms a frame and the late ones
        subprocess.run(['nice', '-n', '19', MAME, 'bbcm', '-rompath', ROMS, '-flop1', os.path.join(tmp, 'bomber.ssd'),
                        '-video', 'none', '-sound', 'none', '-nothrottle', '-skip_gameinfo', '-seconds_to_run', str(int(secs)),
                        '-nvram_directory', os.path.join(tmp, 'nvram'), '-cfg_directory', os.path.join(tmp, 'cfg'),
                        '-snapshot_directory', os.path.join(tmp, 'snap'), '-autoboot_script', lua],
                       capture_output=True, text=True, env=env, cwd=tmp, timeout=1800)
        if not os.path.exists(res):
            print(f'{name}: no result (the replay did not finish in {int(secs)} emulated seconds)'); return False
        line, hist, mm = open(res).read().split('\n')[:3]
        if 'want 0000' not in mm or 'n 0' not in mm: print(f'{name}: {mm}')
        v = list(map(int, re.findall(r'\d+', line)))
        bad, bad_frame, late, n, flush, work, longest = v
        hist = list(map(int, hist.split()[1:]))
        ok = not bad and n >= n_frames - 2              # (the first game frame is not timed, nor the last)
        print(f'{name}: {"OK" if ok else "MISMATCH at frame %d" % bad_frame if bad else "only %d of %d frames" % (n, n_frames)}, '
              f'{n} frames, work median {pct(hist, 50):.1f} ms, 90th {pct(hist, 90):.1f}, 99th {pct(hist, 99):.1f}, '
              f'longest {longest * 0.256:.1f}, mean {work / max(n, 1) / 1000:.1f} (flush {flush / max(n, 1) / 1000:.1f}), '
              f'{late} over 60 ms')
        if shots:
            os.makedirs(shots, exist_ok=True)
            for p in glob.glob(os.path.join(tmp, 'snap', '*', '*.png')): shutil.copy(p, os.path.join(shots, f'{name}-end.png'))
        return ok
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == '__main__':
    args = sys.argv[1:]
    frames = int(args[args.index('--frames') + 1]) if '--frames' in args else 0
    shots = args[args.index('--shots') + 1] if '--shots' in args else None
    recs = [a for a in args if a.endswith('.bnr')] or sorted(glob.glob(os.path.join(ROOT, 'tests', 'recordings', '*.bnr')))
    results = [run(r, frames, shots) for r in recs]
    sys.exit(0 if all(results) else 1)
