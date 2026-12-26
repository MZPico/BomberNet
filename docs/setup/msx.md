# BomberNet on the MSX

**Runs on:** any MSX with 64 KB of RAM (MSX1, MSX2, MSX2+, turbo R) and
MSX-DOS 1 or later (MSX-DOS 2, Nextor): a disk drive, an SD or flash
cartridge with a DOS. Not yet tried on a real MSX: tested in openMSX.

**File:** `bombernet-<version>-msx.com`, an MSX-DOS program.

## Loading

- Copy the file to your DOS disk or card as `BOMBER.COM`.
- At the DOS prompt type `BOMBER`. To start it with the machine, put a
  line `BOMBER` in `AUTOEXEC.BAT`.

The game never returns to DOS: reset the machine to leave it. It needs the
DOS's free memory (the TPA, from 0100h) to reach about 1 KB beyond the
program's end (up to about C100h), which an MSX with one or two drives under
MSX-DOS 1 has; with more drives or partitions (MSX-DOS 2,
Nextor) the TPA may be smaller, and the game then says so and returns to DOS.

## Network play

**A network interface with TCP/IP UNAPI**, joined to your Wi-Fi as its own
manual describes:

- the SM-X's (and the OCM machines') built-in Wi-Fi, with DucaSP's UNAPI
  ROM (`ESPUNAPI`);
- an ESP8266 or ESP32 Wi-Fi cartridge with that ROM.

Other interfaces with a TCP/IP UNAPI implementation in ROM should work too,
untried (an implementation that needs a RAM helper, as InterNestor Lite
under MSX-DOS 2 does, is not supported yet).

The game finds the interface by itself; without one, the title screen shows
the NETWORK row dimmed, as NONE, and the game plays locally.

For a relay of your own, rewrite the `.com` file's relay address with
`tools/set_relay.py` from the sources (see the
[setup page](README.md#the-relay)).

## Keys

| | |
|---|---|
| Player 1 | cursor keys, SPACE fires (GRAPH when a second keyboard player is set) |
| Player 2 on the keyboard | W A S D, Q fires |
| Joysticks | two, on the joystick ports: set the title's JOYSTICK row to MSX first |
| Room code, name | letters, BS deletes, RETURN ends; digits in a name with UP and DOWN |
| Leave a match, cancel an entry | ESC |

## In an emulator

openMSX 22.0 or later emulates the SM-X Wi-Fi (`-ext smxwifi`) with real
network connections: put DucaSP's `ESPUNAPI_IO.rom` in openMSX's
`systemroms` folder, boot an MSX with a disk drive and MSX-DOS, and run
`BOMBER` from a disk or a folder (`-diska folder`). Other emulators play
locally.
