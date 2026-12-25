# BomberNet on the MSX: plan and status

Status 2026-12-25: step 1 (local play) is built and replays every
recording in openMSX (issue #154). The network comes in step 2.

Target: an MSX1 with 64 KB RAM and a disk drive (every MSX2 runs it
too); local play for 1 to 4, then network play in the same rooms as every
other machine.

## Decisions (the owner's, 25 December 2026)

| Question | Decision |
|---|---|
| File format | **an MSX-DOS program, `BOMBER.COM`** (MSX-DOS 1 and later, Nextor), from 0100h. No cartridge for now |
| Screen | **SCREEN 2 with 6-pixel cells** (below); SCREEN 5 later, an MSX2-only option on the same cell mapping |
| Network | step 2a: **TCP/IP UNAPI**, designed for the MSX1 from the start; step 2b only for a gap the MSX1 still has (below) |
| Clock, pacing, keys, sticks, sound | as proposed (sections 4 and 5) |

The options that were weighed, measured with a size probe in December
2026: a 32 KB cartridge ROM (23.4 KB of 32 used without the screen code:
no room left for the network), a MegaROM (room, but banked calls), a
BLOAD file (about 23 KB below HIMEM with a disk drive: too small), a boot
sector of its own; and for the screen, 8-pixel cells (only 32 of the 40
columns: the view would scroll) and MSX2's SCREEN 5 (no clash, MSX2 only).
Mock-ups: `docs/img/msx-win32-coop4.png`, `docs/img/msx-screen5-coop4.png`.

## 1. The machine

| Item | MSX1 | What it means for the port |
|---|---|---|
| CPU | Z80 at 3.58 MHz, one wait state per M1 cycle | about 15 % slower than a Spectrum's 3.5 MHz for the same code; the shared Z80 code (`c/cpu/z80`) and z88dk's `+msx` target carry over |
| RAM | 64 KB in four 16 KB pages, each from any slot | under MSX-DOS all four pages are RAM: the program from 0100h to the BDOS (D606h with one drive and MSX-DOS 1); the BIOS is called through the slots (`RDSLT`), its interrupt routine through MSX-DOS's handler at 38h |
| Screen | TMS9918: 16 KB VRAM, reached only through ports 98h/99h | SCREEN 2, 256 x 192, every 8-pixel line segment its own two colours |
| Frame | VDP interrupt at 50 Hz (Europe, Brazil) or 60 Hz (Japan, US), the BIOS says which (002Bh bit 7) | a game frame is 3 TV frames at 50 Hz, 3.6 at 60 Hz |
| Sound | AY-3-8910 (the PSG), 1.79 MHz | the 128K Spectrum's and the CPC's AY tones |
| Keyboard | 11 x 8 matrix through the PPI (AAh row, A9h keys) | two players on the keyboard |
| Joysticks | two ports on every MSX, through PSG registers 14 and 15 | players 3 and 4 without an interface |

## 2. Memory

`BOMBER.COM` (zsdcc, December 2026, no network): 33,066 bytes, 0100h to
822Ah, the variables (7.1 KB, the group cache and the player colours'
map among them) in the file, zeroed as it loads. MSX-DOS 1 on an MSX1
with one drive (C-BIOS) puts the BDOS at D606h: **21.4 KB free** above
the program for the network (about 6-7 KB of code and 1.5 KB of buffers
on the CPC) and the stack, which starts below the BDOS.
`tools/check_sizes.py` wants the program to end by C000h, which keeps
about 5 KB for a lower BDOS (more drives, Nextor, a network ROM's work
area) and the stack.

| Range | What |
|---|---|
| 0000h-00FFh | MSX-DOS: the interrupt handler at 38h (it calls the BIOS's), the slot entries (`RDSLT` at 000Ch, `CALSLT` at 001Ch), the BDOS entry at 0005h |
| 0100h-822Ah | the program: code, tables, data, variables |
| 822Bh-the stack | free (21 KB) |
| below the BDOS | the stack (MSX-DOS's: z88dk's start-up keeps SP) |
| BDOS-FFFFh | MSX-DOS, the disk ROM's and the BIOS's work areas, the hooks (F380h and up) |

## 3. Screen: SCREEN 2 with 6-pixel cells

![title](img/msx-title.png) ![coop, four players](img/msx-coop.png) ![deathmatch, four players](img/msx-deathmatch.png)

(openMSX, C-BIOS MSX1, `BOMBER.COM` from an MSX-DOS 1 disk; the pictures
are rendered from VRAM dumps, `tools/openmsx.py`.)

- A logical cell is 6 x 8 pixels, as on the Spectrum: the 40 x 24 field
  is 240 of the 256 pixels, centred by 8 on each side; the status line is
  written on the bottom wall, a bar in the wall's colour (`PLAT_ROWS 24`).
  The glyphs are the Spectrum's (`tools/make_msx_tables.py` reads
  `c/platform/zx/tables.c`: no character ROM needed), the MZ colours
  become TMS9918 colours (black, light blue, medium red, magenta, light
  green, cyan, light yellow, white).
- Four cells are three 8-pixel columns, a group, redrawn as a whole when
  one of its cells changed. The name table holds 0-255 in each third, so
  a column's 8 lines are 8 consecutive VRAM bytes (row x 256 + column x
  8) and a group is one address and 24 pattern bytes, then one address and
  24 colour bytes, at 29 T-states a byte (`outi` and `jp nz`: the
  TMS9918's limit in the active display; openMSX drops faster accesses
  by default, and the replays' pictures are whole).
- Colour: per pixel line, a line segment takes the colour of the cell
  that has pixels in it there (or a paper that is not black, the lobby's
  inverse text); where both have, a figure before scenery. A column whose
  two cells have one colour, or one of them nothing, is written in one
  colour without looking at its lines. The clash is only where two cells
  have pixels in the same line segment: a player beside a brick, two
  figures side by side.
- A group already composed is cached by its four cells (32 entries of the
  composed 48 bytes, the Spectrum's idea), until the tables change (title
  and game): a repeat costs the output alone.
- After `clear_buffers` the screen is wiped (12 KB through the port,
  about 110 ms) and only what is not blank is drawn.
- `plat_player_colour` gives the player's colour to the lines of the one
  or two columns where the cell has pixels (read, changed and written
  back: the other lines keep theirs), and remembers it per cell: a dead
  player stands in its colour every frame, which then costs nothing until
  the flush redraws that group.
- Later: SCREEN 5 on an MSX2 (no clash, 25 rows), the players as sprites.

## 4. Time and sound

- **Clock**: `PLAT_CLOCK16` is the BIOS's `JIFFY` (FC9Eh, +1 every VDP
  interrupt, counted by the BIOS's interrupt routine, which MSX-DOS calls
  from 38h); `PLAT_CLOCK16_10S` 500 or 600 by the BIOS's frequency bit,
  read with `RDSLT` (page 0 is RAM under MSX-DOS).
