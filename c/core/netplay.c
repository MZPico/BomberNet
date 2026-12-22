/* Lockstep network match over the network device (netdev.h). */
#include <stdint.h>
#include <string.h>
#include "game.h"
#ifdef HOST
extern uint16_t host_sim_frame;               /* (core/player.c: the frame a step sound names) */
#include <time.h>
uint16_t host_frame_ms = 60;                  /* (netsim.c sets them) a lockstep step later than this is late (STATS) */
uint16_t host_lost_ms;                        /* the match's silence (PLAT_CLOCK16_10S); 0: none */
static uint16_t host_ms16(void) {
  struct timespec t;
  clock_gettime(CLOCK_MONOTONIC, &t);
  return (uint16_t)(t.tv_sec * 1000 + t.tv_nsec / 1000000);
}
uint16_t host_clock16(void) { return host_lost_ms ? host_ms16() : 0; }
#endif

/* ---------------- lockstep match ---------------- */

uint8_t menu_net = NET_OFF;
uint8_t net_active, net_slot, net_slots, net_waiting, net_abort, net_brk_ok, net_err;
uint8_t net_delay = NET_DELAY_START;
char net_code[5] = "----";
#ifdef PLAT_ASM_PREDICT
#define PRED_VIS                              /* (read by the assembly predict_players: cpu/z80/loops.c) */
#else
#define PRED_VIS static
#endif
PRED_VIS uint16_t net_frame;
uint8_t net_table[MAX_PLAYERS] = {0, 4, 8, 12};   /* default: one player per device */
uint8_t net_total = 2;

/* ---- the input delay adjusted during the match ----
 * Each slot's input carries NET_BYTES bytes, one per local player; there are
 * at most three, so the last byte (ADAPT_BYTE) is never dealt to a player
 * and carries the delay's business instead:
 *  - a joiner: its last window's figures, ADAPT_VALID | waits << 4 |
 *    (margin + 1). The margin is the second fewest frames the others' keys
 *    were early by (avail - frame when it first asks; -1 when it had to
 *    wait, up to 6): one late frame in a window is left out, two count. The
 *    waits are how many of the window's frames it waited in (up to 7);
 *  - the host (slot 0): the room's delay, 1..NET_DELAY_MAX.
 * Every machine sends its own keys net_delay frames ahead and takes the
 * host's figure as soon as it sees it: one frame's keys sent twice to go up,
 * one send left out to go down. Every key carries its frame number, so the
 * lockstep stays exact whenever each machine switches. Older builds send 0
 * and ignore the byte; the host decides from the slots with figures (empty
 * slots send 0 too, and a gone machine's slot carries the marker, 0xFF,
 * which counts as none), and only when there are two or more: with an older
 * joiner in a room of two the delay stays as the lobby set it.
 * The host decides at the end of every window of ADAPT_WINDOW frames
 * (PLAT_NET_NO_ADAPT in plat_config.h: a machine short of memory reports
 * and follows as a joiner, but as the host keeps the lobby's delay):
 *  - up one frame when every machine waited in ADAPT_WAITS or more frames
 *    (a machine faster than the others waits a little every frame whatever
 *    the delay, so only everybody waiting means the delay is short), but
 *    never above the lobby's figure, which counts the polling at both ends
 *    and is pessimistic already: so a match is never slower than the lobby
 *    made it. Losses, and a machine too slow for the pace (a browser that
 *    has just started), make everybody wait whatever the delay, and
 *    climbing on them only adds lag (a lossy test link took it to 8 frames,
 *    480 ms; the play page's slow start from 5 to 6);
 *  - down one frame when the smallest and the largest margin together are
 *    ADAPT_SLACK frames or more, in two windows running (with two machines
 *    their margins add up to 2 x delay - round trip, and one frame less
 *    takes 2 from that; a machine that waited counts -1: counted as 0, a
 *    PC - PC test went down to 1 and both waited at once), and not within
 *    ADAPT_HOLD windows of going up. */
