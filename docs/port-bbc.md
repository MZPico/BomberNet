# BomberNet on the BBC Master 128: plan and progress

The third 6502 port (#53), after the Atari XL/XE and the C64, on the same
work: llvm-mos, the 6502 helpers in `c/cpu/6502/`, `netdev_soft.c` and
`ws.c` with binary input lines. First released, as experimental, in
0.4.0-rc7; not yet tried on a real Master.

The owner's decisions (December 2026):

- **The machine: the Master 128 only.** Its shadow RAM takes the screen, so
  all of main RAM is the program's (below). An unexpanded Model B cannot
  hold even local play in any screen mode; a B with sideways RAM, or a B+,
  is not a target.
- **The screen: Mode 2**, cut to the game's 25 character rows, in the
  shadow RAM: the MZ-700's eight colours exactly.
- **The file: a DFS `.ssd` disc** that boots with SHIFT+BREAK.
- **The test bench: MAME** (`bbcm`), headless, driven by Lua.
- **The network (step 2): a Hayes Wi-Fi modem on the RS423 port**, below.
- No real hardware for now.
- The key sets stay as they are (cursor keys + SPACE/COPY, W A S D + E);
  the sticks keep the BBC's convention (a high reading is left or up),
  untested in play.

## Steps

1. **Local play**: the platform layer, the title, 1-4 local players,
   tones, the 60 ms frame; every recording replays with its hashes in MAME;
   sizes and frame time measured. Done, see below.
2. **The network** over a Wi-Fi modem on the RS423 port: the driver, the
   lobby and matches, BBC against BBC and against other machines, CI, the
   release file. Done, see below.
3. **Hardware test, release.**

## Why the Master, and its memory

What the game needs (the C64 build, llvm-mos `-Os`, the same core and
compiler): about 30.5 KB for local play (20 KB code, 2.5 KB constants,
7.7 KB variables), about 50 KB with the network (38 KB code). A Model B has
32 KB with the screen in it: after Mode 7's 1 KB about 29.5 KB are left,
after a 16 KB Mode 2 screen 14.5 KB. The Master 128 has more:

- ACCCON ($FE34) bit X puts the CPU's $3000-$7FFF on the 20 KB shadow RAM,
  where the screen is (bit D: the CRTC shows it). Only the cell drawing sets
  X, so all of main RAM is the program's.
- ACCCON bit Y pages the 8 KB HAZEL RAM in at $C000-$DFFF, the filing
  system's workspace, free once the program is loaded (the MOS's IRQ entry,
  $E59E, is above it).
- ROMSEL ($FE30) 4-7 are four 16 KB sideways RAM banks at $8000-$BFFF.

So main RAM (30.5 KB) + HAZEL (8 KB) + one sideways RAM bank (16 KB): about
54.5 KB, the network build's 50 KB with room to spare, one bank fixed and no
code banking. (Checked in MAME first: shadow and main RAM apart, HAZEL
writable, bank 4 writable.)

### The memory map (`c/platform/bbc/bbc.ld`)

