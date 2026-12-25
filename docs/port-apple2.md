# BomberNet on the Apple II: plan and progress

The third 6502 machine after the Atari XL/XE and the C64 (#155), with
network play through FujiNet over SmartPort (step 2; an Uthernet II as the
alternative). See `docs/portability.md` for the rules it follows.

## Steps

1. **Local play**: the platform layer, the self-booting disk image, the
   title, 1-3 local players, sound, the 60 ms frame on PAL and NTSC; every
   recording replays with equal hashes; frame time and free memory measured.
   Done, see below.
2. **The network**: FujiNet's `N:` device over SmartPort behind `tcp.h`
   (the commands of `c/platform/atari/tcp_fujinet.c`), tested with
   FujiNet-PC's Apple build; an Uthernet II (W5100, emulated by AppleWin
   with libslirp) as the alternative. The program then needs the language
   card's 16 KB (below).
3. A real machine, a release; a ProDOS program (`BOMBER.SYSTEM`) next to
   the self-booting disk.

## The decisions (the owner's, December 2026)

| | decided | why |
|---|---|---|
| machine | a IIe with 64 KB at least (the enhanced IIe, the IIc and the IIgs too); the auxiliary 64 KB used where there is one, never needed | the II+ has no up and down arrows and no "key held" flag, and 48 KB leave no room for the network |
| screen | hi-res in colour, look A (below); players 3 and 4 hollow, for monochrome monitors; the white text 2 pixels wide | double hi-res has no more colour pixels across (140), costs twice the flush and needs 128 KB |
| toolchain | llvm-mos (the pinned v23.3.0), its apple2 target's compiler and library with our own link script | the Atari's and the C64's compiler, the shared 6502 code as it is |
| file | a self-booting ProDOS-order disk image (`.po`) now, a ProDOS program later | it boots from any block device: FujiNet, a hard disk or CFFA card, AppleWin |
| input | one keyboard player (the arrows, fire Open Apple or SPACE), up to two joysticks: 3 local players | the keyboard tells one key at a time |
| sound | the speaker, one tone a game frame (the 48K Spectrum's rule) | |
| timing | the IIe's vertical blank flag (`$C019`); the reference machine PAL (3 fields a frame), NTSC too (4,3,4,3,4) | |
| test bench | AppleWin's libretro core (`tools/applewin.py`); the IIc and IIgs untested | AppleWin brings its own ROMs and emulates neither |

## Step 1: local play

`c/platform/apple2/` (`plat_apple2.c`, `apple2.s`, `mem_apple2.c`,
`boot.s`, `apple2.ld`, the generated `tables.c`), built by
`tools/build_apple2.py` (llvm-mos `mos-apple2-clang -Os`): `build/apple2/bomber.po`.

**The disk image.** An 800 KB ProDOS-order image (a 3.5" disk or any
block device; AppleWin takes a 140 KB `.po` for a Disk II floppy, which the
boot block cannot read yet). Block 0 is our boot block (`boot.s`): the
device's firmware loads it to $0800 and starts it with the slot in X; it
reads the program's blocks through the same firmware's ProDOS block driver
($Cn00 + the byte at $CnFF) to $4000 on and starts it. No ProDOS: the game
takes the machine (restart to leave it). A Disk II floppy would need a
loader for its 256-byte boot sector.

**Memory** (64 KB, the language card unused so far):

| | |
|---|---|
| $0060-$00FF | the compiler's zero page |
| $0800-$09FF | the boot block, while loading |
| $0A00-$19FF | the screen bytes of every code (4 KB, made at each switch between title and game) |
| $1A00-$1FFF | the C stack (from $2000 down) |
| $2000-$3FFF | hi-res page 1 |
| $4000-$B44E | the program: 24.2 KB loaded and its variables (the test build to $BD5C) |
| $B44F-$BEFF | free: 2.7 KB ($BF00-$BFFF: llvm-mos's start-up code writes ProDOS's global page there) |
| $D000-$FFFF | the language card's 16 KB: free (step 2's network code goes there) |
| auxiliary $0800-$BFFF | the test's recording and frame figures (the test build only) |

