; flush_screen of the 6502 measurement platform in a game, as an Apple II's
; hi-res screen would take it (SIM_HGR, tools/sim6502.py; docs/port-apple2.md):
; the groups of four cells marked in dirty[] are compared with shadow_vram as
; in flush.s, but a changed cell is 8 bytes, one on each of its 8 pixel lines
; (hi-res: line l of text row r at $2000 + l * $400 + (r & 7) * $80 + (r >> 3) * 40),
; from 8 glyph planes (byte l of every code), one set for even columns and one
; for odd (the colour phase of 7-pixel bytes alternates). Rows 0-22 come from
; draw_buf, the status line (row 24) goes to the screen's row 23 (PLAT_ROWS 24,
; the wall under it never shown). The glyph contents do not matter for timing.
        .set fl_d, __rc2
        .set fl_s, __rc4
        .set fl_bits, __rc6
        .set fl_row, __rc8
        .set fl_off, __rc10
        .set hgr_l, __rc12      ; the 8 line pointers of the row being flushed (__rc20-27 saved: callee-saved)
        .section .bss.hgr_screen,"aw",@nobits
        .balign 256
hgr_screen: .zero 8192
        .section .bss.hgr_planes,"aw",@nobits
        .balign 256
hgr_even: .zero 2048            ; plane l of code c at hgr_even + 256 * l + c
hgr_odd:  .zero 2048
        .section .text.flush_cells,"ax",@progbits
        .global flush_cells
        .macro  cell planes
        lda (fl_d),y
        cmp (fl_s),y
        beq 7f
        sta (fl_s),y
        tax
        .irp l, 0,1,2,3,4,5,6,7
        lda \planes + 256 * \l,x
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
; the 8 line pointers of screen row X/4 (X = 4 * row)
lines:  txa
        lsr
        lsr
        tay
        lda row_lo,y
        .irp l, 0,1,2,3,4,5,6,7
        sta hgr_l + 2 * \l
        .endr
        lda row_hi,y            ; (the screen is page-aligned: its low byte 0)
        clc
        adc #>hgr_screen
        .irp l, 0,1,2,3,4,5,6,7
        sta hgr_l + 2 * \l + 1
        .if \l < 7
        clc
        adc #4
        .endif
        .endr
        rts
flush_cells:
        ldx #7
0:      lda __rc20,x
        pha
        dex
        bpl 0b
        lda #0
        sta fl_off
        sta fl_off+1
        ldx #0                  ; 4 * row
1:      lda dirty,x             ; .map | .scr
        ora dirty+2,x
        sta fl_bits
        lda dirty+1,x
        ora dirty+3,x
        sta fl_bits+1
        ora fl_bits
        bne 9f
        jmp 5f
9:
        lda #0
        sta dirty+2,x
        sta dirty+3,x
        stx fl_row
        ptr fl_d, draw_buf
        ptr fl_s, shadow_vram
        jsr lines
        ldy #0
2:      lsr fl_bits+1
        ror fl_bits
        bcs 10f
        jmp 3f
10:     cell hgr_even
        cell hgr_odd
        cell hgr_even
        cell hgr_odd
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
9:      ldx #92                 ; the status line on the screen's row 23, cleared
        jsr lines
        ldy #0
7:      ldx draw_buf+960,y
        lda #0x20
        sta draw_buf+960,y
        txa
        cmp shadow_vram+960,y
        beq 8f
        sta shadow_vram+960,y
        .irp l, 0,1,2,3,4,5,6,7
        lda hgr_even + 256 * \l,x
        sta (hgr_l + 2 * \l),y
        .endr
8:      iny
        cpy #40
        bne 7b
        ldx #0
0:      pla
        sta __rc20,x
        inx
        cpx #8
        bne 0b
        rts
        .section .rodata.hgr_rows,"a",@progbits
row_lo: .irp r, 0,1,2,3,4,5,6,7,8,9,10,11,12,13,14,15,16,17,18,19,20,21,22,23
        .byte (((\r & 7) * 0x80) + ((\r >> 3) * 40)) & 0xff
        .endr
row_hi: .irp r, 0,1,2,3,4,5,6,7,8,9,10,11,12,13,14,15,16,17,18,19,20,21,22,23
        .byte (((\r & 7) * 0x80) + ((\r >> 3) * 40)) >> 8
        .endr
