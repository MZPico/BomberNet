# BomberNet on the BBC Micro: plan (draft, decisions open)

The third 6502 port (#53), after the Atari XL/XE and the C64, on the same
work: llvm-mos, the 6502 helpers in `c/cpu/6502/`, later `netdev_soft.c` and
`ws.c` with binary input lines. This draft holds the facts gathered for the
owner's decisions (the model, the screen mode, the file format, the network
board, the emulator); nothing is built yet.

## What the game needs (measured)

The C64 build with llvm-mos `-Os` (the same core, the same compiler; a BBC
build differs only in its platform layer):

| build | code | constants | variables | together |
|---|---|---|---|---|
| local play, no network (the step-1 game) | 20.4 KB | ~2.5 KB (+3 KB a test recording) | 7.7 KB | ~30.5 KB |
| with the network (`netdev_soft.c`, `ws.c`, a device) | 37.8 KB | 3.1 KB | 8.6 KB | ~50 KB |

Plus the BBC's own tables (a Mode 2 glyph is 16 bytes: about 1.5 KB for the
game's and the title's), a 256-byte hardware stack and a C stack.

## The machine's memory

A Model B has 32 KB of RAM; the screen is in it. Once the game owns the
machine (its own IRQ through IRQ1V, no OS calls, the filing system no longer
needed) about $0400-$7FFF less page $0D00 is free: ~30.5 KB before the
screen. Screen memory, cut to the game's 25 character rows (CRTC R6 = 25):

| mode | pixels | colours | a cell | 25 rows |
|---|---|---|---|---|
| 7 (teletext) | 40 x 25 characters | 8, but set by control codes that take a cell | 1 byte | 1 KB |
| 4 | 320 x 200 | 2 | 8 bytes | 8 KB |
| 5 | 160 x 200 | 4 | 8 bytes (4 x 8 pixels) | 8 KB |
| 1 | 320 x 200 | 4 | 16 bytes | 16 KB |
| 2 | 160 x 200 | 8 (the MZ-700's eight) | 16 bytes (4 x 8 pixels) | 16 KB |

What is left for the program on each machine:

| machine | Mode 7 | Mode 4/5 | Mode 1/2 | local play (30.5 KB)? | network (50 KB)? |
|---|---|---|---|---|---|
| Model B, 32 KB | 29.5 KB | 22.5 KB | 14.5 KB | no (Mode 7: 1 KB short) | no |
| Model B + one 16 KB sideways RAM bank | 45.5 | 38.5 | 30.5 (code split main/SWR) | Mode 1/2 just, 4/5 yes | no (Mode 7 not either) |
| Master 128 (screen in shadow RAM, HAZEL, one SWR bank) | 54.5 KB in every mode | | | yes | yes, ~4 KB spare |

The Master 128's extra RAM, checked in MAME (Lua writes through the CPU's
address space): ACCCON ($FE34) bit X puts the CPU's $3000-$7FFF on the 20 KB
shadow RAM (the screen then takes nothing from the program: only the flush,
with X set, and its data must lie outside $3000-$7FFF), bit Y pages the 8 KB
HAZEL RAM in at $C000-$DFFF (the filing system's workspace, free after
loading; the MOS's IRQ entry stays at $E000+), and ROMSEL ($FE30) 4-7 are
four 16 KB sideways RAM banks at $8000-$BFFF. Layout for the Master:
main RAM 30.5 KB + HAZEL 8 KB + one SWR bank 16 KB, one bank fixed, no code
banking. The B+128 has shadow RAM too but only for code at $C000-$DFFF
(ROM there): its screen could not be written by our flush, so the B+ is a
"maybe, later".

An unexpanded Model B cannot hold even local play, whatever the mode.

## The screen

Mock-ups (the host simulator's screens of `dm4.bnr` drawn into the BBC's
screen memory in MAME, CRTC cut to 25 rows; `build/bbc-mock/`, made by
`gen.py`/`gen7.py`/`mock.lua`, not in the repository):

- **Mode 2**: the MZ's colours exactly (black, blue, red, magenta, green,
  cyan, yellow, white); every cell one ink on black as on the MZ, so the four
  players in four colours. The cost: 4-pixel-wide cells, the MZ glyphs halved
  (a pair of pixels lit if either is; hand-drawn 4 x 8 glyphs would look
  better). Many BBC games are Mode 2.
- **Mode 1**: the MZ glyphs at full resolution, but 4 colours for the whole
  screen (per-row palette changes do not help: players, fire and enemies
  share rows): black, red, yellow, white; two of the four players look alike.
- **Mode 5**: Mode 2's halved glyphs with Mode 1's 4 colours: the worst of
  both, its only merit 8 KB.
