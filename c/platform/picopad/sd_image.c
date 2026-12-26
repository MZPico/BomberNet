/* The SD card on the desktop (docs/port-picopad.md): a card image for Petit
 * FatFs (pff/diskio.h), so the desktop build reads its Wi-Fi file through the
 * same file system code as the device (the image: tools/picopad_match.py and
 * tools/picopad_test.py make one with mtools). No image: no card. */
#include <stdio.h>
#include <stdlib.h>
#include "diskio.h"

const char *sd_image_path;                /* hw_sdl.c: --sd FILE */
static FILE *img;
static long reads, fail_after = -1;       /* PICOPAD_SD_FAIL_AFTER=n (the tests): every read after the nth fails */

DSTATUS disk_initialize(void) {
  const char *f = getenv("PICOPAD_SD_FAIL_AFTER");
  fail_after = f ? atol(f) : -1;
  reads = 0;
  if (img) fclose(img);
  img = sd_image_path ? fopen(sd_image_path, "rb") : NULL;
  return img ? 0 : STA_NOINIT | STA_NODISK;
}

DRESULT disk_readp(BYTE *buff, DWORD sector, UINT offset, UINT count) {
  count &= 0x7fff;
  if (fail_after >= 0 && reads++ >= fail_after) return RES_ERROR;
  if (!img || offset + count > 512) return RES_PARERR;
  if (fseek(img, (long)sector * 512 + (long)offset, SEEK_SET) || fread(buff, 1, count, img) != count) return RES_ERROR;
  return RES_OK;
}

DRESULT disk_writep(const BYTE *buff, DWORD sc) { (void)buff; (void)sc; return RES_PARERR; }   /* read only */
