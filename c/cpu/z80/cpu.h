/* Z80 assembly versions of shared C, declared for the shared code that calls
 * them (the calling conventions are z88dk's). Each one exists in C as the
 * reference and is used only where plat_config.h asks for it; see
 * docs/portability.md. */
#ifndef CPU_H
#define CPU_H
#include <stdint.h>
/* ASM_ARGS (platform.h) on a function whose arguments assembly reads (here,
 * platform/zx, platform/mz): they are on the stack as sccz80 pushes them,
 * left to right, each in 16 bits. zsdcc pushes right to left, chars in 8
 * bits, unless the function is __smallc. */
#ifdef __SDCC
#define ASM_ARGS __smallc
#endif
uint8_t fast_input(const char *l) __z88dk_fastcall;   /* netline.c, CPU_ASM_NETLINE */
void fmt_input(void);
void dirty_row(void);                                 /* loops.c, for the flushes: HL in, DE and HL out */
#endif
