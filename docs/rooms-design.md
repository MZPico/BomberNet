# Lasting rooms: the design

Status: a proposal for #41 (#42-#47), for approval before any code is
written. None of it is implemented yet. It extends the protocol in
`docs/net-protocol.md`.

## Goals and non-goals

Goals:

- A room plays several matches in a row. When a match ends, every machine
  goes back to the room's lobby instead of the title (#42).
- Machines join and leave between matches, and the seats are dealt again
  for each match (#43).
- The host starts the match. There is no fixed player count: whoever is in
  plays, with each machine's local players, up to four players (#44).
- A machine lost in the middle of a match no longer ends it for everybody.
  Its players drop out in the same frame on every machine, and the others
  play on (#45).
- The relay drives the lobby. It sends the lines, and the machine draws them
  and sends its keys back. The lobby code on the 8-bit machines gets
  smaller, and the lobby's features change on the relay without new builds
  (#46).
- A registry of the open rooms, for a list on mzpico.com later (#47).
- Old clients (0.2.0 to 0.3.1) and the MZ-800's card firmware keep working
  unchanged against the new relay.

Non-goals:

- Joining a match that is under way. A late joiner waits in the lobby and
  plays from the next match.
- Changes to the MZPico or Unicard firmware. Everything goes over the
  existing card commands (0xA0-0xA9).
- The web page that lists the open rooms and its join button (#47, a later
  step), named rooms and watching a match (#48).
- Old and new clients in one room. The build id changes, so they meet only
  as BUILD MISMATCH, as any two builds do today.

## A session, as the players see it

1. **Create.** Ann, on an MZ-800, sets NETWORK to HOST and presses SPACE.
   The PLAYERS row is gone in network mode; MODE and LOCAL stay. The lobby
   box opens under the title logo, 8 rows of 30 columns:

   ```
   ROOM KQZT           DEATHMATCH
   
   1 MZ-800             P1      0
   
   
   WAITING FOR PLAYERS
   LEFT RIGHT MODE
   BREAK LEAVE
   ```

2. **Join.** Bob, on a 48K Spectrum, sets JOIN and types KQZT. Both lobbies
   now list `2 ZX SPECTRUM 48K`. Ann's last row becomes
   `SPACE START  BREAK LEAVE`, and Bob's reads `MACHINE 1 STARTS`.
3. **Play.** Ann presses SPACE (or fire on her joystick), and the match
   starts on both machines with Ann as P1 and Bob as P2. The relay has
   measured the delay, and the lobby showed it as `DELAY 120MS`.
4. **Rematch.** A deathmatch ends with the `PLAYER 1 WINS / THE MATCH` box,
   which waits for fire as it does today. A co-op match ends at game over
   with no box, also as today. Both machines then return to the lobby,
   which shows the scores: Ann `1`, Bob `0`. Ann can start the next match
   at once.
5. **Someone joins.** Cid opens the browser page and joins KQZT while a
   match runs. His lobby says `MATCH RUNNING - YOU PLAY NEXT`. When the
   match ends, all three are in the lobby, and the next start seats P1 Ann,
   P2 Bob and P3 Cid.
6. **Someone is lost.** Bob's Wi-Fi drops in the middle of a match. Ann's
   and Cid's screens stand still, showing the waiting sign, for about 5 s.
   Then Bob's player dies on both screens in the same frame, and they play
   on. Bob's Spectrum shows CONNECTION LOST after its own 10 s and returns
   to the title. Bob can join KQZT again for the next match; his score
   starts from 0.
7. **Someone forfeits.** Cid presses BREAK during a match. His player drops
   out as Bob's did, but his machine goes straight back to the lobby and
   stays in the room.
8. **The host leaves.** Ann presses BREAK in the lobby, and her machine goes
   to the title. The member who has been in the room longest becomes the
   host, and his last row becomes `SPACE START  BREAK LEAVE`.
9. **Idle.** If nobody starts a match or presses a key for 9 minutes, the
   lobby says `ROOM CLOSES IN 1 MIN`. At 10 minutes the room closes, and
   every machine shows ROOM CLOSED and returns to the title.

## Protocol changes

### Room kinds, and telling old clients from new

A room is **classic** until its creator sends a relay HELLO (described
below). A classic room behaves exactly as rooms do today: everyone readies
up, `start` comes when all are ready, and `dropped` ends the match. Old
clients never send HELLO, so on the new relay they get today's rooms,
unchanged.

A new client sends HELLO straight after the `room` reply. That makes the
room **lasting**, long before anybody could type the code to join it.

HELLO is a message rather than a URL parameter or a field in `create`
because the MZPico firmware builds the URL and the create line itself
(`unicard_net.cpp`: game, build, slots, bytes, settings and nothing else).
A message is the only thing every client can add. The game id and build id
keep their meaning.

An old client meets a lasting room only by joining one with its code, and
the build ids differ, so it gets error 6, which shows as BUILD MISMATCH. A
new client joining a classic room gets the same error. Old and new clients
never share a room, and the README's table says so ("0.4.0 plays with
0.4.0").

### Messages to and from the relay: slot 127

Both relays already carry opaque `msg`s. The address **127** means "the
relay itself".

- **Up:** NETMSG with `to` = 127, which both the card and the soft device
  write as `{"op":"msg","to":127,"data":"<hex>"}`. The relay consumes it
  and never forwards it. An old relay looks for a member in slot 127,
  finds none and drops the message silently (`relay.py`:
  `to in room.members`; `net.js`: `members().get(to)`).
- **Down:** `{"op":"msg","from":127,"data":"<hex>"}`, which NETRECV reads
  as from = 127.

The number 127 was chosen because the firmware stores `from` as a byte from
`strtol`, and 0xFF (-1) means "no message" in NETRECV. The lobby code of
0.2.0 to 0.3.1 also ignores any `from` of 4 or more.

**The window.** The card queues at most 4 messages (`MSG_QUEUE` in the
firmware, `MSGQ` in `netdev_soft.c`) and drops any more silently. The relay
therefore keeps at most 4 of its own messages unacknowledged per member.
Every KEYS message carries the number of relay messages received so far
(mod 256), and the relay sends only while `sent - acked < 4`. For the same
reason a lasting room refuses member-to-member `msg`s with error 10; the
new game does not use them.

Up, from the machine to the relay (byte 0 is the kind):

| kind | bytes | when |
|---|---|---|
| 0x80 IDLE | `80` | the heartbeat: every 64 lobby frames (about 4 s) if nothing else went up. It is always the exact line `{"op":"msg","to":127,"data":"80"}`, so the production relay can answer it without waking (see "The production relay") |
| 0x81 HELLO | `81, version (1), local players 1..3, mode (0 co-op, 1 deathmatch)` | once, after `room` |
| 0x82 KEYS | `82, keys, received count` | when the keys change, or when relay messages arrived since the last KEYS; at most once a lobby frame. `keys` holds the `KEY_*` bits of `plat_keys_a()` OR'd with `input_read` of player 1's input, so a joystick host can start too |
| 0x83 END | `83, frame lo, frame hi, hash lo, hash hi, mode, stage, then 4 x (wins, score lo, score hi)` (19 bytes) | once, when the match is over on this machine |
| 0x84 FORFEIT | `84` | BREAK in a match |

Down, from the relay to the machine. LINEs go only to members in the lobby
state, never to a machine that is playing a match: the game does not read
messages during a match, and lines left in the queue would be drawn late.

| kind | bytes | meaning |
|---|---|---|
| 0x00 NOP | `00` | nothing to draw. It is counted and acknowledged, and the relay uses it to sample the round trip |
| 0x01 LINE | `01, row (bits 0-2) + 0x80 for highlight, up to 30 characters` | replaces lobby row 0..7; a shorter text leaves the rest of the row blank |
| 0x02 SETUP | `02, mode, total players 1..4, table[4], delay 1..8` | the next match, sent right before `start`. `table` is the game's existing seat table: one byte per player, `slot * 4 + local index`, or 0xFF for none |

**Lines.** There are 8 rows of 30 columns inside today's title box
(`MENU_W` 34 minus the frame and a margin). The characters are those that
`title_text` and `title_text_hl` draw on every port: `A`-`Z`, `0`-`9`,
space and `-`. Anything else becomes a space; lowercase, `.`, `:` and the
arrows are not available. Highlighted rows use the yellow title glyphs. The
relay pads and centres the text, and it sends each member its own text (the
host alone gets `SPACE START`).

**Keys and rates.** Only the host's keys do anything for now: SPACE or fire
starts, LEFT and RIGHT change the mode. Everyone sends keys, so the relay
can add features later. BREAK is handled locally and never sent: in the
lobby it leaves the room. A quiet lobby sends one IDLE every 4 s per
machine. A change on the relay costs one LINE per changed row and one KEYS
in reply. The first screen takes two windows, about one round trip.

**The delay.** Today the host pings the joiners. Instead, the relay now
samples each member's round trip: the time from sending a NOP or LINE to the
KEYS that acknowledges it. Like today's ping, this includes the machine's
own polling. The relay sends 4 NOPs, one at a time, when a member joins, and
keeps sampling with every line after that. Take `r1` and `r2` as the two
largest per-member figures, each the largest of that member's last 4
samples. The match delay is then `ceil((r1 + r2) / 2 / 60 ms)`, clamped to
1..8. That is today's rule, `ceil(rtt / 2)`, applied to the worst pair of
machines. The in-match adjustment (`netplay.c`) is unchanged and works from
there.

### Existing ops in a lasting room

| op | change |
|---|---|
| `create` | new clients send `slots` 4 (the most machines) and empty `settings`; the mode comes with HELLO |
| `join` | a fifth present member gets error 7 instead of becoming a spectator; watching is #48. The card passes on only the code, and 7 already means unknown or full, so the new game shows error 7 as `ROOM NOT FOUND OR FULL`. Joining while a match runs is allowed, and the member waits in the lobby |
| `room` | the relay also sends it **outside create and join**, to put a device back into IN_ROOM. That happens at the end of every match, to a forfeiter at once, and before a start when the member's slot changes. It always carries every field: `{"op":"room","code":C,"slot":s,"slots":4,"bytes":4,"settings":""}`. The firmware, mz800emu and `netdev_soft.c` clear the code when it is missing. All three handle a `room` that arrives with no command pending: they set the state to IN_ROOM, clear `started` and the frames, take the new slot and keep the messages |
| `ready` | ignored; the host starts with a key |
| `start` | sent when the host starts: `seed` (new and random), `frame` 0, `mask` = the slots of the match's roster |
| `input` | relayed only to the roster members still in the match. The relay also writes the gone marker (below) |
| `dropped` | never sent to the other members of a lasting room. It goes only to a member that the relay removes (its own slot), and as `slot: -1` to everyone when the room closes. Old devices take any `dropped` as the end of the match |
| `desync` | as today; the relay then ends the match (see the state machine) |
| `msg` between members | refused with error 10 (see "The window") |
| `pong` | the answer to IDLE: `{"op":"pong"}`. Both devices ignore unknown ops |

### The gone marker (#45)

**The roster.** At `start` the relay fixes the match's **roster**: each
member in the lobby at that moment, together with the slot it plays in. The
roster, not the slot numbers, decides everything in the match: who gets the
input lines, whose lines count, who is gone, and whose END is awaited. A
member who joins during the match gets a lobby slot that no present member
holds. That slot may be the slot of a gone roster member; Bob coming back
may get his old slot. That is harmless: the newcomer is not in the roster,
its device is IN_ROOM and sends no input, it gets no input lines, and the
slots are dealt again at the next start.

**When a roster member is lost**, the relay takes F = 1 + the highest frame
it has forwarded for that member. That highest frame starts at -1, so a
member that sent nothing gets F = 0. A member sends from frame 0, one frame
per step (two when the delay goes up), and never leaves a gap, so every
frame below F has already gone out.

From then on the relay ignores the member's `input`, `hash` and END, and
fills its match slot with the marker:

- at once, for every frame from F up to the highest frame any other roster
  member has already sent;
- after that, for each new frame, as soon as any other member sends input
  for it.

Its KEYS and IDLE still count. A forfeiter stays in the room, and it must
not be removed as silent after 30 s.

The markers continue through ENDING, until the room returns to the lobby.
The relay writes each frame of each slot once, so every machine assembles
the same vector: real keys below F and the marker from F on, on every
machine. A marker sent twice (after a reload) is harmless.

The marker is the slot's `bytes` bytes, all 0xFF; for BomberNet, 4 bytes. A
game must never send that value itself, and BomberNet does not. Its player
bytes are `KEY_*` masks (at most 0x1F) or 0. Its last byte is either a
joiner's figures, `0x80 | waits << 4 | margin + 1` (bit 3 always clear), or
the host's delay (1..8).

| wire | marker |
|---|---|
| JSON | `{"op":"input","frame":F,"slot":s,"data":"ffffffff"}`, in the usual field order, which `fast_input` and the Z80 assembly parser rely on |
| binary (`&bin=1`) | `[s, F lo, F hi, ff, ff, ff, ff]` |
| card | nothing new: NETPOLL returns `ff ff ff ff` in slot s's 4 bytes |

A roster member counts as **lost** in any of these cases:

1. **Its socket closes.**
2. **FORFEIT arrives.** The relay then sends the forfeiter a `room` at once
   and no more input lines.
3. **The others have stalled waiting for it.** This rule measures how long
   the others have been waiting, not how long the member has been silent.
   It applies to the "active" members: those in the roster that are
   neither gone nor ended. A member is lost when both of these hold:
   - (a) its highest frame sent is the **lowest** among the active members,
     and strictly below the highest;
   - (b) **every active member ahead of it** has itself sent nothing for
     at least 5 s.

   The relay then sends `dropped` (its own slot) to that member and closes
   its socket.

Rule 3 is evaluated once per check, on a single snapshot of the highest
frames and last-seen times:

- Every member at the lowest frame that meets both conditions is marked
  gone in that check. Two machines lost together are marked together.
- Nothing is evaluated again after marking. Once A is gone, C may be the
  lowest, and C is still silent, but C has only been waiting for A's
  markers.
- After each gone decision, and at `start`, every roster member's
  last-seen time is reset to that moment. Last-seen times from the lobby
  (an IDLE can be 4 s old) never count in a match.

Why the rule has this shape:

- **A real loss.** When A's line stops, B and C stall within D frames and
  go silent. Five seconds later both conditions hold for A alone, because
  B and C have already sent frames A never did.
- **A second loss.** If D is lost too, after A, the others progress up to
  D's frames, stall again, and the rule marks D 5 s later. Their own 10 s
  timer restarts with each wait.
- **A stretch without lockstep input.** A co-op stage clear runs
  `idle_frames(20)` and `time_bonus()`, up to about 120 `frame_minimal`
  frames (about 7 s with a full timer). During it every machine is silent.
  The first machine to finish sends its next frames, and then waits only
  for the skew between the machines, about 1 to 2 s, so (b) does not reach
  5 s. The match start is similar: some machines' frame 0..D-1 lines can
  come a little late.

  The 5 s threshold must stay above the worst such skew between the slowest
  and the fastest machine. The tests check this with a co-op stage clear.
- **Two healthy machines a frame apart.** When the delay changes, the host
  switches at the end of the window and the joiners D frames later, so two
  healthy stalled machines can be one frame apart. Only the lowest is a
  candidate, and only while everyone ahead of it is stalled, so the lower
  healthy machine is not marked along with the lost one.
- **The whole link stalls.** Nobody can be marked, and the machines' own
  10 s limit applies.

**Timing.** The machines give up 10 s after their own wait began, about D
frames after A's last line. The relay decides 5 s after the last of the
others went silent, plus the alarm's lateness. The markers need one more
hop, so they arrive when the waiting machines have waited about 5 s: a
margin of about 5 s under their limit.

**The alarm.** The production Durable Object has a **single alarm**, always
set to the earliest of its deadlines:

- the silence check;
- the 10 s of ENDING;
- the 60 s without input;
- the lobby's idle warning and close.

The silence deadline in a match is the latest last-seen time of the members
ahead of the lowest, plus 5 s. When all active members are level, it is the
oldest last-seen time plus 5 s. It is always at least 1 s ahead. In normal
play this fires about every 5 s.

`relay.py` ticks once a second instead and decides between 5 and 6 s. A
fixed 5 s alarm with a 6 s threshold would decide anywhere from 6 to 11 s
and miss the machines' 10 s. A threshold below 5 s would start to catch
real hiccups: the Atari's SIO, a browser tab that stalls for a moment, the
skew of a bonus count.

**What the game does.** It tests byte 3 of each roster slot for 0xFF in the
agreed frames only:

- in `net_lockstep_poll`'s deal;
- in the agreed branch of `net_runahead_step`, before `ra_deal`.

It must not test in the guessed frames. There a gone slot's byte 3 reads
0xEF (`last_vec & ~KEY_SPACE`), and the flag set in an agreed frame already
covers those frames.

The first time the game sees the marker for a slot, it does this for each
player seated on that slot:

- It marks the player gone with `input = INPUT_NONE`. That field is in the
  16-byte record, so it is hashed and included in the run-ahead snapshot.
- It sets `lives = 0`.
- It starts the player's death, with no kill credit.

From then on a gone player gets keys 0 in every frame. `show_message`'s
fallback after an abort currently tests `players[0].input == INPUT_NET`. It
changes to `menu_net != NET_OFF`, so that CONNECTION LOST can still be
dismissed when P1 has gone first.

`players_stage_reset` already removes a co-op player with no lives; it now
removes a gone player in a deathmatch as well. In a deathmatch:

- The round in progress ends as usual. When the gone player was the only
  opponent, `round_winner` gives the round to the survivor (alive == 1).
- At the next round start, if exactly one player is left, the match ends
  with the existing `PLAYER n WINS / THE MATCH` box for that player. The
  relay counts it as a match win.
- If no player is left, the match ends with no box: `show_message` would
  wait forever for fire from an active player. This can happen when only a
  seatless watcher is still in the roster.

Co-op continues with whoever is left.

The host's delay adjustment skips slots that carry the marker. When the host
itself is gone, the others already ignore its byte 3, because 0xFF is above
`NET_DELAY_MAX`.

### Versioning

- **HELLO's version byte** is the lobby protocol. The relay answers in the
  highest version it knows, up to the client's. It starts at 1.
- **`BUILD_ID`** changes at step 4 (the lobby) and again at step 5 (the
  marker). The second change is cheap, and it means a step-4 build that
  escapes CI can never meet a relay's marker. A step-4 build would deal the
  marker out as keys 0xFF. Step-4 builds never go to staging or a release.
- **A new client on an old relay** receives no LINE. If nothing comes
  within 50 lobby frames (3 s) of HELLO, it shows RELAY TOO OLD and leaves.
  Only a self-hosted `relay.py` from before this change can cause that.
- **`docs/net-protocol.md`** gets a "Lasting rooms" section with all of the
  above (step 2).

## The relay

### Per room

**Kept as today:** game, build, code, `bytes`, and the frame and hash
history.

**New:** the room's `kind` (classic or lasting).

**For a lasting room:**

- **members:** socket, lobby slot, join order, machine (from `platformOf`),
  local players, last keys, sent and acknowledged counts, round-trip
  samples, last seen, and scores per local player (deathmatch matches won,
  co-op best score);
- **room:** state, host (the present member who joined first), mode, idle
  deadline, listed;
- **match:** seed, roster (member, slot, in-match flag, highest frame sent,
  ended), seat table, gone (slot, F, next marker frame), END payloads, and
  the time of the last input from anyone.

**What survives hibernation.** A Durable Object can be evicted during a
stall: everyone waits and nothing arrives. Its memory goes with it. Today
`net.js` keeps the inputs only in memory, but the marker needs none of
them. It needs these, which are kept where an eviction does not lose them:

- **In each socket's attachment** (`serializeAttachment`, which survives
  hibernation): the member's slot, in-match flag, highest frame sent, and
  last-seen time. These are updated with the inputs.
- **In storage**, written only at decisions: the roster, the gone map
  (slot and F) and the END payloads.

The next marker frame stays in memory. After a reload the relay starts
again from F, and duplicates are harmless.

### The state machine of a lasting room

```
            HELLO from creator
 CLASSIC ─────────────────────► LOBBY ◄────────────────────────────────┐
 (today)                          │ host SPACE, 2+ members              │
                                  ▼                                     │
                     deal slots, SETUP, start                           │
                                  │                                     │
                                  ▼   desync / nobody left in the match │
                               RUNNING ───── / 60 s without input ──────┤
                                  │ first END                           │
                                  ▼                                     │
                               ENDING ──── all ENDs, or 10 s ───────────┘
                                         (room to each, scores, lines)
 any state: last member gone -> deleted;  LOBBY idle 10 min -> closed
```

**LOBBY**

- **Join.** The member takes the lowest slot that no present member holds
  (at most 4 present). The relay samples its round trip and sends the
  lines.
- **Leave or socket close.** The member is removed. If it was the host, the
  next member in join order becomes host. The lines are updated.
- **A silent member.** A member with no message and no IDLE for 30 s is
  removed. The relay checks this whenever it wakes (any event, the idle
  alarm, a start) rather than with an alarm of its own.
- **The host presses SPACE with 2 or more members:**
  1. Deal the slots: the host gets slot 0, the slot that decides the delay
     in a match, and the others get 1 upwards in join order. A member
     whose slot changes gets a `room`.
  2. Seat the players in slot order, each member's local players in turn,
     up to 4. This is today's `lobby_build_table`, moved to the relay. A
     member left without a seat still runs the match and watches it.
  3. Fix the roster.
  4. Send SETUP, waiting for room in the window if needed.
  5. Send `start` with a new seed, frame 0 and the roster's mask.
  6. Clear the inputs and hashes, reset every roster member's last-seen
     time, and set the alarm.
- **Idle.** No join, leave, key or match for 9 minutes sends the warning
  line. At 10 minutes everyone gets `dropped` -1, the sockets close, and
  the room is deleted. In the lobby, these two times are the only deadlines
  for the single alarm.

**RUNNING**

- **Inputs and hashes** work as today among the roster members still in
  the match. The relay ignores hashes from gone members.
- **A joiner** waits in the lobby state and gets lines.
- **A lost roster member** is handled as described above.
- **Back to LOBBY**, with a line saying why and no score, when any of these
  happens:
  - a desync: `desync`, then `room` to everyone, line
    `DESYNC - MATCH VOID`;
  - no seated roster member is left that is not gone (a seatless watcher
    left on its own does not keep the match going);
  - no input arrives from anyone for 60 s.

  If no members are left at all, the room is deleted.

**ENDING**

- **Starts** at the first END.
- **During it** the relay keeps forwarding input and writing markers, for
  the machines still running their last frames.
- **It waits** at most 10 s for END from every roster member that is not
  gone. A straggler is treated as lost and closed.
- **The ENDs' `frame` and `hash` must agree.** If they do not, the relay
  counts a desync and keeps no score.
- **Then** it adds the scores and returns to LOBBY: `room` to every member,
  `members`, then the lines.

The relay waits for every END because the device clears its frames on
`room`: a machine that has not yet run the last frame would lose its keys.

**Settings.** The time limits are relay settings with these defaults:

| setting | default |
|---|---|
| `RELAY_GONE_S` | 5 |
| `RELAY_END_S` | 10 |
| `RELAY_STALL_S` | 60 |
| `RELAY_SILENT_S` | 30 |
| `RELAY_IDLE_S` | 600 |

They are environment variables for `relay.py`, and Worker `vars` for
`net.js`, so `wrangler dev` can shorten them for the tests.

### The production relay (`workers/site/net.js`)

`net.js` runs the same state machine in the `NetRoom` Durable Object. On
the free plan:

**Lobbies sleep.** IDLE is a constant line, so
`ctx.setWebSocketAutoResponse` answers it with `{"op":"pong"}` without
waking the object. The relay reads `getWebSocketAutoResponseTimestamp` for
the member's last-seen time when it wakes for something else.

- **Duration:** a quiet lobby costs none.
- **Requests:** Cloudflare's pricing does not say whether an auto-answered
  message counts as a request. If it does, IDLE costs at most 900 messages
  an hour per machine, which is 45 requests at the 20:1 rate.

**Alarms are armed only at state changes, plus a bounded number in a
match.**

- **Lobby:** the 9 and 10 minute idle times. Each event re-arms them, but
  at most once a minute.
- **Match:** the silence alarm, about every 5 s.
- **Never on each input.** Today's `net.js` re-arms on every input. Each
  re-arm is a row written, and the free plan allows 100,000 rows a day,
  which is about 50 minutes of 2-machine play. That is being hotfixed in
  mz-catalog to re-arm at most once a minute.

**Rows written per match-hour:**

- about 720 silence alarms;
- a handful of storage writes (start, gone, ENDs, back to the lobby);
- the registry reports.

That is about 750 an hour, or roughly 130 match-hours a day within 100,000
rows. Attachments are not storage rows; this needs to be confirmed when
implementing.

**Requests and duration in a match** are as today. Incoming WebSocket
messages count 20:1 against the 100,000 requests a day: about 6,000 an hour
for 2 machines, as `net.js` notes. An awake 128 MB object uses 13,000 GB-s
in about 28 hours. Lasting rooms add only the lobby's few messages per
event.

### The registry (#47, a sketch)

The registry is one more Durable Object class, `NetIndex`: a single
instance (`idFromName('index')`), migration `v2-netindex`, SQLite-backed
like `NetRoom`.

- **Stored per lasting room:** game, build, code, state (lobby or playing),
  the host's machine, the machines in the room, free seats, whether it is
  listed, and the time of the last report. Nothing that identifies a
  person.
- **Reports.** A room reports on events: becoming lasting, a join or
  leave, a match starting or ending, closing. Minor events are reported
  at most once a minute. A room also re-reports on any wake when its last
  report is more than 5 minutes old; that covers long matches and lobbies
  where only keys are pressed. Each report is one `fetch` to the index,
  which handles it in milliseconds. A room's life is some tens of reports.
- **Expiry.** An entry not updated for 11 minutes is dropped: hidden when
  read, and removed by an alarm every 15 minutes.
- **Reading.** `GET /net/rooms?game=16974` on the front Worker returns the
  listed lobby entries as JSON, cached for 10 s with the Cache API. That
  makes a few thousand index requests a day at most, however many people
  watch the page. The page filters by the build it runs.

The alternative is a `net_rooms` table in the D1 database `STATS` that the
relay already writes to: an upsert per report and a SELECT per cached read,
within D1's free limits, with no new class.

## The game's changes

### Core (`c/core/bomber.c`, `netplay.c`, `player.c`)

**The title.** In network mode the PLAYERS row is hidden. MODE, LOCAL and
the code entry (`lobby_enter_code`) stay. Error 7 reads
`ROOM NOT FOUND OR FULL`.

**A room session replaces `net_lobby`:**

```
create(slots 4) or join(code); HELLO
loop:
  lobby(): store LINEs, draw the 8 rows in the box each frame, apply SETUP,
           send KEYS / IDLE;
           st.state RUNNING after a SETUP -> net_ready for the seed -> play;
           BREAK -> leave, title;
           DROPPED / NOLINK -> leave, ROOM CLOSED / NO CONNECTION
  run_match() with seed, mode, table and delay from SETUP, net_slot from NETSTATUS
  after it: link lost -> leave, CONNECTION LOST, title
            BREAK     -> FORFEIT, lobby()  (the relay answers with room)
            relay ended it (device back in IN_ROOM) -> lobby(); the lines say why
            otherwise -> END, lobby()
```

`net_match_end` no longer leaves the room. `net_fail` treats IN_ROOM during
a match as "ended by the relay", not as a lost link.

**The lobby screen.** `title_frame` → `title_menu` → `draw_title_box`
clears the box every frame and draws the blinking PUSH SPACE and the
SELECT/CHANGE rows. The lines therefore need a store: 8 x 30 = 240 bytes of
static memory, drawn into the box every frame with `title_text` or
`title_text_hl`. The store replaces `lobby_box`'s three lines.

A smaller alternative is a lobby frame without `title_menu`. That needs
the rows under the box (20-23) cleared once, and a check that the title's
walking enemies never cross the box. It can be tried at step 4 if the 128K
needs the 240 bytes.

**The marker** is handled in the agreed-frame deal, `adapt_window`,
`players_stage_reset`, the deathmatch's last-player end, and the
`show_message` fallback, as described above.

**Size on the Z80 (sccz80).** The removed figures come from the current 48K
map; the added ones are estimates.

| | bytes |
|---|---|
| removed: `net_lobby` 1538, `lobby_messages` 512, `lobby_build_table` 346, `lobby_apply_rtt` 224, `lobby_send_table` 114, `bit_count` 62, `lobby_send_delay` 33, `lobby_send_hello` 33 | -2,862 code |
| removed: the lobby's statics (`l2`, `l3`, `lobby_extra`, `lobby_t`, `settings`) and strings | about -250 |
| added: the session loop and `lobby()` | +600 to +700 |
| added: LINE store and drawing, SETUP, END (`frame_no`, `state_hash`, the players' wins and scores) | +350 code, +240 static |
| added: the marker (deal, adapt, stage reset, the deathmatch end, the fallback) | +150 |
| **net** | **about -1,650 to -1,750** |

The 48K (about 130 bytes free) and the 128K (about 20) gain room. Measure
it with `__BSS_END_tail` and the stack watermark (`STACK_MIN`), as for any
core change. The lobby used to be the stack's peak, and its new buffers
are static.

### `netdev_soft.c` and `ws.c`

No change. They already handle a `room` outside create and join, any
`from`, and the marker as ordinary input, and `net_msg_send(127, …)` writes
`"to":127`. Step 4 must check that the IDLE line they write is byte for
byte the auto-response string; `put_u` and the lowercase `put_hex` produce
it.

### `netdev_card.c`, the MZPico and the Unicard firmware

No change. `net_poll` reads `net_slots * 4` bytes, and `net_slots` is 4 in
a lasting room.

These were checked in `MZPico-firmware/src/mz_devices/unicard_net.cpp`
(`handleLine`, `exec`) and in mz800emu's `unimgr_net.c`:

- a `room` with no command pending;
- `from` 127 and `to` 127;
- markers stored as ordinary input.

The STM32 Unicard firmware (`emu_NET.c`) is out of reach. It is assumed to
follow the same protocol document (see the open questions).

## Compatibility

| client \ relay | old relay (today) | new relay |
|---|---|---|
| 0.2.0-0.3.1, soft devices | today | today: a classic room on the same code path; `test_relay.py` passes unchanged |
| MZ-800 card firmware, old game | today | today (classic) |
| MZ-800 card firmware, new game | RELAY TOO OLD | lasting rooms, no firmware change |
| new game, soft devices | RELAY TOO OLD | lasting rooms |
| old and new in one room | BUILD MISMATCH | BUILD MISMATCH, either way round |
| Unicard (STM32) via `relay.py` TCP | today | old game: today; new game: expected to work, untested |

**The rollout order.** The production relay is deployed (step 3) before any
new client is released (step 5). That leaves RELAY TOO OLD to self-hosted
relays only.

**Old builds in the browser.** The 0.4.0 browser build cannot play with
0.3.x tapes and disks. The 0.3.1 web build should stay reachable for a
while, for example as a link on the BomberNet page (see the open questions).

## Test plan

**`relay/test_relay.py`**

Every existing case stays as it is, covering classic rooms on the new
relay. New cases, with the limits shortened through the relay settings:

- HELLO makes the room lasting; no HELLO keeps it classic.
- The lines: never more than 4 unacknowledged, and acknowledged by KEYS.
- No LINE reaches a member in a match.
- Member-to-member `msg` gets error 10.
- An unsolicited `room` carries every field.
- Host SPACE gives the slot dealing, then SETUP, then `start`, in that
  order. The mask is right, the seed is new, and the second match's frames
  start from 0.
- Joining in LOBBY and in RUNNING: no inputs until the next match. A
  rejoiner given a gone slot causes no clash.
- Leaving in the lobby passes the host on.
- A fifth member gets error 7.
- Socket close, FORFEIT (which brings an immediate `room`) and the stall
  rule each produce markers from F. A member that never sent anything gets
  F = 0.
- These are never marked: the waiting members; a member that is one frame
  behind a healthy one; a member that is late after a long gap without
  input (a simulated bonus count with a 2 s skew); C after A's markers.
  A stall of everyone marks nobody.
- A forfeiter's KEYS keep it in the room beyond 30 s.
- A JSON member and a binary member see the same frames and data.
- A member that is gone or has forfeited gets no further input lines.
- Matching ENDs add the score and send `room` to each member. Differing
  ENDs give no score. A missing END is closed after the wait.
- Inputs and markers keep flowing in ENDING.
- `desync`, an empty roster, and 60 s without input each return the room
  to the lobby.
- The idle warning and the close.
- IDLE gets `pong`.

The same file runs against `wrangler dev` for `net.js`, with its `vars`
shortened. The test file already supports that URL scheme.

**Emulator matches in Python**

- `tools/lockstep_zx.py` and `tools/lockstep_test.py` (the MZ-800 with its
  emulated card) get `MATCHES=3`: three matches in a row, with the hashes
  compared in each.
- `CUT_AT` now expects the other machine to play on, with the gone player
  dying in the same frame on both, and a stall shorter than its 10 s.
- Both `CUT_AT` and `MATCHES` include a co-op stage clear, with its bonus
  count and the machines at different speeds (48K with tones against a
  browser or a PC). No healthy machine may be marked gone after it.
- A cut at frame 0 checks F = 0.
- `BREAK_AT` means forfeit.
- A run where P1 is gone and the link is lost later checks that CONNECTION
  LOST can still be dismissed.
- The 4-player CI runs keep `STACK_MIN=150` / `100`, and
  `tools/check_sizes.py` keeps its limits.

**Cross-play**

- `tools/crossplay.py` grows to three machines (mz, zx, web), to cover
  joining and leaving between matches and a machine lost in the middle of a
  match.
- `tools/browser_match.mjs` plays two matches in a row.

**Compatibility**

- `lockstep_zx.py` with `A_BUILD` and `B_BUILD` of 0.3.1, against the new
  relay, behaves as today.
- 0.3.1 against the new build gives BUILD MISMATCH.
- The new build against `relay.py` from v0.3.1 gives RELAY TOO OLD.

**Real machines** (the "done when" of #41): an MZ-800 with an MZPico, a 48K
Spectrum and the browser, first on the staging relay and then on mzpico.com.
The session covers several matches, a join, a leave and a pulled cable.

## Steps, one PR each

1. **This document.** No code.
2. **The protocol and the reference relay.**
   - The "Lasting rooms" section in `docs/net-protocol.md`.
   - Lasting rooms in `relay/relay.py`, with the settings.
   - The new `test_relay.py` cases.

   There is no game change. CI's existing tests show that the old behaviour
   holds.
3. **The production relay** (mz-catalog).
   - The same changes in `net.js`.
   - The auto-response, the alarm rule and the attachments.

   It is tested with `test_relay.py` against `wrangler dev`, then on
   staging, then deployed. Old clients are not affected.
4. **The game's lobby.**
   - The room session, the LINE store, SETUP, KEYS and END.
   - The return to the lobby after a match.
   - The title's PLAYERS row and the error 7 text.
   - The `BUILD_ID` change.
   - `docs/setup/README.md`: the lobby, and the messages ROOM NOT FOUND OR
     FULL, ROOM CLOSED and RELAY TOO OLD.

   It is tested with `MATCHES=3`, joins and leaves between matches, and the
   sizes. These builds stay in CI only. This step frees the memory that
   step 5 uses.
5. **The marker in the game.**
   - The agreed-frame deal, the delay adjustment and the stage reset.
   - The deathmatch's last-player end and the `show_message` fallback.
   - FORFEIT on BREAK.
   - `BUILD_ID` changes again.

   It is tested with `CUT_AT`, `BREAK_AT`, three-machine cross-play and the
   real machines. This is the 0.4.0 release, with the 0.3.1 web build kept
   reachable.
6. **The registry** (mz-catalog): `NetIndex` or the D1 table, the rooms'
   reports, and `GET /net/rooms`.
7. **Later, separately:** the open-rooms list and the join button on the
   BomberNet page (#47), then #48.

## Open questions for the owner

1. **BREAK in a match.** I propose that it forfeits: the machine's players
   drop out, and the machine returns to the room's lobby at once. The
   alternative is to leave the room, as BREAK does in the lobby.
2. **A lost or forfeiting player.** I propose that the player dies at F and
   is out for the rest of the match. #45 also allows "stands still", which
   would leave a deathmatch round to be won by bombing a statue.
3. **A deathmatch with one player left.** The survivor takes the current
   round (`round_winner` already gives it), and I propose that at the next
   round start the one left wins the match, which counts in the room's
   score. The alternative is to end the match with no winner and no score.
4. **Who can start.** I propose the host, once two or more machines are in.
   Should two local players on one machine also be enough? Should the
   others have to press READY as well, or is the host enough, as #44 says?
5. **Scores.** I propose matches won per player in a deathmatch and the best
   score in co-op, per machine and local player, lost when the machine
   leaves. Should a machine that rejoins get its score back? Nothing
   identifies it beyond the machine type.
6. **Listing.** Should lasting rooms be listed on mzpico.com by default,
   with a host key in the lobby to hide the room? Listing makes the code
   public.
7. **The registry.** A `NetIndex` Durable Object or a D1 table in `STATS`?
8. **The limits.**
   - A member is gone when it is the lowest and everyone ahead of it has
     stalled for 5 s. The 5 s must stay above the worst skew between
     machines after a co-op bonus count.
   - ENDING waits 10 s.
   - RUNNING returns to the lobby after 60 s without input.
   - A silent lobby member is removed after 30 s.
   - An idle room closes at 10 minutes, with a warning at 9.
   - IDLE goes every 4 s.
9. **A full room.** I propose that a fifth machine is refused, shown as
   ROOM NOT FOUND OR FULL. Today it becomes a spectator, which the game does
   not handle well.
10. **Build ids.** 0.4.0 does not play with 0.3.x in either direction, and
    does not keep 0.3.x's lobby. How long should the 0.3.1 web build stay
    reachable, and where?
11. **The Unicard (STM32).** Its NET firmware is out of reach. Can someone
    with a Unicard confirm that it handles a `room` line outside
    create/join and `from` 127, as the MZPico does?
12. **A game-specific relay.** The relay would have a generic layer
    (address 127, the window, LINE, KEYS, IDLE, the marker, start by key)
    and a BomberNet module for game id 0x424E (the content of the lines,
    SETUP, END and the scores). Is that split acceptable for a relay that
    was meant to be game-independent?