#define ADAPT_BYTE   (NET_BYTES - 1)
#define NET_GONE     0xff             /* the relay's gone marker in every byte of a slot (deal, below) */
#define ADAPT_VALID  0x80
#define ADAPT_WINDOW 32               /* frames, about 2 s */
#define ADAPT_WAITS  6                /* of the window's 32 frames */
#define ADAPT_SLACK  2
#define ADAPT_HOLD   4
#ifdef HOST
void host_dealt(void) __attribute__((weak));   /* an agreed vector dealt (the tests) */
void host_ra_frame(uint16_t frame, uint8_t guessed) __attribute__((weak));   /* a run-ahead frame simulated (netsim.c's guess count) */
#endif
#ifdef PLAT_RUNAHEAD
static void ra_start(void);
static void ra_send(const uint8_t *local);
PRED_VIS uint16_t shown;
#endif
#if defined(OWN_PREDICT) && !defined(PLAT_RUNAHEAD)
uint8_t pred_ring[PRED_WIN][NET_BYTES];
#endif
PRED_VIS uint8_t ahead;                 /* our keys went out up to net_frame + ahead (8-bit: small code on the Z80) */
static uint8_t w_min, w_min2, w_waits;   /* this window: the smallest margin + 1, the second smallest, the frames waited in */
static uint8_t report;                /* our ADAPT_BYTE */
static uint8_t low_windows, hold;     /* host: windows running with room to go down; windows left before it may */
static uint8_t ceiling;               /* host: the lobby's delay, the highest it goes */
#ifdef NET_ADAPT_TRACE
uint8_t net_adapt_seen[NET_SLOTS];    /* tests: the host's last figures per slot (its own in slot 0) */
#endif

/* the window's end: a joiner's figures out, the host's decision (statics and
 * no shifts by a variable: small code on the Z80) */
static void adapt_window(const uint8_t *k) {
  static uint8_t v, lo, hi, busy, n, s;
  v = (uint8_t)(ADAPT_VALID | w_min2 | (w_waits > 7 ? 0x70 : w_waits << 4));   /* our own figures: one late frame left out */
  w_min = w_min2 = 7; w_waits = 0;
  if (net_slot) { report = v; return; }
#ifndef PLAT_NET_NO_ADAPT
  lo = 7; hi = 0; busy = 1; n = 0;
  for (s = 0; s < NET_SLOTS; s++, k += NET_BYTES) {   /* every slot with figures; slot 0 is ours */
    if (s) v = k[ADAPT_BYTE];
#ifdef NET_ADAPT_TRACE
    net_adapt_seen[s] = v;
#endif
    if (!(v & ADAPT_VALID) || v == NET_GONE) continue;   /* an empty slot, an older build, no window yet; gone */
    n++;
    v &= 0x7f;                                      /* waits << 4 | margin + 1 */
    if ((v & 7) < lo) lo = v & 7;
    if ((v & 7) > hi) hi = v & 7;
    if (v < (ADAPT_WAITS << 4)) busy = 0;
  }
  if (n < 2) return;
  if (hold) hold--;
  if (busy) {                                       /* everybody waits: up */
    low_windows = 0;
    if (net_delay < ceiling) { net_delay++; hold = ADAPT_HOLD; }
  } else if ((uint8_t)(lo + hi) >= ADAPT_SLACK + 2 && !hold) {   /* room to spare: down, the second time running */
    if (++low_windows >= 2 && net_delay > NET_DELAY_MIN) { net_delay--; low_windows = 0; }
  } else low_windows = 0;
  report = net_delay;
#endif
}

/* Every 16th poll that found the frame not there yet: the device asked why
 * (desync, dropped, no link), BREAK, and the silence measured. A link that
 * dies without a word (Wi-Fi gone under a modem in passthrough, a cable
 * pulled) leaves the device and the relay waiting for good, every machine of
 * the match with them: no frame for 10 s is the link lost. Nothing in a
 * match waits that long otherwise (the messages between rounds run in
 * lockstep too). The platform's clock (plat_config.h): PLAT_CLOCK16, 16 bits
 * that do not wrap in 10 s, PLAT_CLOCK16_10S ticks in them; or PLAT_CLOCK,
 * 8 bits, PLAT_CLOCK_QUARTER ticks a quarter second, counted to NET_SILENT:
 * all the quarters passed since the last check (a slow device's 16 polls
 * may take seconds; they must stay under the clock's wrap, 256 ticks).
 * Neither: no limit, which a machine must ask for with PLAT_NO_CLOCK (the
 * host programs, the 6502 simulator): else a port without a clock would
 * wait for a dead link for ever. The timer starts with each wait, and again
 * with each agreed frame the run-ahead takes. */
