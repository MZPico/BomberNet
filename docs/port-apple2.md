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
   with libslirp) as the alternative, later. Done, see below: tested in
   emulation only.
3. A real machine, a release; a ProDOS program (`BOMBER.SYSTEM`) next to
   the self-booting disk.

## The decisions (the owner's, December 2026)

| | decided | why |
|---|---|---|
| machine | a IIe with 64 KB at least (the enhanced IIe, the IIc and the IIgs too); the auxiliary 64 KB used where there is one, never needed | the II+ has no up and down arrows and no "key held" flag, and 48 KB leave no room for the network |
| screen | hi-res in colour, look A (below); players 3 and 4 hollow, for monochrome monitors; the white text 2 pixels wide | double hi-res has no more colour pixels across (140), costs twice the flush and needs 128 KB |
| toolchain | llvm-mos (the pinned v23.3.0), its apple2 target's compiler and library with our own link script | the Atari's and the C64's compiler, the shared 6502 code as it is |
| file | a self-booting ProDOS-order disk image (`.po`) now, a ProDOS program later | it boots from any block device: FujiNet, a hard disk or CFFA card, AppleWin |
| release | only the network build's `.po` (step 2), for local play too | one file; the network build plays locally as the plain one does (owner, December 2026) |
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

**Memory** (64 KB):

