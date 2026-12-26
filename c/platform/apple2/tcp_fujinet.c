/* tcp.h over FujiNet on the Apple II: its network device (the SmartPort unit
 * named "NETWORK"), through the SmartPort firmware's calls (apple2.s,
 * a2_sp_call). The commands are the Atari's (c/platform/atari/tcp_fujinet.c),
 * as the firmware's NDevice handles them (fujinet-firmware lib/device/NDevice,
 * lib/device/iwm/iwmNetwork.cpp; fujinet-lib bus/apple2): with one byte more
 * in each parameter list, the network unit (N1: 1).
 *   CONTROL 'O' open:  [length 2][mode 12][translation 0]["N:TCP://host:port/", 0]
 *   STATUS  'S':       4 bytes: bytes waiting (16 bits), connected, error
 *   READ   (cmd 8):    that many bytes (at most 512)
 *   WRITE  (cmd 9):    bytes out (at most 512)
 *   CONTROL 'C' close: [length 0]
 * The SmartPort card is found by its signature ($Cn01 $20, $Cn03 $00, $Cn05
 * $03, $Cn07 $00), the unit by its device information block's name. A call
 * blocks the CPU until the FujiNet answers (the vertical blank is polled
 * after it, not during). The code runs from the language card's RAM
 * (apple2.ld: the objects named net_*); the buffer and the call itself are in
 * main RAM, the firmware runs with the ROM switched in. */
#include <stdint.h>
#include <string.h>
#include "tcp.h"

#define SP_STATUS 0
#define SP_CONTROL 4
#define SP_READ 8
#define SP_WRITE 9
#define NW_UNIT 1                          /* N1 */

extern uint8_t a2_sp_params[8];            /* apple2.s */
extern uint16_t a2_sp_count;
extern uint8_t a2_sp_entry[2];             /* the JSR's operand: the dispatch address */
uint8_t a2_sp_call(uint8_t command);       /* A: the error, 0 none */
__attribute__((section(".bss.a2_sp_buf"))) uint8_t a2_sp_buf[512];   /* main RAM ($0800, apple2.ld): the firmware writes it */

uint8_t a2_net_slot, a2_net_unit;          /* where the FujiNet's NETWORK was found (0: none) */
static uint8_t open;

/* a parameter list: count, unit, the buffer, then up to three bytes */
static uint8_t sp(uint8_t cmd, uint8_t count, uint8_t b4, uint8_t b5, uint8_t b6) {
  a2_sp_params[0] = count; a2_sp_params[1] = a2_net_unit;
  a2_sp_params[2] = (uint8_t)(uint16_t)a2_sp_buf; a2_sp_params[3] = (uint8_t)((uint16_t)a2_sp_buf >> 8);
  a2_sp_params[4] = b4; a2_sp_params[5] = b5; a2_sp_params[6] = b6;
  return a2_sp_call(cmd);
}
static uint8_t status_nw(uint8_t code) { return sp(SP_STATUS, 4, code, NW_UNIT, 0); }
static uint8_t control_nw(uint8_t code, uint16_t len) {   /* the list is in a2_sp_buf + 2 */
  a2_sp_buf[0] = (uint8_t)len; a2_sp_buf[1] = (uint8_t)(len >> 8);
  return sp(SP_CONTROL, 4, code, NW_UNIT, 0);
}

/* a SmartPort card (slots 7 to 1) with a unit called NETWORK */
static uint8_t find(void) {
  uint8_t s, u, n;
  for (s = 7; s; s--) {
    const volatile uint8_t *rom = (const volatile uint8_t *)(0xc000u | (uint16_t)s << 8);
    uint16_t entry;
    if (rom[1] != 0x20 || rom[3] != 0x00 || rom[5] != 0x03 || rom[7] != 0x00) continue;
    entry = (uint16_t)(0xc000u | (uint16_t)s << 8) + rom[0xff] + 3;
    a2_sp_entry[0] = (uint8_t)entry; a2_sp_entry[1] = (uint8_t)(entry >> 8);
    a2_net_unit = 0;                                 /* unit 0, status 0: how many units */
    if (sp(SP_STATUS, 3, 0, 0, 0)) continue;
    n = a2_sp_buf[0];
    for (u = 1; u <= n && u; u++) {
      a2_net_unit = u;
      if (sp(SP_STATUS, 3, 3, 0, 0)) continue;       /* its device information block */
      if (a2_sp_buf[4] == 7 && !memcmp(a2_sp_buf + 5, "NETWORK", 7)) { a2_net_slot = s; return 1; }
    }
  }
  a2_net_unit = 0;
  return 0;
}

static uint8_t st[4];                      /* waiting (2), connected, error */
static uint8_t status(void) {
  if (status_nw('S')) return 1;
  memcpy(st, a2_sp_buf, 4);
  return 0;
}

uint8_t tcp_present(void) {
  return find();
}

uint8_t tcp_open(const char *host, uint16_t port) {
  char *p = (char *)a2_sp_buf + 4, d[6];
  uint8_t n = 0;
  if (!a2_net_unit) return 1;
  if (open) tcp_close();
  a2_sp_buf[2] = 12; a2_sp_buf[3] = 0;               /* read and write, no translation */
  memcpy(p, "N:TCP://", 8); p += 8;
  while (*host && p < (char *)a2_sp_buf + 4 + 240) *p++ = *host++;
  *p++ = ':';
  do d[n++] = (char)('0' + port % 10); while (port /= 10);
  while (n) *p++ = d[--n];
  *p++ = '/';
  *p++ = 0;
  if (control_nw('O', (uint16_t)(p - (char *)a2_sp_buf - 2))) return 2;   /* FujiNet connects before it answers */
  open = 1;
  if (status() || !st[2]) { tcp_close(); return 3; }
  return 0;
}

uint8_t tcp_send(const uint8_t *buf, uint16_t n) {
  if (!open) return 1;
  while (n) {
    uint16_t k = n > 510 ? 510 : n;
    memcpy(a2_sp_buf, buf, k);
    if (sp(SP_WRITE, 5, (uint8_t)k, (uint8_t)(k >> 8), NW_UNIT)) return 2;
    buf += k; n -= k;
  }
  return 0;
}

/* As the Atari's: after a read that took all that was waiting, the next call
 * says "nothing" without asking (the WebSocket parser asks again at once). */
static uint8_t drained;
int16_t tcp_recv(uint8_t *buf, uint16_t max) {
  uint16_t n, waiting;
  if (drained) { drained = 0; return 0; }
  if (!open || status()) return -1;
  waiting = n = st[0] | (uint16_t)st[1] << 8;
  if (!n) return st[2] ? 0 : -1;                     /* nothing waiting; closed when no longer connected */
  if (n > max) n = max;
  if (n > 512) n = 512;
  if (sp(SP_READ, 5, (uint8_t)n, (uint8_t)(n >> 8), NW_UNIT)) return -1;
  n = a2_sp_count < n ? a2_sp_count : n;
  memcpy(buf, a2_sp_buf, n);
  drained = n == waiting;
  return (int16_t)n;
}

void tcp_close(void) {
  if (!open) return;
  control_nw('C', 0);
  open = drained = 0;                                /* (the next connection asks at its first receive) */
}
