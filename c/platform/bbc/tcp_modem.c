/* tcp.h over a Wi-Fi modem on the BBC Master's RS423 port (docs/port-bbc.md):
 * an ESP8266 or ESP32 with Hayes firmware (Zimodem, stardot's esp8266_modem,
 * FreeFi-232 and the like) that dials a TCP connection, ATDT host:port, and
 * is then a plain byte stream both ways until "+++" and ATH; the commands of
 * the Atari ST's and the PC's (c/platform/atarist/tcp_modem.c,
 * c/platform/pc/tcp_modem.c). The port runs at 19200 bps, 8N1; the modem is
 * to be set to the same speed, and telnet translation off (ATNET0 is sent: a
 * telnet modem doubles every 0xff byte, which the binary messages are full
 * of). RTS/CTS: the 6850 sends only while CTS is low (a cable without it
 * links CTS to RTS at the Master's end, docs/setup/bbc-master.md); RTS is held low (ready) all along.
 *
 * The MOS is out (plat_bbc.c): the 6850 ACIA ($FE08) is driven by our own
 * interrupt both ways (bbc.s): what comes in goes to a ring of 1 KB (the
 * MOS's buffers at $0900-$0CFF, free with the MOS out: about half a second
 * of the line, as long as the game's longest stretches without a read, a
 * screen drawn anew or a stage's map), what goes out from a ring of 256, so
 * the game neither loses bytes nor waits for the line. The serial ULA ($FE10) selects the RS423 side and
 * 19200 baud both ways. Times: the vertical sync's 50 Hz ticks
 * (bbc_ticks, bbc_ticks_hi). Where nothing answers AT there is no waiting,
 * and the game plays locally. */
#include <stdint.h>
#include <string.h>
#include "tcp.h"

#define REG(a) (*(volatile uint8_t *)(a))
#define ACIA_CR REG(0xfe08)
#define SERPROC REG(0xfe10)
#define CR_RX 0x96                /* RX interrupt, RTS low, TX interrupt off, 8N1, /64 */
#define CR_TX 0x20                /* the TX interrupt on (bits 6-5 01: RTS low) */
#define SEI() __asm__ volatile ("sei")
#define CLI() __asm__ volatile ("cli")

extern volatile uint8_t bbc_ticks, bbc_ticks_hi;
extern volatile uint8_t bbc_rs_cr, bbc_rs_tx_head, bbc_rs_tx_tail, bbc_rs_tx[256];
extern volatile uint8_t *volatile bbc_rs_rxp;       /* the receive ring's head (the interrupt's) */
extern volatile uint8_t *volatile bbc_rs_rx_tail;   /* its tail: the next to read */
extern volatile uint8_t bbc_rs_lost[2];             /* bytes lost: the ring full, the ACIA overrun */
#define RX ((volatile uint8_t *)0x0900)
#define RX_END ((volatile uint8_t *)0x0d00)
uint16_t bbc_modem_tx, bbc_modem_rx;      /* bytes each way, for the network test (tools/bbc_match.py) */

static uint8_t online, have_modem, heard;  /* online: the call carries the game's bytes; heard: any byte came in */
static uint8_t in_call;                   /* the modem may be in a call, in data mode: hung up (ATH) before a dial. A link
                                             lost (the line full for 2 s) clears online, not this; NO CARRIER, both */
static uint8_t nc_at;                     /* online: how much of "\r\nNO CARRIER" the last bytes matched (it ends the call) */

#ifdef BBC_NETTIME
__attribute__((used, section(".data.bbc_low.hold"))) volatile uint8_t bbc_cts_hold;   /* the network test (tools/bbc_match.py STALL=1): as CTS held off, nothing goes */
#define TX_HELD() (bbc_cts_hold)          /* out (the ring stays full, never drains) */
#else
#define TX_HELD() 0
#endif

static uint16_t ticks(void) {             /* 50 Hz */
  uint8_t lo, hi;
  do { hi = bbc_ticks_hi; lo = bbc_ticks; } while (hi != bbc_ticks_hi);
  return (uint16_t)(lo | hi << 8);
}

static volatile uint8_t *rx_head(void) {  /* the interrupt's head, read whole */
  volatile uint8_t *h;
  SEI(); h = bbc_rs_rxp; CLI();
  return h;
}
static void rx_set_tail(volatile uint8_t *t) {   /* (whole: the interrupt compares it with its head) */
  if (t == RX_END) t = RX;
  SEI(); bbc_rs_rx_tail = t; CLI();
}

static int16_t rx_byte(void) {            /* a byte waiting, or -1 */
  volatile uint8_t *t = bbc_rs_rx_tail;
  uint8_t b;
  if (t == rx_head()) return -1;
  b = *t;
  rx_set_tail(t + 1);
  heard = 1;
  return b;
}

static int16_t rx_peek(void) { return bbc_rs_rx_tail == rx_head() ? -1 : *bbc_rs_rx_tail; }

