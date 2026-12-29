<!-- The text above the file table in the GitHub release of v0.4.0: a draft. The release workflow adds the files and
     the merged pull requests; this is pasted above them by hand before the draft is published. -->

## What's new in 0.4.0

**Rooms that stay open.** A room no longer ends with its match. Everybody comes back to the lobby, which keeps the score, and the host starts the next match. Friends can join or leave between matches, and anyone but the host can sit one out. If a machine drops out, only its players leave the match, and the others play on.

**Always somebody to play with.** The rooms **PLAY** and **CZSK** (for Czech and Slovak players) are always open: choose JOIN and type PLAY or CZSK as the room code. JOIN with the code left blank shows the list of open rooms, also on [mzpico.com](https://mzpico.com/titles/bombernet/), where you can join one from the browser. You can choose your own room code, and hide a room from the list.

**Your figure moves at once.** In a network match your own player now answers the key straight away on every machine. Before, it waited for the network. The other players, the monsters and all bombs, your own too, still come a moment later.

**You can tell who you are.** Give yourself a name on the title screen: the lobby, the room list and the result show it. In a network match your figure blinks at the start of each round, and your entry in the status line is a bar in your colour.

**Four new machines, experimental:** the **MSX** (64 KB, MSX-DOS), the **Apple II** (IIe; the IIc and IIgs have never been tried), the **BBC Master 128** and the **Picopad** handheld, all with network play. They have been tested in emulators only (the Picopad on a desktop computer), so if you have a real one, please [tell us how it went](https://github.com/MZPico/BomberNet/issues/new?template=test-report.yml), whether it worked or not.

**Also new**
- Starting is simpler: only the host presses SPACE, and nobody sets the number of players. HOST asks for a room code first; press SPACE again for a random one.
- BREAK (ESC or RUN/STOP on many machines) in a match takes you back to the room's lobby, not out of the room.
- The host can remove a machine from the lobby.
- The ZX Spectrum Next and the eLeMeNt ZX run at their turbo speeds, and the Next keeps the game's speed at 60 Hz too.
- A game on your own no longer starts from the same map every time.
- On most machines a short tap on a key is no longer missed.
- On the Atari ST and the PC, the Wi-Fi modem hangs up properly before the next call.

**Update every machine.** 0.4.0 does not play with 0.3.1 or older: joining shows BUILD MISMATCH. A relay of your own must be updated too, or the game says RELAY TOO OLD.

**Setting it up:** a [guide per machine](https://github.com/MZPico/BomberNet/tree/main/docs/setup) covers loading, the network device and the keys. The [network play page](https://github.com/MZPico/BomberNet/blob/main/docs/setup/README.md) covers rooms and what each message means.

**Known limits**
- The ZX Spectrum Next has not been tried on real hardware, nor have the turbo speeds on a real eLeMeNt ZX.
- The Atari XL/XE's network has not been tried on a real FujiNet. By our estimate a match runs 5 to 18 % slower there, and the whole room with it.
- The Wi-Fi modem's new hang-up (Atari ST, PC, BBC Master) has been tried with emulated modems only.
- In the browser, stay on the game's tab during a network match: left in the background, it gives up the match after 5 seconds. A lobby waits for you, though a phone may still pause the page and lose the room.

**Credits.** The ESP-01 driver that the eLeMeNt and the Next share is [Milan Stava](https://github.com/milan-stava)'s. *Bomber Man* (C) 1983 Hudson Soft; BomberNet by [MZPico](https://mzpico.com/).
