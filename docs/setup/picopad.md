# BomberNet on the Picopad

> **Untried on hardware.** This build has only been tested on a desktop
> stand-in that runs the same code. Nobody has played it on a real Picopad
> yet. Please report what you find, whether it works or not, with the
> [test report](https://github.com/MZPico/BomberNet/issues/new?template=test-report.yml).

**Runs on:** the [Picopad](https://picopad.eu/) **Wifi** (kit) or **Pro**
(assembled) handheld by Pájeníčko. Both have a Raspberry Pi Pico W, a
320 x 240 colour screen, a D-pad and A, B, X, Y buttons, a microSD slot and
a speaker. The game is shown at its own 320 x 200, with a black band above
and below. A Picopad with a plain Pico (no W) plays only on its own.

**File:** `bombernet-<version>-picopad.zip`, which holds a folder `GAME`
with `BOMBER.UF2` (the game), `BOMBER.BMP` (its picture for the menu) and
`BOMBER.TXT` (its description).

## Loading

From the SD card, through the Picopad's own menu (its boot loader):

1. Unzip the file onto the root of the microSD card, so that
   `GAME/BOMBER.UF2` ends up next to the Picopad's other games. The card
   must be FAT32 (or FAT16), with no exFAT.
2. Put the card in, switch on (or press RESET), and pick **BOMBER** in the
   `GAME` folder.

Without the menu, over USB (BOOTSEL): hold BOOTSEL while you plug the
Picopad into a computer, then copy `BOMBER.UF2` onto the drive that
appears. This file contains the Picopad's boot loader as well, so the menu
and your other games on the card keep working afterwards.

Press **Y** to go back to the menu.

## Network play

The game joins your Wi-Fi itself. It needs a network name and a password,
in the file `BOMBER/WIFI.TXT` on the SD card, in a folder `BOMBER` next to
`GAME`:

```
My Home Wi-Fi
my secret password
```

- The first line is the network's name (up to 32 bytes) and the second its
  password (8 to 63 bytes). These are bytes, not characters: in a file saved
  as UTF-8 an accented letter takes two bytes or more. Leave the second line empty, or
  out, for an open network.
- Spaces are kept, at the start and the end of a line too, so check you
  have no stray ones. Windows or Unix line ends both work, and so does a
  file saved as UTF-8.
- The Picopad uses 2.4 GHz Wi-Fi (WPA2 or open) only.

The game reads the file when it starts and joins the network. The line
above the picture says what happens: `WI-FI - JOINING`, then
`WI-FI - JOINED`, or why it could not:

| Message | What to do |
|---|---|
| `NO SD CARD` | Put the card in. |
| `SD CARD NOT FAT16 OR FAT32` | Format it FAT32 (a card over 32 GB comes as exFAT). |
| `SD CARD READ ERROR` | The card failed while the file was read: try again (RESET), or another card. |
| `NO BOMBER WIFI TXT ON THE CARD` | Make the file as above. |
| `NO NETWORK NAME`, `NAME OVER 32`, `PASSWORD UNDER 8`, `PASSWORD OVER 63`, `A TAB OR CONTROL` | Correct the file. |
| `WRONG PASSWORD`, `NETWORK NOT FOUND`, `NOT JOINED` | Check the name and password, and that the network is 2.4 GHz and in range. |
| `NO WI-FI CHIP` | This Picopad has a Pico without Wi-Fi. |

The game never shows the password and writes it nowhere: it stays only in
`WIFI.TXT` on your card, and in the Picopad's memory while the game runs (to
join again if the Wi-Fi drops), until you switch it off. If the join fails, the
NETWORK row reads NONE and you can still play on your own. Press RESET to
try again. If the Wi-Fi drops later, the game joins it again the next time
you host or join a room.

## Keys

| | |
|---|---|
| D-pad | move; in the menus, choose and change; in a room code or a name, pick the letter (UP, DOWN) and the place (LEFT, RIGHT) |
| A | bomb; start; OK |
| B | leave a match, cancel a room code |
| X | delete a letter |
| Y | back to the Picopad's menu |

A Picopad has one player. To play deathmatch against other people, join or
host a network room. On its own a Picopad plays co-op only.
