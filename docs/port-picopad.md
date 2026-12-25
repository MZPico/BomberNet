# BomberNet on the Picopad: an RP2040 handheld with a colour LCD

The Picopad (Pájeníčko, Czech: [pajenicko.cz/picopad](https://pajenicko.cz/picopad),
[picopad.eu](https://picopad.eu/)) is a Raspberry Pi Pico W on a board with a
320 x 240 IPS LCD, a D-pad and four buttons, a microSD slot, a speaker and a
battery. The game fits it as it is: 40 x 25 cells of 8 x 8 are 320 x 200,
the 16 colours are the MZ's, and a 133 MHz Cortex-M0+ has time for the
run-ahead. Issue #153; nobody on the project has a Picopad yet, so the port
is built and tested on the desktop first (#153's comment).

## Steps

1. **A desktop build and the device build compiling.** `c/platform/picopad`
   written against a small hardware layer (`hw.h`) with an SDL2
   implementation for the desktop; every recording replayed with every
   hash equal; the same code built for the RP2040 with the Pico SDK and its
   size checked. Done, see below.
2. **The network** over the Pico W's Wi-Fi: `tcp.h` over the CYW43 driver
   and lwIP (`tcp_lwip.c`), with `netdev_soft.c` and `ws.c`. Compiles and
   links; not run anywhere yet. Still to do: the Wi-Fi's name and password
   from where the owner decides (below), a network match of the desktop
   build against the relay in CI, `picopad` in the relay's platforms
   (`relay/relay.py`: `PLATFORMS`, the names, `RUNAHEAD`).
3. **On real hardware before a release** (#153's comment): the LCD's
   start-up and its frame time, the buttons, the PWM sound, the Wi-Fi
   (joining, drops, latency over a long match), the run-ahead's lead, and
   the Picopad's loader. A cheap stand-in: a Pico W with a 320 x 240 ST7789
   SPI LCD and a few buttons on the same pins.

## Decisions for the owner

What is known, the options, and a recommendation for each. Nothing below is
hard to change yet; what the code does now is marked *provisional*.

### (a) Which devices

- **Picopad Wifi**: a soldering kit, a Pico W (RP2040, 2 MB flash, 264 KB
  RAM, CYW43439 Wi-Fi), a 2.0" 320 x 240 ST7789 IPS LCD, D-pad + A B X Y,
  microSD, a speaker, a 500 mAh battery. 929 Kč, out of stock in 2026-12.
- **Picopad Pro**: assembled, the same RP2040 + Wi-Fi, a 2.8" 320 x 240 ST7789,
  a better speaker and amplifier, a 3.5 mm jack, a mute switch, a PICOBUS
  connector (a VGA/HDMI card). 1 390 Kč, "orders ship from 4 Jan 2027".
  Whether its pins are those of the 1.0 board is not confirmed (PicoLibSDK
  has no separate configuration for it).
- **No RP2350 Picopad is sold.** PicoLibSDK has `picopad20` targets ("PicoPad
  version 2.0": the same board with a Pico 2), so a Pico 2 W in a Picopad is
  expected; the build compiles for `pico2_w` already (below).
- **ClockworkPi PicoCalc**: a socket for a Pico / Pico W / Pico 2 / Pico 2 W,
  a 4" 320 x 320 SPI LCD (ILI9488-compatible), a 67-key QWERTY keyboard
  behind an STM32 on I2C (address 0x1F, 10 kHz), microSD, two PWM speakers,
  8 MB PSRAM ([clockworkpi/PicoCalc](https://github.com/clockworkpi/PicoCalc)).
  Its common loader ([pelrun/uf2loader](https://github.com/pelrun/uf2loader))
  runs ordinary Pico SDK UF2 files from the SD card. PicoLibSDK does not
  support it.

Recommendation: **the Picopad Wifi and Pro first** (one build: same MCU, same
LCD controller, pins to be confirmed on the Pro), the Pico 2 W variant as a
second build of the same code. The hardware layer (`hw.h`: an 8 x 8 block,
a fill, the buttons, a tone, a clock, a file) is the seam for the PicoCalc
later: a `hw_picocalc.c` with its LCD (320 x 320: the picture letterboxed
by 60 lines) and its keyboard, which would give real text entry
(`plat_key_char`) for codes and names. Not before the Picopad works.

### (b) The SDK

- **The official Pico SDK** ([raspberrypi/pico-sdk](https://github.com/raspberrypi/pico-sdk),
  BSD-3-Clause; 2.2.0 here, 2.3.1 the latest): CMake, the hardware drivers
  (SPI, PWM, GPIO, timers), **Wi-Fi**: the CYW43 driver with lwIP
  (`pico_cyw43_arch_lwip_poll`: lwIP's raw API, polled from the main loop,
  which suits the game's single loop). No Picopad drivers: the LCD (about
  60 lines), the buttons and the tone are in `hw_pico.c`. No SD card or
  FAT driver (FatFs and an SPI SD driver must be added: about 15-20 KB).
  The CYW43 driver's licence: check before a release (it was a
  Raspberry-Pi-only licence; its LICENSE file now reads MIT, per the
  research for this plan).
- **PicoLibSDK** (Miroslav Němeček, [Panda381/PicoLibSDK](https://github.com/Panda381/PicoLibSDK),
  2.09, the Unlicense): the Picopad's own SDK, with drivers for its LCD,
  keys, sound, SD card and FAT, and its **Boot3 loader**, RP2040 and
  RP2350. **No Wi-Fi or Bluetooth** in any version ("not yet implemented"
  in its Readme). Make with batch or shell scripts, everything rebuilt each
  time.
- **The loader.** Boot3 sits in the first 32 KB of flash (64 KB on the
  RP2350). An application is linked at 0x10008000 with a `PPAD` header
  after its vector table (length, CRC32), and its UF2 carries the loader in
  front: the same file can be copied to the Pico by BOOTSEL or put on the
  SD card, where the loader's menu lists it (8.3 names, an optional .BMP
  preview and .TXT description) and flashes it. Pajenicko's Arduino
  template ([Pajenicko/Picopad](https://github.com/Pajenicko/Picopad/tree/main/arduino/template),
  arduino-pico, which is the Pico SDK underneath, Wi-Fi included) does
  exactly this for Pico SDK code: a linker script at 0x10008000, the header,
  and a script that prepends LOADER.UF2 and writes the CRC. Its last 4 KB
  of flash are reserved by the loader (a configuration sector).

Recommendation: **the official Pico SDK** (the only one with Wi-Fi), the
UF2 **repackaged for the Picopad's loader** as Pajenicko's template does
(a linker script, the header, a small `tools/` script). A plain Pico SDK
UF2 copied by BOOTSEL works too, but overwrites the loader (the Picopad
then needs its LOADER.UF2 again to run its other games).

### (c) The file and how players install it

- **Picopad**: `BOMBER.UF2` (8.3) in a folder of the SD card, with
  `BOMBER.BMP` and `BOMBER.TXT` for the loader's menu; insert the card,
  reset, pick it. The same file by BOOTSEL for a Picopad whose loader is
  gone.
- **PicoCalc, a bare Pico W**: a plain UF2 (pelrun's loader:
  `pico1-apps/`), or BOOTSEL.
- Both as release assets next to the other machines' files, and on
  mzpico.com's download list.

Recommendation: as listed, the Picopad's file first.

### (d) The Wi-Fi's name and password

Every other port finds its network device configured; here the game must
join a Wi-Fi itself (CYW43, WPA2).

- **A file on the SD card** (say `BOMBER/WIFI.TXT`: the name on the first
  line, the password on the second). Easy to write on a PC, the card is
  there anyway for the loader; needs FatFs and the SD driver in the build
  (about 15-20 KB of flash, the card's SPI1 pins are known).
- **A settings screen**: the D-pad text entry the core has for names
  (`lobby_enter_code`) is 8 characters of A-Z and 0-9; a password needs up
  to 63 characters of any case and symbols: a new on-screen keyboard, slow
  to use with a D-pad. Stored in flash (a sector of its own; the loader
  keeps the last 4 KB for itself).
- **Compiled in** (*provisional*, `WIFI_SSID`/`WIFI_PASSWORD` at build
  time): for testing only, never for a release file.

Recommendation: **the SD card file**, read once at the start; a settings
screen only if players ask. A missing file or a failed join: the NETWORK
row stays OFF, as on a machine without a network device, and the title's
status says why (to be designed).

### (e) The screen

- *Provisional*: **320 x 200 letterboxed** in the 320 x 240 LCD, 20 black
  lines above and below: pixel for pixel, as every other bitmap port.
- Stretched to 240 lines: every fifth line twice (uneven) or a 1.2 scale
  (blurred on an 8 x 8 font): no.
- The 40 spare lines for something: a taller status line, the room's code
  and the players' names in a network match. A core change (the status
  line is row 24 of `draw_buf`); later, if wanted.
- **The colours**: the Amiga's 12-bit palette (`amiga_palette`) widened to
  RGB565 exactly (4 bits to 5 and 6 by repeating the top bits).

Recommendation: the letterbox.

### Also for the owner

- **One player a Picopad.** There is only one set of buttons, so key set A
  is the only input (`plat_input_allowed`), and the menu's PLAYERS row stops
  at 1; an offline deathmatch therefore has one player (it runs, but is no
  game). Options: leave it (the Picopad is a network machine), hide the
  offline deathmatch on one-input machines (a small core change), or two
  players on one Picopad (the D-pad against X/Y/B: cramped).
- **The buttons** (*provisional*): D-pad and A (fire) are key set A; B is
  BREAK and cancels a text entry; X deletes a letter; Y is left free for the
  loader's convention (back to its menu).

## Design

**The layers.** `plat_picopad.c` holds the platform contract
(`docs/portability.md`) and is the same on every target; below it `hw.h`:

| function | device (`hw_pico.c`) | desktop (`hw_sdl.c`) |
|---|---|---|
| `hw_block8(x, y, px)`: 8 x 8 RGB565 pixels | an LCD window (CASET, RASET, RAMWR) and 128 bytes over SPI | into a 320 x 240 frame buffer |
| `hw_fill` | the same, a rectangle | the same |
| `hw_present` | nothing (the LCD keeps the picture) | the frame buffer to the window (2x); `--shot` writes a PPM |
| `hw_buttons` | GPIO, active low | the keyboard (arrows; Z/SPACE = A, X/ESC = B, C/BACKSPACE = X, V = Y) |
| `hw_ms`, `hw_sleep_ms` | the microsecond timer; the Wi-Fi's poll in every wait | `SDL_GetTicks`, `SDL_Delay` |
| `hw_tone`, `hw_tone_busy` | PWM on GPIO 15, an alarm ends it | a square wave in SDL's audio callback |
| `hw_recording` | a recording compiled in (`--test`), the result on the UART | `--replay file` |
| `hw_file_read` | not yet (the SD card) | a file of the current directory |

A third implementation, `hw_semi.c`, only replays: the same code compiled
by `arm-none-eabi-gcc` for the Cortex-M0+ with newlib's semihosting, run by
`qemu-arm -cpu cortex-m0` (the device's compiler and instruction set, the
structures padded as on the device).

**No frame buffer on the device.** A 320 x 240 RGB565 buffer would take
150 KB of the RP2040's 264 KB; instead each changed cell goes to the LCD as
its own 8 x 8 window, and the LCD keeps the picture. A cell is 128 bytes and
about 15 bytes of commands: a full repaint (the title's first frame) is
about 1.1 Mbit, 48 ms at PicoLibSDK's 24 MHz SPI clock, 18 ms at 62.5 MHz
(the RP2040's limit at 125 MHz; the ST7789's rating); a game frame changes a
few dozen cells. DMA would free the CPU meanwhile; measure on the device
first.

**Pins** (PicoLibSDK's `_devices/picopad/_config.h`, the Picopad 1.0):
LCD on SPI0 (SCK 18, MOSI 19, DC 17, RESET 20, CS 21, backlight 16), SPI
mode 3; buttons UP 4, DOWN 5, LEFT 3, RIGHT 2, A 7, B 6, X 9, Y 8 (active
low); the speaker's PWM on 15; the SD card on SPI1 (MISO 12, CS 13, SCK 10,
MOSI 11). On the Pico W, GPIO 23-25 and 29 belong to the CYW43: the
Picopad's battery sense on 29 cannot be read while the Wi-Fi is on.

**The LCD's start-up** follows PicoLibSDK's `_display/st7789/st7789.c`:
a hard and a soft reset, SLPOUT, RAMCTRL little-endian (a `uint16_t` pixel
goes out as it lies in memory), COLMOD 565, MADCTL 0x60 (landscape), INVON
(the IPS panel), DISPON. Not yet seen on a device.

**Time.** A frame is 60 ms of the microsecond timer; the frame's wait
sleeps in steps of 4 ms and calls `input_hold()` after each, so a short
press between two reads is kept. `PLAT_CLOCK16` is the millisecond clock
(`PLAT_CLOCK16_10S` 10000), `plat_frame_idle` the ms the wait had left
(the run-ahead's lead).

**Sound.** A square wave of 1108400 / ratio Hz (the MZ's 8253) for
len * 0.93 ms, one channel: a new tone cuts the old (`PLAT_TONE_BUSY`).

**The network** (step 2, `tcp_lwip.c`): lwIP's raw API in poll mode, one
connection; `cyw43_arch_poll()` runs in `tcp_recv`, in its own waits and in
every `hw_sleep_ms`, so the link is served during the frame's wait too.
Received bytes wait in a 4 KB ring until `tcp_recv`. The Wi-Fi join starts
in `tcp_present` (the core's `net_detect`, at the start) and runs on while
the title is shown; `tcp_open` waits for it (20 s), resolves the relay's
name (DNS), connects (10 s). lwIP has a `tcp_recv` and a `tcp_close` of its
own, so the file defines `tcp.h`'s functions as `pp_tcp_*` and the device
build compiles `ws.c` and `netdev_soft.c` with `-Dtcp_open=pp_tcp_open` and
so on (`CMakeLists.txt`): no change to the shared code.

## The test bench

```sh
tools/build_picopad.py                 # the desktop build: build/picopad/bombernet-picopad (SDL2)
tools/picopad_test.py [--shots]        # every recording replayed headless; the title and dm4 as PNGs
tools/picopad_test.py --arm            # the same replays by arm-none-eabi-gcc's Cortex-M0+ code in qemu-arm
tools/build_picopad.py --device [--board pico2_w] [--wifi] [--test rec.bnr]
                                       # the device's UF2 (build/picopad-dev/bombernet.uf2) and its size
build/picopad/bombernet-picopad        # play on the desktop (a window); --headless, --shot n:file.ppm, --exit n
```

The desktop build plays the network too (the software network device over
POSIX sockets, `c/platform/host/tcp_posix.c`); it has no test hook yet to
drive the lobby (as the browser's `web_poke` or the PC's `PC_NETTEST`), so a
network match in CI is still to do.

**Toolchain** (no root needed): `arm-none-eabi-gcc` 13.2.1 (Ubuntu's
`gcc-arm-none-eabi`), the Pico SDK 2.2.0 in `~/src/pico-sdk` (`git clone -b
2.2.0`, submodules `lib/cyw43-driver`, `lib/lwip`, `lib/btstack`), and its
picotool 2.2.0 built without USB (`cmake -DPICOTOOL_NO_LIBUSB=1
-DPICOTOOL_FLAT_INSTALL=1`, installed into `~/src/picotool-2.2.0/install`;
`tools/build_picopad.py` finds it there). For the replays on the device's
CPU: `qemu-arm-static` (`qemu-user-static`). The desktop build:
`libsdl2-dev` (`pkg-config sdl2`), Pillow for the PNGs.

**Results (2026-12-25).**

- Every recording (`tests/recordings`, 7) replays with 0 mismatches on the
  desktop build, also with AddressSanitizer and UBSan, and in qemu-arm as
  Cortex-M0+ code; a recording with one hash changed fails in both.
- The window opens and runs under Xvfb (`SDL_AUDIODRIVER=dummy`).
- The device builds (CMake's Release: `-O3`; 1 KB = 1024 bytes):

| build | flash | RAM (static) | of |
|---|---|---|---|
| `pico_w`, no network | 60.3 KB | 8.3 KB | 2 MB, 264 KB (RP2040) |
| `pico2_w`, no network | 59.1 KB | 8.8 KB | 4 MB, 520 KB (RP2350) |
| `pico_w`, Wi-Fi (CYW43 + lwIP + `netdev_soft` + `ws.c`) | 369 KB | 64.7 KB | 2 MB, 264 KB |

  The Wi-Fi build's flash is mostly the CYW43's firmware (about 225 KB);
  its RAM mostly lwIP's buffers (`lwipopts.h`: an 8 KB heap, 24 pool
  buffers, 8-segment windows: can shrink). Both fit with room to spare; the
  Picopad's loader takes 32 KB of flash in front and 4 KB at the end.
