# BomberNet on the MSX: plan and status

Status 2026-12-26: steps 1 (local play) and 1b (its speed-ups) are in main
(#158); step 2a, network play over TCP/IP UNAPI, plays matches in openMSX
against the relay and the other machines, also in CI (#163, issue #154). First released, as experimental, in
0.4.0-rc7; not yet tried on a real MSX.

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

`BOMBER.COM` (zsdcc, step 1b, no network): 39,816 bytes, 0100h to
9C88h, the variables (9 KB: the group cache's 4 KB and the player
colours' map among them) in the file, zeroed as it loads. (The cache has
left the program since #198: section 9, Memory.) MSX-DOS 1 on an
MSX1 with one drive (C-BIOS) puts the BDOS at D606h: **14.7 KB free** above
the program for the network (about 6-7 KB of code and 1.5 KB of buffers
on the CPC) and the stack, which starts below the BDOS.
`tools/check_sizes.py` wants the program to end by C000h, which keeps
about 5 KB for a lower BDOS (more drives, Nextor, a network ROM's work
area) and the stack.

| Range | What |
|---|---|
| 0000h-00FFh | MSX-DOS: the interrupt handler at 38h (it calls the BIOS's), the slot entries (`RDSLT` at 000Ch, `CALSLT` at 001Ch), the BDOS entry at 0005h |
| 0100h-9C88h | the program: code, tables, data, variables |
| 9C89h-the stack | free (14 KB) |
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
- A group is composed column by column from the glyphs shifted into the
  three columns in advance (`tools/make_msx_tables.py`'s `msx_gp*`): a
  column's pattern is the OR of two parts, and a part that is not 0 says
  its cell has pixels there, which decides the line's colour.
- A group already composed is cached by its four cells (64 entries of the
  composed 48 bytes, the Spectrum's idea), until the tables change (title
  and game): a repeat costs the output alone.
- After `clear_buffers` the display is switched off for that flush: the
  screen is wiped and drawn anew at the VDP's pace with the display off
  (a byte every 2 us instead of 8, after a scan line's wait for the switch
  to take effect), then shown again.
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
- **The BIOS's interrupt routine stays**, called by MSX-DOS's handler at
  38h with the BIOS in page 0, as every hook expects. Step 1b had an own
  routine at 38h (H.KEYI, H.TIMI and JIFFY kept): it saved 1-2 late frames
  of 498 on C-BIOS, but called the hooks with RAM in page 0, so that a hook
  calling a BIOS entry directly (a network ROM's H.TIMI, a cartridge's)
  would have jumped into the game; dropped (review of #158). A real BIOS's
  KEYINT is longer than C-BIOS's (not measured: no real BIOS here); the
  disk ROM's H.TIMI, called through the slots, is about 0.8 ms an
  interrupt.
- Every two-step port access (a VRAM address, a PSG register, a keyboard
  row) runs with interrupts off; the wipe's 12 KB stream with them on (the
  status read does not move the VRAM address), which a hook writing to the
  VDP would break: none does on the MSX1, a step 2 network ROM must be
  checked. The key click is off (CLIKSW).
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

## 6. Measured (steps 1 and 1b)

`tools/replay_msx.py` boots `BOMBER.COM` from an MSX-DOS 1 disk in
openMSX (C-BIOS MSX1 with a disk drive) and replays a recording, the
state hash compared every frame:

| Recording | Frames | Mismatches, 50 Hz | 60 Hz |
|---|---|---|---|
| coop1, coop2-score, coop2s, coop4 | 299 + 397 + 319 + 499 | 0 | 0 |
| dm2, dm2s, dm4 | 499 + 319 + 499 | 0 | 0 |

Each replay also fails on a too fast VRAM access (openMSX's callback: it
found two at the start of the display-off wipe, fixed) and checks the
screen against its cells: at the title and every 100th game frame the
VRAM's patterns and colours as the tables render the codes `shadow_vram`
says are shown (not the colours of a group with a player's colour, nor the
bar's row in a game), and fails when nothing was checked (it found glyphs
from 32 on drawn wrong in the title by a step 1b change, fixed; a colour
rule broken on purpose fails it). A replay must compare every frame of its
recording, or end where the recording's match ends (coop2-score: 397). Step 1b's pictures were also compared with step 1's:
patterns and colours equal at every 10th frame of coop4, dm4, coop2s, dm2
and coop1.

Before `composite_frame`'s two variables moved out of its code
(`c/cpu/z80/loops.c`), a cartridge build of the probe failed coop4 from
frame 25: its writes went to ROM. The `.COM` runs from RAM, but the
variables stay where they are now.

Frame work (from the frame sync's tick to its next call, in ms; local
play: no state hash, `NOHASH=1 TIMES=1`), step 1 then step 1b:

| | median | 90th | 99th | over 60 ms (of 498) |
|---|---|---|---|---|
| dm4, 50 Hz | 24.8 -> 23.9 | 48.9 -> 44.8 | 98.4 -> 86.0 | 44 -> 24 (4.8 %) |
| coop4, 50 Hz | 30.3 -> 27.7 | 65.1 -> 56.7 | 118.2 -> 105.8 | 63 -> 36 (7.2 %) |
| dm4, 60 Hz | 24.9 -> 23.9 | 50.6 -> 44.8 | 99.3 -> 86.8 | 44 -> 25 |
| coop4, 60 Hz | 30.3 -> 27.7 | 65.4 -> 57.1 | 119.8 -> 106.6 | 64 -> 36 |
| dm4, hashed every 16 frames (as a network match) | 28.0 -> 27.0 | 53.0 -> 47.9 | 103.1 -> 90.4 | 45 -> 29 |
| coop4, hashed | 33.5 -> 30.4 | 68.2 -> 60.3 | 121.3 -> 109.7 | 75 -> 53 |

(The longest frame, a stage's start drawn anew: 635 -> 490 ms.) The
Spectrum 48K in zxemu, local: coop4 24.3 / 46.9 / 62.0 and 2.6 % late, dm4
1.0 %. Step 1b's changes, each measured: the composition column by column
from parts shifted in advance and 64 cached groups (the most: coop4 63 ->
43), the display off for a screen drawn anew (the longest frames), the
4-byte tables (43 -> 38), the unrolled line-by-line colours (-> 36).
Tried and dropped (coop4 / dm4 at 50 Hz, local, against 36 / 24):

| Idea | Result |
|---|---|
| a faster pass over the rows without marks | no change |
| a cache of columns (3 x 64 entries by their two cells) instead of groups | 43 / 31: three lookups and three runs to the port a group cost more than the hits save |
| colours not sent when the screen has them (a group's three one-colour columns kept per screen position, 690 bytes) | 44 / 27: few groups keep their colours when they change, and the bookkeeping costs every group |
| sending only the bytes that changed | would need the screen's 11 KB of patterns and colours in RAM (the network needs about 8 of the 14.6 KB free); reading VRAM back costs as much as writing it; a checksum could leave a wrong byte on screen |
| the own interrupt routine | 1-2 late frames; dropped for the hooks (section 4) |

With the interrupt routine dropped, the final step 1b figures (local
play; then hashed every 16 frames, as a network match):

| | 50 Hz | 60 Hz | hashed, 50 Hz | hashed, 60 Hz |
|---|---|---|---|---|
| dm4: median / 90th / 99th, over 60 ms | 24.0 / 44.7 / 87.7, 26 | 24.0 / 44.7 / 89.2, 26 | 26.9 / 47.9 / 92.1, 30 | 27.2 / 47.9 / 92.3, 33 |
| coop4 | 27.7 / 57.5 / 108.2, 39 | 28.0 / 57.9 / 109.9, 40 | 30.8 / 61.1 / 110.6, 54 | 30.8 / 61.6 / 112.1, 55 |

What is left in the late frames (`SAMPLE=1 SAMPLE_LATE=1`): they are the
explosions, 12-16 groups redrawn, about half of them composed anew (2.2 ms
each, of which 0.5 ms is the 48 bytes through the port at 29 T-states a
byte), plus the core's C, which costs about 15 % more than on a Spectrum
(the MSX's Z80 waits a cycle at every opcode fetch). The flush with
nothing to draw is about 5.7 ms (the marked groups compared, 24 a frame,
the bar's row among them). Further levers: a cache of columns rather than
groups (more hits), fewer bytes through the port.

## 7. Plan

| Step | Work | Result |
|---|---|---|
| 1 | Local play: `c/platform/msx/` (tables, the SCREEN 2 flush, keys, sticks, PSG, frame), the CMake target, the replays in openMSX, the CI's build and size check | done (section 6), PR #158 |
| 1b | Speed: the flush, the interrupt routine; the replays in CI | done (section 6), the same PR |
| 2a | **TCP/IP UNAPI**, its own PR, designed for the MSX1 64 KB from the start: discovery through EXTBIO (FFCAh, with ARG at F847h), ROM implementations through `CALSLT` with the call stub outside page 1, optionally the RAM-helper path; a `tcp.h` under `netdev_soft.c` and `ws.c`. Tested in openMSX 22.0 or later with `-ext smxwifi` (DucaSP's free ESPUNAPI ROM, the emulated ESP32 on the host's sockets) on an **MSX1** configuration (the extension in slot 1 or 2: the ESP ROM "doesn't always work on slot 0 on MSX1") and on an MSX2 one | done (section 9); the RAM-helper path not yet |
| 2b | Only what the MSX1 still lacks after 2a, a second PR: if the UNAPI ROM cannot run on an MSX1 at all, e.g. an RS-232C interface with a Hayes Wi-Fi modem (as `c/platform/pc`'s and `c/platform/atarist`'s modem backends) | left out for now (the owner, 26 December 2026): 2a covers the MSX1 (the ESP UNAPI ROM in slot 1 or 2); taken up only if someone asks for it |
| 3 | Cross-play with the other machines through the relay; SCREEN 5 for the MSX2; real hardware with a tester | |

What step 2 must keep, and step 1 keeps already:

- **No MSX2-only BIOS calls or hardware.**
- **The BIOS and its interrupt chain**: the EXTBIO hook (UNAPI's
  discovery), H.TIMI (the ESP ROM keeps its timeout there; the disk ROM
  its motor timer), H.KEYI, the slot work area, and the RAM just below
  HIMEM (the ESP ROM takes 30 bytes there): the game's interrupt routine
  is the BIOS's, with the BIOS in page 0.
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

## 9. Network (step 2a): TCP/IP UNAPI

`c/platform/msx/tcp_unapi.c` implements `tcp.h` (under `netdev_soft.c` and
`ws.c`, as on the Spectrum and the CPC) on any TCP/IP UNAPI implementation
(Konamiman's specification 1.1):

- **Discovery** through EXTBIO (FFCAh; only if HOKVLD, FB20h bit 0, says
  an extended BIOS is there) with DE = 2222h and ARG (F847h) = "TCP/IP":
  the number of implementations, then the first one in ROM or page 3. In ROM (segment FFh): called through `CALSLT`
  (001Ch: MSX-DOS keeps it in page 0); in page 3: called directly; in
  mapped RAM (a RAM helper: InterNestor Lite under MSX-DOS 2): not
  supported yet, the NETWORK row stays NONE.
- **Page 1.** `CALSLT` switches page 1 to the implementation's slot, and
  the game's code and variables there are gone for the call: the file is
  linked first (`c/CMakeLists.txt`'s `PLAT_FIRST`), so that its call stub
  and its 256-byte bounce buffer and parameters block are in page 0
  (0200h-03F9h, `tools/check_sizes.py` checks it), and what the implementation reads or writes (the host
  name, the data sent and received, the TCP_OPEN block) is copied through
  them.
- **Calls:** TCPIP_DNS_Q and DNS_S (a dotted address is taken at once),
  TCPIP_TCP_OPEN (active), TCP_STATE (established, closed), TCP_SEND
  (pushed, 256 bytes a call), TCP_RCV (256 bytes at most), TCP_CLOSE and
  TCP_ABORT (when the close fails), TCPIP_WAIT between polls; 10 s for DNS
  and for the connection; a full send buffer (ERR_BUFFER) waited for 2 s;
  only ERR_NO_CONN and ERR_CONN_STATE end a connection on a receive.
- **What the network ROM needs is kept:** the BIOS's interrupt routine
  (H.TIMI: the ESP ROM's timeout counter), the EXTBIO hook, the slot work
  area; the ESP ROM takes its 30 bytes below HIMEM at its first call (above
  the BDOS under MSX-DOS: not the game's). MSX-DOS starts after every ROM
  has initialised: nothing to defer.
- **Memory:** the network costs about 8 KB: `BOMBER.COM` ended at BC70h
  then (step 2a),
  912 bytes under the size check's C000h, 6.5 KB under the BDOS at D606h (an
  MSX1 with one drive) for the stack and a lower BDOS. Under 1 KB left (more
  drives or partitions, MSX-DOS 2, Nextor) the game says so at its start and
  returns to DOS; the group cache (4 KB) could shrink if that is ever met.
  (It does since #198: the cache is no variable of the
  program's any more. It takes what is free between the variables and the
  stack's 1 KB at the start, `tpa_check`: its 64 entries while 4 KB are
  there, which is while the program ends 1400h or more under the BDOS (by
  about C200h with the BDOS at D606h, sooner with a lower one), else 32,
  16 .. 1. The program ends at AF7Ch, 4.2 KB under the size check's C000h
  where it had 177 bytes. A replay of dm4 takes the same time with 64
  entries as before, and with 8 or 2 its slowest frame, a stage's start,
  0.6 and 0.7 s for 0.5. The message of too little memory printed the disk
  ROM's bytes on MSX-DOS 1: its text is in page 1; it goes out a character
  at a time now.)

Tested in openMSX 22.0+ (`OPENMSX_COMMIT`) with `-ext smxwifi` (the SM-X
Wi-Fi: an emulated ESP32 on the host's sockets) and DucaSP's
`ESPUNAPI_IO.rom` (`tools/ci/msx_roms.sh`: the commit whose ROM openMSX's
extension names, sha1 8ef4c177; test-only, never shipped), against the local
relay (`tools/msx_match.py`, `tools/crossplay.py`'s machine `msx`):

| Test | Result |
|---|---|
| discovery under C-BIOS from MSX-DOS 1 (MSX1) | one implementation, in ROM in slot 1 (`CALSLT`) |
| MSX1 against MSX1, 2 players, 20 s | 21 hashed frames, 0 mismatches; 16.6 frames a second each; input delay 5 frames |
| the extension in slot 1, in slot 2 | both found and played (0 mismatches) |
| 4 players (2 + 2) | 0 mismatches |
| a forfeit (ESC held) | the joiner in its lobby, in the room; the host sees it gone after 1.2 s and wins, in its lobby |
| a cut link (the joiner's openMSX stopped) | the host sees it gone after 7.3 s (the relay's stall rule) and wins; the joiner, resumed, CONNECTION LOST at once |
| an MSX2 (C-BIOS_MSX2_EU_DISK), an MSX1 at 60 Hz | 0 mismatches |
| cross-play: MSX hosts, CPC (tools/cpcemu.py) joins; CPC hosts, MSX joins | 18 hashed frames, 0 mismatches, the fields identical at the end |

CI: `emulators.yml`'s `msx` job plays these matches after the replays (2
and 4 players, a forfeit, a cut link, an MSX2). The ESP ROM was not tried
under a real MSX BIOS (none here): its start under C-BIOS from MSX-DOS 1 is
what was tested.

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
  program counter sampled; `SAMPLE=flush` the flush only, `SAMPLE_LATE=1`
  the late frames only); `PROF=1`, `TRACE=K` (T-states between the flush's
  steps in game frame K); `SHOT=file.png` the screen at `SHOT_AT`;
  `DUMP_EVERY`, `KEEP_SCREENS=DIR` (the screens of two builds compared);
  `MACHINE=` the machine.
- CI: the build and its size check (`build.yml`'s z80 matrix, `MSX`), and
  `emulators.yml`'s `msx` job: openMSX built at `OPENMSX_COMMIT`
  (`tools/ci/openmsx.sh`, cached by the commit; about 8 minutes on a runner
  when the cache misses, `libglu1-mesa-dev` and the X11 headers from apt),
  the MSX-DOS 1 files from `NEXTOR_TOOLS_URL` checked against
  `NEXTOR_TOOLS_SHA256` (`tools/ci/msxdos_files.sh`, test-only, never
  shipped), every recording at 50 Hz and dm4 and coop4 at 60 Hz under
  `tools/ci/par.py`.
