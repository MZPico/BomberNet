# Lasting rooms: the design

Status: proposal for #41 (#42-#47), to be approved before any code. Nothing
here is implemented yet. The protocol it extends is `docs/net-protocol.md`.

## Goals and non-goals

Goals:

- A room plays several matches in a row. When a match ends, every machine
  goes back to the room's lobby instead of the title (#42).
- Machines join and leave between matches. Seats are dealt anew for each
  match (#43).
- The host starts the match. There is no fixed player count: whoever is in
  plays, with each machine's local players, up to four players (#44).
- A machine lost in the middle of a match no longer ends it for everybody.
  Its players drop out in the same frame on every machine, and the others
  play on (#45).
- The relay drives the lobby. It sends the lines and the machine draws them
  and sends its keys back. The lobby code on the 8-bit machines gets smaller,
  and the lobby's features change on the relay without new builds (#46).
- A registry of the open rooms, for a list on mzpico.com later (#47).
- Old clients (0.2.0 to 0.3.1) and the MZ-800's card firmware keep working
  unchanged against the new relay.

Non-goals:

- Joining a match that is under way. A late joiner waits in the lobby and
  plays from the next match.
- Changes to the MZPico or Unicard firmware. Everything goes over the
  existing card commands (0xA0-0xA9).
- The web page that shows the open rooms and its join button (#47, a later
  step). Named rooms and watching a match (#48).
- Old and new clients in one room. The build id changes, so they meet only
  as BUILD MISMATCH, as any two builds do today.

## A session, as the players see it

1. **Create.** Ann, on an MZ-800, sets NETWORK to HOST and presses SPACE.
   The PLAYERS row is gone in network mode; MODE and LOCAL stay. The lobby
   box opens over the title logo:

   ```
   ROOM KQZT           DEATHMATCH
   
   1 MZ-800             P1      0
   
   
   
   WAITING FOR PLAYERS
   BREAK LEAVE
   ```

2. **Join.** Bob, on a 48K Spectrum, sets JOIN and types KQZT. Both lobbies
   now list `2 ZX SPECTRUM 48K`. Ann's bottom line changes to
   `SPACE START  LEFT RIGHT MODE  BREAK LEAVE`. Bob's reads
   `MACHINE 1 STARTS THE MATCH` (there are no player names).
3. **Play.** Ann presses SPACE. The match starts on both machines: Ann is
   P1 and Bob is P2. The delay is the one the relay measured, and it is
   shown in the lobby as `DELAY 120MS`.
4. **Rematch.** The final `PLAYER 1 WINS / THE MATCH` box waits for fire,
   as today. Then both machines are back in the lobby, which shows the
   scores: Ann `1`, Bob `0`. Ann can start the next match at once.
5. **Someone joins.** Cid opens the browser page and joins KQZT while a
   match runs. His lobby says `MATCH RUNNING - YOU PLAY NEXT`. When the
   match ends, all three are in the lobby, and the next start seats P1 Ann,
   P2 Bob and P3 Cid.
6. **Someone is lost.** Bob's Wi-Fi drops in the middle of a match. Within
   about 6 s, Bob's player dies on Ann's and Cid's screens, in the same
   frame on both, and they play on. Bob's Spectrum shows CONNECTION LOST
   after its own 10 s and returns to the title. Bob can join KQZT again for
   the next match; his score starts again from 0.
7. **Someone forfeits.** Cid presses BREAK during a match. His player drops
   out as Bob's did. Cid's machine stays in the room and shows the lobby
   until the match ends.
8. **The host leaves.** Ann presses BREAK in the lobby and her machine goes
   to the title. The member who has been in the room longest becomes the
   host, and his bottom line becomes `SPACE START ...`.
9. **Idle.** If nobody starts a match or presses a key for 9 minutes, the
   lobby says `ROOM CLOSES IN 1 MIN`. At 10 minutes the room closes and
   every machine shows ROOM CLOSED and returns to the title.

## Protocol changes

### The room kinds, and how the relay tells old clients from new

A room is **classic** until its creator sends a relay HELLO (below). A
classic room behaves exactly as today: everyone readies up, `start` comes
when all are ready, and `dropped` ends the match. Old clients never send
HELLO, so on the new relay they get today's rooms, unchanged.

A new client sends HELLO right after the `room` reply. That makes the room
**lasting**, which happens long before anybody could type the code to join.
Why HELLO and not a URL parameter or a field in `create`: the MZPico
firmware writes the URL and the create line itself (`unicard_net.cpp`:
game, build, slots, bytes, settings and nothing else). A message is the only
thing every client can add. The game id and build id do not change their
meaning.

An old client meets a lasting room only by joining one with its code. The
build ids differ, so it gets error 6, which the game shows as BUILD
MISMATCH. A new client that joins a classic room gets the same error. Old
and new clients therefore never share a room, and the README's table says
so ("0.4.0 plays with 0.4.0").

### Messages to and from the relay: slot 127

Both relays already carry opaque `msg`s. The address **127** means "the
relay itself":

- **Up:** NETMSG with `to` = 127. The card and the soft device both write
  `{"op":"msg","to":127,"data":"<hex>"}`. The relay consumes it and never
  forwards it. An old relay looks for a member in slot 127, finds none and
  drops the message silently (`relay.py`: `to in room.members`; `net.js`:
  `members().get(to)`).
- **Down:** `{"op":"msg","from":127,"data":"<hex>"}`, read with NETRECV as
  from = 127.

Why 127: the firmware stores `from` as a byte from `strtol`, and 0xFF
(-1) means "no message" in NETRECV. The lobby code of 0.2.0 to 0.3.1 also
ignores any `from` of 4 or more.

The card queues at most 4 messages (`MSG_QUEUE` in the firmware, `MSGQ` in
`netdev_soft.c`) and silently drops any more. The relay therefore keeps **at
most 4 of its own messages unacknowledged** per member. Every KEYS message
carries the number of relay messages the machine has received (mod 256).
The relay sends the next message only while `sent - acked < 4`.

Up (machine to relay), byte 0 is the kind:

| kind | bytes | when |
|---|---|---|
| 0x80 IDLE | `80` | heartbeat: every 64 lobby frames (about 4 s), if nothing else went up in that time. Always the exact line `{"op":"msg","to":127,"data":"80"}` (see the registry section for why) |
| 0x81 HELLO | `81, version (1), local players 1..3, mode (0 co-op, 1 deathmatch)` | once, right after `room` |
| 0x82 KEYS | `82, keys (KEY_* bits from plat_keys_a), received count` | when the keys change, or when relay messages arrived since the last KEYS; at most once a lobby frame |
| 0x83 END | `83, frame lo, frame hi, hash lo, hash hi, mode, stage, then 4 x (wins, score lo, score hi)` (19 bytes) | once, when the match is over on this machine (after the last box's fire) |
| 0x84 FORFEIT | `84` | BREAK in a match |

Down (relay to machine):

| kind | bytes | meaning |
|---|---|---|
| 0x00 NOP | `00` | nothing to draw. It is counted and acknowledged, and the relay uses it to sample the round trip |
| 0x01 LINE | `01, row (bits 0-2) + 0x80 for highlight, up to 30 characters` | replace lobby row 0..7. A shorter text leaves the rest of the row blank |
| 0x02 SETUP | `02, mode, total players 1..4, table[4], delay 1..8` | the next match. Sent immediately before `start`. `table` is the seat table the game already uses: one byte per player, `slot * 4 + local index`, 0xFF for none |

**Lines.** There are 8 rows of 30 columns inside today's title box
(`MENU_W` 34 minus the frame and a margin), under the logo. The characters
are those `title_text` and `title_text_hl` draw on every port: `A`-`Z`,
`0`-`9`, space and `-`. Anything else becomes a space. Lowercase, `.`, `:`
and the arrows are not available. Highlighted rows use the yellow title
glyphs. The relay pads and centres. The text is per member: each machine
gets its own bottom line ("SPACE START" only for the host).

**Keys and rates.** Only the host's keys do anything today: SPACE starts,
LEFT and RIGHT change the mode. Everyone sends keys, so the relay can add
features later. BREAK never goes to the relay; it is handled locally (leave
the room). A quiet lobby therefore sends one IDLE every 4 s per machine. A
change on the relay's side costs one LINE per changed row plus one KEYS
acknowledgement. The first screen of 8 lines takes two windows, about one
round trip.

**The delay.** Today the host pings the joiners. The relay now samples each
member's round trip itself: the time from sending a NOP or LINE to the KEYS
message that acknowledges it. That figure includes the machine's own
polling, as today's ping does. It sends 4 NOPs, one at a time, when a member
joins, and then keeps sampling with every line. With `r1` and `r2` the two
largest per-member figures (each the largest of its last 4 samples), the
match delay is `ceil((r1 + r2) / 2 / 60 ms)`, clamped to 1..8. This is
today's rule, `ceil(rtt / 2)`, for the worst pair of machines. The in-match
adjustment (`netplay.c`) is unchanged and works from there.

### Existing ops in a lasting room

| op | change |
|---|---|
| `create` | new clients send `slots` 4 (the most machines) and `settings` empty. The mode comes with HELLO |
| `join` | a 5th machine gets error 7 (room full; the game says ROOM FULL) instead of becoming a spectator. Watching is #48. Joining while a match runs is allowed: the member waits in the lobby |
| `room` | the relay also sends it **outside create and join**, to put a device back into IN_ROOM: at the end of every match, and before a start when its slot changes. It carries the member's slot for the next match. Both the MZPico firmware and mz800emu's `unimgr_net.c` handle a `room` that arrives with no command pending: state IN_ROOM, `started` cleared, frames cleared, the new slot taken, messages kept. `netdev_soft.c` does the same |
| `ready` | ignored. The host starts the match with a key |
| `start` | sent by the relay when the host starts: `seed` (new and random), `frame` 0, `mask` = the slots of every member in the lobby at that moment |
| `input` | relayed only among the mask's members. The relay also writes the gone marker (below) |
| `dropped` | never sent to the other members of a lasting room. It goes only to a member the relay removes (its own slot), and as `slot: -1` to everyone when the room closes. Old devices take any `dropped` as the end of the match |
| `desync` | as today. Right after it, the relay ends the match (see the state machine) |
| `pong` | the answer to IDLE: `{"op":"pong"}`. Both devices ignore unknown ops |

### The gone marker (#45)

When a member of a running match is lost, the relay chooses
**F = 1 + the highest frame it has forwarded for that slot** (0 if none).
From then on it ignores anything that slot sends, and it fills the slot
itself: for every frame from F on, and for any earlier frame the slot never
sent, it sends the marker. It sends each frame's marker as soon as any other
member has sent input for that frame. Each frame of each slot is written
once by the relay, so every machine assembles the same vector. A frame below
F carries the real keys and a frame from F on carries the marker, on every
machine.

The marker is the slot's `bytes` bytes, all 0xFF. For BomberNet that is
4 bytes. A game must never send that value itself. BomberNet does not: the
player bytes are `KEY_*` masks (at most 0x1F) or 0, and the last byte holds
either the joiner's figures (`0x80 | waits << 4 | margin + 1`, with bit 3
always clear) or the host's delay (1..8).

| wire | marker |
|---|---|
| JSON | `{"op":"input","frame":F,"slot":s,"data":"ffffffff"}` (the usual field order, which `fast_input` and the Z80 assembly parser rely on) |
| binary (`&bin=1`) | `[s, F lo, F hi, ff, ff, ff, ff]` |
| card | nothing new: NETPOLL returns `ff ff ff ff` in slot s's 4 bytes |

"Lost" means any of these:

- the socket closes;
- FORFEIT arrives;
- no message has come from the member for **6 s** while the match runs.
  The machines' own limit is 10 s, so the marker reaches the others before
  they give up. The relay then sends `dropped` (its slot) to that member
  and closes its socket.

The game tests byte 3 of slot s for 0xFF when it deals out the vector. It
does that in `net_lockstep_poll` and in `ra_deal` for run-ahead. Only agreed
frames carry the marker, so a guessed frame never acts on it. For each
player seated on that slot, the first time it sees the marker, the game:

- marks the player gone with `input = INPUT_NONE`. This uses an existing
  field of the 16-byte record, so the hash and the run-ahead snapshot
  include it;
- sets `lives = 0`;
- starts the player's death, with no kill credit.

From then on, a gone player always gets keys 0. `players_stage_reset`
already removes a co-op player with no lives. It removes a gone player in a
deathmatch too. A deathmatch with fewer than two players left ends at the
next round start, without a winner. The host's delay adjustment skips slots
that carry the marker. When the host itself is gone, the others already
ignore its byte 3, because 0xFF is above `NET_DELAY_MAX`.

### Versioning

- HELLO's version byte is the lobby protocol. The relay answers in the
  highest version it knows, up to the client's. It is 1 for now.
- `BUILD_ID` changes once, with the first lasting-rooms release (0.4.0).
  The simulation changes (the gone marker), and the lobby is a different
  protocol.
- A new client on an old relay gets no LINE. If nothing arrives within 50
  lobby frames (3 s) after HELLO, it shows RELAY TOO OLD and leaves. This
  only happens with a self-hosted `relay.py` from before this change.
- `docs/net-protocol.md` gets a "Lasting rooms" section with all of the
  above (step 2).

## The relay

### Per room

These keep today's meaning: game, build, code, `bytes`, the frame and hash
history, and `kind` (classic or lasting).

A lasting room adds:

- **members**: socket, slot, join order, machine (the `pf` / User-Agent
  that `platformOf` already finds), local players, last keys, sent and
  acknowledged counts, round-trip samples, last seen, and scores per local
  player (deathmatch matches won, co-op best score).
- **room**: state, host (the present member that joined first), mode, idle
  deadline, listed flag.
- **match**: seed, mask, seat table, gone (slot to F), the END payloads.

### State machine of a lasting room

```
            HELLO from creator
 CLASSIC ─────────────────────► LOBBY ◄─────────────────────────────┐
 (today)                          │ host SPACE, 2+ members           │
                                  ▼                                  │
                     deal slots, SETUP, start                        │
                                  │                                  │
                                  ▼          desync                  │
                               RUNNING ──────────────────────────────┤
                                  │ first END                        │
                                  ▼                                  │
                               ENDING ──── all ENDs, or 10 s ────────┘
                                                (room to each, scores, lines)
 any state: last member gone -> deleted; LOBBY idle 10 min -> closed
```

- **LOBBY.**
  - A join takes the lowest free slot (at most 4 machines), samples the
    round trip and sends the lines.
  - A leave or socket close removes the member. If it was the host, the
    next member in join order becomes host. The lines are updated.
  - A member silent for 30 s (no message and no IDLE) is removed.
  - Host SPACE with 2 or more members starts a match:
    1. **Deal the slots.** The host takes slot 0 (the slot that decides the
       delay in a match), and the others take slots 1.. in join order. A
       member whose slot changes gets a `room` with its new slot.
    2. **Seat the players.** They are seated in slot order, each member's
       local players in turn, up to 4. That is today's `lobby_build_table`,
       moved to the relay. A member left without a seat still runs the
       match with the others and watches it.
    3. **Send SETUP**, waiting for window room if needed.
    4. **Send `start`** with a new seed, frame 0 and the mask of all
       members. Clear the inputs and hashes.
  - Idle: no join, leave, key or match for 9 min sends the warning line. At
    10 min, `dropped` -1 goes to everyone, the sockets close, and the room
    is deleted.
- **RUNNING.** Inputs and hashes work as today among the mask. A joiner
  waits in the lobby state and gets lines. A lost mask member is marked
  gone from F, as above. A desync sends `desync`, then `room` to everyone,
  and the room returns to LOBBY with the line `DESYNC - MATCH VOID` and no
  score. The relay arms an alarm every 5 s for the silence check, because
  waiting machines send nothing.
- **ENDING.** Begins at the first END. The relay waits for END from every
  mask member that is not gone, for at most 10 s; a straggler is treated as
  lost and closed. The `frame` and `hash` of the ENDs must agree. When they
  do not, the relay counts a desync and keeps no score. When they agree, it
  adds the scores and goes to LOBBY: a `room` to every member, `members`,
  then the lines.

  Why wait for every END: the device clears its frames on `room`. A machine
  that has not yet run the last frame would lose that frame's keys.
- **Joining.** Members join in any state. In RUNNING or ENDING they wait in
  the lobby and are outside the mask. The relay sends input lines only to
  the mask.

### The production relay (`workers/site/net.js`)

The same machine runs in the `NetRoom` Durable Object. On the free tier:

- **Lobby hibernation.** IDLE is a constant line, so
  `ctx.setWebSocketAutoResponse` answers it with `{"op":"pong"}` without
  waking the object. `getWebSocketAutoResponseTimestamp` gives the
  member's last-seen time when the object wakes for something else. A
  quiet lobby therefore costs no duration. Today's per-message wakes would
  keep a lobby awake for as long as it lasts.
- **Fewer alarm writes.** The relay sets the alarm on state changes, plus
  the 5 s silence check while a match runs. It no longer sets it on every
  input, as `net.js` does today.
- **Match costs are as today's.** The free plan gives 100,000 Durable
  Object requests a day, with incoming WebSocket messages counted 20:1.
  That is about 6,000 requests an hour for a 2-machine match, which
  `net.js` already notes. It also gives 13,000 GB-s of duration a day,
  about 28 hours of matches a day for an awake 128 MB object. Lasting rooms
  add only the lobby messages, a few per event.

### The registry (#47, sketch)

There is one more Durable Object class, `NetIndex`, with a single instance
(`idFromName('index')`) and the migration `v2-netindex`, SQLite-backed like
`NetRoom`.

- **What it stores, per lasting room:** game, build, code, state (lobby or
  playing), the host's machine, the machines in the room, free seats,
  listed, and the time of the last report. There are no addresses and no
  other identity.
- **When rooms report:** on events only, never on a timer. These are:
  becoming lasting, a member joining or leaving, a match starting or
  ending, and closing. A room sends about 10 to 30 reports in its life, as
  one `fetch` each to the index, which handles them in milliseconds.
- **Expiry:** an entry not updated for 11 minutes is dropped. A quiet lobby
  closes at 10 minutes anyway. The index removes such entries with an alarm
  every 15 minutes, and also hides them when it reads.
- **Reading:** `GET /net/rooms?game=16974` on the front Worker returns the
  listed lobby entries as JSON and is cached for 10 s with the Cache API.
  That makes at most a few thousand index requests a day, however many
  people watch the page. The page filters by the build it runs, and the
  join button comes with the page (a later step).

An alternative is a `net_rooms` table in the D1 database `STATS` that the
relay already writes. It is an upsert per report and a SELECT per cached
read, within D1's free limits, with no new class. This is one of the open
questions.

## The game's changes

### Core (`c/core/bomber.c`, `netplay.c`, `player.c`)

- **Title.** In network mode the PLAYERS row is hidden. MODE and LOCAL stay,
  and so does the code entry (`lobby_enter_code`).
- **A room session** replaces `net_lobby`:

  ```
  create(slots 4) or join(code); HELLO
  loop:
    lobby(): draw LINEs into the box, apply SETUP, KEYS / IDLE up;
             st.state RUNNING after a SETUP -> net_ready for the seed -> play;
             BREAK -> leave, title; DROPPED / NOLINK -> leave, ROOM CLOSED / NO CONNECTION
    run_match() with seed, mode, table and delay from SETUP, net_slot from NETSTATUS
    after it: link lost -> leave, CONNECTION LOST, title
              BREAK     -> FORFEIT, back to lobby()
              relay ended it (device back in IN_ROOM) -> lobby(); the lines say why
              else      -> END, lobby()
  ```

  `net_match_end` no longer leaves the room. `net_fail` treats IN_ROOM in a
  match as "ended by the relay", not as a lost link.
- **The lobby box.** `title_menu`'s box is drawn once on entry. LINE rows go
  straight into `draw_buf` with `title_text` or `title_text_hl` at
  `MENU_X + 2`, so no line store is needed.
- **The gone marker.** It is tested in the deal (`net_lockstep_poll`,
  `ra_deal`), `adapt_window` skips gone slots, and
  `players_stage_reset` drops gone players in a deathmatch. The deathmatch
  ends when fewer than two players are left.

**Size on the Z80 (sccz80).** The removed figures are from the current 48K
map; the added ones are estimates.

| | bytes |
|---|---|
| removed: `net_lobby` 1538, `lobby_messages` 512, `lobby_build_table` 346, `lobby_apply_rtt` 224, `lobby_send_table` 114, `bit_count` 62, `lobby_send_delay` 33, `lobby_send_hello` 33 | -2,862 code |
| removed: the lobby's statics (`l2`, `l3`, `lobby_extra`, `lobby_t`, `settings`) and strings | about -250 |
| added: the session loop and `lobby()` | +600 to +700 |
| added: LINE drawing, SETUP, END (`frame_no`, `state_hash`, the players' wins and scores) | +350 |
| added: the gone marker (deal, adapt, stage reset, deathmatch end) | +150 |
| **net** | **about -1,900 to -2,000** |

The 48K (about 130 bytes free) and the 128K (about 20) gain room. Measure
with `__BSS_END_tail` and the stack watermark (`STACK_MIN`), as for every
core change. The lobby used to be the stack's peak, and its new buffers
are static.

### `netdev_soft.c` / `ws.c`

No change. It already handles a `room` outside create or join, any `from`
value, and the marker as ordinary input. `net_msg_send(127, …)` writes
`"to":127`. One thing to check in step 4: the IDLE line it writes must be
byte for byte the auto-response string, which `put_u` and `put_hex`
(lowercase) give.

### `netdev_card.c`, the MZPico and the Unicard firmware

No change. `net_poll` reads `net_slots * 4` bytes, and `net_slots` is 4 in
a lasting room. I checked the firmware's `handleLine` and `exec` in
`MZPico-firmware/src/mz_devices/unicard_net.cpp` and mz800emu's
`unimgr_net.c`: `room` with nothing pending, `from` 127, `to` 127, and
markers stored as input. The STM32 Unicard firmware (`emu_NET.c`) is not
within reach and is assumed to follow the same document; see the open
questions.

## Compatibility

| client \ relay | old relay (today) | new relay |
|---|---|---|
| 0.2.0-0.3.1, soft devices | today | today: classic room, the same code path, `test_relay.py` unchanged passes |
| MZ-800 card firmware, old game | today | today (classic) |
| MZ-800 card firmware, new game | RELAY TOO OLD | lasting rooms, no firmware change |
| new game, soft devices | RELAY TOO OLD | lasting rooms |
| old and new in one room | BUILD MISMATCH | BUILD MISMATCH (either way round) |
| Unicard (STM32) via `relay.py` TCP | today | old game: today; new game: expected to work, untested |

The rollout order makes "RELAY TOO OLD" a self-hosting case only. The
production relay is deployed (step 3) before any new client is released
(step 5).

## Test plan

- **`relay/test_relay.py`.** Every existing case stays as it is: classic
  rooms on the new relay. New cases:
  - HELLO makes the room lasting, and no HELLO keeps it classic.
  - Lines arrive with never more than 4 unacknowledged, and KEYS
    acknowledges them.
  - Host SPACE gives slot dealing, then SETUP, then `start`, in that
    order. The mask is right, the seed is new and frames start from 0
    again in the second match.
  - Joining in LOBBY and in RUNNING (no inputs until the next match).
  - Leaving in the lobby passes on the host.
  - A 5th machine gets error 7.
  - Socket close, FORFEIT and silence each give gone markers from F. A
    JSON member and a binary member see the same frames and data, frame by
    frame.
  - ENDs that agree add the score and send `room` to each member. ENDs
    that disagree give no score. A missing END is closed after the wait.
  - `desync` goes back to the lobby.
  - The idle warning and close.
  - IDLE gets `pong`.

  The time limits come from environment variables (for example
  `RELAY_GONE_S=1`, `RELAY_IDLE_S=5`). The same file runs against
  `wrangler dev` for `net.js`, as it already supports that URL scheme.
- **Python emulator matches.**
  - `tools/lockstep_zx.py` and `tools/lockstep_test.py` (the MZ-800 with
    its emulated card) get `MATCHES=3` (three matches in a row, hashes
    compared in each).
  - `CUT_AT` now expects the other machine to play on, with the gone
    player dead in the same frame on both.
  - `BREAK_AT` means forfeit.
  - The 4-player CI runs keep `STACK_MIN=150` / `100`, and
    `tools/check_sizes.py` keeps its limits.
- **Cross-play.**
  - `tools/crossplay.py` grows to three machines (mz, zx, web), to cover
    joining and leaving between matches and a lost machine mid-match.
  - `tools/browser_match.mjs` plays two matches in a row.
- **Compatibility.**
  - `lockstep_zx.py` with `A_BUILD`/`B_BUILD` of 0.3.1 against the new
    relay must behave as today.
  - 0.3.1 against the new build must give BUILD MISMATCH.
  - The new build against `relay.py` from v0.3.1 must give RELAY TOO OLD.
- **Real machines (the "done when" of #41).** An MZ-800 with an MZPico, a
  48K Spectrum and the browser, on the staging relay and then on
  mzpico.com: several matches, a join, a leave and a pulled cable.

## Steps, one PR each

1. This document (no code).
2. **Protocol and reference relay.** The "Lasting rooms" section in
   `docs/net-protocol.md`, lasting rooms in `relay/relay.py`, and the new
   `test_relay.py` cases. No game change. CI's existing tests prove the old
   behaviour.
3. **Production relay** (mz-catalog): the same in `net.js`, with the
   auto-response and the alarm changes. Tested with `test_relay.py` against
   `wrangler dev`, then staging, then deployed. Old clients are unaffected.
4. **The game's lobby.** The room session, the LINE / SETUP / KEYS / END
   messages, back to the lobby after a match, the title's PLAYERS row, the
   `BUILD_ID` bump, and `docs/setup/README.md` (the lobby, the new
   messages: ROOM FULL, ROOM CLOSED, RELAY TOO OLD). Tested with
   `MATCHES=3`, joins and leaves between matches, and the sizes. This step
   frees the memory that step 5 uses.
5. **The gone marker in the game.** The deal, the delay adjustment, the
   stage reset, the deathmatch end, and FORFEIT on BREAK. Tested with
   `CUT_AT`, `BREAK_AT`, three-machine cross-play and the real machines.
   This step is the 0.4.0 release.
6. **The registry** (mz-catalog): `NetIndex` or the D1 table, the rooms'
   reports, and `GET /net/rooms`.
7. Later, separately: the open-rooms list and the join button on the
   BomberNet page (#47), then #48.

## Open questions for the owner

1. **BREAK in a match.** I propose that it forfeits: the machine's players
   drop out and it stays in the room's lobby. The alternative is that it
   leaves the room, as BREAK does in the lobby.
2. **A lost or forfeiting player.** I propose that it dies at F and is out
   for the rest of the match. #45 also allows "stands still", which would
   leave a deathmatch round to be won by bombing a statue.
3. **A deathmatch with one player left.** I propose it ends at the next
   round start, with no winner and no score. The alternative is that the
   last player collects wins.
4. **Who can start.** I propose the host, with two or more machines in the
   room. The alternative is to also allow two local players on one machine,
   which is a local game through the relay. Should the others also have to
   press READY, or is the host enough, as #44 says?
5. **Scores.** I propose matches won per player (deathmatch) and the best
   score (co-op), per machine and local player, lost when the machine
   leaves. Should a machine that rejoins get its score back? There is no
   identity to match it by beyond the machine type.
6. **Listing.** Should lasting rooms appear on mzpico.com by default, with
   a host key in the lobby to hide the room? Listing makes the code public.
7. **The registry.** A `NetIndex` Durable Object or a D1 table in `STATS`?
8. **The thresholds.** Gone after 6 s of silence; ENDING waits 10 s; the
   lobby removes a silent member after 30 s; idle closes at 10 min with a
   warning at 9; IDLE every 4 s.
9. **A full room.** I propose that a 5th machine is refused (ROOM FULL).
   Today it becomes a spectator, and the game does not handle that well.
10. **Build ids.** 0.4.0 will not play with 0.3.x in either direction, and
    will not use 0.3.x's lobby. Is that acceptable?
11. **The Unicard (STM32).** Its NET firmware is not in reach. Can someone
    with a Unicard confirm that it handles a `room` line outside
    create/join and `from` 127, as the MZPico does?
12. **A game-specific relay.** The relay keeps a generic layer (address
    127, the window, LINE, KEYS, IDLE, the marker, start by key) and a
    BomberNet module for game id 0x424E (the lines' content, SETUP, END and
    the scores). Is that split acceptable for a relay that was meant to be
    game-independent?
