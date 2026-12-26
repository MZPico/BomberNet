/* tcp.h over TCP/IP UNAPI (Konamiman's specification, 1.1): any MSX network
 * interface with a TCP/IP UNAPI implementation, the SM-X Wi-Fi's and the ESP
 * cartridges' ESPUNAPI ROM (DucaSP) among them; docs/port-msx.md, step 2a.
 *
 * - Discovery: EXTBIO (FFCAh, if HOKVLD says it is there) with DE = 2222h
 *   and ARG (F847h) = "TCP/IP": the number of implementations, then the
 *   first one in ROM or page 3. One in ROM (segment FFh, entry below C000h) is called through
 *   CALSLT (001Ch; MSX-DOS keeps it in page 0), one in page 3 directly.
 *   One in mapped RAM (an MSX2's RAM helper) is not supported yet: no
 *   network then.
 * - CALSLT switches page 1 (4000h-7FFFh) to the implementation's slot for
 *   the call, and the game's page 1 is gone meanwhile: so this file is
 *   linked first (c/CMakeLists.txt: PLAT_FIRST), its code and its bounce
 *   buffers in page 0 (checked by tools/check_sizes.py), and what the
 *   implementation reads or writes (the host name, the data sent and
 *   received, the parameters block) is copied through them.
 * - Calls: TCPIP_DNS_Q / DNS_S (a name; a dotted address is taken at once),
 *   TCPIP_TCP_OPEN (active), TCP_STATE (established, bytes waiting, closed),
 *   TCP_SEND (pushed), TCP_RCV, TCP_CLOSE / ABORT, and TCPIP_WAIT in the
 *   waits (some implementations do their work there).
 * The BIOS's interrupt routine runs H.TIMI as always (the ESP ROM keeps its
 * timeout counter there) and the ESP ROM's 30 bytes below HIMEM are its
 * own: the game uses neither. */
#include <stdint.h>
#include <string.h>
#include "tcp.h"

#define JIFFY (*(volatile uint16_t *)0xfc9e)

#define U_DNS_Q 6
#define U_DNS_S 7
#define U_TCP_OPEN 13
#define U_TCP_CLOSE 14
#define U_TCP_ABORT 15
#define U_TCP_STATE 16
#define U_TCP_SEND 17
#define U_TCP_RCV 18
#define U_WAIT 29
#define ST_ESTABLISHED 4
#define BOUNCE 256

/* the registers in and out of a call (u_call); u_slot, u_entry the implementation */
uint8_t u_a, u_slot, u_kind;                   /* u_kind: 0 none, 1 ROM (CALSLT), 2 page 3 (direct) */
uint16_t u_bc, u_de, u_hl, u_entry, u_slotw;   /* u_slotw: the slot in its high byte (CALSLT's IY) */
uint8_t tu_found;                              /* (tools: the implementations EXTBIO reported) */
extern uint8_t tu_buf[BOUNCE], tu_blk[16];     /* the bounce buffers, in page 0 (below) */

/* all of it in this function: the code and the buffers stay together in page 0 */
void tu_low(void) __naked {
  __asm
    PUBLIC _tu_discover, _tu_call, _tu_buf, _tu_blk
; EXTBIO: the first TCP/IP implementation -> u_slot, u_entry, u_kind, tu_found
_tu_discover:
    push ix
    push iy
    xor  a
    ld   (_tu_found),a
    ld   (_u_kind),a
    ld   a,(0xfb20)         ; HOKVLD bit 0: EXTBIO is there (on an MSX1 without an extended BIOS it is not)
    rrca
    jr   nc,td_none
    ld   hl,tu_name
    ld   de,0xf847          ; ARG
    ld   bc,7
    ldir
    xor  a
    ld   b,a
    ld   de,0x2222
    call 0xffca             ; EXTBIO: B = the number of implementations
    ld   a,b
    ld   (_tu_found),a
    or   a
    jr   z,td_none
    ld   c,1                ; the first one in ROM or in page 3
td_next:
    push bc
    ld   a,c
    ld   de,0x2222
    call 0xffca             ; implementation C: A = slot, B = segment, HL = entry
    ld   (_u_slot),a
    ld   (_u_slotw+1),a
    ld   (_u_entry),hl
    ld   a,h
    cp   0xc0
    ld   a,2                ; page 3: called directly
    jr   nc,td_kind
    ld   a,b
    inc  a
    ld   a,0                ; mapped RAM (segment not FFh): not supported
    jr   nz,td_kind
    ld   a,1                ; ROM: CALSLT
td_kind:
    pop  bc
    ld   (_u_kind),a
    or   a
    jr   nz,td_none
    ld   a,(_tu_found)
    cp   c
    jr   z,td_none
    inc  c
    jr   td_next
td_none:
    pop  iy
    pop  ix
    ret
tu_name:
    defm "TCP/IP"
    defb 0

; a call of the implementation: u_a, u_bc, u_de, u_hl in and out
_tu_call:
    push ix
    push iy
    ld   a,(_u_kind)
    cp   2
    jr   z,tc_p3
    ld   iy,(_u_slotw)      ; CALSLT: IY high = the slot, IX = the address
    ld   ix,(_u_entry)
    ld   bc,(_u_bc)
    ld   de,(_u_de)
    ld   hl,(_u_hl)
    ld   a,(_u_a)
    call 0x001c
    jr   tc_out
tc_p3:
    ld   hl,tc_out          ; page 3: a call to the entry
    push hl
    ld   hl,(_u_entry)
    push hl
    ld   bc,(_u_bc)
    ld   de,(_u_de)
    ld   hl,(_u_hl)
    ld   a,(_u_a)
    ret
tc_out:
    ld   (_u_a),a
    ld   (_u_bc),bc
    ld   (_u_de),de
    ld   (_u_hl),hl
    ei                      ; (CALSLT may leave them off)
    pop  iy
    pop  ix
    ret
_tu_buf:
    defs 256                ; BOUNCE
_tu_blk:
    defs 16
  __endasm;
}