#if !defined(PLAT_CLOCK16) && !defined(PLAT_CLOCK) && !defined(PLAT_NO_CLOCK)
#error "plat_config.h: PLAT_CLOCK16 (with PLAT_CLOCK16_10S) or PLAT_CLOCK (with PLAT_CLOCK_QUARTER), else a match never notices a dead link (the 10 s CONNECTION LOST); PLAT_NO_CLOCK: none, deliberately (docs/portability.md)"
#endif
#if defined(PLAT_CLOCK16) && !defined(PLAT_CLOCK16_10S)
#error "plat_config.h: PLAT_CLOCK16 needs PLAT_CLOCK16_10S, its ticks in 10 s"
#endif
#if defined(PLAT_CLOCK) && !defined(PLAT_CLOCK16) && !defined(PLAT_CLOCK_QUARTER)
#error "plat_config.h: PLAT_CLOCK needs PLAT_CLOCK_QUARTER, its ticks in a quarter second"
#endif
#if defined(PLAT_CLOCK16)
static uint16_t w_tick;
#define WAIT_START() (w_tick = (uint16_t)(PLAT_CLOCK16))
#elif defined(PLAT_CLOCK)
#define NET_SILENT 40
static uint8_t w_tick, w_quarters;
#define WAIT_START() (w_tick = (uint8_t)(PLAT_CLOCK), w_quarters = 0)
#else
#define WAIT_START() ((void)0)
#endif
/* The match's figures for the relay (STATS, docs/net-protocol.md "Diagnostics"): read by nobody here,
 * never in the simulation. Per step (a lockstep step or a run-ahead frame): late, its start more than a
 * game frame (60 ms) after the last one's, by the clock (a run-ahead machine: plat_frame_idle 0, the frame
 * sync's own word); the time from its start through its sends and polls (the network's part of the frame,
 * its waits among them): the longest and the sum; waited, the steps whose input was not there at the first
 * poll. In clock ticks, ST_10S of them in 10 s. An 8-bit clock is summed into 16 bits at each look (the
 * waits look at every poll: under its wrap). */
#ifdef NET_STATS
static struct {                               /* STATS from its byte 2 on, as it goes (16 bits: low byte first) */
  uint16_t steps, late, waited, net_max, net_sum, ticks, guessed;
  uint8_t delay, lead, winover;
} ns;
static uint16_t st_now, st_prev, st_cur;      /* the clock now, at the step's start (the run-ahead: at its polls'
                                                 going on), the step's network time */
#define ST_POLL()
#if defined(PLAT_NET_STATS_NOCLOCK)           /* (plat_config.h: no room for the times: none, ticks 0) */
#define ST_CLOCK() ((void)0)
#define ST_10S 0
#define ST_LATE_TICKS 0xffff
#elif defined(HOST)                             /* (the tests: milliseconds; the late frame after host_frame_ms) */
#define ST_CLOCK() (st_now = host_ms16())
#define ST_10S 10000
#define ST_LATE_TICKS host_frame_ms
#elif defined(PLAT_CLOCK16)
#define ST_CLOCK() (st_now = (uint16_t)(PLAT_CLOCK16))
#define ST_10S PLAT_CLOCK16_10S
#define ST_LATE_TICKS ((PLAT_CLOCK16_10S * 3 + 499) / 500)   /* 60 ms, a tick up */
#elif defined(PLAT_CLOCK)
static uint8_t st_t8;
NOINLINE static void st_clock(void) {
  uint8_t c = (uint8_t)(PLAT_CLOCK);
  st_now += (uint8_t)(c - st_t8);
  st_t8 = c;
}
#define ST_CLOCK() st_clock()
#undef ST_POLL
#define ST_POLL() st_clock()
#define ST_10S (PLAT_CLOCK_QUARTER * 40)
#define ST_LATE_TICKS ((PLAT_CLOCK_QUARTER + 3) >> 2)   /* 60 ms, a tick up */
#else
#define ST_CLOCK() ((void)0)
#define ST_10S 0
#define ST_LATE_TICKS 0xffff
#endif

NOINLINE static void st_begin(void) {                  /* a step's start */
  ST_CLOCK();
#ifdef PLAT_RUNAHEAD
  if (!plat_frame_idle) ns.late++;
#else
  if ((uint16_t)(st_now - st_prev) > ST_LATE_TICKS) ns.late++;
#endif
  st_prev = st_now;
  st_cur = 0;
}

