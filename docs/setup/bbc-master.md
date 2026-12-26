# BomberNet on the BBC Master 128

**Runs on:** a BBC Master 128 (MOS 3.20 or 3.50), with sideways RAM bank 4
free (it is on a standard Master) and a colour monitor or TV. The game uses
the Master's shadow screen and its extra RAM: a BBC Model B, a B+ and a
Master Compact do not run it. Not yet tried on a real Master: tested in
emulators (MAME, BeebEm).

**File:** `bombernet-<version>-bbc-master.ssd`, a single-sided DFS disc
image (80 tracks).

## Loading

- Put the disc (a floppy written from the `.ssd`, a Gotek, or an
  emulator's drive 0) in drive 0, hold **SHIFT** and press **BREAK**: the
  disc's `!BOOT` loads the game.
- If your Master starts in ADFS, type `*DISC` and then `*EXEC !BOOT`.

The game fills sideways RAM bank 4 with part of its code; whatever was
loaded there before is gone until you load it again.

## Network play

**A Wi-Fi modem on the RS423 port:** an ESP8266 or ESP32 with a Hayes
command firmware (Zimodem, the stardot "ESP8266 modem", FreeFi-232, WiFi232
and the like), already joined to your Wi-Fi as its manual describes.

- **Speed:** 19,200 bps, 8 data bits, no parity, 1 stop bit (8N1). Set the
  modem to 19,200 bps and save it (on most firmwares `AT&W`); nothing in
  the game to set.
- At the start the game sends `AT`, `ATE0` and `ATNET0` (no echo, no
  telnet translation: a modem that doubles 0xFF bytes would break the
  game's messages), then `ATDT relay:port` to connect.
- **The cable:** the Master's RS423 socket is a 5-pin "domino" DIN: A data
  in, B data out, C RTS out, D CTS in, E ground. The Master sends only
  while its CTS input (D) is held on: wire it to the modem's CTS output,
  or, if the modem has no handshake lines, link C to D at the Master's end
  (the game holds RTS on all the time). Many ready-made BBC Wi-Fi modems plug
  straight in.
- The game does not need hardware flow control: it keeps a buffer of its
  own for what comes in.

Without a modem answering, the title screen shows the NETWORK row dimmed,
as NONE; the game plays locally.

For a relay of your own, rewrite the `.ssd`'s relay address with
`tools/set_relay.py` from the sources (see the
[setup page](README.md#the-relay)).

## Keys

| | |
|---|---|
| Player 1 | cursor keys, SPACE fires (COPY when a second keyboard player is set) |
| Player 2 on the keyboard | W A S D, E fires |
| Joysticks | the analogue port's two sticks, read as up, down, left and right; set the title's JOYSTICK row to ANALOGUE first (not yet tried in play) |
| Room code, name | letters and digits, DELETE deletes, RETURN (or SPACE) ends |
| Leave a match, cancel an entry | ESCAPE |

BREAK resets the machine: SHIFT+BREAK loads the game again.

## In an emulator

- **BeebEm** (Windows) and **b-em** play it locally: choose the Master 128,
  load the `.ssd` in drive 0 and press SHIFT+F12 (BREAK) in BeebEm, or
  start b-em with the disc and SHIFT held. BeebEm can wire its RS423 port to
  a TCP address (its IP232 serial option); a modem emulated on the host, as
  `tools/st_modem.py --listen 127.0.0.1:25232` from the sources, should
  then play through the relay (not yet tried).
- **MAME** plays it locally and over the network: its `bbcm` with an
  emulated null modem on the RS423 port whose other end is a TCP
  connection to `tools/st_modem.py --listen`, which answers the AT
  commands and dials the relay. The sources' `tools/bbc_match.py` sets
  that up (MAME's null modem set to 19,200 bps in its configuration); by
  hand:

  ```
  tools/st_modem.py --listen 127.0.0.1:18900 &
  mame bbcm -flop1 bombernet-<version>-bbc-master.ssd -rs423 null_modem -bitb socket.127.0.0.1:18900
  ```

  and set the null modem's TX and RX speeds to 19200 in MAME's menu
  (Machine Configuration), then hold SHIFT and press BREAK (F12).
