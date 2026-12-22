/* The network device in software, for machines without a network card of
 * their own (ZX Spectrum with a socket interface): the same room state,
 * input window and messages as the MZPico firmware (unicard_net.cpp), behind
 * the ten calls of core/netdev.h, over a WebSocket to the relay (ws.c). */
#include <stdint.h>
#include <string.h>
#include "platform.h"
#include "netdev.h"
#include "tcp.h"
#include "ws.h"

#ifndef NET_RELAY_HOST
#define NET_RELAY_HOST "api.mzpico.com"     /* plain ws:// host of mzpico.com */
#define NET_RELAY_PORT 80
#endif
/* The relay: tools/set_relay.py finds the marker in a release file (.tap,
 * .dsk, .cpc, .xex) and rewrites the host and the port, for a relay of
 * one's own (relay/relay.py on a LAN). */
struct relay_cfg { char mark[8]; char host[46]; uint16_t port; };
struct relay_cfg net_relay_cfg = { "BNRELAY", NET_RELAY_HOST, NET_RELAY_PORT };
const char *net_relay_host = net_relay_cfg.host;
uint16_t net_relay_port;         /* 0: net_relay_cfg's */

uint8_t net_device;

/* The input window: the frames kept, from s_next, the first frame not dealt
 * yet. A peer deals at most up to our own last input (s_next - 1 + the delay)
 * and sends its keys the delay ahead of what it deals: up to s_next + 2 x the
 * delay + 1, s_next + 17 at the delay's most (8, NET_DELAY_MAX in game.h).
 * 16 frames were too few for that: at delay 8 a peer 8 frames ahead sent the
 * keys of frame F + 16 before frame F was dealt here, and they took frame F's
 * place (a desync; 0.2.0 to 0.3.1). A power of two (the index is a mask). */
#define WIN 32
#if WIN < 2 * 8 + 2 || (WIN & (WIN - 1))
#error "WIN: a power of two over twice the input delay's most (NET_DELAY_MAX) + 1"
#endif
/* frame in the window: not dealt yet, nor complete already (s_base >= s_next) */
#define IN_WIN(frame) ((frame) >= s_base && (uint16_t)((frame) - s_next) < WIN)
/* one past it (not one already complete): counted, up to 255 */
#define WIN_OVER(frame) do { if ((frame) >= s_base && net_win_over != 0xff) net_win_over++; } while (0)
#ifdef NET_BINARY_INPUT          /* plat_config.h: the input lines as binary messages (the relay's bin=1) */
#define BIN_ARG "&bin=1"
#else
#define BIN_ARG ""
#endif
#if defined(NET_PLATFORM_AT)     /* the "&pf=<id>" a driver wrote at this address (the 128K tape: bank6.c) */
#define PF_ARG ""
#define PF_PUT(p) put_s(p, (const char *)NET_PLATFORM_AT)
#elif defined(NET_PLATFORM)      /* plat_config.h: which machine this is, for the relay's statistics */
#define PF_ARG "&pf=" NET_PLATFORM
#define PF_PUT(p) (p)
#else
#define PF_ARG ""
#define PF_PUT(p) (p)
#endif
/* The longest: /net?game=16974&code=ABCD&bin=1&pf=zx-spectrum-next */
static char path[52];
#define MSGQ 4
#define E_BUILD 6
#define E_NOROOM 8
#define E_NOLINK 9
#define E_PARAM 10
#define E_FULL 11

static uint8_t s_state, s_slot, s_ready, s_err, s_slots, s_full, s_started;
uint8_t s_members;             /* public for tests */
uint8_t s_nbytes;              /* public for the assembly: bytes per slot, base of the window */
static uint16_t s_seed, s_start;
uint16_t s_base;               /* the first frame not complete (every slot's input in) */
uint16_t s_next;               /* the first frame not dealt yet (net_poll gave it out) */
uint8_t net_win_over;          /* inputs refused past the window, up to 255: never at a delay of 8 or less (a test reads it) */
static char s_code[8];
static uint8_t s_settings[16], s_settings_len;
uint8_t have[WIN];
uint8_t data[WIN][NET_SLOTS][NET_BYTES];
static struct { uint8_t from, len, data[32]; } msgq[MSGQ];
static uint8_t mq_head, mq_tail;
static uint8_t pend, pend_done, pend_err;
/* The lobby's heartbeat (IDLE, a message of one byte 80h to the relay, about every 4 s of a quiet lobby,
 * core/bomber.c) is answered by both relays with a pong, which is all a quiet lobby hears. A link that died
 * without an error (a transparent ESP-01, a modem, a packet driver retransmitting) says nothing more, so:
 * the third IDLE since the relay's last line, two heartbeats unanswered, is a link lost (the lobby shows
 * ROOM CLOSED OR CONNECTION LOST; #120). */