NOINLINE static void st_end(void) {                    /* after its sends and polls (the run-ahead: st_seg's too) */
  ST_CLOCK();
  st_cur += st_now - st_prev;
  if (st_cur > ns.net_max) ns.net_max = st_cur;
#ifdef PLAT_RUNAHEAD                          /* (a fast clock: at its most 0xFFFF; the others' ticks wrap at */
  if ((ns.net_sum += st_cur) < st_cur) ns.net_sum = 0xffff;   /* 18 min or more, which no match nears) */
#else
  ns.net_sum += st_cur;
#endif
}

/* STATS: [86h] 1, then steps (agreed), late, waited, the network's longest and sum, ticks in 10 s, the
 * run-ahead's guessed frames (16 bits each, low byte first), the delay at the end, the run-ahead's largest
 * lead, the device's inputs refused past its window */
uint8_t net_stats_put(uint8_t *m) {
  ns.steps = net_frame;
  ns.ticks = ST_10S;
  ns.delay = net_delay;
  ns.winover = net_win_over;
  m[1] = 1;                                   /* (the layout's version) */
#if defined(__BYTE_ORDER__) && __BYTE_ORDER__ == __ORDER_BIG_ENDIAN__   /* (the 68000) */
  {
    uint8_t i;
    for (i = 0; i < 7; i++) { m[2 + 2 * i] = (uint8_t)(&ns.steps)[i]; m[3 + 2 * i] = (uint8_t)((&ns.steps)[i] >> 8); }
    m[16] = ns.delay; m[17] = ns.lead; m[18] = ns.winover;
  }
#else
  memcpy(m + 2, &ns, 17);
#endif
  return 19;
}
#define ST_BEGIN() st_begin()
#define ST_END() st_end()
#ifdef PLAT_RUNAHEAD                          /* (an agreed frame's simulation is not the network's) */
#define ST_SEG() (ST_CLOCK(), st_cur += st_now - st_prev)
#define ST_RESUME() (ST_CLOCK(), st_prev = st_now)
#endif
#define ST_WAITED() (ns.waited++)
#else
#define ST_BEGIN()
#define ST_END()
#define ST_SEG()
#define ST_RESUME()
#define ST_POLL()
#define ST_WAITED()
#endif

static void wait_check(void) {
  static net_status_t st;
  if (net_status(&st) == 0) {
    net_err = st.last_error;              /* (for the BYE: the device's last error) */
    if (st.state == NETST_DESYNC || st.state == NETST_DROPPED || st.state == NETST_NOLINK || st.state == NETST_INROOM) {
      net_abort = st.state ? st.state : NET_ABORT_LOST;   /* (in the room again: the relay ended the match) */
      return;
    }
  }
  if (plat_break() && net_brk_ok) net_abort = NET_ABORT_BREAK;   /* BREAK (released once since the start): give up */
#if defined(PLAT_CLOCK16)
  else if ((uint16_t)((uint16_t)(PLAT_CLOCK16) - w_tick) >= PLAT_CLOCK16_10S) net_abort = NET_ABORT_LOST;   /* CONNECTION LOST */
#elif defined(PLAT_CLOCK)
  else {
    while ((uint8_t)((uint8_t)(PLAT_CLOCK) - w_tick) >= PLAT_CLOCK_QUARTER) { w_tick += PLAT_CLOCK_QUARTER; w_quarters++; }
    if (w_quarters >= NET_SILENT) net_abort = NET_ABORT_LOST;    /* CONNECTION LOST */
  }
#endif
}

/* a failed NET command: ask the device why (desync / dropped; in the room
 * again: the relay ended the match, which is not a lost link) */
static void net_fail(uint8_t r) {
  net_status_t st;
  net_abort = NET_ABORT_FAIL;
  net_err = r;
  if (net_status(&st) == 0 && (st.state == NETST_DESYNC || st.state == NETST_DROPPED || st.state == NETST_INROOM)) net_abort = st.state;
}

void net_match_start(void) {
  uint8_t f;
  static const uint8_t none[NET_BYTES] = {0, 0, 0, 0};
  net_frame = 0;
  net_waiting = 0;
  net_abort = net_err = 0;
  net_active = 1;
  for (f = 0; f < net_delay; f++) net_send(f, none);   /* nobody moves in the first steps */
#ifdef NET_STATS
  memset(&ns, 0, sizeof(ns));
  ST_CLOCK();
  st_prev = st_now;
#endif
#if defined(OWN_PREDICT) && !defined(PLAT_RUNAHEAD)
  memset(pred_ring, 0, sizeof(pred_ring));
#endif
  ahead = (uint8_t)(net_delay - 1);
  w_min = w_min2 = 7; w_waits = 0; low_windows = 0; hold = 1;   /* the first window is the start's */
#ifndef PLAT_NET_NO_ADAPT
  ceiling = net_delay;
#endif
  report = net_slot == 0 ? net_delay : 0;
#ifdef PLAT_RUNAHEAD
  ra_start();
#endif
}

