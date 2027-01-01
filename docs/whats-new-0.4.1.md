<!-- The text above the file table in the GitHub release of v0.4.1: a draft. The release workflow adds the files and
     the merged pull requests; this is pasted above them by hand before the draft is published. -->

## What's new in 0.4.1

A fix release: the game answers your keys and your joystick sooner, in a match and in the lobby. The rules are the same, and **0.4.1 plays with 0.4.0**: a room can mix the two, and each fix works on the machine that is updated.

**Your figure no longer waits for a slower machine.** In 0.4.0 your own step was drawn only after the other machines' keys for that frame had arrived, so in a room with a slower machine, or on a slow network, the faster machines answered late. Now it is drawn before that wait. In our emulators a ZX Spectrum Next, an eLeMeNt ZX and an MZ-800 playing with a slower machine went from about 90 to 100 ms between the key and the step to about 35 to 40 ms (not on the Apple II).

**Your own bombs show at once.** A bomb you drop appears under your figure as you press, not a moment later (not on the Apple II).

**Joysticks on the ZX Spectrum.** A Kempston or Fuller joystick is read in every frame. In 0.4.0 it was read only in frames that were in time: in a match with a slower machine most pushes were missed or came late.

**A match starts with less input delay.** The relay sets the delay a match starts with from how fast each machine answers it in the lobby, and every machine answered later than it could. The Commodore 64's lobby was slow on top of that: two C64s started a match at 420 ms and needed about 20 seconds to come down; now they start at about 180 to 240 ms, about half (in the VICE emulator). The delay is shared by the whole room and the slowest machines set it, so update those first.

**A quicker lobby.** A key is sent as soon as it is pressed, and the highlighted row moves at once on your own machine, in the host's menu and in the list of rooms (on the Apple II it still follows the relay). With a relay of your own, the highlight moves at once only with this release's `relay.py`; 0.4.0's still works, with the highlight following the relay as before.

**Also fixed**
- Atari XL/XE: in a network match your figure is drawn whole while you walk (half of it, or all of it, could vanish).
- MSX: the game needs less free memory, and the message for too little memory is readable on MSX-DOS 1.

**Known limits**
- These fixes have been measured in emulators only. Reports from real machines are welcome, above all a ZX Spectrum Next, an eLeMeNt ZX, a Commodore 64 with a WiC64 or an Ultimate, and a Kempston or Fuller joystick: [tell us how it went](https://github.com/MZPico/BomberNet/issues/new?template=test-report.yml).
- A Commodore 64 in a network match is at the limit of its speed: with three or four players above all, the match can run up to about 10 % slow, and the whole room with it. 0.4.0 had this too, and showing your own step early costs the C64 a little more time (measured in emulators).
- The MSX, the Apple II, the BBC Master 128 and the Picopad are still experimental.
- The known limits of 0.4.0 still hold.

**Tested a 0.4.1 pre-release on an MZPico?** Remove the `net_relay` and `net_port` lines from `mzpico.ini`, or the card stays on the test server.

**Setting it up:** a [guide per machine](https://github.com/MZPico/BomberNet/tree/main/docs/setup) covers loading, the network device and the keys.

**Credits.** The ESP-01 driver that the eLeMeNt and the Next share is [Milan Stava](https://github.com/milan-stava)'s. *Bomber Man* (C) 1983 Hudson Soft; BomberNet by [MZPico](https://mzpico.com/).
