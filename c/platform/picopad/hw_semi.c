/* hw.h for the replay test on the device's CPU without a device
 * (docs/port-picopad.md): the same code compiled by arm-none-eabi-gcc for the
 * Cortex-M0+ with newlib's semihosting (rdimon), run by QEMU's user mode
 * (qemu-arm -cpu cortex-m0). No screen, no buttons, no sound: a replay only.
 *
 *   qemu-arm -cpu cortex-m0 bombernet-semi.elf rec.bnr      (tools/picopad_test.py --arm) */
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <time.h>
#include "hw.h"

static uint8_t rec_data[32768];
static uint16_t rec_size;

void hw_block8(uint16_t x, uint16_t y, const uint16_t px[64]) { (void)x; (void)y; (void)px; }
void hw_fill(uint16_t x, uint16_t y, uint16_t w, uint16_t h, uint16_t colour) { (void)x; (void)y; (void)w; (void)h; (void)colour; }
void hw_present(void) {}
uint8_t hw_buttons(void) { return 0; }
uint32_t hw_ms(void) { return (uint32_t)(clock() * 1000ull / CLOCKS_PER_SEC); }
void hw_sleep_ms(uint16_t ms) { (void)ms; }
void hw_tone(uint16_t hz, uint16_t ms) { (void)hz; (void)ms; }
uint8_t hw_tone_busy(void) { return 0; }
int hw_file_read(const char *name, char *buf, int max) { (void)name; (void)buf; (void)max; return HW_NO_CARD; }
void hw_flushed(void) {}
void hw_poll(void) {}
const uint8_t *hw_recording(uint16_t *len) { *len = rec_size; return rec_data; }
void hw_exit(int code) { fflush(stdout); exit(code); }

void bomber_main(void);
int main(int argc, char **argv) {
  FILE *f;
  size_t n;
  if (argc < 2 || !(f = fopen(argv[1], "rb"))) { printf("usage: bombernet-semi.elf rec.bnr\n"); return 2; }
  n = fread(rec_data, 1, sizeof rec_data, f);
  fclose(f);
  if (n < 16 || n == sizeof rec_data) { printf("%s: not a recording, or too long\n", argv[1]); return 2; }
  rec_size = (uint16_t)n;
  bomber_main();
  return 0;
}