/* The vector out by the seat table: player i gets the byte of local player
 * net_table[i] & 3 of slot net_table[i] >> 2. agreed: an agreed frame. In
 * those, the gone marker (docs/net-protocol.md: the relay fills a lost or
 * forfeiting machine's slot with 0xFF bytes, from the frame after its last
 * input on; a slot's last byte is never 0xFF otherwise) takes the slot's
 * players out on every machine in the same frame: each one dies, without
 * kill credit, with no lives left (players_stage_reset then removes it,
 * also from a deathmatch), and gets no keys from then on. input =
 * INPUT_NONE marks it: in the record, so hashed and in the run-ahead
 * snapshot. Never from a guessed frame: there the other slots' bytes are
 * all 0 (the guess presses nothing), and the mark set in an agreed frame
 * before covers the guesses after it. */
static void deal(const uint8_t *keys, uint8_t agreed) {
  static player_t *p;                             /* statics: smaller code on the Z80 */
  static uint8_t i, t;
  for (i = 0, p = players; i < MAX_PLAYERS; i++, p++) {
    t = net_table[i];
    if (net_abort || i >= net_total || t == 0xff || !p->active) { p->keys = 0; continue; }
    if (agreed && keys[t | ADAPT_BYTE] == NET_GONE && p->input != INPUT_NONE) {   /* (t | 3: the slot's last byte) */
      p->input = INPUT_NONE;
      p->lives = 0;
      if (p->state < P_DYING) p->state = P_DYING;  /* (an alive player's death_tick is 0) */
    }
    p->keys = p->input == INPUT_NONE ? 0 : keys[t];
  }
#ifdef HOST
  if (agreed && host_dealt) host_dealt();         /* (a test's hook: netsim.c's G lines) */
#endif
}

/* Send the local players' keys for step N+net_delay (one byte per local
 * player; the last byte the delay's, above), wait for the vector of step N
 * and deal it out by the seat table. */
void net_lockstep_poll(void) {
  static uint16_t avail;                          /* statics: smaller code and stack on the Z80 (never re-entered) */
  static uint8_t keys[NET_SLOTS * NET_BYTES], local[NET_BYTES], i, tries;
  tries = 0;
  WAIT_START();
  if (net_abort) { for (i = 0; i < MAX_PLAYERS; i++) players[i].keys = 0; return; }
  ST_BEGIN();
  for (i = 0; i < ADAPT_BYTE; i++) local[i] = i < menu_local ? input_read(menu_inputs[i]) : 0;
  local[ADAPT_BYTE] = report;
#ifdef PLAT_RUNAHEAD
  ra_send(local);                                 /* (a run-ahead machine in a round's box: its own count of what went out) */
#else
  while (ahead < net_delay) {                     /* one frame, two going up, none going down */
    ahead++;                                      /* (not net_frame + ++ahead: the sccz80 build reads that as net_frame++ + ahead) */
#ifdef OWN_PREDICT
    memcpy(pred_ring[(uint8_t)(net_frame + ahead) & (PRED_WIN - 1)], local, NET_BYTES);
#endif
    if ((i = net_send(net_frame + ahead, local)) != 0) { net_fail(i); break; }
  }
#endif
  while (!net_abort) {
    PLAT_TONES_DUE();                             /* (a tone sounded before the wait, the step the prediction took:
                                                     ends in its time, not after the late input; platform.h) */
    if ((i = net_poll(net_frame, &avail, keys)) != 0) { net_fail(i); break; }
    if (avail != 0xffff && avail >= net_frame) {
      if (!tries) {                               /* in time: frames early + 1 (the low bytes do: under 16 apart) */
        i = (uint8_t)((uint8_t)avail - (uint8_t)net_frame + 1);
        if (i < w_min) { w_min2 = w_min; w_min = i; }
        else if (i < w_min2) w_min2 = i;
      }
      break;
    }
    if (!tries) { w_min2 = w_min; w_min = 0; w_waits++; ST_WAITED(); }   /* it waits */
    ST_POLL();
    if (++tries > 4) {
      net_waiting = 1;
      if ((tries & 15) == 0) wait_check();
    }
  }
  ST_END();
  deal(keys, 1);
#ifdef HOST
  host_sim_frame = net_frame;                     /* (core/player.c: the frame a step sound names) */
#endif
  if (!net_abort) {
    net_waiting = 0;
    i = keys[ADAPT_BYTE];                         /* the host's delay (slot 0's last byte; 0 from an older host) */
    if (net_slot && i && i <= NET_DELAY_MAX) net_delay = i;   /* (the host gone: 0xFF, ignored) */
    if (((uint8_t)net_frame & (ADAPT_WINDOW - 1)) == ADAPT_WINDOW - 1) adapt_window(keys);
  }
  net_frame++;
  ahead--;
#ifdef PLAT_RUNAHEAD
  shown = (uint16_t)(net_frame - 1);              /* the run-ahead goes on from the frame this one deals */
#endif
}

