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
   size checked; `BOMBER.UF2` for the Picopad's loader; CI (build and test
   workflows). Done, see below.
2. **The network** over the Pico W's Wi-Fi: `tcp.h` over the CYW43 driver
   and lwIP (`tcp_lwip.c`), with `netdev_soft.c` and `ws.c`; the Wi-Fi's
   name and password from `BOMBER/WIFI.TXT` on the SD card (Petit FatFs over
   SPI1, decision (d)); the desktop build plays network matches against the
   relay in CI (test hooks: `ctl.c`; Picopad against Picopad, against the
   browser, a cut link, a forfeit, matches in a row); `BOMBER.UF2` in the
   release (`bombernet-<v>-picopad.zip`, `tools/set_relay.py` and
   `tools/ci/check_release.py` read it). Done on the desktop; the device
   build compiles and links, **never run on a Picopad**. `picopad` is in
   `relay/relay.py`'s platforms (PICOPAD, PPAD in the list room, a
   run-ahead machine); mzpico.com's own relay (mz-catalog) still needs it
   (below, "mz-catalog").
3. **On real hardware before a release** (#153's comment): the LCD's
   start-up and its frame time, the buttons, the PWM sound, the Wi-Fi
   (joining, drops, latency over a long match), the run-ahead's lead, and
   the Picopad's loader. A cheap stand-in: a Pico W with a 320 x 240 ST7789
   SPI LCD and a few buttons on the same pins.

## Decisions

The owner's, 2026-12-25: the recommendations below, each one as
recommended, and the offline deathmatch hidden on one-input machines. The
facts each one was made on stay here.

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

**Decided: the Picopad Wifi and Pro first** (one build: same MCU, same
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

**Decided: the official Pico SDK** (the only one with Wi-Fi), the
UF2 **repackaged for the Picopad's loader** as Pajenicko's template does
(done: `tools/build_picopad.py`, below). A plain Pico SDK UF2 copied by
BOOTSEL works too, but overwrites the loader (the Picopad then needs its
LOADER.UF2 again to run its other games).

### (c) The file and how players install it

- **Picopad**: `BOMBER.UF2` (8.3) in a folder of the SD card, with
  `BOMBER.BMP` and `BOMBER.TXT` for the loader's menu; insert the card,
  reset, pick it. The same file by BOOTSEL for a Picopad whose loader is
  gone.
- **PicoCalc, a bare Pico W**: a plain UF2 (pelrun's loader:
  `pico1-apps/`), or BOOTSEL.
- Both as release assets next to the other machines' files, and on
  mzpico.com's download list.

**Decided: as listed**, the Picopad's file first: `GAME/BOMBER.UF2`,
`.BMP`, `.TXT` (the loader's `GAME` folder, as PicoLibSDK's games), the
same `BOMBER.UF2` by BOOTSEL.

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

**Decided: the SD card file** (`BOMBER/WIFI.TXT`, two lines; FatFs and an
SPI SD driver on SPI1, pins 10-13), read once at the start: step 2. A
missing file or a failed join: NETWORK OFF, as on a machine without a
network device. Built so (step 2): the compiled-in credentials are gone.

- **The file** (`wifi_cfg.c`, unit-tested on the desktop by
  `wifi_cfg_test.c`): the name on the first line (1 to 32 bytes), the
  password on the second (8 to 63; empty or no second line: an open
  network). A UTF-8 BOM is skipped, a CR that ends a line (before its LF, or as the file's last byte) is the line end's;
  the bytes between are taken as they are, spaces at either end included
  (they can belong to a name or a password); a tab or another control byte
  is refused, not guessed at; blank lines after, and any third line, are
  ignored. Nothing prints the password; the buffer it was read into is
  cleared.
- **The card**: Petit FatFs R0.03a (ChaN, `c/platform/picopad/pff/`, a
  one-clause BSD-style licence; from elm-chan.org's `pff3a.zip`, its
  sha256 in `pff/README.md`), FAT12/16/32 (no exFAT: a card over 32 GB
  needs formatting FAT32, as for the Picopad's loader), 8.3 names, read
  only; under it `sd_spi.c`, the card in SPI mode on SPI1 (400 kHz to start,
  then 4 MHz; v1 and v2/SDHC cards). About 5 KB of flash.
- **The join** (`tcp_lwip.c`): at the start (the core's `net_detect`,
  before the title), up to 20 s, its steps on the line above the picture
  (`picopad_status`: the letterbox is the platform's own, so no core change):
  `WI-FI - JOINING`, `JOINED`, or why not (no card, no file, the file's
  fault, `WRONG PASSWORD`, `NETWORK NOT FOUND`, `NOT JOINED`, no CYW43); not
  joined: the NETWORK row NONE. A link lost later is joined again by the
  next host or join (`tcp_open`), up to 20 s.

### (e) The screen

- **320 x 200 letterboxed** in the 320 x 240 LCD, 20 black
  lines above and below: pixel for pixel, as every other bitmap port.
- Stretched to 240 lines: every fifth line twice (uneven) or a 1.2 scale
  (blurred on an 8 x 8 font): no.
- The 40 spare lines for something: a taller status line, the room's code
  and the players' names in a network match. A core change (the status
  line is row 24 of `draw_buf`); later, if wanted.
- **The colours**: the Amiga's 12-bit palette (`amiga_palette`) widened to
  RGB565 exactly (4 bits to 5 and 6 by repeating the top bits).

**Decided: the letterbox**, as built.

### (f) One player a Picopad, the buttons

- **One input.** There is only one set of buttons, so key set A is the only
  input (`plat_input_allowed`), and the menu's PLAYERS row stops at 1; an
  offline deathmatch would have one player. **Decided: hidden** on a
  one-input machine: `PLAT_ONE_INPUT` (the Picopad's `plat_config.h`) makes
  `menu_validate` (`core/bomber.c`) keep MODE at COOP while NETWORK is OFF
  and only one input is usable; with NETWORK on, DEATHMATCH is there as
  everywhere. The menu only: no other port defines the macro, the match
  and the BUILD_ID are unchanged (a replay allows every input, so its
  deathmatch stays).
- **The buttons**: D-pad and A (fire) are key set A; B is BREAK and cancels
  a text entry; X deletes a letter; Y goes back to the loader's menu in
  `BOMBER.UF2` (the Picopad's convention; nothing in the plain build).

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
Received bytes wait in a 4 KB ring until `tcp_recv`, with lwIP's flow
control (a pbuf that does not fit is refused and offered again; the window
opens by what `tcp_recv` hands out; `TCP_WND` 2 x MSS). The Wi-Fi join is
`tcp_present`'s (above); `tcp_open` joins again if the link went down,
resolves the relay's name (DNS), connects (10 s; a refused connection ends
at once). The match's CONNECTION LOST is the core's (10 s without a frame,
`PLAT_CLOCK16` the millisecond clock); BREAK and the lobby's leave close
the connection (`ws.c`, a FIN). lwIP has a `tcp_recv` and a `tcp_close` of its
own, so the file defines `tcp.h`'s functions as `pp_tcp_*` and the device
build compiles `ws.c` and `netdev_soft.c` with `-Dtcp_open=pp_tcp_open` and
so on (`CMakeLists.txt`): no change to the shared code.

**The desktop build's network** (`tcp_desk.c`): the device's steps without
a radio: `BOMBER/WIFI.TXT` read from an SD card image (`--sd card.img`,
`sd_image.c` under the same Petit FatFs), its faults on the same line, a
pretend join (a name starting `NOJOIN` fails, for the tests), then the host
programs' POSIX sockets (`c/platform/host/tcp_posix.c`).

**The desktop build's test hooks** (`ctl.c`, `--ctl`): commands on stdin
(the buttons held, a core variable read or written, a screenshot, quit),
served in every wait (`hw_sleep_ms`, `hw_present`, the network's waits
through `PLAT_TONES_DUE`); the hashed frames' state hash and map on stdout,
as the browser's `?trace=1`. `tools/picopad_ctl.py` drives it,
`tools/crossplay.py`'s `picopad` machine is one (read as in memory, as the
MZ-800 is: the lobby's lines, the players); a cut link is the program
stopped (SIGSTOP), its connection open. The program ends with its stdin, so
a test that fails leaves none running.

## Boot3: BOMBER.UF2

`tools/build_picopad.py --device` builds an RP2040 board twice from the
same objects' sources: `bombernet.uf2`, plain (at 10000000h with the SDK's
boot2), and `bombernet_boot3` for the Picopad's loader:

- **Linked at 10008000h**, 2 MB - 32 KB - 4 KB long, no boot2, and the
  loader's 32 bytes of RAM at 20041000h left alone (SCRATCH_Y from
  20041020h): the SDK's `memmap_default.ld` so changed by the script (an
  SDK whose script differs stops the build).
- **The vectors and the header** (`boot3_header.c`): the SDK's vector table
  has its default handlers right after its 48 words, where the loader wants
  `PPAD`, so the build starts with a table of its own: the stack, a reset
  that jumps to the SDK's reset handler (`__vectors[1]`), a trap for the
  rest (the SDK's runtime installs its RAM vector table at once), then
  `PPAD`, the length and the CRC. The linker script asserts it is first.
- **The length and the CRC** filled in after the link: the length after the
  51-word header, CRC-32/MPEG-2 over it (Pajenicko's `copy_build.py`'s;
  checked against PicoLibSDK's `GAME/ANTS.UF2`).
- **The loader in front**: PicoLibSDK's `!PicoPad10/LOADER.UF2` (pinned:
  `PICOLIBSDK_COMMIT`), its 32 KB with zeros after it, then the game: one
  UF2 of the whole flash from 10000000h (RP2040 family), so the same file
  works from the SD card (the loader skips its first 64 KB, its own blocks)
  and by BOOTSEL.
- **`BOMBER.TXT`** (`c/platform/picopad/BOMBER.TXT`, the loader's markup)
  and **`BOMBER.BMP`** (`--bmp title.ppm`: the desktop build's title, 2 x 2
  averaged to 160 x 120 RGB565, the header byte for byte as PicoLibSDK's
  `LOADER.BMP`).
- **Y** in that build goes back to the loader's menu (the watchdog's
  scratch 4 = "Load", then a watchdog reset, as Pajenicko's
  `reset_to_boot_loader`).

Not yet: the RP2350 loader (64 KB, PicoLibSDK's `picopad20`): the
`pico2_w` build is plain only. Not seen on a device: whether the SDK's
start-up is happy entered from the loader (its clocks and peripherals
already set up; arduino-pico, the SDK underneath, works so).

## The release

`bombernet-<version>-picopad.zip`: `GAME/BOMBER.UF2`, `GAME/BOMBER.TXT`,
`GAME/BOMBER.BMP` (`tools/build_picopad.py --zip`, written so that its bytes
depend on its files alone: `tools/set_relay.py` writes it again the same
way). A pre-release's relay: `tools/set_relay.py` patches the field in the
UF2's flash image (it may cross blocks) and redoes the Boot3 header's CRC;
`tools/ci/check_release.py` reads the zip with Info-ZIP's `unzip` and the
UF2 with a reader of its own (the blocks, the image, the header's length
and CRC-32/MPEG-2, the relay). Marked in the notes, `docs/setup/picopad.md`
and the README as never tested on a Picopad. **The owner's decision
(2026-12-26): it ships in the next pre-release**, with that warning.

## mz-catalog (the production relay and the site), for "picopad"

Not done here (mz-catalog is the owner's; the relay in this repository has
it already):

- `workers/site/net.js`, `PLATFORMS`: `'picopad'` (else `&pf=picopad` is
  counted as the shared C client, `retro`).
- `workers/site/net-modules.js`, `MACHINES`: `'picopad': 'PICOPAD'`;
  `MACHINE_SHORT`: `'picopad': 'PPAD'` (as `relay/relay.py`).
- `workers/site/net-rooms.js`, `RUNAHEAD`: `'picopad'` (a desync report
  then says it runs ahead).
- `site/src/pages/stats.astro` (the machines' names, line 160) and
  `site/src/components/pages/Title.astro` (line 282): `'picopad': 'Picopad'`.
- `titles/bombernet/meta.yaml`: a `machine: picopad` entry with
  `bombernet-<v>-picopad.zip` ("for the SD card"), its guide
  `docs/setup/picopad.md`, needs, network (`BOMBER/WIFI.TXT`), keys, and
  "untried on hardware"; the description's machine count.

## The test bench

```sh
tools/build_picopad.py                 # the desktop build: build/picopad/bombernet-picopad (SDL2)
tools/picopad_test.py [--shots]        # every recording replayed headless; the title and dm4 as PNGs
tools/picopad_test.py --arm            # the same replays by arm-none-eabi-gcc's Cortex-M0+ code in qemu-arm
tools/picopad_test.py --unit           # the Wi-Fi file: its parser, and the desktop build with card images
tools/ci/test_picopad.sh [-j 4]        # all of it, the matches too, each with a relay of its own (CI's list)
tools/crossplay.py 300 picopad picopad # a match (also: picopad web, CUT_AT=150, FORFEIT_AT=150, MATCHES=2 LEAVE=1)
tools/build_picopad.py --device [--board pico2_w] [--no-net | --test rec.bnr] [--bmp title.ppm] [--zip f.zip]
                                       # build/picopad-dev/bombernet.uf2 and GAME/BOMBER.UF2, .TXT, .BMP; the budgets
tools/ci/picopad_toolchain.sh [dir]    # the pinned device toolchain (Arm GNU, Pico SDK, picotool, the loader)
build/picopad/bombernet-picopad        # play on the desktop (a window); --headless, --shot n:file.ppm, --exit n,
                                       # --sd card.img (tools/picopad_ctl.py card()), --relay host:port, --ctl
```

**Toolchain** (no root needed), pinned in `tools/ci/toolchains.env` and
fetched by `tools/ci/picopad_toolchain.sh` (CI caches it): the Arm GNU
toolchain 14.2.rel1 (`ARM_GNU`; Ubuntu's `gcc-arm-none-eabi` 13.2.1 works
too, from the PATH), the Pico SDK 2.2.0 (`PICO_SDK_PATH`, default
`~/src/pico-sdk`; submodules `lib/cyw43-driver`, `lib/lwip`, `lib/btstack`),
its picotool 2.2.0 built without USB (`picotool_DIR`, default
`~/src/picotool-2.2.0/install/picotool`), the loader (`PICOPAD_LOADER`,
default `~/src/picopad-loader/LOADER.UF2`). For the replays on the device's
CPU: `qemu-arm-static` (`qemu-user-static`). The desktop build:
`libsdl2-dev` (`pkg-config sdl2`), Pillow for the PNGs, mtools for the SD
card images.

The helper's default directory is `~/picopad-tc`, not the `~/src` defaults
above; after `tools/ci/picopad_toolchain.sh`, point the build at it (as the
CI jobs do):

```sh
export ARM_GNU=~/picopad-tc/arm-gnu PICO_SDK_PATH=~/picopad-tc/pico-sdk \
       picotool_DIR=~/picopad-tc/picotool/picotool PICOPAD_LOADER=~/picopad-tc/LOADER.UF2
```

**CI.** The build workflow's Picopad job: the desktop build, its title as
the preview, the device builds (`pico_w` with the network and
`BOMBER.UF2`, the release zip; `pico2_w`; one without the network) within
their budgets (the flash after the loader; 64 KB of the RAM kept for the
heap and the stacks), the files as an artifact. The test workflow's
(`tools/ci/test_picopad.sh`, side by side under `par.py`, `PAR_END` from
`JOB_MINUTES`): every recording on the desktop build and in qemu-arm, the
Wi-Fi file, and the desktop build's matches, each with a relay of its own
(two, four, the list, co-op, matches in a row with a leave and a join, a
cut link, a forfeit). The emulators workflow's cross-play job: `picopad
web`, `web picopad`.
`tools/ci/affected.py`: the platform `picopad` (its code, its tools, the
Amiga's tables, `netdev_soft.c`, `ws.c`, `netdev_none.c`,
`c/platform/host/tcp_posix.c`).

**Results, step 2 (2026-12-26).**

- `tools/ci/test_picopad.sh -j 4`: 10 of 10 in 133 s (matches in a row with
  a leave, a cut, a forfeit, four Picopads, the list, co-op, a match; the
  replays; the Wi-Fi file). Every match: the hashes and the maps equal on
  every machine (0 mismatches); the cut and the forfeit: the gone players
  seen on the others in the same frame, the match played out to a result.
- `tools/crossplay.py 300 picopad web`: 18 hashed frames, 0 mismatches.
- `wifi_cfg_test`: 24 of 24; the desktop with card images: no card, no
  file, an empty file, a 7-character password, a failed join: NETWORK
  NONE; a BOM and CRLF, an open network: the network there.
- `tools/set_relay.py` on the zip and the UF2: staging and back to
  production, byte for byte the build's; `check_release.py` takes both
  relays and catches a changed application byte (the CRC).
- The shipped build (`pico_w`, the network, `BOMBER.UF2`): 375 KB of flash
  after the loader, 65.0 KB of static RAM (of 2012 KB and 200 KB budgets).

**Results, step 1 (2026-12-25).**

- Every recording (`tests/recordings`, 7) replays with 0 mismatches on the
  desktop build, also with AddressSanitizer and UBSan, and in qemu-arm as
  Cortex-M0+ code; a recording with one hash changed fails in both.
- The window opens and runs under Xvfb (`SDL_AUDIODRIVER=dummy`); driven
  by xdotool: with NETWORK OFF, RIGHT on MODE keeps COOP; NETWORK HOST
  allows DEATHMATCH, and back to OFF returns MODE to COOP.
- `BOMBER.UF2` read back: the loader's blocks identical to `LOADER.UF2`, the
  stack and reset at 10008000h, `PPAD` at word 48, the CRC right.
- The device builds (the Arm GNU toolchain 14.2.rel1, the Pico SDK 2.2.0,
  CMake's Release: `-O3`; 1 KB = 1024 bytes; Ubuntu's gcc 13.2 makes them
  about 1 KB smaller):

| build | flash | RAM (static) | of |
|---|---|---|---|
| `pico_w`, no network, plain | 61.2 KB | 7.9 KB | 2 MB, 264 KB (RP2040) |
| the same as `BOMBER.UF2` | 61.3 KB after the loader's 32 KB | 7.9 KB | 2012 KB, 264 KB |
| `pico2_w`, no network | 59.8 KB | 8.4 KB | 4 MB, 520 KB (RP2350) |
| `pico_w`, Wi-Fi (CYW43 + lwIP + `netdev_soft` + `ws.c`), `BOMBER.UF2` | 370 KB | 64.4 KB | 2012 KB, 264 KB |

  The Wi-Fi build's flash is mostly the CYW43's firmware (about 225 KB);
  its RAM mostly lwIP's buffers (`lwipopts.h`: an 8 KB heap, 24 pool
  buffers, 8-segment windows: can shrink). Both fit with room to spare; the
  Picopad's loader takes 32 KB of flash in front and 4 KB at the end.
