/* The modem drivers' hang-up alone (tools/modem_test.py): a call left with
 * the send buffer full, then another call. The Atari ST's
 * (c/platform/atarist/tcp_modem.c) or the PC's (c/platform/pc/tcp_modem.c),
 * linked without the game; what the driver returned goes to RESULT.TXT. */
#include <stdint.h>
#include <stdio.h>
#ifdef __WATCOMC__
#include <conio.h>
#include <dos.h>
#include <i86.h>
#define FILL 1400                         /* the ring holds 1023: full when the last byte is taken */
#define tcp_present modem_present
#define tcp_open modem_open
#define tcp_send modem_send
#define tcp_close modem_close
uint8_t modem_present(void);
uint8_t modem_open(const char *host, uint16_t port);
uint8_t modem_send(const uint8_t *buf, uint16_t n);
void modem_close(void);
uint8_t pc_modem_port = 1;                /* what plat_pc.c gives the driver */
uint32_t pc_modem_baud = 19200UL;
void (*pc_net_cleanup)(void);
#define CLEANUP pc_net_cleanup
static volatile uint32_t ms;
static void (__interrupt __far *old_timer)(void);
static void __interrupt __far timer(void) { ms++; outp(0x20, 0x20); }
uint32_t pc_ms(void) { uint32_t t; _disable(); t = ms; _enable(); return t; }
#define WAIT(s) { uint32_t w = pc_ms(); while (pc_ms() - w < (s) * 1000UL) ; }
static void start(void) {                 /* the timer at 1 kHz, as the game's */
  old_timer = _dos_getvect(8);
  _dos_setvect(8, timer);
  _disable(); outp(0x43, 0x36); outp(0x40, 1193 & 0xff); outp(0x40, 1193 >> 8); _enable();
}
static void stop(void) {
  _disable(); outp(0x43, 0x36); outp(0x40, 0); outp(0x40, 0); _enable();
  _dos_setvect(8, old_timer);
}
#else
#include <mint/osbind.h>
#include "tcp.h"
#define FILL 400                          /* TOS's buffer holds 255 */
volatile uint32_t st_ta_ticks;            /* what plat_st.c gives the driver */
void (*st_net_cleanup)(void);
#define CLEANUP st_net_cleanup
static long old_ssp;
#define WAIT(s) { uint32_t w = *(volatile uint32_t *)0x4ba; while (*(volatile uint32_t *)0x4ba - w < (s) * 200UL) ; }
static void start(void) { old_ssp = Super(0L); }
static void stop(void) { Super(old_ssp); }
#endif

static uint8_t fill[FILL];

int main(void) {
  int present, first, second = -1;
  uint16_t i;
  FILE *f;
  for (i = 0; i < FILL; i++) fill[i] = (uint8_t)('a' + i % 26);
  start();
  present = tcp_present();
  first = tcp_open("127.0.0.1", TEST_PORT);
  if (present) {
    if (!first) {
      tcp_send(fill, FILL);
#ifdef TEST_TAIL                          /* the far end closes meanwhile: these go to the modem as a command begun */
      WAIT(2);
      tcp_send((const uint8_t *)"\0\0\0\0", 4);
#endif
    }
    else {                                /* given up: now the modem may connect (ST_MODEM_DIAL_HOLD) */
      f = fopen("C:\\GAVEUP.TXT", "w");
      if (f) fclose(f);
    }
    tcp_close();
    second = tcp_open("127.0.0.1", TEST_PORT);
    if (!second) tcp_send((const uint8_t *)"SECOND", 6);
  }
  if (CLEANUP) CLEANUP();                 /* the program's end: the second call hung up too */
  stop();
  f = fopen("C:\\RESULT.TXT", "w");
  if (f) { fprintf(f, "present %d first %d second %d done\n", present, first, second); fclose(f); }
  return 0;
}