| | |
|---|---|
| $0020-$0032 | the flush's line pointers and the clock's state (the monitor's, no ROM runs) |
| $0060-$00FF | the compiler's zero page |
| $0800-$09FF | the boot block, while loading |
| $0A00-$19FF | the screen bytes of every code (4 KB, made at each switch between title and game) |
| $1A00-$1FFF | the C stack (from $2000 down) |
| $2000-$3FFF | hi-res page 1 |
| $4000-$AEBA | the program: 27.7 KB loaded (with the 2.6 KB of tables for the language card) and its variables (the test build to $B750) |
| $AEBB-$BEFF | free: 4.1 KB ($BF00-$BFFF: llvm-mos's start-up code writes ProDOS's global page there) |
| $D000-$DA77 | language card bank 2: the glyphs and the code tables (`.lcdata`, copied up at the start, `apple2.s` `.init.150`) |
| $DA78-$E35F | the colours drawn a cell (`a2_col`) and the expansion tables (`.lcbss`) |
| $E360-$FFFF | free: 7.8 KB (and bank 2's second 4 KB at $D000: step 2's network code) |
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
rate is measured at the start (about 530 loops of `a2_wait` a field on
NTSC, 632 on PAL). A blank that no poll sees makes its frame a field longer,
so the polls must come less than a blank apart. They are: the flush every group of changed cells (a title row every 8 cells), the frame's wait, the tones' clicks, the platform's own `memcpy`,
`memset` and `memcmp` (llvm-mos's are weak; assembly, every page), every
function of the game (`-finstrument-function-entry-bare`: `a2_poll` is
`__cyg_profile_func_enter_bare`), `composite_frame`, `mark_tile`,
`mark_blast` and `mark_rows` (linked with `--wrap`: at `-O2` the game's
functions that call them are inlined into long stretches) and `hash_run`: the state hash's byte loop, new in
`c/cpu/6502/loops.s` (`PLAT_ASM_HASH`; assembled with `CPU_POLL` it calls
`cpu_poll` after every 32 bytes; the C version's loop over the records missed
NTSC's short blank). Checked by the replay test, which compares the blanks
the program counted with the fields that passed (below), and by
`tools/apple2_profile.py --missed`, which tells the blanks no poll saw and
where the CPU was during them (coop4 on NTSC: 5 of 1462, at the round
starts). The IIc and the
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
passed, to the test's reading of about ten fields).

## Step 1b: the frame within 60 ms

Step 1 overran in busy 4-player games (13-19 % of their frames over 60
ms). `tools/apple2_profile.py` samples the 6502's program counter every 97
cycles (AppleWin's `CpuExecute` called from Python in small steps) and
gives each function's cycles a frame; what it showed, and what was done:

- the C byte loops of `memcpy`, `memset`, `memcmp` (about 18 cycles a
  byte): in assembly, 13-16;
- `hash_run` (9 %): in blocks of 32 bytes with `hh` in the zero page;
- the flush's line pointers and state in the zero page ($20-$32), no
  callee-saved registers to save; its polls in full only in a blank;
- the colouring after the flush (`draw_cell`, 5 %): no redraw of a cell
  the flush drew in the colour asked, nor of a status cell already in it;
- the paddles (1.9 ms): read in the frame's wait only, and once skipped
  in a frame with less than a TV field left;
- the game's busiest C (`core/game.c`, `enemy.c`, `bomb.c`, `player.c`)
  at `-O2` (`A2_HOT`), the rest at `-Os`: 4.7 KB more, which the language
  card's RAM made room for (the tables and two buffers moved there).

Late frames (over 60 ms) and the work a frame, before (step 1) and after:

| recording | PAL step 1 | PAL step 1b: median / p90, late | NTSC step 1 | NTSC step 1b |
|---|---|---|---|---|
| dm4 (4 players, deathmatch) | 67 of 463 | 32.2 / 45.9 ms, 10 of 462 (2.2 %) | 59 of 461 | 32.0 / 46.4 ms, 12 of 461 (2.6 %) |
| coop4 (4 players) | 88 of 461 | 35.6 / 50.7 ms, 7 of 462 (1.5 %) | 92 of 461 | 36.6 / 49.0 ms, 17 of 462 (3.7 %) |
| dm2 (2 players) | 6 of 461 | 27.9 / 33.2 ms, 3 of 461 | 10 of 462 | 27.6 / 32.9 ms, 2 of 463 |
| coop2-score (2 players, 2962 frames) | 168 | 30.2 / 41.7 ms, 20 (0.7 %) | 189 | 29.7 / 41.3 ms, 34 (1.1 %) |
| coop1, coop2s, dm2s | hash every frame: a test setting, all or most late (as on the Atari) | | | |

The C64 has 1-1.4 % (dm4: 7 of 499, coop4: 5 of 499). On PAL the Apple II
is there or near; on NTSC a frame of 3 fields (of 4,3,4,3,4) has 50 ms,
which a busy 4-player frame passes more often. The late ones are the round
and stage starts (map generation) and the busiest frames. What is left, by
the profile (coop4): the flush 9 %, the hash 7 %, the composite 7 %, the
game's C about 20 %, the tones 3 % (the speaker is the CPU), the paddles 3-4 %.

**CI**: `.github/workflows/emulators.yml`'s `apple2` job builds AppleWin's
libretro core (`tools/ci/applewin.sh`: the commit `APPLEWIN_COMMIT` of
`tools/ci/toolchains.env`, the patch applied, cached by both) and replays
every recording on PAL and on NTSC side by side (`tools/ci/par.py`, each
with a second chance); a hash that differs or a replay that stalls fails it.

## Step 2: network play over FujiNet

`tools/build_apple2.py --net` builds `build/apple2/bomber_net.po`, the
release's file: the software network device and WebSocket client
(`netdev_soft.c`, `ws.c`) over `c/platform/apple2/tcp_fujinet.c`.

**FujiNet over SmartPort.** At the start `tcp_present` looks through slots
7 to 1 for a SmartPort card (the signature at $Cn01/03/05/07; the call's
entry $Cn00 + the byte at $CnFF + 3), asks each its units (STATUS 0) and
their device information blocks (STATUS 3) for one named NETWORK. Its N1 is
the TCP connection, with the Atari's commands as the firmware's NDevice
takes them over SmartPort (fujinet-lib `bus/apple2`): CONTROL 'O' with
[length][mode 12][translation 0]["N:TCP://host:port/"], STATUS 'S' (bytes
waiting, connected, error), SmartPort READ and WRITE (at most 512 bytes, the
network unit in the parameter list's address byte), CONTROL 'C'. FujiNet
resolves the host (DNS). The call (`apple2.s`, `a2_sp_call`) runs from main
RAM with the ROM switched in (a firmware may call the monitor), $40-$4F kept,
the buffer at $0800; the vertical blank is polled after it, not during.
Without a FujiNet the title's NETWORK row is NONE.

**Memory.** The network adds about 15 KB, which main RAM had not:
- the network build is `-Oz` throughout (no `-O2` files) and keeps the
  screen bytes in 2.5 KB (`A2_COMPACT`: each code's line bytes once and its
  two column masks, 4 cycles more a line in the flush);
- the language card's RAM: bank 1 $D000-$DFFF the glyph and code tables and
  the expansion tables (switched in only while a cell is made or drawn:
  `BANK1()`/`BANK2()` in `plat_apple2.c`), bank 2 $D000-$DFFF the code of
  `ws.c` and `tcp_fujinet.c`, $E000-$FFF9 the code of `netdev_soft.c` and
  some of its buffers, `a2_col`;
- the boot block loads in segments (its table at $0804: blocks and page):
  the program to $4000, the tables, the $E000 code and the bank 2 code
  staged at $0A00, $1500 and $2E00, copied up before the C runtime zeroes
  `.bss` (`apple2.s` `.init.150`);
- variables out of main RAM by their sections' names (`apple2.ld`): text page
  1 between its screen holes, $0200-$03CF, $0800-$09FF, $1A00-$1DFF, the
  C stack cut to 512 bytes (the Atari's); `plat_init` zeroes them.
About 170 bytes are free below $BF00. The cost of `-Oz` and the compact screen
bytes, timed in a plain test build with the network build's layout
(`A2_COMPACT=1 A2_HOT= tools/build_apple2.py --test -Oz`): dm4 38 late of
461 (PAL; 32 NTSC), coop4 59 (54), against 13 and 7 with `-O2`; the
network's own work comes on top (about 1 ms a frame on the Atari) and the
SmartPort calls (below).

**The keyboard in a match.** SPACE pressed while an arrow is held hides the
arrow and its release does not show; SPACE now counts as down from its
press for at most 6 TV fields, the last arrow going on while a key is down;
Open Apple stays the fire key to hold.

**Tested in emulation** (December 2026), against the local relay
(`tools/crossplay.py`'s `apple2`: the FujiNet project's AppleWin, its
"SmartPort over SLIP" card, built by `tools/ci/applewin_fn.sh` with
`tools/apple2/applewin-fn.patch`):
- with `tools/apple2/fakefn.py`, a fake FujiNet (one NETWORK unit, TCP to
  the relay), Apple II against Apple II: a match (hashes and maps equal),
  two matches to their end (`MATCHES=2`), a cut link (`CUT_AT`: its players
  gone in one frame on the other, which plays on to its result), a forfeit
  (`FORFEIT_AT`, new: BREAK in the match, the relay logs its BYE, the other
  plays on); these run in the CI `apple2` job;
- Apple II against a Commodore 64 (VICE, WiC64): a match, 0 mismatches;
- with the real FujiNet-PC (fujinet-firmware's APPLE build, `APPLE2_FUJINET=pc
  FUJINET_PC=...`): Apple II against Apple II, 0 mismatches, no error in its
  log: no protocol difference from the fake.

**Unverified until hardware:** an emulated SmartPort call costs the 6502 no
time (the card answers inside one instruction), so neither the bus time of a
frame's calls (estimated 1-3 ms a call: status, read, write) nor the vertical
blank's polling across them is measured; a call longer than a blank (4.4 ms
NTSC) makes that frame a field longer. Nor is a real SmartPort ROM's use of
the zero page (the IIc's, a card's): only $40-$4F is kept around a call;
the flush's $20-$32 and the compiler's $00-$1F are not.

## Open

- Busy 4-player frames on NTSC: 2.6-3.7 % late (above); in the network
  build about 8-12 % (step 2).
- Real FujiNet hardware: the SmartPort calls' time.
- Joystick 2's splitter wiring (paddles 2 and 3, button 2) is the common
  one but untested; AppleWin's libretro core has one joystick.
- A Disk II floppy image (a 256-byte boot loader of its own).
- The IIc's and the IIgs's vertical blank (the IIgs's flag is inverted,
  the IIc's is its interrupt's) and a real machine.

## Before the decisions: the measurements behind them

`tools/sim6502.py` with `-DSIM_HGR` (`c/platform/sim6502/flush_hgr.s`)
measured the hi-res flush before the port: 100 cycles a changed cell
against 25 in a text mode, only 0.4-0.8 K cycles a frame more than a text
mode's flush (few cells change). `tools/apple2/looks.py` drew one game
screen in the three candidate looks (A hi-res in colour, B the field white,
C double hi-res) into AppleWin, `build/apple2/looks/*.png`.