#ifdef PLAT_RUNAHEAD
/* ---- run-ahead (docs/rollback-plan.md): this machine shows a frame ahead
 * of the agreed one. net_frame is the next agreed frame to simulate; the
 * screen shows `shown`. Every step: our keys out for net_frame + net_delay
 * as the lockstep sends them; back to the snapshot of the agreed state
 * when the live one is a guess; the agreed frames that have arrived, up
 * to the one to show (quiet but the last); then the rest guessed: our own
 * keys as sent, no key at all for the others (their players stand until
 * their keys arrive and then catch up: never shown past a stop or before
 * a turn and stepped back, as the last direction guessed did). A guess is
 * never acted on: a guessed frame that ends the round is dropped and the
 * agreed state kept. The lead is allowed by the frame's measured idle
 * (plat_frame_idle): one more guessed frame when RUNAHEAD_IDLE_MIN ms were
 * left, one fewer after a late frame, then RUNAHEAD_HOLD frames before
 * trying again; never more than the delay (the keys are known that far),
 * nor than net_runahead_cap (a switch). An XT at 4.77 MHz never leaves 0. */
uint8_t net_runahead_cap = NET_DELAY_MAX;
#define RUNAHEAD_IDLE_MIN 12
#define RUNAHEAD_HOLD 32
#define OWN_WIN 16                            /* our input lines kept by frame & 15 (the device gives a frame back only complete) */
PRED_VIS uint16_t sent_to;
#ifdef OWN_PREDICT
PRED_VIS uint8_t ra_dropped;
#endif
uint8_t own_keys[OWN_WIN][NET_BYTES];
static uint8_t lead_max, ra_hold;
uint16_t heard_to;                            /* the newest frame played aloud: a frame up to it is played again quiet,
                                                 no sound twice (a guess dropped at the round's end takes the picture
                                                 back to the agreed frame, as many frames as the lead was); the
                                                 prediction counts no step of a frame up to it (core/player.c) */
#ifdef HOST
unsigned long host_ra_reloud, host_ra_deep_drops;   /* (netsim.c's S line) frames played aloud again; drops of 2 frames or more */
static uint16_t host_loud_to;
static uint8_t host_loud_any;
static void host_loud(uint16_t f) {
  if (host_loud_any && (int16_t)(f - host_loud_to) <= 0) host_ra_reloud++;
  else { host_loud_to = f; host_loud_any = 1; }
}
#define HOST_LOUD(f) do { if (!sim_quiet) host_loud(f); } while (0)
#else
#define HOST_LOUD(f)
#endif
static uint8_t draw_keep[SCREEN_CELLS];       /* the picture before a guessed frame, kept when that frame is dropped */

static void ra_start(void) {
  sent_to = (uint16_t)(net_delay - 1);

  shown = 0xffff;
  lead_max = ra_hold = 0;
  heard_to = shown;                           /* (none yet) */
#ifdef HOST
  host_loud_any = 0;
#endif
  memset(own_keys, 0, sizeof(own_keys));
  sim_quiet = sim_guessed = 0;
}

/* our keys out up to net_frame + net_delay: one frame's keys twice to go up,
 * none to go down. Also for net_lockstep_poll, which a run-ahead machine
 * runs in a round's box (show_message): its sends and the run-ahead's are
 * one count, and the run-ahead takes up after the box from the frame the
 * box dealt last (shown). Counted apart, the run-ahead's frames after a
 * catch-up of two were missing from the box's sends, and every machine
 * waited for them for good (a match void after 60 s without input). */