- **Frame**: three TV frames at 50 Hz; at 60 Hz the 256ths of a TV frame
  carried as on the Next (153 a game frame): 4,3,4,3,4. Measured in
  openMSX: 59.9 ms a frame at 50 Hz, 60.1 ms on average at 60 Hz.
- **The BIOS's interrupt routine stays**: it reads the VDP's status and
  the PSG's joystick registers and scans the keyboard, so every two-step
  port access here (a VRAM address, a PSG register, a keyboard row) runs
  with interrupts off; the wipe's 12 KB stream with them on (the status
  read does not move the VRAM address), which a hook writing to the VDP
  would break: none does on the MSX1, a step 2 network ROM must be checked.
  The key click is off (CLIKSW). An own handler at
  38h (H.KEYI, H.TIMI and JIFFY kept) made no difference on C-BIOS, whose
  routine is short; on a real BIOS it is a lever if frames need it.
- **Sound**: the MZ's tones on the PSG, a channel per kind (14 on A, 12
  on B, the rest on C), ended in the frame's waits (`PLAT_TONES_DUE`);
  the mixer is B8h: port B an output, port A an input, or the joysticks
  stop reading.

## 5. Input

| Source | Keys |
|---|---|
| Key set A | cursor keys and SPACE (GRAPH when two share the keyboard) |
| Key set B | W A S D and Q |
| Joysticks 1 and 2 | the two ports, either trigger fires (JOYSTICK MSX in the menu) |
| Text entry | letters, BS, RETURN, ESC |
| BREAK | ESC |

