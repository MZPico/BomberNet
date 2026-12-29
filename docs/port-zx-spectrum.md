# BomberNet on the ZX Spectrum 48K: feasibility and plan

Status 2026-09-29: steps 0 to 6 are done. The game plays locally and over the
network (Spectranet) on the Spectrum build, at the MZ's speed, and an MZ-800
and a Spectrum play in the same match. What remains needs hardware or
an emulator with a Spectranet (step 7); browser play is not planned (step 8).

Rule that shapes everything: every port simulates the MZ field, 40 x 24 logical
cells plus a status line, so that any machine can play any other over the relay.
A port only chooses how a logical cell is drawn.

## 1. Measurements taken from the MZ build (0.1.0)

| Item | Value | Source |
|---|---|---|
| Program code | 26.9 KB | `bomber.map`, CODE section |
| Constant data (tables, logo, strings) | 2.6 KB | rodata |
| Initialised data | 0.3 KB | data |
| Buffers (three 1000-byte screen layers and variables) | 3.4 KB | bss |
| Distinct glyphs drawn (game and title together) | 79 | `game_table`, `title_table` |
| Game frame | 60.8 ms (three TV frames) | emulator, cycle counter |
| Logic per frame, busy 4-player coop | 28 ms average | emulator |
| Screen flush per frame | 19.7 ms, constant | emulator |

The frame is 60 ms, not 20 ms. Consequences: the CPU budget per frame is three
times larger than a 50 Hz game would have, the network carries about 17 messages
per second per device, and the lobby of 0.1.0 shows the input delay too low by
a factor of three (it multiplies frames by 20 ms). That display is to be fixed
on the MZ first (step 0).

## 2. The machine

| Aspect | ZX Spectrum 48K | Effect on the port |
|---|---|---|
| CPU | Z80 at 3.5 MHz | Same speed as the MZ-700; logic cost carries over |
| Free RAM | 42,240 bytes (5B00h-FFFFh), of which 9,472 are contended (slower) | Tight, see the budget below |
| Screen | 256 x 192 bitmap, colour per 8 x 8 cell | 6 x 8 pixel cells: 40 x 6 = 240, 24 x 8 = 192 |
| Status line | No 25th row | Scores are written into the bottom wall row |
| Colour | Attribute grid (8 px) does not match the cell grid (6 px) | Walls and bricks one colour; figures set the attribute where they stand; some spill onto neighbours |
| Frame timing | 50 Hz interrupt | Three interrupts per game frame; simpler than the MZ timer |
| Keyboard | 8 half-rows, several keys at once | Two keyboard players possible |
| Joysticks | Kempston (port 1Fh), Sinclair (as keys) | Third and fourth local player |
| Sound | 1-bit beeper, CPU driven | In play, the frame's first tone only, a third of its length (#63); the title keeps whole tones |
| Toolchain | z88dk `+zx`, same compiler as the MZ build | Core compiles unchanged; struct layout identical, so state hashes match |

### Memory budget (48K)

| Part | Bytes |
|---|---|
| Game code, MZ platform layer replaced by the ZX one | 27,000 |
| Tables, logo, strings | 2,600 |
| Glyphs, 79 x 8, shifted at draw time | 650 |
| Pre-shifted copies of the ~30 in-game figure glyphs (speed) | 1,500 |
| Buffers | 3,400 |
| Network device in software: state machine, JSON, WebSocket client | 4,000 |
| Network data: 32-frame input window, two line buffers | 1,000 |
| Stack, initialised data | 600 |
| **Total** | **40,750 of 42,240** |

It fits with about 1.5 KB to spare. Reserves if needed: the second compiler
back end of z88dk (usually 10 percent smaller code), a shorter title legend, a
smaller input window.

### Frame budget

| Part | MZ (measured) | ZX (estimate) |
|---|---|---|
| Logic | 28 ms | 28-33 ms (some code in contended RAM) |
| Screen: compare 1000 cells, draw the changed ones | 19.7 ms | 10 ms compare + 0.17 ms per changed cell; 80 cells = 24 ms |
| Network calls | under 1 ms (card) | 2-4 ms (socket poll, JSON) |
| **Frame** | **48 of 60 ms** | **about 55-60 of 60 ms** |

Feasible, with little slack in busy frames. The cell drawing routine and the
compare loop are the two pieces that must be hand-written assembly. Lockstep
runs at the pace of the slowest device, so an overrun slows a match but does
not break it.

