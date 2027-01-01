# BomberNet for developers

How BomberNet is built, how the code is organised, how the network works and
how it is tested. The player's view is in the [README](../README.md).

The continuous integration (GitHub Actions) builds every machine on each pull
request (`.github/workflows/build.yml`), runs the deterministic tests
(`test.yml`) and the real emulators (`emulators.yml`, also nightly), and a
tag `v*` of a commit on main drafts a release with every machine's files
(`release.yml`), once all three have passed for it (a tag's also runs the
nightly's tests) and each file has been checked (`tools/ci/check_release.py`: the tapes' block
checksums, the ADF through amitools' `xdftool`, the D64 through VICE's
`c1541`, the ST and PC floppies through `fsck.fat` and mtools, the CPC disk's
CP/M directory, the BBC's DFS catalogue, the Apple II's boot block, the
Picopad's zip and UF2, and the relay each names; a pre-release's files patched back
to the public relay must be the builds, byte for byte).
A tag with a suffix, `v0.4.0-rc1` or `v0.4.0-rc2`, drafts a **pre-release**
for testers instead: every file's relay set to `staging.mzpico.com:80` by
`tools/set_relay.py` (the MZ-800 takes its card's, the browser its site's),
notes that say it is a test build, and the last release kept "Latest". The
tag always equals `GAME_VERSION`, which the title shows in at most 9
characters (`0.4.0-RC1` then, without the V): `release.yml` and a check in
`c/core/version.h` refuse a longer one.
Pinned tool versions: `tools/ci/toolchains.env`.

