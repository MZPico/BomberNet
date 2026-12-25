/* tcp.h over the Pico W's Wi-Fi (docs/port-picopad.md, step 2): the CYW43
 * driver and lwIP's raw API in poll mode (pico_cyw43_arch_lwip_poll), one
 * connection. NOT YET RUN ON A DEVICE: it compiles and links (the size of the
 * Wi-Fi build).
 *
 * Poll mode: nothing happens in the background; cyw43_arch_poll() runs the
 * driver and lwIP's callbacks, from tcp_recv, the waits below and every
 * hw_sleep_ms (hw_pico.c calls picopad_net_poll), so the frame's wait keeps
 * the link served. The received bytes wait in a ring until tcp_recv.
 *
 * The Wi-Fi's name and password: PROVISIONAL, compiled in (WIFI_SSID,
 * WIFI_PASSWORD, tools/build_picopad.py --wifi); the owner decides between a
 * file on the SD card and a settings screen (docs/port-picopad.md). The join
 * starts in tcp_present (net_detect, at the start) and runs on while the
 * title is shown; tcp_open waits for it.
 *
 * Names: lwIP has a tcp_recv and a tcp_close of its own (a callback's
 * setter, a pcb's close), so this file defines tcp.h's functions as pp_tcp_*
 * and the device build compiles ws.c and netdev_soft.c with -Dtcp_open=pp_tcp_open
 * and so on (CMakeLists.txt). */
#include <stdint.h>
#include <string.h>
#include "pico/stdlib.h"
#include "pico/cyw43_arch.h"
#include "lwip/tcp.h"
#include "lwip/dns.h"

#include "wifi_credentials.h"           /* WIFI_SSID, WIFI_PASSWORD: written by tools/build_picopad.py, every byte escaped */
#define JOIN_MS 20000                    /* the Wi-Fi join and the DNS: give up after */
#define CONNECT_MS 10000

static uint8_t wifi_up;                  /* 1: the driver started, 2: the join asked for */
static struct tcp_pcb *pcb;
static volatile uint8_t connected, closed;
static uint8_t ring[4096];
static uint16_t ring_in, ring_out;       /* ring_in == ring_out: empty */

void pp_tcp_close(void);
void picopad_net_poll(void) { if (wifi_up) cyw43_arch_poll(); }

static void join(void) {                 /* the join started (again: after a failure) */
  if (!cyw43_arch_wifi_connect_async(WIFI_SSID, WIFI_PASSWORD, WIFI_PASSWORD[0] ? CYW43_AUTH_WPA2_AES_PSK : CYW43_AUTH_OPEN))
    wifi_up = 2;
}

uint8_t pp_tcp_present(void) {
  if (wifi_up) return 1;
  if (!WIFI_SSID[0] || cyw43_arch_init()) return 0;   /* no name, or no CYW43 (a Pico without W) */
  cyw43_arch_enable_sta_mode();
  wifi_up = 1;
  join();
  return 1;
}

/* lwIP's flow control: a pbuf that does not fit in the ring is refused (ERR_MEM: lwIP keeps it and offers it
 * again), and the window opens only by what pp_tcp_recv hands out (tcp_recved there); TCP_WND (lwipopts.h)
 * is below the ring's size */
static err_t on_recv(void *arg, struct tcp_pcb *p, struct pbuf *b, err_t err) {
  struct pbuf *q;
  uint16_t i, used = (uint16_t)((ring_in + sizeof ring - ring_out) % sizeof ring);
  (void)arg; (void)p; (void)err;
  if (!b) { closed = 1; return ERR_OK; } /* the other end closed */
  if (b->tot_len > sizeof ring - 1 - used) return ERR_MEM;
  for (q = b; q; q = q->next)
    for (i = 0; i < q->len; i++) {
      ring[ring_in] = ((uint8_t *)q->payload)[i];
      ring_in = (uint16_t)((ring_in + 1) % sizeof ring);
    }
  pbuf_free(b);
  return ERR_OK;
}

static void on_err(void *arg, err_t err) { (void)arg; (void)err; pcb = NULL; closed = 1; }   /* lwIP freed the pcb */
static err_t on_connected(void *arg, struct tcp_pcb *p, err_t err) { (void)arg; (void)p; connected = err == ERR_OK; return ERR_OK; }

