/* tcp.h on the desktop build (docs/port-picopad.md): the device's Wi-Fi steps
 * without a radio. tcp_present reads BOMBER/WIFI.TXT from the SD card image
 * as the device does (wifi_cfg.c) and says why on the screen when it cannot
 * (the NETWORK row then NONE); the "join" is a pretend one: it succeeds, but
 * for a name starting "NOJOIN" (the tests' failed join). The rest is the host
 * programs' POSIX sockets (c/platform/host/tcp_posix.c, compiled with
 * tcp_present=posix_tcp_present). */
#include <stdint.h>
#include <string.h>
#include "tcp.h"
#include "wifi_cfg.h"

void picopad_status(const char *text);    /* plat_picopad.c */
uint8_t posix_tcp_present(void);

uint8_t picopad_wifi_state = 0xff;        /* wifi_load's result (ctl.c: the tests read it); 0xff: not looked */

uint8_t tcp_present(void) {
  char ssid[WIFI_SSID_MAX + 1], pass[WIFI_PASS_MAX + 1];
  uint8_t r = picopad_wifi_state = wifi_load(ssid, pass);
  memset(pass, 0, sizeof pass);           /* (no radio: the password is not needed) */
  if (r) { picopad_status(wifi_error_text(r)); return 0; }
  if (!strncmp(ssid, "NOJOIN", 6)) { picopad_status("WI-FI - NOT JOINED"); return 0; }
  if (!posix_tcp_present()) { picopad_status("WI-FI - NO NETWORK"); return 0; }
  picopad_status("WI-FI - JOINED");
  return 1;
}