uint8_t s_unheard;                      /* IDLEs sent since the relay's last line (public for tests) */
char outbuf[WS_HDR + WS_LINE_MAX];              /* the frame header goes in front (fmt_input: outbuf + 8) */
#define out (outbuf + WS_HDR)

/* ---------------- text helpers ---------------- */

/* value after "name" (key given with its quotes); spaces and the colon are
 * skipped: the reference relay writes "a": 1, the production one "a":1 */
static const char *jfind(const char *l, const char *key) {
  const char *p = strstr(l, key);
  if (!p) return 0;
  p += strlen(key);
  while (*p == ' ' || *p == ':') p++;
  return p;
}

static uint16_t jint(const char *l, const char *key, uint16_t def) {  /* negative -> 0xffff */
  const char *p = jfind(l, key);
  uint16_t v = 0;
  if (!p) return def;
  if (*p == '-') return 0xffff;
  while (*p >= '0' && *p <= '9') v = v * 10 + (uint16_t)(*p++ - '0');
  return v;
}

static uint8_t jstr(const char *l, const char *key, char *dst, uint8_t n) {
  const char *p = jfind(l, key);
  uint8_t i = 0;
  if (p && *p == '"') {
    p++;
    while (*p && *p != '"' && i < n - 1) dst[i++] = *p++;
  }
  dst[i] = 0;
  return i;
}

static uint8_t hexval(char c) {
  if (c >= '0' && c <= '9') return (uint8_t)(c - '0');
  if (c >= 'a' && c <= 'f') return (uint8_t)(c - 'a' + 10);
  if (c >= 'A' && c <= 'F') return (uint8_t)(c - 'A' + 10);
  return 0;
}

static uint8_t hex_decode(const char *h, uint8_t *dst, uint8_t max) {
  uint8_t n = 0;
  while (h[0] && h[1] && n < max) { dst[n++] = (uint8_t)((hexval(h[0]) << 4) | hexval(h[1])); h += 2; }
  return n;
}

static char *put_s(char *p, const char *s) { while (*s) *p++ = *s++; return p; }

static char *put_u(char *p, uint16_t v) {
  static const uint16_t pw[4] = {10000, 1000, 100, 10};
  uint8_t i, d, any = 0;
  for (i = 0; i < 4; i++) {
    d = 0;
    while (v >= pw[i]) { v -= pw[i]; d++; }
    if (d || any) { *p++ = (char)('0' + d); any = 1; }
  }
  *p++ = (char)('0' + v);
  return p;
}

static char *put_hex(char *p, const uint8_t *b, uint8_t n) {
  static const char dg[] = "0123456789abcdef";
  while (n--) { *p++ = dg[*b >> 4]; *p++ = dg[*b & 15]; b++; }
  return p;
}

/* ---------------- state ---------------- */

static void frames_clear(void) {
  s_base = s_next = 0;
  memset(have, 0, sizeof(have));
  memset(data, 0, sizeof(data));
}

static void store_input(uint16_t frame, uint8_t slot, const char *hex) {
  uint8_t i;
  if (slot >= NET_SLOTS) return;
  if (!IN_WIN(frame)) { WIN_OVER(frame); return; }
  i = (uint8_t)frame & (WIN - 1);
  hex_decode(hex, data[i][slot], NET_BYTES);
  have[i] |= (uint8_t)(1 << slot);
}

