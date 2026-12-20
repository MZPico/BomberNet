/* Atari ST (docs/port-atari-st.md): a 68000, big-endian, structures padded. */
#ifndef PLAT_CONFIG_H
#define PLAT_CONFIG_H
#define PLAT_ROWS 25            /* 25 rows of 8 lines: the 200-line low-resolution screen */
#define PLAT_JOY_TYPES 2
#define PLAT_HASH_PORTABLE 1    /* the state hash field by field (core/game.c): the 68000 is big-endian */
#define PLAT_RUNAHEAD 1         /* a frame ahead of the agreed one in a match (docs/rollback-plan.md) */
#define NET_BINARY_INPUT 1      /* input lines as binary messages (the relay's bin=1) */
#define NET_PLATFORM "atari-st"   /* the relay's statistics: &pf= (docs/net-protocol.md) */
#define PLAT_CLOCK16 (*(volatile uint32_t *)0x466)   /* frclock, TV frames: the match's silence (core/netplay.c) */
extern uint8_t hz60;            /* 60 Hz (plat_st.c) */
#define PLAT_CLOCK16_10S (hz60 ? 600 : 500)
extern volatile uint16_t st_tone_q;   /* plat_st.c: the tone's frames left (one channel, a new tone cuts) */
#define PLAT_TONE_BUSY (st_tone_q != 0)
#endif
