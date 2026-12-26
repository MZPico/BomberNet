/* The Picopad's microSD card for Petit FatFs (pff/diskio.h), read only, in
 * SPI mode on SPI1: SCK 10, MOSI 11, MISO 12, CS 13 (PicoLibSDK's
 * _devices/picopad/_config.h). NOT YET RUN ON A DEVICE.
 *
 * The usual SPI start-up (the SD Physical Layer spec, simplified): 80 clocks
 * with CS high at 400 kHz, CMD0 (idle), CMD8 (a v2 card: SDHC/SDXC answers
 * 1AAh), ACMD41 until ready (HCS asked on v2), CMD58 (CCS: block addresses),
 * CMD16 512 for a byte-addressed card; then 4 MHz (PicoLibSDK's read speed).
 * A sector: CMD17, the data token FEh, 512 bytes, 2 bytes of CRC (not checked:
 * the SPI mode's CRC is off). */
#include <stdint.h>
#include "pico/stdlib.h"
#include "hardware/spi.h"
#include "diskio.h"

#define SD_SPI spi1
#define PIN_SCK 10
#define PIN_MOSI 11
#define PIN_MISO 12
#define PIN_CS 13

static uint8_t blocks;                    /* 1: the card counts in sectors (SDHC/SDXC), 0: in bytes */

static uint8_t xfer(uint8_t v) { uint8_t r; spi_write_read_blocking(SD_SPI, &v, &r, 1); return r; }
static void cs(uint8_t on) { gpio_put(PIN_CS, !on); xfer(0xff); }   /* (a clock after each change: the card lets go of MISO) */

static uint8_t wait_ready(uint32_t ms) {  /* the card holds MISO low while busy */
  absolute_time_t end = make_timeout_time_ms(ms);
  do { if (xfer(0xff) == 0xff) return 1; } while (!time_reached(end));
  return 0;
}

static uint8_t cmd(uint8_t c, uint32_t arg) {   /* the R1 answer, 0xff: none */
  uint8_t i, r, crc = c == 0 ? 0x95 : c == 8 ? 0x87 : 0x01;   /* (only CMD0 and CMD8 need a right CRC in SPI mode) */
  if (c & 0x80) {                         /* ACMDn: CMD55 first */
    c &= 0x7f;
    r = cmd(55, 0);
    if (r > 1) return r;
  }
  cs(0); cs(1);
  if (c != 0 && !wait_ready(500)) return 0xff;
  xfer((uint8_t)(0x40 | c));
  xfer((uint8_t)(arg >> 24)); xfer((uint8_t)(arg >> 16)); xfer((uint8_t)(arg >> 8)); xfer((uint8_t)arg);
  xfer(crc);
  if (c == 12) xfer(0xff);                /* (CMD12: a stuff byte) */
  for (i = 0; i < 10 && ((r = xfer(0xff)) & 0x80); i++) {}
  return r;
}

DSTATUS disk_initialize(void) {
  uint8_t i, ocr[4], ty = 0, r;
  absolute_time_t end;
  spi_init(SD_SPI, 400 * 1000);
  spi_set_format(SD_SPI, 8, SPI_CPOL_0, SPI_CPHA_0, SPI_MSB_FIRST);
  gpio_set_function(PIN_SCK, GPIO_FUNC_SPI);
  gpio_set_function(PIN_MOSI, GPIO_FUNC_SPI);
  gpio_set_function(PIN_MISO, GPIO_FUNC_SPI);
  gpio_pull_up(PIN_MISO);
  gpio_init(PIN_CS); gpio_set_dir(PIN_CS, GPIO_OUT); gpio_put(PIN_CS, 1);
  for (i = 0; i < 10; i++) xfer(0xff);    /* 80 clocks, CS high */
  for (i = 0; i < 5 && (r = cmd(0, 0)) != 1; i++) {}   /* (a card the loader used, a slow one: not at the first CMD0) */
  if (r != 1) { cs(0); return STA_NOINIT | STA_NODISK; }   /* no card answers */
  end = make_timeout_time_ms(1000);
  if (cmd(8, 0x1aa) == 1) {               /* v2 */
    for (i = 0; i < 4; i++) ocr[i] = xfer(0xff);
    if (ocr[2] != 0x01 || ocr[3] != 0xaa) { cs(0); return STA_NOINIT; }   /* not 2.7-3.6 V */
    while ((r = cmd(0x80 | 41, 1ul << 30)) != 0 && !time_reached(end)) {}
    if (r == 0 && cmd(58, 0) == 0) {
      for (i = 0; i < 4; i++) ocr[i] = xfer(0xff);
      ty = 1;
      blocks = (ocr[0] & 0x40) != 0;
    }
  } else {                                /* v1 (or MMC: not supported) */
    while ((r = cmd(0x80 | 41, 0)) != 0 && !time_reached(end)) {}
    if (r == 0) { ty = 1; blocks = 0; }
  }
  if (ty && !blocks && cmd(16, 512) != 0) ty = 0;
  cs(0);
  if (!ty) return STA_NOINIT;
  spi_set_baudrate(SD_SPI, 4 * 1000 * 1000);
  return 0;
}

DRESULT disk_readp(BYTE *buff, DWORD sector, UINT offset, UINT count) {
  uint16_t i;
  uint8_t r = RES_ERROR, t;
  absolute_time_t end;
  if (cmd(17, blocks ? sector : sector * 512) == 0) {
    end = make_timeout_time_ms(200);
    while ((t = xfer(0xff)) == 0xff && !time_reached(end)) {}
    if (t == 0xfe) {
      for (i = 0; i < 512 + 2; i++) {     /* the sector and its CRC; the window kept */
        t = xfer(0xff);
        if (buff && i >= offset && i < offset + (count & 0x7fff)) *buff++ = t;
      }
      r = RES_OK;
    }
  }
  cs(0);
  return (DRESULT)r;
}

DRESULT disk_writep(const BYTE *buff, DWORD sc) { (void)buff; (void)sc; return RES_PARERR; }   /* read only */
