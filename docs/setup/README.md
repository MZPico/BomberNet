# Setting up BomberNet

One page per platform, with what it runs on, how to load it, what network
play needs on it, and the keys. The files are on the
[releases page](https://github.com/MZPico/BomberNet/releases) and on
[mzpico.com](https://mzpico.com/titles/bombernet/), where the game also
runs in the browser.

| Platform | Guide |
|---|---|
| Sharp MZ-800 (the MZ-700 plays locally) | [mz-800.md](mz-800.md) |
| ZX Spectrum 48K and up | [zx-spectrum-48k.md](zx-spectrum-48k.md) |
| eLeMeNt ZX in 128K mode, with an ESP-01 | [element-zx-128k-esp01.md](element-zx-128k-esp01.md) |
| ZX Spectrum Next (untried on hardware) | [zx-spectrum-next.md](zx-spectrum-next.md) |
| Amstrad CPC | [amstrad-cpc.md](amstrad-cpc.md) |
| MSX (experimental) | [msx.md](msx.md) |
| Atari XL/XE | [atari-xl.md](atari-xl.md) |
| Apple II (experimental) | [apple2.md](apple2.md) |
| Commodore 64 | [c64.md](c64.md) |
| Amiga | [amiga.md](amiga.md) |
| Atari ST | [atari-st.md](atari-st.md) |
| IBM PC, DOS | [pc-dos.md](pc-dos.md) |
| BBC Master 128 (experimental) | [bbc-master.md](bbc-master.md) |
| Picopad Wifi / Pro (experimental) | [picopad.md](picopad.md) |
| Browser | nothing to set up: [play](https://mzpico.com/bombernet/) |

The **experimental** machines are new in 0.4.0 and have been tested in
emulators only (the Picopad on a desktop computer; the Apple IIc and IIgs
not at all), not yet on the real machine.

The rest of this page is about network play, which works the same on all of
them.

## A room

A room stays open for as long as somebody is in it: its players play one
match after another, machines come and go between the matches, and the
lobby keeps the score.

1. **Open a room.** On the title screen set NETWORK to **HOST** and press
   SPACE. The code entry opens with the code blank (`- - - -`): SPACE now
   opens a room with a random four-letter code. To choose the code
   yourself, type four letters first (I and O are not used); if another
   room has that code already, the lobby says `ANNA TAKEN - ROOM KQZT` and
   the room keeps its random code.
2. **Join one.** Set NETWORK to **JOIN** and press SPACE. Type the room's
   code and press SPACE, or press SPACE with the code blank to see the
   **open rooms**, three to a page: each shows its code, the mode, how many
   players and whether a match is running, and below that who is in it
   (`ANNA ZX48  BOB MZ800  CPC`: a name and its machine, or just the
   machine). UP and DOWN pick one (LEFT and RIGHT turn the pages), SPACE
   joins it. A room you picked that filled up meanwhile says ROOM NOT
   FOUND OR FULL, and the list comes back. In the code entry UP and DOWN
   also step through the letters, LEFT and RIGHT move along the code (not
   with the Spectrum's Q A O P, which are letters here), and
   DELETE clears a letter. In the browser you can also pick a room from the
   list of open rooms on the BomberNet page at mzpico.com and press Join;
   the game opens and asks "Join room ANNA?" first.

   ENTER (RETURN) works as SPACE in the code and name entries, in the list
   of rooms and in the lobby. SPACE with only one to three letters of a
   code typed, or a digit typed into a code, gives a low beep. BREAK
   leaves the code entry.

   **PLAY and CZSK are always open.** Join PLAY to meet anybody (CZSK for
   Czech and Slovak players): type the code, or pick it at the top of the
   list. If nobody is in it, you are its host; the others join you there.
   Its host cannot hide it from the list, and a host that starts no match
   for two minutes while somebody else is there passes the host's role to
   the next machine (the lobby says who is host now). A machine on which
   nobody presses a key for ten minutes in their lobby is sent out, with a
   warning a minute before. Only the latest version of BomberNet can join
   PLAY and CZSK.
3. **The lobby** lists the machines in the room (up to four), each with its
   score: matches won in a deathmatch, the best score in co-op. The first
   machine in the room is the host (when it leaves, the next one is). Its
   lobby works like the title menu: UP and DOWN move the bar over the
   mode, the other machines and LISTED, and LEFT and RIGHT change the
   mode or LISTED. SPACE (or fire) starts the match as soon as you press
   it, once there are two players or more, two on one machine included.
   Nobody else has to do anything.
4. **The start** counts down from four. Press BREAK (ESC on most machines)
   during the countdown to **sit this match out**; press it again to play
   after all. The host's BREAK cancels the start.
5. **After the match** every machine is back in the lobby, which shows the
   result and the scores. Somebody who joined while the match ran plays in
   the next one.

BREAK in the lobby leaves the room for the title (in the countdown it does
so too once nothing has come from the relay for ten seconds). BREAK in a match gives
that match up: your machine goes back to the lobby at once and stays in the
room for the next match.

**Removing a machine.** The host can send a machine out of the room: move
the bar with DOWN onto that machine's row and press LEFT or RIGHT. The row
says REMOVE and the lobby asks `REMOVE MACHINE 2`; press LEFT or RIGHT
again to remove it. UP, DOWN, SPACE or BREAK instead keep everybody (they
only take the question back). The removed machine shows ROOM CLOSED OR
CONNECTION LOST and cannot join that room again for a minute. Only in the
lobby, not during a match.

**A machine that drops out of a match** (it gave up with BREAK, or lost
its link) does not end the match for the others: the missing players die on every
screen at the same moment, and the rest play on. When a link just goes
silent, the screens may first stand still for six or seven seconds. In a deathmatch the
player left alone wins the round and, at the next round, the match. A
machine that lost its link shows CONNECTION LOST and can join the room
again for the next match. A machine so slow that it holds all the others at
a crawl for 20 seconds is dropped from the match in the same way.

**In the browser, keep the game's tab in view during a match.** A tab
hidden for five seconds in a network match gives up the match, so that
the others need not wait for it. In a lobby you can leave the tab, for
instance to send the room's code to a friend: the room waits for you. A
phone may pause the page when you switch apps, and then you may be
dropped from the room.

A machine that sent no key through a whole match is shown as **AWAY**: it
sits the next matches out by itself, until somebody presses a key on it.

**LOCAL** on each machine is how many players sit at it: two people on one
keyboard and two on another machine is as fine as four machines with one
each. The room seats up to four players; a machine left without a seat
watches the match. Any platforms can share a room; every machine runs the
same game frame for frame. In a deathmatch the first to win three rounds
wins the match.

**Your name.** With NETWORK on HOST or JOIN, the last line of the title
menu is **NAME**. Move to it and press SPACE. The cursor waits after the
name you have, so typing adds to it and DELETE takes characters off the
end. Type letters and digits, up to eight characters in all, and press
SPACE or ENTER. UP and DOWN step through the letters and the digits 0 to 9; on the ZX Spectrum and the MSX that is
the way to a digit, as their digit keys type none. The Spectrum's usual UP
and DOWN keys, Q and A, are letters here: for a digit first set PLAYER 1 to
a joystick, or to SINCLAIR 6 TO 0 (then 9 is UP and 8 is DOWN). LEFT and
RIGHT move along the name. BREAK leaves the entry and puts back the name you had. The
lobby shows your name next to your machine, `1 ANNA     MZ800`, and the
result line uses it, `ANNA WINS THE MATCH`; the list of open rooms and the
BomberNet web page show it too. Without a name your machine is shown as
before. The name stays until the machine is switched off or reset. Names
are chosen by the players themselves and not checked against anybody;
names with swear words are shown as no name, and a host who still sees a
name that does not belong can remove that machine from the lobby.

**Listed and private rooms.** A room is in the list of open rooms unless
its host switches it to `LISTED NO` in the lobby: DOWN to the LISTED row,
then LEFT or RIGHT. A room that
is not listed and has a chosen code is private: only those told the code
can join. Choose a code that is not a word for a private room: a word is
easy to guess.

## The input delay

A key acts a few frames after it is pressed, the same number on every
machine, so that everybody's keys reach everybody in time: the lobby shows it
as DELAY, in milliseconds. The relay measures the round trips in the lobby
and picks the delay; during the match the host lowers the delay when every machine
has time to spare and raises it when everybody keeps waiting, never above
the lobby's figure. On a home network the delay is one or two frames (60 to 120 ms);
through the internet usually two or three.

**Your own figure moves at once.** Every machine draws its own players where
their keys will take them, without waiting for the delay. The other players,
the monsters and all bombs, your own too, come after the delay. Only when
the others' keys are late, and a machine has to wait for them, does your own
figure stand still too. When your figure dies, or a round ends while you walk, it may jump back a cell or
two.

The fast machines also keep the game moving when the others' keys are late,
where a slower machine waits for them: the browser, the PC (from a 286 up),
the Amiga, the Atari ST, the Picopad, and the ZX Spectrum Next and the
eLeMeNt ZX, which the game switches to their turbo speeds (28 and 20 MHz; not
yet tried on real ones). They run a few frames ahead, your bombs and the
monsters too, and show the other players where their keys last put them: one who starts moving or turns
catches up when the real keys arrive (a cell of a jump at most), and nobody
is ever shown walking past where they stopped. `/NOROLLBACK` on the PC and
`?runahead=0` on the browser page switch this running ahead off: your own
figure still moves at once, but the game waits for late keys.

## The relay

The machines talk through a relay server; the game is built for
`api.mzpico.com`, the public one. Every network device but the Unicard
reaches it; nothing to configure.

For a home network without the internet, or to keep a party local, run the
reference relay from the sources on any PC that has Python (the command
as for a Linux or macOS shell; on Windows set the variable first with
`set RELAY_TCP_HOST=0.0.0.0`, then run the `uvicorn` line):

```
git clone https://github.com/MZPico/BomberNet
cd BomberNet/relay && pip install -r requirements.txt
RELAY_TCP_HOST=0.0.0.0 uvicorn relay:app --host 0.0.0.0 --port 8765
```

Then point each machine at that PC (say 192.168.1.10):

| Platform | Where |
|---|---|
| IBM PC | `BOMBER /RELAY=192.168.1.10` |
| Spectrum, CPC, MSX, Atari XL, C64, Apple II, Amiga, Atari ST, BBC Master, Picopad | `tools/set_relay.py <file> 192.168.1.10` rewrites the release file's relay address (`.tap`, `.dsk`, `.cpc`, the MSX's `.com`, `.xex`, `.prg`, `.d64`, the Amiga program or `.adf`, the ST's `.prg` or `.st`, the BBC's `.ssd`, the Apple II's `.po`, the Picopad's `.zip`); without an address it shows the file's relay; `api.mzpico.com:80` sets the public relay again |
| MZ-800 with an MZPico | `mzpico.ini`: `[cloud]` `net_relay = 192.168.1.10`, `net_port = 8765` |
| MZ-800 with a Unicard | `/unicard/network.cfg`: `NETRELAYADDR`, `NETRELAYPORT` (8766, the relay's TCP port). A Unicard plays only through such a relay, never through the public one |
| Browser | the page on mzpico.com always uses the public relay |

## The messages

| Message | Meaning |
|---|---|
| NETWORK row dimmed, reading NONE | no network device was found when the game started; see the platform's guide |
| NO CONNECTION | the relay did not answer: no network, no DHCP, a wrong relay address, or a Wi-Fi device not joined to its network |
| ROOM NOT FOUND OR FULL | no room has that code (rooms close when everybody leaves), or four machines are in it already, or its host removed your machine in the last minute. After many wrong codes from one network (30 in 10 minutes), every join from it is refused like this for up to 10 minutes, even with the right code; hosting a room and the list of open rooms still work, but a chosen code then reads TAKEN |
| BUILD MISMATCH, UPDATE TO THE LATEST VERSION | the room was opened by a BomberNet whose game logic or protocol differs: every machine in a room must run the same build; get the latest version on each |
| RELAY TOO OLD | the relay does not know lasting rooms: a relay of your own from before BomberNet 0.4.0; update it |
| ROOM CLOSED OR CONNECTION LOST | the room closed (nobody started a match or pressed a key for ten minutes; the lobby warns a minute before), the host removed your machine (the lobby said THE HOST REMOVED THIS MACHINE just before), or the link to the relay was lost. In PLAY and CZSK also: nobody pressed a key on this machine for ten minutes |
| NETWORK ERROR nn | the device refused a command; nn is its code |
| WAITING FOR PLAYERS | the room needs two players to start |
| NOT ENOUGH PLAYERS | the countdown ended with fewer than two players left to play (the others sat out or are AWAY) |
| START CANCELLED, HOST LEFT | the host pressed BREAK in the countdown, or left the room |
| MATCH STARTING - YOU PLAY NEXT | you joined during the countdown: you play in the next match |
| ... IS HOST NOW | in PLAY and CZSK: the host started nothing for two minutes, so the next machine is the host |
| ROOM CLOSES IN 1 MIN | nobody pressed a key for nine minutes: press one to stay (in PLAY and CZSK only your own machine leaves) |
| MATCH RUNNING - YOU PLAY NEXT | you joined while a match runs, or gave it up: you play in the next one |
| YOU SIT OUT THIS MATCH | you pressed BREAK in the countdown (BREAK again to play after all) |
| AWAY - PRESS ANY KEY | this machine sent no key through the last match: it sits the matches out until a key is pressed |
| DESYNC - MATCH VOID | the machines disagreed about the game, which they check every sixteen frames: the match ends without a score. It should not happen: please [report it](https://github.com/MZPico/BomberNet/issues/new?template=test-report.yml) with the platforms involved |
| RESULTS DIFFER - NO SCORE | the machines ended the match differently: no score. Please report it, as for DESYNC |
| TIME LIMIT - MATCH VOID | the match ran for about 65 minutes, the longest there is: no score |
| NO INPUT - MATCH VOID | nothing came from any machine for a minute: no score |
| NOBODY LEFT - MATCH VOID | every player dropped out of the match: no score |
| CONNECTION LOST | this machine lost the link, or was too slow for the others and was dropped; it leaves the room. The others play the match on without it |

## Tell us how it went

Tried it on a machine, real or emulated? Please fill in a
[test report](https://github.com/MZPico/BomberNet/issues/new?template=test-report.yml),
whether it worked or not: some machines and network devices have never
been tried on real hardware.