The drafted notes hold only the files and the merged pull requests. A
release's "What's new" is written by hand and pasted above them before the
draft is published (0.4.0's: `whats-new-0.4.0.md`).

**A release whose `BUILD_ID` changed** (`c/core/game.h`) needs on mzpico.com,
in mz-catalog, besides the new files: `titles/bombernet/meta.yaml`'s
`rooms.build` and `RELAY_PERMANENT_BUILD` in `wrangler.jsonc` and
`wrangler.staging.jsonc` set to the new `BUILD_ID` (in decimal), with the new
browser build in `site/public/bombernet/`; `npm run validate` fails while they
differ. A relay of your own (`relay.py`) takes `RELAY_PERMANENT_BUILD` from
its environment; its default is the current `BUILD_ID`, bumped in the same
release.

A pull request runs only the jobs of the platforms it touches: a change in
`c/platform/zx/` builds and tests the Spectrum, and plays the matches it
takes part in; a docs-only change runs nothing. Shared files run what uses
them: the relay (`relay/`) the jobs that start one (no builds, no replays
alone), a recording the replays, a workflow file its own jobs, a script in
`tools/ci/` the jobs that run it, a file in `c/common/` the platforms that
compile it; `c/core/`, the CI's rules and pins, and any path no rule knows
run everything. A change to `release.yml`, `tools/set_relay.py` or
`tools/ci/check_release.py` also runs the release's dry run (every build and
test, the emulators' too).
The rules are in `tools/ci/affected.py` (their cases in
`tools/ci/test_affected.py`), and
`tools/ci/affected.py --explain < files` shows each file's rule and what a
change would run.
The label `full-ci` runs everything on a pull request, from its next run
(re-run the workflow, or push); pushes to main, the nightly run and the
release always do. A renamed file counts by both its names. Each workflow ends with one gate
(`build result`, `test result`, `emulators result`): every job passed or
was skipped. These three are the required checks.

## Building

Z80 builds use z88dk (`z88dk.zcc`, e.g. the snap package; CI runs the pinned
Docker image through `tools/ci/z88dk`) and CMake; `-DPLATFORM` selects the
machine (default `mz`). The C compiler is zsdcc (`-DZ80_COMPILER=sdcc`, the
default since 0.4.0: about 6 KB less code than sccz80 and faster C);
`-DZ80_COMPILER=sccz80` builds as before (the Spectrums no longer fit with it
since 0.4.0's cheaper frame, #64: they had 138 and 20 bytes left). A function whose arguments are read
in assembly is declared `ASM_ARGS` (`c/cpu/z80/cpu.h`; the bank 6 entries of
the 128K `TCP_ARGS`) on the prototype AND every definition: the arguments as
sccz80 pushes them, which zsdcc does for `__smallc` (it drops `__smallc`
without a warning when only the prototype has it; `tools/lint_core.py`
checks); assembly that uses IX
saves it (zsdcc's frame pointer), and zsdcc leaves IY alone.

```
mkdir -p build/c  && cd build/c  && cmake ../../c && make                  # -> build/c/bomber.mzf
mkdir -p build/zx && cd build/zx && cmake -DPLATFORM=zx ../../c && make    # -> build/zx/bomber.tap
mkdir -p build/zx128 && cd build/zx128 && cmake -DPLATFORM=zx128 ../../c && make   # -> 128K, eLeMeNt ZX, Next: bomber.tap
mkdir -p build/cpc && cd build/cpc && cmake -DPLATFORM=cpc ../../c && make  # -> build/cpc/bomber.cpc, bomber.dsk
tools/build_host.sh && c/build/sim 30000 2                                 # the game on a PC (key bot)
tools/build_atari.py --net                                                 # -> build/atari/bomber.xex (llvm-mos)
tools/build_c64.py                                                         # -> build/c64/bomber.prg, bomber.d64 (llvm-mos)
tools/build_amiga.py --adf                                                 # -> build/amiga/bomber, bombernet.adf (bebbo's gcc in Docker)
tools/build_st.py --st                                                     # -> build/st/BOMBER.PRG, bombernet.st (m68k-atari-mint-gcc)
tools/build_pc.py --img                                                    # -> build/pc/BOMBER.EXE, bombernet.img (OpenWatcom v2)
tools/build_web.py                                                         # -> build/web/bombernet.html, .js, .wasm (Emscripten)
mkdir -p build/msx && cd build/msx && cmake -DPLATFORM=msx ../../c && make  # -> build/msx/bomber.com
tools/build_apple2.py --net                                                # -> build/apple2/bomber_net.po (llvm-mos)
tools/build_bbc.py                                                         # -> build/bbc/bomber.ssd (llvm-mos)
tools/build_picopad.py                                                     # -> build/picopad/bombernet-picopad, the desktop build (SDL2)
tools/build_picopad.py --device                                            # -> build/picopad-dev/GAME/BOMBER.UF2 (Pico SDK, Arm GNU toolchain)
```

The MZ build uses the environment of the MZPico-800-Manager (`+mz` target,
`REGISTER_SP=0xd000`, output renamed to `.mzf`); the Spectrum build loads at
24000 and keeps its hot code above the contended RAM.

## Code structure

```
c/core/       the game, identical everywhere: no hardware addresses, no assembly
c/common/     shared building blocks: the network devices, the WebSocket client
c/cpu/        faster versions of shared C for one processor: z80, 6502
c/platform/   one directory per machine: mz, zx (48K and 128K), cpc, msx, atari, c64, apple2, bbc, amiga, atarist, pc,
              web, picopad;
              host (the PC simulator and the test programs), sim6502 (the 6502 measurement platform)
```

| path | content |
|---|---|
| `c/core/game.h` | constants, records (`player_t`, `enemy_t`, `bomb_t`, `ftimer_t`), globals, prototypes, `BUILD_ID` (bump on any change of the simulation or the protocol) |
| `c/core/version.h` | `GAME_VERSION`, alone: a version bump runs only the builds, their size checks and the host tests (`tools/ci/affected.py`) |
| `c/core/platform.h` | **what a port implements**: key sets, joysticks, text-entry key, frame sync, tone, screen flush, player colour, menu texts naming the machine's keys; optional assembly versions of core loops |
| `c/core/netdev.h` | **the network as ten calls**: status, create, join, leave, ready, send, poll, hash, message send and receive |
| `c/core/bomber.c` | title and menu, lobby, stage life cycle, status line, frame order as in the original main loop |
| `c/core/netplay.c` | the lockstep match over the network device |
| `c/core/input.c`, `video.c` | input read once per frame, with the presses held from the frame's wait (`input_hold`, called by each `plat_frame_sync`, by the network device's JSON lines and by the slow title flushes; the lobby reads them too); layers, 2x2 tiles, digits and text |
| `c/core/map.c`, `enemy.c`, `bomb.c`, `player.c` | stage layout, enemies, bombs and blast, players |
| `c/core/data.c/.h` | generated by `tools/extract_data.py` from `bomber.mzf`: logo (`tools/make_logo.py`), blast pattern, strings |
| `c/common/netdev_card.c`, `uc.h` | the network device as a Unicard-compatible card (MZPico with Wi-Fi, Unicard NET firmware): detection by the INFO feature bit, the ten calls as card commands |
| `c/common/netdev_soft.c`, `ws.c`, `tcp.h` | the network device in software, on the machine itself: room state, input window, messages, JSON lines and binary input lines over a small WebSocket client over any `tcp.h` |
| `c/common/netdev_none.c` | the network device of a build without network |
| `c/cpu/z80/`, `c/cpu/6502/` | faster Z80 and 6502 versions of shared C (playfield copy, dirty marks; on the Z80 also the hash loop, text and digits, the own-player prediction), used where `plat_config.h` asks; the C stays the reference (`portability.md`) |
| `c/platform/mz/` | Sharp MZ-700/800: keyboard matrix, joysticks, tones through the monitor, 8253 frame limiter, screen flush through the display-code tables; `uc_mz.c` is the card transport on ports 50h/51h |
| `c/platform/zx/` | ZX Spectrum 48K: keys and joysticks, frame sync on the ROM's frame counter, beeper, the 6 x 8 pixel screen routine in assembly; `tcp_spectranet.c` is `tcp.h` over the Spectranet socket calls |
| `c/platform/zx/bank6.c`, `tcp_bank6.c`, `tcp_esp01*.c`, `snap_bank.c` | the 128K build (`PLATFORM=zx128`, `port-zx128-esp01.md`): the network driver in RAM bank 6 (the ESP-01's, by Milan Stava, or the Spectranet's), the game's `tcp.h` pages it in; the run-ahead's snapshot in bank 4; the same build on a ZX Spectrum Next (`port-zx-next.md`) |
| `c/platform/cpc/` | Amstrad CPC (`port-amstrad-cpc.md`): Mode 1 in four inks, cells rendered in advance from the MZ characters (`tools/make_cpc_tables.py`), keyboard and joysticks through the PPI, AY tones |
| `c/platform/host/` | the PC: `sim.c` (the whole game with a key bot, recording, replay and a stub network card), `tcp_posix.c` and `softnet_test.c` (the software network device on a PC), `fresh_test.c` (a match as on a fresh machine after other matches: `tools/fresh_test.sh`) |
| `c/platform/*/tables.c/.h` | generated: logical cell codes to the machine's characters and colours (`tools/make_zx_tables.py` for the Spectrum) |
| `c/platform/msx/`, `atari/`, `c64/`, `apple2/`, `bbc/`, `amiga/`, `atarist/`, `pc/`, `web/`, `picopad/` | the other machines: `port-msx.md`, `port-atari-xl.md`, `port-c64.md`, `port-apple2.md`, `port-bbc.md`, `port-amiga.md`, `port-atari-st.md`, `port-pc.md`, `port-web.md`, `port-picopad.md` |
| `c/platform/*/plat_config.h` | the platform's constants: text rows, joystick kinds, its clock, which assembly versions exist (every macro: `portability.md`) |

**Adding a machine** means a new `c/platform/<name>/` with `platform.h`
implemented, a `plat_config.h`, character tables, and a network device: the
card protocol if the machine has such a card, otherwise `netdev_soft.c` with a
`tcp.h` for its network interface, or `netdev_none.c`. `portability.md` has
the whole contract (every function and macro, the rules found by breaking
them, a checklist); the browser's port is the reference. The core draws 40 x 25
logical cells (rows 0..23 the field, row 24 the status line); a machine with
24 text rows shows the status line on the bottom wall in its flush routine.
Every machine must simulate the same frames: a frame is 60 ms, and recordings
made on the PC replay on each build with identical state hashes.
`port-zx-spectrum.md` records how the Spectrum port was planned and
measured.

**The own figures** (network matches only, display only: nothing of it is
hashed, saved by the run-ahead or sent). At a round's or a stage's start
the figures of the players at this machine blink for 2.4 s: four frames
in `PLAYER_FLASH`'s colour (the bomb's; white for the player whose colour
that is), four in their own, where the figure is shown (the own-player
prediction's cells, `pred_at`). `players_colours` forgets those cells'
codes in `shadow_vram` after colouring them, so the next flush draws them
anew in their own colours (the Atari, whose sprites carry the colour, puts
the colour registers back after every flush). For the whole match each of
those players' entries in the status line is a bar in the player's colour
(`plat_hud_own`): the paper on the MZ-800 and the Spectrum; the glyphs in
inverse video in the player's colour on the C64, the CPC, the Amiga, the
ST, the PC and the browser (the C64's and the Amiga tables' glyph 80h above
each, `tools/make_c64_tables.py`, `tools/make_amiga_tables.py`; the CPC's
cell renderer inverts the glyph); the bar in the player's colour on the BBC
Master, the Apple II, the MSX and the Picopad too; ANTIC's inverse video on the Atari, whose
status line has one colour, the player's lives on the bar in its colour.

## Network

| Device | Machine | Transport to the relay |
|---|---|---|
| MZPico, NET extension | Sharp MZ-800 | WebSocket from the card's firmware (WiFi), production relay |
| Browser player | mzpico.com | the page's WebSocket, production relay |
| Spectranet / Spectranext | ZX Spectrum 48K, 128K | WebSocket from the Spectrum itself (`netdev_soft.c`) |
| ESP-01 (eLeMeNt ZX) | ZX Spectrum 128K | the same, over the ESP-01's AT commands |
| M4 board | Amstrad CPC | the same, over the M4's sockets |
| FujiNet | Atari XL/XE | the same, over FujiNet's N: device on SIO |
| WiC64, or an Ultimate's own network | Commodore 64 | the same, over the WiC64's TCP commands or the Ultimate Command Interface (Ultimate 64, Ultimate-II+; enabled in its menu) |
| any TCP/IP stack (Roadshow, AmiTCP, Miami, ...) | Amiga | the same, over `bsdsocket.library`; WinUAE and FS-UAE bring their own |
| WiFi modem on the serial port (ESP8266, Hayes commands) | Atari ST | the same, over `ATDT host:port` at 19200 bps |
| the same modem on the RS423 port | BBC Master 128 | the same, over `ATDT host:port` at 19200 bps |
| FujiNet | Apple II | the same, over FujiNet's N: device on SmartPort |
| TCP/IP UNAPI in ROM (the SM-X's Wi-Fi, an ESP8266 cartridge) | MSX | the same, over the UNAPI calls |
| its own Wi-Fi (Pico W) | Picopad | the same, over lwIP |
| Ethernet with a DOS packet driver, or a WiFi modem on COM1/COM2 | IBM PC (DOS) | the same, over our own small TCP/IP (DHCP, DNS) or `ATDT host:port` |
| Unicard, NET firmware | Sharp MZ-800 | JSON lines over TCP: a self-hosted `relay/relay.py` (LAN), not the production relay |

The production relay is `ws://api.mzpico.com/net` (Cloudflare, one Durable
Object per room). `relay/relay.py` is the reference relay for local tests and
self-hosting: WebSocket on 8765, JSON lines over TCP on 8766
(`RELAY_TCP_HOST=0.0.0.0` opens the TCP port to the LAN).

```
cd relay && uvicorn relay:app --host 0.0.0.0 --port 8765
```

### A relay of your own

Every machine can play through a `relay/relay.py` on a LAN (the Unicard
only there). Start it on a PC with both ports open to the LAN:

```
cd relay && RELAY_TCP_HOST=0.0.0.0 uvicorn relay:app --host 0.0.0.0 --port 8765
```

Then point each machine at that PC (192.168.1.10 here):

| Machine | Where the relay is set |
|---|---|
| IBM PC (DOS) | `BOMBER /RELAY=192.168.1.10` (the port 8765 unless given as `host:port`) |
| ZX Spectrum, CPC, MSX, Atari, C64, Apple II, Amiga, Atari ST, BBC Master, Picopad (and the PC's built-in one) | `tools/set_relay.py bomber.tap 192.168.1.10` rewrites the release file (`.tap`, `.dsk`, `.cpc`, the MSX's `.com`, `.xex`, `.prg`, `.d64`, the Apple II's `.po`, the Amiga's executable or `.adf`, the ST's `.PRG` or `.st`, the BBC's `.ssd`, the Picopad's `.uf2` or `.zip`, the PC's `.EXE` or `.img`; the port is 8765 unless given as `host:port`); without an address it shows the file's relay; `api.mzpico.com:80` sets production again |
| MZ-800 with an MZPico | `mzpico.ini`: `[cloud]` `net_relay = 192.168.1.10`, `net_port = 8765` |
| MZ-800 with a Unicard | `/unicard/network.cfg`: `NETRELAYADDR`, `NETRELAYPORT` (8766, the TCP port) |

The browser player stays on mzpico.com's relay. On a LAN the input delay
settles at one or two frames.

A match is lockstep: every frame each machine sends its keys for frame F + d
and waits for everybody's keys of frame F. d comes from the lobby's
round trips (`ceil(rtt / 2)` frames of 60 ms, 1 to 8; the relay measures them and sends d in SETUP); hashes of the game state
are compared every 16 frames. A machine lost in a match (a closed socket, a
forfeit, or the others stalled 6 s waiting for it) does not end it: the
relay fills its slot with the gone marker (0xFF bytes) from the frame after
its last input, and every machine takes that machine's players out in that
frame (`deal` in `core/netplay.c`, only in agreed frames on a run-ahead
machine): they die with no lives left and get no keys; a deathmatch with
one player left ends at the next round's start. Protocol: `net-protocol.md`. Timing
measurements and the reasoning behind the delay rule: `net-timing.md`.

## Testing and tools

| tool | what it checks |
|---|---|
| `c/build/sim` (`SIM_RECORD`, `SIM_REPLAY`) | records a bot session on the PC and replays it with a state hash per frame |
| `tools/replay.py`, `tools/replay_zx.py` | the same recording on the MZ build (mz800emu) and the Spectrum build: identical hashes |
| `tools/lockstep_test.py`, `tools/nettest.py` | two MZ-800s (mz800emu, MZPico card emulated) through the local relay |
| `tools/lockstep_zx.py` | two Spectrums (`tools/zxemu.py`, Spectranet emulated at its programming interface) through the local relay or production |
| `tools/replay_cpc.py`, `tools/lockstep_cpc.py` | the same recordings on the Amstrad CPC build; two CPCs with M4 boards (`tools/cpcemu.py`) through the local relay or production |
| `tools/crossplay.py` | two different machines in one match: MZ-800, Spectrum, CPC, the 128K with its ESP-01 (`esp`), C64, Amiga, Atari ST, PC (`PC_NET=pkt`: over Ethernet), the browser build (`web`), BBC Master, Apple II, Picopad, MSX |
| `tools/st_test.py`, `tools/st_play.py`, `tools/st_match.py`, `tools/st_modem.py`, `tools/st_netplay.py` | the Atari ST build in Hatari: a recording replayed, the inputs and the sound, two STs in a match; a WiFi modem emulated on Hatari's serial port; the networked game in a window to play by hand |
| `tools/pc_test.py`, `tools/pc_play.py`, `tools/pc_match.py` | the PC build in DOSBox-X: a recording replayed and timed, the inputs and the sound (speaker or FM), two PCs in a match (the modem, or `PC_NET=pkt` Ethernet) |
| `tools/replay_msx.py`, `tools/msx_match.py` | the MSX build in openMSX (`tools/openmsx.py`): a recording replayed, two MSXs with the SM-X Wi-Fi in a match |
| `tools/apple2_test.py`, `tools/apple2_profile.py` | the Apple II build in AppleWin (`tools/applewin.py`): a recording replayed and timed, where the time goes; its matches (`tools/crossplay.py`) run on a stand-in FujiNet (`tools/apple2/fakefn.py`) |
| `tools/bbc_test.py`, `tools/bbc_play.py`, `tools/bbc_match.py` | the BBC Master build in MAME: recordings replayed, the inputs played, two Masters with Wi-Fi modems in a match |
| `tools/picopad_test.py` | the Picopad's desktop build: every recording replayed (`--arm`: the device's compiler, in qemu-arm), the Wi-Fi file (`--unit`) |
| `tools/web_test.py`, `tools/web_match.py`, `tools/webpage.py` | the browser build: every recording replayed in Node.js, two browser tabs in a match (Chromium over its DevTools port), the tab driver |
| `tools/fusex_match.py` | two FuseX with the real Spectranet firmware (`tools/fusex.py` drives FuseX through its GDB server) |
| `tools/softnet_test.sh` | the software network device on a PC: two processes in one room |
| `tools/fresh_test.sh` | a match does not depend on what the machine played before (`c/platform/host/fresh_test.c`; in CI's host job): each match fresh, then after other matches (deaths, later stages, rounds, a machine gone), with the same hashes; `tools/host_sources.sh` is the core's file list it shares with `tools/build_host.sh` |
| `tools/modem_test.py` | the ST's and the PC's modem driver alone (`tests/modem_hangup.c`) in Hatari or DOSBox-X with `tools/st_modem.py`: a call is over before the next dial |
| `tools/lobby_test.py` | lasting rooms with networked machines on the PC (`c/platform/host/netsim.c`; `netsim_ra` runs ahead as the browser does) through a relay of its own: the lobby, and the gone marker (a machine killed, stopped or forfeiting; a co-op stage clear at different speeds, or with a delay switch in flight, marks nobody; a run-ahead and a lockstep survivor; CONNECTION LOST with player 1 gone), and the run-ahead's guess of a machine 90 ms further away (`guess_ra`: never off the agreed path) |
| `tools/set_relay.py` | not a test: points a release file (every machine's but the MZ-800's and the browser's) at another relay; `release.yml` sets a pre-release's to staging |
| `tools/ci/check_release.py` | the release's files (`release.yml`, with the public relay and with staging's): each container read by a tool of its own, not `set_relay.py` (`xdftool`, `c1541`, `fsck.fat` and mtools, a TAP, XEX and CP/M reader), the program in it the same as the plain file, the relay it names |
| `tools/amiga_test.py`, `tools/amiga_play.py`, `tools/amiga_match.py`, `tools/amiga_icon_test.py` | the Amiga build in FS-UAE: a recording replayed (from `DH0:` or the ADF), the inputs played, two Amigas in a match, the icons and a start from Workbench |
| `tools/test_portable.sh` | the PC simulator natively and on big-endian PowerPC (qemu), replaying `tests/recordings`: the core's byte-order check; and `SIM_OWN=mask` (`c/platform/host/sim.c`): a recording's players taken as this machine's, the blink and the status-line bars checked cell by cell |
| `tools/sim6502.py` | the core on a 6502 (llvm-mos and its simulator, `c/platform/sim6502`): a recording replayed with its hashes checked, frames timed in cycles |
| `tools/netbench.py` | network timing of a real-time match, local relay or production, including the play page (`tools/web_join.mjs`, `tools/netproxy.py`) |
| `tools/browser_match.mjs` | two browser tabs play a match on the site |
| `tools/emu.py` | drives a headless mz800emu over its MCP pipe: load, keys, frame benchmarks, screenshots |
| `tools/cpcemu.py`, `tools/cpcemu_selftest.py` | a scripted Amstrad CPC with an M4 board (sockets emulated at its port interface) for the CPC port, and its self-test |

```
SIM_MODE=1 SIM_PLAYERS=2 SIM_SEED=0x1234 SIM_RECORD=build/replay/dm.bnr c/build/sim 3000 7
SIM_REPLAY=build/replay/dm.bnr c/build/sim 3000 99     # PC replay, different bot seed
tools/replay.py build/replay/dm.bnr                    # the same recording on the MZ build
tools/replay_zx.py build/replay/dm.bnr                 # and on the Spectrum build
```

A change of the simulation (a new `BUILD_ID`) changes the hashes of
`tests/recordings`. They are made anew from their own keys, with the
hashes of the new build, then replayed on every platform. The lint job
fails a pull request that changes a recording but not `BUILD_ID`
(`tools/ci/build_id.py`); a deliberate recording-only change carries the
label `recordings-only` (then re-run the job) or a commit trailer
`Recordings-Only: <why>`:

```
tools/build_host.sh
mkdir -p build
for r in tests/recordings/*.bnr; do SIM_REPLAY=$r SIM_REHASH=build/$(basename $r) c/build/sim 1000000; done
cp build/*.bnr tests/recordings/                         # (check coop2-score.bnr still changes a score: test_portable.sh)
```

A test build with `-DOWN_TEST=mask` (`CFLAGS_ATARI`, `CFLAGS_C64`, `CFLAGS_PC`,
...) takes those players as the machine's own in every game, a replay's
too: its hashes must stay those of the recording, and its pictures show
the blink and the bars. `SHOTS=5,9` makes `tools/lockstep_zx.py`,
`tools/lockstep_cpc.py` and `tools/lockstep_test.py` save each machine's
screen at those frames of a match; `SHOTS=1`, `tools/c64_match.py` in the
blink and after it.

The emulator paths come from `$MZ800EMU` (default
`~/src/mz800emu/build/build-mz800emu/mz800emu`) and `$FUSEX`. The network tests
need the local relay (above); FuseX needs a virtual display (`Xvfb :97`).
Building FuseX and its quirks: `port-zx-spectrum.md`.

## The original

`bomber.asm` is the complete, commented disassembly of the 1983 tape
(`bomber.mzf`, not in the repository: Hudson Soft's game). `./build.sh`
reassembles it with `pasmo`, and with the tape in the repository root it
checks that the result is byte-identical. Memory map, rendering model, data structures, quirks, what the C port
changed on purpose and how fast it runs: `original.md`.

## Documents

| file | content |
|---|---|
| `original.md` | the 1983 original: memory map, rendering, data structures, quirks; the C port's deliberate changes and performance |
| `net-protocol.md` | the network device (card commands, ten calls) and the relay protocol |
| `rooms-design.md` | lasting rooms, the lobby, the lists and the permanent rooms: the design and its reasons |
| `net-timing.md` | network timing measurements, the delay rule, the own figure ahead of the delay |
| `rollback-plan.md` | the run-ahead of the fast machines |
| `testing-0.4.0.md`, `whats-new-0.4.0.md` | 0.4.0: the testers' notes, the release notes' text |
| `testing-0.4.1.md`, `whats-new-0.4.1.md` | 0.4.1: the testers' notes, the release notes' text |
| `port-zx-spectrum.md` | the ZX Spectrum port: feasibility, plan, measurements, FuseX |
| `port-amstrad-cpc.md` | the Amstrad CPC port with the M4 board: feasibility and plan |
| `port-atari-xl.md` | the Atari XL/XE port, the first 6502 one: plan and progress |
| `port-c64.md` | the Commodore 64 port (WiC64 or an Ultimate's network): plan, measurements, VICE as the test bench |
| `port-msx.md` | the MSX port (MSX-DOS, SCREEN 2, TCP/IP UNAPI): plan, measurements, openMSX as the test bench |
| `port-apple2.md` | the Apple II port (FujiNet over SmartPort): plan, measurements, AppleWin as the test bench |
| `port-bbc.md` | the BBC Master 128 port (Mode 2 in shadow RAM; a Wi-Fi modem on the RS423 port): plan, measurements, MAME as the test bench |
| `port-picopad.md` | the Picopad port (an RP2040 handheld, the Pico W's Wi-Fi): plan, decisions, a desktop build (SDL2) and qemu-arm as the test bench |
| `port-amiga.md` | the Amiga port (any 68000 Amiga, `bsdsocket.library`): plan, measurements, FS-UAE with a free AROS ROM as the test bench |
| `port-atari-st.md` | the Atari ST port (a WiFi modem on the serial port): plan, measurements, Hatari with EmuTOS as the test bench |
| `port-pc.md` | the IBM PC port (DOS; CGA, EGA, VGA; Ethernet or a WiFi modem; AdLib/Sound Blaster): plan, measurements, DOSBox-X as the test bench |
| `setup/` | the players' setup guides, one per platform, and network play (rooms, the delay, a relay of your own, the messages) |
| `port-web.md` | the game compiled to WebAssembly for the browser (no emulator): plan, results, the page on mzpico.com |
| `portability.md` | the rules that keep one C game for Z80, 6502 and 68000 machines |
| `port-zx128-esp01.md` | the 128K Spectrum with an ESP-01 (Milan Stava's port, brought in step by step): plan and progress |
| `port-zx-next.md` | the ZX Spectrum Next: the 128K build and its ESP driver on the Next's UART; plan and progress |
| `../PLAN.md` | the multiplayer plan the C port followed |
