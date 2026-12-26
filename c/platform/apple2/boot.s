; The boot block of the Apple II disk image (tools/build_apple2.py): block 0
; of a ProDOS-order image. A block device's firmware (a SmartPort or a hard
; disk card, FujiNet's disk, AppleWin's hard disk) loads it to $0800 and
; starts it at $0801 with the slot * 16 in X. It reads the program's blocks
; (from block 1 on) through the same firmware's ProDOS block driver ($Cn00 +
; the byte at $CnFF), in segments, each to its own page: the program to
; $4000, the language card's code and tables to where the program copies
; them from (apple2.ld, apple2.s .init.150), and starts it at $4000. No
; ProDOS: the game takes the machine. The build script writes the segment
; table ($0804: blocks, page; up to 4, a 0 ends it).
; (A Disk II floppy's 256-byte boot sector would need a loader of its own.)
        .text
        .byte 1                 ; (the Disk II ROM's sector count)
        jmp start
segs:   .zero 9                 ; $0804: (blocks, page) x 4, then 0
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
        lda #1
        sta block
        lda #0
        sta seg
3:      ldx seg
        lda segs,x
        beq 9f                  ; the table's end
        sta count
        lda segs+1,x
        sta buf + 1
        lda #0
        sta buf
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
        dec count
        bne 2b
        inc seg
        inc seg
        jmp 3b
9:      jmp 0x4000
fail:   lda 0xc030              ; a click and stop: the disk could not be read
        jmp fail + 3
drv:    jmp 0xc000
unit:   .byte 0
buf:    .word 0
block:  .byte 0
seg:    .byte 0
count:  .byte 0
