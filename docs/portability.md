# Portability: one C game, many machines

BomberNet runs on five processors in thirteen builds: the Z80 (Sharp MZ-800,
ZX Spectrum 48K, the 128K build for the eLeMeNt ZX and the Next, Amstrad
CPC, MSX), the 6502 (Atari XL/XE, Commodore 64, BBC Master, Apple II), the 68000 (Amiga, Atari ST), the
8086 (IBM PC, DOS) and WebAssembly (the browser). These rules keep the game itself in one C source
for all of them, and keep each machine's speed-ups from turning into copies
of the game.

## The rules

1. **The core is portable C.** `c/core` (the game) and `c/common` (the
   network devices, the WebSocket client) are a conservative C99 subset that
   every compiler of the builds handles: zsdcc (z88dk; sccz80 stays selectable
   with `-DZ80_COMPILER=sccz80`), llvm-mos (the 6502), OpenWatcom (the
   PC), m68k gcc (bebbo's for the Amiga, MiNT's for the ST) and Emscripten's
   clang (the browser): fixed-width types from `<stdint.h>`, no assembly, no
   compiler-specific keywords but through macros (`ASM_ARGS`, `NOINLINE`).
   Integer width does not matter: the PC simulator (32-bit `int`) and the Z80
   builds (16-bit `int`) replay the same recordings with the same hashes.
2. **Machine code lives in two places only.**
   - `c/platform/<machine>/`: what is the machine's own (screen, keys,
     sound, timing, the network hardware behind `tcp.h`).
   - `c/cpu/<processor>/`: faster versions of shared C for one processor
     (`c/cpu/z80/loops.c`, `c/cpu/6502/loops.s`).
     Each one keeps its C version in the shared code as the reference, and a
     machine uses it only when its `plat_config.h` asks for it
     (`PLAT_ASM_COMPOSITE`, `PLAT_ASM_HASH`, `PLAT_ASM_TEXT`,
     `PLAT_ASM_HOLD`, `PLAT_ASM_MARK`, `PLAT_ASM_PREDICT`: the table below).
     Their declarations, with the compiler's calling
     conventions, go in `c/cpu/<processor>/cpu.h`, not in the shared headers;
     a shared prototype only carries `ASM_ARGS`, empty unless `cpu.h`
     defines it (zsdcc: `__smallc`, the arguments as the assembly reads them).
3. **Only plain loops become assembly, never game rules.** Copying the
   playfield, hashing bytes, printing digits, marking the changed cells:
   these do not change when the game changes. Bombs,
   players and enemies stay in C, as their rules (the original detects
   collisions while drawing) would otherwise exist twice per processor.
4. **Optimise in C first.** A change in C helps every machine, the slow
   6502 ones most (a C64 runs at 1 MHz). Measure (`tools/lockstep_zx.py`
   with `PROF=`, `tools/sim6502.py tests/recordings/dm4.bnr --profile`), change the C, measure again;
   assembly only for what is still too slow and allowed by rule 3.
5. **Byte order and layout are never left to chance.** What machines
   compare (the state hash) or exchange (recordings, network messages) is
   defined byte by byte: messages are JSON text or binary lines of a fixed
   layout (`docs/net-protocol.md`), recordings are little-endian by
   construction, and the hash takes the records in a canonical order with
   16-bit values low byte first. On little-endian machines without padding
   (the Z80, the 6502, the PC) the records are hashed as they lie in memory,
   which compile-time size checks in `core/game.c` guarantee; a machine
   that stores them otherwise (the 68000: big-endian, structures padded to
   even sizes) sets `PLAT_HASH_PORTABLE`.
6. **Test it on a big-endian CPU.** `tools/test_portable.sh` builds the PC
   simulator natively and for 32-bit PowerPC (big-endian, as a stand-in for
   the 68000) and replays `tests/recordings` on both. Without
   `PLAT_HASH_PORTABLE` the PowerPC build fails at the first hash after a
   score changes (`coop2-score.bnr`): the check notices.

## What a new machine needs