**The screen**, look A: hi-res page 1, 40 x 24 cells of 7 x 8 pixels. A
cell is the MZ glyph with its rightmost column dropped (`tools/make_apple2_tables.py`
from the Amiga's tables, which come from the MZ's), in one of hi-res's
colours: a colour is the pixels of one phase of a pair (green and violet
palette 0, orange and blue palette 1: a byte's bit 7), lit where the glyph
has either pixel of the pair; white is the glyph's pixels made 2 wide
(single-pixel strokes show colour fringes). The walls violet, the bricks
and pillars orange; the players green, orange, blue and violet, players 3
and 4 hollow (their blocks' centres cut out, as the PC's CGA players), so
that a monochrome monitor tells them apart. The status line is drawn on
row 23 over the bottom wall (`PLAT_ROWS 24`, as on the Spectrum); the title
moves up a row. When the screen switches between title and game every
code's 16 screen bytes (8 lines, even and odd columns: the colour phase
alternates with each 7-pixel byte) are made into a table, from expansion
tables of every colour; the flush (`apple2.s`) then copies 8 bytes a
changed cell on lines $400 apart, about 110 cycles a cell, a title frame
compares all 960 cells. `plat_player_colour` and the status line's colours
draw a cell again in C, unless it already shows that colour (`a2_col`,
cleared by the flush where it draws).

Pictures (AppleWin, PAL, composite): `build/apple2/shots/` (`title.png`,
`game_start.png`, `game_bomb.png`), from a play session through
`tools/applewin.py`.

**Input.** The keyboard: `$C000` the last key, `$C010` bit 7 some key held
(the IIe's "any key down"); the arrows move while held, fire is Open Apple
(button 0, read on its own line at `$C061`, so it works while an arrow is
held) or SPACE. Joystick 1: paddles 0 and 1, fire its button 1 (and button
0 when the keyboard does not play: button 0 is Open Apple); joystick 2
through a splitter: paddles 2 and 3, button 2. The paddles are two samples
of their timers (`$C070`, `$C064`-`$C067`): run out by a third of the range
(0.94 ms) is left or up, still running at two thirds (1.88 ms) right or down;
1.9 ms, at most once in two TV fields (the timers must run out before they
start again), and only for a joystick a player plays with. ESC cancels,
DELETE or the left arrow deletes.

**Sound.** The speaker, clicked by the CPU: the MZ's tone (1108400 / ratio
Hz for len x 0.93 ms) as clicks half a period apart; in a game frame only
its first tone, at a third of its length (`PLAT_TONE_BUSY`).

