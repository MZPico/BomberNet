# BomberNet on the Apple II: plan (decisions pending)

The third 6502 machine after the Atari XL/XE and the C64 (#155), with
network play through FujiNet over SmartPort (step 2; an Uthernet II as the
alternative). This page holds the facts measured so far and the choices the
owner is to make; nothing of the port itself is written yet.

## What was measured

**The frame on a 1 MHz 6502.** `tools/sim6502.py` with `-DSIM_HGR`
(`c/platform/sim6502/flush_hgr.s`): the measurement platform's flush as an
Apple II's hi-res screen takes it. A changed cell is 8 bytes on 8 pixel
lines $400 apart, from 8 glyph planes (one set for even columns, one for odd:
the colour phase of a 7-pixel byte alternates), about 100 cycles a changed
cell against 25 in a text mode; the status line goes to the screen's row 23
(`PLAT_ROWS 24`, as on the Spectrum). Frame work in cycles, `-Os`, the hash
as the recordings have it (0 mismatches in all):

| recording | text-mode flush (C64-like) | hi-res flush | no flush |
|---|---|---|---|
| dm4 (4 players), median / p90 | 27,289 / 34,742 | 27,702 / 35,479 | 24,561 / 30,985 |
| coop4, median / p90 | 29,322 / 38,985 | 29,175 / 39,812 | 26,523 / 33,225 |
| dm2, median / p90 | 27,074 / 30,657 | 27,637 / 31,340 | 22,510 / 25,361 |

So the hi-res flush costs only 0.4-0.8 K cycles more a frame than a text
mode's: few cells change in a game frame (the dirty groups, `core/game.h`).
The Apple II's 6502 runs at 1.02 MHz and its video takes no cycles from it
(no badlines, no ANTIC), so a cycle is a microsecond: the core with a
hi-res flush is 28-30 ms at the median and 31-40 ms at the 90th percentile
of the 60 ms frame. Not yet counted: the player colouring after the flush
(4 players, about 1-2 ms), the joystick (paddle timers, up to about 3 ms a
read, below), the speaker's tone (the CPU makes it, below), the frame
timing's polling. The real C64 came out about 50 % above its simulator
figure (43 ms for dm4 at 0.94 MHz against 27,300 cycles; partly badlines
and interrupts, which an Apple II does not have); with that margin an Apple
II frame is about 40 ms at the median and 50-55 ms at the 90th percentile:
the budget holds for local play, but is tight for the network, so the
port's first measurement is the real frame.
A title frame redraws every cell: 1000 x 100 cycles = 0.1 s (a lobby
screen only). Double hi-res doubles the per-cell cost (16 bytes, main and
auxiliary memory) and so the flush: about 1.5 ms more at the median, 0.2 s
a title frame.

**Size** (llvm-mos `mos-apple2-clang -Os`, object by object): the core
22.6 KB of code and about 4 KB of variables (the lobby included), the network
(`netdev_soft.c`, `ws.c`, a FujiNet `tcp.h` the size of the Atari's) 10.3
KB and 1.3 KB; a platform layer about 4-5 KB, glyph planes 4 KB (2 x 8 x 256).
Step 1 (no network): about 31-35 KB. Step 2: about 46-50 KB.

## The choices

### 1. The machine: the target model

| | main RAM | free for the program with hi-res page 1 | keyboard | timer |
|---|---|---|---|---|
| II+ 48K | 48 KB | 38 KB ($0800-$1FFF, $4000-$BFFF) | no up/down arrows, no key-held flag, upper case | none |
| II+ with a language card, IIe 64K | 64 KB | 54 KB (+ $D000-$FFFF, 16 KB, with ProDOS gone) | IIe: 4 arrows, `$C010` key held, Open/Solid Apple | IIe: `$C019` vertical blank, polled |
| IIe 128K (enhanced), IIc, IIgs | 128 KB | 54 KB + 48 KB auxiliary (data: double hi-res, recordings, a run-ahead snapshot) | as the IIe | IIc, IIgs: a VBL interrupt too |

Step 1 fits a 48K machine; step 2 (the network) does not: it needs 64 KB
and the language card's RAM, which is free once the game has taken the
machine (FujiNet's SmartPort is the card's firmware, not ProDOS: it stays
usable). The II+ keyboard lacks up and down arrows and any "key held" flag,
so it would play only with a joystick.

**Recommendation: the IIe 64 KB as the floor** (an enhanced IIe, a IIc and a
IIgs all qualify; FujiNet's Apple users are on these), the auxiliary 64 KB
used when present but never needed. Hard to reverse later: the memory map and
the keyboard code follow from it.

### 2. The screen

The pictures: `tools/apple2/looks.py` draws one game screen (4-player
deathmatch, the core's codes from the host simulator) from the Amiga's glyph
and colour tables into hi-res memory and lets AppleWin show it, in its
composite, TV, RGB and monochrome views: `build/apple2/looks/*.png`
(`sheet.png`: a, b, c composite, then a on a TV, a on a monochrome monitor, c
through an RGB card).

- **A, hi-res in colour** (`a_colour`): each cell in its colour's artefact
  phase, at 140 colour pixels across. The six colours are black, white,
  green, violet (palette 0) and orange, blue (palette 1), with the palette a
  byte's bit 7, so a 7-pixel cell has one palette. The four players: green,
  orange, blue, violet, as the 4 colours are; the walls violet, the bricks
  orange, the text white (fringes at single-pixel strokes; a font of 2-pixel
  strokes would cure it). 8 KB of screen, 100 cycles a changed cell.
- **B, hi-res, the field white** (`b_white_field`): walls, bricks and text
  in white at 280 pixels (sharp on a monochrome monitor, colour fringes on a
  colour one), only the players and the fire in colour. On a monochrome
  monitor (common with a IIe) the colours vanish in both A and B: there the
  players need patterns to be told apart (as the PC's CGA players 3 and 4).
- **C, double hi-res** (`c_dhgr`): 16 colours, any per pixel, but still 140
  colour pixels across (3.5 a cell): no sharper than A, no colour clashes, the
  MZ's palette nearly. Needs 128 KB (the picture is in main and auxiliary
  memory), doubles the flush, and drops the 64K machines and the II+.

**Recommendation: A**, with patterns for players 3 and 4 so that a
monochrome monitor tells them apart, and a 2-pixel-stroke font for the status
line; C as a later option for 128K machines only if A disappoints. The glyph
tables would come from the MZ ones as the Amiga's do (a generator,
`tools/make_apple2_tables.py`). Cheap to change later in the tables, costly
between A/B and C (memory map, flush).

### 3. The toolchain

The pinned llvm-mos SDK (v23.3.0, `tools/ci/toolchains.env`) has an Apple II
target, `mos-apple2-clang` (a ProDOS 8 SYS file loaded at $2000, at most
$8F00 bytes, the C stack up to $BF00). The port would take its compiler and
library but its own link script (as the Atari's `hiram.ld`), since hi-res
page 1 is at $2000-$3FFF. The shared 6502 code (`c/cpu/6502/loops.s`) and
the measurements above carry over unchanged. cc65's `apple2enh` would be a
second 6502 compiler for the core (its C is older and slower; the core is
tuned for llvm-mos). **Recommendation: llvm-mos.**

### 4. The file

- **a self-booting disk image** (`.po`, ProDOS block order): our own boot
  block loads the program without ProDOS; it boots from any block device
  (FujiNet's mounted image, a CFFA, AppleWin's hard disk card) and, at 140 KB,
  from a Disk II floppy (a second loader for the Disk II's 256-byte boot
  sector). The game takes the whole machine: restart to leave it.
- **a ProDOS SYS file** (`BOMBER.SYSTEM`) on a ProDOS disk: started from a
  ProDOS menu (Bitsy Bye, FujiNet's TNFS listing); needs ProDOS on the disk
  (ProDOS 2.4.3 is freeware) and a loader stage for step 2's 46-50 KB (a SYS
  file is at most 36 KB).
- **both on one disk**: a valid ProDOS volume holding `BOMBER.SYSTEM`, with
  our boot block instead of ProDOS's, so that it boots alone and is also a
  file in a menu.

**Recommendation: the self-booting `.po` first** (step 1's tests use it on
AppleWin's hard disk card already), the ProDOS file as a step after.

### 5. Input (follows from 1)

The keyboard reports one key at a time (`$C000`, the last key pressed; on a
IIe `$C010` bit 7 says some key is still down), as POKEY does on the Atari:
one keyboard player (the four arrows, fire Open Apple, which is button 0 and
read on its own line at `$C061`, so it works while an arrow is held, as the
Atari's SHIFT does) and the joysticks. A joystick is two paddle timers
(`$C064`/`$C065`, started by `$C070`, about 11 us a count: up to 2.8 ms to
read both axes, which happens at once) and its buttons (`$C061`, `$C062`); a
second joystick through a splitter uses paddles 2 and 3 and button 2
(`$C063`; not on a IIc). So: 3 local players at most (keyboard, 2
joysticks), the fourth over the network, as on the Atari.

### 6. Sound and timing (follow from 1)

- **Sound**: the speaker (`$C030`), one click a toggle, the CPU busy for the
  tone's length: the 48K Spectrum's rule, one tone a frame and short ones
  (`PLAT_TONE_BUSY`). A Mockingboard (AppleWin emulates it) could be an
  option later.
- **Timing**: 60 ms is 3.6 NTSC fields (4, 4, 3, 4, 3, as the Atari's NTSC)
  or exactly 3 PAL fields (a European IIe is 50 Hz). The IIe has no timer
  interrupt; its vertical blank flag (`$C019`, bit 7 low during the blank,
  about 4.4 ms of each 16.7) is polled: in the frame's wait, in
  `input_hold`, between the flush's rows, and in the network's waits
  (`PLAT_CLOCK`). A stretch of game logic longer than 12 ms without a poll
  can miss a blank and make that frame a field long; to be measured on the
  port. The IIc and IIgs (and a IIe with a mouse card) have a VBL interrupt
  instead, the IIgs with the flag's sense inverted.

## The test bench

**AppleWin's libretro core**, built user-locally (`~/src/applewin`,
github.com/audetto/AppleWin, commit 21727fe; `cmake -G Ninja
-DBUILD_LIBRETRO=ON -DENABLE_NETWORKING=OFF`, the imgui submodule for a font
resource; no packages needed), driven from Python by `tools/applewin.py`
(ctypes, no frontend and no window: frames, keys, joystick, main and
auxiliary RAM, screenshots). AppleWin carries its own ROM images (in its
repository, compiled into the core): no ROM files to find. It emulates the
II, II+, IIe and enhanced IIe (128 KB, double hi-res), the hard disk card
(a SmartPort-style block device, which boots our image), the Mockingboard and
the Uthernet II; not the IIc or IIgs. MAME 0.264 is installed and has those,
but needs ROM sets, which are not here.

The replay test (as `tools/c64_test.py`): the `--test` build replays a
recording from the title on and checks the hash every frame; Python writes
the recording into memory before the start (auxiliary memory on a 128K
machine: 48 KB, enough for the longest recording, `coop2-score`, which the
Atari could not hold), runs the emulator at full speed and reads the result
and the frame figures from memory.

## Steps

1. Local play: `c/platform/apple2/`, `tools/build_apple2.py`, the boot
   image, the title, 1-3 local players, sound, the 60 ms frame; every
   recording replays with equal hashes; frame time and free memory measured.
2. The network: FujiNet's `N:` device over SmartPort behind `tcp.h` (the
   commands of `c/platform/atari/tcp_fujinet.c`), tested with FujiNet-PC's
   Apple build; an Uthernet II (W5100, emulated by AppleWin with libslirp)
   as the alternative.
3. A real machine, a release.
