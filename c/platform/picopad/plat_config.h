/* The Picopad (docs/port-picopad.md): an RP2040 (Cortex-M0+, 32-bit int,
 * little-endian), or the desktop build of the same code (SDL2). */
#ifndef PLAT_CONFIG_H
#define PLAT_CONFIG_H
#define PLAT_ROWS 25            /* 25 rows of 8 lines: 320 x 200 in the LCD's 320 x 240 */
#define PLAT_JOY_TYPES 1        /* no sticks: the buttons are key set A */
#define PLAT_ONE_INPUT 1        /* only key set A (the buttons): no offline deathmatch (core/bomber.c, menu_validate) */
#define PLAT_HASH_PORTABLE 1    /* the state hash field by field (core/game.c): gcc pads the records on ARM */
#define PLAT_RUNAHEAD 1         /* a frame ahead of the agreed one in a match (docs/rollback-plan.md) */
void hw_present(void);          /* (the desktop build; the LCD has it already) */
#define PLAT_SHOW_NOW() hw_present()
#define NET_PLATFORM "picopad"  /* the relay's statistics: &pf= (docs/net-protocol.md) */
uint32_t hw_ms(void);           /* milliseconds (hw.h): the match's silence (core/netplay.c) */
#define PLAT_CLOCK16 ((uint16_t)hw_ms())
#define PLAT_CLOCK16_10S 10000
uint8_t hw_tone_busy(void);     /* one square-wave channel: a new tone cuts the old one */
#define PLAT_TONE_BUSY hw_tone_busy()
void hw_poll(void);             /* in the network's waits (core/netplay.c): the desktop's test hooks (ctl.c) served there */
#define PLAT_TONES_DUE() hw_poll()
#endif
