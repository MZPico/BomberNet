; Core loops in 6502 assembly (llvm-mos), for the 6502 machines that ask for
; them in plat_config.h (PLAT_ASM_COMPOSITE, PLAT_ASM_MARK); the C in
; core/video.c is the reference, see docs/portability.md. The screen is 1000 cells, done in four
; quarters of 250 with absolute,x addressing.

; composite_frame: the start of a frame, only the status row drawn: draw_buf's
; playfield is the previous picture, so only the groups of four cells marked
; in dirty[].map (core/game.h; dirty_t: map, scr) are copied from the map,
; their bits moved to .scr; the status row is a merge. A row without marks
; costs about 30 cycles.
; (zero page: the C runtime's caller-saved registers __rc2..)
        .set cf_m, __rc2
        .set cf_d, __rc4
        .set cf_off, __rc6
        .set cf_bits, __rc8
        .set cf_row, __rc10
        .section .text.composite_frame,"ax",@progbits
        .global composite_frame
composite_frame:
        lda #0
        sta cf_off
        sta cf_off+1
        ldx #0                  ; 4 * row
1:      lda dirty,x
        ora dirty+1,x
        bne 9f
        jmp 5f
9:
        lda dirty,x             ; the bits: out of .map, into .scr
        sta cf_bits
        ora dirty+2,x
        sta dirty+2,x
        lda dirty+1,x
        sta cf_bits+1
        ora dirty+3,x
        sta dirty+3,x
        lda #0
        sta dirty,x
        sta dirty+1,x
        stx cf_row
        clc
        lda #<map_layer
        adc cf_off
        sta cf_m
        lda #>map_layer
        adc cf_off+1
        sta cf_m+1
        clc
        lda #<draw_buf
        adc cf_off
        sta cf_d
        lda #>draw_buf
        adc cf_off+1
        sta cf_d+1
        ldy #0
2:      lsr cf_bits+1
        ror cf_bits
        bcc 3f
        lda (cf_m),y
        sta (cf_d),y
        iny
        lda (cf_m),y
        sta (cf_d),y
        iny
        lda (cf_m),y
        sta (cf_d),y
        iny
        lda (cf_m),y
        sta (cf_d),y
        iny
        jmp 4f
3:      tya                     ; (carry clear)
        adc #4
        tay
4:      lda cf_bits
        ora cf_bits+1
        bne 2b
        ldx cf_row
5:      clc
        lda cf_off
        adc #40
        sta cf_off
        bcc 6f
        inc cf_off+1
6:      inx
        inx
        inx
        inx
        cpx #96
        beq 9f
        jmp 1b
9:      ldx #39                 ; row 24: non-space map cells over the status line
7:      lda map_layer+960,x
        cmp #0x20
        beq 8f
        sta draw_buf+960,x
8:      dex
        bpl 7b
        rts

; composite_full: composite_frame of a machine without the marks
; (PLAT_FULL_FRAME, core/game.h): the playfield (960 cells) a copy of the map,
; the status row a merge.
        .section .text.composite_full,"ax",@progbits
        .global composite_full
composite_full:
        ldx #0
1:      lda map_layer,x
        sta draw_buf,x
        lda map_layer+240,x
        sta draw_buf+240,x
        lda map_layer+480,x
        sta draw_buf+480,x
        lda map_layer+720,x
        sta draw_buf+720,x
        inx
        cpx #240
        bne 1b
        ldx #39                 ; row 24: non-space map cells over the status line
2:      lda map_layer+960,x
        cmp #0x20
        beq 3f
        sta draw_buf+960,x
3:      dex
        bpl 2b
        rts

; composite_map: non-space map cells over draw_buf, all 1000
        .section .text.composite_map,"ax",@progbits
        .global composite_map
composite_map:
        ldx #0
1:      lda map_layer,x
        cmp #0x20
        beq 2f
        sta draw_buf,x
2:      lda map_layer+250,x
        cmp #0x20
        beq 3f
        sta draw_buf+250,x
3:      lda map_layer+500,x
        cmp #0x20
        beq 4f
        sta draw_buf+500,x
4:      lda map_layer+750,x
        cmp #0x20
        beq 5f
        sta draw_buf+750,x
5:      inx
        cpx #250
        bne 1b
        rts

; mark_tile and mark_blast (A = x, X = y), mark_rows (A = y, X = rows,
; __rc2/3 = bits): core/video.c has them in C. The bits into .map of the
; dirty_t of each row (core/game.h).
        .section .text.mark_rows,"ax",@progbits
        .global mark_tile
        .global mark_blast
        .global mark_rows
mark_blast:
        sta __rc6               ; x
        stx __rc7               ; y
        sec
        sbc #4
        bcs 1f
        lda #0
1:      lsr
        lsr
        asl
        tax                     ; 2 * ((x - 4) >> 2)
        lda grp_span,x
        sta __rc2
        lda grp_span+1,x
        sta __rc3
        lda __rc7
        ldx #2
        jsr mark_rows           ; rows y, y+1: x-4 .. x+5
        lda __rc6
        jsr tile_bits
        lda __rc7
        sec
        sbc #4
        bcs 2f
        lda #0
2:      sta __rc6               ; the first row
        lda __rc7
        clc
        adc #5
        cmp #24
        bcc 3f
        lda #23
3:      sec
        sbc __rc6
        tax
        inx                     ; the rows
        lda __rc6
        jmp mark_rows
mark_tile:
        stx __rc4               ; y
        jsr tile_bits
        lda __rc4
        ldx #2
mark_rows:
        stx __rc5
        asl
        asl
        tax                     ; 4 * y
1:      lda dirty,x
        ora __rc2
        sta dirty,x
        lda dirty+1,x
        ora __rc3
        sta dirty+1,x
        inx
        inx
        inx
        inx
        dec __rc5
        bne 1b
        rts
tile_bits:                      ; A = x -> __rc2/3 = the groups of x, x+1
        tay
        lsr
        lsr
        asl
        tax
        lda grp_bit,x
        sta __rc2
        lda grp_bit+1,x
        sta __rc3
        iny
        tya
        lsr
        lsr
        asl
        tax
        lda grp_bit,x
        ora __rc2
        sta __rc2
        lda grp_bit+1,x
        ora __rc3
        sta __rc3
        rts

; hash_run (PLAT_ASM_HASH): hh = rotl16(hh) ^ byte + 9E37h for each of the
; hash_n bytes at hash_ptr (core/game.c, hbytes, the C reference), about 48
; cycles a byte: hh in the zero page meanwhile, blocks of 32 bytes. A machine
; that must poll a clock in long loops (the Apple II's vertical blank,
; docs/port-apple2.md) assembles this file with --defsym=CPU_POLL=1 and has
; cpu_poll called after every block (A changed, X and Y kept).
        .section .text.hash_run,"ax",@progbits
        .global hash_run
        .macro  hash_byte
        lda __rc7
        asl                     ; carry: bit 15
        rol __rc6               ; low: << 1 | bit 15; carry: its bit 7
        rol __rc7               ; high: << 1 | that
        lda __rc6
        eor (__rc2),y           ; the byte, into the low half
        clc
        adc #0x37
        sta __rc6
        lda __rc7
        adc #0x9e
        sta __rc7
        iny
        bne 8f
        inc __rc3
8:
        .endm
hash_run:
        lda hash_ptr
        sta __rc2
        lda hash_ptr+1
        sta __rc3
        lda hh
        sta __rc6
        lda hh+1
        sta __rc7
        lda hash_n              ; blocks of 32 (__rc4/5), the rest after them
        and #31
        sta __rc8
        lda hash_n+1
        sta __rc5
        lda hash_n
        lsr __rc5
        ror
        lsr __rc5
        ror
        lsr __rc5
        ror
        lsr __rc5
        ror
        lsr __rc5
        ror
        sta __rc4
        ldy #0
1:      lda __rc4
        ora __rc5
        beq 3f
        ldx #32
2:      hash_byte
        dex
        bne 2b
.ifdef CPU_POLL
        jsr cpu_poll
.endif
        lda __rc4
        bne 9f
        dec __rc5
9:      dec __rc4
        jmp 1b
3:      ldx __rc8
        beq 5f
4:      hash_byte
        dex
        bne 4b
5:      lda __rc6
        sta hh
        lda __rc7
        sta hh+1
        rts
