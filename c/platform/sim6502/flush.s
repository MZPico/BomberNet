; flush_screen of the 6502 measurement platform in a game, as a C64 or an
; Atari would have it (c/platform/c64/c64.s): the groups of four cells
; marked in dirty[] (core/game.h; dirty_t: map, scr; .scr cleared) are
; compared with shadow_vram, a changed cell's code (sim_codes[]) and
; colour (sim_attrs[]) go to the screen; the playfield stays in draw_buf
; (core/platform.h); the status line is compared and cleared.
; (zero page: the C runtime's caller-saved registers __rc2..)
        .set fl_d, __rc2
        .set fl_s, __rc4
        .set fl_v, __rc6
        .set fl_c, __rc8
        .set fl_off, __rc10
        .set fl_bits, __rc12
        .set fl_row, __rc14
        .section .text.flush_cells,"ax",@progbits
        .global flush_cells
        .macro  cell
        lda (fl_d),y
        cmp (fl_s),y
        beq 7f
        sta (fl_s),y
        tax
        lda sim_codes,x
        sta (fl_v),y
        lda sim_attrs,x
        sta (fl_c),y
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
flush_cells:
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
        ptr fl_v, sim_vram
        ptr fl_c, sim_vattr
        ldy #0
2:      lsr fl_bits+1
        ror fl_bits
        bcc 3f
        cell
        cell
        cell
        cell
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
        cpx #96
        beq 9f
        jmp 1b
9:      ldx #39                 ; the status line, cleared
7:      ldy draw_buf+960,x
        lda #0x20
        sta draw_buf+960,x
        tya
        cmp shadow_vram+960,x
        beq 8f
        sta shadow_vram+960,x
        lda sim_codes,y
        sta sim_vram+960,x
        lda sim_attrs,y
        sta sim_vattr+960,x
8:      dex
        bpl 7b
        rts
