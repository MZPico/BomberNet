# BomberNet on the Apple II

**Runs on:** an Apple IIe with 64 KB (the enhanced IIe too), an Apple IIc, an
Apple IIgs; PAL (50 Hz) or NTSC (60 Hz). A colour monitor or TV shows the
players in green, orange, blue and violet; on a monochrome monitor players 3
and 4 are hollow. **Experimental:** the IIe has been tested in an emulator
only; the IIc and the IIgs have not been tried at all, not even in an
emulator, and the game may not start there or may run at the wrong speed.

**File:** `bombernet-<version>-apple2.po`.

## Loading

The `.po` is a disk image (800 KB, ProDOS block order) that boots by itself:
mount it on a FujiNet, or put it on a hard disk card (a CFFA, a MicroDrive,
a BOOTI) or in an emulator's hard disk, and boot from it. It needs no ProDOS
and takes the machine while it runs; to leave it, reset or switch off. A
5.25" Disk II floppy cannot boot it yet.

## Network play

**A FujiNet.** The game talks to the FujiNet's network device over the
SmartPort bus; the FujiNet must be joined to your Wi-Fi, which its CONFIG
program does once; nothing in the game to set. Without a FujiNet the title
screen shows the NETWORK row as NONE.

**Not tried on real hardware yet.** The network has been tested in an
emulator (the FujiNet project's AppleWin with FujiNet-PC, and a stand-in
FujiNet), where a SmartPort call takes no time. On a real FujiNet each frame
spends some milliseconds on the bus, which nobody has measured yet; a busy
4-player match may run a little slower than on the other machines (every
machine in a room keeps the same pace). Reports from a real FujiNet are very
welcome.

For a relay of your own, rewrite the `.po` file's relay address with
`tools/set_relay.py` from the sources (see the [setup page](README.md#the-relay)).

## Keys

| | |
|---|---|
| Player 1 | the arrow keys, Open Apple fires (SPACE fires too; the keyboard reports one key at a time) |
| Joysticks | joystick 1 on the game port, joystick 2 through a splitter (paddles 2 and 3, button 2) |
| Leave a match, cancel a room code | ESC |
| Delete in the room code | DELETE or the left arrow |
