/* The Apple II's memmove and memset (llvm-mos's are weak) beside apple2.s's
 * memcpy, __memset and memcmp (which poll every page): the vertical blank
 * polled (a2_poll) at the start and every 128 bytes. The game's logic has no other place where the
 * platform runs, and a blank it does not see makes the frame a TV field
 * longer (docs/port-apple2.md, the clock). */
#include <stddef.h>
#include <stdint.h>

void a2_poll(void);

void *memcpy(void *__restrict__ d, const void *__restrict__ s, size_t n);   /* apple2.s, as __memset and memcmp */
void __memset(char *p, char v, size_t n);

__attribute__((no_builtin)) void *memmove(void *d, const void *s, size_t n) {
  uint8_t *a = (uint8_t *)d;
  const uint8_t *b = (const uint8_t *)s;
  if (a <= b || a >= b + n) return memcpy(d, s, n);
  a2_poll();
  while (n) { n--; a[n] = b[n]; if (!((uint8_t)n & 127)) a2_poll(); }
  return d;
}

__attribute__((no_builtin)) void *memset(void *p, int v, size_t n) {
  __memset((char *)p, (char)v, n);
  return p;
}