static ip_addr_t addr;
static volatile uint8_t resolved;        /* 1 found, 2 not found */
static void on_dns(const char *name, const ip_addr_t *ip, void *arg) {
  (void)name; (void)arg;
  if (ip) { addr = *ip; resolved = 1; } else resolved = 2;
}

static uint8_t wait_for(volatile uint8_t *flag, uint32_t ms) {   /* polls until *flag, the connection's end, or the time is up */
  absolute_time_t end = make_timeout_time_ms(ms);
  while (!*flag && !(flag == &connected && closed) && !time_reached(end)) { cyw43_arch_poll(); sleep_ms(1); }
  return *flag;
}

uint8_t pp_tcp_open(const char *host, uint16_t port) {
  absolute_time_t end;
  pp_tcp_close();
  if (!wifi_up && !pp_tcp_present()) return 0xfa;
  end = make_timeout_time_ms(JOIN_MS);   /* the join: started at net_detect; again after a failed one */
  {
    int s = cyw43_tcpip_link_status(&cyw43_state, CYW43_ITF_STA);
    if (wifi_up != 2 || s == CYW43_LINK_FAIL || s == CYW43_LINK_NONET || s == CYW43_LINK_BADAUTH) join();
  }
  while (cyw43_tcpip_link_status(&cyw43_state, CYW43_ITF_STA) != CYW43_LINK_UP) {
    int s = cyw43_tcpip_link_status(&cyw43_state, CYW43_ITF_STA);
    if (s == CYW43_LINK_FAIL || s == CYW43_LINK_NONET || s == CYW43_LINK_BADAUTH || time_reached(end)) return 0xfa;
    cyw43_arch_poll(); sleep_ms(1);
  }
  resolved = 0;
  switch (dns_gethostbyname(host, &addr, on_dns, NULL)) {
  case ERR_OK: resolved = 1; break;
  case ERR_INPROGRESS: wait_for(&resolved, JOIN_MS); break;
  default: return 0xef;
  }
  if (resolved != 1) return 0xef;        /* as the Spectranet: host not found */
  pcb = tcp_new_ip_type(IP_GET_TYPE(&addr));
  if (!pcb) return 0xfa;
  ring_in = ring_out = 0;
  connected = closed = 0;
  tcp_nagle_disable(pcb);                /* the input lines go at once */
  tcp_recv(pcb, on_recv);
  tcp_err(pcb, on_err);
  if (tcp_connect(pcb, &addr, port, on_connected) != ERR_OK || !wait_for(&connected, CONNECT_MS)) { pp_tcp_close(); return 0xfa; }
  return 0;
}

uint8_t pp_tcp_send(const uint8_t *buf, uint16_t n) {
  absolute_time_t end = make_timeout_time_ms(CONNECT_MS);
  while (n) {
    uint16_t room;
    if (!pcb || closed) return 0xfc;
    room = (uint16_t)tcp_sndbuf(pcb);
    if (room > n) room = n;
    if (room && tcp_write(pcb, buf, room, TCP_WRITE_FLAG_COPY) == ERR_OK) { buf += room; n -= room; continue; }
    tcp_output(pcb);                     /* no room: send what is queued, wait for the ACKs */
    if (time_reached(end)) return 0xfc;
    cyw43_arch_poll(); sleep_ms(1);
  }
  if (pcb) tcp_output(pcb);
  return 0;
}

int16_t pp_tcp_recv(uint8_t *buf, uint16_t max) {
  uint16_t n = 0;
  cyw43_arch_poll();
  while (n < max && ring_out != ring_in) { buf[n++] = ring[ring_out]; ring_out = (uint16_t)((ring_out + 1) % sizeof ring); }
  if (n && pcb) tcp_recved(pcb, n);      /* the window opens by what was taken */
  if (!n && (closed || !pcb)) return -1;
  return (int16_t)n;
}

void pp_tcp_close(void) {
  if (pcb) {
    tcp_arg(pcb, NULL); tcp_recv(pcb, NULL); tcp_err(pcb, NULL);
    if (tcp_close(pcb) != ERR_OK) tcp_abort(pcb);
    pcb = NULL;
  }
  closed = 1;
}
