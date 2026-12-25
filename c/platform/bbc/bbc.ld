/* The BBC Master 128 build's linker script (tools/build_bbc.py, docs/port-bbc.md).
 *
 * The screen is in the shadow RAM, so all of main RAM is the program's:
 *   $00-$1F    llvm-mos's imaginary registers, $20-$9F the zero page (the language's, the Econet's)
 *   $0E00      low: the start-up, the code that runs with the shadow RAM paged in
 *              (bbc.s: a cell's drawing, the interrupt) and the glyphs it reads; the
 *              initialised data, constants; whatever code does not fit higher
 *   $3000      main: code (only the cell drawing must avoid it: ACCCON's X bit puts
 *              the CPU's $3000-$7FFF on the shadow screen meanwhile)
 *   $8000      sideways RAM bank 4: the rest of the code (!BOOT *SRLOADs it)
 *   $C000      HAZEL (the filing system's RAM, free once loaded): the variables and
 *              the C stack
 * One file, BOMBER, holds low and main ($0E00 up), S4 the sideways RAM bank. The
 * MOS's IRQ entry ($E59E) is above HAZEL. */
__rc0 = 0x00;
INCLUDE imag-regs.ld
ASSERT(__rc31 == 0x1f, "Inconsistent zero page map.")

MEMORY {
  zp : ORIGIN = 0x20, LENGTH = 0x80     /* $20-$9F: the language's and the Econet's (unused: the MOS is out) */
  low : ORIGIN = 0x0E00, LENGTH = 0x3000 - 0x0E00
  main : ORIGIN = 0x3000, LENGTH = 0x5000
  swr : ORIGIN = 0x8000, LENGTH = 0x4000
  hazel : ORIGIN = 0xC000, LENGTH = 0x2000
}

REGION_ALIAS("c_readonly", low)    /* the zero page's initial values (zp.ld) */

SECTIONS {
  .low : {
    _init = .;
    _start = .;
    KEEP(*(SORT_BY_INIT_PRIORITY(.init.* .init)))
    KEEP(*(.call_main))
    KEEP(*(.after_main))
    *(.text.bbc_low .text.bbc_low.*)
    . = ALIGN(256);
    *(.rodata.bbc_low .rodata.bbc_low.*)
    *(.data.bbc_low .data.bbc_low.*)
  } >low
  .data : { INCLUDE data-sections.ld } >low
  .rodata : { INCLUDE rodata-sections.ld } >low
  INCLUDE zp.ld
  .text : { *(.text .text.*) } >main
  .rodata_main : { *(.rodata .rodata.*) } >main
  .text_swr : { *(.text .text.*) } >swr
  .text_low : { *(.text .text.*) } >low
  .rodata_swr : { *(.rodata .rodata.*) } >swr
  .bss (NOLOAD) : { INCLUDE bss-sections.ld } >hazel
  INCLUDE bss-symbols.ld
  .noinit (NOLOAD) : { INCLUDE noinit-sections.ld } >hazel
}
__data_load_start = LOADADDR(.data);
__data_size = SIZEOF(.data);
__stack = 0xE000;