**The reference port is the browser's**, `c/platform/web/` (`plat_web.c`,
`ws_web.c`, `docs/port-web.md`): plain C, every function of the contract in
one file of about 320 lines, a pixel screen drawn from the shared 8 x 8 glyph
tables (`c/platform/amiga/tables.c`, as the Amiga, the ST and the PC do), the
run-ahead, and the software network device. A new bitmap machine starts from
it; a character-mode machine looks at the C64's (`c/platform/c64/`) as well.

### The functions and tables a port implements

Declared in `c/core/platform.h` (and `c/core/netdev.h`, `c/common/tcp.h`,
`c/common/ws.h` for the network). The host harnesses' null versions
(`c/platform/host/fresh_test.c`) are the shortest list of them.

| name | what it does | notes |
|---|---|---|
| `plat_init()` | once at the start: timers, screen, keys | the browser sets `net_runahead_cap` here (`?runahead=0`) |
| `plat_frame_sync()` | waits until `FRAME_MS` (60 ms) passed since the last call | must call `input_hold()` while it waits, and at least once after a late frame (below); a run-ahead port sets `plat_frame_idle` |
| `plat_delay()` | a short wait (about a TV frame, 20 ms) | the lobby's and the network's polling loops |
| `plat_keys_a()`, `plat_keys_b()` | key sets A and B as `KEY_*` masks, several keys at once | A fires with its alternative key when `kbd_alt_fire` is set |
| `plat_joy(n)` | stick 0 or 1 as a `KEY_*` mask, of the kind `joy_type` | |
| `plat_key_char()` | text entry: `'A'`..`'Z'`, 8 delete, `0x1b` cancel, 0 none | the room code |
| `plat_break()` | the cancel key is down: a quick test, every game frame | leaves a match (BREAK) |
| `plat_input_allowed(input)` | the source (`INPUT_KBD_A` .. `INPUT_JOY2`) is usable with the current `joy_type` | |
| `plat_input_name(input)` | the source's name for the menu, 16 characters | |
| `plat_joy_names[PLAT_JOY_TYPES]` | table: the JOYSTICK row's names, `JOY_NONE` first | |
| `plat_kbd_a_alt_name` | the name of key set A with its alternative fire key | |
| `plat_tone(ratio, len)` | a short tone; `ratio` as the MZ monitor's divider, `len` in its units | `ASM_ARGS`; `TONE()` in the core skips it in a frame simulated again |
| `flush_screen()` | `draw_buf` to the screen, and clears it (below) | may come twice in a network frame (`flush_again`, core/netplay.c `own_first`; with `PLAT_FULL_FRAME` that flush must leave the status line on the screen as it is: its row in `draw_buf` is cleared; only the cells our figures left and stand on can differ): nothing in it may count frames |
| `plat_player_colour(x, y, p)` | after the flush: the cell in player `p`'s colour, or `PLAYER_FLASH` | |
| `plat_hud_colour(x, n, p, blank)` | after the flush: status-line cells in the player's colour | `ASM_ARGS` |
| `plat_hud_own(x, n, p)` | after the flush, a network match: the bar of a player on this machine | `ASM_ARGS` |
| `uint8_t plat_frame_idle` | `PLAT_RUNAHEAD` only: the ms the frame sync waited, 0 when late | missing: a link error; never set: the lead stays 0 |
| `main` | the core's `main()` (`c/core/bomber.c`) is the program; a port that needs its own (the Amiga, the ST, the browser) compiles it with `-Dmain=bomber_main` and calls it | |

The network, one of four:

| device | the port implements | used by |
|---|---|---|
| `c/common/netdev_soft.c` + `ws.c` | `c/common/tcp.h`: `tcp_present`, `tcp_open`, `tcp_send`, `tcp_recv` (non-blocking, -1 closed), `tcp_close` | the Spectrums, the CPC, the MSX, the Atari, the C64, the Apple II, the PC, the Amiga, the ST, the BBC Master |
| `c/common/netdev_soft.c` + its own `ws.h` | `ws_open`, `ws_send`, `ws_send_bin`, `ws_poll` (with `ws_bin`, `ws_len`), `ws_close`, `ws_open_now`, `ws_lost`, and `tcp_present` | the browser (`ws_web.c`, the page's WebSocket) |
| `c/common/netdev_card.c` | `c/common/uc.h`: the card's port transport | the MZ-800 (MZPico, Unicard) |
| `c/common/netdev_none.c` | nothing: no network | the replay builds (`--test`) |

`netdev_soft.c` asks the relay for binary input lines (`&bin=1`,
`docs/net-protocol.md`) and reads no JSON input lines (#130).

### plat_config.h: what the core reads

Every macro the shared code (`c/core`, `c/common`, `c/cpu`) reads from a
port's `plat_config.h`. Ports: mz, zx (48K; zx128 = the same folder with
`ZX128`), cpc, msx, atari, c64, apple2, amiga, st (`c/platform/atarist`), pc, web, bbc, picopad; host
and sim6502 are the test programs'.

| macro | default | effect | set by |
|---|---|---|---|
| `PLAT_ROWS` | (required) | the machine's text rows: 25, or 24 (the status line shown over the bottom wall by the flush, `draw_buf` untouched; the title moves up a row) | all; 24: zx, msx, apple2 |
| `PLAT_JOY_TYPES` | (required) | `joy_type`'s kinds, `JOY_NONE` included; the `JOY_*` names are the port's own | all |
| `PLAT_CLOCK16`, `PLAT_CLOCK16_10S` | none | a 16-bit clock that does not wrap in 10 s and its ticks in 10 s: the match's CONNECTION LOST after 10 s without a frame (`core/netplay.c`) | zx, msx, amiga, st, pc, web, picopad |
| `PLAT_CLOCK`, `PLAT_CLOCK_QUARTER` | none | an 8-bit clock and its ticks in a quarter second, the same limit counted in quarters; the network's checks (every 16th poll of a wait) must come less than 256 - `PLAT_CLOCK_QUARTER` ticks apart, or the difference wraps | mz, cpc, atari, c64, bbc, apple2 |
| `PLAT_NO_CLOCK` | none | neither clock, deliberately: no CONNECTION LOST (a port with none of the three stops the build: `#error`) | host, sim6502 |
| `PLAT_HASH_PORTABLE` | none | the state hash field by field, not as the records lie in memory (rule 5): big-endian or padded | amiga, st, pc, web, picopad |
| `PLAT_RUNAHEAD` | none | the run-ahead (`docs/rollback-plan.md`): the snapshot, the guessed frames; needs `plat_frame_idle` | amiga, st, pc, web, zx128, picopad |
| `PLAT_SNAP_BANK` | none | the run-ahead's snapshot in a RAM bank (`snap_bank_save`/`_restore`, `c/platform/zx/snap_bank.c`) | zx128 |
| `PLAT_FULL_FRAME` | none | no dirty marks: `composite_frame` copies the whole field and the flush compares all of it (short of memory, not of time) | atari |
| `PLAT_PLAYER_SPRITES` | none | the figures are sprites: `plat_player_colour` colours one, wherever it is; the platform puts a sprite where its figure is shown (`pred_at` when `pred_moved` has its bit: the own-player prediction, else the player's place) | atari |
| `PLAT_ONE_INPUT` | none | the machine may have one usable input only (`plat_input_allowed`): with one, offline (NETWORK OFF) MODE stays COOP, as a deathmatch needs two players (`core/bomber.c`, `menu_validate`; the menu only) | picopad |
| `PLAT_NET_NO_ADAPT` | none | as the host, keeps the lobby's input delay (still reports and follows as a joiner): code saved | zx (48K and 128K) |
| `PLAT_TONE_BUSY` | `0` | a tone now would cut one still sounding or not be heard: the prediction's step sound waits (`core/player.c`) | amiga, st, pc, apple2, host, picopad |
| `PLAT_TONE_BUSY_VAR`, `PLAT_TONE_BUSY_AT` | none | the same as a variable and its assembly name, for `PLAT_ASM_PREDICT` (`c/cpu/z80/loops.c`) | mz, zx 48K |
| `PLAT_TONES_DUE()` | empty | ends a tone whose time is up; called in the network's waits too, where tones end only in the frame's waits | mz, zx128, cpc, msx, atari, host; picopad (its desktop build's test hooks served there) |
| `PLAT_ASM_COMPOSITE` | none | `composite_map`, `composite_frame` in assembly | mz, zx, cpc, msx, atari, c64, bbc, apple2 |
| `PLAT_ASM_HASH` | none | `hash_run` in assembly (`c/cpu/6502/loops.s` too: with `CPU_POLL` it calls `cpu_poll` every 32 bytes) | mz, zx, cpc, msx, apple2 |
| `PLAT_ASM_TEXT` | none | `print_string`, `hud_text`, `title_text*` in `c/cpu/z80/loops.c` | mz, zx, cpc, msx |
| `PLAT_ASM_HOLD` | none | `input_hold` in `c/cpu/z80/loops.c` | mz, zx, cpc, msx |
| `PLAT_HOLD_BREAK` | none | ... which drops the SPACE of BREAK (CAPS SHIFT + SPACE) | zx |
| `PLAT_OWN_HOLD` | none | the port's own `input_hold` (the sticks only, the keys only) | atari, pc |
| `PLAT_ASM_MARK` | none | `mark_tile`, `mark_blast`, `mark_rows` in assembly | mz, zx, cpc, msx, c64, bbc, apple2 |
| `PLAT_ASM_PREDICT` | none | `predict_players` in `c/cpu/z80/loops.c` | mz, zx, cpc, msx |
| `NET_PLATFORM` | none | the relay's statistics: `&pf=<id>`, at most 16 characters (the request path's room: a longer one stops the build) | all but mz (its card says it) and zx128 |
| `NET_PLATFORM_AT` | none | the address where a driver wrote `&pf=<id>` | zx128 (bank 6) |
| `NET_RELAY_HOST`, `NET_RELAY_PORT` | `api.mzpico.com`, 80 | the relay a build connects to (`-D` at build time, both together: the defaults come as a pair; `tools/set_relay.py` rewrites a release file) | none (a build option) |
| `ASM_ARGS` | empty | the calling convention of a function with an assembly version: `c/cpu/z80/cpu.h` (included by the Z80 ports' `plat_config.h`) makes it zsdcc's `__smallc` | mz, zx, cpc, msx |
| `NOINLINE` | `noinline` on gcc and clang, else empty | a helper kept out of line (llvm-mos's LTO would copy it into every caller) | none |
| `PLAT_NO_PREDICT` | none | builds without the own-player prediction (`OWN_PREDICT`); a test of `tools/test_portable.sh` only, no port | none |
| `PLAT_SHOW_NOW()` | nothing | the own figure's step before the network wait to the screen at once, where only `plat_frame_sync` shows the picture | web, picopad |
| `PLAT_NO_LOCAL_BAR` | none | builds without the lobby's highlight moved on the machine before the relay's lines (core/bomber.c `lb_press`; HELLO then says lobby version 1), for a port without room for it | apple2 |
| `PLAT_NO_OWN_FIRST` | none | builds without the own figure's step before the network wait (`OWN_FIRST`, docs/net-timing.md), for a port without room for it | apple2 |

A port's own macros (`JOY_*`, `ZX128_TURBO_AT`, ...) are its business. Test
switches the core also reads: `HOST` (the host programs), `DIRTY_CHECK`
(the host checks the marks), `OWN_TEST` (players taken as the machine's own,
`docs/development.md`).

### The rules found by breaking them

- **The clock.** Without `PLAT_CLOCK16` or `PLAT_CLOCK` a match never notices
  a link that died without a word (the 10 s CONNECTION LOST); the build stops
  unless `PLAT_NO_CLOCK` says so. The clock must tick in the network's waits
  (an interrupt, or a hardware counter), not only in `plat_frame_sync`.
- **The flush's clearing.** In a title frame (`title_mode` 1) the flush
  clears all of `draw_buf`; in a game frame only row 24, the status line,
  never rows 0-23: they are the picture the next `composite_frame` brings up
  to date group by group (`core/platform.h`). It may compare only the groups
  marked in `dirty[]` (`.map | .scr`, clearing `.scr`) or everything.
- **`shadow_vram` is the core's, and the flush keeps it.** It holds what the
  screen shows, cell by cell: the flush compares `draw_buf` with it and writes
  the new code into it. The core writes into it too: `clear_buffers` fills it
  with `0xff` (repaint everything), the own figures' blink forgets cells
  (`core/player.c`) so that the next flush redraws them in their colours. A
  flush with a copy of its own misses both.
- **`input_hold()` in the frame's wait.** `plat_frame_sync` calls it while it
  waits, and at least once after a late frame, or a short press between two
  reads is lost; a slow title flush calls it too, every few rows (the
  Spectrum's and the CPC's: the lobby's loop after a match takes 150 ms and
  more there). The browser, whose wait is the page's, keeps its key events
  instead.
- **A slow run-ahead machine lowers `net_runahead_cap` itself.** The lead
  follows `plat_frame_idle`, but a machine that is sometimes too slow says
  so: the 128K sets the cap to 0 unless bank 6 found a turbo CPU
  (`tcp_bank6.c`), the PC has `NOROLLBACK`, the browser `?runahead=0`.
- **`ASM_ARGS` on the prototype and every definition** of a function whose
  arguments assembly reads, and of a C function assembly calls with
  arguments: zsdcc drops `__smallc` silently when only the prototype has it.
  `tools/lint_core.py` checks it, in `c/core`, `c/common`, `c/cpu/z80` and the
  Z80 platforms only: a new Z80 port adds its folder to the lint.
- **`PLAT_HASH_PORTABLE`** on any machine that is big-endian or pads the
  records; the size checks in `core/game.c` stop a padded build, but only
  `tools/test_portable.sh` (PowerPC) shows a byte-order mistake.
- **The pace.** A frame is 60 ms on every machine (three PAL TV frames); in a
  network match all machines keep that pace, so a new machine must do a busy
  4-player frame in under 60 ms. The Spectrum (3.5 MHz Z80) needs about 50 ms;
  a 1-2 MHz 6502 needs a good compiler and rule 4.

### A porting checklist

1. `c/platform/<name>/plat_config.h`: `PLAT_ROWS`, `PLAT_JOY_TYPES`, a clock
   (`PLAT_CLOCK16` + `PLAT_CLOCK16_10S`, or `PLAT_CLOCK` +
   `PLAT_CLOCK_QUARTER`), `NET_PLATFORM` (16 characters at most, and a name for it in the relays'
   statistics), `PLAT_HASH_PORTABLE` unless little-endian without padding.
2. The functions and tables above, from the browser's `plat_web.c`; the cell
   tables from logical codes to the machine's characters or pixels (generated:
   `tools/make_zx_tables.py`, `tools/make_cpc_tables.py`; or the shared 8 x 8
   glyphs of `c/platform/amiga/tables.c`).
3. The network: a `tcp.h` for its hardware (connect, send, receive, close)
   with `netdev_soft.c` and `ws.c`, or `netdev_none.c` first.
4. A build script (`tools/build_<name>.py`; the Z80 machines are sections of
   `c/CMakeLists.txt`), and a `--test` build that replays a recording
   (`netdev_none.c`, the recording compiled in, the hash checked every frame).
5. Every recording of `tests/recordings` replays with 0 mismatches; then a
   match against another machine through `relay/relay.py`
   (`tools/crossplay.py`, `tools/lobby_test.py` for the lobby's rules).
6. The run-ahead (`PLAT_RUNAHEAD`, `plat_frame_idle`) only on a machine with
   time to spare: a frame simulated several times over.
7. CI: its jobs and rules in `tools/ci/affected.py` (`tools/ci/test_affected.py`),
   its size check in `tools/check_sizes.py` where memory is short, a
   `docs/port-<name>.md`.