| | |
|---|---|
| $00-$1F | llvm-mos's imaginary registers |
| $0900-$0CFF | the RS423 receive ring (1 KB): the MOS's buffers, free with the MOS out ($0D00, the filing system's NMI code, left alone) |
| $20-$9F | the zero page: the language's and the Econet's (the MOS is out) |
| $0E00-$2FFF | low: the start-up, the code that runs with the shadow screen paged in (`bbc.s`: the flush, a cell's drawing, the interrupt), the glyphs and the flush's tables, the constants |
| $3000-$7FFF | main: code |
| $8000-$BFFF | sideways RAM bank 4: code that does not fit lower (none yet); the test's recording in banks 5 and 6 |
| $C000-$DFFF | HAZEL: the variables, the C stack from $E000 down |
| shadow $3000-$6E7F | the screen, 16,000 bytes |

The linker spills code that does not fit in main into sideways RAM, then
low (`--enable-non-contiguous-regions`; with LTO the code is one section, so
the network build will need `-ffunction-sections` for the spill to work).
What runs or is read while ACCCON's X bit is set (the flush, the interrupt)
must lie outside $3000-$7FFF: `.text.bbc_low`, `.rodata.bbc_low`,
`.data.bbc_low` sections, placed first in low memory; the variables are in
HAZEL anyway.

### Loading

`tools/build_bbc.py` writes `build/bbc/bomber.ssd` (80 tracks, `*OPT 4,3`):
`!BOOT` (*EXEC'd) runs `*SRLOAD S4 8000 4 Q` when there is code for bank 4,
the test's `*SRLOAD R5 8000 5 Q` and `R6`, and `*RUN BOMBER`: one file from
$0E00 (low and main RAM, about 25 KB) that starts at $0E00. The start-up
(`bbc.s`, `.init.*`) masks the interrupts, pages HAZEL in, selects bank 4,
copies the zero page's initial values, zeroes the variables; `plat_init`
then takes the machine: the system and user VIAs' interrupts off, IRQ1V to
`bbc_irq`, no MOS call afterwards.

## Step 1: local play

`c/platform/bbc/` (`plat_bbc.c`, `bbc.s`, `bbc.ld`, the generated
`tables.c`), built by `tools/build_bbc.py` (llvm-mos `mos-common-clang -Os
-mcpu=mos65c02`, our own linker script and start-up as the SDK's `eater`
target has; the SDK has no BBC target).

- **Screen.** Mode 2 by the CRTC (R6 = 25 rows, the vertical sync moved
  to centre them, the screen at $3000) and the video ULA ($F4, the palette
  logical n = colour n). A cell is 4 x 8 pixels, 16 bytes in a row at
  $3000 + 640 row + 16 column: the left byte's 8 rows, then the right
  one's. Its glyph (white: every bit of a lit pixel) ANDed with its ink's
  colour mask (the ink in both pixels' bits); one ink a cell on black, as on
  the MZ; a paper colour (the title's inverse text) is the glyph inverted.
  The players' cells in the MZ's player colours (green, yellow, white,
  blue), `cell_ink` remembering what each cell was drawn in, so
  `plat_player_colour` redraws only a cell not in that colour already (as
  the C64's colour RAM keeps a colour). The network's own-player bar
  (`plat_hud_own`) is the cell inverted in the player's colour.
- **The glyphs** (`tools/make_bbc_tables.py`): 4 x 8 from the MZ
  characters: a hand-drawn 3 x 7 font for the letters, digits and the
  punctuation the screens use, and the title's arrows; the dot graphics a
  pixel a dot; the checkers kept; the brick its own pattern (as the
  Atari's); the rest halved (a pair of pixels lit if either is). 116
  glyphs, 1856 bytes.
  `--halved` halves everything, for comparison: the walls look bolder, the
  text cannot be read (`build/bbc/cmp_menu.png`, `cmp_bombs.png`: left the
  build, right halved).
- **The flush** (`bbc.s`, `bbc_flush_row`): a row's marked groups (title:
  everything), draw_buf against shadow_vram, a changed cell's 16 bytes
  unrolled; the shadow screen paged in for the row, the interrupts on. An
  unchanged cell about 20 cycles, a changed one about 330; a whole new
  screen (the title, a stage start) about 0.2 s, `input_hold` every 4 rows.
- **Time.** The system VIA: CA1 (vertical sync) counts `bbc_ticks`
  (`PLAT_CLOCK`, 12 a quarter second); a frame is 3 of them. T1 every 5 ms
  counts the tones down; the user VIA's T2, free-running at 1 MHz, is the
  test's microsecond clock.
- **Input.** The keyboard read key by key through the system VIA's port A
  (the scan off: the addressable latch's bit 3 low), several at once.

  | Source | Keys |
  |---|---|
  | key set A, "CURSOR AND SPACE" | the cursor keys; SPACE fires (COPY when another player has key set B: "CURSOR AND COPY") |
  | key set B, "WASD AND E" | W A S D, E fires |
  | joysticks 1 and 2 | the analogue port's two sticks, read as digital (the ADC, at $FE18 on the Master, its four channels in turn at its end-of-conversion interrupt; in MAME with `-analogue acornjoy` all four follow the sticks, the play with them not tested), the buttons on PB4/PB5; off until the menu's JOYSTICK row says ANALOGUE (an empty port reads anything) |
  | text entry (the room code) | the letters and digits; DELETE deletes, RETURN, ESCAPE cancels |

  ESCAPE leaves a match (BREAK is a reset on the BBC).
- **Sound.** The SN76489 through the system VIA's port A and the latch's
  bit 0: the MZ's tone dividers as the chip's 10-bit periods (an octave up
  where too low), voice 0 for the steps, voice 1 for the rest, ended by the
  5 ms interrupt whatever the game is doing. The keyboard shares the port:
  a key's read masks the interrupts for a few dozen cycles, a tone's three
  writes for about 150.
- **The interrupts are never off for long.** Step 2's RS423 at 19,200 baud
  brings a byte every 520 us into the ACIA's one-byte register, so nothing
  masks them for more than a few hundred cycles: the flush runs with them
  on (the interrupt's code and data are in low memory, outside the shadow
  screen's window).

### Tests

`tools/bbc_test.py` builds each recording with `tools/build_bbc.py --test`
(`BBC_TEST`: the header compiled in, the records in sideways RAM banks 5
and 6, 2730 a bank), boots it in MAME (`bbcm`, SHIFT held at power-on),
replays it from the title with every game frame's hash checked and its work
timed (from the frame sync to the next, the flush included, in us), and
reads the figures (`bbc_test`, low memory) through Lua once it is done; the
machine then stops, the background green (identical, no late frame),
yellow (some late) or red (a hash differed). `tools/bbc_play.py` plays:
the title, the menu by the cursor keys (2 players, deathmatch), every key of
both key sets moving its player out of its corner and back, a bomb from each
and its fire; screenshots in `build/bbc/` (`title`, `menu`, `game`, `bombs`,
`fire1`-`fire4`).

Every recording replays with every hash equal: dm4, coop4, dm2, coop1,
dm2s, coop2s and all 2994 frames of coop2-score.

Frame work in MAME (bbcm, 2 MHz 65SC12), hashing every 16 frames as in a
network match:

| Recording | Median | 90th percentile | 99th | Mean (flush) | Over 60 ms |
|---|---|---|---|---|---|
| dm4 (4 players, deathmatch) | 16.0 ms | 22.7 ms | 34.7 ms | 17.7 (5.2) ms | 1 of 497 |
| coop4 (4 players) | 17.5 ms | 25.7 ms | 33.9 ms | 20.0 (6.3) ms | 2 of 497 |
| dm2 (2 players) | 15.7 ms | 17.5 ms | 25.7 ms | 16.5 (5.7) ms | 2 of 497 |
| coop2-score (2 players, 2994 frames) | 15.7 ms | 19.8 ms | 30.3 ms | 17.7 (5.6) ms | 14 of 2994 |
| dm4 without the hash (a standalone game) | 14.0 ms | 20.1 ms | 32.9 ms | 15.4 (5.2) ms | 1 of 497 |

The frames over 60 ms are the round and stage starts (the map generation
and the whole screen drawn again: 0.3-0.37 s), as on the other machines.
The recordings that hash every frame (coop1, dm2s, coop2s: a test setting)
take 43-45 ms. So the Master is the fastest 6502 machine of the game (the
C64 43 ms, the Atari 41): about 40 ms of the 60 are left for the network.

Size (local play, `-Os`): 20.8 KB of code; low memory 5.4 of 8.5 KB, main
16.5 of 20 KB, HAZEL 4.4 of 8 KB (the C stack in the rest), sideways RAM
unused; the file BOMBER 25 KB. `tools/check_sizes.py` checks the variables'
end against 1 KB of soft stack and 1 KB kept free in low memory (the RS423
driver's interrupt code must be there; step 2's is in, the 1 KB still kept).

## Step 2: the network

The owner's decision: a Hayes Wi-Fi modem (an ESP8266 or ESP32 with
Zimodem, stardot's esp8266_modem, FreeFi-232 and the like) on the Master's
built-in RS423 port at 19,200 baud 8N1; a Sprow Master Ethernet module
(OSWORD &C0 sockets) is a possible later second backend. The platform id
is `bbc-master` (`NET_PLATFORM`), the lobby's name BBC MASTER, the list's
BBC (`relay/relay.py`'s `MACHINES` and `PLATFORMS`; the production relay's
lists in mz-catalog are to get the same, below).

- **The driver** (`c/platform/bbc/tcp_modem.c`, behind `tcp.h`, with
  `netdev_soft.c` and `ws.c`): the commands of the ST's and the PC's
  (`AT`, `ATE0`, `ATNET0` with ERROR tolerated, `ATDThost:port`, CONNECT
  and its LF, the "+++" guard of a second each side, ATH, NO CARRIER
  matched in the stream; a modem still online from before is hung up
  first). The MOS is out (step 1), so the MOS's RS423 buffers (OSBYTE 2/7/8)
  are too: the 6850 ACIA is driven by our own interrupt, first in
  `bbc_irq` (`bbc.s`). Received bytes go into a 1 KB ring at $0900 (a
  zero page head pointer, `bbc_rs_rxp`), sent ones come from a 256-byte
  ring in HAZEL through the transmitter's interrupt (on while the ring
  holds bytes), so `tcp_send` never waits for the line. The serial ULA
  ($FE10 = $40) selects RS423 and 19,200 both ways; the ACIA is set to
  8N1, divide by 64, RTS low (`$96`; `$B6` with the TX interrupt). The
  timeouts count the vertical sync's ticks, now 16 bits
  (`bbc_ticks_hi`). No RTS/CTS flow control: the 6850 itself stops sending
  while CTS is high (a cable without handshake links CTS to RTS,
  `docs/setup/bbc-master.md`), and the ring is long enough for the game's
  longest stretches without a read (a whole screen drawn, a stage's map:
  0.2-0.37 s, 400-700 bytes of a full line).
- **A lost link and the call** are kept apart: `online` (the call carries
  the game's bytes) and `in_call` (the modem may still be in data mode).
  A transmit ring that stays full for 2 s (CTS held off) clears `online`
  only: the link is lost for `ws.c`, but the modem must still be hung up
  before a dial, or the next ATDT would go to the far end as data. A NO
  CARRIER in the stream clears both. The hang-up (`hang_up`): the ring
  emptied first (or, CTS still off after a second, dropped), a second's
  quiet, "+++" (all of it sent, or no escape), a second's quiet, ATH; done
  on a NO CARRIER at any point or any answer to a clean ATH (the firmwares
  differ: `docs/port-pc.md`, "The hang-up"; up to 0.4.0-rc7 an ERROR, stardot's
  answer, left `in_call` set and no room could be joined any more). It
  is bounded (about 8 s when nothing goes out at all); one that fails
  leaves `in_call`, and `tcp_open` then tries it again and fails cleanly
  (NO CONNECTION) rather than dial. Bytes lost (ring full, ACIA
  overrun) are counted (`bbc_rs_lost`): none in any test.
- **The interrupts:** the ACIA's part of the handler costs about 70 cycles
  a byte; the program masks the interrupts for 150 cycles at most (a
  tone's writes), the handler's longest path (a byte, a tone ending, the
  ADC) is a few hundred: well inside the 1,040 cycles a byte takes at
  19,200 baud (the 6850 holds one more in its shift register).
- **Size** (`-Os`, the release build): code 39.5 KB; low memory 6.5 of 8.5 KB
  (2.2 KB free, 1 KB kept by `check_sizes.py`), main 19.5 of 20 KB, sideways
  RAM bank 4 15.7 of 16 KB, HAZEL 6.3 of 8 KB (the variables end at $D8AE:
  the soft stack has 850 bytes beyond the 1 KB kept); the file BOMBER 28 KB,
  S4 15 KB. The linker spills functions between main, bank 4 and low memory
  by itself (LTO keeps them in sections of their own). What is left: about
  0.5 KB in main, 0.7 KB in bank 4, 1.2 KB in low memory beyond the 1 KB kept.
  Bank 4 is selected once at the start and never switched (but for the
  test's recording, interrupts masked), so code there runs like any other.
  bbc.s took two more bytes of zero page (`-mlto-zp=98`).
- **Frame time with the network** (`CFLAGS_BBC=-DBBC_NETTIME`: each game
  frame's work, from one frame sync to the next, the network's waits for
  the other machine included, emulated microseconds; MAME in real time on
  a busy desktop, so the waits are long ones at times):

  | Match | Median | 90th percentile | 99th | Mean | Over 60 ms |
  |---|---|---|---|---|---|
  | 2 players (BBC + BBC), 30 s | 20.1 ms | 23.2 ms | 28.3 ms | 20.1-20.6 ms | 0 of 501 |
  | 4 players (2 + 2), 60 s | 23.4 ms | 31.6 ms | 60.0 ms | 26.7 ms | 0 of 963 |

  Against step 1's replays (dm2 15.7 ms median, dm4 16.0) the network costs
  about 4-7 ms a frame (the polling, the WebSocket and the input lines, the
  ring's bytes): about 35 ms of the 60 are still left. Both machines ran
  at 16.7 game frames a second, full speed, when the desktop was quiet.
- **Tests** (`tools/bbc_match.py`): two MAMEs (`bbcm`, `-video none`, in
  real time), each with the modem of `tools/st_modem.py --listen` (its
  new TCP-listener mode: MAME's bitbanger socket is a TCP client, so the
  modem listens first) on `-rs423 null_modem -bitb
  socket.127.0.0.1:PORT`, the null modem at 19,200 in its own
  `-cfg_directory`'s `bbcm.cfg` (`:rs423:null_modem:RS232_TXBAUD` and
  `RXBAUD`, value 9). A Lua script dumps the game's variables every fifth
  TV frame and logs every game frame's number and hash, and takes keys and
  pokes from a command file; the harness pokes the menu, presses keys,
  compares every 16-frame bucket's hash. Results, every hash equal:
  - BBC against BBC, 2 players (30 s, 32 buckets) and 4 players, two on
    each (60 s, 61 buckets);
  - **a forfeit** (`FORFEIT=1`): the joiner's ESCAPE held, its FORFEIT seen
    by the relay; the joiner in its lobby, in the room; the host sees its
    player gone 1.2 s later, plays on, wins the round and the match (its
    fire through the boxes), back in its lobby;
  - **a cut link** (`CUT=1`: the joiner's modem passes nothing more,
    silently, the call open, as a dead Wi-Fi; SIGUSR1 to `st_modem.py`):
    the joiner shows CONNECTION LOST after its 10 s and leaves the room;
    the relay's stall rule marks it gone, the host wins the match;
  - **cross-play** (`tools/crossplay.py`, machine `bbc`): a ZX Spectrum
    48K (zxemu, Spectranet) hosting the BBC, 300 frames, and the BBC
    hosting the Spectrum, two matches played out (`MATCHES=2`): every
    hash and the fields equal, the lobby listing `1 BBC MASTER` and
    `2 ZX SPECTRUM 48K` with their scores.
  - **a stalled line** (`STALL=1`; `bbc_cts_hold`, a BBC_NETTIME
    variable, makes the driver see CTS held off: MAME's null modem has no
    CTS of its own to drop): the host's send gives up after 2 s, its link
    lost (CONNECTION LOST), its hang-up cannot go out, the call stays up;
    the line back, a new room: the old call ended before the new dial
    (here the relay had closed it meanwhile), a second match with every hash equal;
  - Killing the modem instead stalls MAME (its bitbanger socket closed),
    hence the silent cut.
- **CI**: the emulators job "BBC Master in MAME" builds `build/bbcnt`,
  checks its size, and runs five matches (2 and 4 players, the forfeit,
  the cut link, the stalled line) two at a time through `tools/ci/par.py`, each with a relay
  of its own (`tools/ci/with_relay.sh`) and a second chance
  (`tools/ci/retry.sh`); `tools/ci/affected.py`: the BBC is a soft-network
  machine now (`netdev_soft.c`, `ws.c`), `tools/st_modem.py` and
  `tools/set_relay.py` run its job.
- **The release**: `bombernet-<version>-bbc-master.ssd` (`release.yml`'s
  files and notes); `tools/set_relay.py` patches the relay in the disc's
  BOMBER (found in the DFS catalogue), `tools/ci/check_release.py` reads the
  catalogue on its own (the files apart, `!BOOT`'s commands, boot option 3)
  and checks BOMBER's relay field; the disc is compared with its build byte
  for byte as every file is.
- **For the production relay** (mz-catalog, not changed here):
  `workers/site/net.js` `PLATFORMS` gets `'bbc-master'`;
  `workers/site/net-modules.js` the lobby name `'bbc-master': 'BBC MASTER'`
  and the list's abbreviation `'bbc-master': 'BBC'`; not in `RUNAHEAD`
  (`net-rooms.js`): the BBC runs in lockstep. Until then the production
  relay counts the BBC as an unknown platform (it plays the same).

## The test bench

MAME 0.264 (`/usr/games/mame`; CI may install it with apt) with b-em's ROMs
(`github.com/stardot/b-em`, `roms/`, which it distributes "in good faith";
CI may fetch them at a pinned commit), set up in `~/src/bbc-roms` as a
MAME rompath:

- `bbcm/mos320.ic24`: b-em's `roms/os/mos320.rom` (another dump of MOS 3.20:
  MAME warns about the checksum, it runs); `bbcm/mos320.cmos`: b-em's
  `cmos.bin` (DFS, BASIC);
- `saa5050/saa5050`: the teletext character ROM, made from b-em's
  `src/m7makechars.c` (960 bytes: 96 characters of 10 rows of 5 bits).

`tools/ci/bbc_roms.sh [DIR]` fetches them (`BEM_COMMIT` in
`tools/ci/toolchains.env`) and makes the SAA5050 file. CI's emulators job
"BBC Master in MAME" installs Ubuntu's MAME (`MAME_VERSION`), caches the
ROMs, and replays every recording side by side (`tools/ci/par.py`, each
with a second chance), every hash checked: about 40 s for all seven on a
desktop.

`tools/bbc_test.py` and `tools/bbc_play.py` run MAME headless
(`-video none`, SDL's dummy drivers, `nice`), with their own nvram and cfg
directories (a saved CMOS changes the boot), keys pressed through the
keyboard's ioport fields (MAME's `natkeyboard` typed shifted digits into
BASIC). Variables: `MAME`, `BBC_ROMS`, `LLVM_MOS`.

b-em itself would need Allegro 5 (`sudo apt install liballegro5-dev
liballegro-acodec5-dev liballegro-audio5-dev liballegro-dialog5-dev
liballegro-image5-dev`); MAME is enough.
