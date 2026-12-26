; BBC Master 128: the start-up, the interrupt, a cell's drawing, the sound
; chip's writes (docs/port-bbc.md). The screen is Mode 2 in the shadow RAM:
; the CRTC shows it (ACCCON's D bit), the CPU reaches it only while ACCCON's
; X bit is set, which puts all of the CPU's $3000-$7FFF on it; so the cell
; drawing, and the glyphs it reads, are in low memory (bbc.ld: .text.bbc_low,
; .rodata.bbc_low). The interrupt stays on meanwhile (step 2's RS423 at
; 19200 baud brings a byte every 520 us into the ACIA's one-byte register):
; its code and its data must stay outside $3000-$7FFF too (low memory), and
; no interrupt may be off for more than a few hundred cycles.

        .set ACCCON, 0xfe34
        .set ROMSEL, 0xfe30
        .set ROMSEL_COPY, 0xf4
        .set ACC_GAME, 0x09     ; HAZEL at $C000 (Y), the shadow screen shown (D)
        .set ACC_DRAW, 0x0d     ; ... and the CPU on it (X)
        .set SYSVIA, 0xfe40
        .set USRVIA, 0xfe60
        .set ACIA, 0xfe08       ; the 6850: control/status, data (the RS423 port, tcp_modem.c)
        .set BBC_RX, 0x0900     ; the RS423 receive ring, 1 KB: the MOS's buffers at $0900-$0CFF, free with the MOS
        .set BBC_RX_END, 0x0d00 ; out ($0D00 is the filing system's NMI code: left alone)

; ---- the start: *RUN BOMBER (the MOS still in charge) ----
; Interrupts off until plat_init has its own; HAZEL paged in (the variables
; and the C stack); sideways RAM bank 4 (code) selected; the soft stack; the
; variables zeroed. The init sections run one after the other (no RTS).
        .section .init.010,"ax",@progbits
        sei
        cld
        ldx #0xff
        txs
        lda #ACC_GAME & 0xfe    ; HAZEL (the CRTC still on main RAM's Mode 7 screen)
        sta ACCCON
        lda #4
        sta ROMSEL_COPY
        sta ROMSEL

        .section .init.100,"ax",@progbits
        lda #<__stack
        sta __rc0
        lda #>__stack
        sta __rc1

        .section .init.150,"ax",@progbits
        ldx #0                  ; the zero page's initial values
1:      cpx #<__zp_data_size
        beq 2f
        lda __zp_data_load_start,x
        sta __zp_data_start,x
        inx
        jmp 1b
2:      ldx #0                  ; the zero page's variables zeroed
        lda #0
3:      cpx #<__zp_bss_size
        beq 4f
        sta __zp_bss_start,x
        inx
        jmp 3b
4:

        .section .init.200,"ax",@progbits
        lda #<__bss_start       ; zero .bss: (ptr),y page by page
        sta __rc2
        lda #>__bss_start
        sta __rc3
        lda #<__bss_size
        sta __rc4
        lda #>__bss_size
        sta __rc5
        ldy #0
        tya
        ldx __rc5               ; whole pages
        beq 2f
1:      sta (__rc2),y
        iny
        bne 1b
        inc __rc3
        dex
        bne 1b
2:      ldx __rc4               ; the rest
        beq 4f
3:      sta (__rc2),y
        iny
        dex
        bne 3b
4:

        .section .after_main,"ax",@progbits
        jmp .

; ---- the interrupt (IRQ1V): the MOS's entry ($E59E) saved A in $FC ----
; The system VIA: CA1 the vertical sync (bbc_ticks, and the microsecond
; clock's 16-bit counter folded into 32 bits: bbc_us_acc), T1 every 5 ms
; (the tones' lengths), CB1 the ADC's end of a conversion (the next channel).
        .section .text.bbc_low.irq,"ax",@progbits
        .global bbc_irq
bbc_irq:
        txa
        pha
        tya
        pha
        lda ACIA                ; the 6850 first: a byte every 520 us at 19200 baud, one register
        bpl 9f                  ; (bit 7: its interrupt)
        tax
        and #0x20               ; an overrun: a byte lost before this one (counted)
        beq 1f
        inc bbc_rs_lost+1
1:      txa
        lsr a                   ; RDRF: a byte received (reading the data clears it, an overrun and DCD too)
        bcc 2f
        lda ACIA+1
        ldy #0
        sta (bbc_rs_rxp),y      ; at the head, a free place; the head moves on unless the ring is full
        ldy bbc_rs_rxp
        ldx bbc_rs_rxp+1
        iny
        bne 1f
        inx
        cpx #>BBC_RX_END
        bne 1f
        ldx #>BBC_RX
1:      cpy bbc_rs_rx_tail
        bne 1f
        cpx bbc_rs_rx_tail+1
        bne 1f
        inc bbc_rs_lost         ; the ring full: the byte dropped (counted)
        jmp 3f
1:      sty bbc_rs_rxp
        stx bbc_rs_rxp+1
        jmp 3f
2:      and #0x02               ; (status >> 1) bit 1: DCD lost: data read to clear it (never on the RS423 side,
                                ; whose DCD the serial ULA holds low)
        beq 3f
        lda ACIA+1
3:      lda bbc_rs_cr           ; the transmitter's interrupt on: TDRE, the next byte from the ring
        and #0x20
        beq 9f
        lda ACIA
        and #0x02
        beq 9f
        ldy bbc_rs_tx_tail
        cpy bbc_rs_tx_head
        beq 4f
        lda bbc_rs_tx,y
        sta ACIA+1
        iny
        sty bbc_rs_tx_tail
        cpy bbc_rs_tx_head
        bne 9f
4:      lda bbc_rs_cr           ; the ring empty: the transmitter's interrupt off
        and #0x9f
        sta bbc_rs_cr
        sta ACIA
9:      lda SYSVIA+13           ; IFR
        and SYSVIA+14           ; enabled only
        sta irq_flags
        and #0x02
        beq 10f
        sta SYSVIA+13           ; CA1: a TV frame
        inc bbc_ticks
        bne 1f
        inc bbc_ticks_hi
1:      jsr bbc_us_fold
10:     lda irq_flags
        and #0x40
        beq 20f
        lda SYSVIA+4            ; T1: reading its low byte acknowledges it
        ldx #2                  ; the tones: 5 ms less; at 0, off
11:     lda bbc_tone_q,x
        beq 12f
        dec bbc_tone_q,x
        bne 12f
        lda tone_off,x
        jsr snd_write
12:     dex
        bpl 11b
20:     lda irq_flags
        and #0x10
        beq 30f
        sta SYSVIA+13           ; CB1: the ADC's conversion done
        ldx adc_ch
        lda 0xfe19              ; its high byte (the Master's uPD7002: $FE18, the B's $FEC0)
        sta bbc_adc,x
        inx
        txa
        and #3
        sta adc_ch
        sta 0xfe18              ; the next channel, 8 bits
30:     pla
        tay
        pla
        tax
        lda 0xfc
        rti

; the microsecond clock: the user VIA's T2 counts down at 1 MHz without end
; (one-shot mode, never reloaded); each TV frame adds what it counted since
; the last to bbc_us_acc (32 bits). bbc_us (plat_bbc.c) adds the rest.
        .global bbc_us_fold
bbc_us_fold:
1:      ldx USRVIA+9            ; T2, high, low, high again (the low byte may wrap between)
        lda USRVIA+8
        cpx USRVIA+9
        bne 1b
        sta irq_t2              ; (last - now) into the sum
        stx irq_t2+1
        sec
        lda bbc_us_last
        sbc irq_t2
        tay
        lda bbc_us_last+1
        sbc irq_t2+1
        tax
        clc
        tya
        adc bbc_us_acc
        sta bbc_us_acc
        txa
        adc bbc_us_acc+1
        sta bbc_us_acc+1
        bcc 2f
        inc bbc_us_acc+2
        bne 2f
        inc bbc_us_acc+3
2:      lda irq_t2
        sta bbc_us_last
        lda irq_t2+1
        sta bbc_us_last+1
        rts

; snd_write: A to the SN76489 (through the system VIA's port A and the
; addressable latch's bit 0, as the MOS does); the keyboard's reads set the
; port's direction back. Interrupts off around it (plat_bbc.c's callers, or
; the interrupt itself). X kept, A and Y not.
        .global snd_write
snd_write:
        ldy #0xff
        sty SYSVIA+3            ; DDRA: out
        sta SYSVIA+15           ; ORA without handshake
        lda #0x00               ; latch bit 0 low: the sound chip writes
        sta SYSVIA+0
        nop                     ; (it needs 8 us)
        nop
        nop
        nop
        nop
        nop
        lda #0x08
        sta SYSVIA+0
        rts

        .section .rodata.bbc_low.tone_off,"a",@progbits
tone_off:
        .byte 0x9f, 0xbf, 0xdf  ; voices 0-2 at attenuation 15: silent

; ---- a cell: bbc_draw ----
; bbc_dg: its glyph (tables.c, bbc_glyphs: 16 bytes); bbc_dscr: the cell's
; screen address; bbc_dink: the colour mask; bbc_dinv: 0, or $FF for inverse
; video. About 330 cycles. (plat_bbc.c's recolouring; the flush has its own.)
        .section .text.bbc_low.draw,"ax",@progbits
        .global bbc_draw
bbc_draw:
        lda #ACC_DRAW
        sta ACCCON
        ldy #15
1:      lda (bbc_dg),y
        eor bbc_dinv
        and bbc_dink
        sta (bbc_dscr),y
        dey
        bpl 1b
        lda #ACC_GAME
        sta ACCCON
        rts

; ---- the flush of one row: bbc_flush_row ----
; The cells of the groups of four whose bits are set in bbc_fbits (bit 0:
; cells 0-3): draw_buf's (bbc_fd) compared with shadow_vram's (bbc_fs); a
; changed one goes into shadow_vram, its colour mask into cell_ink (bbc_fi),
; and its glyph ANDed with the mask to the screen (bbc_fv: the row's first
; cell). bbc_fclear bit 7: draw_buf's cells cleared to a space after. The
; tables: bbc_flush_tables (game or title) patches them in. The shadow screen
; is paged in all along: what this reads is in low memory or HAZEL.
; An unchanged cell about 20 cycles, a changed one about 330.
        .section .text.bbc_low.flush,"ax",@progbits
        .global bbc_flush_row
bbc_flush_row:
        lda #ACC_DRAW
        sta ACCCON
        ldy #0
1:      lsr bbc_fbits+1
        ror bbc_fbits
        bcs 2f
        tya                     ; (carry clear) the next group
        adc #4
        tay
        jmp 8f
2:      lda #4
        sta fr_k
3:      lda (bbc_fd),y
        bit bbc_fclear
        bpl 4f
        tax
        lda #0x20
        sta (bbc_fd),y
        txa
4:      cmp (bbc_fs),y
        bne 5f
        jmp 7f
5:      sta (bbc_fs),y
        tax
fr_ink: lda bbc_game_ink,x      ; (patched: bbc_flush_tables)
        sta (bbc_fi),y
        sta fr_m
fr_glo: lda bbc_game_glo,x
        sta fr_g
fr_ghi: lda bbc_game_ghi,x
        clc
        adc #>bbc_glyphs
        sta fr_g+1
        clc                     ; the cell: the row's start + 16 x its column
        lda bbc_fv
        adc col16_lo,y
        sta fr_s
        lda bbc_fv+1
        adc col16_hi,y
        sta fr_s+1
        sty fr_y
        ldy #0
        .rept 16
        lda (fr_g),y
        and fr_m
        sta (fr_s),y
        iny
        .endr
        ldy fr_y
7:      iny
        dec fr_k
        beq 8f
        jmp 3b
8:      lda bbc_fbits
        ora bbc_fbits+1
        beq 9f
        jmp 1b
9:      lda #ACC_GAME
        sta ACCCON
        rts

; bbc_flush_tables(A): the flush's tables, 0 the game's, 1 the title's
        .global bbc_flush_tables
bbc_flush_tables:
        cmp #0
        bne 1f
        .irp t, ink, glo, ghi
        lda #<bbc_game_\t
        sta fr_\t+1
        lda #>bbc_game_\t
        sta fr_\t+2
        .endr
        rts
1:
        .irp t, ink, glo, ghi
        lda #<bbc_title_\t
        sta fr_\t+1
        lda #>bbc_title_\t
        sta fr_\t+2
        .endr
        rts

        .section .rodata.bbc_low.flush,"a",@progbits
col16_lo:
        .irp c, 0,1,2,3,4,5,6,7,8,9,10,11,12,13,14,15,16,17,18,19,20,21,22,23,24,25,26,27,28,29,30,31,32,33,34,35,36,37,38,39
        .byte (\c * 16) & 255
        .endr
col16_hi:
        .irp c, 0,1,2,3,4,5,6,7,8,9,10,11,12,13,14,15,16,17,18,19,20,21,22,23,24,25,26,27,28,29,30,31,32,33,34,35,36,37,38,39
        .byte (\c * 16) >> 8
        .endr

; bbc_clear: the screen black, all 16,000 bytes (plat_init)
        .section .text.bbc_low.clear,"ax",@progbits
        .global bbc_clear
bbc_clear:
        lda #ACC_DRAW
        sta ACCCON
        lda #0x30
        sta dc_g+1
        lda #0
        sta dc_g
        tay
1:      sta (dc_g),y
        iny
        bne 1b
        inc dc_g+1
        ldx dc_g+1
        cpx #0x80
        bne 1b
        lda #ACC_GAME
        sta ACCCON
        rts

; ---- the test's recording (BBC_TEST): records in sideways RAM banks 5 and 6
; (!BOOT *SRLOADs them), 2730 records of 6 bytes in each; bbc_rec_read copies
; the record at bbc_rec_bank / bbc_rec_off ($8000 + offset) to bbc_rec_buf.
; Low memory: bank 4, the code, is out meanwhile.
        .section .text.bbc_low.rec,"ax",@progbits
        .global bbc_rec_read
bbc_rec_read:
        php
        sei
        lda bbc_rec_off
        sta dc_g
        lda bbc_rec_off+1
        clc
        adc #0x80
        sta dc_g+1
        lda bbc_rec_bank
        sta ROMSEL_COPY
        sta ROMSEL
        ldy #5
1:      lda (dc_g),y
        sta bbc_rec_buf,y
        dey
        bpl 1b
        lda #4
        sta ROMSEL_COPY
        sta ROMSEL
        plp
        rts

; ---- variables the interrupt and the drawing use: low memory ----
        .section .data.bbc_low.vars,"aw",@progbits
        .global bbc_ticks, bbc_ticks_hi, bbc_rs_cr, bbc_rs_rx_tail, bbc_rs_tx_head, bbc_rs_tx_tail, bbc_rs_lost
        .global bbc_tone_q, bbc_adc, bbc_us_acc, bbc_us_last, bbc_rec_buf, bbc_rec_bank, bbc_rec_off
bbc_ticks:      .byte 0
bbc_ticks_hi:   .byte 0         ; (the high byte: tcp_modem.c's timeouts)
bbc_rs_cr:      .byte 0x96      ; the ACIA's control register as written: RX interrupt, 8N1, /64 (bit 5: TX interrupt)
bbc_rs_rx_tail: .short BBC_RX   ; the rings: head the next to write (bbc_rs_rxp), tail the next to read
bbc_rs_lost:    .byte 0, 0      ; bytes received and lost: the ring full, the ACIA overrun (the network test reads them)
bbc_rs_tx_head: .byte 0
bbc_rs_tx_tail: .byte 0
bbc_tone_q:     .byte 0, 0, 0   ; the tones' remaining 5 ms (voices 0-2)
bbc_adc:        .byte 0x80, 0x80, 0x80, 0x80   ; the ADC's channels (high bytes): the sticks centred
adc_ch:         .byte 0
irq_flags:      .byte 0
irq_t2:         .short 0
bbc_us_acc:     .long 0
bbc_us_last:    .short 0
bbc_rec_buf:    .byte 0, 0, 0, 0, 0, 0
bbc_rec_bank:   .byte 5
bbc_rec_off:    .short 0

        .section .zp.bss.bbc,"aw",@nobits
        .global bbc_dscr, bbc_dg, bbc_dink, bbc_dinv, bbc_fd, bbc_fs, bbc_fi, bbc_fv, bbc_fbits, bbc_fclear
bbc_dscr:       .zero 2
bbc_dg:         .zero 2
bbc_dink:       .zero 1
bbc_dinv:       .zero 1
dc_g:           .zero 2
bbc_fd:         .zero 2
bbc_fs:         .zero 2
bbc_fi:         .zero 2
bbc_fv:         .zero 2
bbc_fbits:      .zero 2
bbc_fclear:     .zero 1
fr_k:           .zero 1
fr_y:           .zero 1
fr_m:           .zero 1
fr_g:           .zero 2
fr_s:           .zero 2

; the RS423 transmit ring (tcp_modem.c): 256 bytes, a byte index; in HAZEL,
; which the interrupt reaches whatever ACCCON's X bit says (the receive ring:
; BBC_RX)
        .section .bss.bbc_rs,"aw",@nobits
        .global bbc_rs_tx
bbc_rs_tx:      .zero 256

        .section .zp.data.bbc,"aw",@progbits
        .global bbc_rs_rxp
bbc_rs_rxp:     .short BBC_RX   ; the receive ring's head (the interrupt's (zp),y)
