Petit FatFs R0.03a by ChaN (http://elm-chan.org/fsw/ff/00index_p.html), unchanged but for
`pffconf.h` (FAT12, FAT16 and FAT32 on) and one line in `pff.c`'s `pf_mount` (marked "BomberNet"):
a boot sector whose sectors per cluster are 0 or not a power of 2 is no file system (FR_NO_FILESYSTEM),
not a division by zero. From http://elm-chan.org/fsw/ff/arc/pff3a.zip,
sha256 34d63bb9694f9d5c9cd21d0e8117c4222be102176aecb9f6933dfee6d6be6893; its licence:
LICENSE.txt (BSD-style, one clause: keep the notice). The Picopad reads its Wi-Fi file with it
(docs/port-picopad.md); the disk below it: c/platform/picopad/sd_spi.c (the device's SD card on
SPI1) or sd_image.c (the desktop: a card image).
