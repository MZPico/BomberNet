/* The browser (docs/port-web.md): WebAssembly from Emscripten, 32-bit int,
 * little-endian. */
#ifndef PLAT_CONFIG_H
#define PLAT_CONFIG_H
#define PLAT_ROWS 25            /* 25 rows of 8 lines: a 320 x 200 canvas */
#define PLAT_JOY_TYPES 2        /* none, a gamepad (the Gamepad API) */
#define PLAT_HASH_PORTABLE 1    /* the state hash field by field (core/game.c) */
#define PLAT_RUNAHEAD 1         /* a frame ahead of the agreed one in a match (docs/rollback-plan.md) */
void web_show(void);            /* the picture to the page now, not at the frame sync (core/netplay.c own_first) */
#define PLAT_SHOW_NOW() web_show()
#define NET_PLATFORM "browser"   /* the relay's statistics: &pf= (docs/net-protocol.md) */
uint16_t web_clock(void);       /* milliseconds (plat_web.c): the match's silence (core/netplay.c) */
#define PLAT_CLOCK16 web_clock()
#define PLAT_CLOCK16_10S 10000
#endif