/* highest frame up to which every frame is complete, 0xffff = none */
static uint16_t avail_frame(void) {
  uint8_t full = s_full ? s_full : (uint8_t)((1 << s_slots) - 1);
  while (s_base != 0xffff && (have[(uint8_t)s_base & (WIN - 1)] & full) == full) {
    have[(uint8_t)s_base & (WIN - 1)] = 0;   /* (its data stays until it is dealt: IN_WIN) */
    s_base++;
  }
  return s_base ? s_base - 1 : 0xffff;
}

/* ---------------- the per-frame path, kept short for the Z80 ----------------
 * Every frame sends one input line and receives one per other device; the
 * generic parser above costs several milliseconds a line on a 3.5 MHz Z80.
 * Input lines are therefore built and read in one pass, on static data. */

#if defined(NET_BINARY_INPUT)              /* the input lines are binary messages: no text */
#elif !defined(CPU_ASM_NETLINE)            /* cpu/z80/netline.c on the Z80 machines */
static const char *fp;
static uint16_t fv;

static uint8_t fnum(void) {                /* next unsigned number after fp -> fv; 0 = none */
  while (*fp && (uint8_t)(*fp - '0') > 9) fp++;
  if (!*fp) return 0;
  fv = 0;
  while ((uint8_t)(*fp - '0') <= 9) fv = (uint16_t)((fv << 3) + (fv << 1) + (uint8_t)(*fp++ - '0'));
  return 1;
}

/* {"op":"input","frame":F,"slot":S,"data":"hex"} (both relays keep this
 * order; spaces allowed). 1 = handled, 0 = let the generic parser try. */
static uint8_t fast_input(const char *l) {
  uint16_t frame;
  uint8_t slot, i, *d, hi;
  fp = l;
  while (*fp && *fp != ':') fp++;           /* after "op" */
  while (*fp == ':' || *fp == ' ' || *fp == '"') fp++;
  if (*fp != 'i') return 0;
  if (!fnum()) return 0;
  frame = fv;
  if (!fnum() || fv >= NET_SLOTS) return 0;
  slot = (uint8_t)fv;
  while (*fp && *fp != ':') fp++;           /* "data" */
  while (*fp == ':' || *fp == ' ' || *fp == '"') fp++;
  if (!IN_WIN(frame)) { WIN_OVER(frame); return 1; }
  i = (uint8_t)frame & (WIN - 1);
  d = data[i][slot];
  for (hi = 0; hi < NET_BYTES && fp[0] && fp[1] && fp[0] != '"'; hi++, fp += 2)
    d[hi] = (uint8_t)((hexval(fp[0]) << 4) | hexval(fp[1]));
  have[i] |= (uint8_t)(1 << slot);
  return 1;
}

/* the input line for frame fi_frame from fi_keys into out */
static uint16_t fi_frame;
static const uint8_t *fi_keys;
static void fmt_input(void) {
  static const char dg[] = "0123456789abcdef";
  char *q;
  uint8_t k;
  strcpy(out, "{\"op\":\"input\",\"frame\":");
  q = put_u(out + strlen(out), fi_frame);
  memcpy(q, ",\"data\":\"", 9); q += 9;
  for (k = 0; k < s_nbytes; k++) { *q++ = dg[fi_keys[k] >> 4]; *q++ = dg[fi_keys[k] & 15]; }
  *q++ = '"'; *q++ = '}'; *q = 0;
}
#else
#include "cpu.h"
uint16_t fi_frame;            /* public: the assembly refers to them */
const uint8_t *fi_keys;
#endif

static void link_lost(void) {
  if (s_state >= NETST_INROOM && s_state != NETST_DROPPED) s_state = NETST_DROPPED;
  s_started = 0;
  if (pend) { pend_err = E_NOLINK; pend_done = 1; }
}

