# Testing BomberNet 0.4.1

Thank you for trying the test build of BomberNet 0.4.1! It is a fix release
after 0.4.0: the game should answer your keys and your joystick sooner, in a
match and in the lobby. Nothing in the rules changed. Please tell us whether
it feels better on your machine, above all on a real one.

## Where to get it

- **GitHub:** the pre-release *BomberNet 0.4.1-rc2 (test build)* on the
  [releases page](https://github.com/MZPico/BomberNet/releases), one file
  for each machine, as in a normal release.
- **The browser version** on the BomberNet page of
  [staging.mzpico.com](https://staging.mzpico.com/bombernet/), updated to
  the test build when the test build is published.

The title screen shows `0.4.1-RC2` at the bottom right.

**0.4.1-rc2 plays with rc1 and with 0.4.0** (the same build): a room can
mix them. Each fix below works on the machine that runs the test build.

## New in rc2

- **A match starts with less input delay.** The relay sets the delay a
  match starts with from how fast each machine answers it in the lobby,
  and every machine answered a lobby frame later than it could. Now it
  answers at once. The delay is shared by the whole room, and the slowest
  machines set it, so it pays most to update those.
- **Commodore 64.** Its lobby was slow (about 6 pictures a second), so a
  match between two C64s started at nearly the highest delay: the other
  players' figures and all bombs answered almost half a second late at
  first, and it took the first 20 seconds or so of each match to come
  down. A room with one C64 and a fast machine started at about half of
  that. The lobby is faster now, and with the change above two C64s start
  at about half the delay they had. (Measured in the VICE emulator; a real
  WiC64 or Ultimate is what we want to hear about.)

## New in rc1

- **Joysticks on the ZX Spectrum.** A Kempston or Fuller joystick is read
  in every frame. In 0.4.0 the stick was read only in frames that were in
  time: in a match with a slower machine most pushes were missed or came
  late. The keyboard and the Sinclair and Cursor joysticks were not
  affected.
- **Your own figure does not wait for the network.** In 0.4.0 your figure's
  step was drawn only after the other machines' keys for that frame had
  arrived: in a room with a slower machine, or on a slow network, the
  faster machines answered late. Now it is drawn before that wait (not on
  the Apple II).
- **Your own bombs at once.** A bomb you drop shows under your figure as
  you press, instead of a moment later (not on the Apple II).
- **Atari XL.** The same two changes; and your figure is drawn whole
  while you walk (in a 0.4.0 network match half of it, or all of it, could
  vanish).
- **The lobby and the room list.** A key is sent as soon as it is pressed,
  and the highlighted row moves at once on your own machine, without
  waiting for the relay's answer (on the Apple II it still follows the
  relay). This needs a relay that knows the new build: the staging relay
  and the public one do; a relay of your own must be this test build's
  `relay/relay.py`, or the highlight follows the relay as before.
- **MSX.** The game needs less free memory, and the message for too little
  memory is readable on MSX-DOS 1.

## The staging relay

The test build plays through the **staging relay**, `staging.mzpico.com`,
not the public one. So you meet only other testers there, and the rooms may
be reset now and then.

- **Spectrum, CPC, MSX, Atari XL, C64, Apple II, Amiga, Atari ST, PC, BBC
  Master, Picopad:** nothing to do, the files already point at the staging
  relay.
- **MZ-800 with an MZPico:** the MZ-800 file takes its relay from the card,
  so it plays on the public relay unless you set the staging one in
  `mzpico.ini`:

  ```
  [cloud]
  net_relay = staging.mzpico.com
  net_port = 80
  ```

  Either relay is fine for this test. Remove the two lines again to go
  back to the public relay.
- **MZ-800 with a Unicard:** it plays only through a relay of your own, as
  before (see the [network play guide](setup/README.md#the-relay)). Take
  `relay/relay.py` from this test build too.
- **Browser:** play on the staging BomberNet page (see above); it uses the
  staging relay by itself.

## What to try

The [network play guide](setup/README.md) explains how everything works.
Please try, in a network match with at least one other machine:

1. **Walking.** Walk around, turn corners, stop and start. Does your
   figure answer at once, and does it move evenly? Compare with 0.4.0 on
   the same machine and network if you can. A real ZX Spectrum Next or
   eLeMeNt ZX is what we want to hear about most: players found them
   sluggish in 0.4.0.
2. **A joystick on the Spectrum** (Kempston or Fuller; set it on the
   title's PLAYER rows). Short taps of the stick: does each one move the
   figure a cell? Does fire drop a bomb every time? Does it feel the same
   as the keys? Hold fire and change the direction: that must be one bomb.
   And choose KEMPSTON or FULLER with no joystick interface connected, on
   a real Spectrum or a clone above all: the figure must not move or drop
   bombs by itself.
3. **Dropping bombs.** Drop a bomb while you stand and while you walk. It
   should show at once, under your figure. Tap fire quickly several times:
   one bomb for each press, never two for one press and never none. Does a
   bomb ever show for a moment and disappear again? If so, tell us how
   often and whether a wall, another bomb or your bomb limit was in the way.
4. **Jumps back.** When your figure dies, or a round ends while you walk,
   it may jump back a cell or two. Is that more or less often than in
   0.4.0? Does anything else look wrong for a moment: a figure drawn
   twice, a leftover of your figure, a wrong colour?
5. **Atari XL.** All of the above; and is your figure whole all the time
   while you walk? Is the game as fast as 0.4.0, also at a stage's start?
6. **The lobby.** As the host, move the highlight with UP and DOWN over
   the mode, the other machines and LISTED, slowly and quickly. It should
   move with each press. Does it ever jump back, skip a row, or stop on a
   row other than the one LEFT and RIGHT then change? Arm a removal (LEFT
   or RIGHT on a machine's row) and cancel it.
7. **The room list.** JOIN with the code blank, then UP, DOWN, LEFT and
   RIGHT through the rooms and the pages. Is the room you join with SPACE
   the one that was highlighted?
8. **Mixed versions.** A room with a 0.4.0 machine and a test build
   machine (both on the same relay): do the matches start and end as
   usual, without DESYNC or BUILD MISMATCH?
9. **MSX.** Does the game start on your MSX and DOS version? If it says
   there is too little memory, send us the whole message.
10. **Sound.** Your own steps: does any step sound twice, or not at all?
    In the lobby, does each key give its tone as you press it?
11. **The start of a match** (from rc2 on). The lobby shows the delay it
    would start with (`DELAY ...MS`) once two players are in; wait a few
    seconds after the last machine joined. What does it say with your
    machines, and with 0.4.0 on the same machines? In the
    first seconds of a match, do the other players' figures and the bombs
    answer as quickly as later in the match? A room with two C64s, or a C64
    and another slow machine, is the one to try first.
12. **C64 and BBC Master.** Their network builds were rearranged inside to
    make room. Does a network match still connect and run to its end, on a
    WiC64, an Ultimate, or the Master's Wi-Fi modem?

## Tell us how it went

Fill in a
[test report](https://github.com/MZPico/BomberNet/issues/new?template=test-report.yml),
whether it worked or not. As the version write `0.4.1-RC2` and the file
you loaded, and choose the relay you actually used: "The staging relay", or
"My own relay" with a Unicard. Please name the machine, the network device
and the joystick, and say whether it is a real machine or an emulator.
Photos of the screen help a lot, especially of any message.
