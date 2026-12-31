# Network timing: measurements and the two fixes for 0.2.0

Played on FuseX against the mzpico.com play page, the game felt sluggish.
This page records how the network timing was measured, what was found, and
what changed so that 0.2.0 (on the play page and on local machines) plays
smoothly.

## How a match paces itself

- Lockstep: every frame each machine sends its keys for frame F + d and waits
  for everybody's keys of frame F. d is the input delay: a key acts d frames
  (d x 60 ms) after it is pressed.
- The host chooses d in the lobby: it pings every 10 lobby frames, the
  joiners echo, and the round trip counted in lobby frames sets d.
- In a match both directions share 2d frames: each side's keys have d frames
  to reach the other. When they arrive late the receiving machine waits: a
  hitch.

## Method

`tools/netbench.py` runs two machines in real time and times every message:

- mz800emu with its MZPico card, paced at real speed (`MZ800EMU_REALTIME=1`,
  a local patch: headless it has no audio clock to pace it);
- FuseX with the real Spectranet firmware (see docs/port-zx-spectrum.md);
- the play page in Chromium (`tools/web_join.mjs`).

Against the local relay the relay logs every message (`RELAY_TIMING=<file>`).
Through the production relay each local machine talks through its own
logging proxy (`tools/netproxy.py`). Measured:

- the host's lobby round trip, and the delay it chose;
- in the game, each machine's margin: how long before it needed the other's
  keys for frame F they arrived. Negative means it waited.
- the game's pace, frames per second (16.7 is every frame on time).

The windows leave out the moments when the driver presses keys on FuseX (it
stops the machine at its keyboard routine for that).

## Findings

1. **0.1.1 under-measured the link.** Its lobby frame took 179 ms on the MZ
   (slow text drawing), so a round trip counted about one frame, and 0.1.1
   chose the minimum delay of 2 almost regardless of the link. After step 6
   of the Spectrum port the lobby frame is 58 ms. The same link now counts
   2 to 4 frames, and the old rule, ceil(rtt / 2) + 1, chose 3 (180 ms).
   Through the production relay the margins at delay 3 were 100 to 190 ms:
   one frame more than needed.
2. **The MZ is 2.4 % faster than the Spectrum.** The MZ keeps the original
   game's frame, 58.6 ms; the Spectrum's frame is three PAL TV frames, 59.9 ms.
   In lockstep the faster machine catches up with the slower one within
   seconds and then plays with no margin, so every late packet stalls it.
   MZ against Spectrum, the MZ waited in 12 to 23 % of the frames while the
   Spectrum had 140 to 280 ms to spare.
3. The Spectrum side is not slow: a Spectrum joiner answers a ping within 51 to
   57 ms (median) on the local relay, and ZX against ZX waits in about 1 % of
   the frames. Early FuseX figures of 4 to 6 frames of delay came from the
   test driver's key presses.

## The fixes (0.2.0)

- The delay is ceil(rtt / 2), the longest of the last four round trips, at
  least 2 (`lobby_apply_rtt` in `core/bomber.c`; the minimum is 1 since
  the next section). A lobby sample already
  includes up to a frame of polling at either end; that is the margin.
- In a network match the MZ paces at the Spectrum's frame, 935 ticks of its
  8253 counter (59.9 ms, `FRAME_TICKS_NET` in `platform/mz/plat_mz.c`).
  Local play keeps the original 58.6 ms.

## Results through the production relay

Round trip: the host's lobby ping, median. TCP connect from the test machine to
the relay: 32 to 54 ms.

| Pairing | Delay before | Delay after | Round trip | Waiting after |
|---|---|---|---|---|
| MZ - MZ | 3, 3, 2 | 2, 2, 2 | 86 to 92 ms | host never; joiner mostly under 13 ms, one of 27 to 57 ms per 20 s |
| MZ host - Spectrum | 3, 3, 3 | 2, 2, 2 | 90 to 117 ms | MZ waits median 7 to 37 ms; Spectrum practically never |
| Spectrum host - MZ | 2, 2, 2 | 2, 2, 2 | 94 to 111 ms | see below |
| Spectrum - Spectrum | 2, 3, 2 | 3, 2, 2 | 98 to 125 ms | 1.4 % of the frames |
| 0.1.1 - play page (today) | 2, 2, 2 | | 169 ms | pace set by the test browser (software rendering), not the network |

In the game every machine held the full pace (16.3 to 16.7 frames per second)
whenever its emulator ran at real speed. FuseX as a host ran at 92 to 97 % of
real time on the test machine; the MZ beside it then waits for the slower
emulator. That is the emulator: a real Spectrum and a real MZ run at their
nominal clocks, and with equal frames neither falls behind the other.

