/* The 128K Spectrum's run-ahead snapshot (core/game.c, docs/rollback-plan.md)
 * in RAM bank PLAT_SNAP_BANK (4) at C000h, out of the program: the parts
 * snap_parts lists (address, size), one after the other from C000h there:
 * a stream of about 1.2 KB, the parts end to end.
 *
 * Linked right after tcp_bank6.c, below C000h: while the bank is paged in,
 * bank 0 (the program's code, variables and stack above C000h, map_layer
 * and players among them) is gone. So the stream goes through a buffer
 * below C000h, 64 bytes at a time (the parts copied into it or out of it
 * with bank 0 in, the buffer to or from the bank with the bank in: 4.1 to
 * 4.6 ms a save or a restore in tools/zxemu.py at 22.5 and 20 MHz, the plain
 * copy 1.5 to 1.8 (a 128-byte buffer: 3.7 to 4.4); the emulator keeps the 3.5 MHz contention at turbo, and
 * this code and its buffer are in bank 5),
 * and the copy runs on a stack of its own below C000h:
 * the staging buffer of tcp_bank6.c (5D00h-5DA9h; free outside a tcp_*
 * call): 5D00h-5D3Fh the buffer, the stack from 5DAAh down, 106 bytes.
 * Interrupts stay on (the ROM's IM 1 routine counts FRAMES and scans the
 * keys; it pushes about 20 bytes there and pages nothing; on a Next the
 * divMMC's automap at 0038h may run hooks of the drivers NextZXOS installed,
 * of a depth not known: hence the room). BANKM (5B5Ch) goes with the
 * port, as everywhere in the game, each write with interrupts off, and the
 * paging is put back as it was found.
 *
 * Bank 4: free (bank 6 is the network driver's, 5 and 2 the program's, 7 the
 * shadow screen and the 128 editor's workspace), uncontended on the 128K
 * and +2; contended on the +2A/+3, which never run ahead (no turbo), nor at
 * turbo the Next and the eLeMeNt, the machines that do. */
#include <stdint.h>
#include "game.h"

#define SB_BUF 64                 /* the buffer from 5D00h; above it the stack, from 5DAAh down to 5D40h: 106 bytes */

void snap_bank_save(void) __naked {
  __asm                     ; (no apostrophes in here: the C preprocessor reads them as quotes)
    EXTERN _snap_parts
    PUBLIC _snap_bank_restore
    xor  a                  ; save: 0
    jr   sb_copy
_snap_bank_restore:
    ld   a,1                ; restore: 1
sb_copy:
    ld   (sb_rs),a
    ld   a,(0x5b5c)         ; BANKM: the paging as found
    ld   (sb_bm),a
    and  0xf8
    or   PLAT_SNAP_BANK
    ld   (sb_b4),a          ; the same with the bank in
    ld   (sb_sp),sp
    ld   sp,0x5daa          ; below C000h: the stack of the interrupts while the bank is in
    ld   hl,0xc000
    ld   (sb_bank),hl
    ld   hl,_snap_parts
    ld   (sb_tab),hl
    ld   hl,0
    ld   (sb_left),hl
sb_loop:                    ; SB_BUF bytes of the stream at a time
    ld   a,(sb_rs)
    or   a
    jr   z,sb_save
    ld   a,(sb_b4)          ; restore: the bank to the buffer, then the buffer to the parts
    call sb_out
    ld   hl,(sb_bank)
    ld   de,0x5d00
    ld   bc,SB_BUF
    ldir
    ld   a,(sb_bm)
    call sb_out
    call sb_parts
    jr   sb_step
sb_save:                    ; save: the parts to the buffer, then the buffer to the bank
    call sb_parts
    ld   (sb_n),a
    or   a
    jr   z,sb_done
    ld   a,(sb_b4)
    call sb_out
    ld   a,(sb_n)
    ld   c,a
    ld   b,0
    ld   hl,0x5d00
    ld   de,(sb_bank)
    ldir
    ld   a,(sb_bm)
    call sb_out
    ld   a,(sb_n)
sb_step:                    ; A = the bytes of the stream done, SB_BUF unless at its end
    ld   hl,(sb_bank)
    ld   e,a
    ld   d,0
    add  hl,de
    ld   (sb_bank),hl
    cp   SB_BUF
    jr   z,sb_loop
sb_done:
    ld   sp,(sb_sp)
    ret

; Up to SB_BUF bytes between the parts and the buffer (from 5D00h), bank 0
; in: from the parts on a save, to them on a restore. -> A = the bytes
sb_parts:
    ld   de,0x5d00          ; DE = in the buffer
sp_next:
    ld   a,e
    cp   SB_BUF
    jr   z,sp_end           ; full (before a next part is taken: one taken then would be lost)
    ld   hl,(sb_left)
    ld   a,h
    or   l
    jr   nz,sp_part
    ld   hl,(sb_tab)        ; the part done: the next one
    ld   c,(hl)
    inc  hl
    ld   b,(hl)
    inc  hl
    ld   (sb_ptr),bc
    ld   c,(hl)
    inc  hl
    ld   b,(hl)
    inc  hl
    ld   a,b
    or   c
    jr   z,sp_end           ; the end of the table
    ld   (sb_tab),hl
    ld   h,b
    ld   l,c
sp_part:                    ; HL = the bytes left of the part
    ld   a,SB_BUF
    sub  e                  ; A = the room left in the buffer, 1 or more
    ld   c,a
    ld   b,0
    ld   a,h
    or   a
    jr   nz,sp_k            ; 256 or more left: the room
    ld   a,l
    cp   c
    jr   nc,sp_k            ; the room or more left: the room
    ld   c,l                ; less: all of it
sp_k:                       ; BC = the bytes to move now
    or   a
    sbc  hl,bc
    ld   (sb_left),hl
    ld   hl,(sb_ptr)
    ld   a,(sb_rs)
    or   a
    jr   z,sp_save
    ex   de,hl              ; restore: the buffer to the part
    ldir
    ex   de,hl
    jr   sp_moved
sp_save:
    ldir                    ; save: the part to the buffer
sp_moved:                   ; HL = on in the part, DE = on in the buffer
    ld   (sb_ptr),hl
    jr   sp_next
sp_end:
    ld   a,e                ; the bytes in the buffer
    ret

sb_out:                     ; A = the value for port 7FFDh and BANKM
    di
    ld   (0x5b5c),a
    ld   bc,0x7ffd
    out  (c),a
    ei
    ret

sb_sp:   defw 0
sb_bank: defw 0             ; on in the bank
sb_tab:  defw 0             ; the next entry of snap_parts
sb_ptr:  defw 0             ; on in the part
sb_left: defw 0             ; the bytes left of it
sb_n:    defb 0
sb_rs:   defb 0
sb_bm:   defb 0
sb_b4:   defb 0
  __endasm;
}
