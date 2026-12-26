/* The Picopad's hardware as plat_picopad.c sees it: one small layer with two
 * implementations, hw_pico.c (the device: the ST7789 LCD over SPI, the GPIO
 * buttons, a PWM square wave, the RP2040's microsecond timer) and hw_sdl.c
 * (the desktop: an SDL2 window and the keyboard, or headless with PPM
 * screenshots). Everything above it is the same code on both. */
#ifndef PICOPAD_HW_H
#define PICOPAD_HW_H
#include <stdint.h>

#define HW_W 320                /* the LCD, landscape */
#define HW_H 240

/* 8 x 8 pixels of RGB565 (row by row) at pixel x, y; a fill of a rectangle */
void hw_block8(uint16_t x, uint16_t y, const uint16_t px[64]);
void hw_fill(uint16_t x, uint16_t y, uint16_t w, uint16_t h, uint16_t colour);
void hw_present(void);          /* the frame's blocks are all written (the desktop shows them) */

/* the buttons, down = 1 */
#define HW_UP    0x01
#define HW_DOWN  0x02
#define HW_LEFT  0x04
#define HW_RIGHT 0x08
#define HW_A     0x10
#define HW_B     0x20
#define HW_X     0x40
#define HW_Y     0x80
uint8_t hw_buttons(void);

uint32_t hw_ms(void);           /* milliseconds since the start */
void hw_sleep_ms(uint16_t ms);  /* a wait; the desktop's events (and, later, the Wi-Fi's poll) run in it */

void hw_tone(uint16_t hz, uint16_t ms);   /* a square wave; a new one cuts the old */
uint8_t hw_tone_busy(void);

/* a replay (the tests): the recording, NULL in a normal run; hw_exit ends the program */
const uint8_t *hw_recording(uint16_t *len);
void hw_exit(int code);

/* a file of the SD card (sdfile.c: Petit FatFs over the card, or the
 * desktop's card image), up to max bytes: the bytes read, or HW_NO_CARD (no
 * card), HW_NO_FAT (no FAT12/16/32 on it), HW_NO_FILE, HW_READ_ERR (a disk error). The Wi-Fi's file (wifi_cfg.c). */
#define HW_NO_CARD (-2)
#define HW_NO_FAT (-3)          /* a card, but no FAT12/16/32 on it (exFAT) */
#define HW_READ_ERR (-4)        /* the card failed while the file was found or read */
#define HW_NO_FILE (-1)
int hw_file_read(const char *name, char *buf, int max);

/* the end of each flush (plat_picopad.c): the desktop's test hooks (ctl.c) take
 * the frame's hash there; nothing on the device */
void hw_flushed(void);
/* the network's waits (PLAT_TONES_DUE, plat_config.h): the desktop's test hooks; nothing on the device
 * (its Wi-Fi is served in tcp_recv, which those waits call) */
void hw_poll(void);
#endif
