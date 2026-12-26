/* BOMBER/WIFI.TXT (wifi_cfg.h), as a PC's editor writes it: UTF-8 with or
 * without a BOM, LF or CRLF line ends, maybe no end on the last line, maybe
 * blank lines after. The name and the password are taken byte for byte as
 * they stand between the line's start and its end (a CR that ends a line, before
 * its LF or as the file's last byte, is the line end's, not theirs: a CR is
 * no byte of a name or a password): spaces at either end belong to them (a password
 * may end in a space). A control byte in them (a tab, a NUL) is refused
 * rather than guessed at. Nothing here prints them. Unit test:
 * c/platform/picopad/wifi_cfg_test.c (tools/picopad_test.py --unit). */
#include <stdint.h>
#include <string.h>
#include "wifi_cfg.h"
#include "hw.h"

static int line(const char *b, int n, int *pos, const char **start) {   /* the next line's length, -1 at the end */
  int s = *pos, e;
  if (s >= n) return -1;
  for (e = s; e < n && b[e] != '\n'; e++) {}
  *pos = e < n ? e + 1 : e;
  if (e > s && b[e - 1] == '\r') e--;     /* CRLF, or a CR as the file's last byte */
  *start = b + s;
  return e - s;
}

static uint8_t take(const char *s, int len, char *out, int max) {
  int i;
  if (len > max) return 1;
  for (i = 0; i < len; i++) if ((uint8_t)s[i] < 0x20 || s[i] == 0x7f) return 2;
  memcpy(out, s, (size_t)len);
  out[len] = 0;
  return 0;
}

uint8_t wifi_parse(const char *b, int n, char ssid[WIFI_SSID_MAX + 1], char pass[WIFI_PASS_MAX + 1]) {
  const char *s = b;
  int pos = 0, len;
  uint8_t r;
  ssid[0] = pass[0] = 0;
  if (n >= 3 && (uint8_t)b[0] == 0xef && (uint8_t)b[1] == 0xbb && (uint8_t)b[2] == 0xbf) pos = 3;   /* the BOM */
  len = line(b, n, &pos, &s);
  if (len <= 0) return WIFI_NO_NAME;
  if ((r = take(s, len, ssid, WIFI_SSID_MAX)) != 0) { ssid[0] = 0; return r == 1 ? WIFI_NAME_LONG : WIFI_BAD_BYTE; }
  len = line(b, n, &pos, &s);             /* none, or empty: an open network */
  if (len > 0) {
    if ((r = take(s, len, pass, WIFI_PASS_MAX)) != 0) { ssid[0] = pass[0] = 0; return r == 1 ? WIFI_PASS_LONG : WIFI_BAD_BYTE; }
    if (len < 8) { ssid[0] = pass[0] = 0; return WIFI_PASS_SHORT; }
  }
  return WIFI_OK;                         /* (lines after the second: ignored) */
}

static char buf[256];                     /* the file: two lines of at most 32 and 63 bytes, a BOM, CRLFs: far less */
#ifdef WIFI_CFG_TEST
const char *wifi_cfg_buf(void) { return buf; }   /* (wifi_cfg_test.c: that it is cleared) */
#endif

uint8_t wifi_load(char ssid[WIFI_SSID_MAX + 1], char pass[WIFI_PASS_MAX + 1]) {
  int n = hw_file_read(WIFI_FILE, buf, sizeof buf);
  uint8_t r = n == HW_NO_CARD ? WIFI_NO_CARD : n == HW_NO_FAT ? WIFI_NO_FAT : n == HW_READ_ERR ? WIFI_READ_ERR
              : n < 0 ? WIFI_NO_FILE : WIFI_OK;
  ssid[0] = pass[0] = 0;
  if (r == WIFI_OK) r = wifi_parse(buf, n, ssid, pass);
  memset(buf, 0, sizeof buf);             /* the password not left lying in RAM: on every path (a read that failed
                                             partway may have put some of the file there) */
  return r;
}

const char *wifi_error_text(uint8_t e) {  /* the title's charset: A-Z, 0-9, space, dash (core/video.c, title_text) */
  switch (e) {
  case WIFI_NO_CARD: return "WI-FI - NO SD CARD";
  case WIFI_NO_FAT: return "WI-FI - SD CARD NOT FAT16 OR FAT32";
  case WIFI_READ_ERR: return "WI-FI - SD CARD READ ERROR";
  case WIFI_NO_FILE: return "WI-FI - NO BOMBER WIFI TXT ON THE CARD";
  case WIFI_NO_NAME: return "WI-FI - NO NETWORK NAME IN WIFI TXT";
  case WIFI_NAME_LONG: return "WI-FI - NAME OVER 32 BYTES IN WIFI TXT";
  case WIFI_PASS_SHORT: return "WI-FI - PASSWORD UNDER 8 IN WIFI TXT";
  case WIFI_PASS_LONG: return "WI-FI - PASSWORD OVER 63 IN WIFI TXT";
  case WIFI_BAD_BYTE: return "WI-FI - A TAB OR CONTROL IN WIFI TXT";
  }
  return "";
}