- **Mode 4**: full resolution, monochrome.
- **Mode 7**: a cell per character, 1 KB, but teletext: 2 x 3 block
  graphics (no glyphs of our own) and a colour change takes a cell (a
  control code, shown blank), so per-cell colour is impossible in a field
  that uses all 40 columns; at best one colour a row, set in the wall column.

Flush cost (2 MHz 6502; the BBC's video takes no CPU time). From the host
simulator's counts per game frame (cells that changed / 4-cell groups
marked dirty): coop4 median 6 / 11, 90th percentile 20 / 25, 99th 52;
dm4 90th 16 / 36, 99th 48; a stage start repaints all 1000.

| mode | a changed cell | an unchanged cell (compare) | 90th pct frame | stage start |
|---|---|---|---|---|
| 7 | ~25 cycles | ~11 | ~1 ms | ~13 ms |
| 4, 5 | ~160 (8 bytes) | ~11 | ~2.5 ms | ~80 ms |
| 1, 2 | ~280 (16 bytes: glyph AND a colour mask, `STA (scr),Y`) | ~11 | ~3.5 ms (99th ~8) | ~140 ms (2-3 late frames, as on the other machines) |

A Mode 1/2 cell is 16 consecutive bytes (column c of row r at
base + 640 r + 16 c), which makes the flush simple. Estimated frame: the
C64's logic and hash are ~29 ms at 0.94 MHz, so ~14 ms at 2 MHz, plus the
flush: ~17-22 ms of 60 for a 4-player frame in Mode 2. Room for the network.

## The rest (provisional, cheap to change)

- **Toolchain**: llvm-mos at the pin of `tools/ci/toolchains.env` (v23.3.0).
  The SDK has no BBC target; `mos-common-clang` with our own linker script
  and start-up (as the SDK's `eater` target does) is enough. cc65 has no
  maintained BBC target either.
- **File format**: a DFS `.ssd` single-sided disc image, `!BOOT` run by
  SHIFT+BREAK (`*OPT 4,3`), written by a small Python tool. Loading: the
  file into main RAM (the screen not yet in shadow), then the program copies
  its SWR and HAZEL parts up and takes over.
- **Keyboard**: the system VIA's port A, scanned directly with the
  keyboard's auto-scan off (addressable latch bit 3): several keys at once,
  two key sets; ESCAPE as BREAK (the BREAK key is a hardware reset).
- **Joysticks**: the analogue port (uPD7002 ADC, two sticks, fire buttons
  on system VIA PB4/PB5), read as digital by thresholds; a user-port digital
  (Atari-style) adapter maybe later (the Master Compact has one built in).
- **Sound**: the SN76489 through the slow data bus (system VIA port A,
  latch bit 0): three tone voices, tones that do not stop the game.
- **Timing**: vsync (system VIA CA1) at 50 Hz, a frame = 3 TV frames = 60 ms;
  the IRQ counts the clock (`PLAT_CLOCK`, 12 ticks a quarter second) and
  ends tones.
- **Network (step 2)**: an ESP8266 Wi-Fi board on the RS423 serial port
  (6850 ACIA, up to 19,200 baud) or the user port, Hayes-style like
  `c/platform/pc` and `c/platform/atarist/tcp_modem.c`. The exact board is
  the owner's question.

## Test bench

MAME 0.264 (installed, `/usr/games/mame`) runs `bbcb` and `bbcm` headless
(`-video none`) with b-em's ROMs (`github.com/stardot/b-em`, `roms/`, which
it distributes "in good faith"), set up user-locally in `~/src/bbc-roms`:
OS 1.20, BASIC 2, DFS 0.90 for the B (MAME's 8271 board with
`-fdc acorn8271,bios=dfs090`; a blank speech PHROM), MOS 3.20 and b-em's
CMOS for the Master; the SAA5050 character ROM regenerated from b-em's
`m7makechars.c`. MAME warns about wrong checksums (another MOS 3.20 dump,
the generated SAA5050) and runs. Lua (`-autoboot_script`) reads and writes
memory, takes snapshots and presses keys: a replay test like
`tools/c64_test.py` reads the figures from memory. (MAME's `natkeyboard`
typed digits shifted into BASIC on the B; ioport fields are the way.)

b-em itself needs Allegro 5, not installed: `sudo apt install
liballegro5-dev liballegro-acodec5-dev liballegro-audio5-dev
liballegro-dialog5-dev liballegro-image5-dev`.

## Steps

1. Local play: `c/platform/bbc/`, `tools/build_bbc.py`, the title, 1-4
   local players, sound, the 60 ms frame; every recording replays with its
   hashes in MAME; sizes and frame time measured.
2. The network over an ESP8266 board.
3. Hardware test, release.
