/* The C64 build's linker script (tools/build_c64.py): llvm-mos's own
 * (link.ld) and one section more, the character set. It is used only once,
 * at the start, where c64.s copies it to $F000 (the RAM under the KERNAL:
 * VIC bank 3), so the file carries it over the variables: it loads after
 * .data, where .bss comes, and is copied before the C runtime zeroes .bss
 * (c64.s, .init.150: after the soft stack's setup, .init.100, before the
 * zeroing, .init.200). Its 2 KB are the variables' then. */
INCLUDE link.ld

MEMORY { charset : ORIGIN = 0xF000, LENGTH = 0x800 }

SECTIONS {
    .c64_font : AT(__data_end) { KEEP(*(.c64_font)) } >charset
}
__c64_font_load = LOADADDR(.c64_font);
/* The network's receive ring (c64.s eng_rx: 2 KB from a page's start, never zeroed: its head and tail are) has its
 * place by address, C700h-CEFFh, under the soft stack's page (CF00h-CFFFh; tools/check_sizes.py). Among the
 * variables its alignment cost up to 255 bytes before it and as many before the variables. */
eng_rx = 0xC700;
ASSERT(__heap_start <= eng_rx, "the variables reach the network's receive ring (C700h)")
ASSERT(SIZEOF(.c64_font) == 2048, "the character set is 2048 bytes")
ASSERT(__c64_font_load + SIZEOF(.c64_font) <= 0xD000, "the character set must load below the I/O ($D000)")
