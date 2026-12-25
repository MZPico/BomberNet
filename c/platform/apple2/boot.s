; The boot block of the Apple II disk image (tools/build_apple2.py): block 0
; of a ProDOS-order image. A block device's firmware (a SmartPort or a hard
; disk card, FujiNet's disk, AppleWin's hard disk) loads it to $0800 and
; starts it at $0801 with the slot * 16 in X. It reads the program's blocks
; through the same firmware's ProDOS block driver ($Cn00 + the byte at
; $CnFF) to $4000 on and starts it there. No ProDOS: the game takes the
; machine. The build script patches the block count and the load address.
; (A Disk II floppy's 256-byte boot sector would need a loader of its own.)
        .text
        .byte 1                 ; (the Disk II ROM's sector count)
        jmp start
nblocks: .byte 0                ; $0804: the program's blocks (1 on), from the build
load:   .word 0x4000            ; $0805: where they go, and the entry
start:  stx unit
        txa
        lsr
        lsr
        lsr
        lsr
        ora #0xc0
        sta drv + 2             ; $Cn00 + the byte at $CnFF: the block driver
        sta 1f + 2
1:      lda 0xc0ff
        sta drv + 1
        lda load
        sta buf
        lda load + 1
        sta buf + 1
        lda #1
        sta block
2:      lda #1                  ; command 1: read a block
        sta 0x42
        lda unit
        sta 0x43
        lda buf
        sta 0x44
        lda buf + 1
        sta 0x45
        lda block
        sta 0x46
        lda #0
        sta 0x47
        jsr drv
        bcs fail
        inc buf + 1
        inc buf + 1
        inc block
        dec nblocks
        bne 2b
        jmp (load)
fail:   lda 0xc030              ; a click and stop: the disk could not be read
        jmp fail + 3
drv:    jmp 0xc000
unit:   .byte 0
buf:    .word 0
block:  .byte 0
