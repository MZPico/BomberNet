; The Apple II's assembly (plat_apple2.c, docs/port-apple2.md): the screen
; flush, the vertical blank's clock, the speaker, the paddle timers.
;
; Hi-res page 1: line y at $2000 + (y & 7) * $400 + ((y >> 3) & 7) * $80
; + (y >> 6) * 40, so text row r's 8 lines are $400 apart from
; a2_row_lo/hi[r]. A cell is 8 bytes, one a line, from a2_planes: the screen
; bytes of every code (plat_apple2.c makes them when the screen switches),
; plane l (line l) of the even columns at a2_planes + l * 256, of the odd
; ones 2 KB on (the colours' pixel phase alternates from byte to byte: 7
; pixels a byte).
;
; The clock: the IIe's vertical blank flag (RDVBLBAR, $C019: bit 7 low
; during the blank, polled). a2_poll counts a blank when it sees one begin;
; the flush polls between rows, the frame's wait, the tones and the copy
; loops (memcpy, memset) all the time, so that no blank goes by unseen.
; Some polls (the flush's within a row, the mark_* wrappers) call a2_poll
; only when in a blank, so they never clear vbl_in: the full polls (rows,
; function entries, the copies) must still come at least once a field.
        .set fl_d, __rc2
        .set fl_s, __rc4
        .set fl_bits, __rc6
        .set fl_row, __rc8
        .set fl_off, __rc10
        .set hgr_l, 0x20        ; the 8 line pointers of the row being flushed ($20-$2F: the monitor's; the
                                ; ROM runs only in a SmartPort call, which may use $40-$4F: kept)
        .set fl_c, 0x30         ; a2_col's row: a drawn cell's colour forgotten (plat_apple2.c)
        .set vbl_in, 0x32       ; 1: in a blank already counted

; Before the C runtime zeroes .bss (.init.200; after the soft stack, .init.100): the language
; card's RAM on, the tables (bank 1), the network code (bank 2, $E000) copied up from where
; the boot block loaded them (apple2.ld). The init sections run one after the other: their
; own code jumps over its subroutine.
        .section .init.150,"ax",@progbits
        lda #0
        sta vbl_in              ; (the monitor's INVFLG before)
        lda 0xc08b              ; bank 1, read and write: the tables
        lda 0xc08b
        lda #>__lc1_load
        ldx #>(__lc1_size + 255)
        ldy #0xd0
        jsr lc_copy
        lda 0xc083              ; bank 2, read and write: the network code
        lda 0xc083
        lda #>__lc2_load
        ldx #>(__lc2_size + 255)
        ldy #0xd0
        jsr lc_copy
        lda #>__lce_load
        ldx #>(__lce_size + 255)
        ldy #0xe0
        jsr lc_copy
        jmp 3f
; X pages from page A (or from __rc2/3: lc_copy_ptr) to page Y
lc_copy:
        sta __rc3
        lda #0
        sta __rc2
lc_copy_ptr:
        sty __rc5
        lda #0
        sta __rc4
        txa
        beq 2f
        ldy #0
1:      lda (__rc2),y
        sta (__rc4),y
        iny
        bne 1b
        inc __rc3
        inc __rc5
        dex
        bne 1b
2:      rts
3:

        .section .bss.a2_clock,"aw",@nobits
        .global a2_ticks
a2_ticks: .zero 1

; ---- the clock ----
        .section .text.a2_poll,"ax",@progbits
        .global a2_poll         ; (A changed; X, Y kept)
        .global __cyg_profile_func_enter_bare   ; (-finstrument-function-entry-bare: the core's functions poll)
        .global cpu_poll        ; (c/cpu/6502/loops.s, assembled with CPU_POLL: its long loops poll)
__cyg_profile_func_enter_bare:
cpu_poll:
a2_poll:
        lda 0xc019
        bmi 1f
        lda vbl_in
        bne 2f
        inc vbl_in
        inc a2_ticks
2:      rts
1:      lda #0
        sta vbl_in
        rts

; ---- the flush ----
        .section .text.a2_flush,"ax",@progbits
        .global a2_flush_game, a2_flush_title
; a code's byte on line l of a cell in an even (odd 0) or odd column, into A (X: the code). The network
; build (A2_COMPACT: no room for the 4 KB) keeps the lines' bytes once with each code's two column
; masks (plat_apple2.c), 4 cycles more a line.
        .macro  plane l, odd
.ifdef A2_COMPACT
        lda a2_planes + 256 * \l,x
        and a2_masks + 256 * \odd,x
.else
        lda a2_planes + 2048 * \odd + 256 * \l,x
.endif
        .endm
        .macro  cell odd
        lda (fl_d),y
        cmp (fl_s),y
        beq 7f
        sta (fl_s),y
        tax
        lda #0
        sta (fl_c),y
        .irp l, 0,1,2,3,4,5,6,7
        plane \l, \odd
        sta (hgr_l + 2 * \l),y
        .endr
7:      iny
        .endm
        .macro  ptr p, base
        clc
        lda #<\base
        adc fl_off
        sta \p
        lda #>\base
        adc fl_off+1
        sta \p+1
        .endm
; the 8 line pointers of screen row X
lines:  lda a2_row_lo,x
        .irp l, 0,1,2,3,4,5,6,7
        sta hgr_l + 2 * \l
        .endr
        lda a2_row_hi,x
        .irp l, 0,1,2,3,4,5,6,7
        sta hgr_l + 2 * \l + 1
        .if \l < 7
        clc
        adc #4
        .endif
        .endr
        rts

; A game frame: the groups of four cells marked in dirty[] (.map | .scr,
; .scr cleared) of rows 0-22 compared with shadow_vram, the changed ones
; drawn; the status line (row 24) on the screen's row 23, over the wall
; (PLAT_ROWS 24), compared and cleared. draw_buf's rows 0-23 stay.
a2_flush_game:
        lda #0
        sta fl_off
        sta fl_off+1
        ldx #0                  ; 4 * row
1:      jsr a2_poll
        lda dirty,x             ; .map | .scr
        ora dirty+2,x
        sta fl_bits
        lda dirty+1,x
        ora dirty+3,x
        sta fl_bits+1
        ora fl_bits
        bne 9f
        jmp 5f
9:      lda #0
        sta dirty+2,x
        sta dirty+3,x
        stx fl_row
        ptr fl_d, draw_buf
        ptr fl_s, shadow_vram
        ptr fl_c, a2_col
        txa
        lsr
        lsr
        tax
        jsr lines
        ldy #0
2:      lsr fl_bits+1
        ror fl_bits
        bcs 10f
        jmp 3f
10:     lda 0xc019              ; (a row of changes is longer than NTSC's blank: a poll a group, in
        bmi 11f                 ; full in a blank only; the row's poll ends it)
        jsr a2_poll
11:
        cell 0
        cell 1
        cell 0
        cell 1
        jmp 4f
3:      tya                     ; (carry clear)
        adc #4
        tay
4:      lda fl_bits
        ora fl_bits+1
        beq 9f
        jmp 2b
9:      ldx fl_row
5:      clc
        lda fl_off
        adc #40
        sta fl_off
        bcc 6f
        inc fl_off+1
6:      inx
        inx
        inx
        inx
        cpx #92                 ; rows 0-22: row 23, the wall, is under the status line
        beq 9f
        jmp 1b
9:      lda #0                  ; dirty[23].scr cleared too (the wall row is never shown)
        sta dirty+92+2
        sta dirty+92+3
        lda #<(draw_buf + 960)  ; the status line on the screen's row 23, cleared
        sta fl_d
        lda #>(draw_buf + 960)
        sta fl_d+1
        lda #<(shadow_vram + 960)
        sta fl_s
        lda #>(shadow_vram + 960)
        sta fl_s+1
        lda #<(a2_col + 960)
        sta fl_c
        lda #>(a2_col + 960)
        sta fl_c+1
        ldx #23
        jsr status
        jmp a2_poll

; a row of 40 cells from fl_d (cleared to spaces) against fl_s, to screen row X
status: jsr lines
        ldy #0
1:      lda (fl_d),y
        tax
        lda #0x20
        sta (fl_d),y
        txa
        cmp (fl_s),y
        bne 7f
        jmp 8f
7:      sta (fl_s),y
        lda #0
        sta (fl_c),y
        tya
        lsr
        txa
        bcs 2f
        tax
        .irp l, 0,1,2,3,4,5,6,7
        plane \l, 0
        sta (hgr_l + 2 * \l),y
        .endr
        jmp 8f
2:      tax
        .irp l, 0,1,2,3,4,5,6,7
        plane \l, 1
        sta (hgr_l + 2 * \l),y
        .endr
8:      iny
        tya
        and #7
        bne 9f
        lda 0xc019              ; (every 8 cells: a whole row is longer than NTSC's blank)
        bmi 9f
        jsr a2_poll
9:      cpy #40
        beq 6f
        jmp 1b
6:      rts

; A title frame: rows 0-23 of draw_buf, every cell, compared and cleared
; (row 24 is empty: the title moves up a row, core/bomber.c TITLE_UP).
a2_flush_title:
        lda #<draw_buf
        sta fl_d
        lda #>draw_buf
        sta fl_d+1
        lda #<shadow_vram
        sta fl_s
        lda #>shadow_vram
        sta fl_s+1
        lda #<a2_col
        sta fl_c
        lda #>a2_col
        sta fl_c+1
        lda #0
        sta fl_row
1:      jsr a2_poll
        ldx fl_row
        jsr status
        clc
        lda fl_d
        adc #40
        sta fl_d
        bcc 2f
        inc fl_d+1
2:      clc
        lda fl_s
        adc #40
        sta fl_s
        bcc 3f
        inc fl_s+1
3:      clc
        lda fl_c
        adc #40
        sta fl_c
        bcc 4f
        inc fl_c+1
4:      inc fl_row
        lda fl_row
        cmp #24
        bne 1b
        ldx #39                 ; row 24 cleared
        lda #0x20
4:      sta draw_buf + 960,x
        dex
        bpl 4b
        jmp a2_poll

        .section .rodata.a2_rows,"a",@progbits
        .global a2_row_lo, a2_row_hi
a2_row_lo: .irp r, 0,1,2,3,4,5,6,7,8,9,10,11,12,13,14,15,16,17,18,19,20,21,22,23
        .byte (((\r & 7) * 0x80) + ((\r >> 3) * 40)) & 0xff
        .endr
a2_row_hi: .irp r, 0,1,2,3,4,5,6,7,8,9,10,11,12,13,14,15,16,17,18,19,20,21,22,23
        .byte 0x20 + ((((\r & 7) * 0x80) + ((\r >> 3) * 40)) >> 8)
        .endr

; ---- the speaker: a2_beep(half, count): count clicks about 38 + half * 7 cycles apart ----
; (A: half, X: count low, __rc2: count high; the clock polled at every click)
        .section .text.a2_beep,"ax",@progbits
        .global a2_beep
a2_beep:
        sta fl_s                ; half
        lda __rc2               ; (fl_d is __rc2: the high byte first)
        sta fl_d+1
        stx fl_d
        cpx #0                  ; the high byte counted from 1, unless the low one is 0 (its first pass is 256)
        beq 0f
        inc fl_d+1
0:
1:      lda 0xc030              ; click
        jsr a2_poll             ; (about 30 cycles, part of the period)
        ldy fl_s
2:      dey                     ; 8 cycles a count with the branch
        nop
        bne 2b
        dec fl_d
        bne 1b
        dec fl_d+1
        bne 1b
        rts

; ---- the paddle timers: a2_paddles() -> A: paddles low, X: paddles high ----
; $C070 starts the four timers; a paddle's bit 7 ($C064 + n) stays high for
; about 11 us a unit of its position (0-255, at most 2.8 ms). Two samples
; are enough for a joystick: bit n of A set when paddle n ran out by a third
; of the range (0.94 ms: left or up), of X when it still runs at two thirds
; (1.88 ms: right or down). About 1.9 ms; the timers must run out before
; the next start (plat_apple2.c reads them a TV field apart at least).
        .section .text.a2_paddles,"ax",@progbits
        .global a2_paddles
        .macro  sample
        lda #0
        .irp n, 3,2,1,0
        bit 0xc064 + \n        ; N: still running
        bmi 1f
        sec
        bcs 2f
1:      clc
2:      rol
        .endr
        .endm
a2_paddles:
        lda 0xc070              ; start the timers
        ldx #186                ; 940 cycles: 5 a count
1:      dex
        bne 1b
        sample                  ; bits: ran out (1)
        sta fl_d
        ldx #183                ; 1880 cycles from the start
1:      dex
        bne 1b
        sample
        eor #0x0f               ; still running (1)
        tax
        lda fl_d
        rts

; ---- a2_wait(target): polls until a2_ticks is target; A/X: the loops (32 cycles each, measured) ----
        .section .text.a2_wait,"ax",@progbits
        .global a2_wait
a2_wait:
        sta fl_s
        lda #0
        sta fl_d
        sta fl_d+1
1:      inc fl_d                ; 5
        bne 2f                  ; 3
        inc fl_d+1
2:      lda 0xc019              ; 4
        bmi 3f                  ; 2 / 3
        lda vbl_in              ; 4: in a blank
        bne 4f                  ; 3 / 2
        inc vbl_in
        inc a2_ticks
        jmp 4f
3:      lda #0                  ; 2: not in a blank
        sta vbl_in              ; 4
4:      lda a2_ticks            ; 4
        cmp fl_s                ; 3
        bne 1b                  ; 3
        lda fl_d
        ldx fl_d+1
        rts

; ---- a2_auxmove(to_aux): the firmware's AUXMOVE (the IIe's, IIc's, IIgs's $C311) ----
        .section .text.a2_auxmove,"ax",@progbits
        .global a2_auxmove
a2_auxmove:
        lsr                     ; carry: 1 main to auxiliary, 0 back
        jmp 0xc311

; ---- composite_frame (c/cpu/6502/loops.s) with the clock polled around it: the link's --wrap ----
        .section .text.__wrap_composite_frame,"ax",@progbits
        .global __wrap_composite_frame
__wrap_composite_frame:
        jsr a2_poll
        jsr __real_composite_frame
        jmp a2_poll

; mark_tile, mark_blast, mark_rows (c/cpu/6502/loops.s): the clock looked at first (the game's
; functions that call them are inlined into long stretches); in full only in a blank
        .macro  wrap_poll name
        .section .text.__wrap_\name,"ax",@progbits
        .global __wrap_\name
__wrap_\name:
        bit 0xc019
        bmi 1f
        pha
        jsr a2_poll
        pla
1:      jmp __real_\name
        .endm
        wrap_poll mark_tile
        wrap_poll mark_blast
        wrap_poll mark_rows

; ---- memcpy, memcmp, __memset (llvm-mos's are weak): 13-16 cycles a byte, the clock polled every page ----
; (llvm-mos's convention: the pointers in __rc2/3 and __rc4/5, a size_t in A/X; __memset: the value
; in A, the size in X/__rc4; a pointer returned in __rc2/3, an int in A/X)
        .section .text.memcpy,"ax",@progbits
        .global memcpy
memcpy:
        sta __rc8
        stx __rc9
        lda __rc2
        sta __rc6
        lda __rc3
        sta __rc7
        jsr a2_poll
        ldy #0
        ldx __rc9
        beq 3f
1:      lda (__rc4),y
        sta (__rc6),y
        iny
        bne 1b
        inc __rc5
        inc __rc7
        jsr a2_poll
        dex
        bne 1b
3:      ldx __rc8
        beq 5f
4:      lda (__rc4),y
        sta (__rc6),y
        iny
        dex
        bne 4b
5:      rts

        .section .text.memcmp,"ax",@progbits
        .global memcmp
memcmp:
        sta __rc8
        stx __rc9
        jsr a2_poll
        ldy #0
        ldx __rc9
        beq 3f
1:      lda (__rc2),y
        cmp (__rc4),y
        bne 6f
        iny
        bne 1b
        inc __rc3
        inc __rc5
        jsr a2_poll
        dex
        bne 1b
3:      ldx __rc8
        beq 5f
4:      lda (__rc2),y
        cmp (__rc4),y
        bne 6f
        iny
        dex
        bne 4b
5:      lda #0
        tax
        rts
6:      bcc 7f                  ; (the sign of a - b is all that is asked)
        lda #1
        ldx #0
        rts
7:      lda #0xff
        tax
        rts

        .section .text.__memset,"ax",@progbits
        .global __memset
__memset:
        sta __rc6
        stx __rc8
        lda __rc4
        sta __rc9
        jsr a2_poll
        lda __rc6
        ldy #0
        ldx __rc9
        beq 3f
1:      sta (__rc2),y
        iny
        bne 1b
        inc __rc3
        jsr a2_poll
        lda __rc6
        dex
        bne 1b
3:      ldx __rc8
        beq 5f
4:      sta (__rc2),y
        iny
        dex
        bne 4b
5:      rts

; ---- a2_sp_call(command): a SmartPort call (the FujiNet, tcp_fujinet.c) ----
; The dispatch address (a2_sp_entry: $Cn00 + the byte at $CnFF + 3) is patched into the JSR;
; the parameter list is a2_sp_params. The ROM is switched in for the call ($C082: a firmware
; may call the monitor's routines), then the language card's RAM again (bank 2, $C083 twice);
; $40-$4F, which firmware may use, kept. A: the error (0: none), a2_sp_count: the bytes moved.
        .section .text.a2_sp_call,"ax",@progbits
        .global a2_sp_call, a2_sp_entry, a2_sp_count
a2_sp_call:
        sta 3f
        ldx #15
0:      lda 0x40,x
        sta zsave,x
        dex
        bpl 0b
        lda 0xc082              ; the ROM
a2_sp_entry = . + 1
        jsr 0xc000
3:      .byte 0
        .word a2_sp_params
        stx a2_sp_count
        sty a2_sp_count+1
        tay                     ; (the error)
        lda 0xc083              ; the language card's RAM, bank 2, read and write
        lda 0xc083
        ldx #15
0:      lda zsave,x
        sta 0x40,x
        dex
        bpl 0b
        jsr a2_poll
        tya
        rts
        .section .bss.a2_sp,"aw",@nobits
        .global a2_sp_params
zsave:  .zero 16
a2_sp_count: .zero 2
a2_sp_params: .zero 8