static void handle_line(const char *l) {
  char op[10], hex[34];
  uint16_t v;
#ifndef NET_BINARY_INPUT
  if (fast_input(l)) return;
#endif
  jstr(l, "\"op\"", op, sizeof(op));
  if (!strcmp(op, "input")) {                          /* the frequent one first */
    jstr(l, "\"data\"", hex, sizeof(hex));
    store_input(jint(l, "\"frame\"", 0), (uint8_t)jint(l, "\"slot\"", 0xff), hex);
  } else if (!strcmp(op, "room")) {
    v = jint(l, "\"slot\"", 0xffff);
    jstr(l, "\"code\"", s_code, sizeof(s_code));
    s_slots = (uint8_t)jint(l, "\"slots\"", s_slots);
    s_nbytes = (uint8_t)jint(l, "\"bytes\"", s_nbytes);
    if (s_nbytes > NET_BYTES) s_nbytes = NET_BYTES;
    s_settings_len = jstr(l, "\"settings\"", hex, sizeof(hex)) ? hex_decode(hex, s_settings, 16) : 0;
    if (v >= NET_SLOTS || (jfind(l, "\"spectator\"") && *jfind(l, "\"spectator\"") == 't')) { s_slot = 0xff; s_state = NETST_SPECTATOR; }
    else { s_slot = (uint8_t)v; s_state = NETST_INROOM; }
    s_members = 1; s_ready = 0; s_started = 0; s_full = 0;
    frames_clear();
    if (pend) pend_done = 1;
  } else if (!strcmp(op, "members")) {
    s_members = (uint8_t)jint(l, "\"count\"", s_members);
    s_ready = (uint8_t)jint(l, "\"ready\"", s_ready);
  } else if (!strcmp(op, "start")) {
    s_seed = jint(l, "\"seed\"", 0);
    s_start = jint(l, "\"frame\"", 0);
    s_full = (uint8_t)jint(l, "\"mask\"", (uint16_t)((1 << s_slots) - 1));
    s_started = 1;
    if (s_state != NETST_SPECTATOR) s_state = NETST_RUNNING;
    frames_clear();
    s_base = s_next = s_start;
  } else if (!strcmp(op, "desync")) {
    s_state = NETST_DESYNC;
  } else if (!strcmp(op, "dropped")) {
    s_state = NETST_DROPPED;
    s_started = 0;
  } else if (!strcmp(op, "msg")) {
    if ((uint8_t)(mq_head - mq_tail) < MSGQ) {
      uint8_t i = mq_head & (MSGQ - 1);
      char mh[66];
      jstr(l, "\"data\"", mh, sizeof(mh));
      msgq[i].from = (uint8_t)jint(l, "\"from\"", 0xff);
      msgq[i].len = hex_decode(mh, msgq[i].data, 32);
      mq_head++;
    }
  } else if (!strcmp(op, "error")) {
    s_err = (uint8_t)jint(l, "\"code\"", E_PARAM);
    if (pend) { pend_err = s_err; pend_done = 1; }
  }
}

#ifdef NET_BINARY_INPUT
/* a binary input line: [slot, frame lo, frame hi, keys] */
static void bin_input(const uint8_t *b, uint8_t n) {
  uint16_t frame;
  uint8_t i;
  if (n < 3 || b[0] >= NET_SLOTS) return;
  frame = b[1] | (uint16_t)b[2] << 8;
  if (!IN_WIN(frame)) { WIN_OVER(frame); return; }
  i = (uint8_t)frame & (WIN - 1);
  n -= 3;
  memcpy(data[i][b[0]], b + 3, n < NET_BYTES ? n : NET_BYTES);
  have[i] |= (uint8_t)(1 << b[0]);
}
#endif

/* A JSON line takes 10 to 20 ms on a 3.5 MHz Z80, and the lobby's burst
 * after a match is many: the keys pressed meanwhile are held for the game's
 * next read (input_hold, core/input.c), which a slow lobby loop would miss. */
static void line(const char *l) {
  input_hold();
  s_unheard = 0;                        /* the relay is there (a pong too: handle_line ignores it) */
  handle_line(l);
}

static void pump(void) {
  const char *l;
#ifdef NET_BINARY_INPUT
  while ((l = ws_poll()) != 0)
    if (ws_bin) bin_input((const uint8_t *)l, ws_len);
    else line(l);
#else
  while ((l = ws_poll()) != 0) line(l);
#endif
  if (ws_lost) { ws_lost = 0; link_lost(); }
}

