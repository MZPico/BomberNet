#!/usr/bin/env python3
"""The BBC Master build played in MAME (headless), keys pressed directly on
the emulated keyboard: the title, the menu (2 players: key set A and key
set B, deathmatch), a match where every key of both sets must move its
player (out of its corner and back) and both drop a bomb. Screenshots (title, menu, game, bombs, fire) go to
build/bbc/ (or --shots dir).

  tools/bbc_play.py [build/bbc/bomber.ssd] [--shots dir]

MAME, BBC_ROMS, LLVM_MOS as for tools/bbc_test.py."""
import os, re, shutil, subprocess, sys, tempfile

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
MAME = os.environ.get('MAME', 'mame')
ROMS = os.environ.get('BBC_ROMS', os.path.expanduser('~/src/bbc-roms'))
SDK = os.environ.get('LLVM_MOS', os.path.expanduser('~/src/llvm-mos-dl/llvm-mos'))
args = sys.argv[1:]
ssd = os.path.abspath(next((a for a in args if a.endswith('.ssd')), os.path.join(ROOT, 'build', 'bbc', 'bomber.ssd')))
shots = args[args.index('--shots') + 1] if '--shots' in args else os.path.dirname(ssd)
elf = os.path.join(os.path.dirname(ssd), 'bomber.elf')
nm = subprocess.run([f'{SDK}/bin/llvm-nm', elf], capture_output=True, text=True).stdout
PLAYERS = int(re.search(r'^([0-9a-f]+) \w players$', nm, re.M).group(1), 16)   # player_t: 16 bytes, x at 3, y at 4

# MAME's keyboard columns (its ioport fields)
KEYS = {'SHIFT': ':COL0', 'ESCAPE': ':COL0', 'W': ':COL1', 'A': ':COL1', 'S': ':COL1', 'D': ':COL2', 'E': ':COL2',
        'SPACE': ':COL2', 'COPY': ':COL9', 'RETURN': ':COL9', '←': ':COL9', '→': ':COL9', '↑': ':COL9', '↓': ':COL9'}
steps = []                                     # (frame, action, argument), TV frames of 20 ms
t = 0


def at(dt, action, arg=''):
    global t
    t += dt
    steps.append((t, action, arg))


def tap(k, hold=6, after=10):
    at(0, 'down', k); at(hold, 'up', k); at(after, 'wait')


def hold(k, frames):
    at(0, 'down', k); at(frames, 'up', k); at(15, 'pos', k)


at(1, 'down', 'SHIFT'); at(100, 'up', 'SHIFT')   # SHIFT+BREAK at power-on: the disc's !BOOT
at(650, 'snap', 'title')                        # (the loading: the code's 43 KB, the modem looked for; the title's first picture)
tap('↓'); tap('→')                              # PLAYERS (NETWORK is greyed out): 2
tap('↑'); tap('→')                              # MODE: deathmatch
at(10, 'snap', 'menu')
tap('SPACE', after=150)                         # the game
at(0, 'snap', 'game'); at(0, 'pos', 'start')
for k in ('→', '←', '↓', '↑'): hold(k, 24)        # player 1 (top left), key set A: out and back, each axis
for k in ('A', 'D', 'W', 'S'): hold(k, 24)        # player 2 (bottom right), key set B
tap('COPY', after=2); hold('↓', 24)             # bombs (key set A fires with COPY beside key set B), and away
tap('E', after=2); hold('W', 24)
at(0, 'snap', 'bombs')
for i in range(1, 5): at(30, 'snap', f'fire{i}')
at(5, 'exit')

