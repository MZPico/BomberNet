# BomberNet on the ZX Spectrum Next: plan and progress

The Next runs the 128K build (`PLATFORM=zx128`, docs/port-zx128-esp01.md)
in its 128K mode: the same game, the same network driver in RAM bank 6. Its
ESP Wi-Fi module sits behind a UART whose ports, 133Bh and 143Bh, the
eLeMeNt ZX's copied, so Milan Stava's ESP-01 driver talks to it unchanged.
What differs is around the UART, and it is a few branches in that driver.

## Steps

1. **The driver on a Next**: tell the Next apart, select its ESP's UART at
   115200 Bd, its module reset and FIFO reset. Done, see below.
2. **The Next in the test emulator**: `tools/zxemu.py` with
   `esp01='next'`; the lockstep and cross-play tests with Next machines,
   in CI. Done, see below.
3. **A real emulator**: the tape loaded under NextZXOS and matches played
   on a whole emulated Next (ZEsarUX). Done, see below.
4. **Hardware test** on a Next, then the release (the 128K tape under a
   Next name as well, a catalog card, a setup guide).
5. **The run-ahead at turbo** (docs/rollback-plan.md, issue #50): the
   same 128K tape sets the Next to 28 MHz and the eLeMeNt to 20 MHz and
   shows its own player ahead of the agreed frame; at 3.5 MHz (a 128K
   with an MB03+, or a machine whose speed did not change) it plays
   lockstep as before. Done in the emulators, see below; untried on real
   hardware.

## Step 1: the driver

From the core's own documents (gitlab.com/SpectrumNext/
ZX_Spectrum_Next_FPGA, `cores/zxnext/ports.txt` and `nextreg.txt`):

- **Which machine.** `bank6.c` asks for the eLeMeNt or the MB03+ first, as
  before, then for a Next: nextreg 7Fh (a user register, through 243Bh and
  253Bh) written 5Ah and A5h must read back each. A 128K, +2 or +3 decodes
  neither port (A1 = 1, A0 = 1); on a Next the register's value is put
  back. A ZX Printer decodes both (A2 = 0) and its motor starts on 5Ah: on
  a machine that is not a Next the check ends by writing 04h, motor off. The
  machine ID (nextreg 00h) is not used: 0Ah on a Next, other values on the
  Next cores of other FPGA boards and in emulators.
- **The UART.** 153Bh bit 6 = 0 selects the ESP's UART (the other is the
  Pi's), with bit 4 the prescaler's top bits 16:14 = 0; 163Bh = 18h, 8 bits,
  no parity, one stop bit, no flow control; nextreg 83h bit 4 keeps the
  UART's ports decoded. 115200 Bd: the prescaler is the system clock / the
  baud rate, the clock from the video timing (nextreg 11h: 28.0 to 33.0 MHz
  for VGA 0 to 6, 27 MHz for HDMI), so 243 to 286, or 234; 143Bh takes its
  bits 6:0, then bits 13:7 with bit 7 set. The eLeMeNt's driver keeps the
  speed it finds; on the Next it is set, as the module's AT firmware starts
  at 115200 after a reset.
  HDMI is unverified: the 27 MHz is ports.txt's figure, but the core's
  VHDL clocks HDMI with VGA 0's 28 MHz (the system PLL has no state of its
  own for timing 7, and specnext.com's "HDMI for KS2 machines" says HDMI
  "is treated the same as VGA-0"). If so, 234 gives about 119,658 Bd, 3.9 %
  above 115200. Left as it is until a real HDMI Next is tried.