static void ra_send(const uint8_t *local) {
  uint8_t r;
  while (sent_to < (uint16_t)(net_frame + net_delay)) {
    sent_to++;
    memcpy(own_keys[sent_to & (OWN_WIN - 1)], local, NET_BYTES);
    if ((r = net_send(sent_to, local)) != 0) { net_fail(r); return; }
  }
}

uint8_t net_runahead_lead(void) { return (uint8_t)(shown + 1 - net_frame); }

uint8_t net_runahead_step(void) {
  static uint8_t keys[NET_SLOTS * NET_BYTES], local[NET_BYTES];
  uint16_t avail, target, f;
  uint8_t i, tries, noted, cap;
  if (net_abort) {                                /* the match is over: the agreed state on the screen */
    if (sim_guessed) { snap_restore(); sim_guessed = 0; }
    for (i = 0; i < MAX_PLAYERS; i++) players[i].keys = 0;
    return 1;
  }
  ST_BEGIN();
  if (plat_frame_idle == 0) { if (lead_max) lead_max--; ra_hold = RUNAHEAD_HOLD; }
  else if (ra_hold) ra_hold--;
  else if (plat_frame_idle >= RUNAHEAD_IDLE_MIN && lead_max < NET_DELAY_MAX) lead_max++;
  for (i = 0; i < ADAPT_BYTE; i++) local[i] = i < menu_local ? input_read(menu_inputs[i]) : 0;
  local[ADAPT_BYTE] = report;
  ra_send(local);
  target = (uint16_t)(shown + 1);
  if (sim_guessed) { snap_restore(); sim_guessed = 0; }
  tries = 0; noted = 0;
  WAIT_START();
  cap = lead_max < net_runahead_cap ? lead_max : net_runahead_cap;
  if (cap > net_delay) cap = net_delay;
  while (!net_abort && net_frame <= target) {           /* the agreed frames */
    PLAT_TONES_DUE();                             /* (as the lockstep's wait) */
    if ((i = net_poll(net_frame, &avail, keys)) != 0) { net_fail(i); break; }
    if (avail != 0xffff && avail >= net_frame) {
      if (!noted) {                               /* in time: frames early + 1, for the delay's adjustment */
        noted = 1;
        i = (uint8_t)((uint8_t)avail - (uint8_t)net_frame + 1);
        if (i < w_min) { w_min2 = w_min; w_min = i; }
        else if (i < w_min2) w_min2 = i;
      }
      ST_SEG();
      deal(keys, 1);                              /* (an agreed frame: the gone marker counts) */
#ifdef HOST
      host_sim_frame = net_frame;
#endif
      sim_quiet = net_frame != target || (int16_t)(net_frame - heard_to) <= 0;
      if (!sim_quiet) heard_to = net_frame;
      HOST_LOUD(net_frame);
      sim_frame_begin();
      frame_logic(0);
#ifdef HOST
      if (host_ra_frame) host_ra_frame(net_frame, 0);
#endif
      i = keys[ADAPT_BYTE];                       /* the host's delay */
      if (net_slot && i && i <= NET_DELAY_MAX) net_delay = i;
      if (((uint8_t)net_frame & (ADAPT_WINDOW - 1)) == ADAPT_WINDOW - 1) adapt_window(keys);
      net_frame++;
      WAIT_START();                               /* an agreed frame: the silence starts again */
      ST_RESUME();
      if (frame_ends()) { target = (uint16_t)(net_frame - 1); break; }   /* the round's end is this frame's: the lockstep
                                                                            machines stop here too, no frame past it */
      continue;
    }
    if (!noted) { noted = 1; w_min2 = w_min; w_min = 0; w_waits++; ST_WAITED(); }   /* late: counted as a wait, guessed or not */
    ST_POLL();
    if ((uint16_t)(target - net_frame + 1) <= cap) break;            /* the rest guessed */
    if (++tries > 4) {                            /* waits, as the lockstep */
      net_waiting = 1;
      if ((tries & 15) == 0) wait_check();
    }
  }
  sim_quiet = 0;
  ST_END();
  if (net_abort) { for (i = 0; i < MAX_PLAYERS; i++) players[i].keys = 0; return 1; }
  net_waiting = 0;
  if (net_frame <= target) {                      /* the guessed frames */
#ifdef NET_STATS
    i = (uint8_t)(target - net_frame + 1);        /* (the lead: frames guessed) */
    if (i > ns.lead) ns.lead = i;
    if (ns.guessed < 0xff00) ns.guessed += i;
#endif
    snap_save(); sim_guessed = 1;
    memset(keys, 0, sizeof(keys));                /* the others: no key */
    for (f = net_frame; f <= target; f++) {
      memcpy(keys + net_slot * NET_BYTES, own_keys[f & (OWN_WIN - 1)], NET_BYTES);
      memcpy(draw_keep, draw_buf, SCREEN_CELLS);
      deal(keys, 0);                              /* (a guess: no gone marker from it) */
#ifdef HOST
      host_sim_frame = f;
#endif
      sim_quiet = f != target || (int16_t)(f - heard_to) <= 0;
      if (!sim_quiet) heard_to = f;
      HOST_LOUD(f);
      sim_frame_begin();
      frame_logic(1);
      if (frame_ends()) {                         /* not from a guess: the agreed state back, the previous picture kept */
        snap_restore(); sim_guessed = 0;
        memcpy(draw_buf, draw_keep, SCREEN_CELLS);
#ifdef HOST
        if ((int16_t)(shown - (uint16_t)(net_frame - 1)) >= 2) host_ra_deep_drops++;
#endif
#ifdef OWN_PREDICT
        ra_dropped = 1;                           /* (draw_player's cells are the dropped frame's: no prediction
                                                     on this picture; net_predict clears it) */
#endif
        target = (uint16_t)(net_frame - 1);
        break;
      }
#ifdef HOST
      if (f == target && host_ra_frame) host_ra_frame(f, 1);
#endif
    }
    sim_quiet = 0;
  }
  shown = target;
  return 1;
}
#endif

