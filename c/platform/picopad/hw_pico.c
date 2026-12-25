/* hw.h on the Picopad (docs/port-picopad.md), with the official Pico SDK.
 * NOT YET RUN ON A DEVICE: it compiles; the pins and the LCD's start-up are
 * those of PicoLibSDK's Picopad 1.0 (_devices/picopad/_config.h,
 * _display/st7789/st7789.c, github.com/Panda381/PicoLibSDK).
 *
 * LCD: an ST7789, 320 x 240 landscape, RGB565, on SPI0 (SCK 18, MOSI 19,
 * DC 17, RESET 20, CS 21, backlight 16), SPI mode 3. No frame buffer: each
 * 8 x 8 block is a window of its own (CASET, RASET, RAMWR, 128 bytes); the
 * LCD keeps the picture. RAMCTRL sets little-endian pixels, so a uint16_t
 * goes out as it lies in memory.
 * Buttons: GPIO, active low with pull-ups: UP 4, LEFT 3, RIGHT 2, DOWN 5,
 * A 7, B 6, X 9, Y 8.
 * Sound: PWM on GPIO 15, a square wave; an alarm ends it.
 * Clock: the microsecond timer.
 * PICOPAD_BOOT3 (the build for the Picopad's loader, BOMBER.UF2): Y goes back
 * to the loader's menu, as in the Picopad's other programs. */
#include <stdint.h>
#include <string.h>
#include "pico/stdlib.h"
#include "hardware/spi.h"
#include "hardware/pwm.h"
#include "hardware/clocks.h"
#include "hw.h"

#define LCD_SPI spi0
#define LCD_BAUD (24 * 1000 * 1000)       /* PicoLibSDK's; the ST7789 is rated to 62.5 MHz (a check on the device) */
#define PIN_SCK 18
#define PIN_MOSI 19
#define PIN_DC 17
#define PIN_RES 20
#define PIN_CS 21
#define PIN_BLK 16
#define PIN_SND 15

static const uint8_t button_pin[8] = {4, 5, 3, 2, 7, 6, 9, 8};   /* in the order of HW_UP .. HW_Y */

/* ---- the LCD ---- */
static void lcd_cmd(uint8_t c, const uint8_t *d, size_t n) {
  gpio_put(PIN_CS, 0);
  gpio_put(PIN_DC, 0);
  spi_write_blocking(LCD_SPI, &c, 1);
  if (n) { gpio_put(PIN_DC, 1); spi_write_blocking(LCD_SPI, d, n); }
  gpio_put(PIN_CS, 1);
}

static void lcd_window(uint16_t x, uint16_t y, uint16_t w, uint16_t h) {
  uint8_t ca[4] = {(uint8_t)(x >> 8), (uint8_t)x, (uint8_t)((x + w - 1) >> 8), (uint8_t)(x + w - 1)};
  uint8_t ra[4] = {(uint8_t)(y >> 8), (uint8_t)y, (uint8_t)((y + h - 1) >> 8), (uint8_t)(y + h - 1)};
  lcd_cmd(0x2a, ca, 4);                   /* CASET */
  lcd_cmd(0x2b, ra, 4);                   /* RASET */
  lcd_cmd(0x2c, NULL, 0);                 /* RAMWR: the pixels follow as data */
  gpio_put(PIN_CS, 0);
  gpio_put(PIN_DC, 1);
}

void hw_block8(uint16_t x, uint16_t y, const uint16_t px[64]) {
  lcd_window(x, y, 8, 8);
  spi_write_blocking(LCD_SPI, (const uint8_t *)px, 128);
  gpio_put(PIN_CS, 1);
}

void hw_fill(uint16_t x, uint16_t y, uint16_t w, uint16_t h, uint16_t colour) {
  uint16_t line[HW_W];
  uint16_t i;
  for (i = 0; i < w && i < HW_W; i++) line[i] = colour;
  lcd_window(x, y, w, h);
  for (i = 0; i < h; i++) spi_write_blocking(LCD_SPI, (const uint8_t *)line, (size_t)w * 2);
  gpio_put(PIN_CS, 1);
}

void hw_present(void) {}                  /* the blocks went out as they were drawn */

static void lcd_init(void) {
  static const uint8_t ramctrl[2] = {0x00, 0xe8};   /* little-endian 565 (PicoLibSDK: B3 + (2 << 4) + B6 + B7) */
  static const uint8_t colmod = 0x55, madctl = 0x60; /* 16 bits a pixel; landscape (MX + MV) */
  spi_init(LCD_SPI, LCD_BAUD);
  spi_set_format(LCD_SPI, 8, SPI_CPOL_1, SPI_CPHA_1, SPI_MSB_FIRST);
  gpio_set_function(PIN_SCK, GPIO_FUNC_SPI);
  gpio_set_function(PIN_MOSI, GPIO_FUNC_SPI);
  gpio_init(PIN_DC); gpio_set_dir(PIN_DC, GPIO_OUT); gpio_put(PIN_DC, 1);
  gpio_init(PIN_CS); gpio_set_dir(PIN_CS, GPIO_OUT); gpio_put(PIN_CS, 1);
  gpio_init(PIN_RES); gpio_set_dir(PIN_RES, GPIO_OUT);
  gpio_init(PIN_BLK); gpio_set_dir(PIN_BLK, GPIO_OUT); gpio_put(PIN_BLK, 0);
  gpio_put(PIN_RES, 1); sleep_ms(50);     /* a hard reset, then a soft one */
  gpio_put(PIN_RES, 0); sleep_ms(50);
  gpio_put(PIN_RES, 1); sleep_ms(150);
  lcd_cmd(0x01, NULL, 0); sleep_ms(150);  /* SWRESET */
  lcd_cmd(0x11, NULL, 0);                 /* SLPOUT */
  lcd_cmd(0xb0, ramctrl, 2);              /* RAMCTRL */
  lcd_cmd(0x3a, &colmod, 1); sleep_ms(50);
  lcd_cmd(0x36, &madctl, 1);
  lcd_cmd(0x21, NULL, 0); sleep_ms(10);   /* INVON: the IPS panel's colours */
  hw_fill(0, 0, HW_W, HW_H, 0);
  lcd_cmd(0x29, NULL, 0);                 /* DISPON */
  gpio_put(PIN_BLK, 1);                   /* the backlight full on (PicoLibSDK dims it by PWM) */
}