On the local relay (no internet) every pairing chooses the minimum delay, 2.

## A delay of 1 (after 0.2.0)

PR #2 (the ESP-01 Spectrum port) sent its own keys with a delay of 1 in rooms
of delay 2, so its player saw their moves 60 ms sooner than everybody else.
That is consistent everywhere, since each key carries its frame number: which
delay a machine uses for its own keys is its own business. What a pair of
machines needs is that their two delays together cover the round trip.

Measured on the production relay, ZX against ZX (both on the test machine,
50 ms from the relay), with a test build in which a machine can lead:

| Delays (host / joiner) | Frames | Waited | Lost per frame | Waits over 20 ms | Frames over 90 ms | Margin, lowest 10 % |
|---|---|---|---|---|---|---|
| 2 / 2 (0.2.0) | 2002 | 3.8 % | 0.9 ms | 0.7 % | 2.9 % | 74 ms |
| 2 / 1 (PR #2) | 2746 | 6.2 % | 1.0 ms | | 2.7 % | 64 ms |
| 1 / 1 | 1392 | 8.4 % | 1.1 ms | | 2.4 % | 16 ms |

A lead takes its 60 ms from the pair's common slack, and the waiting moves
mostly to the leading machine (7.6 to 15.9 % of its frames). On the local
relay 1 / 1 played like 2 / 2 (waits 3.9 and 0.3 % against 3.5 and 0.9 %,
from the emulators' different speeds).

So the minimum delay is now 1 for everybody, chosen by the same rule: a
round trip of at most 2 lobby frames gives 1. Results with the new rule:

| Pairing | Lobby round trip (median, p90) | Delay chosen | Waits | Waits over 20 ms | Frames over 90 ms |
|---|---|---|---|---|---|
| ZX - ZX, local relay | 48, 87 ms (joiner) | 1 | | | 4.2 to 5.6 % (as at delay 2: emulator speeds) |
| ZX - ZX, production | 148, 167 ms | 1 | 11.8 % | 2.0 % | 2.5 % |
| MZ host - ZX, production | 152, 196 ms | 2 | | | |
| ZX host - MZ, production | 109, 138 ms | 2 | | | |

Through the production relay from here a room gets 1 or 2 depending on the
moment's round trip; farther players get 2 or more, as before. A 0.2.0
joiner raises an announced 1 to its own minimum of 2 for its keys and still
plays in step (`B_BUILD=build/v020/build/zx tools/lockstep_zx.py`: delays
1 and 2, 0 mismatches). BUILD_ID is unchanged.

## Sending the keys earlier (measured, not done)

PR #2 also sends its keys right after the frame starts, before the screen
work. During replays (dm2, dm4, coop4, 400 frames each) that work, from
`flush_screen` to `input_poll`, takes a median of 33 to 37 ms on the
Spectrum, 30 to 32 ms on the CPC and 32 to 33 ms on the MZ (p90 43 to 50 ms).
So the others would get about 32 ms more margin. But the keys are read where
they are sent: read 32 ms earlier, they also act 32 ms later, so at the same
delay the game only feels slower. It pays only as an in-between step, delay
1 with the early send (about 92 ms of lag) for links too slow for delay 1
(60 ms) that now get 2 (120 ms). Not worth a second timing mode for now.

## The delay adjusted in the match (2026-10-24)

Playing the play page (the MZ-800 in WebAssembly) against a local emulator,
a match often got 180 ms of input delay and felt sluggish.

**Each machine's own share**, measured as the joiner's lobby turnaround at
the local relay (`RELAY_TIMING`; the host's PING in -> the joiner's PONG in:
the device both ways and the lobby loop's polling, no internet):

| Machine and device (emulated) | Median | 90th percentile |
|---|---|---|
| Amiga, bsdsocket (FS-UAE) | 33 ms | 71 ms |
| PC, Ethernet (DOSBox-X NE2000) | 47 ms | 105 ms |
| MZ-800, MZPico (mz800emu) | 52 ms | 95 ms |
| Atari ST, WiFi modem (Hatari) | 53 ms | 76 ms |
| Spectrum, Spectranet (FuseX) | 63 ms | 112 ms |
| PC, WiFi modem (DOSBox-X's own) | 134 ms | 242 ms |
| C64, WiC64 or Ultimate (VICE) | 174-203 ms | 209-239 ms |

The last two rows are the emulators' imitations of the devices, not the
devices (and the C64 host still chose 1 from its own count).

**The production relay**, two connections from the test machine in one
room (`build/prod_probe.py`, 300 messages): one pass median 34 ms; a round
trip through it twice median 68 ms, 90th percentile 73, 99th 182, 1 % of
them over 180 ms.

**The play page** (`tools/netbench.py mz web`): two of three matches were
normal (a lobby round trip of about 95 ms, delay 1 or 2); in the first,
the browser was slow for a while (just started, software rendering here)
and its answers came 300 to 700 ms late. The page's emulator is paced by
the browser's audio callback: each callback runs as many 20 ms emulated
frames as its buffer needs (1024 samples, about 21 ms at 48 kHz by default,
2048 on Edge; `?buf=`), on the main thread, so drawing, garbage collection
or a busy tab stall the emulated MZ and its messages.

**The lobby's figure is pessimistic.** A sturdier rule (the second longest
of eight round trips, a joiner's first 3 s not counted) changed nothing
measurable: in five matches against the play page the delays were 3, 2, 2,
2, 2 (2, 1, 2 before). The match at 3 never had a round trip over 141 ms on
the wire: the host's count includes its own polling at both ends, up to
two frames. In that match the joiner's keys came 178 ms early (median) at
the host; 2 would have done. The lobby rule was left as it was.

**So the host adjusts the delay in the match** (`core/netplay.c`), from what
every machine sees:

- Each slot's input has NET_BYTES = 4 bytes, one per local player, and there
  are at most three: the fourth is never dealt to a player. A joiner puts
  its last window's figures there (32 frames, about 2 s): how many frames it
  waited in, and its second smallest margin, `avail - frame` when it first
  asks for a frame (-1 when it had to wait): one late frame in a window is
  left out (with the smallest, one jitter of DOSBox's emulated network a
  window kept a PC - PC match at 2 for good), two count. The host puts the
  room's delay there.
- Every machine sends its own keys `net_delay` frames ahead and takes the
  host's figure when it sees it: one frame's keys sent twice to go up, one
  send left out to go down. Every key carries its frame number, so the
  lockstep stays exact whenever each machine switches.
- The host lowers the delay by one when the smallest and the largest
  margin together are 2 frames or more, two windows running. With two
  machines the margins add up to 2 x delay - round trip, and the faster
  machine's is about 0 (it waits a little every frame whatever the delay),
  so the sum is the room's slack; one frame less takes 2 from it. A
  machine that waited counts -1 in the sum: counted as 0 (the faster one
  only held back), a PC - PC match went down to 1, both sides waited at
  once, and it took two raises to recover.
- It raises the delay by one when every machine waited in 6 or more of the
  window's 32 frames, but never above the lobby's figure: a match is never
  slower than the lobby made it. Losses, and a machine too slow for the
  pace, make everybody wait whatever the delay: on a test link losing one
  segment in seven an uncapped rule climbed to 8 frames (480 ms), and on
  the staging play page, a browser just started (9.7 frames a second for
  a while), a cap of the lobby's 5 + 1 still went to 6.
- Older builds send 0 there (no figures) and ignore the byte. The host
  decides only from two or more slots with figures, so in a room of two
  with an older build the delay stays as the lobby set it. **The play page
  needs a new build for this to help against it.**
- The Spectrum, 48K and 128K (`PLAT_NET_NO_ADAPT`), reports and follows
  as a joiner, but as the host keeps the lobby's delay: the host's decision
  did not fit. The stack was the limit: the watermark of
  `tools/lockstep_zx.py` (4 players, dm4's keys, 600 steps; `STACK_DUMP=1`
  lists the code addresses left at the deepest point) left 32 bytes unused
  on the 128K with the figures in. The deepest point was the lobby
  (connecting, `ws_open`, under `net_lobby` with its two 32-byte lines, its
  settings, status and state on the stack, and `lobby_messages`' 32-byte
  buffer). Those are static now, and the poll's locals too (smaller code on
  sccz80 as well): the stack no longer goes below where it is at the title,
  and at least 177 bytes stay unused on the 128K, 339 on the 48K (157
  before). The CPC's variables end at B894h (its stack is at BE00h-BFFFh).
  sccz80 compiled `net_frame + ++ahead` as `net_frame++ + ahead`; it is
  written in two statements.

**Results:**

| Test | Delay over the match | Hashes |
|---|---|---|
| PC - PC, Ethernet, lobby gave 3 | 3, then 2, then 1, on both | equal |
| PC - PC, Ethernet, 3 more runs (final rule) | 2 then 1; 2 kept (margins 1 and 0); 1 kept | equal |
| PC - PC, one segment in 7 lost out, 1 in 9 in, lobby gave 5 | 5, then 6 (the cap then, lobby + 1); 12.2 frames a second | equal |
| MZ - Spectrum, cross-play (Z80 code) | 1 | equal, fields identical |
| MZ - Spectrum, real time, each as host | 1 | |
| two C64s on WiC64s (the firmware's timing) | 1; 16.1 frames a second | equal |
| Amiga host - PC (the faster one waits every frame) | 2, no climb | equal, fields identical |
| MZ host - Spectrum, production relay, 3 runs | 2 at the end of each; host waited in 1.8 % of frames | |
| new 48K Spectrum host - 0.2.0 joiner, and 0.2.0 host - new joiner | 1 / 2 (0.2.0's own minimum), 2 | equal |
| new MZ host - the play page (0.2.0), production, 2 runs | 2, unchanged (no figures from the page) | |
| new MZ host - the staging play page (the new build), 4 runs | 2 from the lobby, kept: the page's keys came 0 frames early, no room for 1 | |

Through the production relay from here a round trip is about 130 ms, so
120 ms is the floor for lockstep; 60 ms needs a round trip under about
90 ms. Lower than that only rollback (local prediction) could feel.

## Input lag: from the key to the screen (0.3.0)

Standalone the game feels right; in a match the same key takes longer. The
chain was measured on the MZ-800 in mz800emu (cycle stamps at `tick_timers`,
`flush_screen`, `plat_frame_sync`, `draw_hud` and `input_poll` during the
dm4 and coop4 replays, the hash every 16 frames as in a match) and on the
Spectrum in `tools/zxemu.py`. For a key pressed at a random moment:

1. **Sampling.** The keys are read once a frame (`input_poll`): 0 to 60 ms,
   30 on average.
2. **The move rhythm.** Players move every second frame
   (`tmr_player_anim`, `players_anim_step`): a key read on the other frame
   waits one more. 0 to 60 ms, 30 on average. Bombs go every frame. (Gone
   since `BUILD_ID` 0x0800, #65: each player keeps its own rhythm and steps
   on the first frame its key is down; see the end of this section.)
3. **The logic.** 6 to 12 ms on the MZ-800, 12 to 15 on the Spectrum (dm4).
4. **The picture.** The flush writes the changed cells: 17 ms on the MZ, 16
   to 17 on the Spectrum; the TV shows them at its next pass, 0 to 20 ms.
5. **The frame's order.** Before 0.3.0 a frame was [sync wait] [flush]
   [HUD] [keys] [logic]: the picture of a frame's logic was flushed only
   after the *next* frame's wait, so the frame's whole idle time sat
   between the logic and the picture: 20 to 28 ms on the MZ-800, 13 to 20
   on the Spectrum, and 45 to 58 on the PC, the Amiga, the ST and in the
   browser, which finish a frame's work in 2 to 13 ms.

The fix is two lines in `core/game.c` (`tick_timers`): the flush, then the
wait. The flush stays the first thing of a frame, which every replay and
lockstep tool counts as the frame; moving the flush to the frame's end
instead shifted the count by one at every round transition (`idle_frames`
and `show_message` flush too), hundreds of mismatches.

| Keys sampled -> picture complete (median) | before | after |
|---|---|---|
| MZ-800, dm4 | 52.6 ms | 28.6 ms |
| MZ-800, coop4 | 52.6 ms | 29.8 ms |
| Spectrum, dm4 | 52.2 ms | 32.9 ms |

Press to the player's new cells in the video RAM (MZ-800, a two-player
deathmatch on the keyboard, 32 presses at random moments, 20 ms steps):
91 ms on average (40 to 160) before, 76 (20 to 140) after; the picture
came 35 ms after the logic's move before, 7 after. The press to the move
itself (points 1 and 2) is 56 to 69 ms on average in both, the same.

The other machines gain their idle, up to their display's refresh: from the
frame work in `docs/port-*.md`, a PC 286 about 54 ms, the browser 58, the ST
50, an A1200 53, an A500 33, the CPC 21, the Atari XL 26, the C64 17.
Replays stay identical (0 mismatches on every recording: the simulator, the
MZ, the Spectrum, the CPC, the browser build; the PC and Atari test builds
in their emulators; MZ-MZ, ZX-ZX, CPC-CPC, browser-browser and MZ-ZX
matches).

**The network is unchanged by this.** In a match the keys are sent where
they are read and needed where the logic runs, and both moved together, so
the delay and the margins are as before. A match's lag is the chain above
plus d x 60 ms. What is left:

- **d itself.** The lockstep floor: d = 1 needs the pair's round trip, the
  wire and both devices, within 120 ms. Through the production relay from
  here it is about 130 (the relay alone 68, the rest the devices and the
  browser's audio-paced emulator): hence 2. The in-match adjustment measures
  the margins in whole frames; with the settled phase (the waiting machine
  near 0, the other 2d x 60 - round trip) that is exact at the step: it goes
  down to d - 1 exactly when the round trip fits.
- **The move rhythm**, 30 ms on average: removed in 0.4.0 (#65, `BUILD_ID`
  0x0800). A player steps on the first frame its key is down, unless it
  stepped in the frame before (bit 0 of its `anim`, `P_STEPPED`), so it
  still steps at most every second frame. `tools/zx_keylag.py zxemu` on
  dm2, the 48K with its tones, key down to the new cell written: mean 80
  ms before, 48 after; 90th percentile 127 / 72, worst 341 / 85. Before,
  half the presses waited a frame for the step (mean 112 ms against 49);
  now every one moves in the first frame (mean 48).
- **Asymmetric delays.** Each key carries its frame, so each machine's own
  d is its own business; a pair needs the two to cover the round trip
  together. Host 1, joiner 2 fits 130 ms, and one player gets 60 ms, the
  other 120: unfair unless the seats rotate.
- **Rollback**, local prediction: the only way below the round trip.
  Done for our own figure in 0.4.0 (below).

Outside the common code: a device's own latency (a card's firmware loop, a
modem), the relay's location, and a server that holds small segments
against a client's delayed ACK (the PC's is 70 ms): worth a packet trace if
a machine sees every other input line late.

## Our own figure ahead of the lockstep (0.4.0)

In a match our key reached our own screen d frames late: it is sent for
frame N + d and drawn when every machine's input for that frame is in.
Since 0.4.0 every machine draws its own players' figures where the keys it
has already sent will take them (`predict_players`, core/player.c, and its
Z80 assembly in cpu/z80/loops.c): after an agreed frame's logic, each local
player alive is stepped on a copy of its position and step rhythm over the
keys sent and not yet agreed (frames N + 1 .. N + d), with `move_player`'s
rules against the walls as they are; enemies, the other players and the
bombs to come are left out. Only the picture changes: the figure's cells at
the agreed position get back what was under them (kept by
`put_player_char`), the figure is drawn at the guess and its tile marked.
The simulation, the hash and every machine's state are untouched, so a
machine with it plays one without it. Bombs and pickups stay on the agreed
timeline (since #180 our own bomb is in the picture at once, below). A machine
with the run-ahead (PC, browser, Amiga, ST, a Next or an eLeMeNt at turbo)
predicts from the frame it shows over what it has sent beyond it (its lead
is the guessed frames only: 0 when the others' keys are in time).

Key down to our figure's new cell written (median; the ZX 48K in
`tools/zxemu.py` through a local relay; the PC in DOSBox-X, the PC's own
count from the flush the key went down after to the flush that shows it):

| delay | ZX 48K before | ZX 48K now | PC 20000 cycles before | now | PC XT (300 cycles) before | now |
|---|---|---|---|---|---|---|
| 1 | 132 ms | 83 ms | | | | |
| 3 | 224 ms | 48 ms | 241 ms | 60 ms | 1096 ms | 277 ms |
| 5 | 343 ms | 49 ms | | | | |
| 8 | 520 ms | 49 ms | | | | |

(The XT runs about 4 frames a second in DOSBox-X at 300 cycles; its lead
stays 0, so without the prediction its figure waited d + 1 of its slow
frames.)

The step's sound goes with the figure (after 0.4.0-rc3): a local player's
step sounds when the prediction first takes it, not when the agreed frame
does, d frames later (`step_tone` and `pred_owed`, core/player.c; the
assembly does the same). Each player counts the steps it has sounded that the
frames shown have not made yet; such a step makes no sound when it is made.
When the prediction has fewer steps than were sounded (a wrong guess) the
ones past it are forgotten, never sounded again. Its pitch is the step's
frame's (the animation bit turns every second frame), as before. The step
waits while the sound is not free (`PLAT_TONE_BUSY`): on the 48K, whose
beeper plays only the first tone of a game frame, when a tone has played in
the frame (the prediction comes after the frame's logic, whose bombs, fire
and other players' steps would win); where one tone generator cuts the
sounding one (MZ-800, PC, Amiga, ST) while one sounds. It then sounds in a
later frame, or when made, as before; the host tests keep the 48K's rule
and check that no fewer own steps are heard than with 0.4.0-rc3. A step the
prediction did not see coming (the map opened) sounds when made on a
lockstep machine; on a run-ahead machine only if the frame shown makes it (a
step made only when a frame is simulated again, quiet, never sounded, before
this either). A run-ahead machine counts the frame it shows, once, as it
plays that frame's other sounds; when a guess that ends the round is
dropped, the picture goes back to the agreed frame (as many frames as the
lead), and those frames, shown again, are quiet (their sounds had played). The
other players' steps and every other sound (bombs, fire, deaths, pickups)
stay where they were; the tones are the same, as long, and one a step.

A tone must also end in the network's waits (after 0.4.0-rc4). Where only
the program ends a tone, by looking at a clock in the frame sync's wait and
in `plat_delay` (the MZ-800's 8253, the AY of the 128K, the Next and the
CPC, the Atari's POKEY), the step the prediction takes sounds at the end of
a frame's logic, before the next frame's wait for its inputs. When the
other machine was slower or the link uneven, the frame sync ran late (no
wait there) and the frame waited in `net_lockstep_poll` instead: the step
sounded until the next frame sync, a frame or a whole wait long. Now both
waits for an agreed frame (the lockstep's and the run-ahead's, netplay.c)
end a tone whose time is up (`PLAT_TONES_DUE`, core/platform.h). The ZX
48K's beeper holds the program while it sounds; the C64, the PC, the Amiga
and the ST count their tones down in an interrupt; the browser's tones are
timed by its audio clock: none of these was affected. The other machine
stood still now and then, or ran slower, so that this one waited (every
tone of the walking player, own steps and others):

| Machine (tool) | 0.4.0-rc4 | now |
|---|---|---|
| MZ-800 (`TONELEN=1 STALL=4:12 tools/crossplay.py 400 zx mz`: the 8253 read every TV frame) | 109 of 121 step tones seen in 3 to 10 TV frames (40 to 200 ms) | all 122 seen in 1 TV frame (under 20 ms) |
| ZX 128K, lockstep (`A_BUILD=build/zx128 B_BUILD=build/zx128 RUNAHEAD=0 TONELEN=1 B_SLOW=15 B_STOP=150 tools/lockstep_zx.py 500`) | median 81 ms, max 261 | median 17 ms, max 19 |
| ZX Next, run-ahead (`A_BUILD=build/zx128 B_BUILD=build/zx128 A_NEXT=1 TONELEN=1 B_SLOW=15 B_STOP=150 tools/lockstep_zx.py 500`) | median 81 ms, max 261 | median 16 ms, max 37 |
| CPC (`TONELEN=1 B_SLOW=15 B_STOP=150 tools/lockstep_cpc.py 600`) | median 83 ms, max 236 | median 13 ms, max 23 |

(The Spectrums' AY tone ends at the first look at the ROM's 20 ms frame
counter after its time: 13 to 37 ms for the step's 13.) `tools/lobby_test.py
tonelen` keeps it so: netsim times each tone as these machines would, and a
slow third machine makes the walkers wait in every frame.
Key down to the step's sound
(`TONELAG=40 tools/lockstep_zx.py`, a local relay at `RELAY_DELAY`; one tap,
one step, nobody else moving; median):

| delay | ZX 48K before | ZX 48K now | ZX Next at turbo (run-ahead) before | now |
|---|---|---|---|---|
| 3 | 213 ms | 44 ms | 213 ms | 34 ms |
| 8 | 509 ms | 45 ms | | |

In the simulator's replays (`SIM_PREDICT`, every player local, the 48K's
one tone a frame; d = 3) 92 % of the steps sound ahead; the rest sound when
made (a stage's first frame, before any prediction; a step whose sound found
no free frame) or, a few, ahead for a step that does not come (a death). Of
the 526 steps, 506 are heard (469 with 0.4.0-rc3, every step's sound in its
agreed frame, where the frame's other tones came first).

A guess is wrong only when something the prediction leaves out happens:
the player dies (about 90 % of the cases: the figure walked on and goes back
to where it died), the frames ahead have no logic (a round's or a stage's
end, about 10 %), or fire opens a brick in the way. In the simulator, every
player of the recordings taken as local (350,000 player frames, bots):
wrong in 0.02 % of the frames at d = 1, 0.18 % at 3, 0.4 % at 5, 0.8 % at 8;
a visible jump of two cells or more in 0.1 to 0.2 % of the frames.
`tools/test_portable.sh` replays every recording with it at d = 1, 3 and 8
and fails on a difference not explained so.

Its cost a frame (measured in the emulators at d = 3 / 8): the ZX 48K 0.47 /
0.71 ms with two local players, the 128K at 3.5 MHz 0.64 / 1.19 (it steps
through `move_player`, for room), the CPC 0.6 / 1.2 with one; the C64 (C)
about 3.5 ms with one at d = 3 (the frame's work in VICE with the WiC64 44.5
-> 48.0 ms), sim6502 1.6 / 2.4 ms on a C64 and 1.0 / 1.5 on an Atari XL with
two. Program size: MZ-800 and ZX 48K +537 bytes, ZX 128K +401, CPC +470 (the
file), C64 +844 (NETTIME +1100: the variables a page further), Atari XL +968.

### Before the wait, not after it (after 0.4.0, #179)

A frame reads the keys, sends them, waits for the others' keys and then
shows the picture. The prediction came after the wait, so a machine faster
than the slowest one in the room showed each step a wait later than it
could: at the 0.4.0 network party the Next and the eLeMeNt felt sluggish,
the slower MZ-800 and C64 did not.

Now, when the first look finds the agreed frame missing, `own_first`
(core/netplay.c) shows the step of the key just sent before it waits:
`predict_players` once more, one frame further, in the last picture, which
is still in `draw_buf`. The figure goes from where it is shown (`own_rec`:
its place, its code and the cells under it) to the new guess, and a second
`flush_screen` (with `flush_again` set) writes those cells. A run-ahead
machine does it when no guess may stand in for the frame. In a frame whose
keys are there in time nothing of this runs. At the input delay's most, 8,
this predicts 9 frames: the ring of our own keys holds 16 (`PRED_WIN`).
Where only the frame sync shows the picture (the browser, the Picopad's
desktop build), `PLAT_SHOW_NOW` shows it at once.

Key down to the step on the screen, against a machine 8 ms a frame slower,
delay 2, 18 moves (`KEYLAG=18 B_SLOW=8 tools/lockstep_zx.py`, median):

| | 0.4.0 | now | from the key's reading: 0.4.0 | now |
|---|---|---|---|---|
| ZX Spectrum Next | 98 ms | 34 ms | 61 ms | 2 ms |
| ZX 48K | 93 ms | 45 ms | 61 ms | 8 ms |

Not on the Apple II: its network build has no room for it, and it is seldom
the machine that waits. The Atari XL has it since #181: its network build
is compiled for size (`-Oz`) to make the room, 794 bytes with our own bomb
(below); its second flush writes only the eight cells a figure of ours left
and stands on now (the whole field would take 16 ms) and leaves the status
line and the other players' colours alone; with two players of ours, a bomb
of one where the other stood when its key was sent comes a wait later. (The Atari's figures are sprites:
after 0.4.0 (#193) each is put where the prediction drew its figure,
`pred_at`. 0.4.0 put it at the agreed place, where the figure's cells were
no longer: half a figure or none while a player of ours walked in a network
match.) The tests that count a machine's flushes as its frames leave out
those with `flush_again` set.

### Our own bomb at once (after 0.4.0, #180)

A bomb appeared only with its agreed frame, the input delay and the wait
after fire. Now `predict_players`, stepping through the keys sent, calls
`own_drop` (core/player.c) at each one with fire: when `place_bomb` would
put a bomb there as things are now (a free record, a clear cell), it is
drawn under the figure, in cells that are empty, and the newest key's drop
pose and its colour come with it: in the picture before a wait and in the
one after it, so that a fast machine's short wait still shows it, and in no
later one (`own_rec.blinked` names the key). A read sent for two frames (the
delay going up) is one bomb. Display only: the bomb's record,
its fuse and the explosion stay the agreed game's.

Nothing is kept between calls: each picture draws the bombs of the keys not
yet agreed anew, so one that does not come (its player dead, the cell or
the last record taken) is gone with the next picture. In the frame that
drops a bomb the map has it but the picture not yet (`draw_bombs` comes
before `place_bombs`): `own_dropped` draws it there, or its cells would be
empty for one frame.

Fire down to the drop pose on the screen, as above (`FIRELAG=6`, median):

| | without | now | from the key's reading: without | now |
|---|---|---|---|---|
| ZX Spectrum Next | 223 ms | 34 ms | 200 ms | 1 ms |
| ZX 48K | 225 ms | 45 ms | 197 ms | 8 ms |

It comes with `OWN_FIRST`, so not on the Apple II.
Its cost: every picture takes our figures out and puts them back. The ZX
48K with two local players 0.7 -> 1.5 ms a frame at d = 2, 1.2 -> 2.3 at
d = 8; sim6502 with four local players 2650 -> 5140 cycles.

### The lobby's keys at once (after 0.4.0, #188)

The relay runs the lobby's menu: a key goes up (KEYS), the changed lines
come back. The lobby's frame read the keys, showed the last picture, waited
out the frame and only then sent them; lines that had come were drawn after
the picture was out, and shown a frame later. A key's answer was on the
screen about 4 lobby frames after the key. Now a frame shows its picture
and waits, reads the keys and sends them at once, takes the relay's
messages and draws their lines for the next picture (`lobby`,
core/bomber.c): about 2 frames. The relay and the protocol are as they
were.

Key down to the cursor bar elsewhere on the screen, over a link 6 ms long
each way (`LINK_MS=6 LOBBYLAG=24 tools/lockstep_zx.py`, median; tests
`lobby_48k`, `lobby_next`):

| | 0.4.0 | now | a lobby frame |
|---|---|---|---|
| ZX 48K | 340 ms | 191 ms | 88 ms |
| ZX Spectrum Next | 212 ms | 121 ms | 60 ms |

A relay on the same machine answers within the frame's work, which the 48K
then shows a frame sooner (262 -> 113 ms; the Next's numbers are the same):
no real link does. (The times end where the flush with the bar starts: the
title flush's own time is in none of them.) A longer link's round trip
comes on top.

**The bar moved on the machine (#188, step 2).** The relay tells a machine
of lobby version 2 which rows its UP and DOWN move the highlight to (MENU,
docs/net-protocol.md): the host's menu, the list of rooms. A press moves the
bar there at once (`lb_press`, core/bomber.c), to the next entry and no
further than the last, as the relay will. KEYS carries a number, and MENU,
which comes after the lines, names the last KEYS with a key pressed that
the relay has taken: until it reaches the press's the box shows the bar
where the press took it, then the relay's lines again, which by then hold
every press. A press the machine cannot follow (the list's next page, LEFT
or RIGHT, SPACE) waits for the relay, and so do the presses after it until
it is counted: the bar is never moved from a place the relay may have left. Key down to the bar moved, the same link: the ZX 48K 191 -> 58 ms,
the Next 121 -> 33, half a lobby frame, whatever the link. What a key
changes (the mode, LISTED, a removal, the start) still waits for the relay,
and so does the bar with a relay of before MENU, or on the Apple II, which
has no room for it (`PLAT_NO_LOCAL_BAR`).

A tap that comes and goes while the lobby takes the relay's lines (a
room's rows are a burst of them, 10 to 20 ms each on a Z80) is held for
the next read, as in 0.4.0: the frame's picture comes between, and
`present_frame` drops what is held, so the lobby puts it back (test
`linetap`).

### The relay's messages acknowledged in their frame (after 0.4.0, #183)

The relay takes a match's starting delay from the lobby: it times each
machine's answer to its NOPs, the KEYS that acknowledges one (`match_delay`,
relay.py: the two slowest machines' worst of four). The lobby sent that KEYS
with the next frame's keys, a lobby frame after it had taken the NOP. Now
it goes up as soon as the frame's messages are taken (`lb_up`,
core/bomber.c), before the lines are drawn. A press still goes up only
after the picture that shows the lines it answers: the relay's rule for a
removal (the host has acknowledged the armed row before a second LEFT or
RIGHT confirms it) holds as before.

The C64 showed it most: its lobby frame took about 160 ms, as the title's
flush went over the screen's 1000 cells with a 16-bit index (half the
frame). A row at a time with an 8-bit index (`flush_screen`,
platform/c64/plat_c64.c) the frame is about 115 ms. Two machines of a kind
through the local relay, the starting delay and what the match settled at
(the host lowers it a frame every two windows, about 4 s, so a match that
starts at 7 plays its first 20 s above its level; and every match starts
at the lobby's figure again):

| | 0.4.0 | acknowledged in the frame | and the C64's flush |
|---|---|---|---|
| C64, WiC64 (VICE, `WIC64_FW_TIMING=1 tools/c64_match.py`) | 7, settled 2-3 | 4, settled 2 | 3-4, settled 2 |
| C64, Ultimate (VICE, `C64_NET=uci`) | 6, settled 2 | | 3, settled 1-2 |
| MSX, SM-X Wi-Fi (openMSX, `tools/msx_match.py`) | 4-5, settled 3-4 | 3, settled 2-3 | |

(Two runs each, the C64's of 12 to 30 s, the MSX's of 6 s: its last figure is where it was then, not
its level; emulators' imitations of the devices. The C64's lobby at
8.7 frames a second is still the slowest: the flush is 40 % of its frame.)

## Not changed

- Mixed versions still play (the delay is announced by the host), but 0.1.1
  measures in its slow lobby frames. 0.2.0 replaced 0.1.1 on the play page
  on 29 September 2026.