void tu_discover(void);
void tu_call(void);

static uint8_t conn = 0xff;                    /* the connection number, FFh none */

static uint8_t call(uint8_t fn, uint16_t bc, uint16_t de, uint16_t hl) {
  u_a = fn; u_bc = bc; u_de = de; u_hl = hl;
  tu_call();
  return u_a;
}

uint8_t tcp_present(void) {
  tu_discover();
  return u_kind != 0;
}

/* the wait between polls: TCPIP_WAIT (the implementation's own work, if it has any) */
static void wait(void) { call(U_WAIT, 0, 0, 0); }

uint8_t tcp_open(const char *host, uint16_t port) TCP_ARGS {
  uint16_t t;
  uint8_t n = (uint8_t)strlen(host);
  tcp_close();
  if (!u_kind) return 0xfd;
  memcpy(tu_buf, host, (uint16_t)n + 1);
  if (call(U_DNS_Q, 0, 0, (uint16_t)tu_buf)) return 0xf1;   /* (B = 0: a name or an address) */
  if ((u_bc >> 8) == 0) {                                    /* a query to a DNS server: its end, 10 s at most */
    t = JIFFY;
    for (;;) {
      if (call(U_DNS_S, 0x0100, 0, 0)) return 0xf1;           /* (B bit 0: the result cleared as read) */
      if ((u_bc >> 8) == 2) break;
      if ((uint16_t)(JIFFY - t) > 600) return 0xf1;
      wait();
    }
  }
  tu_blk[0] = (uint8_t)u_hl; tu_blk[1] = (uint8_t)(u_hl >> 8);   /* L.H.E.D: the address */
  tu_blk[2] = (uint8_t)u_de; tu_blk[3] = (uint8_t)(u_de >> 8);
  tu_blk[4] = (uint8_t)port; tu_blk[5] = (uint8_t)(port >> 8);
  tu_blk[6] = 0xff; tu_blk[7] = 0xff;                            /* a local port of its choice */
  tu_blk[8] = 0; tu_blk[9] = 0;                                  /* the default user timeout */
  tu_blk[10] = 0;                                                /* active, not resident, no TLS */
  tu_blk[11] = 0; tu_blk[12] = 0;
  if (call(U_TCP_OPEN, 0, 0, (uint16_t)tu_blk)) return 0xf3;
  conn = (uint8_t)(u_bc >> 8);
  t = JIFFY;                                                     /* established, 10 s at most */
  for (;;) {
    if (call(U_TCP_STATE, (uint16_t)conn << 8, 0, 0)) { tcp_close(); return 0xf3; }
    if ((u_bc >> 8) == ST_ESTABLISHED) return 0;
    if ((uint16_t)(JIFFY - t) > 600) { tcp_close(); return 0xf3; }
    wait();
  }
}

uint8_t tcp_send(const uint8_t *buf, uint16_t n) TCP_ARGS {
  uint16_t k, t;
  if (conn == 0xff) return 0xfd;
  while (n) {
    k = n > BOUNCE ? BOUNCE : n;
    memcpy(tu_buf, buf, k);
    t = JIFFY;
    while (call(U_TCP_SEND, (uint16_t)conn << 8 | 1, (uint16_t)tu_buf, k)) {   /* (C bit 0: pushed) */
      if (u_a != 13 || (uint16_t)(JIFFY - t) > 100) return 0xf4;            /* ERR_BUFFER: full, again for 2 s */
      wait();
    }
    buf += k; n -= k;
  }
  return 0;
}

int16_t tcp_recv(uint8_t *buf, uint16_t max) TCP_ARGS {
  uint16_t n;
  if (conn == 0xff) return -1;
  if (max > BOUNCE) max = BOUNCE;
  if (call(U_TCP_RCV, (uint16_t)conn << 8, (uint16_t)tu_buf, max)) {
    if (u_a == 11 || u_a == 12) return -1;                      /* ERR_NO_CONN, ERR_CONN_STATE: closed */
    u_bc = 0;                                                   /* else (no data, a timeout of its own): as nothing */
  }
  n = u_bc;
  if (!n) {                                                     /* nothing: still open? */
    if (call(U_TCP_STATE, (uint16_t)conn << 8, 0, 0) || (u_bc >> 8) > ST_ESTABLISHED + 1) return -1;
    return 0;
  }
  memcpy(buf, tu_buf, n);
  return (int16_t)n;
}

void tcp_close(void) {
  if (conn == 0xff) return;
  if (call(U_TCP_CLOSE, (uint16_t)conn << 8, 0, 0))             /* (a close lets what was sent go out first) */
    call(U_TCP_ABORT, (uint16_t)conn << 8, 0, 0);
  conn = 0xff;
}
