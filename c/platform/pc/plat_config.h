/* IBM PC, DOS (docs/port-pc.md): an 8086, 16-bit int, little-endian. */
#ifndef PLAT_CONFIG_H
#define PLAT_CONFIG_H
#define PLAT_OWN_HOLD 1         /* input_hold in plat_pc.c: the keys only, not the sticks */
#define PLAT_ROWS 25            /* 25 rows of 8 lines: the 200-line screen */
#define PLAT_JOY_TYPES 2
#define PLAT_HASH_PORTABLE 1    /* the state hash field by field (core/game.c): Watcom pads structures */
#define PLAT_RUNAHEAD 1         /* a frame ahead of the agreed one in a match (docs/rollback-plan.md) */
#define NET_BINARY_INPUT 1      /* input lines as binary messages (the relay's bin=1) */
#define NET_PLATFORM "pc-dos"   /* the relay's statistics: &pf= (docs/net-protocol.md) */
uint32_t pc_ms(void);           /* milliseconds (plat_pc.c): the match's silence (core/netplay.c) */
#define PLAT_CLOCK16 pc_ms()
extern volatile uint16_t pc_tone_ms;   /* plat_pc.c: one tone generator (the speaker, or one FM voice), a new tone cuts */
#define PLAT_TONE_BUSY (pc_tone_ms != 0)
#define PLAT_CLOCK16_10S 10000
#endif
