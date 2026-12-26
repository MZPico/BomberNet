/* The Apple II build's linker script (tools/build_apple2.py), after llvm-mos's
 * apple2 one (a ProDOS SYS file at $2000), moved: hi-res page 1 is at
 * $2000-$3FFF. The boot block (boot.s) loads the program to $4000 and starts
 * it there; it may reach $BEFF (llvm-mos's start-up code writes ProDOS's
 * global page, $BF00-$BFFF, harmlessly: no ProDOS runs). $0A00-$1FFF holds
 * the screen bytes of every code (.lowbss, 4 KB; 2.5 KB in the network build)
 * and the C stack (512 bytes from $2000 down) once the staged segments below
 * are copied up. $0800-$09FF is the boot block's while it loads.
 *
 * The language card's 16 KB (no ROM runs but around SmartPort calls):
 *   bank 1 $D000-$DFFF  the glyphs and the code tables (.lc1data), the
 *                       expansion tables (.lc1bss): switched in only while a
 *                       cell is made or drawn (plat_apple2.c)
 *   bank 2 $D000-$DFFF  the network code of net_ws.o and net_tcp.o (.lc2text)
 *   $E000-$FFF9         the network code of net_netdev_soft.o (.lcetext); the
 *                       colours drawn a cell (.lcebss)
 * The boot block loads their bytes where the program copies them from before
 * the C runtime zeroes .bss (apple2.s, .init.150), all below $4000 (the screen
 * bytes' place and the screen, made later): .lc1data from $0A00, .lcetext from
 * $1500, .lc2text from $2E00.
 * Some variables are out of main RAM, by their sections' names: $0200-$03CF,
 * $0800-$09FF (after the boot), $1A00-$1DFF (the C stack has 512 bytes above),
 * $E000 (beside the network code); plat_init zeroes them. */
__rc0 = 0x00;
INCLUDE imag-regs.ld
ASSERT(__rc31 == 0x1f, "Inconsistent zero page map.")

MEMORY {
    zp : ORIGIN = 0x60, LENGTH = 0xa0
    ram (rw) : ORIGIN = 0x4000, LENGTH = 0x7f00
    low (rw) : ORIGIN = 0x0a00, LENGTH = 0x1000
    low2 (rw) : ORIGIN = 0x1a00, LENGTH = 0x400
    page2 (rw) : ORIGIN = 0x0200, LENGTH = 0x1d0
    bootpg (rw) : ORIGIN = 0x0800, LENGTH = 0x200
    lowfree (rw) : ORIGIN = 0x1400, LENGTH = 0x600   /* the network build's: its screen bytes take 2.5 KB */
    text1 (rw) : ORIGIN = 0x0400, LENGTH = 0x78      /* text page 1 between its screen holes ($x78-$x7F, $xF8-$xFF: */
    text2 (rw) : ORIGIN = 0x0480, LENGTH = 0x78      /* the slot firmware's, the FujiNet's too); hi-res shows */
    text3 (rw) : ORIGIN = 0x0500, LENGTH = 0x78
    text4 (rw) : ORIGIN = 0x0580, LENGTH = 0x78
    lc1 (rw) : ORIGIN = 0xd000, LENGTH = 0x1000
    lc2 (rwx) : ORIGIN = 0xd000, LENGTH = 0x1000
    lce (rwx) : ORIGIN = 0xe000, LENGTH = 0x1ffa
    stage1 (rw) : ORIGIN = 0x0a00, LENGTH = 0x0b00
    stagee (rw) : ORIGIN = 0x1500, LENGTH = 0x1900
    stage2 (rw) : ORIGIN = 0x2e00, LENGTH = 0x1200
}

REGION_ALIAS("c_readonly", ram)
REGION_ALIAS("c_writeable", ram)

