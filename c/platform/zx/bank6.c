/* The 128K Spectrum's RAM bank 6: a program of its own at C000h with the
 * network driver (tcp.h), called by the game through tcp_bank6.c. It is
 * linked as a normal z88dk program, but its start-up code never runs: the
 * game calls bank6_init once (the variables are zeroed), then the tcp_*
 * functions, whose addresses tools/zx128_entries.py takes from the map.
 * Everything here runs with bank 6 paged in at C000h and the stack at its
 * top, so it must not touch the game's memory above C000h; the game passes
 * data through its staging buffer below C000h. */
#include <stdint.h>
#include <string.h>
#include "tcp.h"

const char bank6_signature[4] = {'B', 'N', 'B', '6'};   /* checked by the game before the first call */

#ifdef BANK6_ESP01
/* Is there an eLeMeNt ZX or an MB03+ (the machines with the ESP-01 UART)?
 * As the Wi-Fi BIOS 2.0 by Busy and Hood tells them: ZXi register FFh, the
 * eLeMeNt's at 783Bh/793Bh reads E1h (its ID text), the MB03+'s at
 * 703Bh/773Bh reads 3xh. Without either the driver would spend 15 s in its
 * recovery of a module that is not there. The ports have A1 = 1: not the
 * 128K's paging port. -> L = 2 an eLeMeNt, 1 an MB03+ (on a 128K, +2...) */
static uint8_t esp01_machine(void) __naked {
  __asm
    ld   bc,0x783b          ; eLeMeNt: register FFh, the ID
    ld   a,0xff
    out  (c),a
    inc  b                  ; 793Bh
    in   a,(c)
    and  0xf0
    cp   0xe0
    ld   hl,2
    ret  z
    ld   bc,0x703b          ; MB03+: register FFh
    ld   a,0xff
    out  (c),a
    ld   b,0x77             ; 773Bh
    in   a,(c)
    and  0xf0
    cp   0x30
    ld   hl,1
    ret  z
    dec  l
    ret
  __endasm;
}

/* The eLeMeNt's CPU to 20 MHz, its fastest without overclocking (ZXi
 * register e_zxi_030 at 783Bh/793Bh: 00 3.5, 01 7, 02 14, 03 20 MHz, 04-07
 * the overclock modes, which a player may have chosen: kept; no other bits
 * are defined). A value with bits 7:3 set is not that register (a firmware
 * without it reads FFh): no write, no turbo. Turbo only as read back after
 * the write, or as the player set it. The game's timing is the 50 Hz
 * interrupt's and the UART's, never the CPU's (the AY plays the tones).
 * -> L = 1 when it runs at 20 MHz or more */
static uint8_t element_turbo(void) __naked {
  __asm
    ld   hl,0
    ld   bc,0x783b
    ld   a,0x30             ; e_zxi_030, the CPU speed
    out  (c),a
    inc  b
    in   a,(c)
    cp   8
    ret  nc                 ; bits 7:3 set: not the speed register
    cp   3
    jr   nc,et_on           ; 20 MHz or an overclock already
    ld   a,3                ; 20 MHz
    out  (c),a
    in   a,(c)              ; as it reads back: changed to 3, or no turbo
    cp   3
    ret  nz
et_on:
    inc  l
    ret
  __endasm;
}

/* The Next's CPU to 28 MHz (nextreg 07h = 3). Read back, bits 1:0 are the
 * speed asked for, bits 5:4 the one running: a Next may refuse turbo (its
 * expansion bus on, for one), so the turbo counts by bits 5:4. The UART's
 * clock is the video timing's, not the CPU's. -> L = 1 when it runs at
 * 14 MHz or more */
static uint8_t next_turbo(void) __naked {
  __asm
    ld   bc,0x243b
    ld   a,0x07
    out  (c),a
    inc  b
    ld   a,3                ; 28 MHz
    out  (c),a
    ld   a,(0x5c78)         ; a TV frame for the change (FRAMES, counted by the ROM)
    ld   e,a
nt_wait:
    ld   a,(0x5c78)
    cp   e
    jr   z,nt_wait
    in   a,(c)
    and  0x30               ; the speed running
    ld   hl,0
    cp   0x20               ; 14 MHz or more
    ret  c
    inc  l
    ret
  __endasm;
}

/* Is this a ZX Spectrum Next (or a Next core on another FPGA board)? Its
 * ESP Wi-Fi module sits behind a UART at the same ports, 133Bh/143Bh, which
 * the eLeMeNt's follows. Told by nextreg 7Fh, a user register: written
 * through 243Bh/253Bh, it reads back on a Next only (a 128K, +2 or +3
 * decodes neither port: A1 = 1, A0 = 1). Its value is kept. A ZX Printer
 * decodes them (A2 = 0) and starts its motor on 5Ah: on a machine that is
 * not a Next, 04h stops it again. -> L = 1 */
static uint8_t next_machine(void) __naked {
  __asm
    ld   bc,0x243b          ; nextreg select: 7Fh, user register 0
    ld   a,0x7f
    out  (c),a
    inc  b                  ; 253Bh: its value
    in   e,(c)
    ld   a,0x5a
    out  (c),a
    in   a,(c)
    cp   0x5a
    jr   nz,nm_no
    ld   a,0xa5
    out  (c),a
    in   a,(c)
    out  (c),e              ; the user value back
    cp   0xa5
    jr   nz,nm_no
    ld   hl,1
    ret
nm_no:
    ld   a,4                ; not a Next: a ZX Printer on these ports, motor off
    out  (c),a
    ld   hl,0
    ret
  __endasm;
}
extern uint8_t esp_next;                        /* tcp_esp01_at.c: the Next's UART and reset, not the ZXi's */
#endif

/* the game's tcp_present, through bank6_entries.h; the machine's name for
 * the relay goes above the game's staging buffer (NET_PLATFORM_AT, 5DAAh:
 * the game reads it there when it opens a room) */
#define PF_AT ((char *)0x5daa)
#define TURBO_AT ((uint8_t *)0x5dbf)             /* bit 0: the CPU runs at 14 MHz or more (ZX128_TURBO_AT in plat_config.h: the game's
                                                    run-ahead, docs/rollback-plan.md); bit 1: a Next (its video rate, plat_zx.c);
                                                    after the name's longest, 21 bytes */
uint8_t bank6_present(void) {
  static uint8_t m;
  *TURBO_AT = 0;
#ifdef BANK6_ESP01
  strcpy(PF_AT, "&pf=element-zx-128k");
  if ((m = esp01_machine()) != 0) {
    esp_next = 0;
    if (m == 2) *TURBO_AT = element_turbo();   /* (an MB03+ on a 128K: 3.5 MHz) */
  } else if (next_machine()) {
    esp_next = 1; strcpy(PF_AT, "&pf=zx-spectrum-next");
    *TURBO_AT = next_turbo() | 2;
  } else return 0;
#else
  PF_AT[0] = 0;                                  /* the Spectranet test build: no name (the machine is unknown) */
#endif
  return tcp_present();
}

void bank6_init(void) __naked {
  __asm
    EXTERN __BSS_head, __BSS_END_tail
    ld   hl,__BSS_head
    ld   de,__BSS_head+1
    ld   bc,__BSS_END_tail-__BSS_head-1
    ld   (hl),0
    ldir
    ld   hl,0
    ret
  __endasm;
}

void bank6_no_console(void) __naked {          /* the library's console output: none */
  __asm
    PUBLIC zx_no_console
zx_no_console:
    ret
  __endasm;
}

int main(void) { return 0; }                   /* the start-up code needs one; never called */