## 6. Measured (step 1)

`tools/replay_msx.py` boots `BOMBER.COM` from an MSX-DOS 1 disk in
openMSX (C-BIOS MSX1 with a disk drive) and replays a recording, the
state hash compared every frame:

| Recording | Frames | Mismatches, 50 Hz | 60 Hz |
|---|---|---|---|
| coop1, coop2-score, coop2s, coop4 | 299 + 397 + 319 + 499 | 0 | coop4: 0 |
| dm2, dm2s, dm4 | 499 + 319 + 499 | 0 | dm4: 0 |

Before `composite_frame`'s two variables moved out of its code
(`c/cpu/z80/loops.c`), a cartridge build of the probe failed coop4 from
frame 25: its writes went to ROM. The `.COM` runs from RAM, but the
variables stay where they are now.

Frame work (from the frame sync's tick to its next call, in ms; local
play: no state hash, `NOHASH=1 TIMES=1`):

| | median | 90th | 99th | over 60 ms |
|---|---|---|---|---|
| dm4 | 24.8 | 48.9 | 98.4 | 8.8 % |
| coop4 | 30.3 | 65.1 | 118.2 | 12.7 % |
| dm2 | 29.7 | 33.4 | 89.9 | 2.0 % |
| coop2s | 23.0 | 33.9 | 70.9 | 2.8 % |
| dm4, hashed every 16 frames (as a network match) | 28.0 | 53.0 | 103.1 | 9.0 % |
| coop4, hashed | 33.5 | 68.2 | 121.3 | 15.1 % |

The flush: 6.3 ms with nothing to draw (the marked groups compared, the
bar's row, the status row), about 1.5 ms more a group drawn (composition
and 48 bytes through the port), 2 groups a frame in the median, 10 at the
90th percentile, 22 at the 99th (explosions). The busy 4-player frames are
slower than the Spectrum's (48K coop4 local: 24.3 / 46.9 / 62.0): the MSX's
Z80 loses a cycle on every M1 (opcode fetch), and a group costs more than
the Spectrum's (two colours per line, the port's pace). Levers if step 2
needs them: the scan of the marked groups and the bar's row (about 13 % of
the frame's work), the composition of a group (8 lines x 3 columns), an
own interrupt handler on a real BIOS.

## 7. Plan

| Step | Work | Result |
|---|---|---|
| 1 | Local play: `c/platform/msx/` (tables, the SCREEN 2 flush, keys, sticks, PSG, frame), the CMake target, the replays in openMSX, the CI's build and size check | done (this section 6), PR "MSX port, step 1: local play" |
| 2a | **TCP/IP UNAPI**, its own PR, designed for the MSX1 64 KB from the start: discovery through EXTBIO (FFCAh, with ARG at F847h), ROM implementations through `CALSLT` with the call stub in page 3, optionally the RAM-helper path; a `tcp.h` under `netdev_soft.c` and `ws.c`. Tested in openMSX 22.0 or later with `-ext smxwifi` (DucaSP's free ESPUNAPI ROM, the emulated ESP32 on the host's sockets) on an **MSX1** configuration (the extension in slot 1 or 2: the ESP ROM "doesn't always work on slot 0 on MSX1") and on an MSX2 one | decided |
| 2b | Only what the MSX1 still lacks after 2a, a second PR: if the UNAPI ROM cannot run on an MSX1 at all, e.g. an RS-232C interface with a Hayes Wi-Fi modem (as `c/platform/pc`'s and `c/platform/atarist`'s modem backends) | decided |
| 3 | Cross-play with the other machines through the relay; SCREEN 5 for the MSX2; real hardware with a tester | |