#if defined(OWN_PREDICT) && !defined(PLAT_ASM_PREDICT)   /* (the assembly does the same in 8 bits) */
/* the frames sent past the one shown: none when the picture is already at
 * or past them (a guess ahead, then the delay lowered: sent_to stands still
 * while shown goes on), at most the key ring's */
uint8_t pred_span(uint16_t to, uint16_t at) {
  int16_t n = (int16_t)(uint16_t)(to - at);
  return n <= 0 ? 0 : n > PRED_WIN ? PRED_WIN : (uint8_t)n;
}
#endif

#if defined(OWN_PREDICT) && defined(HOST)
#include <stdio.h>
/* the host tests (sim.c SIM_PREDSPAN; netsim.c NETSIM_PREDSPAN, a run-ahead build, tools/lobby_test.py
 * predspan): pred_span, the frames a run-ahead machine predicts past the one it shows, at its edges: the picture past what was sent (a guess ahead, then the delay lowered) gives 0,
 * never 255 steps; at most the key ring; across the frame counter's wrap */
int host_predspan_test(void) {
  static const uint16_t c[][3] = {{103, 100, 3}, {103, 103, 0}, {102, 103, 0}, {100, 110, 0}, {150, 100, PRED_WIN},
                                  {2, 0xfffe, 4}, {0xfffe, 2, 0}, {1, 0, 1}};
  unsigned i, bad = 0;
  for (i = 0; i < sizeof c / sizeof c[0]; i++)
    if (pred_span(c[i][0], c[i][1]) != c[i][2]) {
      printf("predspan: sent to %u, shown %u: %u, not %u\n", c[i][0], c[i][1], pred_span(c[i][0], c[i][1]), c[i][2]);
      bad++;
    }
  printf("predspan: %u cases, %u wrong\n", (unsigned)(sizeof c / sizeof c[0]), bad);
  return bad ? 1 : 0;
}
#endif

#if defined(OWN_PREDICT) && !defined(PLAT_ASM_PREDICT)
#ifdef PLAT_RUNAHEAD
void net_predict(void) {                          /* past the frame shown, what we sent */
  uint8_t d = ra_dropped;
  ra_dropped = 0;
  if (net_abort || d) return;
  pred_from = (uint8_t)(shown + 1); pred_n = pred_span(sent_to, shown);
  predict_players();
}
#else
void net_predict(void) {                          /* net_frame .. net_frame + ahead: sent, not agreed */
  if (net_abort) return;
  pred_from = (uint8_t)net_frame; pred_n = (uint8_t)(ahead + 1);
  predict_players();
}
#endif
#endif

