# MZPico NET protocol (draft 2, 2026-09-11)

Multiplayer transport for Sharp MZ programs through an MZPico (physical, on a
Pico W) or through the Unicard emulation of mz800emu (native or WASM on
mzpico.com). It is a game-independent service: rooms, an opaque per-frame
input broadcast for lockstep games, and opaque messages. BomberNet is the
first client.

## Placement

Vendor commands of the MZPico's Unicard-compatible repository device
(ports 0x50 command/status, 0x51 data; contract per
https://www.sharpwiki.cz/doku.php?id=en:unicard:z15mzfrepo and
`MZPico-firmware/docs/unicard-migration-plan.md`). Codes 0xA0-0xA9; the
MZPico range 0x90-0x9A is taken by the manager extensions, the Unicard
documents nothing above 0x72, mz800emu's uc3 socket commands sit at
0x80-0x89.

Conventions inherited from the repository protocol: one command byte on
0x50; parameters streamed on 0x51 in the documented order, strings end at
the first byte < 0x20; WORD little-endian; the 4-byte status record (bit 0
BUSY, bit 1 CMD_OUTPUT, bit 6 IN_PROGRESS, bit 7 ERROR; byte 2 = error code
on ERROR); output read from 0x51 after CMD_OUTPUT; STORNO cancels.

Detection: a valid REVD answer (any Unicard-compatible device), then INFO
(0x95) with feature bit `NET` (bit 3 of the feature byte). The INFO status
must read no ERROR, CMD_OUTPUT set, byte 1 = 0x95 and byte 2 at least 16
(the first 16 bytes are read): older
Unicard firmware answers an unknown command with ERROR and may leave a stale
CMD_OUTPUT bit. The REVD subtype ('M' = MZPico) is informational only.
Without the NET bit, a program must run offline.

## Model

- A **room** is created by one device for one **game id** with an opaque
  **settings** blob; others join with the 4-character room code. The relay
  namespaces codes per game id, so codes of different games never collide.
- Each member gets a **slot** 0..slots-1 in join order (creator = 0). A
  room declares `slots` (1..4) and `bytes per slot` (1..4) at creation;
  every member sends `bytes per slot` bytes of input per frame and reads
  `slots * bytes` per frame. The relay never interprets input bytes.
- Members signal **ready**; when every member present is ready the relay
  fixes the **seed** (WORD) and the **start frame** and the state becomes
  RUNNING (`slots` is only the maximum; a game whose devices carry several
  players lets its host ready up last, once every seat is taken). Frames are numbered from 0 by the game; the relay stores the
  last 256 frames per room.
- **Hashes** are opaque WORDs; the relay compares the values reported for
  the same frame and flags DESYNC when they differ.
- **Messages** are opaque byte strings (<= 32 bytes) delivered to one slot
  or all others, outside the frame stream (lobby, chat, rematch, turn-based
  games that do not use frames at all).
- A **build id** (WORD) is checked at join: mismatch is refused, because
  lockstep needs identical code on every peer.
