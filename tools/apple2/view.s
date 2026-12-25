; A boot block that only shows a picture (tools/apple2/looks.py): the hard disk card's
; firmware loads block 0 to $0800 and starts it at $0801. Hi-res page 1, or double
; hi-res when $0300 is not 0; the picture is written into memory from outside.
        .text
        .byte 1
start:  sta 0xc050       ; graphics
        sta 0xc052       ; full screen
        sta 0xc054       ; page 1
        sta 0xc057       ; hi-res
1:      lda 0x300
        bne 2f
        sta 0xc00c       ; 80 columns off
        sta 0xc05f       ; AN3 on: no double hi-res
        jmp 1b
2:      sta 0xc00d       ; 80 columns on
        sta 0xc05e       ; AN3 off: double hi-res
        jmp 1b