static uint8_t send_line(void) { return ws_send(out); }   /* out has WS_HDR bytes in front */

/* open the room's socket, send the first line (already in out), wait for the reply */
static uint8_t room_request(const char *path) {
  uint16_t t;
  if (!net_device) return E_NOLINK;
  if (!net_relay_port) net_relay_port = net_relay_cfg.port;
  pend = 1; pend_done = 0; pend_err = 0;
  s_state = NETST_READY;
  if (ws_open(net_relay_host, net_relay_port, path) || send_line()) { pend = 0; return E_NOLINK; }
  for (t = 0; t < 500 && !pend_done; t++) {           /* about 10 s */
    pump();
    if (!pend_done) plat_delay();
  }
  pend = 0;
  if (!pend_done) pend_err = E_NOLINK;
  if (pend_err) { ws_close(); s_state = NETST_READY; s_err = pend_err; return pend_err; }
  return 0;
}

/* ---------------- the ten calls ---------------- */

void net_detect(void) {
  net_device = tcp_present() ? NETDEV_NET : NETDEV_NONE;
  s_state = net_device ? NETST_READY : NETST_NOLINK;
}

uint8_t net_status(net_status_t *st) {
  uint16_t av;
  pump();
  av = (s_state == NETST_RUNNING || s_state == NETST_SPECTATOR) ? avail_frame() : 0xffff;
  st->state = net_device ? (s_state == NETST_NOLINK ? NETST_READY : s_state) : NETST_NOLINK;
  st->slot = s_slot; st->members = s_members; st->ready_mask = s_ready; st->rtt = 0;
  st->buffered = (av == 0xffff || av + 1 <= s_start) ? 0 : (uint8_t)(av + 1 - s_start);
  st->msgs = (uint8_t)(mq_head - mq_tail);
  st->last_error = s_err;
  return 0;
}

uint8_t net_create(uint16_t build, uint8_t slots, const uint8_t *settings, uint8_t len, char code[5], uint8_t *slot) {
  char *p;
  uint8_t r;
  if (slots < 1 || slots > NET_SLOTS) return E_PARAM;
  if (len > 16) len = 16;
  p = put_u(put_s(path, "/net?game="), NET_GAME_ID); PF_PUT(put_s(p, "&create=1" BIN_ARG PF_ARG))[0] = 0;
  p = put_u(put_s(out, "{\"op\":\"create\",\"game\":"), NET_GAME_ID);
  p = put_u(put_s(p, ",\"build\":"), build);
  p = put_u(put_s(p, ",\"slots\":"), slots);
  p = put_u(put_s(p, ",\"bytes\":"), NET_BYTES);
  p = put_hex(put_s(p, ",\"settings\":\""), settings, len);
  put_s(p, "\"}")[0] = 0;
  if ((r = room_request(path)) != 0) return r;
  memcpy(code, s_code, 4); code[4] = 0;
  *slot = s_slot;
  return 0;
}

uint8_t net_join(uint16_t build, const char *code, uint8_t *slot, uint8_t *slots, uint8_t *settings, uint8_t *len) {
  char *p;
  uint8_t r;
  p = put_u(put_s(path, "/net?game="), NET_GAME_ID); PF_PUT(put_s(put_s(put_s(p, "&code="), code), BIN_ARG PF_ARG))[0] = 0;
  p = put_u(put_s(out, "{\"op\":\"join\",\"game\":"), NET_GAME_ID);
  p = put_u(put_s(p, ",\"build\":"), build);
  put_s(put_s(put_s(p, ",\"code\":\""), code), "\"}")[0] = 0;
  if ((r = room_request(path)) != 0) return r;
  *slot = s_slot; *slots = s_slots;
  memcpy(settings, s_settings, s_settings_len);
  *len = s_settings_len;
  return 0;
}

uint8_t net_leave(void) {
  if (s_state < NETST_INROOM) return E_NOROOM;
  strcpy(out, "{\"op\":\"leave\"}");
  send_line();
  ws_close();
  s_state = net_device ? NETST_READY : NETST_NOLINK;
  s_started = 0; s_members = 0; s_ready = 0; s_full = 0;
  return 0;
}

