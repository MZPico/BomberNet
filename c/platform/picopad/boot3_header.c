/* The start of the build for the Picopad's Boot3 loader (PicoLibSDK, Readme
 * "Boot3 loader"; tools/build_picopad.py links it first, at 10008000h): the
 * loader takes the stack pointer and the reset address from a vector table
 * there and looks for "PPAD", the application's length after the header and
 * its CRC32, at word 48. The SDK's own vector table (crt0.S) has its default
 * handlers right after its 48 words, where the header must be, so this is a
 * table of its own: the stack, a reset that goes on to the SDK's reset
 * handler (the second word of its __vectors), a trap for anything else
 * before the SDK's runtime installs its RAM vector table, then the header.
 * The script fills in the length and the CRC after the link. */
#include <stdint.h>

extern uint32_t __StackTop;
void boot3_reset(void);
__asm__(".section .text.boot3_reset, \"ax\"\n"
        ".thumb_func\n.global boot3_reset\n"
        "boot3_reset:\n"
        "  ldr r0, =__vectors\n"          /* the SDK's table: its reset handler, which does the rest */
        "  ldr r1, [r0, #4]\n"
        "  bx r1\n"
        ".ltorg\n");
static void boot3_trap(void) { for (;;) {} }

__attribute__((section(".picopad_vectors"), used))
const uintptr_t picopad_vectors[51] = {
  (uintptr_t)&__StackTop, (uintptr_t)boot3_reset,
  [2 ... 47] = (uintptr_t)boot3_trap,
  0x44415050u, 0x01234567u, 0x89abcdefu,  /* "PPAD", the length and the CRC: placeholders */
};
