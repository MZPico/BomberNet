/* wifi_cfg.c's parser on the desktop (tools/picopad_test.py --unit): awkward
 * names, CRLF, a BOM, blanks, too long, missing. */
#include <stdio.h>
#include <string.h>
#include "wifi_cfg.h"
#include "hw.h"

static int fake = HW_NO_FILE;             /* what the fake card answers; it puts a password in the buffer first */
int hw_file_read(const char *name, char *buf, int max) {
  (void)name;
  strncpy(buf, "Net\nsecretpass\n", (size_t)max);
  return fake < 0 ? fake : (int)strlen(buf);
}
const char *wifi_cfg_buf(void);

static int fails;
static void t(const char *what, const char *b, int n, uint8_t want, const char *ssid, const char *pass) {
  char s[WIFI_SSID_MAX + 1], p[WIFI_PASS_MAX + 1];
  uint8_t r = wifi_parse(b, n < 0 ? (int)strlen(b) : n, s, p);
  int ok = r == want && (want != WIFI_OK || (!strcmp(s, ssid) && !strcmp(p, pass)));
  if (want != WIFI_OK) ok = ok && !s[0] && !p[0];        /* nothing half taken */
  printf("%s %s\n", ok ? "ok:  " : "FAIL:", what);
  fails += !ok;
}

int main(void) {
  t("name and password, LF", "Home\nsecret123\n", -1, WIFI_OK, "Home", "secret123");
  t("CRLF", "Home\r\nsecret123\r\n", -1, WIFI_OK, "Home", "secret123");
  t("a BOM", "\xef\xbb\xbfHome\nsecret123\n", -1, WIFI_OK, "Home", "secret123");
  t("no line end at the end", "Home\nsecret123", -1, WIFI_OK, "Home", "secret123");
  t("blank lines after", "Home\nsecret123\n\n\r\n  \n", -1, WIFI_OK, "Home", "secret123");
  t("spaces belong to them", " My Net \n pass word \r\n", -1, WIFI_OK, " My Net ", " pass word ");
  t("open: empty second line", "Cafe\n\n", -1, WIFI_OK, "Cafe", "");
  t("open: one line", "Cafe", -1, WIFI_OK, "Cafe", "");
  t("open: one line, CRLF", "Cafe\r\n", -1, WIFI_OK, "Cafe", "");
  t("awkward name: quotes, ;, backslash, UTF-8", "a\"b;c\\d \xc3\xa9\xe2\x82\xac\n\"p;w\\d'x\n", -1, WIFI_OK,
    "a\"b;c\\d \xc3\xa9\xe2\x82\xac", "\"p;w\\d'x");
  t("32-byte name", "12345678901234567890123456789012\nsecret123\n", -1, WIFI_OK, "12345678901234567890123456789012", "secret123");
  t("33-byte name", "123456789012345678901234567890123\nsecret123\n", -1, WIFI_NAME_LONG, "", "");
  t("63-character password", "N\n123456789012345678901234567890123456789012345678901234567890123\n", -1, WIFI_OK,
    "N", "123456789012345678901234567890123456789012345678901234567890123");
  t("64-character password", "N\n1234567890123456789012345678901234567890123456789012345678901234\n", -1, WIFI_PASS_LONG, "", "");
  t("7-character password", "N\n1234567\n", -1, WIFI_PASS_SHORT, "", "");
  t("8-character password", "N\n12345678\n", -1, WIFI_OK, "N", "12345678");
  t("empty file", "", 0, WIFI_NO_NAME, "", "");
  t("only a BOM", "\xef\xbb\xbf", -1, WIFI_NO_NAME, "", "");
  t("empty first line", "\nsecret123\n", -1, WIFI_NO_NAME, "", "");
  t("CRLF only", "\r\n", -1, WIFI_NO_NAME, "", "");
  t("a tab in the password", "N\npass\tword\n", -1, WIFI_BAD_BYTE, "", "");
  t("a NUL in the name", "N\0X\nsecret123\n", 12, WIFI_BAD_BYTE, "", "");
  t("a third line ignored", "N\nsecret123\nwhatever else\n", -1, WIFI_OK, "N", "secret123");
  {
    static const struct { int hw; uint8_t want; const char *what; } loads[] = {
      {HW_NO_FILE, WIFI_NO_FILE, "missing file"}, {HW_NO_CARD, WIFI_NO_CARD, "no card"},
      {HW_NO_FAT, WIFI_NO_FAT, "no FAT"}, {HW_READ_ERR, WIFI_READ_ERR, "a read error partway"}, {0, WIFI_OK, "a good file"}};
    unsigned i, k, clear;
    for (i = 0; i < sizeof loads / sizeof loads[0]; i++) {
      char s[WIFI_SSID_MAX + 1], p[WIFI_PASS_MAX + 1];
      uint8_t r;
      fake = loads[i].hw;
      r = wifi_load(s, p);
      for (k = 0, clear = 1; k < 256; k++) if (wifi_cfg_buf()[k]) clear = 0;
      printf("%s load: %s (the buffer cleared after it)\n", r == loads[i].want && clear ? "ok:  " : "FAIL:", loads[i].what);
      fails += !(r == loads[i].want && clear);
    }
  }
  printf("%d failed\n", fails);
  return fails != 0;
}