/* ---- buttons, time ---- */
#ifdef PICOPAD_BOOT3
#include "hardware/watchdog.h"
static void to_loader(void) {             /* Y: back to the Boot3 loader's menu (Pajenicko's reset_to_boot_loader) */
  watchdog_enable(1, 1);                  /* (it writes its own magic into scratch 4: first) */
  watchdog_hw->scratch[4] = 0x64616f4cu;  /* "Load": the loader shows its menu, not this program again */
  for (;;) tight_loop_contents();
}
#endif

uint8_t hw_buttons(void) {
  uint8_t b = 0, i;
  uint32_t in = gpio_get_all();
  for (i = 0; i < 8; i++) if (!(in & (1u << button_pin[i]))) b |= (uint8_t)(1 << i);
#ifdef PICOPAD_BOOT3
  if (b & HW_Y) to_loader();
#endif
  return b;
}

uint32_t hw_ms(void) { return to_ms_since_boot(get_absolute_time()); }
#ifdef PICOPAD_WIFI
void picopad_net_poll(void);              /* tcp_lwip.c: the CYW43 and lwIP's poll mode */
void hw_sleep_ms(uint16_t ms) {           /* the link is served in every wait */
  absolute_time_t end = make_timeout_time_ms(ms);
  do { picopad_net_poll(); if (ms) sleep_ms(1); } while (!time_reached(end));
}
#else
void hw_sleep_ms(uint16_t ms) { if (ms) sleep_ms(ms); }
#endif

/* ---- the tone ---- */
static uint slice;
static volatile uint8_t tone_on;
static alarm_id_t tone_alarm;
static int64_t tone_stop(alarm_id_t id, void *u) {
  (void)id; (void)u;
  pwm_set_gpio_level(PIN_SND, 0);
  tone_on = 0;
  return 0;
}
void hw_tone(uint16_t hz, uint16_t ms) {
  uint32_t div16, top;
  if (!hz) return;
  if (tone_alarm > 0) cancel_alarm(tone_alarm);
  /* the PWM counts at sys_clk / (div16 / 16): a divider that leaves top under 65536 */
  div16 = (uint32_t)(((uint64_t)clock_get_hz(clk_sys) * 16 / hz + 65534) / 65535);
  if (div16 < 16) div16 = 16;
  if (div16 > 255 * 16) div16 = 255 * 16;
  top = (uint32_t)((uint64_t)clock_get_hz(clk_sys) * 16 / div16 / hz) - 1;
  if (top > 65535) top = 65535;
  pwm_set_clkdiv_int_frac(slice, (uint8_t)(div16 >> 4), (uint8_t)(div16 & 15));
  pwm_set_wrap(slice, (uint16_t)top);
  pwm_set_gpio_level(PIN_SND, (uint16_t)(top / 2));
  tone_on = 1;
  tone_alarm = add_alarm_in_ms(ms, tone_stop, NULL, true);
  if (tone_alarm <= 0) tone_stop(0, NULL);   /* no alarm free (or the time already up): silent rather than stuck */
}
uint8_t hw_tone_busy(void) { return tone_on; }

/* ---- files, the replay, the exit ---- */
int hw_file_read(const char *name, char *buf, int max) {   /* step 2: the SD card (FatFs over SPI1) */
  (void)name; (void)buf; (void)max;
  return -1;
}

#ifdef PICOPAD_REPLAY
#include "rec_data.h"                     /* a recording compiled in (tools/build_picopad.py --device --test) */
#if REC_LEN > 65535
#error "the recording is over 65535 bytes: hw_recording's length is 16-bit"
#endif
const uint8_t *hw_recording(uint16_t *len) { *len = REC_LEN; return rec; }
#else
const uint8_t *hw_recording(uint16_t *len) { *len = 0; return NULL; }
#endif

void hw_exit(int code) {                  /* a replay's end: its result on the UART, then nothing */
  (void)code;
  for (;;) sleep_ms(1000);
}

void bomber_main(void);
int main(void) {
  uint8_t i;
  stdio_init_all();
  for (i = 0; i < 8; i++) { gpio_init(button_pin[i]); gpio_set_dir(button_pin[i], GPIO_IN); gpio_pull_up(button_pin[i]); }
  gpio_set_function(PIN_SND, GPIO_FUNC_PWM);
  slice = pwm_gpio_to_slice_num(PIN_SND);
  pwm_set_gpio_level(PIN_SND, 0);
  pwm_set_enabled(slice, true);
  lcd_init();
  bomber_main();
  return 0;
}