lua = ['local sp = manager.machine.devices[":maincpu"].spaces["program"]',
       'local ports = manager.machine.ioport.ports', 'local n = 0', 'local out = io.open("@OUT@", "w")',
       'local steps = {' + ', '.join(f'{{{f}, "{a}", "{k}"}}' for f, a, k in steps) + '}',
       'local keys = {' + ', '.join(f'["{k}"] = ports["{p}"].fields["{k}"]' for k, p in KEYS.items()) + '}',
       'local i = 1',
       'emu.register_frame_done(function()',
       '  n = n + 1',
       '  while steps[i] and steps[i][1] <= n do',
       '    local a, k = steps[i][2], steps[i][3]',
       '    if a == "down" then keys[k]:set_value(1) elseif a == "up" then keys[k]:clear_value()',
       '    elseif a == "snap" then manager.machine.video:snapshot(); out:write("snap " .. k .. "\\n")',
       '    elseif a == "pos" then',
       '      local s = "pos " .. k',
       f'      for p = 0, 3 do s = s .. " " .. sp:read_u8({PLAYERS} + 16 * p + 3) .. "," .. sp:read_u8({PLAYERS} + 16 * p + 4) end',
       '      out:write(s .. "\\n")',
       '    elseif a == "exit" then out:close(); manager.machine:exit() end',
       '    i = i + 1',
       '  end',
       'end)']
tmp = tempfile.mkdtemp(prefix='bbc_play_')
try:
    res = os.path.join(tmp, 'out.txt')
    open(os.path.join(tmp, 'play.lua'), 'w').write('\n'.join(lua).replace('@OUT@', res))
    env = dict(os.environ, SDL_VIDEODRIVER='dummy', SDL_AUDIODRIVER='dummy')
    env.pop('WAYLAND_DISPLAY', None); env.pop('DISPLAY', None)
    subprocess.run(['nice', '-n', '19', MAME, 'bbcm', '-rompath', ROMS, '-flop1', ssd, '-video', 'none', '-sound', 'none',
                    '-nothrottle', '-skip_gameinfo', '-seconds_to_run', str(t // 50 + 10), '-snapsize', '640x512',
                    '-nvram_directory', os.path.join(tmp, 'nvram'), '-cfg_directory', os.path.join(tmp, 'cfg'),
                    '-snapshot_directory', os.path.join(tmp, 'snap'), '-autoboot_script', os.path.join(tmp, 'play.lua')],
                   capture_output=True, text=True, env=env, cwd=tmp, timeout=600)
    lines = open(res).read().split('\n') if os.path.exists(res) else []
    sdir = os.path.join(tmp, 'snap', 'bbcm')
    snaps = sorted(os.listdir(sdir)) if os.path.isdir(sdir) else []
    names = [l.split()[1] for l in lines if l.startswith('snap ')]
    os.makedirs(shots, exist_ok=True)
    for name, f in zip(names, snaps): shutil.copy(os.path.join(sdir, f), os.path.join(shots, f'{name}.png'))
    samples = [(l.split()[1], [tuple(map(int, p.split(','))) for p in l.split()[2:]]) for l in lines if l.startswith('pos ')]   # in order
finally:
    shutil.rmtree(tmp, ignore_errors=True)
fails = []


def check(what, ok):
    print(f'{"ok  " if ok else "FAIL"} {what}')
    if not ok: fails.append(what)


MOVES = (('→', 0, 0, 1), ('←', 0, 0, -1), ('↓', 0, 1, 1), ('↑', 0, 1, -1),
         ('A', 1, 0, -1), ('D', 1, 0, 1), ('W', 1, 1, -1), ('S', 1, 1, 1))
labels = [l for l, _ in samples]
check('the run finished', labels[:1 + len(MOVES)] == ['start'] + [k for k, *_ in MOVES])
if labels[:1 + len(MOVES)] == ['start'] + [k for k, *_ in MOVES]:
    for i, (k, p, axis, sign) in enumerate(MOVES):    # each move against the sample just before it
        prev, now = samples[i][1], samples[i + 1][1]
        check(f'key {k}: player {p + 1} {prev[p]} -> {now[p]}', (now[p][axis] - prev[p][axis]) * sign > 0)
print(f'screenshots in {shots}')
sys.exit(1 if fails else 0)