SECTIONS {
    .sys_entry : { KEEP(*(.sys_entry)) } >ram
    /* before c.ld's .bss and .text, which would take these */
    .low2bss (NOLOAD) : { *(.bss.shadow_vram) } >low2
    .page2bss (NOLOAD) : { *(.bss.lobby_lines) *net_netdev_soft.o(.bss.outbuf) } >page2
    .bootbss (NOLOAD) : { *(.bss.a2_sp_buf) } >bootpg
    .text1bss (NOLOAD) : { *(.bss.dirty) } >text1
    .text2bss (NOLOAD) : { *net_ws.o(.bss.rx) *net_netdev_soft.o(.bss.path) } >text2
    .text3bss (NOLOAD) : { *(.bss.enemies) *(.bss.hud_line) } >text3
    .text4bss (NOLOAD) : { *(.bss.bombs) } >text4
    INCLUDE apple2_layout.ld       /* (tools/build_apple2.py: the network build's .lowfree, else nothing) */
    .lc2text : { *net_ws.o(.text .text.* .rodata .rodata.*) *net_tcp.o(.text .text.* .rodata .rodata.*) } >lc2 AT>stage2
    .lcetext : { *net_netdev_soft.o(.text .text.* .rodata .rodata.*) } >lce AT>stagee
    .lcebss (NOLOAD) : { *(.lcbss .lcbss.*) *net_netdev_soft.o(.bss.data .bss.msgq) *net_ws.o(.bss.lbuf) } >lce
    .lc1data : { *(.lcdata .lcdata.*) } >lc1 AT>stage1
    .lc1bss (NOLOAD) : { *(.lc1bss .lc1bss.*) } >lc1
    INCLUDE c.ld
    .lowbss (NOLOAD) : { *(.lowbss .lowbss.*) } >low
}
__lc1_load = LOADADDR(.lc1data);
__lc1_size = SIZEOF(.lc1data);
__lc2_load = LOADADDR(.lc2text);
__lc2_size = SIZEOF(.lc2text);
__lce_load = LOADADDR(.lcetext);
__lce_size = SIZEOF(.lcetext);
ASSERT(ADDR(.lcetext) + __lce_size + SIZEOF(.lcebss) <= 0xfffa, "$E000-$FFF9 is full")
ASSERT(ADDR(.sys_entry) == ORIGIN(ram), "the entry must be at $4000")
ASSERT(!DEFINED(__lowfree_used) || ADDR(.lowbss) + SIZEOF(.lowbss) <= ORIGIN(lowfree), "the screen bytes run into .lowfree")
/* (the build links with --no-check-sections, for bank 1 and bank 2 at one address: these asserts are the checks) */

__stack = 0x2000;                 /* 512 bytes, $1E00-$1FFF (the Atari's too) */
ASSERT(ADDR(.low2bss) + SIZEOF(.low2bss) <= 0x1e00, "the C stack's 512 bytes")
__low2bss_start = ADDR(.low2bss); __low2bss_size = SIZEOF(.low2bss);
__page2bss_start = ADDR(.page2bss); __page2bss_size = SIZEOF(.page2bss);
__bootbss_start = ADDR(.bootbss); __bootbss_size = SIZEOF(.bootbss);
__text1bss_start = ADDR(.text1bss); __text1bss_size = SIZEOF(.text1bss);
__text2bss_start = ADDR(.text2bss); __text2bss_size = SIZEOF(.text2bss);
__text3bss_start = ADDR(.text3bss); __text3bss_size = SIZEOF(.text3bss);
__text4bss_start = ADDR(.text4bss); __text4bss_size = SIZEOF(.text4bss);
__lowfree_start = DEFINED(__lowfree_used) ? ADDR(.lowfree) : 0; __lowfree_size = DEFINED(__lowfree_used) ? SIZEOF(.lowfree) : 0;
__lcebss_start = ADDR(.lcebss); __lcebss_size = SIZEOF(.lcebss);

OUTPUT_FORMAT { TRIM(ram) }