## 3. Network options

The MZ game talks to a card that does the networking. The Spectrum has no such
card, so the device logic (room state, input window, JSON, transport) runs on
the Spectrum itself, behind the same ten-command interface the core already
uses. Two transports are candidates.

| | A. Spectranet socket interface | B. ESP8266 modem on a UART |
|---|---|---|
| Hardware | Spectranet (Ethernet, W5100) and Spectranext (WiFi, 2025, same programming interface) | Spectrum Next (built in), ZX-Uno and similar FPGA machines; on real Spectrums only via the sound chip, which the 48K does not have |
| Works on a real 48K | Yes | No |
| Availability | Original Spectranet scarce; Spectranext sold by four retailers | Every Next has it |
| Programming model | BSD-style sockets, library lives in the interface's own paged memory | AT command dialogue over serial, all parsing in the program |
| z88dk support | Socket library ships with the interface's SDK | Present for the Next |
| RAM cost in the program | Low: call stubs only | Higher: command builder, reply parser, receive state machine |
| Cost per message | One send call; receive by polling a socket | Command, wait for prompt, payload, wait for confirmation: 10-20 ms at 115200 baud |
| Fits 17 messages per second | Comfortably | Yes, with little room for more players |
| Relay transport | Plain TCP; the WebSocket handshake and framing are written once in the program (about 600 bytes) | Same, on top of the modem's TCP |
| TLS | Not needed (the relay's card host is plain HTTP); Spectranext adds it | Modem firmware can do it |
| Emulation, desktop | Fuse (Spectranet, static IP only), FuseX (Spectranext, with a debugger) | CSpect via plugin, ZEsarUX with a physical module |
| Emulation, browser | A JSSpeccy fork with Spectranet exists | None found |
| Reach | Small, enthusiast, but the group that buys a network card wants network games | Largest installed base of networked Spectrums |

**Choice: A first.** It is the only one that runs on the target machine, it has
the better programming model and the better test tools. B is added later as a
second transport for the Next; only the lowest layer (open, send line, receive
line) differs, about 1 KB of code.

### Browser play: not planned

Decided 2026-09-29: the Spectrum version is for physical machines with a
Spectranet or Spectranext, and for desktop emulators that emulate one
(FuseX, Fuse). Online play in the browser stays with the original game on
the emulated MZ-800 on mzpico.com; a second browser version would add
nothing for players. A Spectrum and a browser player still meet in the same
rooms, since both use the same relay.

## 4. Architecture changes in the core

1. **Directory split**: `core/` (logic, menus, lobby, lockstep), `platform/mz`,
   `platform/zx`, `platform/host`. The MZ build must stay byte-for-byte
   equivalent in behaviour; the replay tool proves it.
2. **Status line as a platform decision**: own row (MZ) or inside the bottom
   wall (ZX and other 24-row machines).
3. **Network device interface**: today `net.c` does port I/O to the card. It
   becomes a set of ten functions with two implementations: the card (MZ,
   emulators) and the software device (ZX with Spectranet, later ESP). The
   software device is a C version of the firmware's `unicard_net.cpp`.
4. **Logical codes to glyphs**: the translation tables stay; on the ZX they
   yield a glyph number and an attribute instead of a character-ROM code.

## 5. Plan

| Step | Work | Result | Effort |
|---|---|---|---|
| 0 | MZ: lobby shows the delay in real milliseconds (60 per frame) | 0.1.1, done | 1 hour |
| 1 | Core and platform split, status-line hook, network device interface; MZ build verified by replay and lockstep tests | Same game, portable tree; done | 3 days |
| 2 | ZX platform, local play: z88dk build to `.tap`, 6 x 8 cell drawing, 79 glyphs redrawn, attribute rule, keyboard and Kempston, frame sync, beeper | Playable local game, 1-4 players; done (tested in a scripted emulator, tape file loads through the ROM loader) | 8 days |
| 3 | Determinism across platforms: scripted Spectrum emulator run replaying an MZ recording, hashes compared | Proof that both machines simulate identically; done: 4 recordings, 1,796 frames, no mismatch | 2 days |
| 4 | Software network device and WebSocket client on Spectranet sockets; against the reference relay, then production | Spectrum against Spectrum; done: in a scripted emulator with the Spectranet emulated at its programming interface, local relay and production, 2 and 3 seats | 6 days |
| 5 | Cross-platform match: MZ emulator against Spectrum emulator, automated | The goal of the port; done: either machine hosts, 2 and 3 seats, 300 frames with equal hashes | 2 days |
| 6 | Fit and speed on 48K: memory map, contended RAM placement, assembly for the hot loops | Holds 60 ms frames on a 48K; done: title at game pace, stage starts 400 -> 260 ms, 890 bytes spare | 4 days |
| 7 | Real firmware, then real hardware: FuseX (Spectranext's emulator: real Spectranet ROM, emulated W5100), then a Spectranext on a 48K | FuseX done: two FuseX against each other, local relay and production, equal hashes at full speed; hardware needs a unit and a tester | 2 days + hardware |
| 8 | ~~Browser play: Spectrum emulator with the card-style device on the play page~~ | Dropped: browser play stays with the emulated MZ-800 | - |
| 9 | ESP modem transport for the Next | Next owners without a card | 4 days |

Steps 0 to 6 are about five weeks of work and need no hardware. Step 7 is the
first point where a purchase or a volunteer is needed.

## Measured after step 2

| Item | Estimate | Measured |
|---|---|---|
| Program with buffers, no network code | 35.5 KB | 33.3 KB (24000 to 57298), about 8 KB free |
| Logic per frame, busy 4-player game | 28-33 ms | 25.7 ms average, 33 ms worst |
| Screen routine | 24 ms | 18.7 ms fixed plus 1.5 ms per redrawn group; 21 ms average |
| Groups redrawn per frame | up to 80 cells | 1.5 on average, 6 at most |
| Frame | 55-60 ms | about 46 ms, every game frame is exactly three TV frames |

What turned out differently from the plan:

- Almost nothing changes on screen from one frame to the next, so the cost of
  the screen routine is the comparison of the 960 cells, not the drawing. The
  first version took 48 ms; keeping the pointers in registers and moving the
  routine out of contended RAM brought it to 19 ms.
- Link order matters on the 48K: the first 8 KB of the program are in
  contended RAM. Menus and lobby are linked first, the frame loop last.
- The status line is written on the bottom wall: the row becomes a bar in the
  wall's colour with black text, and each player's number is in the player's
  colour. Mixing text cells with wall cells looked
  cluttered.
- Joysticks: Kempston, Fuller and Cursor are selectable, the two Sinclair
  sticks are always there as key sets. Which inputs a joystick kind allows is
  now the platform's decision (`plat_input_allowed`).
  A Kempston or Fuller port without its interface floats: it returns the
  screen's bytes as the ULA fetches them, and FFh between the fetches. The
  port is read nine times in a row at an odd spacing, and only nine equal
  readings count, else the last nine that were (up to 0.4.0 the sticks were
  read in the border only, and hardly ever in a match with a slower machine,
  whose frames all run late).
- Sound follows the MZ in pitch and length; the MZ blocks during a tone too,
  so the frame budget is the same. On the 48K, during play, only a frame's
  first tone sounds, at a third of its length (issue #63; see "Frame time
  and key lag"); the 128K plays them whole on the AY.
- The ROM interrupt routine is kept (IM 1). It counts the TV frames for the
  frame limiter and costs a keyboard scan every 20 ms. An own handler would
  save about 1 ms per frame and is left for step 6 if needed.
- The MZ emulator ran tests at real-time speed and waited for an audio sync
  that never comes when headless: 7.5 s per game frame. `tools/emu.py` now
  switches it to maximum speed: 0.08 s per game frame, a 500-frame replay in
  about a minute.
- The emulator used for tests is the Python package `zx` driven by
  `tools/zxemu.py`, not Fuse: it is scriptable, headless, and runs a
  500-frame replay in seconds. Fuse or real hardware remain for a final look.

## Measured after step 4

| Item | Result |
|---|---|
| Program with network code and buffers | ends at 64,436; stack peak about 330 bytes; about 760 bytes free |
| Send one input line (build, frame, socket call) | about 1.8 ms |
| Receive and store one input line | about 2.7 ms |
| 4 devices, worst case | about 10 ms of network work per frame on top of about 46 ms |

What turned out differently from the plan:

- sccz80 made the network code about 8 KB, not 5, and the program ran past
  64 KB. The C library's console driver, linked by the start-up code but
  never used, is redirected to nothing (1 KB); the input window is 16 frames
  (a peer is at most 8 ahead; too few, as it turned out: the peer also
  sends its keys 8 ahead of itself, and 0.4.0 keeps 32); the WebSocket frame header is written in
  front of the line instead of copying the line into a frame buffer.
- Per character work in C is slow on the Z80: the first version spent 31 ms
  per frame on one input line each way. The WebSocket payload is now copied
  in one block, and the input line is read and written by two assembly
  routines; the generic JSON reader remains for the lobby lines.
- Client frames use the mask key 0, so the payload needs no XOR.
- The reference relay writes `"a": 1` and Cloudflare writes `"a":1`; the
  reader skips spaces after keys.
- The server's keep-alive pings carry binary payload: the pong echoes it by
  its length, not by strlen.
- Test infrastructure: the emulator package keeps one keyboard for all
  machines in a process (fixed in `tools/zxemu.py`), and two machines that
  wait for each other over the network must be stepped side by side, never
  run one at a time.
- Not verified on hardware: the Spectranet calls follow the register
  conventions of its ROM sources and are exercised against an emulation of
  that interface, not a real card. Worth checking in FuseX (Spectranext's
  emulator) or on a unit before a release.

## Measured after step 5

`tools/crossplay.py` runs mz800emu (MZPico card emulated, JSON lines over TCP
to the relay) and the Spectrum (Spectranet emulated, WebSocket) against the
same local relay, one TV frame each in turn.

| Match | Result |
|---|---|
| MZ hosts, Spectrum joins, 300 frames | 18 hashed frames equal, no abort |
| Spectrum hosts, MZ joins | equal hashes, no abort |
| Spectrum hosts with 2 local players, MZ joins with 1 | equal hashes, no abort |
| End of a match | the 1000-byte fields of both machines are identical |

Both lobbies measured an input delay of 2 frames (120 ms) against the local
relay.

Found on the way, for step 6: the Spectrum's title screen runs at 6 TV
frames per frame (120 ms), twice a game frame, and its first two frames take
about 20 TV frames each while the whole screen is drawn. Menus react half as
fast as on the MZ; the game itself is not affected.

## Measured after step 6

| Item | Before | After |
|---|---|---|
| Title frame | 6 TV frames (120 ms) | 3 TV frames (60 ms), as the game |
| First title frame after entering it | 20 + 19 TV frames | 4 + 13 TV frames |
| First frame of a stage or deathmatch round | 20 TV frames (400 ms) | 11 TV frames (220 to 260 ms) |
| Program end, stack spare | 64,436, about 760 bytes | 64,306, about 890 bytes |

What was done:

- The title spent its time in C loops that fill the menu box, copy the logo
  and convert text character by character. Block fills and copies
  (memset/memcpy) and the five text routines in Z80 assembly
  (`common/z80_loops.c`, now `cpu/z80/loops.c`, also used by the MZ) fixed it and made the program
  smaller.
- After `clear_buffers` the Spectrum wipes its display in one pass (pixels
  and attributes pushed through the stack pointer) and marks the cells as
  blank, so only non-blank cells are drawn.
- A playfield has about 20 distinct groups of four cells. Groups drawn in
  the current flush are cached (32 entries by a hash of the four cells, a
  generation byte instead of clearing); a repeat is a copy of 24 pixel bytes
  and 3 attributes. On a real field 178 of 230 groups hit the cache.
- The status row is never cached: its colours differ from the same cells
  elsewhere.
- Checked: title, game and status line screens identical to the previous
  build after the same frames, on the Spectrum and on the MZ; all replays
  and the three network pairings pass.

Not done, not needed so far: an own interrupt routine instead of the ROM's
(about 1 ms per frame), a faster glyph renderer (the rest of the 260 ms).
Busy frames can reach 60 ms and more, but only while a sound plays: sounds
block the game, as they do on the MZ.

## Measured in FuseX (step 7, first part)

Steps 4 and 5 ran against an emulation of the Spectranet's programming
interface. FuseX (github.com/speccytools/fusex, the Spectranext fork of Fuse)
runs the real Spectranet ROM on an emulated W5100 whose sockets are host
sockets, so the game's calls go through the card's own firmware.
`tools/fusex_match.py` starts two FuseX, loads the game into each, has one host
and the other join, and compares state hashes while both run in real time.

| Match | Result |
|---|---|
| Local relay, 5 runs of 830 to 1,040 frames | 34 to 50 hashed frames equal per run, no abort |
| Production (api.mzpico.com resolved by the Spectranet's own DNS) | equal hashes, no abort |
| Speed, both machines | 16.1 to 16.5 frames per second: the full 60 ms frame, the emulators at real time |

Found on the way:

- The socket calls, their register conventions, DNS and the WebSocket client
  work unchanged on the real firmware.
- Two emulated Spectranets on one PC choose the same local port, and FuseX
  binds it on the host: the second connection to the same relay address
  repeats the first one's address pair and CONNECT fails (A = FBh). Real
  machines have their own addresses. The driver sends the second machine
  through a small TCP forwarder on another port (for production it also
  rewrites the Host line of the upgrade request).
- The Spectranext boots into its Resource Index, a network program, when a
  boot mount is set; its sockets stay open when a program is poked in. The
  driver gives FuseX a private home whose flash has no configuration, so it
  stops in the launcher menu, and starts the game from there
  (`make_fusex_home`, `boot_program` in `tools/fusex.py`).
- Test pitfall, not a game fault: a key press answered at a breakpoint
  stops the machine at each keyboard call and stretches its lobby frames.
  Pressed while the host measures the link, it made the host choose input
  delays of 4 to 6 frames; with the lobby left alone FuseX against FuseX
  chooses 2. `tools/netbench.py` (network timing) keeps its measurements
  clear of key presses.
- Test pitfall, not a game fault: a fire key held until the match starts
  drops a bomb in frame 1; in deathmatch the player dies at frame 92 and the
  round-over message waits for fire while the frames keep being exchanged.
  The driver presses keys only while the menus run.

Building FuseX on Linux (SDL interface):

    git clone --recurse-submodules https://github.com/speccytools/fusex && cd fusex
    git checkout cb198d3 && git submodule update && git apply <BomberNet>/tools/fusex-bombernet.patch
    cd 3rdparty
    D=$PWD/dist; mkdir -p $D/lib $D/include/mbedtls
    (cd mbedtls/src && make CFLAGS="-O2 -fPIC" lib &&
     cp -rp include/mbedtls/* $D/include/mbedtls/ && cp library/libmbed*.a $D/lib/)
    sed -i 's/^libssh2: mbedtls /libssh2: /' Makefile && make libssh2
    (cd libspectrum && ./configure --without-libaudiofile --without-libgcrypt \
       --without-zlib --without-bzip2 --prefix=$D && make && make install)
    cd .. && export PKG_CONFIG_PATH=$PWD/3rdparty/dist/lib/pkgconfig
    ./autogen.sh && ./configure --with-sdl && make

The 3rdparty Makefile's own mbedtls step did not build here, so mbedtls is
built by hand (position independent, for libssh2) and the libssh2 target no
longer depends on it. libspectrum is built by hand as well: the Makefile
builds it with `--with-fake-glib`, and FuseX needs the real GLib. The `fuse` binary
finds libspectrum in `3rdparty/dist/lib` (`tools/fusex.py` sets the library
path). Four faults in its GDB server matter for scripted tests:

- The network thread waits on a condition variable for the emulation to
  start and can miss the wake-up; the server then never accepts. Patched
  locally to poll (`debugger/gdbserver.c`, `network_thread`).
- The P packet (set one register) always fails; `tools/fusex.py` writes all
  registers with G instead. An interrupt (^C) sent right after a continue
  can be lost; the driver repeats it.
- The stop reply went out before the machine counted as trapped, so a
  command sent at once after a stop could be dropped and the driver hung.
- Nagle and delayed ACKs made a round trip about 60 ms; TCP_NODELAY on the
  GDB socket brings it to 0.3 ms.

`tools/fusex-bombernet.patch` fixes the first, third and fourth (the
second stays with the driver), and makes the trap wait only when no action
is scheduled. It also has a monitor command
`tstates` (frames since reset, T-states in the frame) for timing, and the
emulated W5100's own TCP_NODELAY (a real one sends at once;
`FUSEX_TCP_NODELAY=0` turns it off) with `FUSEX_W5100_TRACE=1` to trace its
data. It is made against FuseX cb198d3 (later upstream commits conflict):
check that commit out after cloning, then
`git apply` it in the FuseX tree before building.

`tools/fusex_match.py` needs a virtual display (`Xvfb :97 &`) and, for the
local relay, `uvicorn --app-dir relay relay:app --port 8765`. `RELAY=real`
plays through production; `TRACE_NET=1` prints the last Spectranet calls with
their results.

The RECV race (December 2026: a 48K in FuseX on Windows dropped from
staging matches as "stall zx-spectrum-48k"). The ROM's `F_recv` clears
Sn_IR.RECV, then `F_copyrxbuf` reads RX_RSR and loops while it is 0. Data
that FuseX's I/O thread adds between the two is taken by that RECV, and the
RECV bit stays set with nothing left (FuseX's RECV command only ever sets
it). POLLFD then reports data, and the next RECV spins in the ROM until more
comes. When the others wait for this machine's input, nothing more comes,
and after 6 s the relay drops it. `tcp_recv` therefore reads RX_RSR itself
(through page A, as `F_gethwsock` does) and calls RECV only when it is not
0. The FuseX patch also clears the bit in that case. To reproduce:
`FUSEX_W5100_STALE_IR=1 FUSEX_W5100_RACE_US=200 tools/fusex_match.py 20000`.
Without the check the game froze within a minute, with the PC at
02F2h-02F9h (the loop). With the check there were no stalls, and 1914
frames had equal hashes.

Still to do for step 7: a real Spectranext (or Spectranet) on a 48K.

## Frame time and key lag (December 2026, issues #34 and #35)

Measured in FuseX with the patch above, and in `tools/zxemu.py`, which
emulates contended memory too and gives the same figures frame by frame.

- `tools/zx_frametime.py fusex|zxemu REC [BUILD] [OUT.csv]` replays a
  recording and timestamps each frame's parts in T-states (flush, colours,
  wait, sim_frame_begin, input, logic); `tools/zx_frametime_report.py` sums
  the CSVs up. `QUIET=1` silences the tones, `NOHASH=1` drops the state hash
  (as local play), `MACHINE=pentagon` (FuseX only) runs without contention, `SUB=fn,...`
  splits functions by their callees.
- `tools/zx_keylag.py fusex|zxemu REC [BUILD]` times a key going down to the
  player's new cell written to the screen.

Findings: a frame's work is 35 to 42 ms median of the 60 ms frame, spiking
to 60-140 ms in explosions; late frames (3 TV frames or more at the sync)
are 7-30 % on the 48K and 2-13 % on the 128K, and cost about one TV frame
each (the sync restarts its count). On the 48K the beeper's tones, which
stop the CPU (a step 13 ms, a bomb 11, a death 30, a bonus 45), caused about
70 % of them before #63. Contention costs about 1 %. Per frame (128K, dm4): the flush
16 ms (it compares all 960 cells), colours 2.7, `composite_frame` 5.1,
`draw_hud` 2.3, the logic about 13. A key reaches the screen in 77-112 ms
on average in local play (worst 144-311): waiting for the next read (0-60
ms), the players' step every second frame (0 or 60; gone in 0.4.0, #65: a
player steps on the first frame its key is down, and dm2's mean went from
80 to 48 ms, see `net-timing.md`), and 16-30 ms from the read to the
screen; a network match adds 60 ms per frame of input delay.
`tools/lockstep_zx.py`'s "flush and colours" figure is only the part from
the flush to the sync, not the frame's work.

The 48K's tones (issue #63): network matches already played only a frame's
first tone, at a third of its length; local play now does the same (the
menus keep whole tones). zxemu, local play (`NOHASH=1`), late frames per
minute before / after / with no tones at all (`QUIET=1`): dm4 153 / 64 / 41,
coop4 254 / 139 / 97, so about three quarters of the tones' cost is gone.
`zx_keylag.py` on dm2: mean 98 ms before, 85 after, 80 silent; read to
written, median 61 / 28 / 24 ms.

zsdcc (0.4.0, `zx_frametime.py` in zxemu with the tones of #63, work
median / 90th / 99th percentile in ms, late frames): the program ends at
E0EDh instead of FE16h on the 48K (7603 bytes under FEA0h instead of 138)
and at E18Ah instead of FE8Ch on the 128K (7446 instead of 20). The flush
is the same assembly; the C is faster, most in the busy frames:

| | sccz80 | zsdcc |
|---|---|---|
| 48K dm4, local | 36.1 / 56.1 / 81.9, 7.4 % late | 31.7 / 48.0 / 66.0, 3.4 % |
| 48K dm4, hashed (as a network match) | 38.5 / 58.3 / 85.1, 9.3 % | 34.5 / 50.4 / 69.1, 4.6 % |
| 48K coop4, local | 39.6 / 64.2 / 81.1, 14.9 % | 34.7 / 55.5 / 69.5, 5.6 % |
| 48K coop4, hashed | 42.8 / 68.0 / 86.5, 20.3 % | 37.6 / 58.6 / 72.7, 10.3 % |
| 128K dm4, local | 35.2 / 48.8 / 77.6, 5.2 % | 31.3 / 42.2 / 62.7, 2.8 % |
| 128K dm4, hashed | 38.0 / 51.3 / 81.2, 8.0 % | 34.1 / 45.4 / 65.2, 3.0 % |
| 128K coop4, local | 39.4 / 59.1 / 76.4, 10.1 % | 34.4 / 48.9 / 66.7, 2.4 % |
| 128K coop4, hashed | 42.3 / 62.5 / 79.5, 14.3 % | 37.1 / 53.2 / 69.6, 4.4 % |

Before #63's shorter tones, without `--opt-code-size`, the 48K kept 568
bytes less and its frames were about 1 ms faster; with
`-DZ80_CFLAGS=--max-allocs-per-node200000` it kept about 1 KB more at the
same speed, for ten times the compile time.

A cheaper frame (issue #64): the flush compared all 960 cells every frame,
`composite_frame` copied the whole playfield and `draw_hud` redrew the
status line. Now whatever draws marks its groups of four cells in
`dirty[]` (`core/game.h`): `composite_frame` copies only the marked groups
from the map (draw_buf keeps the previous picture: the flush clears only
the status row in a game), the flush compares only marked groups, and the
status line is drawn only when a value on it changed. zxemu, work median /
90th / 99th percentile in ms, late frames (the pictures and the hashes are
those of before, frame by frame):

| | before | after |
|---|---|---|
| 48K dm4, local | 31.7 / 48.0 / 66.0, 3.4 % | 21.0 / 38.2 / 58.9, 1.0 % |
| 48K dm4, hashed | 34.5 / 50.4 / 69.1, 4.6 % | 24.0 / 41.2 / 61.9, 2.8 % |
| 48K coop4, local | 34.7 / 55.5 / 69.5, 5.6 % | 24.3 / 46.9 / 62.0, 2.6 % |
| 48K coop4, hashed | 37.6 / 58.6 / 72.7, 10.3 % | 27.6 / 50.6 / 66.3, 4.0 % |
| 128K dm4, local | 31.3 / 42.2 / 62.7, 2.8 % | 20.4 / 33.0 / 55.2, 0.4 % |
| 128K dm4, hashed | 34.1 / 45.4 / 65.2, 3.0 % | 23.3 / 36.0 / 57.7, 1.0 % |
| 128K coop4, local | 34.4 / 48.9 / 66.7, 2.4 % | 23.9 / 42.0 / 59.4, 1.2 % |
| 128K coop4, hashed | 37.1 / 53.2 / 69.6, 4.4 % | 26.9 / 44.9 / 62.2, 2.2 % |

Per frame (128K dm4, means): the flush 16.5 ms to 8.6, `sim_frame_begin`
(the timers, the status line, the composite) 7.3 to 3.3, the logic 7.3 to
8.2 (the marks). The program grew by about 1070 bytes (48K: 6532 left).
The explosion frames are the late ones still: their cost is the groups
redrawn, which no bookkeeping saves. zsdcc miscompiled `if (c != fire_code)
*m = fire_code;` in `blast_cell_far` (core/bomb.c): it reloaded HL with
`&fire_code` and stored there, not in the map; keep such a write
unconditional, or check the listing.

## 6. Risks

| Risk | Severity | Mitigation |
|---|---|---|
| 48K memory overrun | Medium | Budget above has 1.5 KB spare; smaller back end, shorter title, 128K-only features kept out |
| Busy frames exceed 60 ms | Medium | Assembly for drawing and compare; lockstep tolerates slowdowns |
| Colour spill looks poor | Low to medium | Decide the attribute rule on mock-ups before writing the routine |
| Spectranet paging and interrupts interfere | Medium | No socket calls from the interrupt; frame counter only |
| Socket receive polling is slower than expected | Medium | Measure in step 4 before building on it |
| No Spectranext unit for validation | Medium | FuseX emulates it; find a tester in that community |
| Rights (derivative of Hudson Soft's Bomber Man) | Unchanged | Same position as the MZ version; more visibility on a bigger platform |
