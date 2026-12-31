# Testing BomberNet 0.4.1

Thank you for trying the test build of BomberNet 0.4.1! It is a fix release
after 0.4.0: the game should answer your keys and your joystick sooner, in a
match and in the lobby. Nothing in the rules changed. Please tell us whether
it feels better on your machine, above all on a real one.

## Where to get it

- **GitHub:** the pre-release *BomberNet 0.4.1-rc1 (test build)* on the
  [releases page](https://github.com/MZPico/BomberNet/releases), one file
  for each machine, as in a normal release.
- **The browser version** on the BomberNet page of
  [staging.mzpico.com](https://staging.mzpico.com/bombernet/), updated to
  the test build when the test build is published.

The title screen shows `0.4.1-RC1` at the bottom right.

**0.4.1-rc1 plays with 0.4.0** (the same build): a room can mix the two.
Each fix below works on the machine that runs the test build.

## New in rc1

- **Joysticks on the ZX Spectrum.** A Kempston or Fuller joystick is read
  in every frame, also when the network is late. In 0.4.0 a short push
  could be missed and the figure answered the stick later than the keys.
- **Your own figure does not wait for the network.** In 0.4.0 your figure
  moved as you pressed, but its step was drawn only after the other
  machines' messages for that frame had arrived, so a slow network made it
  stutter. Now it is drawn before that wait (not on the Apple II).
- **Your own bombs at once.** A bomb you drop shows under your figure as
  you press, instead of a moment later (not on the Apple II).
- **Atari XL.** The same two changes; and your figure is drawn where you
  moved it (0.4.0 drew it a step behind while you walked).
- **The lobby and the room list.** A key is sent as soon as it is pressed,
  and the highlighted row moves at once on your own machine, without
  waiting for the relay (on the Apple II it still follows the relay).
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
  before (see the [network play guide](setup/README.md#the-relay)).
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
   as the keys?
3. **Dropping bombs.** Drop a bomb while you stand and while you walk. It
   should show at once, under your figure. Tap fire quickly several times:
   one bomb for each press, never two for one press and never none. Does a
   bomb ever show for a moment and disappear again? If so, tell us how
   often and whether a wall, another bomb or your bomb limit was in the way.
4. **Jumps back.** When your figure dies, or a round ends while you walk,
   it may jump back a cell or two. Is that more or less often than in
   0.4.0? Does anything else look wrong for a moment: a figure drawn
   twice, a leftover of your figure, a wrong colour?
5. **Atari XL.** All of the above; and does your figure stay under your
   control at the place you see it, without sliding a step behind?
6. **The lobby.** As the host, move the highlight with UP and DOWN over
   the mode, the other machines and LISTED, slowly and quickly. It should
   move with each press. Does it ever jump back, skip a row, or stop on a
   row other than the one LEFT and RIGHT then change? Arm a removal (LEFT
   or RIGHT on a machine's row) and cancel it.
7. **The room list.** JOIN with the code blank, then UP, DOWN, LEFT and
   RIGHT through the rooms and the pages. Is the room you join with SPACE
   the one that was highlighted?
8. **Mixed versions.** A room with a 0.4.0 machine and a 0.4.1-rc1
   machine (both on the same relay): do the matches start and end as
   usual, without DESYNC or BUILD MISMATCH?
9. **MSX.** Does the game start on your MSX and DOS version? If it says
   there is too little memory, send us the whole message.
10. **Sound.** Your own steps: does any step sound twice, or not at all?

## Tell us how it went

Fill in a
[test report](https://github.com/MZPico/BomberNet/issues/new?template=test-report.yml),
whether it worked or not. As the version write `0.4.1-RC1` and the file
you loaded, and choose the relay you actually used: "The staging relay", or
"My own relay" with a Unicard. Please name the machine, the network device
and the joystick, and say whether it is a real machine or an emulator.
Photos of the screen help a lot, especially of any message.
