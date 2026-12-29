# Testing BomberNet 0.4.0

> These were the notes for the test builds, up to rc8. The release 0.4.0 is
> rc8 with the public relay in place of the staging one, and one fix in the
> browser (a host who leaves the tab keeps the room): to play, take the
> [latest release](https://github.com/MZPico/BomberNet/releases/latest).

Thank you for trying the test build of BomberNet 0.4.0! It brings rooms that
stay open: the players play one match after another, and machines come and
go between the matches. Please break it before the players do.

## Where to get it

- **GitHub:** the pre-release *BomberNet 0.4.0-rc8 (test build)* on the
  [releases page](https://github.com/MZPico/BomberNet/releases), one file
  for each machine, as in a normal release.
- **The browser version** on the BomberNet page of
  [staging.mzpico.com](https://staging.mzpico.com/bombernet/), updated to
  the test build when the test build is published.

The title screen shows `0.4.0-RC8` at the bottom right.

**New in rc8:** a fix for machines on a **Wi-Fi modem**: the Atari ST, the PC
(with a modem, not Ethernet) and the BBC Master. The game now makes sure that
the modem has ended the old call before it dials again, so leaving one room
and joining the next should always work. With some modem firmware an rc7 BBC
Master could not host or join a second room (NO CONNECTION) until the game
was loaded again. We have tried this
with emulated modems only, so if you have a real one, please try step 20
below. Nothing changes in the game on the other machines. The setup guides
are corrected too: how the input delay works, what every lobby message
means, and how to type a digit in your name on a Spectrum.

**rc8 plays with rc7, rc6 and rc5** (the same build). Please update an ST, a
PC or a BBC Master on a Wi-Fi modem; the others when you like.

**New in rc7:** four more machines, all of them **experimental**: the MSX,
the Apple II, the BBC Master 128 and the Picopad handheld. They play on
their own and over the network, in one room with all the others. We have
tested them in emulators only (the Picopad on a desktop computer), so a
report from a real one is worth a lot, even "it does not start":
- **MSX** (64 KB, MSX-DOS): `bombernet-0.4.0-rc8-msx.com`, with a network
  interface that has TCP/IP UNAPI ([guide](setup/msx.md));
- **Apple IIe, IIc, IIgs** (64 KB): `bombernet-0.4.0-rc8-apple2.po`, with a
  FujiNet ([guide](setup/apple2.md)). It boots from the FujiNet or a hard
  disk card, not from a 5.25" floppy. Only the IIe has been tested, in an
  emulator; the IIc and the IIgs have not been tried at all, and the game
  may not start there or may run at the wrong speed;
- **BBC Master 128:** `bombernet-0.4.0-rc8-bbc-master.ssd`, with a Wi-Fi
  modem on the RS423 port ([guide](setup/bbc-master.md));
- **Picopad Wifi or Pro:** `bombernet-0.4.0-rc8-picopad.zip`, with its own
  Wi-Fi, whose name and password go in the file `BOMBER/WIFI.TXT` on the SD
  card ([guide](setup/picopad.md)). It has never run on a real Picopad.

On the machines from before, the lives count in your own entry of the status
line, which could flicker in a network match (Atari ST, Amiga, PC, MZ-800,
Spectrum), is now steady.

**rc7 plays with rc6 and rc5** (the same build): update when you like.

**New in rc6:** a machine that loses its connection while it waits in a
lobby notices it after about 10 s and goes back to the title (ROOM CLOSED
OR CONNECTION LOST), instead of showing the old lobby for ever (not on the
MZ-800 yet: its card keeps the connection itself). In the browser, a tab
you leave hidden for 5 s during a network match gives the match up, so the
others play on instead of waiting for it. A figure that was dying when you
left a game no longer leaves its colour on the title screen or in the
lobby. A game on your own (NETWORK OFF) no longer starts from the same map
every time. The machines now tell the relay why they gave up, which helps
us find the cause of a dropped machine. The staging relay also changed:
- a machine left in the lobby of PLAY or CZSK with no key pressed for 10
  minutes leaves the room (a minute before, its lobby says ROOM CLOSES IN
  1 MIN, though only that machine leaves; it then shows ROOM CLOSED OR
  CONNECTION LOST);
- with a ZX Spectrum as the host and at least one other kind of machine in
  the match, the input delay now adjusts during the match, as with any
  other host;
- a match still running after about 65 minutes is ended as TIME LIMIT -
  MATCH VOID (nobody scores) instead of CONNECTION LOST;
- a machine that holds all the others at a crawl for 20 s is dropped from
  the match, and the others play on;
- hosting more than 30 rooms in 10 minutes from one network is refused for
  a while (ROOM NOT FOUND OR FULL);
- an update of the mzpico.com website no longer drops the players in a
  room (an update of the relay itself still does).

**rc6 plays with rc5** (the same build): update when you like. The game's
fixes above need rc6 on that machine; the relay's changes apply to rc5 too.

**New in rc5:** in a network match your own figures blink at the start of
every round, and your entry in the status line is a bar in your player's
colour (on the Atari XL a light bar, with the lives in your colour); local
games look as before. On the MZ-800, the ZX Spectrum 128K, Next and
eLeMeNt, the CPC and the Atari XL a step sounds as a short click again when
the network is slow (in rc4 it could turn into a long beep). The ZX
Spectrum Next keeps the game's speed at 60 Hz and at the faster VGA
settings. A machine that gives up a match (BREAK, or a lost connection) at
an unlucky moment no longer ends it in DESYNC for the others; this works
only when that machine runs rc5. **rc5 plays with rc4** (the same build),
but please update every machine to get that fix.

**New in rc4:** your own player's step sounds as soon as your figure moves
(in rc3 it came after the input delay); the ZX Spectrum 128K, the Next and
the eLeMeNt keep the run-ahead's saved game in a spare RAM bank, which
leaves room for what comes. **rc4 plays with rc3** (the same build):
update when you like.

**New in rc3:** in a network match your own figure now moves as soon as
you press a key, on every machine (before, it waited for the input delay);
the matches that ended in DESYNC right at the start (a machine that had
played before placed the players differently) are fixed; the ZX Spectrum
48K in FuseX no longer drops out of a match; the Spectrum's colours when a
bomb is dropped are right again; keys in the lobby and the room list give
a tone; a machine that pauses for a few seconds is waited for (6 s) before
the others play on without it.

**rc3 does not play with rc2:** joining a room with an rc2 machine shows
BUILD MISMATCH, and rooms of the other version do not appear in the list.
Please replace every rc2 file with rc3, also on the MZ-800.

**New in rc2:** the highlighted row in the lobby is an inverse bar; the
other players no longer step back a cell in the browser, PC, Amiga and
Atari ST versions; SPACE (or fire) acts as soon as it is pressed on the
title screen and in the lobby, and ENTER works like SPACE in the lobby and
when typing; a room with three or four machines and an MZ-800 no longer freezes
at the start.

## The staging relay

The test build plays through the **staging relay**, `staging.mzpico.com`,
not the public one. So you meet only other testers there, not the players
of 0.3.1, and the rooms may be reset now and then.

- **Spectrum, CPC, MSX, Atari XL, C64, Apple II, Amiga, Atari ST, PC, BBC
  Master, Picopad:** nothing to do, the files already point at the staging
  relay.
- **MZ-800 with an MZPico:** the MZ-800 file takes its relay from the card,
  so without the setting below it goes to the public relay, not the test
  one. **You must set it.** In `mzpico.ini`:

  ```
  [cloud]
  net_relay = staging.mzpico.com
  net_port = 80
  ```

  Remove the two lines again to play 0.3.1 on the public relay.
- **MZ-800 with a Unicard:** it plays only through a relay of your own, as
  before (see the [network play guide](setup/README.md#the-relay)).
- **Browser:** play on the staging BomberNet page (see above); it uses the
  staging relay by itself.

## What to try

The [network play guide](setup/README.md) explains how everything works.
Please try:

1. **A lasting room.** Host a room, let others join, and play several
   matches in a row. Join while a match is running: you should see
   `MATCH RUNNING - YOU PLAY NEXT`, wait in the lobby, and play in the next
   match. Leave and come back.
2. **The room list.** JOIN, then SPACE with the code blank: are the rooms
   there, with the right players and machines? Join one from the list.
3. **Your own code and private rooms.** Type four letters before SPACE when
   hosting. Switch `LISTED` to NO in the lobby (DOWN to it, then LEFT or
   RIGHT): the room should disappear from the list, and only those who
   know the code can join.
4. **Player names.** The NAME row on the title screen: does your name show
   in the lobby, in the room list, in "... WINS THE MATCH" and on the web
   page? Open NAME again: typing should add to the end of your name, and
   BREAK (ESC on the Atari XL) should put the old name back.
5. **PLAY and CZSK**, the two rooms that are always open: join them by code
   or from the top of the list.
6. **The host's lobby and removing a machine.** The host's lobby now works
   like the title menu. One row is highlighted: UP and DOWN move the highlight over the
   mode, the other machines and LISTED; LEFT and RIGHT change the mode or
   LISTED; SPACE (or fire) starts as soon as it is pressed. To remove a
   machine, move the highlight onto its row and press LEFT or RIGHT: the row
   says REMOVE. Press LEFT or RIGHT again to remove it; UP, DOWN, SPACE or
   BREAK keep everybody. With a joystick: does fire start even when the
   stick moves a little as you press it?
7. **Keys at the end of a match.** Keep holding a direction or SPACE as the
   match ends: back in the lobby, the key you are still holding must do
   nothing. Let go and press again: now it works as usual (the host's SPACE
   starts the countdown, the arrows move the highlight and change the settings).
8. **ZX Spectrum Next and eLeMeNt ZX:** the game switches them to turbo
   speed. Does it feel smooth, and does your own player answer the keys at
   once? From rc5 on, on the Next: is the game as fast at 60 Hz (and at
   the other video settings) as at 50 Hz?
9. **Join from the website.** On the BomberNet page, pick an open room and
   press Join: the browser game should open and ask "Join room ...?".
10. **The title screen and typing.** With NETWORK set to HOST or JOIN,
    SPACE or fire opens the code entry (on the NAME row: the name entry)
    as soon as it is pressed; with NETWORK OFF it starts a game. In a code
    or a name, ENTER confirms, BREAK (ESC on the Atari XL) puts back what
    was there before, and a key that cannot be used gives a low tone.
    Names take digits: on the MSX choose them with UP and DOWN; on the
    Spectrum too, but first set PLAYER 1 to a joystick or to SINCLAIR 6 TO 0
    (9 is UP, 8 is DOWN), as Q and A type letters.
11. **Mixed machines.** Any machines in one room, as many different ones as
    you have.
12. **Your own player moves at once in a match** (from 0.4.0-rc3 on). Your figure now moves
    as soon as you press, as in a game on your own, instead of a moment
    later. The others' figures and all bombs still come a moment later.
    How does it feel? When your figure dies, or a round ends while you
    walk, it may jump back a cell or two: tell us how often you see such a
    jump back, and whether it bothers you.
    From rc4 on its step sounds when the figure moves, too: does any step
    sound twice, a step you never made, or a step with no sound?
    From rc5 on the steps should stay short clicks even on a slow network
    (in rc4 the MZ-800, the Spectrum 128K, Next and eLeMeNt, the CPC and
    the Atari XL could beep long).
13. **Which player am I?** (from rc5 on) In a network match your own
    figures blink for a moment at the start of each round, and your entry
    in the status line is a bar in your colour. Is it clear which figure is
    yours, also with two players at one machine? Does any other figure
    blink, or does a figure keep the wrong colour after the blink? In a
    local game (NETWORK OFF) nothing should blink, and the status line
    looks as before. Please name the machine (and on a PC the graphics:
    VGA, EGA or CGA) in your report.
14. **Giving up a match** (from rc5 on). In a match of two to four
    machines, press BREAK (ESC, or RUN/STOP on the C64) on one machine at
    a random moment, several times. The others should play on, or the
    match should end as usual, and never show DESYNC. If you see DESYNC,
    tell us which version each machine ran.
15. **A lost connection in the lobby** (from rc6 on; not the MZ-800). Sit in a lobby, then
    cut the machine's network (switch off the Wi-Fi, pull the cable or
    unplug the modem): after about 10 s it should show ROOM CLOSED OR
    CONNECTION LOST and go back to the title. A lobby with a working
    connection must not do that (unless nobody pressed a key for 10
    minutes: then the room closes, or PLAY and CZSK send you out, with a
    warning line a minute before).
16. **A hidden browser tab** (from rc6 on). In a network match in the
    browser, switch to another tab for about 10 s: the others should play
    on without you, and when you come back your tab should be in the
    room's lobby. A game on your own, or a lobby hidden for a few seconds,
    must stay as it was. (A tab left hidden in a lobby for longer may be
    removed from the room.)
17. **More from rc6:** start a few games on your own: do the maps differ?
    Press BREAK while a figure is dying: is the title screen clean? Leave a
    machine untouched in PLAY's lobby for 10 minutes: do you see ROOM
    CLOSES IN 1 MIN, then the machine sent out? Host with a Spectrum and
    let another kind of machine join: does the delay go down during the
    match?
18. **The new machines** (from rc7 on): an MSX, an Apple II, a BBC Master
    or a Picopad, best a real one. Does the game start, and are the picture,
    the colours and the sound right? Do the keys and the joysticks work? Does
    the NETWORK row find your network device, and does a match with another
    machine run at full speed to its end? Leave a match and join another:
    does the second one connect too? Please name the exact model and the
    network device in your report. BREAK is ESC on the MSX, the Apple II and
    the BBC Master (its ESCAPE key), and B on the Picopad. On the MSX and the
    BBC Master set the title's JOYSTICK row first, or the sticks do nothing.
    A Picopad has one player, and without the network it plays co-op only.
19. **The status line** (from rc7 on): in a network match, does the lives
    count in your own entry stay steady?
20. **A Wi-Fi modem, room after room** (from rc8 on; Atari ST, PC, BBC
    Master). Join a room, play or just wait a moment, leave it with ESC (the
    ESCAPE key on the BBC Master; its BREAK key restarts the machine), and
    join or host another one at once. Do that five times or so, also with ESC
    in the middle of a match and then ESC again in the lobby. A pause of a
    few seconds before the next room opens is normal. Does every room open,
    without NO CONNECTION and without loading the game again? Please name the
    modem and its firmware with the version (most show it after `ATI` in a
    terminal), also when all went well.

## Tell us how it went

Fill in a
[test report](https://github.com/MZPico/BomberNet/issues/new?template=test-report.yml),
whether it worked or not. As the version write `0.4.0-RC8` and the file
you loaded, and choose the relay you actually used: "The staging relay", or
"My own relay" with a Unicard. Photos of the
screen help a lot, especially of any message.