What step 2 must keep, and step 1 keeps already:

- **No MSX2-only BIOS calls or hardware.**
- **The BIOS and its interrupt chain**: the EXTBIO hook (UNAPI's
  discovery), H.TIMI (the ESP ROM keeps its timeout there; the disk ROM
  its motor timer), H.KEYI, the slot work area, and the RAM just below
  HIMEM (the ESP ROM takes 30 bytes there): the game keeps MSX-DOS's
  interrupt handler and only reads `JIFFY`.
- **Nothing the network calls from in page 1.** `CALSLT` to a ROM
  implementation swaps page 1 (4000h-7FFFh) to its slot, and the TPA's
  page 1 holds part of the game: the call stub runs from page 3 (or
  page 2), and the network's buffers are in pages 2-3 (linked last, or
  placed there).
- **Start-up after the other ROMs**: MSX-DOS starts after every ROM (the
  disk's, a network card's) has initialised, so the `.COM` needs no
  deferred start.
- **A lower BDOS**: a network ROM, Nextor or more drives lower it; the
  size check keeps 5 KB for that.

## 8. Test bench

- **openMSX** built from source in `~/src/openmsx` (`make staticbindist`,
  with `nice -n 19` and `-j4` at most; it downloads and builds SDL3,
  SDL3_ttf, Tcl, GLEW, FreeType, libpng, zlib, Ogg, Vorbis and Theora
  itself, so it needs only CMake and the X11 headers; GLEW's header wants
  `GL/glu.h`, which only `libglu1-mesa-dev` has: an empty stand-in in the
  build's 3rdparty include folder does, openMSX uses no GLU). The first
  `make -j` run raced its configure step against the libraries; a second
  run goes through. Its C-BIOS (free system ROMs, `Contrib/cbios`) has
  machines with a disk drive whose disk ROM boots MSX-DOS 1:
  `C-BIOS_MSX1_EU_DISK` (50 Hz, the default) and `C-BIOS_MSX1_DISK` (60 Hz).
- **MSX-DOS 1**: `MSXDOS.SYS` and `COMMAND.COM` from Nextor 3.0.1's tools
  (`gh release download tools-disk-image-and-zip-for-Nextor-3.0.1 -R
  Konamiman/Nextor -p tools.zip`, unpacked to `~/src/nextor/tools`; its
  README: "the MSX-DOS 1 system files"). They boot on the C-BIOS disk
  machines (an MSX1 with 64 KB, no mapper: Nextor's own kernel would want
  128 KB of mapped RAM for its DOS 2 mode).
- `tools/openmsx.py`: the boot disk as a folder openMSX shows as drive A
  (`MSXDOS.SYS`, `COMMAND.COM`, `AUTOEXEC.BAT` with `BOMBER`,
  `BOMBER.COM`), openMSX headless (`set renderer none`,
  `SDL_VIDEODRIVER=dummy`: no window), unthrottled, driven by a Tcl
  script; the screen rendered from a VRAM dump
  (`tools/openmsx.py shot build/msx/bomber.com out.png`).
- `tools/replay_msx.py REC [COM] [MAP]`: the replay in a Tcl breakpoint
  command on `flush_screen` (no round trip per frame): about 300 times
  faster than an MSX, a 500-frame replay in under a second. `TIMES=1`
  the frame's work, the flush, the groups drawn, the frame period;
  `NOHASH=1` local play's frames; `SAMPLE=1` the functions' shares (the
  program counter sampled); `SHOT=file.png` the screen at `SHOT_AT`;
  `MACHINE=` the machine.
- CI (step 1): the build and its size check (`build.yml`'s z80 matrix,
  `MSX`); the emulator jobs come once openMSX's and Nextor's set-up is
  settled for the runners.