/* into the ring, the transmitter's interrupt on; 0, or 1 when the ring stayed full for 2 s (CTS held off:
 * a modem's flow control with its link gone, a cable without CTS) */
static uint8_t tx(const uint8_t *s, uint16_t n) {
  uint16_t t = ticks();
  while (n) {
    uint8_t h = bbc_rs_tx_head;
    if ((uint8_t)(h + 1) == bbc_rs_tx_tail || TX_HELD()) {   /* the ring full: the interrupt is emptying it */
      if ((uint16_t)(ticks() - t) >= 100) return 1;
      continue;
    }
    t = ticks();
    bbc_rs_tx[h] = *s++;
    bbc_rs_tx_head = (uint8_t)(h + 1);
    n--;
    if (!(bbc_rs_cr & CR_TX)) {
      SEI();
      bbc_rs_cr = CR_RX | CR_TX;
      ACIA_CR = CR_RX | CR_TX;            /* it interrupts at once, empty */
      CLI();
    }
  }
  return 0;
}
static void tx_str(const char *s) { tx((const uint8_t *)s, (uint16_t)strlen(s)); }

static void quiet(uint8_t t50) {          /* nothing sent for a while (the "+++" guard time), what comes in dropped */
  uint16_t t = ticks();
  while ((uint16_t)(ticks() - t) < t50) rx_byte();
}

/* a line from the modem within the timeout: 1 and the line (without its
 * CR LF), or 0. Blank lines are skipped. */
static uint8_t line(char *out, uint8_t max, uint16_t t50) {
  uint16_t t = ticks();
  uint8_t n = 0;
  while ((uint16_t)(ticks() - t) < t50) {
    int16_t c = rx_byte();
    if (c < 0) continue;
    if (c == '\r' || c == '\n') {
      if (n) { out[n] = 0; return 1; }
      continue;
    }
    if (n < max - 1) out[n++] = (char)c;
  }
  return 0;
}

/* a command, then its answer: 0 OK, 1 ERROR, 2 nothing (other lines, the
 * command's echo among them, skipped) */
static uint8_t command(const char *cmd, uint16_t t50) {
  char l[24];
  uint16_t t = ticks(), e;
  tx_str(cmd); tx_str("\r");
  while ((e = (uint16_t)(ticks() - t)) < t50) {
    if (!line(l, sizeof(l), (uint16_t)(t50 - e))) break;
    if (!strcmp(l, "OK")) return 0;
    if (!strcmp(l, "ERROR")) return 1;
  }
  return 2;
}

static void tx_drop(void) {               /* what waits to go out, dropped (the line will not take it) */
  SEI();
  bbc_rs_tx_head = bbc_rs_tx_tail;
  bbc_rs_cr = CR_RX;
  ACIA_CR = CR_RX;
  CLI();
}

/* "NO CARRIER", alone or with the call's time after it: "NO CARRIER (00:01:23)" (RetroWiFi, TheOldNet) */
static uint8_t no_carrier(const char *l) { return !strncmp(l, "NO CARRIER", 10); }

/* nothing sent for a while (the "+++" guard time), what comes in dropped; 1 as soon as it is the modem's NO
 * CARRIER: the call is over (the far end closed it, or the modem ends it at "+++" already) */
static uint8_t quiet_gone(uint16_t t50) {
  char l[24];
  uint16_t t = ticks(), e;
  while ((e = (uint16_t)(ticks() - t)) < t50) {
    if (!line(l, sizeof(l), (uint16_t)(t50 - e))) break;
    if (no_carrier(l)) return 1;
  }
  return 0;
}

/* data mode -> command mode and the call ended: the ring emptied (or, CTS held off for a second, dropped),
 * a second's quiet, "+++", a second's quiet, ATH. 0: the call is over; else the modem may still be in it. The
 * modems differ: ATH is answered OK, or NO CARRIER, or (no call any more, or no such command: stardot's) ERROR.
 * A modem still in its call answers nothing, so any answer to ATH says the call is over; the first ERROR alone
 * does not count: it may be for "+++ATH", the "+++" a command where the call had ended unheard. Bounded: about
 * 8 s at most when nothing goes out at all. t50: the wait for each answer */
static uint8_t hang_up(uint16_t t50) {
  char l[24];
  uint16_t t = ticks(), e;
  uint8_t i;
  while (((bbc_rs_cr & CR_TX) || TX_HELD()) && (uint16_t)(ticks() - t) < 50) rx_byte();   /* (the quiet from the last byte sent) */
  if ((bbc_rs_cr & CR_TX) || TX_HELD()) tx_drop();
  if (quiet_gone(55)) return 0;
  if (tx((const uint8_t *)"+++", 3)) { tx_drop(); return 1; }
  t = ticks();
  while (((bbc_rs_cr & CR_TX) || TX_HELD()) && (uint16_t)(ticks() - t) < 50) ;
  if ((bbc_rs_cr & CR_TX) || TX_HELD()) { tx_drop(); return 1; }   /* not all of it sent: no escape (the modem drops a broken one) */
  if (quiet_gone(55)) return 0;
  for (i = 0; i < 2; i++) {
    tx_str("ATH\r");
    t = ticks();
    while ((e = (uint16_t)(ticks() - t)) < t50 && line(l, sizeof(l), (uint16_t)(t50 - e))) {
      uint8_t error = !strcmp(l, "ERROR");
      if (error && !i) break;
      if (error || !strcmp(l, "OK") || no_carrier(l)) { quiet(5); return 0; }   /* (some say two of them: the other one dropped) */
    }
  }
  return 1;
}