uint8_t net_ready(uint8_t ready, uint16_t *seed, uint16_t *start_frame) {
  pump();
  if (s_state != NETST_INROOM && s_state != NETST_RUNNING) return E_NOROOM;
  strcpy(out, ready ? "{\"op\":\"ready\",\"ready\":1}" : "{\"op\":\"ready\",\"ready\":0}");
  send_line();
  pump();
  if (s_started) { *seed = s_seed; *start_frame = s_start; }
  else { *seed = 0xffff; *start_frame = 0xffff; }
  return 0;
}

uint8_t net_send(uint16_t frame, const uint8_t keys[NET_BYTES]) {
  uint8_t i;
  if (s_state != NETST_RUNNING) return E_NOROOM;
  if (IN_WIN(frame)) {                                /* our own input: kept as it is */
    i = (uint8_t)frame & (WIN - 1);
    memcpy(data[i][s_slot], keys, NET_BYTES);
    have[i] |= (uint8_t)(1 << s_slot);
  }
#ifdef NET_BINARY_INPUT
  {                                                   /* [frame lo, frame hi, keys] */
    uint8_t *b = (uint8_t *)out;
    b[0] = (uint8_t)frame; b[1] = (uint8_t)(frame >> 8);
    memcpy(b + 2, keys, s_nbytes);
    return ws_send_bin(b, (uint8_t)(2 + s_nbytes)) ? E_FULL : 0;
  }
#else
  fi_frame = frame; fi_keys = keys;
  fmt_input();
  return send_line() ? E_FULL : 0;
#endif
}

uint8_t net_poll(uint16_t frame, uint16_t *avail, uint8_t keys[NET_SLOTS * NET_BYTES]) {
  uint16_t av;
  uint8_t s, i;
  pump();
  if (s_state != NETST_RUNNING && s_state != NETST_SPECTATOR) return E_NOROOM;
  av = avail_frame();
  *avail = av;
  if (av != 0xffff && frame <= av && frame >= s_next) {   /* (one already dealt: its slot may hold frame + WIN) */
    i = (uint8_t)frame & (WIN - 1);
    /* the frame's slots as they lie, NET_BYTES apart: the seat table
     * addresses the vector as slot * NET_BYTES + local index */
    s = s_slots < NET_SLOTS ? s_slots : NET_SLOTS;
    memcpy(keys, data[i], (uint16_t)s * NET_BYTES);
    memset(keys + (uint16_t)s * NET_BYTES, 0, (uint16_t)(NET_SLOTS - s) * NET_BYTES);
    s_next = frame + 1;                               /* dealt: its slot may take frame + WIN */
  } else memset(keys, 0, NET_SLOTS * NET_BYTES);
  return 0;
}

uint8_t net_hash(uint16_t frame, uint16_t hash) {
  char *p;
  if (s_state != NETST_RUNNING) return E_NOROOM;
  p = put_u(put_s(out, "{\"op\":\"hash\",\"frame\":"), frame);
  put_s(put_u(put_s(p, ",\"hash\":"), hash), "}")[0] = 0;
  send_line();
  return 0;
}

uint8_t net_msg_send(uint8_t to, const uint8_t *d, uint8_t len) {
  char *p;
  if (s_state < NETST_INROOM) return E_NOROOM;
  if (len == 1 && *d == 0x80 && ++s_unheard > 2) link_lost();   /* the lobby's IDLE, unanswered twice (above) */
  if (len > 32) len = 32;
  p = put_s(out, "{\"op\":\"msg\",\"to\":");
  p = to == 0xff ? put_s(p, "-1") : put_u(p, to);
  put_s(put_hex(put_s(p, ",\"data\":\""), d, len), "\"}")[0] = 0;
  send_line();
  return 0;
}

uint8_t net_msg_recv(uint8_t *from, uint8_t *d) {
  uint8_t i, n;
  pump();
  if (mq_head == mq_tail) return 0;
  i = mq_tail & (MSGQ - 1);
  *from = msgq[i].from;
  n = msgq[i].len;
  memcpy(d, msgq[i].data, n);
  mq_tail++;
  return n;
}
