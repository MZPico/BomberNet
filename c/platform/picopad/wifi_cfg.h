/* The Wi-Fi's name and password from the SD card (docs/port-picopad.md):
 * BOMBER/WIFI.TXT, the name on the first line, the password on the second
 * (empty or missing: an open network). */
#ifndef WIFI_CFG_H
#define WIFI_CFG_H
#include <stdint.h>
#define WIFI_FILE "BOMBER/WIFI.TXT"
#define WIFI_SSID_MAX 32        /* 802.11: up to 32 bytes */
#define WIFI_PASS_MAX 63        /* WPA2-PSK: 8 to 63 characters */
enum { WIFI_OK, WIFI_NO_CARD, WIFI_NO_FAT, WIFI_READ_ERR, WIFI_NO_FILE, WIFI_NO_NAME, WIFI_NAME_LONG, WIFI_PASS_SHORT, WIFI_PASS_LONG, WIFI_BAD_BYTE };
/* the file's bytes (n of them) to the name and the password (0-terminated) */
uint8_t wifi_parse(const char *b, int n, char ssid[WIFI_SSID_MAX + 1], char pass[WIFI_PASS_MAX + 1]);
/* WIFI_FILE read (hw_file_read) and parsed */
uint8_t wifi_load(char ssid[WIFI_SSID_MAX + 1], char pass[WIFI_PASS_MAX + 1]);
/* a short line for the screen (no name, no password in it): what a result means */
const char *wifi_error_text(uint8_t e);
#endif
