/* hw_file_read (hw.h) over Petit FatFs (pff/): the device's card (sd_spi.c)
 * or the desktop's image (sd_image.c). 8.3 names, '/' between folders. */
#include <stdint.h>
#include "pff.h"
#include "hw.h"

int hw_file_read(const char *name, char *buf, int max) {
  static FATFS fs;
  UINT got = 0;
  FRESULT r = pf_mount(&fs);
  if (r == FR_NO_FILESYSTEM) return HW_NO_FAT;     /* (a card as it comes: exFAT on an SDXC, or none) */
  if (r != FR_OK) return HW_NO_CARD;
  r = pf_open(name);
  if (r == FR_DISK_ERR || r == FR_NOT_READY) return HW_READ_ERR;
  if (r != FR_OK) return HW_NO_FILE;                /* (FR_NO_FILE, FR_NO_PATH: no such file or folder) */
  if (pf_read(buf, (UINT)max, &got) != FR_OK) return HW_READ_ERR;
  return (int)got;
}
