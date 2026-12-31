# Lasting rooms: the design

Status: the design for #41 (#42-#47), with the owner's decisions folded in
(see "Decisions" at the end). Step 2 is implemented: the protocol is in
`docs/net-protocol.md` ("Lasting rooms"), and the reference relay
`relay/relay.py` runs it (`relay/test_rooms.py`). Step 3, the production relay's
lasting rooms, is in mz-catalog's `workers/site/net-rooms.js`, on staging.
Step 4, the registry with the list room, the aliases, the failed-join
limit and `GET /net/rooms`, is in mz-catalog's `workers/site/net-registry.js`
and `net-list.js`, on staging (see "As built at step 4"). Step 5 is implemented: the game's lobby (`c/core/bomber.c`),
tested by `tools/lobby_test.py` (networked machines on the PC) and the
emulator harnesses. Step 6's game side is implemented: the gone marker in
the game (`c/core/netplay.c`'s deal, `players_stage_reset`, the
deathmatch's last-player end) with `BUILD_ID` 0x0800, together with #65
(a player steps on the first frame its key is down); the 0.4.0 release
is still to come. Players' names (see "Names") come with 0.4.0 too, in the
same `BUILD_ID`.

## Goals and non-goals

Goals:

- A room plays several matches in a row; when a match ends, every machine
  goes back to the room's lobby instead of the title (#42).
- Machines join and leave between matches, and the seats are dealt anew for
  each match (#43).
- The host starts the match. There is no fixed player count: whoever is in
  plays, with their machines' local players, up to four players. A member
  can sit a match out (#44).
- A machine lost in the middle of a match no longer ends it for everybody:
  its players drop out in the same frame on every machine, and the others
  play on (#45).
- The relay drives the lobby. It sends the lines, the machine draws them and
  sends its keys back. The lobby's features change on the relay without new
  builds, and the 8-bit machines' lobby code gets smaller (#46).
- Players find a room without a code being passed around:
  - a list of the open rooms on the machine itself;
  - host-chosen codes;
  - private rooms;
  - the registry behind them, which a list on mzpico.com can later use
    (#47).
- Old clients (0.2.0 to 0.3.1) and the MZ-800's card firmware keep working
  unchanged against the new relay.

Non-goals:

- **Joining a match under way.** A late joiner waits in the lobby and plays
  from the next match.
- **Changes to the MZPico or Unicard firmware.** Everything goes over the
  existing card commands (0xA0-0xA9).
- **The mzpico.com page's room list and join button** (#47). This is a later
  step, and so are named rooms for events and watching (#48).
- **Old and new clients in one room.** The build id changes, so they meet
  only as BUILD MISMATCH.

## A session, as the players see it

1. **Create.** Ann, on an MZ-800, sets NETWORK to HOST and presses SPACE.
   The PLAYERS row is gone in network mode; MODE and LOCAL stay. The
   code-entry screen appears. Ann types ANNA and presses SPACE; SPACE alone
   would keep a random code. The lobby box opens under the title logo, 8
   rows of 30 columns:

   ```
   ROOM ANNA           DEATHMATCH
   1 MZ-800                     0



        WAITING FOR PLAYERS
             LISTED YES
    LEFT RIGHT MODE  BREAK LEAVE
   ```

   Row 0 is the room, rows 1-4 the machines (a member's own row
   highlighted, its scores on the right), row 5 what is happening, rows 6
   and 7 the keys. The host's lobby is a menu, as the title is: a cursor
   bar, here on row 0, which UP and DOWN move and LEFT and RIGHT change
   (see "Keys and rates"). These are `relay.py`'s lines; they can change on
   the relay without a new build.

   If another room already uses ANNA, row 0 says `ANNA TAKEN - ROOM KQZT`
   and the room keeps its random code.
2. **Join from the list.** Bob, on a 48K Spectrum, sets JOIN and presses
   SPACE without typing a code. The open rooms appear in the box, one per
   line:

   ```
   OPEN ROOMS          PAGE 1 OF 1
   ANNA  DM  1P  WAIT
     MZ800
   ```

   Bob moves the highlight with UP and DOWN and presses SPACE. His machine
   leaves the list and joins ANNA the normal way. Both lobbies now list
   `2 ZX SPECTRUM 48K`. Ann's last row becomes `SPACE START  BREAK LEAVE`,
   and Bob's says `MACHINE 1 STARTS  BREAK LEAVE`.
3. **Start.** Ann presses SPACE (or fire on her joystick). Two players are
   enough, and two on one machine would do too. For 4 seconds every lobby
   counts down: `MATCH STARTS IN 4` and `PRESS BREAK TO SIT OUT`. On Ann's
   screen the second row reads `BREAK CANCELS`. Nobody presses BREAK, so
   the match starts with Ann as P1 and Bob as P2, at the delay the relay
   measured (`DELAY 120MS` in the lobby).
4. **Rematch.** A deathmatch ends with the `PLAYER 1 WINS / THE MATCH`
   box, which waits for fire as today. A co-op match ends at game over with
   no box, also as today. Both machines are back in the lobby, which shows
   the scores: Ann `1`, Bob `0`.
5. **Someone joins, someone sits out.** Cid, in the browser, types ANNA
   while a match runs. His lobby says `MATCH RUNNING - YOU PLAY NEXT`. At
   the next start Bob is making tea, and Cid presses BREAK during the
   countdown. The match is Ann against Bob's idle player. Cid's lobby says
   `YOU SIT OUT THIS MATCH`, and he plays in the next one. Bob's machine
   sent no keys through that match, so the lobby shows it as `AWAY` and it
   sits out the next match by itself. When Bob comes back he presses any
   key, and AWAY is gone.
6. **Someone is lost.** Bob's Wi-Fi drops in the middle of a match. Ann's
   and Cid's screens stand still, showing the waiting sign, for about 6 s.
   Then Bob's player dies on both screens in the same frame, and they play
   on. Bob's Spectrum shows CONNECTION LOST after its own 10 s and returns
   to the title. Bob can join again for the next match, and his score
   starts from 0.
7. **Someone forfeits.** Cid presses BREAK during a match. His player drops
   out as Bob's did, and his machine goes straight back to the lobby.
8. **The host leaves.** Ann presses BREAK in the lobby and goes to the
   title. The member who has been in the room longest becomes the host, and
   gets the start row and the LISTED row.
9. **Private.** The host sets `LISTED NO`. The room disappears from every
   list, and only people told the code ANNA can join it.
10. **Idle.** If nobody starts a match or presses a key for 9 minutes, the
    lobby says `ROOM CLOSES IN 1 MIN`. At 10 minutes the room closes, and
    every machine shows ROOM CLOSED and returns to the title.

## Protocol changes

### Room kinds, and telling old clients from new

A room is **classic** until its creator sends a relay HELLO (described
below). A classic room behaves exactly as today: everyone readies up,
`start` comes when all are ready, and `dropped` ends the match. Old clients
never send HELLO, so on the new relay they get today's rooms, unchanged.

A new client sends HELLO right after the `room` reply. That makes the room
**lasting**, long before anybody could type the code to join. HELLO is a
message, not a URL parameter or a field in `create`, because the MZPico
firmware builds the URL and the create line itself (`unicard_net.cpp`: game,
build, slots, bytes, settings and nothing else). A message is the only thing
every client can add.

An old client meets a lasting room only by joining one with its code. The
build ids differ, so it gets error 6, which shows as BUILD MISMATCH. A new
client joining a classic room gets the same error. The new game shows that
error with a hint: `BUILD MISMATCH` and `UPDATE TO THE LATEST VERSION`
(28 characters).

### Messages to and from the relay: slot 127

Both relays already carry opaque `msg`s. The address **127** means "the
relay itself":

- **Up:** NETMSG with `to` = 127, which the card and the soft device both
  write as `{"op":"msg","to":127,"data":"<hex>"}`. The relay consumes it and
  never forwards it. An old relay finds no member in slot 127 and drops the
  message silently (`relay.py`: `to in room.members`; `net.js`:
  `members().get(to)`).
- **Down:** `{"op":"msg","from":127,"data":"<hex>"}`, which NETRECV reads as
  from = 127.

Why 127: the firmware stores `from` as a byte from `strtol`, and 0xFF (-1)
means "no message" in NETRECV. The lobby code of 0.2.0 to 0.3.1 also
ignores any `from` of 4 or more.

**The window.** The card queues at most 4 messages (`MSG_QUEUE` in the
firmware, `MSGQ` in `netdev_soft.c`) and drops any more silently. The relay
therefore keeps at most 4 of its own messages unacknowledged per member:

- every KEYS carries the number of relay messages received (mod 256);
- the relay sends only while `sent - acked < 4`;
- the relay ignores an acknowledgement above what it has sent.

**Counts start at 0 on each join.** Neither the card nor `netdev_soft.c`
clears its message queue on leave (`msg_head_`/`msg_tail_`,
`mq_head`/`mq_tail`). Lines from the previous room could therefore be read
in the next one, and counted in its acknowledgement. The window would then
read about 255 and stay blocked. Three rules prevent that:

- the relay sends nothing to a viewer after GO;
- the game drains the queue (NETRECV until empty) after every `net_leave`;
- the game sets its received count to 0 on every join.

For the same reason a lasting room refuses member-to-member `msg`s with
error 10. The new game does not use them.

Up (machine to relay), byte 0 is the kind:

| kind | bytes | when |
|---|---|---|
| 0x80 IDLE | `80` | the heartbeat, every 64 lobby frames (about 4 s) if nothing else went up. Always the exact line `{"op":"msg","to":127,"data":"80"}`, so the production relay can answer it without waking (see "The production relay") |
| 0x81 HELLO | `81, version (1), local players 1..3, mode (0 co-op, 1 deathmatch), code[4], name[8]` | once, after `room`. `code` is the host's chosen code; zeros mean random (from joiners always zeros). `name`, from 0.4.0, is optional: see "Names" |
| 0x82 KEYS | `82, keys, received count` | when the keys change, or once more in a lobby frame when relay messages arrived in it, as soon as they are taken. `keys` is the `KEY_*` bits of `plat_keys_a()` OR'd with `input_read` of player 1's input, so a joystick host can start. Bit 0x80 is BREAK, sent only while the relay asks for it (FLAGS). The relay acts on key edges only, and whenever 0x80 is set it ignores SPACE: on the Spectrum, BREAK is CAPS SHIFT+SPACE |
| 0x83 END | `83, frame lo, frame hi, hash lo, hash hi, mode, stage, then 4 x (wins, score lo, score hi)` (19 bytes) | once, when the match is over on this machine |
| 0x84 FORFEIT | `84` | BREAK in a match |

Down (relay to machine). LINEs and FLAGS go only to members in the lobby
state, never to a machine playing a match: the game does not read messages
then, and lines left in the queue would be drawn late.

| kind | bytes | meaning |
|---|---|---|
| 0x00 NOP | `00` | nothing to draw. Counted and acknowledged; the relay samples the round trip with it |
| 0x01 LINE | `01, row (bits 0-2) + 0x80 for highlight, up to 30 characters` | replaces lobby row 0..7. A shorter text leaves the rest of the row blank |
| 0x02 SETUP | `02, mode, total players 1..4, table[4], delay 1..8` | the next match, sent right before `start`. `table` is the game's existing seat table: one byte per player, `slot * 4 + local index`, 0xFF for none |
| 0x03 GO | `03, code[4]` | leave this room and join that code the normal way (the list room) |
| 0x04 FLAGS | `04, flags` | bit 0: BREAK goes to the relay as a KEYS bit instead of leaving the room (during the start countdown, and on the host's machine while a removal is armed). The relay sends it at the start of the countdown and clears it at the end; for the host, at an arm and at the disarm or the removal |
| 0x05 MENU | `05, first rows, all rows, keys number` | lobby version 2: the rows UP and DOWN move the highlight to (a bit each), every row of those entries, and the number of the last KEYS with a key pressed that the relay has taken (KEYS' fourth byte); the machine moves the highlight itself at a press and shows it there until MENU counts that press (docs/net-protocol.md) |

**Lines.** The lobby box holds 8 rows of 30 columns (today's title box,
`MENU_W` 34, minus the frame and a margin). The characters are those that
`title_text` and `title_text_inv` draw on every port: `A`-`Z`, `0`-`9`,
space and `-`. Anything else becomes a space. Lowercase, `.`, `/`, `:` and
the arrows are not available. A highlighted row is a bar in inverse video
(dark text on a light bar, the box's full width; the title's inverse codes,
core/video.c). The yellow of the menu's values was too weak a mark for it.
The relay pads and centres, and each member gets its own text: only the
host sees `SPACE START` and the LISTED row.

**Keys and rates.** The host's lobby is a menu, as the title menu is
(Decision 19). Its keys:

- SPACE or fire starts the countdown **when pressed**, with 2 or more
  players. A SPACE held from a match, or across a BREAK, is no press;
- UP and DOWN move a cursor bar over the host's rows: MODE (row 0), the
  other machines' rows (2 to 4) and LISTED (row 6). It stops at the top
  and the bottom. A permanent room has no LISTED stop. The cursor starts
  on MODE and goes back to it after each match, and the host's own row is
  not highlighted (the bar is the cursor), in the countdown and a match
  too, where the keys move nothing;
- LEFT or RIGHT changes the cursor's row: on MODE the mode, on LISTED
  LISTED, on a machine it arms that machine's removal, and a second LEFT
  or RIGHT removes it (see "The host removes a machine");
- during the countdown, BREAK cancels.

A joystick that drifts as fire is pressed still starts: fire is acted on
first in a KEYS that has both, and a drift a read earlier only moves the
cursor.

Another member's BREAK during the countdown sits that member out. BREAK at
any other time is handled locally: in the lobby it leaves the room. In the
list room, UP and DOWN move and LEFT and RIGHT page.

**The key's tone.** The machine plays the title menu's tone when the relay
answers a press, not when the key goes down: a press arms it for 24 lobby
frames (about 1.4 s: a pick from the list takes two round trips, up to
8 x 60 ms each at the delay's most, and the join), and the next highlighted row's LINE or FLAGS change
plays it. Every key the relay acts on changes one of them (the cursor bar,
MODE, LISTED, REMOVE, a joiner's own row as AWAY goes or SITS OUT
comes, the list's highlighted room, the room picked as it opens; the
countdown's start and cancel are FLAGS), so a key that does nothing is
silent: a joiner's arrows, UP on the list's first room. In the countdown
only BREAK arms it on a member's machine (FLAGS set, the room not hosted
from this machine's title), and no tone plays once SETUP has come: the
countdown's end, FLAGS off and the rows of a member who sits out, would
answer a key pressed in its last second. A pick that fails (the room full)
clears it. A host that joined (a permanent room, or the host before it
left) gets no tone for disarming a removal. No protocol change:
the relay already sends only the rows that changed. The tone comes a round
trip after the press, and a highlighted row or FLAGS changed by someone
else in that time (a machine going AWAY under the host's cursor, the
host starting the countdown) gives it too. Two presses inside one round
trip give one tone, and a key whose only effect is the host's AWAY going
is silent (the host's own row is not highlighted).

**A held BREAK.** `plat_key_char()` and `plat_break()` read the key's level
on the ZX and the MZ, and a held ESC repeats on the PC. If one press of
BREAK lasted across a change of meaning, it would act twice. Three cases
would throw the player out of the room:

- the host cancels, and FLAGS-off arrives a round trip later while the key
  is still down;
- a member sits out near the countdown's end;
- a forfeit, which now goes straight to `lobby()` without today's 40-frame
  MATCH LEFT box.

The rule: after any FLAGS change, and on entering `lobby()` from a match,
the game **ignores BREAK until it has seen the key released**. On the
relay's side, edges only and "0x80 wins over SPACE" mean that a cancel
cannot restart the countdown.

A quiet lobby sends one IDLE every 4 s per machine. A change costs one LINE
per changed row and one KEYS in reply. The first screen takes two windows,
about one round trip.

**The delay.** The relay samples each member's round trip: the time from a
NOP to the KEYS that acknowledges it. As with today's host ping, this
includes the machine's own polling. It sends 4 NOPs, one at a time, when a
member joins (after its HELLO), and 4 more each time the member is back in
the lobby after a match. A KEYS that acknowledges a NOP gives a sample from
the newest NOP it acknowledges, also when a line went after that NOP (a
row can change while a NOP is on its way). A NOP still on its way when a
match starts, or when the member comes back to the lobby, is forgotten:
the game leaves for the match on SETUP without a KEYS, so its first KEYS
afterwards would time the whole match. A sample over 2 s counts as 2 s
(still delay 8, for a very slow link). Lines are not sampled: a window
of up to four 32-byte lines takes far longer on a slow link (a modem, the
WiC64) than a match's input lines, and made the first delay 5 to 8 where
0.3.x measured 1 to 3 (step 5's harnesses).
Each member's figure is the largest of its newest 4 samples; a member with
no sample yet counts as 180 ms, the round trip of the default delay 3,
rather than being left out. Take `r1` and `r2` as the two largest figures
of the match's machines. The match delay is then `ceil((r1 + r2) / 2 / 60 ms)`,
clamped to 1..8. That is today's `ceil(rtt / 2)` for the worst pair of
machines. A match of one machine (two local players on it) has only `r1`:
its delay is `ceil(r1 / 60 ms)`, clamped the same way, since its own lines
still go to the relay and back. The in-match adjustment (`netplay.c`) is unchanged.

### Existing ops in a lasting room

| op | change |
|---|---|
| `create` | new clients send `slots` 4 (the most machines) and empty `settings`. The mode and the chosen code come with HELLO |
| `join` | a fifth present member gets error 7. The card passes on only the error code, and 7 already means unknown or full, so the new game shows `ROOM NOT FOUND OR FULL`. Joining while a match runs is allowed: the member waits in the lobby |
| `room` | the relay also sends it **outside create and join**, to put a device back into IN_ROOM. That happens at the end of every match, to a forfeiter at once, and before a start when the member's slot changes. It always carries every field: `{"op":"room","code":C,"slot":s,"slots":4,"bytes":4,"settings":""}`. The firmware, mz800emu and `netdev_soft.c` clear the code if it is missing. All three handle a `room` with no command pending: state IN_ROOM, `started` and the frames cleared, the new slot taken, the messages kept |
| `ready` | ignored; the host starts with a key |
| `start` | sent at the end of the countdown: `seed` (new, random), `frame` 0, `mask` = the slots of the match's roster |
| `input` | relayed only to the roster members still in the match. The relay also writes the gone marker (below) |
| `dropped` | never sent to the other members of a lasting room. Only to a member the relay removes (its own slot), and as `slot: -1` to everyone when the room closes. Old devices take any `dropped` as the end of the match |
| `desync` | as today. The relay then ends the match (see the state machine) |
| `msg` between members | refused with error 10 (see "The window") |
| `pong` | the answer to IDLE: `{"op":"pong"}`. Both devices ignore unknown ops |

### Starting, and sitting out (#44)

The host may start once the lobby holds **2 or more players**: the sum of
the members' local players, so two on one machine are enough. Nobody else
readies up. When the host starts:

1. **Countdown.** The relay sends FLAGS (BREAK to the relay) to every lobby
   member and records which members are eligible: those present when the
   host started. The 4 s count starts once every eligible member
   has acknowledged FLAGS, or after 2 s at most (a member whose window is
   full, or that does not answer, would otherwise miss its chance to sit
   out; one that has not acknowledged by then plays, or is lost as usual).
   It then counts down, rewriting two rows each second:
   `MATCH STARTS IN 4` and `PRESS BREAK TO SIT OUT`. On the host's screen
   the second row reads `BREAK CANCELS`.
2. **Sitting out.** A member's BREAK during the countdown marks it as
   sitting out this match, and its rows read `YOU SIT OUT THIS MATCH`.
   Another BREAK during the countdown undoes that. A member sitting out
   stays in the lobby and is not in the roster: no slot in the mask, no
   input lines. During the match it gets lines like a member who joined
   late. It is in the next start again unless it sits out once more.
3. **Cancelling.** Any of these cancels the countdown:
   - the host's BREAK;
   - a countdown that ends with fewer than 2 players among the members
     neither AWAY nor sitting out (`NOT ENOUGH PLAYERS`);
   - the host leaving during the countdown. The next member in join order
     becomes host, and may start again.

   Members who join during the countdown get no FLAGS and are not
   eligible. Their BREAK leaves the room, and they play from the next
   match.
4. **The start.** FLAGS goes off, and the start goes on as in the state
   machine.

**AWAY.** A member whose people have left the machine cannot press
BREAK. The BomberNet module therefore watches each seated roster member's
player bytes (bytes 0-2 of its slot, never the marker) during a match:

- **Marking.** If they were all zero through the whole match, the member is
  marked **AWAY** when the room returns to the lobby. Only a match that
  ended with agreeing ENDs counts: a void match (a desync, no input for
  60 s) marks nobody. Its row on every screen shows `AWAY`, and its own
  screen says `AWAY - PRESS ANY KEY`.
- **Not playing.** An AWAY member sits out the next match automatically,
  as if it had pressed BREAK, and its players do not count towards the 2
  needed to start.
- **Clearing.** Any key from that machine clears AWAY: a KEYS message with
  any bit set, at any time, the countdown included.
- **Who is never marked.** Members that forfeited, members gone in the
  match, and seatless watchers.
- **Surviving hibernation.** The "nonzero seen" flag is written into the
  member's socket attachment the first time it becomes true, so there is
  one write per member per match.

"No key in the lobby for some minutes" would be the wrong signal: it would
also catch a present player who is just waiting.

### The host removes a machine

A room is the host's: someone who joined to spoil it, or a machine left
behind in it, can be removed. The relay draws the whole lobby and reads every
member's KEYS, so this is the relay's alone, with the key bits every game
build already sends (UP, DOWN, LEFT, RIGHT, SPACE; BREAK reaches the relay
only while FLAGS asks for it). With the host's lobby a menu (Decision 19):

- the host moves the cursor with DOWN (or UP) onto a machine's row; row 4
  then reads `LEFT OR RIGHT TO REMOVE`;
- LEFT or RIGHT arms the removal: the row reads `REMOVE` at its right, and
  rows 5 to 7 read `REMOVE MACHINE 2`, `LEFT OR RIGHT AGAIN - YES`,
  `UP DOWN OR SPACE - NO`. The relay sends FLAGS with `FLAG_BREAK`
  meanwhile, as in the countdown, so that the host's BREAK comes to the
  relay instead of leaving the room;
- a second LEFT or RIGHT removes the machine, once the arm has been on the
  host's screen: the relay takes it only 250 ms or more after the arm, and
  after the host acknowledged every message that drew the arm: its FLAGS,
  and the lines of `REMOVE` and rows 5 to 7, which go out after the FLAGS
  and may wait for room in the window. A sooner one (a double tap, a
  bouncing stick, two presses meant for MODE, one while the window was
  full) only arms. The cursor stays on the row, now the next machine's, unarmed:
  a third press would only arm that one;
- UP, DOWN, SPACE or BREAK disarm it instead (UP and DOWN move on as well,
  SPACE does not start). So does the machine leaving by itself; the cursor
  then stays at its place too (the next machine; MODE only when no other
  machine is left), and LEFT and RIGHT do nothing until the host has
  acknowledged that new drawing, 250 ms at least: a confirm already on its
  way does not toggle the mode, nor arm the next machine. Each
  disarm sends FLAGS 0. A BREAK pressed before the arm's FLAGS has arrived
  still leaves the room, as BREAK in the lobby always did.

The FLAGS change needs no game change: every 0.4.0 build (rc1 included)
takes FLAGS at any time in the lobby, sends BREAK as a KEYS bit while it is
on, and ignores BREAK after any FLAGS change until the key is let go.

Only in the lobby: while a match runs (the host sat it out or forfeited)
the keys do nothing. The host leaving makes the next member host, who may
remove in turn.

Row 4 reads `DOWN TO A MACHINE TO REMOVE` on the host's screen while 2 or 3
machines are in and the cursor is not on a machine (the free row below the
members; a full room has none, and docs/setup/README.md says it too).

Until December 2026 (0.4.0-rc1's first relay) removing was a chord: SPACE
held, UP or DOWN moved a marker, LEFT or RIGHT removed, and SPACE started
when it was let go. A joystick drifting as fire was pressed turned a start
into a marker, and the release then started nothing.

The removed machine is out of the room at once: its row and its local
players leave everyone's lobby, the registry row follows. Its own rows 5 to
7 read `THE HOST REMOVED THIS MACHINE` (what its window takes: it is closed
anyway); 2 s later it gets `dropped` with its slot and `"reason":"removed"`,
and the connection closes. The game has no other text for it and needs no
new one: it shows `ROOM CLOSED` / `OR CONNECTION LOST` for 3 s, then the
title.

**Not straight back.** For `RELAY_REMOVED_S` (60 s) the room refuses a
join from the removed machine's address with error 7 (`removed by the
host`; the game shows `ROOM NOT FOUND OR FULL`, and from the list room it
goes back to the list). The block is per room and per address, IPv6 per
/64, as the failed-join limit counts:

- per room, because the host's say reaches no further than its room: the
  machine may host or join any other;
- per address, because it is the only thing the relay knows a machine by
  (no accounts, Decision 5). A new address (a phone's mobile data) gets
  round it; a block on anything finer would be as easy to shed, and one
  coarser would shut out strangers;
- in the room's own record, so it costs nothing in D1: `relay.py` keeps the
  address in memory; `net.js` never stores the address. It stores an
  HMAC-SHA-256 of it (IPv6: of its /64), keyed with the site's secret
  `STATS_SALT` and cut to 128 bits, the same key the failed-join limit uses:
  in each member's socket attachment while it is in the room, and, after a
  removal, in the room's stored record (written anyway when the members
  change, so it survives an eviction) until the block ends, when an alarm
  drops it. The limiter likewise forgets its counts and blocks at the end of
  their window. Without `STATS_SALT` no hash is kept and nothing is blocked.

Two machines behind one address (a household, a carrier's NAT) share the
fate: the one still in the room stays, but neither can join it again in
that minute.

### The gone marker (#45)

**The roster.** At `start` the relay fixes the match's **roster**: each
member that was eligible when the countdown began (present when the host
started), is still present, did not sit out, and is not AWAY at its end (a
key during the countdown clears AWAY), together with the slot it plays in. Members who joined during the countdown wait for the next
match. The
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
frame below F has already gone out. The relay refuses a frame more than 16
past a member's highest (or above 65535), and writes markers at most 16 at
a time, the rest with the next inputs: a member's frames come one after
another, and one line with a huge frame number must not cost the relay that
many markers. (The devices hold 32 frames from the one they deal next, more
than the 2 x delay + 1 a peer's keys can be ahead of it.)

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
| JSON | `{"op":"input","frame":F,"slot":s,"data":"ffffffff"}`, in the usual field order (the MZ-800 card's; the software network device has had binary lines only since #130) |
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
     at least 6 s (`RELAY_GONE_S`; 5 s up to 0.4.0-rc2).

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
  D's frames, stall again, and the rule marks D 6 s later. Their own 10 s
  timer restarts with each wait.
- **No stretch without lockstep input.** A co-op stage clear runs
  `idle_frames(20)` and `time_bonus()`, up to about 120 frames (about 7 s
  with a full timer), and a round's or a stage's end runs idle frames too.
  The design first had every machine silent through them, trusting that
  the first to finish waits only for the skew. That fails when two healthy
  machines are a frame apart as the stretch begins (below): everybody
  ahead is silent for 7 s, and the one behind is marked gone after 5 s (the threshold then)
  (step 6's review reproduced it with a delay switch in flight at the
  clear). So since step 6 every such frame is a lockstep step as well
  (`net_step` in `bomber.c`): its vector is polled and dealt, the gone
  marker counts, and its keys go unused. Nobody goes silent, and a slow
  machine slows the others down instead of falling behind. Only the
  match's start remains, where some machines' frame 0..D-1 lines can come
  a little late.

  The threshold must still stay above the worst skew of a start, and
  above a slow machine's hiccup. The tests check a co-op stage clear with
  a delay switch in flight (`tools/lobby_test.py` coop_switch).
- **Two healthy machines a frame apart.** When the delay changes, the host
  switches at the end of the window and the joiners D frames later, so two
  healthy stalled machines can be one frame apart. Only the lowest is a
  candidate, and only while everyone ahead of it is stalled, so the lower
  healthy machine is not marked along with the lost one.
- **The whole link stalls.** Nobody can be marked, and the machines' own
  10 s limit applies.

**Timing.** The machines give up 10 s after their own wait began
(`WAIT_START` at the top of each step, just before its send), and the relay
must decide well before that, or a waiting machine shows CONNECTION LOST for
a loss the relay was about to settle. The relay decides `RELAY_GONE_S` after
the last of the others went silent, plus the alarm's lateness (the Durable
Object's alarm: tens of ms; `relay.py`: up to its 1 s tick); the markers
need one more hop. Against the earliest waiting machine's 10 s that costs:
the threshold, the spread of the others' last sends (they stall within the
input window: up to 2 x 8 + 1 frames, about 1 s at the delay's most), two
hops (under 0.2 s each) and the alarm's lateness. At 6 s: about 2.5 s to
spare on the Durable Object, 1.6 s on `relay.py`. The machines' clocks only
make it later (a coarse clock, a check every 16 polls, an emulator below
real time).

The threshold is a trade-off. It is how long the others stand still for a
real loss, and also the longest pause a healthy machine may take: a pause
of the threshold or more and that machine is marked gone, shows CONNECTION
LOST when it resumes, and the others play on. Measured with four netsim
machines at 60 ms frames: at 5 s a pause of 4.5 s was waited out and one
of 6 s marked gone. Such pauses happen: FuseX on Windows stops emulating
while its window is minimised, moved or its menu open; a Pico W's TCP
retransmission after a Wi-Fi hiccup. 0.4.0-rc2 had 5 s; since then 6 s. 7 s
would leave about 0.6 s on `relay.py`, too little; 8 s nothing.

**The alarm.** The production Durable Object has a **single alarm**, always
set to the earliest of its deadlines:

- the silence check;
- the 10 s of ENDING;
- the 60 s without input;
- the lobby's idle warning and close.

The silence deadline in a match is the latest last-seen time of the members
ahead of the lowest, plus `RELAY_GONE_S`. When all active members are level, nobody
can be lost until one of them sends again, so it is the time of the check
plus the threshold (the oldest last-seen time plus it would be past already, and the
alarm would poll). In normal
play this fires about every 6 s.

`relay.py` ticks once a second instead and decides between 6 and 7 s. A
fixed 5 s alarm with a 6 s threshold would decide anywhere from 6 to 11 s
and miss the machines' 10 s. A threshold below 5 s would start to catch
real hiccups: the Atari's SIO, a browser tab that stalls for a moment, the
skew of a bonus count.

**What the game does.** It tests byte 3 of each roster slot for 0xFF in the
agreed frames only:

- in `net_lockstep_poll`'s deal;
- in the agreed branch of `net_runahead_step`, before `ra_deal`.

It must not test in the guessed frames. There every other slot's bytes
are 0 (the guess presses no key for them), and the flag set in an agreed
frame already covers those frames.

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

### Choosing a room on the machine (the list room)

**Reserved codes.** Real room codes, random or chosen, use only
`ABCDEFGHJKLMNPQRSTUVWXYZ` (no I, no O). The code entry on every machine
offers only those letters. Any code containing I or O is therefore reserved
for the relay. The first one is **LIST**, the list room. The code entry
starts blank (`- - - -`) each time. JOIN plus SPACE with all four blank
makes the game join `LIST`; with some letters typed, SPACE does nothing.

**Protecting the reserved codes.**

- The relay refuses any alias outside the room-code alphabet, so a crafted
  HELLO cannot claim LIST or any other I/O code.
- `netUpgrade` routes reserved codes before any lookup. LIST goes to the
  list room; any other reserved code is refused with error 7, which does
  not count as a failed join.

**The list room** is a join like any other, so it works on every device:
NETJOIN on the MZPico and the Unicard, the WebSocket on soft devices. The
relay answers `room` (slot 0, `slots` 4, `bytes` 4). The client sends HELLO
and runs the same lobby loop. The list room never starts a match, and each
connection gets its own view.

It skips the build check, because its viewers run different builds, and it
filters the rooms by each viewer's build instead. `NetRoom.fetch` today
answers a join to an object without a room with error 7 and closes the
socket. LIST is a special case that sets up its state on its first join.

- **Lines.** Row 0 is `OPEN ROOMS` and `PAGE n OF m`. Rows 1-6 hold the
  rooms, 3 to a page, two lines each (the owner's decision, December
  2026). Row 7 is `SPACE JOIN  BREAK LEAVE`. 30 columns:

  ```
  ANNA  DM  2P  WAIT
    ANNA ZX48  BOB MZ800  CPC
  ```

  Line 1 is the room: the code (the alias if one was chosen), DM or CO,
  the players in it, WAIT (lobby) or PLAY (a match runs, so the joiner
  waits). Line 2 is its members in join order, each by its player's name
  and its machine, or the machine alone when it has no name, the machines
  abbreviated (MZ800, ZX48, ZX128, NEXT, CPC, ATARI, C64, AMIGA, ST, PC,
  WEB): as many whole members as fit in 30 columns, then `n MORE` for the
  rest (`  ABCDEFGH MZ800  2 MORE`; the ports draw no `+`). Both lines of
  the chosen room are highlighted.
  If there are none, row 1 reads `NO OPEN ROOMS - HOST ONE`.
- **What is listed:** lasting rooms that are listed, of the joiner's game
  and build (so a pick never ends in BUILD MISMATCH), with fewer than 4
  machines and fewer than 4 players, updated within the last 11 minutes.
- **Keys.** UP and DOWN move the highlight by room; past the bottom of a page they
  go on to the next page. LEFT and RIGHT turn pages. SPACE picks. BREAK
  leaves for the title, handled locally as in any lobby.
- **Refresh.** The list is read when the viewer connects and every 10 s
  while it is connected. The relay sends only the rows that changed. The
  highlight stays on its room while that room is still listed.
- **Picking.** The relay checks its latest data (at most 10 s old), sends
  GO with the room's real code, and then sends that viewer nothing more.
  The client copies the code into `net_code`, leaves, drains the queue and
  joins the code the normal way.
- **When the room filled up meanwhile.** The join fails with error 7. The
  client shows `ROOM NOT FOUND OR FULL` and, because it came from the list,
  joins LIST again. This also covers the registry's lag: a join is a minor
  event, written at most once a minute, so a room that just filled can
  stay listed for up to a minute.
- **Silence and idling.** A viewer silent for 30 s is dropped, and one with
  no key for 10 minutes is closed, as in a lobby.

### Host-chosen codes and private rooms

**Choosing.** HOST then SPACE opens the same entry screen JOIN uses.
SPACE with the code blank keeps a random code; four letters choose that
code. The MZPico builds its own create request, so the room is always
created with a random code. The chosen code goes to the relay in HELLO.

**The alias.** The relay records the chosen code as an alias of the room
when the alias is free:

- it is within the room-code alphabet;
- no live room has that code: `/exists` on its Durable Object, which also
  covers classic rooms, since these never report;
- no live alias of the same game holds it.

**Claiming.** The unique index on (game, alias) also holds stale rows, and
a deploy restarts Durable Objects without reliably running their close
handlers. Re-hosting ANNA right after a deploy would otherwise say TAKEN
until the hourly cleanup. So a claim runs as one D1 batch:

1. Delete the row holding the alias if it is stale (not updated for 11
   minutes) or its room's `/exists` (checked just before) returned 0.
2. Insert the alias.

The unique key then decides between two live claims. When the alias is not
free, the room keeps its random code, and row 0 says
`ANNA TAKEN - ROOM KQZT`.

**Routing a join.** The order, and what each step costs:

1. A reserved code is routed or refused at once.
2. `/exists` on the room's object: one Durable Object request per join.
3. Only if that misses, one indexed D1 read for the alias.

Joins are rare next to inputs, so the extra request is negligible. Where
the alias lookup happens:

- **production:** by the front Worker, in `netUpgrade`, which both
  `mzpico.com/net` and the `api.mzpico.com` shim call. The shim gets the
  `STATS` binding. The Worker routes the socket to the real room's object
  and rewrites `code` to the real code, so the `room` reply carries the
  real code (the card stores it; the game shows the lines, not the code);
- **reference relay:** in an in-memory alias table.

**Collisions.** Aliases and random codes share the same 24^4 space:

- when the Worker picks a random code for a create, it rejects one that is
  a live alias (one D1 read) as well as one with a live room;
- an alias is never granted over a live room's code (above).

If two hosts claim the same alias at once, the unique key lets only one
through.

A rare race is accepted: a random create and an alias claim for the same
four letters within the same moment. It can leave a live room whose code
shadows the alias. Joins then reach the random room, and the alias's host
sees nobody arrive.

**Lifetime.** An alias lives as long as its room's registry row. It is
deleted when the room closes, ignored once the row is 11 minutes stale, and
replaced by the next claim after that.

**Private rooms.** A private room is an unlisted room (`LISTED NO`) with a
chosen code. It is in no list, on the machine or the web, and the code is
the password.

**Guessing.** The relay limits failed joins: joins to a code that is
neither a live room nor a live alias. LIST and the other reserved codes do
not count.

- **Who is counted.** An IPv4 address, or an IPv6 /64, since a guesser can
  rotate addresses within that.
- **The limit.** 30 attempts per address in 10 minutes: joins to unknown
  codes and claims of a chosen code (below). After that,
  every join from that address is refused with error 7, a correct code
  or a live alias too (Decision 14), until the sliding window has fewer
  than 30 failures in it. The check comes before any lookup, so the
  refusal is the same, and as quick, for any code. Refused joins are not
  counted, so the block ends on schedule. Creating a room and joining
  LIST, which shows only public rooms, stay allowed. A meetup behind one
  public IPv4 or a carrier's NAT that makes 30 typos, or whose hosts
  choose 30 codes, waits up to 10 minutes to join; it can still host,
  with random codes (a chosen code then reads TAKEN).
- **Chosen codes obey it too.** A HELLO's chosen code is granted or
  answers TAKEN, which tells whether a live room or alias has it, so
  creates with chosen codes could test codes as joins do. Every claim of
  a code within the alphabet, granted or not, therefore counts as one
  attempt in the same count (a host chooses one code per room), and from
  a blocked address every chosen code is refused (TAKEN) before any
  lookup; such a refusal does not count, as a refused join does not.
- **What it means for a guesser.** 30 guesses per 10 minutes against
  331,776 codes takes about 38 days on average to hit one given random
  code. A chosen code that is a dictionary word (ANNA) is far weaker. A
  private room is only as private as its word, so `docs/setup/README.md`
  suggests a non-word for private rooms.
- **Where the count is kept.** In production, in the memory of one
  Durable Object, the limiter: the times of the attempts within the
  window, under a hash of the address (see "As built at step 4"). It
  costs a Durable Object request per join or claim (two for a join that
  finds a room: its count is taken back) and no D1; a block, the limit
  reached, is written as one storage row, so that an eviction or a
  deploy does not lift it. The counts below the limit are lost when the
  object is evicted after a quiet minute or two, so it is a soft limit. It does not protect the account-wide Workers request quota;
  it only keeps a guess from costing more than a request.
- **The reference relay** keeps the same count in memory.
- **Per connection.** An unknown code already closes the socket (`net.js`
  does today), and the MZPico opens a new socket for each NETJOIN. So the
  address is the unit that counts.

### Permanent rooms (PLAY, CZSK)

Two rooms that are always there, with codes everybody can know: **PLAY**,
the place to meet, and **CZSK**, for the Czech and Slovak players. They are
the relay's setting `RELAY_PERMANENT` (default `PLAY,CZSK`; empty: none),
for BomberNet's game id only, never made by a player:

- **Reserved.** No random code is ever one of them, and a host's chosen
  code naming one gets TAKEN (it counts as a claim, as any).
- **The current version only.** A permanent room takes only the build
  `RELAY_PERMANENT_BUILD` (default the current `BUILD_ID`, 0x0801; bumped
  at each release, see docs/development.md): a join from any other build
  gets BUILD MISMATCH, empty room or not, so no old machine can make it and
  keep it from the current one. The lists show the permanent rooms only to
  that build's viewers.
- **Made by the first join.** A join to an empty one makes it a lasting
  room with that code and the joiner's build, the joiner its host, exactly
  as if it had created the room: its HELLO's mode is the room's mode. The
  game needs nothing new: its lobby does not know host from joiner, the
  relay draws both (verified with the netsim's `permanent` scenario and two
  emulated Spectrums, `PERMANENT=PLAY tools/lockstep_zx.py`).
- **Otherwise a lasting room.** The host passes on, removes machines, names
  show, matches run as anywhere. Only LISTED is fixed: the host's cursor
  has no LISTED stop there, and row 6 reads `OPEN TO ALL - ALWAYS LISTED`.
- **No squatting on the host role.** A host has `RELAY_PERMANENT_HOST_S`
  (120 s) of host time to start a match. It runs only while 2 or more
  machines are in, in the lobby or a countdown (a start cancelled again and
  again must not stop it), not while the host waits alone nor in a match.
  The pass never comes in a countdown: at its cancel, if the time ran out
  meanwhile, or not at all when it ends in a match, which restarts the time.
  A member's BREAK in a countdown sits it out and changes nothing here. A
  match's end restarts the time only if another machine had a seat in it
  and the host did not give it up: after a match the host forfeited, the
  time used stays (the match was a pause) and the host pays the removal's
  30 s; after one only the host played, the time just stays. It starts afresh when the room is made, when a
  machine becomes host and when a match ends. Each machine the host removes
  costs it `RELAY_PERMANENT_REMOVE_PENALTY_S` (30 s): an honest host that
  removes one spoiler keeps most of its time, one that removes every joiner
  runs out after about four, and the next joiner is then host as soon as it
  is in (the pass comes with its join). When the time is used up, the role
  passes to the next machine in join order, as if the host had left; the old
  host stays as a member, last in join order, and everybody's row 5 says
  `ANNA IS HOST NOW` (the new host's name, else `MACHINE 1 IS HOST NOW`: its
  row is 1). A host with a removal armed is passed over at most
  `RELAY_PERMANENT_HOLD_S` (10 s) after the pass came due, so that a press
  a moment late does not remove a machine from the next host's room; then
  the pass happens anyway, and the removal is disarmed (FLAGS 0). Starting
  and cancelling (the countdown is host time) and starting and forfeiting
  (a forfeited match keeps the time used and costs the 30 s) stay closed
  with SPACE starting on press: a start is no more than it was.
  The production relay keeps the time used, and since when it runs, in the
  room's record (written when it starts or stops running, at a removal and
  at a pass, not at every key), with the new join order: an eviction neither
  resets it nor passes twice. It sets one alarm for the time's real end
  (only while it runs) or the hold's end, never one in the past. Measured
  with a squatting script (the host held SPACE and moved the marker, as the
  chord was then; an armed removal holds the same way, a
  joiner comes and goes every 3 s) at test times (8 s, hold 3 s): the role
  passed every 10 s or so, 24 alarms a minute; at the real times about 3
  alarms per pass, some 80 an hour per squatted room, plus the registry's own
  (a row at most every 15 s while the room changes).
  Ordinary rooms are the host's for as long as it stays.
- **Emptied, it is gone** as any room (the last member leaving, the idle
  close): the next join makes it afresh, with the default settings (mode
  from that joiner, LISTED yes, no scores, no removal blocks).
- **Always listed, first.** The list room shows them first, empty or not:
  an empty one as `PLAY  EMPTY` over `  JOIN TO HOST`, one with someone in
  it as its usual two lines, even when full (its first line then says
  `FULL`, and the site's
  page gives it no Join); both only to viewers of `RELAY_PERMANENT_BUILD`,
  the only build that may join. GET `/net/rooms` gives an empty one with
  `"state": "empty"` and `"build"` that build, and mzpico.com's page shows
  it with Join.
- **Nothing while empty.** An empty permanent room has no object, no
  storage and no registry row: its list entry is made from the setting.
  Once someone is in, it keeps its registry row as any lasting room (the
  list reads it by its code whatever its build, in the same query).

### Names

The owner's decision (December 2026, "option A only"): a player types a
name on the machine, and the relay shows it. There is nothing else: no
name in the program file, no setting on the MZPico card, no browser
storage. The name lives in the machine's RAM and is gone after a reset.

**On the machine.** In a network game the title menu has a NAME row, the
last one. SPACE on it opens the code entry's screen, `TYPE YOUR NAME`, for
up to 8 characters: the letters are typed, and UP and DOWN step through
`A`-`Z` and `0`-`9` (the digits have no keys of their own:
`plat_key_char` gives only letters). SPACE (or BREAK) takes what is there
and puts the cursor back on the top row. A blank name is allowed and
changes nothing: the row shows the machine, as before. The browser build
uses the same entry. The name is never shown in a match.

**In HELLO.** Bytes 8..15 carry the name as typed, `-` for a blank place.
The relay drops the blanks (`-`, or 0 from another client): `AN-A` is ANA,
`-ANNA` is ANNA. A name of any other character (lower case, a space), or
none, is no name. An 8-byte HELLO
(BomberNet 0x0800 builds before names) is no name, so old and new clients
mix in one room. The list room ignores names in HELLO.

**Where it shows (relay side only).**

- The lobby's member rows: the name, padded to 8, before the machine's
  abbreviation, the scores on the right as before:

  ```
  ROOM ANNA           DEATHMATCH
  1 ANNA     MZ800              1
  2 BOB9     ZX48               0
  3 AMSTRAD CPC                 2
  ```

- The result after a deathmatch: `ANNA WINS THE MATCH`. A machine with two
  or three players gives the name and the player at it, `ANNA 2 WINS THE
  MATCH`; a winner without a name, or one that has left, is `PLAYER n`
  as before. The game's own box (`PLAYER 1 WINS / THE MATCH`) is
  unchanged.
- The list room: each room's second line names its members, the name
  and the machine (`  ANNA ZX48  BOB MZ800  CPC`); long names leave room
  for fewer members, and `2 MORE` says how many are not shown.
- `GET /net/rooms`: `"names": ["ANNA", ""]`, in member order, `""` for no
  name, next to `machines`. The registry keeps them in a `names` column of
  `net_rooms` (comma-separated). A name is set only by HELLO, which already
  writes the row, so names add no registry writes.

**The filter**, in both relays, from one data file: `relay/names.json`,
copied as mz-catalog's `workers/site/net-names.json`
(`relay/test_rooms.py`'s `t_names_file` compares the two, given
`MZ_CATALOG`). A name holding a raw code as typed (1488, HH88) is blocked.
Otherwise it is checked in four forms: upper-cased as typed; with the
digits 0 1 3 4 5 7 8 9 read as O I E A S T B G; and that with every run of
two or more, and of three or more, of a letter cut to one (FUUCK, SHIIT).
In each form, every blocked stem found must lie wholly inside an allowed
word found there (SCUNTHORPE, ANALOG, MESZAROS, KOLBASZ, ...), the allowed
words put in the same form (SPEEDO is SPEDO among the cut doubles, which
covers PEDO). A stem an allowed word does not cover makes it no name
(EPICUNT: EPIC does not cover CUNT): the row shows the machine, and the
player is not told why. Two allowed words that overlap can still hide a
stem between them (ASUKANAL is ASUKA and KANAL); best effort. The
stems (about 140) cover English, Czech, Slovak, Polish, Hungarian and
German swear words and slurs and neo-Nazi codes, without diacritics; mild
insults (DEBIL, IDIOT) and words that are also common names or words in
another of the languages (PICI, PICO, DICK, ASS) are left out. The filter is **best effort**:
names are self-chosen and unverified, and words get through it. The remedy
for one that does is the host's remove-a-machine key (#47).

**`BUILD_ID` stays 0x0800.** The name changes nothing in the simulation or
in a match; it only lengthens HELLO, which the relays read either way. A
0x0800 build without names (the test MZ-800 file, the staging browser
page) and one with them play in the same room, the first simply nameless,
so a new id would only split them for no gain.

**Room.** The entry is the code entry's routine made generic (its length
and alphabet), one menu row, an 8-byte buffer and 8 bytes more in HELLO.
On the 6502 builds llvm-mos's link-time inlining had copied `lb_line` and
`print_num5` into every caller; keeping them out of line (`NOINLINE`,
`platform.h`) frees about 1.3 KB there, more than the names cost.

### Versioning

- **The lobby protocol.** HELLO's version byte names it. The relay answers
  in the highest version it knows, up to the client's. It starts at 1.
- **`BUILD_ID`** changes at step 5 (the lobby) and again at step 6 (the
  marker). A step-5 build would deal the marker out as keys 0xFF; with the
  second change, one that escapes CI can never meet a marker. Step-5 builds
  never go to staging or into a release.
- **A new client on an old relay** gets no LINE. If nothing comes within
  50 lobby frames (3 s) of HELLO, it shows RELAY TOO OLD and leaves. Only a
  self-hosted `relay.py` from before this change can cause that.
- **The protocol document.** `docs/net-protocol.md` gets a "Lasting rooms"
  section with all of the above (step 2).

## The relay

The relay is a generic layer plus a module per game.

- **The generic layer:** address 127, the window, LINE, KEYS, IDLE, GO,
  FLAGS, the countdown and sitting out, the marker, the list room, the
  aliases and the failed-join limit.
- **The BomberNet module** (game id 0x424E): what the lines say, SETUP,
  END and the scores.

### Per room

**Kept as today:** game, build, code, `bytes`, the frame and hash history.

**New:** the `kind` (classic or lasting).

**Members are keyed by connection, not by slot,** in lasting rooms and in
the list room. The slot is an attribute, and two members can hold the same
slot number. For example, A has slot 0, B has 1 and sits out, and C has 2:
C is dealt slot 1 for the match while B keeps lobby slot 1. Every LIST
viewer has slot 0. Today `relay.py` keys `room.members` by slot, and
`net.js`'s `members()` maps the attachments by slot. Both change for
lasting rooms and LIST; classic rooms may keep the old structure.

**For a lasting room:**

- **members:** socket, lobby slot, join order, machine (from `platformOf`),
  local players, last keys, sent and acknowledged counts, round-trip
  samples, last seen, sitting out, AWAY, and scores per local player (deathmatch
  matches won, co-op best score);
- **room:** state, host (the present member who joined first), mode,
  alias, listed (on by default), idle deadline, countdown;
- **match:** seed, roster (member, slot, in-match flag, highest frame sent,
  ended), seat table, gone (slot, F, next marker frame), END payloads, the
  time of the last input from anyone.

**What survives hibernation.** A Durable Object can be evicted during a
stall, when everyone is waiting and nothing arrives, and its memory goes
with it. The marker needs none of the inputs, which `net.js` keeps in memory
only. What it does need is kept where an eviction cannot lose it:

- **in each socket's attachment** (`serializeAttachment`, which survives
  hibernation): the slot, the in-match flag, the highest frame sent and the
  last-seen time;
- **in storage**, written only at decisions: the roster, the gone map
  (slot, F) and the END payloads.

The next marker frame stays in memory. After a reload the relay starts
again from the slowest live member's highest frame minus 8 (the largest
delay; a machine that sent frame h has run frame h - delay, so it holds
every frame before), or from F if that is later. Starting from F could
leave the markers far behind, 16 per input, while the waiting machines
send nothing. Duplicate markers are harmless.

Also for a reload (step 3's review):

- A member the relay removes (silent, lost, leaving) has its attachment
  overwritten before its socket is closed. A dead link never answers the
  Close and stays among the object's sockets for minutes; without that, a
  reload would bring it back as a member.
- The idle time, written at most once a minute, is taken as the latest of
  it and the members' last keys (in their attachments).
- Silent lobby members are removed at the start of every event, before
  the event decides anything (a join's room-full check, the host's start).

A member that does not acknowledge must not grow its queue without end:
a queued FLAGS gives way to the next one, and at most 8 relay messages
wait per member (both relays).

### The state machine of a lasting room

```
            HELLO from creator
 CLASSIC ─────────────────────► LOBBY ◄──────── host BREAK / < 2 players ─┐
 (today)                          │ host SPACE, 2+ players                │
                                  ▼                                       │
                              COUNTDOWN 4 s ──────────────────────────────┤
                                  │ deal slots, SETUP, start              │
                                  ▼   desync / nobody left in the match   │
                               RUNNING ───── / 60 s without input ────────┤
                                  │ first END                             │
                                  ▼                                       │
                               ENDING ──── all ENDs, or 10 s ─────────────┘
                                         (room to each, scores, lines)
 any state: last member gone -> deleted;  LOBBY idle 10 min -> closed
```

**LOBBY**

- **Join.** The member takes the lowest slot no present member holds (at
  most 4 present). The relay samples its round trip and sends the lines.
- **Leave or socket close.** The member is removed. If it was the host, the
  next member in join order becomes host. The lines are updated.
- **Silence.** A member with no message and no IDLE for 30 s is removed.
  This is checked whenever the relay wakes (any event, the idle alarm, a
  start), and while 2 or more machines are in the lobby, by an alarm at
  the earliest time a member can have been silent for 30 s. A member back
  from a match (its `room`, or a forfeit) counts from that moment: its
  last message may be a match input from long before, and its answer to
  the `room` takes a round trip.
- **The host's UP or DOWN** switches LISTED. The registry is told.
- **The host's SPACE** with 2 or more players (AWAY members' players not
  counted) goes to COUNTDOWN.
- **Any key from an AWAY member** clears AWAY.
- **Idle.** No join, leave, key or match for 9 minutes sends the warning
  line. At 10 minutes everyone gets `dropped` -1, the sockets close, and
  the room is deleted.

**COUNTDOWN** runs as in "Starting, and sitting out". Members who join
during it wait for the next match. At its end:

1. **Deal the slots.** The members neither sitting out nor AWAY, the host
   first and the others in join order (the seat order), get the slots:
   slot 0, the slot that decides the delay in a match, to the first seated
   one that can adapt it (not a Spectrum, #127), the others 1 and up in
   seat order. A member whose slot changes gets a `room`.
2. **Seat the players** in seat order, each member's local players in turn,
   up to 4. This is today's `lobby_build_table`, moved to the relay. A
   member left without a seat still runs the match and watches it.
3. **Fix the roster.**
4. **Send SETUP**, waiting for room in the window if needed, 2 s at most:
   a member whose window is still full then is lost at frame 0 (`dropped`,
   closed), and the others start.
5. **Send `start`** with a new seed, frame 0 and the roster's mask.
6. **Reset.** Clear the inputs and hashes, reset every roster member's
   last-seen time, and set the alarm.

**RUNNING**

- Inputs and hashes work as today, among the roster members still in the
  match. The relay ignores hashes from gone members.
- Joiners and members sitting out wait in the lobby state and get lines.
- A lost roster member is handled as in "The gone marker".
- The room goes back to LOBBY, with a line saying why and no score, on any
  of these:
  - a desync: `desync`, then `room` to everyone, and the line
    `DESYNC - MATCH VOID`;
  - no seated roster member left that is not gone (a seatless watcher on
    its own does not keep the match going);
  - no input from anyone for 60 s.

  If no members are left at all, the room is deleted.

**ENDING**

- It begins at the first END.
- The relay keeps forwarding input and writing markers while the machines
  finish their last frames.
- It waits at most 10 s for END from every roster member that is not gone.
  A straggler is treated as lost and closed. A member that leaves after
  its END is not gone: it has finished, and its END counts.
- The deathmatch win (BomberNet module) goes first to the player with 3
  rounds in the END; only when nobody has them, to the only seated player
  not gone (gone before the end).
- The ENDs' `frame` and `hash` must agree. If they differ, it counts a
  desync and keeps no score.
- It then adds the scores and goes back to LOBBY: `room` to every member
  that played (the others are in IN_ROOM already), then `members`, then
  the lines.

The relay waits for every END because the device clears its frames on
`room`. A machine that has not yet run the last frame would lose its keys.

**Settings.** All the time limits are relay settings: environment variables
for `relay.py`, Worker `vars` for `net.js`, so `wrangler dev` can shorten
them for the tests. The defaults:

| setting | default | what |
|---|---|---|
| `RELAY_GONE_S` | 6 | the stall that makes the lowest member gone (5 up to 0.4.0-rc2; see Timing) |
| `RELAY_END_S` | 10 | ENDING's wait |
| `RELAY_STALL_S` | 60 | RUNNING without input, back to the lobby |
| `RELAY_SILENT_S` | 30 | a silent lobby member or list viewer, removed |
| `RELAY_IDLE_S` | 600 | idle close; the warning comes 60 s before |
| `RELAY_COUNTDOWN_S` | 4 | the start countdown |
| `RELAY_LIST_S` | 10 | the list room's refresh |
| `RELAY_JOIN_FAILS` | 30 | failed unknown-code joins per address (IPv6: per /64) ... |
| `RELAY_JOIN_WINDOW_S` | 600 | ... in this window |
| `RELAY_REMOVED_S` | 60 | a machine the host removed may not join that room again for this long |
| `RELAY_PERMANENT` | `PLAY,CZSK` | the permanent rooms' codes (BomberNet's only; empty: none) |
| `RELAY_PERMANENT_BUILD` | 0x0801 | the only build the permanent rooms take (bumped with each `BUILD_ID`) |
| `RELAY_PERMANENT_HOST_S` | 120 | a permanent room's host that starts nothing this long, with 2 machines in, passes the role on |
| `RELAY_PERMANENT_REMOVE_PENALTY_S` | 30 | ... each machine it removes costs it this much of that time |
| `RELAY_PERMANENT_HOLD_S` | 10 | ... nor while a removal is armed, for this long at most |

`relay.py` has two more: `RELAY_TICK_S` (1), how often its timers are
checked, and `RELAY_DELAY` (0: measured), a test's fixed input delay for
every match (tools/lobby_test.py's delay8). Behind a proxy, uvicorn's `--forwarded-allow-ips` (default
127.0.0.1) names the proxies whose `X-Forwarded-For` it believes; the
failed-join limit counts the address uvicorn derives. With an
`RELAY_IDLE_S` under 120 s, the idle warning comes at half the time.

### The production relay (`workers/site/net.js`)

The same state machine runs in the `NetRoom` Durable Object. The list room
is the object named `<game>:LIST`, one for all viewers of a game.

**Its own Worker** (#115): `mz-relay` and `mz-relay-staging` (mz-catalog
`wrangler.relay.jsonc`, `wrangler.relay.staging.jsonc`, entry
`workers/site/net-worker.js`; its code is exactly the files
`workers/site/net*`). A deploy restarts the Durable Objects of the Worker
deployed and drops their sockets, so the site deploys without touching the
rooms, and the relay deploys only when its files change (mz-catalog
`npm run deploy:relay:staging` / `deploy:relay`, which refuse while a room
has players). The public URLs are unchanged: the site Worker passes `/net`
and `/net/rooms`, and the api.mzpico.com shim `/net`, to it through a
service binding.

**Tested against this repo's tests** (#116): mz-catalog's CI job `relay`
(`.github/workflows/relay.yml`) runs `relay/test_relay.py` and
`relay/test_rooms.py` from BomberNet's main against the Worker under
`wrangler dev` (`scripts/relay-test-dev.sh`: `SETTINGS` read from
test_rooms.py, `RELAY_TEST_EVICT=1`, `RELAY_TEST_XFF=1`, and a test
`STATS_SALT`, without which the failed-join limit and a removal's block key
nothing), on pushes that change relay files. A nightly run tests both
mz-catalog branches' relay against this repo's main, so a test added here
for a relay.py change fails there until the Worker follows; GitHub runs a
schedule from the default branch's workflow only, so it starts once
mz-catalog's main has `relay.yml` (the 0.4.0 release). Locally:
`sh scripts/relay-test.sh <this checkout>` in mz-catalog.

Notes for the free plan:

**Lobbies sleep.** IDLE is a constant line, so
`ctx.setWebSocketAutoResponse` answers it with `{"op":"pong"}` without
waking the object. When the object wakes for something else,
`getWebSocketAutoResponseTimestamp` gives each member's last-seen time.

- **Duration:** a quiet lobby costs almost none: with 2 or more machines
  in, one short wake per `RELAY_SILENT_S` (the silence alarm, below).
- **Requests:** the pricing does not say whether an auto-answered message
  counts as a request (checked at step 3: the pricing page says only that
  auto-responses incur no duration, and counts "WebSocket messages" as
  requests without an exception). If it does, IDLE costs at most 900
  messages an hour per machine, which is 45 requests at the 20:1 rate.
- **Exact line:** the runtime matches the message against the request
  string, so `{"op":"msg","to":127,"data":"80"}` should come byte for byte
  (no spaces). Any other IDLE still gets its pong, from the woken object.

**One alarm.** The object's single alarm is always set to the earliest of
its deadlines:

- the silence check, in a match;
- a lobby member's silence, while 2 or more machines are in the lobby;
- the countdown's seconds;
- ENDING's 10 s;
- the 60 s without input;
- the lobby's idle warning and close;
- the list room's 10 s refresh while it has viewers.

It is set again only when it fires, or when a deadline earlier than the
set one appears (a countdown, ENDING). Inputs never move it, which would
bring back the row written per input. The classic rooms' `net.js` did set
it on each input: each of those is a row written, and the free plan allows
100,000 a day, which was about 50 minutes of 2-machine play. mz-catalog
7f1c4a2 made it re-arm at most once a minute. In the lobby, events re-arm
the idle times at most once a minute. A deadline already due is set 250 ms
ahead (`ALARM_MIN_MS` in `net-rooms.js`), so the decision comes close to
its time; a deadline cannot sit in the past, since when everyone is level
the silence check is the time of the check plus `RELAY_GONE_S`.

**Rows written per match-hour** (as built at step 3):

- about 720 silence alarms;
- per match, about 6 alarms (the FLAGS wait, the countdown's 4 seconds,
  the start's 2 s) and about 10 storage writes (the countdown, its start,
  the deal, `start`, each END, ENDING, back to the lobby, a gone member);
  at 3 to 4 minutes a match, about 250 an hour;
- the registry's row (as built at step 4): an upsert at the match's start
  and end and one every 5 minutes, 3 rows each (the row and two indexes,
  measured on staging's D1), about 130 an hour.

That is about 1,100, or roughly 90 match-hours a day within 100,000 rows.
Rows are not the binding limit, requests are (below).
Attachments are not storage rows. Checked at step 3: Cloudflare's pricing
counts `setAlarm()` and storage writes and deletes as rows written and
never names `serializeAttachment()`; the WebSocket best-practices page
describes the attachment as a copy kept with the connection (at most
16 KiB, lost when the socket closes), and sends data that must outlive
the socket to the Storage API. `net-rooms.js` therefore writes a member's
attachment on every change (in a match, once per input of that member)
and storage only at decisions. Not measured on the account's analytics.

A silent lobby member is checked whenever the object wakes (any event,
the idle warning, a start), and while 2 or more machines are in the lobby
also by the alarm, at the oldest member's last sign of life (a message, or
the IDLE the runtime answered, `getWebSocketAutoResponseTimestamp`) plus
`RELAY_SILENT_S`. A machine switched off or a lost Wi-Fi sends no Close,
and its IDLE was answered without waking the object, so without that alarm
its row stayed in the others' lobby until somebody pressed a key (seen on
staging with 0.4.0-rc1). The machines that are alive send IDLE every 4 s,
so the alarm comes about every 26 to 30 s: about 130 alarms per lobby-hour
with 2 or more machines, each a request and a row written (`setAlarm`). It
never comes sooner than `RELAY_SILENT_S` / 2 after the last alarm, so
machines that stagger their IDLEs on purpose can raise that to about 240
at most, and a dead machine is still found within 45 s. A lobby nobody
touches closes after 10 minutes, so that is at most about 22 before its
close. A machine alone has no such alarm (nobody sees its row; a join, or
the idle close, finds it), and a match has its own silence check.

**Requests and duration in a match** are as in classic rooms, and requests
are the binding limit. Incoming WebSocket messages count 20:1 against
100,000 requests a day: about 17 input lines a second per machine make
about 6,100 requests an hour for 2 machines and 12,200 for 4. Each alarm
invocation is a request too, about 720 an hour. That is about 15
match-hours a day with 2 machines, or about 7 with 4, as for classic rooms.
An awake 128 MB object uses up 13,000 GB-s in about 28 hours. Lasting rooms
add only the lobby's few messages per event.

### The registry (D1)

The registry is a table in the `STATS` database the relay already writes:

```sql
CREATE TABLE net_rooms (
  game INTEGER, code TEXT, alias TEXT, build INTEGER,
  state TEXT,                   -- lobby | playing
  host TEXT, machines TEXT,     -- the platform ids, in join order
  players INTEGER, listed INTEGER, updated INTEGER,
  PRIMARY KEY (game, code));
CREATE UNIQUE INDEX net_rooms_alias ON net_rooms (game, alias);
CREATE INDEX net_rooms_list ON net_rooms (game, build, listed, updated);
```

It holds nothing that identifies a person: no addresses, no names.

- **Writes.** A room upserts its row on events: becoming lasting, a join or
  leave, LISTED switched, a match starting or ending. Minor events are
  written at most once a minute. A room also writes on any wake when its
  row is more than 5 minutes old, which covers long matches and lobbies
  where only keys are pressed. The row is deleted when the room closes.
  That is some tens of rows written in a room's life. D1 also counts index
  updates as rows written (three indexes, so up to about 3 per upsert),
  which is still negligible. A join is a minor event, so a full room can
  stay listed for up to a minute; the list room's GO → error 7 → LIST loop
  covers it.
- **Reads.**
  - a join: one alias lookup, only when `/exists` misses;
  - a create: one alias check for the random code;
  - the list room: one indexed query every 10 s while someone is viewing;
  - the page's `GET /net/rooms?game=16974` (later): cached for 10 s with
    the Cache API.
- **Expiry.** Every query filters out rows not updated for 11 minutes. A
  create deletes such rows, at most once an hour, for rooms that died
  without closing.
- **Free-plan budget.** D1 allows 100,000 rows written and 5 million rows
  read a day. These figures stay far below both.

### As built at step 4

mz-catalog's `net-registry.js` and `net-list.js` follow this design, and
`relay/relay.py` where the two differ (`relay/test_rooms.py`'s `t_list`,
`t_alias` and `t_join_limit` pass against both). The differences:

- **Writes.** There are no minor events written once a minute. A room
  writes its row when anything the list shows changes (a join or leave,
  a HELLO, LISTED, the mode, a match starting or ending), because
  relay.py lists a room as it is and `t_list` checks a third machine
  within 1.5 s. Against a flood of changes (the mode switched over and
  over), 6 writes go at once and then one every 15 s; a change that
  waits is a deadline of the room's alarm. What was written last is kept
  in the members' attachments once the write has succeeded (with the
  next event), so a reload after hibernation writes at most one repeat.
  A full room leaves the list within `RELAY_LIST_S` (15 s more after a
  flood of changes), not a minute. The 5-minute refresh comes with a
  wake: a quiet lobby refreshes at its idle warning, within the 11
  minutes.
- **The table** also has `mode` (DM or CO in the list) and `created`
  (the list's order, as relay.py lists rooms in the order they were
  made).
- **Routing a join** costs no extra request: the join goes straight to
  the room's object, which answers 404, without accepting the socket,
  when it holds no room; only then is the alias looked up. `/exists`
  stays for creates and claims. It now says 0, and deletes the room,
  when a room has no sockets left (a deploy drops them without reliably
  running the close handlers), and a lasting room removes its silent
  lobby members before it answers (a dead link stays among the sockets
  for minutes). A host whose machine went off frees its chosen code
  after `RELAY_SILENT_S`, as in relay.py.
- **Claiming** happens before the room becomes lasting, so the host's
  first row 0 already reads `ROOM ANNA` (or `ANNA TAKEN`).
- **The failed-join count** is a sliding window, as relay.py's, instead of
  a count per 10-minute bucket, which would reset in the middle of a
  burst. It is kept in the memory of one Durable Object, the limiter
  (`limits`), not in the Cache API: a room's object, which handles the
  claims, cannot reach the front Worker's cache (tried on staging), and
  one count for joins and claims needs one place. The limiter checks and
  counts in one request: a join counts at once, provisionally, and is
  taken back when it finds a room, so parallel joins or claims cannot all
  pass before any is counted. A limiter that does not answer within 1 s
  blocks nothing. A block is kept in storage (one row each). It
  keeps the times of the attempts within the window under a hash of the
  address with a fixed salt (IPv6: the /64; one count for mzpico.com and
  the api.mzpico.com shim), for at most 20,000 addresses, the oldest
  dropped first; nothing is written to storage.
- **Expiry.** Rows over an hour stale are deleted by the daily cron, not
  by creates.
- **The list room answers IDLE itself.** The object `<game>:LIST` clears
  the runtime's auto-response, because a viewer after GO gets nothing,
  not even a pong. It reads the registry at a viewer's HELLO and with an
  alarm every `RELAY_LIST_S` while someone views: one query for the
  builds being viewed. Viewers are few and stay a short while.
- **`GET /net/rooms?game=<id>`** answers the open rooms as JSON (code or
  alias, mode, players, machines, state, build), cached for 10 s.

**The budget, as built** (D1 measured on staging: an upsert is 3 rows
written, a delete 1, an alias lookup at most 1 row read):

- a room: its first write, one per join, HELLO and leave, one per mode
  or LISTED change, two per match, one per 5 minutes and the delete:
  about 50 upserts, 130-150 rows written, an hour of play; under a flood of changes at most 4 upserts a minute and two
  alarms for each, about 20 rows a minute;
- a join reads D1 only when the code is no room (an alias or a wrong
  code), a create one row per random code; a wrong code also adds the
  `net-problem` tally (one `metrics_daily` row) until the address is
  past the limit;
- the list room: one alarm (a row written and a request) and one query
  every 10 s while someone views, and the viewers' IDLE as messages
  (20:1); a viewer usually stays well under a minute;
- the limit: one request to the limiter per join (two for one that finds
  a room, the refund going in the background) and per chosen-code claim,
  no D1, and a storage row per block; a guess also costs a request to the
  room's object (its 404) and an alias read until the address is
  blocked, then only the limiter's request. Every join waits for one
  round trip to the limiter, wherever it was placed (at most 1 s).

## The game's changes

### Core (`c/core/bomber.c`, `netplay.c`, `player.c`)

**The title.** In network mode the PLAYERS row is hidden; MODE and LOCAL
stay. HOST and JOIN both lead to the code entry (`lobby_enter_code`), which
now starts blank:

- HOST: SPACE with the code blank means a random code; four letters are
  the chosen code.
- JOIN: SPACE with the code blank opens LIST.

The error texts:

| error | first line | second line |
|---|---|---|
| 7 | `ROOM NOT FOUND OR FULL` | |
| 6 | `BUILD MISMATCH` | `UPDATE TO THE LATEST VERSION` |

ROOM CLOSED and RELAY TOO OLD are new too.

**A room session replaces `net_lobby`:**

```
create(slots 4) + HELLO(code or zeros), or join(code or LIST) + HELLO
loop:
  lobby(): store LINEs, draw the 8 rows in the box each frame, apply SETUP
           and FLAGS, send KEYS / IDLE;
           GO -> leave, drain the queue, join that code (from the list:
                 on error 7, join LIST again); every join: received count 0;
           st.state RUNNING after a SETUP -> net_ready for the seed -> play;
           BREAK (only after a release since the last FLAGS change or
                  since entering from a match) -> KEYS bit when FLAGS says so,
                  else leave, title;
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
clears the box every frame, and draws the blinking PUSH SPACE and the
SELECT/CHANGE rows. The lines therefore need a store: 8 x 30 = 240 static
bytes, drawn into the box each frame with `title_text` or `title_text_hl`.
It replaces `lobby_box`'s three lines. A smaller alternative is a lobby
frame without `title_menu`: the rows under the box (20-23) are cleared
once, and the title's walking enemies must never cross the box. Try that
at step 5 if the 128K needs the 240 bytes.

**The marker.** It is handled in the agreed-frame deal, `adapt_window`,
`players_stage_reset`, the deathmatch's last-player end and the
`show_message` fallback, as in "The gone marker".

**Size on the Z80 (sccz80).** The removed sizes come from the current 48K
map; the added ones are estimates.

| | bytes |
|---|---|
| removed: `net_lobby` 1538, `lobby_messages` 512, `lobby_build_table` 346, `lobby_apply_rtt` 224, `lobby_send_table` 114, `bit_count` 62, `lobby_send_delay` 33, `lobby_send_hello` 33 | -2,862 code |
| removed: the lobby's statics (`l2`, `l3`, `lobby_extra`, `lobby_t`, `settings`) and strings | about -250 |
| added: the session loop and `lobby()` | +600 to +700 |
| added: LINE store and drawing, SETUP, END (`frame_no`, `state_hash`, the players' wins and scores) | +350 code, +240 static |
| added: FLAGS and the BREAK bit | +30 |
| added: BREAK ignored until released, the queue drained after leave, the count reset | +40 |
| added: the list room (blank entry opens LIST, GO, back to LIST after a failed pick) | +120 |
| added: the chosen code (entry for HOST, the code in HELLO) | +50 |
| added: the error texts (BUILD MISMATCH hint, ROOM NOT FOUND OR FULL, ROOM CLOSED, RELAY TOO OLD) | +80 |
| added: the marker (deal, adapt, stage reset, the deathmatch end, the fallback) | +150 |
| **net** | **about -1,330 to -1,430** |

The 48K (about 130 bytes free) and the 128K (about 20) gain room. Measure
with `__BSS_END_tail` and the stack watermark (`STACK_MIN`), as for any
core change. The lobby used to be the stack's peak, and its new buffers
are static.

### `netdev_soft.c` and `ws.c`

No change. They already handle:

- a `room` outside create and join;
- any `from`;
- the marker as ordinary input;
- a join to LIST or to an alias, which is just a code.

`net_msg_send(127, …)` writes `"to":127`. Step 5 checks that the IDLE line
they write is byte for byte the auto-response string; `put_u` and the
lowercase `put_hex` produce it.

### `netdev_card.c`, the MZPico and the Unicard firmware

No change. `net_poll` reads `net_slots * 4` bytes, and `net_slots` is 4 in
a lasting room.

Checked in `MZPico-firmware/src/mz_devices/unicard_net.cpp` (`handleLine`,
`exec`) and mz800emu's `unimgr_net.c`:

- a `room` with nothing pending;
- `from` 127 and `to` 127;
- markers as ordinary input;
- NETJOIN with any 4-letter code.

**The STM32 Unicard firmware** (`emu_NET.c`) is out of reach. It is checked
in the 0.4.0 tester call: a `room` outside create/join, and `from` 127. If
it fails, MZ-800s with a Unicard fall back to classic rooms:

- `net_detect` already reads the REVD subtype. A device with the NET bit
  whose subtype is not `M` is a Unicard.
- The MZ-800 build then gets a switch, `NET_UNICARD_CLASSIC` in its
  `plat_config.h`. With it, the build keeps 0.3.1's classic lobby
  (`net_lobby` and its helpers, about 3 KB, in the MZ-800 build only) and
  uses it whenever it detects a Unicard.
- Such a Unicard creates and joins classic rooms. It plays with other
  0.4.0 MZ-800s on a Unicard, through a self-hosted `relay.py`, which is
  the only relay a Unicard reaches anyway.
- A lasting-room client that joins such a room sends a HELLO the classic
  room ignores, and it shows RELAY TOO OLD.

The MZ-800's memory has room for the 3 KB; this is confirmed when the
switch is built. Without the switch, the build is as above.

## Compatibility

| client \ relay | old relay (today) | new relay |
|---|---|---|
| 0.2.0-0.3.1, soft devices | today | today: a classic room, on the same code path; `test_relay.py` passes unchanged |
| MZ-800 card firmware, old game | today | today (classic) |
| MZ-800 MZPico, new game | RELAY TOO OLD | lasting rooms, list, aliases; no firmware change |
| new game, soft devices | RELAY TOO OLD | lasting rooms, list, aliases |
| old and new in one room | BUILD MISMATCH | BUILD MISMATCH, either way round; the new game says UPDATE TO THE LATEST VERSION |
| Unicard (STM32) via `relay.py` TCP | today | old game: today; new game: lasting rooms if the tester call passes, else classic rooms among Unicards |

**The rollout order.** The production relay and the registry are deployed
(steps 3 and 4) before any new client is released (step 6). That leaves
RELAY TOO OLD to self-hosted relays.

**The 0.3.1 browser build** stays at `mzpico.com/bombernet/0.3.1/` until
0.5.0. The BomberNet page gets a "Playing an older version?" link to it, so
0.3.x tapes and disks can still meet a browser.

## Test plan

**`relay/test_relay.py`.** Every existing case stays as it is, for classic
rooms on the new relay. New cases, with the limits shortened through the
relay settings:

- **Room kinds and the lobby protocol**
  - HELLO makes the room lasting; without HELLO it stays classic.
  - Lines: never more than 4 unacknowledged; acknowledged by KEYS; no LINE
    or FLAGS reaches a member in a match.
  - A `msg` between members gets error 10.
  - An unsolicited `room` carries every field.
- **Starting**
  - The host's start needs 2 players. Two local players on one machine are
    enough.
  - The countdown sends FLAGS and 4 row updates.
  - A member's BREAK bit sits it out: it is not in the roster or the mask
    and gets no inputs, and it is in the next start.
  - The host's BREAK cancels. Too few players left after sitting out
    cancels too, and so does the host leaving (a new host follows).
  - A second BREAK in the countdown undoes sitting out.
  - AWAY:
    - a seated member whose player bytes were all zero through a match is
      AWAY in the lobby;
    - it is not in the next roster, and its players do not count for
      the start;
    - any KEYS bit, even during the countdown, clears it;
    - a forfeiter, a gone member and a seatless watcher are never AWAY.
  - A BREAK held across the cancel does not restart the countdown
    (edges only, and 0x80 wins over SPACE).
  - Joiners during the countdown get no FLAGS.
  - Two members holding the same slot number (one sitting out, one dealt
    into the match) stay apart.
  - Then the slot dealing, SETUP and `start`, in that order. The mask is
    right, the seed is new, and the second match's frames start from 0.
- **Membership**
  - Joining in LOBBY, COUNTDOWN and RUNNING: no inputs until the next
    match. A rejoiner given a gone slot causes no clash.
  - Leaving in the lobby passes the host on.
  - A fifth member gets error 7.
- **The gone marker**
  - Socket close, FORFEIT (with an immediate `room`) and the stall rule
    each give markers from F. A member that never sent anything gets F = 0.
  - These are never marked:
    - the waiting members;
    - a member one frame behind a healthy one;
    - a member late after a long gap without input (a simulated bonus
      count with a 2 s skew);
    - C after A's markers.

    A stall of everyone marks nobody.
  - A JSON member and a binary member see the same frames and data.
  - Gone and forfeited members get no more input lines.
  - A forfeiter's KEYS keep it in the room beyond 30 s.
- **Ending and closing**
  - ENDs that agree add the score and bring `room` to each member. ENDs
    that disagree give no score. A missing END is closed after the wait.
  - Inputs and markers keep flowing in ENDING.
  - `desync`, an empty roster and 60 s without input each go back to the
    lobby.
  - The idle warning and close. IDLE gets `pong`.
- **The list room**
  - LIST shows only listed lasting rooms of the same game and build that
    are not full. It pages past 6 rooms.
  - A refresh sends only the changed rows.
  - SPACE sends GO with the real code.
  - A room that filled up gives error 7 on the join.
  - A hidden room (`LISTED NO`) is not shown.
  - LIST accepts any build and filters by it.
  - Nothing reaches a viewer after GO.
  - An acknowledgement above what was sent is ignored.
  - Other reserved codes get error 7 and are not counted as failed joins.
- **Aliases**
  - A chosen code is granted, and a join by the alias reaches the room.
  - An alias taken by a live alias or a live room (also a classic one) is
    refused, with the TAKEN line.
  - A random code never equals a live alias.
  - The alias is released when the room closes.
  - A stale row, or a row whose room is gone, is replaced by the next claim
    at once.
  - An alias outside the alphabet (LIST, ABIO) is refused.
  - After 30 failed joins from one address, every join gets error 7, a
    correct code and a live alias too, while LIST and a create still
    work; the refusals do not count, and the correct code joins again
    once the window has moved on. IPv6 addresses in one /64 count
    together.

The same file runs against `wrangler dev` for `net.js`, which adds the D1
table to the setup; the `vars` are shortened there.

**Emulator matches in Python**

- `tools/lockstep_zx.py` and `tools/lockstep_test.py` (the MZ-800 with its
  emulated card) get `MATCHES=3`: three matches in a row, with the hashes
  compared in each. The start goes through the countdown.
- `CUT_AT` now expects the other machine to play on, with the gone player
  dying in the same frame on both and a stall shorter than its 10 s.
- `CUT_AT` and `MATCHES` both include a co-op stage clear, its bonus count
  and machines of different speeds (a 48K with tones against a browser or
  a PC). No healthy machine is marked after it.
- A cut at frame 0 checks that F = 0.
- `BREAK_AT` now means forfeit, with BREAK held for a second: the machine
  must stay in the room.
- `AWAY=1`: machine B sends no keys through one match. It must be AWAY and
  out of the next match, and in again after one key.
- `SITOUT=1` presses BREAK in the countdown and holds it past the
  countdown's end; the machine must stay.
- `CANCEL=1`: the host presses BREAK in the countdown and holds it; the
  host must stay.
- A run where P1 goes gone and the link is lost later checks that
  CONNECTION LOST can still be dismissed.
- `JOIN=LIST` joins through the list room. `CODE=ANNA` hosts with a chosen
  code, and the joiner uses it.
- The 4-player CI runs keep `STACK_MIN=150` / `100`, and
  `tools/check_sizes.py` keeps its limits.

**Cross-play**

- `tools/crossplay.py` grows to three machines (mz, zx, web): joining and
  leaving between matches, a machine lost mid-match, the list room from
  the MZ-800 (NETJOIN to LIST), and a chosen code.
- `tools/browser_match.mjs` plays two matches in a row.

**Compatibility**

- `lockstep_zx.py` with 0.3.1's `A_BUILD`/`B_BUILD`, against the new relay,
  behaves as today.
- 0.3.1 against the new build gives BUILD MISMATCH; the new side shows the
  update hint.
- The new build against `relay.py` from v0.3.1 gives RELAY TOO OLD.

**Real machines** (the "done when" of #41), on the staging relay and then
on mzpico.com:

- an MZ-800 with an MZPico, a 48K Spectrum and the browser: several
  matches, a join from the list, a join by a chosen code, a leave and a
  pulled cable;
- a Unicard, in the 0.4.0 tester call.

## Steps, one PR each

1. **This document.**
2. **The protocol and the reference relay.** No game change; CI's existing
   tests prove the old behaviour.
   - The "Lasting rooms" section in `docs/net-protocol.md`.
   - `relay/relay.py`: lasting rooms, the countdown and sitting out, the
     list room, aliases and the failed-join limit (in memory), the
     settings.
   - The new `test_relay.py` cases.
3. **The production relay, rooms** (mz-catalog).
   - `net.js`: lasting rooms, the countdown, the marker, the auto-response,
     the single alarm and the attachments.
   - Tested with `test_relay.py` against `wrangler dev`, then staging, then
     deployed. Old clients are unaffected.
4. **The production relay, the registry** (mz-catalog).
   - The `net_rooms` table and the rooms' writes.
   - The `<game>:LIST` room.
   - Aliases: granted by the room, looked up in `netUpgrade` for both entry
     points (the shim gets `STATS`), and checked against random codes.
   - The failed-join limit (built in a limiter object, not the Cache API).
   - `GET /net/rooms`.
   - Tested the same way. This step comes before the game's lobby, because
     the list and the chosen codes need it.
5. **The game's lobby.** Tested with `MATCHES=3`, `JOIN=LIST`, `CODE=`,
   `SITOUT=1`, joins and leaves between matches, and the sizes. These
   builds stay in CI. This step frees the memory step 6 uses.
   - The room session, the LINE store, SETUP, KEYS, END, FLAGS and the
     BREAK bit.
   - Back to the lobby after a match.
   - The blank code entry for HOST and JOIN, the list room client (GO), and
     the chosen code in HELLO.
   - The title's PLAYERS row and the error texts.
   - The `BUILD_ID` change.
   - `docs/setup/README.md`: the lobby, the list, chosen codes, private
     rooms, sitting out, and the new messages.
6. **The marker in the game. Release 0.4.0.**
   - The agreed-frame deal, the delay adjustment, the stage reset, the
     deathmatch's last-player end, the `show_message` fallback, and
     FORFEIT on BREAK.
   - `BUILD_ID` changes again.
   - Tested with `CUT_AT`, `BREAK_AT`, the co-op stage clear, three-machine
     cross-play and the real machines.
   - Released as 0.4.0 together with the tester call, which includes the
     Unicard check. If that check fails, a follow-up PR adds
     `NET_UNICARD_CLASSIC`.
   - At the release, in mz-catalog: the 0.3.1 web build at
     `/bombernet/0.3.1/` and the "Playing an older version?" link.
7. **Later, separately:** the open-rooms list and the join button on the
   BomberNet page (#47), then #48.

## Decisions

The owner's answers to the earlier open questions:

1. **BREAK in a match forfeits.** The machine's players drop out, and the
   machine returns to the lobby at once. BREAK in the lobby leaves the room.
   A machine that loses interest keeps its place for the next match.
2. **A lost or forfeiting player dies at frame F** and is out for the rest
   of the match. "Standing still" would leave a deathmatch round to be won
   by bombing a statue.
3. **Deathmatch with one player left.** The survivor takes the round and,
   at the next round start, wins the match through the existing box, which
   counts in the room's score. This reuses existing code, and an opponent
   leaving is a win.
4. **Who starts.** The host alone, once 2 or more players are in; two local
   players on one machine are enough, and nobody readies up. A 4-second
   countdown lets any member sit the match out with BREAK (a second BREAK
   undoes it). This keeps #44's
   simplicity without dragging in a member who doesn't want to play.
5. **Scores.** Matches won (deathmatch) and best score (co-op), per machine
   and local player, lost when the machine leaves, and not given back on
   rejoin. There is no identity to give them back to.
6. **Listing.** Lasting rooms are listed by default, and the host hides one
   with LISTED in the lobby. A hidden room with a chosen code is a private
   room.
7. **The registry is a D1 table in `STATS`.** It needs no new Durable
   Object class, the relay already writes there, and the alias needs a
   unique key, which D1 gives.
8. **The limits are as proposed**, and all are relay settings (see
   Settings). The 5 s for gone (6 s since 0.4.0-rc2) stays above the worst co-op bonus skew.
9. **A fifth machine is refused** with ROOM NOT FOUND OR FULL. Watching is
   #48.
10. **The `BUILD_ID` change in 0.4.0 is accepted.**
    - The 0.3.1 browser build stays at `/bombernet/0.3.1/` until 0.5.0,
      with a "Playing an older version?" link.
    - BUILD MISMATCH adds `UPDATE TO THE LATEST VERSION`.
11. **The STM32 Unicard** is checked in the 0.4.0 tester call. If it fails,
    MZ-800s with a Unicard fall back to classic rooms (see the
    `netdev_card.c` section).
12. **The relay is a generic layer plus a BomberNet module** for game id
    0x424E. This is accepted.
13. **AWAY.** A member whose player bytes were all zero through the whole
    previous match sits out the next match automatically and is shown as
    AWAY; any key from that machine clears it. A match of no input is the
    one sure sign that nobody is at the machine, and BREAK needs someone
    there.
14. **Past the failed-join limit, every join is refused.** An address
    with 30 failed joins in the last 10 minutes gets error 7 for every
    join, a correct code included, until its sliding window drops back
    under the limit; the refusals themselves do not count. A guesser
    must not be able to tell real codes from wrong ones. Creating a room
    and LIST stay allowed. (Decided at step 4, when the review found
    that "a correct code still joins" let a guesser test codes at any
    rate.) A chosen code obeys the same limit, as it could test codes
    too: every claim counts as an attempt.
15. **The host removes a machine** (#47, December 2026). In the lobby the
    host held SPACE, moved a marker with UP or DOWN and removed the marked
    machine with LEFT or RIGHT; SPACE therefore started when it was let go.
    Decision 19 replaced the chord with a menu.
    The removed machine reads `THE HOST REMOVED THIS MACHINE`, is dropped
    (`ROOM CLOSED OR CONNECTION LOST`), and its address (IPv6 per /64) may
    not join that room again for a minute (`RELAY_REMOVED_S`, 60 s:
    the owner chose a minute over the proposed 10). Relay
    only: no new game build. See "The host removes a machine".

16. **Permanent rooms PLAY and CZSK** (December 2026). Rooms with fixed
    codes, in the relays' settings (`RELAY_PERMANENT`), always listed and
    shown even when empty. The first join to an empty one makes it, its
    joiner the host; when it empties it is gone again until the next join.
    The host cannot hide it. Against squatting: only the current build
    (`RELAY_PERMANENT_BUILD`) may join them, and a host that starts no match
    within 2 minutes of host time, counted while another machine is in (in
    the lobby or a countdown, not in a match), passes the role on (`RELAY_PERMANENT_HOST_S`); each removal costs it 30 s of it.
    See "Permanent rooms".

17. **Names: typed on the machine, option A only** (December 2026). Up to
    8 characters of `A`-`Z` and `0`-`9`, in RAM only, sent in HELLO and
    shown by the relays: the lobby rows, the deathmatch result, the list
    room and `GET /net/rooms`; never in a match. No name in the program
    file, on the card or in the browser's storage (see "Names").
18. **A filter for offensive names, and the names public** (December
    2026). Both relays check a name against one blocklist with an
    allowlist; a blocked name is no name, silently. The filter is best
    effort, and the host's remove-a-machine key (#47) is the remedy. The
    names, filtered, are in the registry and in `GET /net/rooms`.
19. **The host's lobby is a menu** (December 2026, replacing Decision 15's
    chord). The owner chose it over keeping the chord with a visible
    release start: SPACE (fire) starts the countdown when pressed; UP and
    DOWN move a cursor bar over MODE, the other machines and LISTED; LEFT
    or RIGHT change the row, or on a machine arm its removal, which a
    second LEFT or RIGHT confirms; UP, DOWN, SPACE or BREAK disarm it. The
    same keys as the title menu, and a joystick drifting as fire is pressed
    starts. Relay only: it applies to every 0.4.0 build, rc1 included. See
    "Keys and rates" and "The host removes a machine".

New since the first version: choosing a room on the machine (the list
room), host-chosen codes, private rooms, the failed-join limit, and AWAY. The
registry moved before the game's lobby in the step order.

## Still open

Only checks for the implementation remain; there are no open decisions.

- Whether auto-answered IDLE messages count as requests.
- Whether socket attachments count as rows written.
- That the MZ-800 build has room for `NET_UNICARD_CLASSIC`, if it is needed.