uint8_t tcp_present(void) {
  static uint8_t done;
  if (done) return have_modem;
  done = 1;
  SEI();
  SERPROC = 0x40;                         /* the RS423 side, 19200 baud both ways */
  ACIA_CR = 0x03;                         /* a master reset */
  bbc_rs_rxp = bbc_rs_rx_tail = RX;
  bbc_rs_tx_head = bbc_rs_tx_tail = 0;
  bbc_rs_cr = CR_RX;
  ACIA_CR = CR_RX;
  CLI();
  tx_str("\r");
  quiet(5);
  heard = 0;
  if (command("AT", 50) == 0) have_modem = 1;   /* 1 s: a modem answers in milliseconds, its emulation on a busy PC may not */
  else if (heard) {                       /* something answered, not OK: perhaps a modem still online from before (its */
    hang_up(50);                          /* far end got our AT): out of it, and again. Silence: no modem, no waiting */
    have_modem = command("AT", 25) == 0;
  }
  if (have_modem) {
    command("ATE0", 25);                  /* no echo */
    command("ATNET0", 25);                /* no telnet (an ERROR where the firmware has no such setting) */
  }
  return have_modem;
}

uint8_t tcp_open(const char *host, uint16_t port) {
  char cmd[64], l[24], *p;
  uint16_t t;
  uint8_t i;
  if (!have_modem) return 1;
  tcp_close();
  if (in_call) return 4;                  /* still in the old call: no dial (it would go to the far end as data) */
  strcpy(cmd, "ATDT");                    /* ATDThost:port (no printf: its code is 2 KB) */
  p = cmd + 4;
  for (i = 0; host[i] && i < 46; i++) *p++ = host[i];
  *p++ = ':';
  { char d[5]; uint8_t k = 0; do { d[k++] = (char)('0' + port % 10); port /= 10; } while (port); while (k) *p++ = d[--k]; }
  *p++ = '\r'; *p = 0;
  tx_str("\r");                           /* bytes sent after the far end had closed the old call: the modem has them as */
  quiet(10);                               /* a command begun; ended here (its answer dropped), or the dial would be part of it */
  tx_str(cmd);
  t = ticks();
  while ((uint16_t)(ticks() - t) < 1000) {   /* 20 s */
    if (!line(l, sizeof(l), 50)) continue;
    if (!strncmp(l, "CONNECT", 7)) {   /* the line ends with CR LF, and line() stopped at the CR: */
      uint16_t w = ticks();             /* the LF is no data (it would put the HTTP reply a byte out) */
      while ((uint16_t)(ticks() - w) < 3 && rx_peek() < 0) ;
      if (rx_peek() == '\n') rx_byte();
      online = in_call = 1; nc_at = 0;
      return 0;
    }
    if (no_carrier(l) || !strcmp(l, "ERROR") || !strcmp(l, "BUSY") || !strcmp(l, "NO ANSWER")) return 4;
  }
  in_call = 1;                            /* no answer in 20 s: the call may still come up, so it is hung up before the next */
  return 4;
}

uint8_t tcp_send(const uint8_t *buf, uint16_t n) {
  if (!online) return 1;
  bbc_modem_tx += n;
  if (tx(buf, n)) { online = 0; return 1; }   /* the line will not take it: lost (ws.c: the link lost) */
  return 0;
}

/* The bytes straight from the ring, each matched against "NO CARRIER" by one
 * compare (a matcher's state, as the PC's) */
int16_t tcp_recv(uint8_t *buf, uint16_t max) {
  static const char nc[13] = "\r\nNO CARRIER";   /* (a time may follow) */
  uint16_t n = 0;
  volatile uint8_t *t = bbc_rs_rx_tail, *h = rx_head();
  uint8_t c, at = nc_at;
  if (!online) return -1;
  while (n < max && t != h) {
    c = *t++;
    if (t == RX_END) t = RX;
    buf[n++] = c;
    if (c == (uint8_t)nc[at]) {
      if (++at == 12) { rx_set_tail(t); online = in_call = 0; return -1; }   /* the far end closed: the modem is back in command mode */
    } else at = (uint8_t)(c == '\r');   /* the pattern's only repeat is its first byte */
  }
  rx_set_tail(t); nc_at = at;
  if (n) heard = 1;
  bbc_modem_rx += n;
  return (int16_t)n;
}

void tcp_close(void) {                    /* (a hang-up that fails leaves in_call: tcp_open tries again, then fails) */
  online = 0;
  if (in_call && hang_up(100) == 0) in_call = 0;
}
