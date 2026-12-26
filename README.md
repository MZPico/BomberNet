# BomberNet

**Bomberman for the classic home computers, with network play.**

BomberNet is Hudson Soft's 1983 *Bomber Man* for the Sharp MZ-700, rebuilt
for up to four players: together against the monsters or against each other,
on one keyboard, with joysticks, or over the internet. It runs on the Sharp
MZ-800, the ZX Spectrum, the Amstrad CPC, the MSX, the Atari XL, the Commodore 64,
the Apple II, the Amiga, the Atari ST, the IBM PC, the BBC Master, the Picopad
handheld and in your browser, and all of them can meet in one match.

![Title screen](docs/img/mz-title.png)

**[Play it in your browser](https://mzpico.com/play/bombernet/)**, or
download it for your machine from the
**[releases page](https://github.com/MZPico/BomberNet/releases)**.

## The game

Walk the maze, drop bombs, and blow up the walls and everything else in the
blast, your own player included.

- **Co-op**: one to four players work through the stages together, clearing
  out the monsters.
- **Deathmatch**: no monsters, the players start in the corners. The last one
  standing wins the round, and the first to win three rounds wins the match.

Up to four people play on one machine, sharing the keyboard and the
joysticks, or on several machines over the network, in any mix.

![Co-op, four players](docs/img/mz-coop4.png)
![Deathmatch, four players](docs/img/mz-deathmatch.png)

## Machines

| Machine | For network play you need |
|---|---|
| Browser (phone, tablet or computer) | nothing more |
| Sharp MZ-800 (the MZ-700 plays locally) | an [MZPico](https://mzpico.com/) with a Pico W and Wi-Fi enabled in its configuration; or a Unicard with the NET firmware, on a home network with a relay of your own |
| ZX Spectrum 48K or larger | a Spectranet or Spectranext; on a 128K, an ESP-01 Wi-Fi module |
| ZX Spectrum Next (untried on hardware) | its own Wi-Fi |
| Amstrad CPC | an M4 board |
| MSX (64 KB, MSX-DOS; experimental) | a network interface with TCP/IP UNAPI: the SM-X's Wi-Fi, an ESP8266 Wi-Fi cartridge with DucaSP's UNAPI ROM |
| Atari XL/XE | a FujiNet |
| Commodore 64 | a WiC64, or an Ultimate 64 / Ultimate-II+ |
| Apple IIe (64 KB), IIc, IIgs (experimental; IIc and IIgs never tried) | a FujiNet |
| Amiga (Kickstart 2.04 or later) | a network connection with a TCP/IP stack |
| Atari ST, STE (512 KB, colour) | a Wi-Fi modem on the serial port |
| IBM PC (DOS, CGA, EGA or VGA) | Ethernet with a packet driver, or a Wi-Fi modem |
| BBC Master 128 (experimental) | a Wi-Fi modem on the RS423 port |
| Picopad Wifi or Pro handheld (experimental) | its own Wi-Fi, its name and password in a file on the SD card |

**Experimental** machines are new and have been tested in emulators only (the
Picopad on a desktop computer), not yet on the real machine. If you have one,
please [tell us how it went](https://github.com/MZPico/BomberNet/issues/new?template=test-report.yml).

Every machine plays on its own without any of these. How to load the game
and set up its network device on each machine: the [setup guides](docs/setup/).

## How to play

On the title screen, UP and DOWN choose a line, LEFT and RIGHT change it, and
SPACE starts: the mode, the network (host or join), how many players, and for
each player the keys or a joystick. The usual keys are the cursor keys and
SPACE, or W A S D and E for a second player (Q A O P and SPACE on the
Spectrum). BREAK, ESC or RUN/STOP leaves a match.

## Network play

1. One player chooses **HOST**. The game opens a room with a four-letter
   **room code**.
2. The others choose **JOIN** and type the code in, or pick the room from
   the list of open rooms.
3. In the lobby the host presses SPACE, and the match begins. After it,
   everybody is back in the lobby for the next one.

Looking for someone to play with? Choose **JOIN** and type **PLAY**: that
room is always open, and whoever comes first hosts it; a host that starts
nothing for two minutes hands over to the next player. (**CZSK** is the same
for Czech and Slovak players.) Bring the latest version: older ones cannot
join these two rooms. mzpico.com's BomberNet page shows who is in it.

Any machines can play together, each with one or more players at it. If a
machine drops out during a match, its players leave the game and the
others play on.

**Which one is you?** At the start of every round your own figure blinks
for a moment, and all through the match your entry in the status line is
a bar in your colour.

**Your name.** With the network on, the last line of the title screen is
NAME: choose it and press SPACE, type up to eight letters and digits (digits on
the ZX Spectrum and the MSX: see the [setup guides](docs/setup/README.md)), and press SPACE or ENTER
again. BREAK keeps the name you had. The lobby, the list of open rooms and the BomberNet web
page then show your name next to your machine. The machine forgets it when
it is switched off.

## About

Made by [MZPico](https://mzpico.com/). The 128K Spectrum with an ESP-01 is
Milan Stava's port. *Bomber Man* (C) 1983 Hudson Soft.

For developers: [how it is built, how the network works, how it is
tested](docs/development.md).