**The clock.** The IIe has no timer interrupt; its vertical blank flag
(`$C019`, bit 7 low during the blank: 4.4 ms of 16.7 on NTSC, 7.8 of 20 on
PAL) is polled, and a blank counts when a poll sees it begin (`a2_poll`,
`PLAT_CLOCK a2_ticks`). A frame is 3 fields on PAL, 4,3,4,3,4 on NTSC; the
rate is measured at the start (about 484 loops of `a2_wait` a field on
NTSC, 577 on PAL). A blank that no poll sees makes its frame a field longer,
so the polls must come less than a blank apart. They are: the flush every group of changed cells (a title row every 8 cells), the frame's wait, the tones' clicks, the platform's own `memcpy`,
`memset` and `memcmp` (llvm-mos's are weak; every 128 bytes), every
function of the game (`-finstrument-function-entry-bare`: `a2_poll` is
`__cyg_profile_func_enter_bare`), `composite_frame` (linked with
`--wrap`) and `hash_run`: the state hash's byte loop, new in
`c/cpu/6502/loops.s` (`PLAT_ASM_HASH`; assembled with `CPU_POLL` it calls
`cpu_poll` every 32 bytes; the C version's loop over the records missed
NTSC's short blank). Checked by the replay test, which compares the blanks
the program counted with the fields that passed (below). The IIc and the
IIgs (the flag's sense inverted) are untested.

## The test bench

**AppleWin's libretro core**, built user-locally: `~/src/applewin`
(github.com/audetto/AppleWin, commit 21727fe, with the `imgui` submodule
for a font resource; `cmake -G Ninja -DBUILD_LIBRETRO=ON
-DENABLE_NETWORKING=OFF`, then `ninja applewin_libretro`), patched with
`tools/apple2/applewin-akd.patch`: its Linux keyboard told "a key is down"
only while a key waited unread, so `$C010` never showed a held key. No
packages needed. `tools/applewin.py` drives it from Python (ctypes, no
frontend, no window): frames, keys, joystick, main and auxiliary memory, the
CPU's program counter and cycle count, screenshots; options as the core's
(`applewin_machine`, `applewin_video_refresh_rate` 50Hz or 60Hz, ...).
AppleWin carries its own ROM images, compiled into the core: no ROM files.

**The replay test**: `tools/build_apple2.py --test` (`APPLE2_TEST`) and
`tools/apple2_test.py recording.bnr [--ntsc]`: the recording goes into
auxiliary memory at $0800 (read through the firmware's AUXMOVE), replayed
from the title on, the hash compared every game frame; each frame's work
(the frame less the wait, in `a2_wait`'s loops) comes back from auxiliary
$6000. It prints the work, the late frames, and the pace: the TV fields that
passed (the emulator's cycles) against the blanks the program counted.

All seven recordings replay with equal hashes on PAL and on NTSC
(December 2026; 0 mismatches; the blanks counted equal the fields that
passed, to the test's reading of about ten fields):

| recording | PAL work median / p90 | late (over 60 ms) | NTSC work median / p90 | late |
|---|---|---|---|---|
| dm4 (4 players, deathmatch) | 39.7 / 51.8 ms | 67 of 463 | 39.5 / 53.6 ms | 59 of 461 |
| coop4 (4 players) | 43.2 / 55.7 ms | 88 of 461 | 43.3 / 56.7 ms | 92 of 461 |
| dm2 (2 players) | 33.6 / 43.6 ms | 6 of 461 | 33.5 / 42.6 ms | 10 of 462 |
| coop2-score (2 players, 2962 frames) | 36.9 / 47.6 ms | 168 of 2962 | 36.7 / 47.2 ms | 189 of 2962 |
| coop1, coop2s, dm2s | hash every frame: a test setting | all late (as on the Atari) | | |

**So the frame overruns** in busy 4-player games: about 15 % of their
frames are over 60 ms, 6 % in coop2-score (the C64: 1 %), 2-player games fit. Where the time
goes (the program counter sampled, dm4): the game's own code and the
composite about half, the flush 12 %, the state hash 9 %, the colouring of
the players and the status line 5 %, the joystick's paddles 3 %, the polls
about 3 %. The ways to win time: the flush with self-modified absolute
stores (8 cycles a cell less), the colouring in assembly, `hash_run`
faster, `-O2` for the hottest files (the test build has no room for `-O2`
as a whole), the hash period. Step 2 adds the network's work (about 1 ms of
code a frame on the Atari) and SmartPort's transfers.

## Open

- The frame overruns in busy 4-player games (above).
- Joystick 2's splitter wiring (paddles 2 and 3, button 2) is the common
  one but untested; AppleWin's libretro core has one joystick.
- A Disk II floppy image (a 256-byte boot loader of its own).
- The IIc's and the IIgs's vertical blank (the IIgs's flag is inverted,
  the IIc's is its interrupt's) and a real machine.
- CI: the build and its size in the `mos` build job; the replay test needs
  AppleWin built in CI (about 10 minutes, cacheable), not yet.

## Before the decisions: the measurements behind them

`tools/sim6502.py` with `-DSIM_HGR` (`c/platform/sim6502/flush_hgr.s`)
measured the hi-res flush before the port: 100 cycles a changed cell
against 25 in a text mode, only 0.4-0.8 K cycles a frame more than a text
mode's flush (few cells change). `tools/apple2/looks.py` drew one game
screen in the three candidate looks (A hi-res in colour, B the field white,
C double hi-res) into AppleWin, `build/apple2/looks/*.png`.