- **The status bits** of 133Bh mean what the driver reads them as: bit 0 a
  byte waiting, bit 1 the transmit buffer full (64 bytes), bit 2 the
  receive buffer overflowed (cleared by the read; the driver's error 5).
  The receive buffer holds 512 bytes, the eLeMeNt's 2048.
- **The module's reset.** Where the eLeMeNt switches the module's power
  (ZXi register 5), the Next holds nextreg 02h bit 7, which resets the ESP
  and the expansion bus, and the driver's `es_init` releases it.
- **The FIFO reset.** 163Bh bit 7 empties both FIFOs (the eLeMeNt's ZXi
  register 30h).

The game's program is the same (but for the name, below); bank 6 grows by
259 bytes (11231, about 4.6 KB free below its stack). The eLeMeNt's paths
are unchanged.

## Step 2: the test emulator

`tools/zxemu.py` class `NextEsp`, from the same documents: the nextregs
above (00h, 02h, 11h, 7Fh, 83h), the UART's four ports, the status bits,
a 512-byte receive buffer that counts what it loses, a 64-byte transmit
buffer. The module hears the Spectrum only with the ESP's UART selected,
its ports on, 8-bit frames and a prescaler within 2 % of 115200 Bd at the
video timing's clock (`NEXT_TIMING`, default 0); else what is sent is lost
and counted. The eLeMeNt's ZXi ports read FFh, as on a Next.

- `tools/lockstep_zx.py`: `A_NEXT=1`, `B_NEXT=1` make that machine a Next;
  a byte lost in an ESP's receive buffer now fails the test.
- `tools/crossplay.py`: the machine `next`.
- CI (test.yml): two Nexts with four players on the dm4 keys and the stack
  watermark, two Nexts on HDMI timing, a Next against a 48K Spectranet, an
  eLeMeNt against a Next.

Results, each with 0 mismatches, no abort and no byte lost in an ESP's
receive buffer; the local relay unless noted:

| Match | Frames | Notes |
|---|---|---|
| Next against Next, 4 players (2 + 2) on the dm4 keys | 240 | 139 bytes of stack left above the program |
| Next against Next, HDMI timing (27 MHz clock, prescaler 234) | 240 | |
| Next host, 48K Spectranet joiner, and the reverse | 240 each | |
| Next host, eLeMeNt joiner, and the reverse | 240 each | |
| Next against Next, BREAK after 60 | | both leave; the module back to commands, the Next hosts a new room |
| Next against CPC, both ways (`tools/crossplay.py`) | 160 each | playfields identical |
| Next against MZ-800, both ways | 160 each | playfields identical |
| Next host, 48K joiner, production relay | 200 | the module resolves and connects to api.mzpico.com itself |

The emulation is written from the documents, not from a real Next: the
loading, the module's real timing and replies, and the 512-byte receive
buffer at the relay's real pace are the hardware test's to check (step 4).

## Step 3: a whole emulated Next

ZEsarUX (built from source in `~/src/zesarux`, git 4d86ac8) emulates the
Next with its SD card and NextZXOS, and can bridge its UART to a host
character device; `tools/ci/zesarux-uartbridge.patch` adds the option
`--uartbridge <device>` (otherwise a menu setting). `tools/next_esp.py`
puts an ESP's AT firmware on a pseudo-terminal, connected to the local
relay. `tools/next_zesarux.py host|join` boots the Next from ZEsarUX's SD
image (NextZXOS 2.06H, 2020) with the tape added, through the video mode
test and the welcome into the Browser, opens the tape with the TAP
loader's "128K mode" as a player would, and plays against the 48K of
`tools/zxemu.py`: the Next hosts, or types the 48K's room code.

- The tape loads in 128K mode from the Browser; the title's NETWORK row
  reads OFF and can be changed (not dimmed as NONE): the game found the
  Next, set its UART and the module answered.
- Next hosting, 48K joining: 600 frames, no abort (the game compares the
  hashes every 16 frames; a difference would end it with DESYNC).
- 48K hosting, Next joining by its keyboard: 600 frames, no abort.
- The relay sees `pf=zx-spectrum-next`.

ZEsarUX's UART status has only bit 0 (a byte waiting), its transmit never
busy, and the nextreg 02h reset does not reach the module: those parts are
covered by `tools/zxemu.py` above, not here.

## The machine's name for the relay

The relay's statistics take `&pf=<id>` (docs/net-protocol.md). The 128K
tape is the same file on an eLeMeNt and a Next, so the name is chosen at
run time: bank 6's `bank6_present` writes `&pf=element-zx-128k` or
`&pf=zx-spectrum-next` into 5DAAh-5DBFh, above the staging buffer (which
is now 170 bytes, 5D00h-5DA9h), and the game copies it from there into the
room's URL (`NET_PLATFORM_AT` in plat_config.h). The game program grows by
1 byte (FE76h, 42 bytes under its limit); doing the same in the game
itself cost 57 to 60 bytes, more than it had.

## Step 5: the run-ahead at turbo

At 3.5 MHz a step ahead costs about 100 ms (issue #50's measurements), so
the Z80 machines play lockstep. The Next's 28 MHz and the eLeMeNt's 20 MHz
give the time, and the 128K build has the memory: `PLAT_RUNAHEAD` is on in
the 128K build (`plat_config.h`), one tape for every 128K machine, as
before.

- **Turbo, in bank 6** (`bank6_present`, where the machine is told): a
  Next gets nextreg 07h = 3 (28 MHz); an eLeMeNt its ZXi register e_zxi_030
  (783Bh/793Bh) = 3, 20 MHz, its fastest without overclocking (a player's
  own overclock, 04h-07h, is kept); an MB03+ on a 128K stays at 3.5 MHz.
  Bank 6 writes bit 0 at 5DBFh (after the machine's name for the relay; bit 1
  marks a Next, "The video rate" below) only
  for a speed that took: on the Next by nextreg 07h's bits 5:4, the speed
  running (bits 1:0 are the one asked for: a Next may refuse turbo, with
  its expansion bus on, for one), read a TV frame after the write, 14 MHz
  or more; on the eLeMeNt by e_zxi_030 read back as 3 after the write, or
  3 or more before it (no other bits are defined: a value with bits 7:3
  set, as a firmware without the register reads, is not written and
  counts as no turbo). Else 0. The speed is never set back: the
  game never returns to BASIC, and a reset sets it back (nextreg 07h after
  a soft reset, the eLeMeNt's set-up).
- **The lead allowed only then**: the game's `tcp_present`
  (`tcp_bank6.c`) sets `net_runahead_cap` from 5DBFh after bank 6 answered:
  `NET_DELAY_MAX` at turbo (bit 0), 0 otherwise. With the cap 0 a match runs the
  lockstep's own path (`frame()` in core/bomber.c: `net_runahead_step` only
  when the cap allows a lead), the code a plain 128K ran before; the
  run-ahead's path at a cap of 0 cost the 3.5 MHz 128K a TV frame in about
  5 % more of its frames.
- **The idle time** (`plat_frame_idle`, which raises and lowers the lead):
  from the ROM's FRAMES at the sync, coarse: 41 ms when no TV frame has gone
  since the last sync, 21 with one, 1 with two, 0 late. The rule raises the
  lead at 12 ms or more, so a frame finished within the first two TV frames
  counts. At turbo a frame takes under 20 ms even two frames ahead (below),
  so the lead allowed reaches the delay at once, and the raster line
  (nextreg 1Eh/1Fh on the Next; the eLeMeNt's g_zxi_01E/01F count HGFX's
  lines) would add nothing; it is not used.
- **What is timing-sensitive at turbo**, checked:
  - the frame: three TV frames by the ROM's 50 Hz interrupt (FRAMES), not
    the CPU (a Next's other rates: "The video rate" below); `plat_delay` too; the joysticks are read after the interrupt
    in any case.
  - the sound: the 128K plays its tones on the AY, whose clock is its own,
    and ends them by FRAMES (the 48K's beeper loops are not in this build).
  - the ESP driver (`tcp_esp01_at.c`, `tcp_esp01.c`): every timeout counts
    FRAMES (Milan Stava wrote it for turbo: `es_pause`, `es_deadline`, the
    500-tick limits); the loops counted in iterations bound bytes or empty
    status reads, not time (4 empty reads end a pump, 2048 bytes a drain):
    faster, they only return sooner, and the game polls again. The Next's
    UART takes its clock from the video timing (the prescaler, step 1), the
    eLeMeNt's has its own.
  - contention: nothing in the game waits on it or counts on it (the
    flush writes the screen whenever it is ready); at turbo it only costs
    time, if the machine applies it at all. The Next at 28 MHz adds wait
    states of its own (an effective 22-28 MHz, reported on real Nexts):
    the emulator takes 22.5 MHz by default.
  - the keyboard: ports read when the game needs them, no timing.
  - the bank 6 calls' DI windows (paging, about 80 T-states): shorter in
    real time at turbo, so no more likely to miss the frame interrupt than
    at 3.5 MHz.

### In the test emulator (issue #51)

`tools/zxemu.py`: the Next's nextreg 07h (read back with bits 5:4 the
speed running), the eLeMeNt's e_zxi_030, and `esp01='mb03'`, a plain 128K
with an MB03+ (no eLeMeNt registers, no speed). At turbo a TV frame is
several of the `zx` package's frames: the interrupt in the first only, the
last one shortened to the CPU's share of the 20 ms; `now()` stays in
3.5 MHz T-states of real time, which the tools and the UART's timing
count in. The package's 3.5 MHz contention stays in every part (about 1 %
slower: the safe side). `TURBO_MHZ` overrides a turbo speed, `NEXT_28_MHZ`
the Next's 28 MHz (22.5 by default); `NEXT_NO_TURBO=1` a Next that
refuses turbo, `ELEMENT_NO_SPEED=1` an eLeMeNt without the speed
register.

`tools/lockstep_zx.py`: `A_MB03`/`B_MB03`; at every machine's frame sync in
the match the TV frames since the last (late: 3 or more, as the game
counts; slow: 4 or more, a TV frame lost), the frame's work, and a
run-ahead build's lead; `RUNAHEAD=0` (A lockstep at turbo), `LEAD_MIN`,
`LEAD_MAX`, `LATE_MAX`, `RA_LOG`; `KEYLAG=n`, the time from A's key going
down to its player's new cell on A's screen in a network match (the method
of `tools/zx_keylag.py`). The match's machines now advance side by side in
emulated time: a machine stopped by breakpoints (A's measurements, a
Spectranet's calls) is no longer left behind the others. A match's end
is read where run_game takes its reason (after its call of run_match): at
turbo `net_abort` is set and cleared within one quantum. CLEAR_AT sets the
stage's end on a run-ahead machine at an agreed frame's logic (its live
state at a flush may be a guess, which the next restore undoes).

CI (test.yml): a Next and an eLeMeNt at turbo against 48K machines, four
players on the dm4 keys (the lead above 0 in at least 2 % of the frames, at
most 2 % slow frames); a plain 128K (an MB03+) whose lead stays 0; a Next
against an MB03+; a Next that refuses turbo and an eLeMeNt without the
speed register, whose leads stay 0; a co-op match with a Next at turbo
whose stage ends after frame 60 (the stage's end, its bonus count and idle
frames under the run-ahead). The Next and eLeMeNt matches already in CI
now run at turbo with the run-ahead.

### Measured

In `tools/zxemu.py` through a local relay (with a fixed delay of 2 where
noted), against 48K Spectrum lockstep machines, December 2026.

**Memory.** The 128K game ends at F794h, 1,804 bytes under its limit
(FEA0h; main: E473h). With PR #81's player names (not merged yet) it ends
at F95Bh, 1,349 bytes under (#81 alone: E63Ah). Bank 6: 11,294 bytes, 4,578
free below its stack (+81). The 48K build is unchanged, byte for byte.

**A plain 128K plays as before** (an MB03+, 3.5 MHz, its lead always 0):
the recordings replay alike on both builds, and `tools/zx_frametime.py`
times the dm4 replay alike (work median 23.8 ms against 23.7, 0.8 % late
frames on both). In matches, four players on the dm4 keys, delay 2, three
of 600 steps each:

| A against a 48K | Late at the sync | Slow (a TV frame lost) | Frame's work, median |
|---|---|---|---|
| main's 128K | 2.5 to 3.9 % | 1 to 3 frames | 33.2 to 35.4 ms |
| this 128K, at 3.5 MHz | 2.5 to 3.2 % | 1 to 2 frames | 33.4 to 34.0 ms |

**At turbo.** Four players on the dm4 keys (the CI step):

| A against a 48K | Lead 0 / 1 / 2 | Late at the sync | Slow | Work median, 90 %, 99 % |
|---|---|---|---|---|
| Next, 28 MHz as 22.5 | 71 / 12 / 17 % | 1 frame | 0 | 6.2, 21.1, 42.8 ms |
| eLeMeNt, 20 MHz | 70 / 15 / 16 % | 1 frame | 0 | 7.7, 25.6, 40.6 ms |

(The work includes the network's waits.) A build that guesses the last
frames even when they are known (the step's whole cost, the lead 2 in
about 80 % of the frames, dm4) loses no TV frame at 14, 20, 22.5 or
28 MHz (0 to 1.3 % late at the sync); per frame at 22.5 MHz: the flush
2.3 ms, the logic 1.6, the snapshot 0.5 each way. At 7 MHz the rule keeps
the lead at 0 in 92 % of the frames (5.4 % late).

**Key to screen** (`KEYLAG`: A's player against a 48K playing the dm4
keys, delay 2, about 110 moves each):

| A | Median | Mean | 90 % |
|---|---|---|---|
| main's 128K, 3.5 MHz | 173 ms | 176 | 198 |
| this 128K, 3.5 MHz (MB03+) | 174 | 175 | 198 |
| Next, 22.5 MHz, lockstep (`RUNAHEAD=0`) | 155 | 155 | 179 |
| Next, 22.5 MHz, run-ahead | 136 | 128 | 176 |
| eLeMeNt, 20 MHz, run-ahead | 142 | 136 | 179 |

The turbo alone saves about 20 ms (the frame's own work), the run-ahead
about 25 ms more on average. The lead stands in for what the lockstep
would have waited for the other machine's keys: through a local relay,
with a delay that covers the round trip, those mostly arrive in time and
the lead was above 0 in 12 to 30 % of the frames. Two run-ahead machines
share the slack: in a Next against a Next one of them held the lead.

**Cross-play** with the browser (`tools/crossplay.py`, Chromium): Next
host and browser joiner, browser host and eLeMeNt joiner (four times), the
eLeMeNt against the browser's lockstep (`RUNAHEAD=0`): the hashes equal,
the playfields identical, 300 frames each. Once, in the first of the
browser-hosted runs, the eLeMeNt was back in its lobby at its frame 243
without an abort seen; not reproduced in 13 more runs (three of them with
every core of the test machine busy), through a relay tracing its stall
rule (a machine marked gone after 5 s behind: never). `tools/crossplay.py`
now prints a Spectrum's match end and its reason, which it could miss at
turbo, and paces it by real TV frames (it ran one of the package's frames,
a sixth of a TV frame at turbo, per turn). Unexplained.

### For real hardware

- that nextreg 07h = 3 and e_zxi_030 = 3 take effect from the game (the
  eLeMeNt: in its 128K mode, with the "UART MB03+" expansion setting),
  and the speed shown;
- the Next's effective speed at 28 MHz with its wait states;
- a match on the production relay: the lead held, the key lag felt, no
  late frames, the ESP's receive buffer at 28 MHz;
- an MB03+ on a real 128K: the lead 0.

ZEsarUX (step 3) runs its Next at 28 MHz from nextreg 07h as well: with
`tools/next_zesarux.py` (now with the lasting room's lobby), NextZXOS
2.06H, the tape in 128K mode, nextreg 07h read 33h in the match, and the
Next hosting and joining a 48K played 300 frames each, no abort and no
DESYNC (the game compares the hashes itself).

## The video rate: 60 Hz and the VGA clocks

A game frame is 60 ms, three TV frames of the ROM's FRAMES (5C78h, the
IM 1 interrupt) at 50 Hz. The Next's frame interrupt can come faster, from
two settings:

- **50/60 Hz**: nextreg 05h bit 2 (0 = 50 Hz, 1 = 60 Hz). The Pentagon
  display timing (nextreg 03h bits 6:4 = 100) forces 50 Hz whatever the bit
  reads, so the game reads 03h too and counts a Pentagon-timed Next as
  50 Hz: 71680 T-states, 48.8 Hz at VGA 0, three TV frames of 61.4 ms. F3 toggles it at any time (nextreg 06h bit 5, on after
  a soft reset). At 60 Hz the 128K frame has 264 lines instead of 311:
  60192 T-states instead of 70908 (the core's zxula_timing.vhd).
- **The clock of the video timing**: nextreg 11h bits 2:0, VGA 0 to 6 at
  28.0, 28.57, 29.46, 30, 31, 32 and 33 MHz, 7 HDMI (VGA 0's clock, as
  above). The CPU and the ULA run from that clock, so VGA 1 to 6 speed the
  whole machine up, its TV frames too. The register is written only in the
  Next's config mode (a change resets the machine).

The 128K frame thus comes:

| nextreg 11h | 50 Hz | 60 Hz |
|---|---|---|
| VGA 0, HDMI | 49.4 Hz | 58.2 Hz |
| VGA 1 | 50.4 | 59.3 |
| VGA 2 | 51.9 | 61.2 |
| VGA 3 | 52.9 | 62.3 |
| VGA 4 | 54.7 | 64.4 |
| VGA 5 | 56.4 | 66.5 |
| VGA 6 | 58.2 | 68.5 |

Until 0.4.0-rc4 every one of them waited three TV frames: a game frame
of 43.8 to 60.8 ms, 20 % fast at the nominal 60 Hz. Now
`plat_frame_sync` (platform/zx/plat_zx.c, the 128K build) waits as many
TV frames as 60 ms holds. A table gives each mode's TV frames per 60 ms
in 256ths. They add up, and a frame waits a TV frame more where they
carry. At 58.2 Hz that is 3.49 TV frames, 3 and 4 by turns (the C64's and
the ST's 4,3,4,3,4 at a true 60 Hz); at VGA 6 and 60 Hz, 4.11, a 5 now
and then. VGA 0, VGA 1 and HDMI at 50 Hz keep exactly three (60.8 and
59.6 ms, within 1.3 %, as before).

- **Which machine**: bank 6 sets bit 1 of 5DBFh (`ZX128_TURBO_AT`,
  next to bit 0, the turbo) when it finds a Next. `plat_init` clears the
  byte first, as it lies in the BASIC loader's area. On a Next the game
  reads nextreg 05h and 11h after every frame sync: F3 takes effect from
  the next game frame. Elsewhere the mode is 0: three TV frames.
- **What follows the rate**: late frames (as many TV frames as the frame
  should take, or more), the run-ahead's `plat_frame_idle` (the TV frames
  still to come times a TV frame's ms, rounded down, + 1: 41, 21, 1 at
  50 Hz), the match's silence (`PLAT_CLOCK16_10S`: the TV frames of 10 s,
  500 to 685), `ZX_TEST`'s late count, and the round's box and the title,
  which count game frames.
- **What does not**: the AY tones end by FRAMES, so at 60 Hz they are up
  to a sixth shorter (a step's tone ends at the next TV frame in any
  case). `plat_delay` (one TV frame, the network's waits) and the ESP
  driver's timeouts in bank 6 (1 s, 3 s and 10 s guards in FRAMES) shorten
  by the same factor, at most to 0.73 at VGA 6 and 60 Hz.
- **The eLeMeNt** has no 60 Hz mode. Its Programmer's Reference 1.28 lists
  every ZXi register and hotkey. The machine timings of e_zxi_000 (48K,
  128K/+2, +2A, Pentagon, Didaktik) are all 50 Hz; e_zxi_01F (DVI) has
  only a legacy-DVI bit and an "INT frame synchronization" bit. Its only
  NTSC setting is the SID chip's clock (e_zxi_019). It stays at three TV
  frames, as do the 48K build and the plain 128K.
- **Cost**: 185 bytes of the 128K's program (+2 in bank 6): the game ends
  at F74Ch after #110, 1,876 bytes under its limit (2,061 without this).
  The 48K build is unchanged, byte for byte.

`tools/zxemu.py` models both settings: `NEXT_HZ=60` (nextreg 05h, which a
test may also flip while the machine runs) and `NEXT_TIMING` (the clock
of nextreg 11h). A TV frame is then 60192 or 70908 of the CPU's 3.5 MHz
T-states in 28 / clock times as much real time, run through the turbo's
quanta. A TV frame shorter than one of the package's frames (60 Hz at
3.5 MHz) is a shortened quantum, whose interrupt the emulator raises
itself (the package takes none that far into its frame).
`tools/lockstep_zx.py` counts late frames by the machine's `tv_need` and
prints each machine's mean game frame.

Measured in `tools/zxemu.py` (December 2026; a game frame from sync to
sync, in ms of 3.5 MHz T-states):

| Next | before | now |
|---|---|---|
| a local game (dm4 replayed), 50 Hz, VGA 0 | 60.7 | 60.7 (three TV frames) |
| the same at 60 Hz | 51.6 | 60.0 (3 and 4 by turns) |
| 60 Hz, HDMI | | 60.0 |
| 50 Hz, VGA 6 | | 60.0 |
| 60 Hz, VGA 6 | | 60.0 (4, a 5 in nine) |
| 60 Hz at 3.5 MHz (no turbo) | | 64.6 (late frames, as at 50 Hz: 61.9) |
| F3 at frame 250 (50 to 60 Hz) | | 60.7, then 60.1 |
| Pentagon timing, 05h bit 2 set (`NEXT_PENTAGON=1 NEXT_HZ=60`) | | 61.4 (three TV frames; 71.4 if bit 2 counted) |
| two Nexts at 60 Hz, four players on dm4 | | 60.00 |
| a Next at 60 Hz against a 48K, run-ahead | | 60.02, lead up to 5 |

All seven recordings replay at 60 Hz with no mismatch, and the CI's 128K
and Next matches pass. With `NEXT_HZ=60` too: CONNECTION LOST 10.8 s after
the cut (581 TV frames).