- The device holds ring buffers filled by its network side (Pico core 0 or
  the emulator's JS/socket glue); NETSTATUS, NETSEND, NETPOLL, NETHASH,
  NETMSG are answered from them immediately. Only NETCREATE and NETJOIN
  wait for the relay and use IN_PROGRESS (poll status bit 6, then read).

## Commands

| code | name | input | output |
|---|---|---|---|
| 0xA0 | NETSTATUS | - | 8 bytes: state, slot, members, ready mask, rtt/10 ms, frames buffered, msgs pending, last error |
| 0xA1 | NETCREATE | game WORD, build WORD, slots, bytes per slot, settings len (0..16), 16 settings bytes (fixed size) | room code (4 chars + 0x0D), slot (=0) |
| 0xA2 | NETJOIN | game WORD, build WORD, string code | 20 bytes: slot, slots, bytes per slot, settings len, 16 settings bytes |
| 0xA3 | NETLEAVE | - | - |
| 0xA4 | NETREADY | 1 byte (0/1) | seed WORD, start frame WORD (0xFFFF,0xFFFF while waiting) |
| 0xA5 | NETSEND | frame WORD, 4 input bytes (fixed size; `bytes per slot` used) | - |
| 0xA6 | NETPOLL | frame WORD | avail WORD, then `slots * bytes` bytes (valid when avail >= frame; else zeros) |
| 0xA7 | NETHASH | frame WORD, hash WORD | - |
| 0xA8 | NETMSG | to (slot or 0xFF = all), len (1..32), 32 bytes (fixed size) | - |
| 0xA9 | NETRECV | - | 34 bytes: from (0xFF = none), len, 32 bytes |

States (NETSTATUS byte 0): 0 NO_LINK (no WiFi / relay unreachable),
1 READY (linked, not in a room), 2 IN_ROOM (waiting for members/ready),
3 RUNNING, 4 DESYNC, 5 DROPPED (a member left or timed out), 6 SPECTATOR
(joined a full room; receives frames, sends nothing).

Errors (status byte 2 on ERROR): 6 build mismatch, 7 room unknown/full,
8 not in a room, 9 not linked, 10 bad parameter, 11 buffer full.

A card with the inbound ring (firmware with `netq/1`, below) that still
finds no room for a line from the relay does not drop it silently:
NETSTATUS then reads state 5 DROPPED with byte 7 (last error) 11, and the
card closes its socket. The game gives up as on any DROPPED (CONNECTION
LOST) at once, not after its 10 s timeout.

**The card's User-Agent.** The MZPico firmware names itself in the
WebSocket handshake: `User-Agent: MZPico/<firmware version> netq/1`
(`MZPico netq/1` in a build without a version). Firmware up to v0.6.0 sent
a bare `MZPico`. The token `netq/<n>` says how the card buffers what the
relay sends:

- `netq/1`: core 0 stores every line as it arrives, in a 4 KB ring (an
  input line as a 9-byte record, about 450 of them), without waiting for a
  Z80 command; an overflow is reported as above. The relay sends this card
  its input lines unpaced.
- No token (`MZPico`): 10 lines, emptied only by Z80 commands, the rest
  dropped. The relay paces its input lines (`input` in *Lasting rooms*).

Both relays (`relay/relay.py` `keeps_up`, mz-catalog `net.js` `keepsUpOf`)
skip pacing only for a User-Agent that starts with `MZPico` and has a
whitespace-separated token `netq/<n>`, n one to three digits and at least 1; anything else keeps the
pacing. A later firmware that changes this promise bumps n.

## Relay

Production: a Durable Object per room in the relay's own Worker,
`mz-relay` (mz-catalog `workers/site/net.js`, class `NetRoom`; its own
Worker since #115, so that a deploy of the catalog site drops no match),
which the mzpico.com site Worker (`/net`, `/net/rooms`) and the
api.mzpico.com shim (`/net`) hand requests to unchanged through a service
binding;
`wss://mzpico.com/net` for the browser emulator, `ws://api.mzpico.com/net`
for the Pico W (plain-HTTP host). Because a socket is handed to its room's
object at upgrade time, the URL names the room: `/net?game=<id>&create=1`
(the Worker picks a free code) or `/net?game=<id>&code=<ABCD>`; the first
message must be the matching create/join. Rooms idle for 10 minutes or left
by everyone are deleted. The reference relay `relay/relay.py` (FastAPI)
ignores the query string, so clients written for the URL scheme work on both.
One socket per device. JSON frames:

```
-> {"op":"create","game":G,"build":B,"slots":S,"bytes":N,"settings":"<hex>"}
<- {"op":"room","code":"ABCD","slot":0}
-> {"op":"join","game":G,"build":B,"code":"ABCD"}
<- {"op":"room","code":"ABCD","slot":1,"slots":S,"bytes":N,"settings":"<hex>"}
<- {"op":"members","count":2,"ready":3}          (broadcast on change)
-> {"op":"ready","ready":1}
<- {"op":"start","seed":12345,"frame":0,"mask":3} (broadcast when all ready; mask = slots taking part)
-> {"op":"input","frame":F,"data":"<hex>"}
<- {"op":"input","frame":F,"slot":s,"data":"<hex>"}   (relayed to the others)
-> {"op":"hash","frame":F,"hash":H}
<- {"op":"desync","frame":F}
-> {"op":"msg","to":s|-1,"data":"<hex>"}
<- {"op":"msg","from":s,"data":"<hex>"}
-> {"op":"leave"}   <- {"op":"dropped","slot":s}
<- {"op":"error","code":6..11,"text":"..."}
```

**Which machine** (`&pf=<id>` in the URL, optional): the machine's name for
the production relay's statistics, the id of its port in the catalog (`c64`,
`amiga`, `atari-xl`, `atari-st`, `amstrad-cpc`, `pc-dos`, `zx-spectrum-48k`,
`element-zx-128k`, `zx-spectrum-next`, `browser`, `picopad`, `bbc-master`, `apple2`, `msx`). It changes nothing in a game; the production
relay counts an unknown id as if there were none, and `relay/relay.py` ignores
it. `NET_PLATFORM` in a platform's `plat_config.h` sets it. The 128K build
sets `NET_PLATFORM_AT` instead, which takes precedence: the game reads the
`&pf=<id>` that its bank 6 driver wrote at that address
(`platform/zx/bank6.c`, `bank6_present`): `element-zx-128k` or
`zx-spectrum-next`, as the driver finds, none in the Spectranet test
variant; the names are changed there. The MZ-800 needs
none, because the MZPico firmware makes the connection and names itself.

Rooms die 10 minutes after their last message (a host may wait a while). Codes are 4 letters from a
24-letter alphabet without I/O. A room is bound to (game, build).

**Binary input lines** (`&bin=1` in the URL; both relays since
2026-10-19): the per-frame input lines go as binary WebSocket messages,
about 7 bytes instead of about 50, which matters on a slow link (the Atari's
FujiNet on SIO, the 128K Spectrum's ESP-01 at 115,200 baud) and saves the
Z80 machines parsing JSON every frame; every other message stays JSON, and JSON clients in
the same room see nothing different:

```
-> [frame lo, frame hi, data (N bytes)]
<- [slot, frame lo, frame hi, data (N bytes)]
```

Both relays (`relay/relay.py`, mz-catalog `workers/site/net.js`) translate
between the two; `relay/test_relay.py` checks a mixed room. In BomberNet every
machine with the software network device (`c/common/netdev_soft.c`,
`c/common/ws.c` or the browser's `ws_web.c`) asks for it, and has no JSON input
lines since 0.4.0 (#130): the Spectrums, the CPC, the MSX, the Atari, the C64, the
Apple II, the BBC Master, the PC, the Amiga, the ST, the Picopad and the browser. The MZ-800 (`netdev_card.c`: the
card holds the WebSocket and its input-line rule) stays on JSON lines; the two kinds play in one room.

### Measured: JSON against binary lines (2026-10-19)

Two machines, 300 frames of a busy match (the recordings dm2 and dm4:
2 players 1+1, 4 players 2+2), tones off, through the local relay; all
hashes equal. CPU time per frame in ms, median; the frame is 60 ms.
Network work is `input_poll` to `update_bombs` (sending ours, receiving and
storing the others'); the whole frame is the flush to the next frame sync
(median / 90th percentile, frames over 60 ms in brackets). Spectrums:
`tools/lockstep_zx.py` (3.5 MHz); CPC and MZ-800: the same measurement in
copies of `tools/lockstep_cpc.py` (a plain 4 MHz Z80; a real CPC about
20 % more) and `tools/lockstep_test.py` (the MZ only walking, not the
recordings).

| Network work | JSON 2 | JSON 4 | binary 2 | binary 4 |
|---|---|---|---|---|
| ZX48, Spectranet | 8.1 | 8.5 | 6.1 | 6.6 |
| ZX128, Spectranet | 10.6 | 11.1 | 7.9 | 8.5 |
| ZX128, ESP-01 | 24.9 | 25.5 | 11.0 | 11.6 |
| CPC, M4 | 9.1 | 9.6 | 6.7 | 7.3 |
| MZ-800, card (JSON only) | 3.4 | 3.7 | | |

| Whole frame | JSON 2 | JSON 4 | binary 2 | binary 4 |
|---|---|---|---|---|
| ZX48 | 42.9 / 48.7 (4 %) | 48.1 / 62.3 (12 %) | 41.1 / 50.3 (2 %) | 46.2 / 61.0 (10 %) |
| ZX128, Spectranet | 45.6 / 51.3 (7 %) | 51.5 / 70.3 (20 %) | 43.1 / 48.7 (4 %) | 51.7 / 65.1 (13 %) |
| ZX128, ESP-01 | 59.6 / 66.9 (47 %) | 65.9 / 82.8 (94 %) | 46.2 / 52.9 (8 %) | 51.8 / 69.6 (15 %) |
| CPC | 40.1 / 47.7 (1 %) | 45.8 / 57.0 (6 %) | 37.8 / 42.2 (1 %) | 42.8 / 55.0 (2 %) |
| MZ-800 | 36.4 / 37.7 | 41.0 / 42.3 | | |

The Atari waits on SIO throughout, so the bus time adds to the frame.
`tools/build_atari.py --bench` in Altirra with `tools/atari/fakefn.atdevice`
(FujiNet's delays, its default high speed); the JSON sizes from the
Worker's lines (46 bytes out, 50 in per player) with
`CFLAGS_ATARI="-DBENCH_OUT=46 -DBENCH_IN2=50 -DBENCH_IN4=150"`. Here 4
players are 4 machines (3 lines in). The game's own work is the step 3
figure (`docs/port-atari-xl.md`) plus about 1 ms of network code:

| Atari XL + FujiNet | JSON 2 | JSON 4 | binary 2 | binary 4 |
|---|---|---|---|---|
| SIO a frame, average | 38.0 | 84.0 | 24.8 | 28.8 |
| of it our line out | 15.0 | 15.0 | 8.8 | 8.8 |
| game work | 38.2 | 41.6 | 38.2 | 41.6 |
| whole frame, estimated | about 76 | about 126 | about 63 | about 70 |

## Lasting rooms

A room that plays several matches in a row: the relay drives the lobby
(it sends the lines, the machine draws them and sends its keys back),
starts each match with a countdown, deals the slots anew for each match,
and marks a machine lost in a match **gone** so that the others play on.
The design and its reasons: `docs/rooms-design.md`. The reference relay
implements it (`relay/relay.py`, tested by `relay/test_rooms.py`), and so
does the production relay (mz-catalog's `workers/site/net-rooms.js`). Nothing changes on the devices: everything goes
over the commands above, the `room`/`msg`/`input` ops and the existing
card firmware.

### Room kinds

A room is **classic** until its creator sends HELLO (below) to the relay:
everything above applies to it unchanged, and clients that never send
HELLO (BomberNet 0.2.0 to 0.3.1) only ever see classic rooms. HELLO from
the creator, alone in the room it just created, makes the room
**lasting**. A HELLO from a joiner of a classic room is ignored (a new
client in an old room gets no lines and shows RELAY TOO OLD). An old client
meets a lasting room only by its code, and its build differs: error 6.

### Address 127: messages to and from the relay

`msg` with `to` 127 goes to the relay, which consumes it; an old relay finds
no member in slot 127 and drops it. The relay's messages come as `msg`
with `from` 127. NETMSG and NETRECV carry them as any other message
(`to`/`from` = 127). Data is hex, byte 0 the kind.

Up (machine to relay):

| kind | bytes | when |
|---|---|---|
| 0x80 IDLE | `80` | the heartbeat, every 64 lobby frames (about 4 s) if nothing else went up; always the exact line `{"op":"msg","to":127,"data":"80"}`. Answer: `{"op":"pong"}` |
| 0x81 HELLO | `81, version (1; 2 from #188's step 2: MENU wanted), local players 1..3, mode (0 co-op, 1 deathmatch), code[4], name[8]` | once, after `room`. A relay takes a version above its own as its own. `code`: the host's chosen code (ASCII), zeros for a random one; joiners send zeros. `name` (optional, from 0.4.0): the player's name, ASCII `A`-`Z` and `0`-`9`; blanks (`-`, as the game sends its entry, or 0) are dropped. A HELLO of 8 bytes, or a name with any other byte, or one the relay's filter blocks, is no name (see "Names") |
| 0x82 KEYS | `82, keys, received count`; lobby version 2: `82, keys, received count, number` (this KEYS' number: 1 for the first after the join, mod 256; MENU names the last one taken with a key pressed) | when the keys change, or when relay messages arrived since the last KEYS: once a lobby frame for the keys as read, and once more as soon as the frame's relay messages are taken, when any came (the acknowledgement the relay times). `keys`: bits 0x01 UP, 0x02 DOWN, 0x04 RIGHT, 0x08 LEFT, 0x10 SPACE/fire, 0x80 BREAK (only while FLAGS bit 0 is set). The count is the relay messages received since the join, mod 256 |
| 0x83 END | `83, frame lo, frame hi, hash lo, hash hi, then the game's bytes` | once, when the match is over on this machine. BomberNet: `mode, stage, 4 x (wins, score lo, score hi)`, 19 bytes in all |
| 0x84 FORFEIT | `84`; from 0.4.0 `84, 07, at lo, at hi, err` (BYE's layout, why 7) | BREAK in a match: this machine's players drop out |
| 0x85 BYE | `85, why, at lo, at hi, err` | from 0.4.0: why this machine gave up a room or a match, or how it saw the relay end one; logged only (see "Diagnostics") |

Down (relay to machine):

| kind | bytes | meaning |
|---|---|---|
| 0x00 NOP | `00` | nothing to draw; counted and acknowledged (the relay samples the round trip with it) |
| 0x01 LINE | `01, row (bits 0-2) + 0x80 for highlight, up to 30 characters` | replaces lobby row 0..7; a shorter text leaves the rest of the row blank. Characters: `A`-`Z`, `0`-`9`, space and `-` |
| 0x02 SETUP | `02, mode, total players 1..4, table[4], delay 1..8` | the next match, right before `start`. `table`: one byte per player, `slot * 4 + local index`, 0xFF for none |
| 0x03 GO | `03, code[4]` | leave this room and join that code the normal way (the list room) |
| 0x04 FLAGS | `04, flags` | bit 0: BREAK goes to the relay as the KEYS bit 0x80 instead of leaving the room (the start countdown; the host while a removal is armed) |
| 0x05 MENU | `05, first rows, all rows, keys number` | from lobby version 2 (HELLO), to a machine whose UP and DOWN move the highlight: the host in its lobby (MODE, the other machines, LISTED), a viewer of the list (the page's rooms). `first rows`: a bit a row (bit 0: row 0) for each entry's first row, where the highlight can go; `all rows`: every row of those entries (an entry is one row, or two: the list's rooms, the second right below the first). `keys number`: the number (KEYS' fourth byte) of the last KEYS with a key newly pressed that the relay has taken, 0 with no rows. Every KEYS with a key bit set that the KEYS before it did not have counts, whether the relay acts on it or not (UP at the top, a key in a countdown); a KEYS of 3 bytes has number 0. Sent **after** the lines, whenever one of the three changes (so once for every press of such a machine, with the KEYS that acknowledges it): so the lines a machine has when MENU comes hold every press up to that KEYS. 0, 0, 0: no key moves the highlight (a countdown, a match, a member that is not the host). The machine forgets MENU when it joins and when a match starts: the relay sends it again after a match. It counts as a relay message (the window, KEYS' count). **The machine's side**: at a press of UP or DOWN alone it moves the highlight itself, from the lowest highlighted row among `first rows` to the next entry that way (DOWN first if both), and shows it there until a MENU comes whose `keys number` has reached that press's KEYS (compared mod 256), or one with no rows. A press it cannot follow (no entry further that way: the menu's end, the list's next page; LEFT, RIGHT, SPACE, BREAK) it leaves to the relay, and every press after it too until that one is counted. In the list (entries of two rows) such a press also ends the showing of its own highlight at once: the page may turn. A count that never comes (250 lobby frames) ends it too. A version 1 machine never gets MENU and waits for the lines |

LINEs and FLAGS go only to members in the lobby, never to a machine in a
match (it does not read them then). Nothing goes to a list viewer after GO.

**The window.** The card queues at most 4 messages and drops the rest, so
the relay keeps at most 4 of its messages unacknowledged per member: it
sends while `sent - acked < 4`, KEYS' received count acknowledges, and a
count above what was sent is ignored. Counts start at 0 on every join; a
game drains its message queue after every leave, so lines from the previous
room are never counted. A lasting room refuses member-to-member `msg`s with
error 10. The first screen (8 rows) takes two windows. The relay sends 4
NOPs, one at a time, after a member's HELLO, and samples the round trip
from each NOP to the KEYS that acknowledges it (not from lines: a burst of
them is slower on a slow link than a match's input). A FLAGS still
waiting for room in the window gives way to the next one, and at most 8
relay messages wait per member.

**Keys.** The relay acts on key edges only, and while 0x80 is set it ignores
SPACE (on the Spectrum BREAK is CAPS SHIFT + SPACE), so a BREAK held across a
cancel never restarts the countdown. In the lobby the host's SPACE starts
(2 or more players), UP and DOWN move its cursor, LEFT and RIGHT change the
cursor's row (see below). BREAK while FLAGS is off is the machine's own: it
leaves the room. Any key clears AWAY.

### Ops in a lasting room

| op | in a lasting room |
|---|---|
| `create` | as above (new clients send `slots` 4, `bytes` 4, empty `settings`); the room is classic until HELLO |
| `join` | a fifth present member gets error 7. Joining while a match runs is allowed: the member waits in the lobby |
| `room` | also sent by the relay **outside create and join**, to put a device back into IN_ROOM: to every player at the end of a match, to a forfeiter at once, and before a start to a member whose slot changes. Always every field: `{"op":"room","code":C,"slot":s,"slots":4,"bytes":4,"settings":""}`. A device takes it as state IN_ROOM, start and frames cleared, the new slot, the messages kept |
| `ready` | ignored |
| `members` | `{"op":"members","count":n,"ready":0}` on joins and leaves and at the end of a match |
| `start` | at the end of the countdown, to the match's roster only: a new `seed`, `frame` 0, `mask` = the roster's slots |
| `input` | relayed only to the roster members still in the match; the relay also writes the gone marker. A frame more than 16 past the member's highest so far, or above 65535, is refused (error 10): a machine sends its frames one after another, so a jump is a fault. (The devices hold 32 frames from the one they deal next: a peer's keys come at most twice the input delay + 1 past it, 17 frames at delay 8; netdev_soft.c held 16 until 0.4.0, and at delay 8 a peer's frame F + 16 took frame F's place, a desync). To an MZ-800 on a JSON-lines connection (the MZPico card, or an emulated one) the relay paces the others' lines: it sends frame F only once that machine deals frame F - 9, - 4 or - 3 in a room of 2, 3 or 4 machines, so that at most 9 lines are unread when it goes quiet (the frame it deals: its own highest frame less the delay it follows, the host's delay byte, counted only from a step that sent a frame: after the delay goes down a step sends none, and the estimate stays a frame behind until one does; after 3 s of its silence with lines held for frames up to its own highest, those). The card's firmware up to v0.6.0 buffers only 10 lines and drops more while the MZ draws a stage, and two browsers ahead of it filled that buffer at a match's start: a frame was lost and the match froze). A card whose User-Agent carries the token `netq/1` is not paced (see *The card's User-Agent*) |
| `dropped` | only to a member the relay removes (its own slot: silent, lost, a missing END), and `slot: -1` to everyone when the room closes (idle) |
| `hash` | as today among the players, for a frame the member has sent input for and within the last 256 frames hashed; others are ignored |
| `desync` | to the players, once every machine still playing has sent its hash of that frame, or 1 s after the first difference (relay.py: at its next event or tick after that, about 1-2 s); an END or the END wait's deadline meanwhile ends it as the desync, never with a score; then the room goes back to the lobby. The relay reports it, to name the machine: relay.py prints a line (`room ABCD: DESYNC match 2 frame 48 delay 4 (lobby 6) \| slot 0 mz-800 "MZPico netq/1" lockstep 1a2b (prev 32: 0c0d) \| ... \| odd slot 1 zx-spectrum-48k`), the production relay tallies it (`net-desync`: the odd platform and the frame's bucket; `net-desync-mix`: the platforms) and keeps it in its table `net_desyncs` (the last 200). The odd slot is the only one whose hash differs from all the others, which agree, named only when every machine still playing has sent its hash (else `none (n missing)`): none with two machines. With it goes a replay record of the match (relay.py: a second line, `room ABCD: DESYNC replay {...}`; the production relay: the report's `replay`, `null` after a reload during the match): the seed, the SETUP, every slot's input bytes as the relay passed them on, gone markers included, for the first 128 frames, the gone events and every machine's hashes; `tools/desync_replay.py` runs the match offline from it and says which hash is the right one |
| `pong` | the answer to IDLE: `{"op":"pong"}`. The software device (`netdev_soft.c`) takes the third IDLE since the relay's last line, two heartbeats unanswered, as the link lost (#120): the lobby shows ROOM CLOSED OR CONNECTION LOST |

### Diagnostics

From 0.4.0 a machine tells the relay why it gave up a room or a match, so
that a failure on a real machine (a stall, a lost link) can be told from the
relay's side. It is a message to address 127 (above), so every device sends
it, the MZPico card included (NETMSG, no firmware change), and every relay
takes it safely: relay.py (rc5 and older 0.4.0 builds) and the production
relay ignore an unknown kind in `up()`, and a FORFEIT's extra bytes; the
classic rooms (0.3.1's relay) send a `msg` to 127 to nobody. A relay never
acts on it: it checks its length, logs it and attaches it to its records of
the match. Where the link is dead it arrives nowhere, which is fine. After a
BYE the software device leaves the room with the close alone, the `leave`
line left out (netdev_soft.c): a link that may be dead costs one send, as
the leave alone did, and every relay takes the close as the leave (relay.py:
the session's end removes the member, as `leave` does; the Worker: the
lasting room's `close` removes it, a classic room's clean close is "left").
The card sends its leave as before (its NETLEAVE does not wait). The
machines keep no figures of a match (no counters, nothing per frame): how a
match went is the relay's to measure from what it sees.

**BYE** `85, why, at lo, at hi, err` (5 bytes; a longer one: the rest
ignored, a shorter one: no BYE). FORFEIT has the same layout with why 7.

| why | name in the log | sent | the machine shows |
|---|---|---|---|
| 2 | `relay-ended` | the relay ended the match (the device is back IN_ROOM: NO INPUT, NOBODY LEFT); it stays | the lobby |
| 4 | `desync` | the relay's `desync`; it stays | the lobby |
| 5 | `dropped` | in a match the device's state is DROPPED: the relay's `dropped` (the stall rule, a full hold), or the software device's link closed; then it leaves | CONNECTION LOST |
| 7 | `forfeit` | BREAK in a match (as FORFEIT); it stays | the lobby |
| 9 | `silence` | no frame for 10 s in a match; then it leaves | CONNECTION LOST |
| 10 | `net-error` | a NET command failed in a match (`err`: its code); then it leaves | CONNECTION LOST |
| 0x11 | `relay-too-old` | no word from the relay in 3 s after HELLO; it leaves | RELAY TOO OLD |
| 0x12 | `deaf-break` | BREAK in a countdown with nothing from the relay for 170 lobby frames (LB_DEAF); it leaves | the title |
| 0x15 | `lobby-lost` | in the lobby the device's state is DROPPED: on the software device the dead-link check (two heartbeats unanswered, #120); the relay's own `dropped` closes the link, so a BYE that arrives is that check (or a card's own drop) | ROOM CLOSED OR CONNECTION LOST |

None is sent when the device itself reports NO LINK, in a match (net_abort
8, CONNECTION LOST) or in the lobby (error 9, NO CONNECTION): nothing would carry
it, and a send there could only wait. The why of a match is the game's
`net_abort` (core/game.h); the lobby's are 10h..1Fh. `at`: in a match the frame it was at (frames simulated, agreed),
in the lobby (10h..1Fh) the lobby frames since the relay's last message (up
to 255). `err`: the failed command's code (why 10), else the device's last
error code (`net_status`: on the software device the relay's last `error`
code, kept from earlier). A join that fails sends nothing: there is no room.

**relay.py's log** (always, not only with `RELAY_TRACE`):

- `room ABCD: BYE match 2 slot 1 zx-spectrum-48k "BomberNet" silence (9) at frame 1234 err 0`; `(over)` after the
  match number when the match has ended; `BYE in the lobby slot 0 ... lobby-lost (21) heard 170 frames ago err 0`;
  `room LIST: BYE in the list room ...`;
- the match's summary as it ends (back to the lobby, or the room emptied: `EVERYBODY LEFT`):
  `room ABCD: MATCH 2 PLAYER 1 WINS THE MATCH after 81.3 s delay 4 (lobby 6) | slot 0 mz-800 "tcp" paced
  end highest 1355 | slot 1 element-zx-128k "BomberNet" gone stall from frame 1200 highest 1199, bye
  dropped (5) at frame 1201 err 8`; each roster member: how it left (end, gone and why, no end), the highest frame
  it sent, and its BYE of this match if one came.

A machine lost to the stall rule or a full hold (`dropped`) leaves the room
at once, but relay.py closes its connection only `RELAY_BYE_WAIT_S` (2 s)
later, and takes only a BYE from it meanwhile: the relay's `dropped` reaches
a machine that was merely slow, and its BYE (`dropped`, with `at` and `err`)
comes back; closed at once, it would arrive nowhere.

**The production relay** (mz-catalog's `net-rooms.js`, `net-list.js`) does
the same: a BYE is checked, logged and never acted on; a FORFEIT's extra
bytes are logged the same way, besides the forfeit itself. A BYE is tallied (`net-bye`: the why's name and the platform)
and kept in the match's record (`net_matches`), and in a stall's row
(`net_stalls`) when it comes before the socket closes. A match's record
waits 3 s for the BYEs that follow its end; a later one is only logged and
tallied, one in the list room only logged. A member lost to the stall rule has its socket
closed `RELAY_BYE_WAIT_S` (2 s) later, so its BYE still comes.

Members are keyed by connection, not by slot: two members can hold the same
slot number (one sitting out with its lobby slot, one dealt that slot for
the match). A joiner takes the lowest slot no present member holds.

### The lobby, the countdown and sitting out

The **host** is the present member that joined first; when it leaves, the
next in join order is host. The host may start once the lobby holds 2 or
more players (the members' local players; AWAY members' do not count),
two on one machine included. The host's lobby is a menu, as the title is:

- SPACE starts **when pressed**. Only a SPACE pressed in this lobby counts:
  one held from a match or across a BREAK starts nothing. While a removal
  is armed SPACE only disarms it.
- UP and DOWN move a cursor, a highlighted row, over MODE (row 0), the
  other members' rows and LISTED (row 6; a permanent room has none); it
  stops at either end. The cursor starts on MODE and goes back there after
  each match; the host's own row is not highlighted (nor in the countdown
  or a match, where the cursor stays as it was).
- LEFT or RIGHT on MODE changes the mode, on LISTED switches LISTED, on a
  member arms its removal (see "Removing a machine").

A KEYS with SPACE and a direction both new starts (SPACE first). Then:

1. **Countdown.** FLAGS (bit 0) goes to every member present, who are the
   **eligible** ones. The count starts once all of them have acknowledged
   FLAGS, or after 2 s at most, and lasts `RELAY_COUNTDOWN_S` (4 s), the
   lines counting down (`MATCH STARTS IN 4`, `PRESS BREAK TO SIT OUT`; the
   host reads `BREAK CANCELS`). Members joining during it get no FLAGS and
   play from the next match.
2. **Sitting out.** An eligible member's BREAK marks it sitting out this
   match; a second BREAK undoes it.
3. **Cancelling.** The host's BREAK, the host leaving, or fewer than 2
   players at the end among the eligible members neither sitting out nor
   AWAY (`NOT ENOUGH PLAYERS`). FLAGS goes off.
4. **The start.** FLAGS goes off. The players are put in **seat order**,
   the host first and the others in join order, and seated in it, each
   member's local players in turn, up to 4 (a member left without a seat
   watches): PLAYER 1 is the host's. Slot 0, the slot whose machine decides
   the input delay in the match (`c/core/netplay.c`), goes to the first
   seated machine that can adapt it, and the others get 1 and up in seat
   order (a `room` to each whose slot changes): a Spectrum
   (`PLAT_NET_NO_ADAPT`: the 48K, 128K and Next keep the lobby's delay as
   the deciding machine) gets slot 0 only when no machine can adapt (#127). The **roster** (member,
   slot) is fixed; SETUP goes to each roster member (waiting for room in
   its window, 2 s at most: a member whose window stays full is lost at
   frame 0), then `start`.

The match delay in SETUP: with `r1` and `r2` the two largest per-member
round trips of the roster, `ceil((r1 + r2) / 2 / 60 ms)`, clamped to 1..8;
a one-machine match `ceil(r1 / 60 ms)`. A member's figure is the largest of its newest 4
NOP samples (4 NOPs after its HELLO and again after each match; a NOP on
its way when a match starts is not sampled, and a sample counts as 2 s at most); one
with no sample yet counts as 180 ms, the default delay 3.

**AWAY** (BomberNet). A seated roster member whose player bytes (bytes 0-2
of its slot) were all zero through a whole match that ended with agreeing
ENDs is **AWAY** in the lobby: its row says AWAY, it sits the next match out
by itself, and its players do not count for a start. Any KEYS with a key
set clears it, the countdown included. Forfeiters, gone members and
seatless watchers are never AWAY.

**Removing a machine.** In the lobby (the room's state, not only the
host's), with the host's cursor on another member's row (row 4 reads
`LEFT OR RIGHT TO REMOVE` when it is free):

- LEFT or RIGHT arms the removal: the row reads `REMOVE`, rows 5 to 7 read
  `REMOVE MACHINE n`, `LEFT OR RIGHT AGAIN - YES`, `UP DOWN OR SPACE - NO`,
  and FLAGS (bit 0) goes to the host, so its BREAK comes as a KEYS bit.
  UP or DOWN (moving on), SPACE, BREAK, or that member leaving disarm it,
  and FLAGS goes off. The pass of a permanent room's host disarms it too.
- A second LEFT or RIGHT removes it, and FLAGS goes off; the cursor stays
  on the row, then the next member's, unarmed. It counts only 250 ms or
  more after the arm and once the host's KEYS has acknowledged every
  message that drew it (the FLAGS, then the REMOVE lines, which may wait
  for room in the window); a sooner one only arms. A member leaving with the
  cursor on it leaves the cursor at that place (MODE when no other member is
  left), and LEFT or RIGHT do nothing until the host has acknowledged that
  drawing too, 250 ms at least. Its rows 5 to 7 change to
  `THE HOST REMOVED THIS MACHINE` (as far as its window takes them), it is
  out of the room at once (its players leave the roster; the others get
  `members`), and 2 s later it gets `{"op":"dropped","slot":s,"reason":"removed"}`
  and its connection closes. The game shows `ROOM CLOSED` / `OR CONNECTION
  LOST`, then the title.
- For `RELAY_REMOVED_S` (60 s) a join to that room from the removed
  member's address (IPv6: its /64) gets error 7 `removed by the host`,
  which the game shows as `ROOM NOT FOUND OR FULL`. The block is the room's
  own; other rooms, and creating one, stay open to it.

Only KEYS bits the game already sends are used, so the feature needs no new
build. The host's lobby shows `DOWN TO A MACHINE TO REMOVE` on row 4 while
2 or 3 machines are in and its cursor is not on one (a full room has no free
row). When the host leaves,
the next host may remove in turn.

### The gone marker

A roster member is **lost** when its socket closes, when it sends FORFEIT
(the relay answers with `room` at once and sends it no more input lines),
or by the stall rule below (the relay sends it `dropped` with its slot and
closes the socket). From then on the relay ignores its `input`, `hash` and
END, but not its KEYS and IDLE, and writes its slot's **marker** from frame
F = 1 + the highest frame forwarded for it (that highest starts at -1, so a
member that sent nothing gets F = 0): at once for every frame up to the
highest any other roster member has sent, then for each new frame as soon as
any other member sends input for it (at most 16 at a time: the rest follow
with the next inputs: one line with a huge frame number must not cost the relay that many markers). Each frame of each slot is written
once, so every machine assembles the same vector. The markers continue
through ENDING, until the room is back in the lobby.

The marker is the slot's `bytes` bytes, all 0xFF; a game must never send
that value itself (BomberNet's player bytes are at most 0x1F, its last byte
`0x80 | ...` with bit 3 clear, or a delay 1..8):

| wire | marker |
|---|---|
| JSON | `{"op":"input","frame":F,"slot":s,"data":"ffffffff"}`, in the usual field order |
| binary (`&bin=1`) | `[s, F lo, F hi, ff, ff, ff, ff]` |
| card | NETPOLL returns `ff ff ff ff` in slot s's bytes |

**BomberNet and the marker** (since `BUILD_ID` 0x0800). The game tests the
last byte of each seated slot for 0xFF in agreed frames only (the
lockstep's deal; a run-ahead machine's agreed frames, never its guesses).
The first time it sees it, each player of that slot gets input
`INPUT_NONE` (in the hashed record), no lives, and its death starts,
without kill credit; from then on its keys are 0. The next stage or round
leaves it out, and a deathmatch with one player left ends at the next
round's start with that player's win (none left: no box). The host's
delay adjustment skips a slot with the marker, and the joiners ignore a
gone host's byte (0xFF is above the delay's 8).

**The stall rule.** Among the **active** roster members (not gone, no END
yet), one is lost when (a) its highest frame sent is the lowest, and
strictly below the highest, and (b) every active member ahead of it has
sent nothing for `RELAY_GONE_S` (6 s). It is evaluated on one snapshot per
check: every member at the lowest frame that meets both is marked in that
check, and nothing more. After each gone decision, and at `start`, every
roster member's last-seen time is reset. So two healthy machines a frame
apart are never marked (only the lowest is a candidate, and only while
everyone ahead of it is stalled), a stretch without input on every machine
(a co-op stage clear) marks nobody as long as the skew between the machines
stays under the limit, and a stall of everyone marks nobody. The relay
decides within 6 to 7 s (the reference relay checks once a second); the
machines give up after their own 10 s.

**A stall's report.** Each member lost as a stall is reported, like a
desync, to tell why it went quiet: the plain rule above (`stall`), a paced
card's held lines past their limit (`overflow`), a window still full at
the start (`start`, before frame 0), no END by ENDING's deadline (`no end`), the slow member (`slow`, below).
relay.py prints one line (`room ABCD: STALL stall match 2 frame 48 (low 45)
slot 1 zx-spectrum-128k at 41 delay 4 (lobby 6) | slot 0 mz-800 "MZPico"
paced frame 48 msg 120 ms input 130 ms held 3 | slot 1 ... lost`); the
production relay logs it and keeps it in its table `net_stalls` (the last
200): the room, the match, the variant, the frame the others reached (their
highest, and lowest), the lost slot and its platform, the delay (and the
lobby's), and per roster member its platform, User-Agent family, paced /
run-ahead / lockstep, its highest frame, the ms since its last message
(any, IDLE included) and since its last input (none yet: `-`, `null`), gone,
ended, and for a paced member its held lines. Written only on a stall,
never per input.

**The slow member** (#118). A member that has been the sole slowest (the
only one at the lowest highest frame, behind the others) for
`RELAY_SLOW_S` (20 s) while the match ran below a quarter of its pace (the
highest frame moved less than a quarter of 20 s / 60 ms) is lost as a stall
(`slow`): a browser tab in the background sends a frame a second or so and
is never silent long enough for the plain rule.

**The frame limit** (#119). `net_frame` is 16 bits and the relays refuse
frames above 65535; a match whose highest frame reaches 65400 (about 65
minutes) goes back to the lobby as `TIME LIMIT - MATCH VOID` (the relay has
no END to score it).

### The end of a match

- **ENDING** begins at the first END. Inputs and markers keep flowing. The
  relay waits `RELAY_END_S` (10 s) at most for END from every roster member
  that is not gone; a straggler is lost and closed. A member that leaves
  after its END is not gone: its END counts.
- The ENDs' frame and hash must agree; then the scores are added, otherwise
  `RESULTS DIFFER - NO SCORE`. BomberNet: in a deathmatch the win goes first
  to the player with 3 rounds; only when nobody has them, to the only
  seated player not gone (gone before the end: an opponent leaving is a
  win). Co-op: the best score per local player.
- Back to the lobby: `room` to each player, `members`, then the lines.
- **Without a score**, also back to the lobby: a `desync` (`DESYNC - MATCH
  VOID`), no seated roster member left that is not gone, and no input from
  anyone for `RELAY_STALL_S` (60 s).
- A lobby member silent (no message, no IDLE) for `RELAY_SILENT_S` (30 s)
  is removed with `dropped`; for a member back from a match, counted from
  its return to the lobby. A lobby with no join, leave, key or match for
  `RELAY_IDLE_S` (10 minutes) warns a minute before (`ROOM CLOSES IN 1 MIN`)
  and then closes: `dropped` -1 to everyone. A room whose last member leaves
  is deleted.

### The list room and reserved codes

Real room codes use only `ABCDEFGHJKLMNPQRSTUVWXYZ`. A code with I or O is
reserved for the relay: **LIST** is the list room, any other gets error 7
(not counted as a failed join).

A join to LIST (any build) answers `{"op":"room","code":"LIST","slot":0,
"slots":4,"bytes":4,"settings":""}`; the client sends HELLO and runs its
lobby loop. Each viewer gets its own view: row 0 `OPEN ROOMS` and `PAGE n
OF m`, rows 1-6 the rooms, 3 to a page and two lines each (both lines of
the selected one highlighted), row 7 `SPACE JOIN  BREAK LEAVE` (`NO OPEN
ROOMS - HOST ONE` when there are none). A room's first line: its code (the
alias if one was chosen), DM or CO, the players, WAIT or PLAY. Its second:
its members, each by its player's name and its machine, or the machine
alone, the machines abbreviated (MZ800, ZX48, ZX128, NEXT, CPC, ATARI, C64,
AMIGA, ST, PC, WEB, PPAD, BBC, APPLE, MSX), as many whole members as fit in 30 columns, then
`n MORE` for the rest:

```
ANNA  DM  2P  WAIT
  MZ800  ZX48
KQZT  DM  3P  WAIT
  ANNA ZX48  BOB MZ800  CPC
BUKC  DM  3P  WAIT
  ABCDEFGH ZX48  2 MORE
```

Listed: lasting rooms with LISTED on, of the viewer's game and build, with
fewer than 4 machines and fewer than 4 players. UP and DOWN move by room (past a
page's end to the next page), LEFT and RIGHT turn pages, SPACE sends GO
with the room's real code, after which the viewer gets nothing more. The
list is read at HELLO and every `RELAY_LIST_S` (10 s), and only changed rows
are sent. A room that filled up meanwhile refuses the join with error 7.

### Names

HELLO may carry the player's name (bytes 8..15). The relay keeps it for the
member when, its blanks (`-` or 0) dropped (`AN-A` is ANA), it is 1 to 8
characters of `A`-`Z` and `0`-`9` and its filter does not block it;
anything else is no name. The filter (`relay/names.json`, the same file as
mz-catalog's `workers/site/net-names.json`) blocks a name holding a raw
code (1488, HH88). Then it looks at four forms of the name: as typed, with
the digits 0 1 3 4 5 7 8 9 read as O I E A S T B G, and that with every run
of two or more, and of three or more, of a letter cut to one. In each form
every listed stem found must lie wholly inside an allowed word found there
(SCUNTHORPE, MESZAROS, SPEEDO; the allowed words put in the same form), or
the name is blocked. It is best effort; names are self-chosen and
unverified.

A name shows in the lobby's member row, before the machine's abbreviation,
`1 ANNA     MZ800` (no name: `1 MZ-800`, as before), in the result line
after a deathmatch, `ANNA WINS THE MATCH` (`ANNA 2` for the second player
at a machine of two or three; no name: `PLAYER 1`), and in the list room's
rows. The production relay also lists them in `GET /net/rooms` as `names`,
in member order, `""` for none. They are not shown in a match.

### Chosen codes and private rooms

HELLO's code from the creator is granted as the room's **alias** when it is
within the alphabet, no live room has that code (classic rooms included)
and no live alias of the same game holds it; otherwise the room keeps its
random code and the host's row 0 reads `ANNA TAKEN - ROOM KQZT`. A join
looks the code up as a room first, then as an alias; the `room` reply
carries the real code. A random code is never a live alias. The alias goes
with its room. A room with LISTED off is in no list: with a chosen code it is
a private room.

**Failed joins.** A join to a code that is neither a live room nor a live
alias counts against the address (IPv4, or the IPv6 /64). Past
`RELAY_JOIN_FAILS` (30) in `RELAY_JOIN_WINDOW_S` (10 minutes), every join
from that address gets error 7 (`too many unknown codes`), a correct code
or a live alias too, before any lookup, so that the answer tells nothing
about the code. The refused joins do not count: the block ends when the
window has moved on and fewer than `RELAY_JOIN_FAILS` failures are left in
it. A create and a join to LIST are allowed throughout. A chosen code in
HELLO obeys the limit too, as its answer tells whether a code is live:
every claim of a code within the alphabet, granted or not, counts as one
attempt in the same count, and from a blocked address every chosen code
is refused (TAKEN) before any lookup (not counted, as a refused join).

**A match's record.** relay.py prints one line at each match's end
(`room ABCD: MATCH RECORD {...}`); the production relay logs it and keeps it in its
table `net_matches` (the last 2000): the room, the match number, its start,
length and frames, the mode, how it ended (`finished`, `forfeit`, `lost`,
`results differ`, `desync`, `nobody left`, `timed out`, `frame limit`), the
delay it started at and the one it ended at, the winner as the relay knows
it, what the END said (stage, per seat wins and score), and per member in
seat order its platform, User-Agent family, mode, the name it chose, its
seats, highest frame and how it left (`played`, `ended`, `forfeit`,
`lost: <why>`, with its connection's close code and reason). A member whose
connection closes in a match is lost as `closed <code>` (1000 on purpose,
1006 the link dropped without a Close, 1008 past a limit) or `link lost` (no
code). No addresses.

**Limits** (#117, #121). A connection's messages have a budget,
`RELAY_MSG_RATE` (60) a second sustained with bursts of `RELAY_MSG_BURST`
(600); a real match sends about 17.5 a second per machine (4 machines at
60 ms frames: 21 in the busiest second, 175 in the busiest 10 s). Past it,
and when a connection has not sent `create` or `join`, or a lasting room's
member HELLO, `RELAY_HELLO_S` (10 s) after it connected, the relay closes it
with 1008 (a member leaves its room as one whose connection closed).
`RELAY_CREATES` (30) creates per address in `RELAY_CREATE_WINDOW_S` (10
minutes); the next gets error 7 (`too many rooms`). The production relay
also stops its optional D1 writes (its tallies and records) for the rest of
the UTC day once the account has written `RELAY_D1_BUDGET` (80,000) of the
free plan's 100,000 rows that day.

### Permanent rooms

`RELAY_PERMANENT` (default `PLAY,CZSK`) names rooms that are always listed,
for BomberNet (game id 0x424E) only. No random code and no chosen code is
one of them (a host's HELLO choosing one gets TAKEN). A `join` to an empty
one makes it a lasting room of the joiner's build with the joiner as host
(slot 0; its HELLO's mode is the room's); then it is a lasting room like any
other, except that the host's cursor has no LISTED row. Only the
build `RELAY_PERMANENT_BUILD` may join one (another gets error 6, empty
room or not), and the lists show them to that build only. A host that
uses up its host time, `RELAY_PERMANENT_HOST_S` (120 s, counted only while
2 or more machines are in, in the lobby or a countdown but not in a match;
never passed in a countdown, but at its cancel; afresh at the room's making, a host
change and the end of a match another machine played and the host did not forfeit (a
forfeit costs the removal's 30 s); each removal costs `RELAY_PERMANENT_REMOVE_PENALTY_S`,
30 s) passes the role to the next in join order and goes last itself; row 5
says `<NAME> IS HOST NOW` (or `MACHINE 1 IS HOST NOW`). Not while a removal
is armed, for `RELAY_PERMANENT_HOLD_S` (10 s) at most. When its
last member leaves, or it closes idle, it is gone; the next join makes it
again. The list room shows them first: an empty one as
`PLAY  EMPTY` over `  JOIN TO HOST`, one in use as its usual two lines, full
or not (`PLAY  DM  4P  FULL`). In a permanent room a lobby member with no key for
`RELAY_IDLE_S` leaves (`dropped`, reason `idle`), its last minute with the
idle warning on its row 5 (#121); its time counts from its join, its last
key and the end of the last match.
both only to viewers of `RELAY_PERMANENT_BUILD`. In GET `/net/rooms` an empty
one has `"state": "empty"`, `"build"` that build, no machines.

### Relay settings

Environment variables for `relay.py` (Worker `vars` for `net.js`):

| setting | default | what |
|---|---|---|
| `RELAY_GONE_S` | 6 | the stall that makes the lowest member gone |
| `RELAY_END_S` | 10 | ENDING's wait |
| `RELAY_STALL_S` | 60 | RUNNING without input, back to the lobby |
| `RELAY_SILENT_S` | 30 | a silent lobby member or list viewer, removed |
| `RELAY_IDLE_S` | 600 | idle close; the warning comes 60 s before (half the time when shorter) |
| `RELAY_COUNTDOWN_S` | 4 | the start countdown |
| `RELAY_LIST_S` | 10 | the list room's refresh |
| `RELAY_JOIN_FAILS` | 30 | failed unknown-code joins per address (IPv6: per /64) ... |
| `RELAY_JOIN_WINDOW_S` | 600 | ... in this window |
| `RELAY_REMOVED_S` | 60 | a machine the host removed may not join that room again for this long |
| `RELAY_PERMANENT` | `PLAY,CZSK` | the permanent rooms' codes, comma-separated (BomberNet's only; empty: none) |
| `RELAY_PERMANENT_BUILD` | 0x0801 | the only build the permanent rooms take (BomberNet's current `BUILD_ID`) |
| `RELAY_PERMANENT_HOST_S` | 120 | a permanent room's host that starts nothing this long with 2 machines in passes the role on |
| `RELAY_PERMANENT_REMOVE_PENALTY_S` | 30 | ... each machine it removes costs it this much |
| `RELAY_PERMANENT_HOLD_S` | 10 | ... nor while a removal is armed, for this long at most |
| `RELAY_MSG_RATE` | 60 | a connection's messages a second, sustained ... |
| `RELAY_MSG_BURST` | 600 | ... and in a burst; past them it is closed with 1008 |
| `RELAY_CREATES` | 30 | creates per address (IPv6: per /64) ... |
| `RELAY_CREATE_WINDOW_S` | 600 | ... in this window |
| `RELAY_HELLO_S` | 10 | a connection without `create` or `join`, or a member without HELLO, this long after connecting: closed with 1008 |
| `RELAY_SLOW_S` | 20 | the sole slowest this long, the match below a quarter of its pace: lost (`slow`) |
| `RELAY_FRAME_END` | 65400 | tests only: the frame at which a match is void |
| `RELAY_D1_BUDGET` | 80000 | production relay only: the account's D1 rows written today past which its optional writes stop |
| `RELAY_TICK_S` | 1 | `relay.py` only: how often its timers are checked |
| `RELAY_DELAY` | 0 | `relay.py` only, for tests: every lasting-room match at this input delay (1..8), not the measured one (0) |

Behind a proxy, `relay.py` counts failed joins against the client's address
as uvicorn gives it: uvicorn believes `X-Forwarded-For` only from the
addresses in `--forwarded-allow-ips` (or `FORWARDED_ALLOW_IPS`; default
127.0.0.1) and takes the header's rightmost address that is not one of them.
From any other peer the socket's address counts, whatever the header says.

## Frame budget

Parameter blobs have fixed sizes so the device can use a plain byte-count
parameter rule (the Unicard parser knows only bytes and strings).

Per game frame a lockstep client does NETSEND (cmd + 6 bytes) and NETPOLL
(cmd + 2 bytes, status, 2 + S*N bytes): for S=4, N=1 about 20 EXWAIT port
accesses, well under 0.1 ms.

## Lockstep recipe (what BomberNet does in phase 6)

Input delay D (2-3 frames). Before running frame F: NETSEND(F+D, local
input); NETPOLL(F) until avail >= F (stall with a "waiting" indicator
after a few polls; give up on DESYNC, DROPPED or no link in NETSTATUS, on
BREAK, or after 10 s with nothing: a link that dies silently, Wi-Fi lost
under a modem in passthrough, leaves the device and the relay waiting
for good); copy the S*N bytes into the game's per-frame input
vector; run the frame; every `hash_period` frames NETHASH(F, state_hash).
Local players on one machine occupy consecutive slots and send N bytes
each (one NETSEND per local slot; the relay keys inputs by socket + slot).

## Implementations

- Z80 client: BomberNet `c/common/netdev_card.c` over `c/platform/mz/uc_mz.c`; the interface the game sees is `c/core/netdev.h`.
- Reference relay: BomberNet `relay/relay.py` (WebSocket `/net` on 8765 and
  JSON lines on TCP 8766 for the native emulator), classic and lasting rooms
  (`relay/test_relay.py`, `relay/test_rooms.py`); production: Durable Object.
- Device: mz800emu `wasm` branch, `hw-generic/unicard/unimgr_net.c`
  (`[UNICARD] mzpico_mode = 1`, `net_relay = host:port`); Emscripten exports
  `mz_wasm_net_push(line)`, `mz_wasm_net_pop()`, `mz_wasm_net_link(1|0)` for
  the page's WebSocket. Verified 2026-09-11: two headless instances through
  the local relay via port I/O (`tools/nettest.py`).
- Firmware: MZPico firmware, `src/mz_devices/unicard_net.cpp`, over the
  WebSocket of the production relay.
- ZX Spectrum (BomberNet `c/common/netdev_soft.c`): the device runs on the
  machine itself over a WebSocket client and the Spectranet socket calls;
  talks to the same relay as the MZPico.
- Unicard (MZ-800 Unicard firmware, STM32 + Ethernet): `emu_NET.c`, the same
  device state over the JSON-lines TCP transport of `relay/relay.py` (run it
  with `RELAY_TCP_HOST=0.0.0.0`); relay address in `/unicard/network.cfg`
  (`NETRELAYADDR`, `NETRELAYPORT`, default 8766).
  The Unicard reaches only this TCP transport, not the WebSocket-only
  production relay on mzpico.com: it plays on a LAN or through a self-hosted
  `relay.py`, not against the browser player, until a TCP-to-WebSocket bridge
  or a WebSocket client in the STM32 firmware exists. Unicard support is
  maintained on the firmware side against this document; the game has no
  Unicard-specific path.

## Open points

- `NET` feature bit number in INFO: to be assigned by the firmware.
- Whether the Pico W can hold a WebSocket to mzpico.com through lwIP with
  the existing REST client, or a raw TCP framing is needed for the relay.
- Spectator slots are a relay-only feature; the device needs no change.
