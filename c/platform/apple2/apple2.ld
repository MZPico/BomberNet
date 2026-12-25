/* The Apple II build's linker script (tools/build_apple2.py), after llvm-mos's
 * apple2 one (a ProDOS SYS file at $2000), moved: hi-res page 1 is at
 * $2000-$3FFF. The boot block (boot.s) loads the program to $4000 and starts
 * it there; it may reach $BEFF (llvm-mos's start-up code writes ProDOS's
 * global page, $BF00-$BFFF, harmlessly: no ProDOS runs). $0A00-$1FFF is not
 * loaded: the screen bytes of every code (.lowbss, 4 KB) and the C stack
 * ($1A00-$1FFF, from $2000 down). $0800-$09FF is the boot block's. The language card's RAM
 * ($D000-$FFFF, bank 2) holds tables and variables: .lcdata, .lcbss. */
__rc0 = 0x00;
INCLUDE imag-regs.ld
ASSERT(__rc31 == 0x1f, "Inconsistent zero page map.")

MEMORY {
    zp : ORIGIN = 0x60, LENGTH = 0xa0
    ram (rw) : ORIGIN = 0x4000, LENGTH = 0x7f00
    low (rw) : ORIGIN = 0x0a00, LENGTH = 0x1000
    lc (rw) : ORIGIN = 0xd000, LENGTH = 0x3000
}

REGION_ALIAS("c_readonly", ram)
REGION_ALIAS("c_writeable", ram)

SECTIONS {
    .sys_entry : { KEEP(*(.sys_entry)) } >ram
    INCLUDE c.ld
    .lowbss (NOLOAD) : { *(.lowbss .lowbss.*) } >low
    /* the language card's RAM, bank 2 ($D000-$DFFF) and $E000-$FFFF: tables the file carries after .data, where
     * .bss comes, copied up before the C runtime zeroes .bss (apple2.s, .init.150); then variables */
    .lcdata : AT(__data_end) { *(.lcdata .lcdata.*) } >lc
    .lcbss (NOLOAD) : { *(.lcbss .lcbss.*) } >lc
}
__lcdata_load = LOADADDR(.lcdata);
__lcdata_size = SIZEOF(.lcdata);
ASSERT(__lcdata_load + SIZEOF(.lcdata) <= 0xbf00, "the language card's tables must load below $BF00")
ASSERT(ADDR(.lcdata) + ((SIZEOF(.lcdata) + 255) & ~255) <= 0x10000, "the copy of whole pages must stay below $10000")
ASSERT(ADDR(.sys_entry) == ORIGIN(ram), "the entry must be at $4000")

__stack = 0x2000;

OUTPUT_FORMAT { TRIM(ram) }
