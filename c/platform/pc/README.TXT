BomberNet for DOS
=================

Bomberman for up to four players, on one PC or over the network with
the other BomberNet machines (Sharp MZ-800, ZX Spectrum, Amstrad CPC,
MSX, Atari XL/XE, Commodore 64, Apple II, Amiga, Atari ST, BBC Master,
Picopad and the browser player).

Needs: an 8088 PC or better, DOS 3 or later, 256 KB of memory, a CGA,
EGA or VGA card. An XT should keep up on a CGA or an EGA (measured in
an emulator: reports from real machines are welcome).

Start it:  BOMBER        (BOMBER /? lists the options)

Keys
----
  Key set A    the cursor keys, SPACE fires (RETURN when another
               player has key set B)
  Key set B    W A S D, E fires
  Joysticks    two on the game port
  ESC          leaves a match
  Alt+X        on the title: back to DOS

Options
-------
  /RELAY=host[:port]   the relay (port 8765 if not given;
                       else api.mzpico.com, the public one)
  /CGA /EGA /VGA       the adapter's look (else the one found)
  /COM1 /COM2          the WiFi modem's port (else both are tried)
  /BAUD=n              the modem's speed (else 19200, then 115200)
  /NOSOUND             no sound
  /NOROLLBACK          no run-ahead in a network match: the game waits
                       when the others' keys are late, as on the slower
                       machines (else your figure still moves at once)
  /SPEAKER             the PC speaker (else an AdLib or Sound
                       Blaster's FM, when one is found)
  /NET=PKT /NET=MODEM  Ethernet or the modem only
  /IP= /MASK= /GW= /DNS=  Ethernet's addresses (else DHCP's)

The network
-----------
Ethernet: any network card with a DOS packet driver, loaded first. For
an NE2000 at 300h, IRQ 3, for example (Crynwr's free drivers,
http://crynwr.com/drivers/):

  NE2000 0x60 3 0x300
  BOMBER

The game finds the driver by itself and takes its address by DHCP
(else /IP= /MASK= /GW= /DNS=).

A WiFi modem (an ESP8266 with Hayes firmware: Zimodem, WiFi232,
RetroWiFi) on COM1 or COM2 at 19200 or 115200 bps, already joined to
your WiFi, with telnet translation off. The game finds it by itself
when no packet driver is loaded.

In DOSBox-X: [ne2000] ne2000=true, backend=slirp and the packet driver
for Ethernet; or [serial] serial1=modem for a modem. On Windows, the
MinGW build of DOSBox-X: the Visual Studio build has no slirp (its log
says "Backend not supported in this build: slirp"), and the game
freezes when it first sends. (backend=pcap needs Npcap installed.)

When nothing answers (no DHCP, no relay), NO CONNECTION shows after a
few seconds.

Set NETWORK in the menu to HOST to open a room: press SPACE, and SPACE
again for a random code (or type four letters of your own first; I and
O are not used). JOIN
enters one: press SPACE and type its code, or press SPACE again for the
list of open rooms. The room PLAY is always open.
The host's SPACE starts the match; nobody else has to do anything.
Afterwards everybody is back in the lobby for the next one. ESC in a
match gives it up, in the lobby it leaves the room.

A relay of your own: relay/relay.py from the sources, then
BOMBER /RELAY=its address.

Sources and more: https://github.com/MZPico/BomberNet
