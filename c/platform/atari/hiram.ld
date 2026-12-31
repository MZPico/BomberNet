/* BomberNet on the Atari XL/XE: added to llvm-mos's atari8-dos link script.
   The OS is off while the game runs (atari.s), so the RAM under its ROM is
   ours, and the RAM above MEMTOP:
     0xc000-0xcfff  the four fonts (1 KB each, as ANTIC wants them)
     0xd800-0xfff9  two of the menus' functions, lobby_rows and menu_change
                    (the program's room: tools/build_atari.py checks that
                    they are here), and
                    code and constants of the objects named hi_*.o (the
                    network code), and tcp_fujinet.c's tcp_open, tcp_send
                    and tcp_recv (by their sections: that file is in the
                    LTO build, whole it does not fit); the CPU's vectors
                    above
     0xb800-0xbaff  sprite memory's unused first 0x300 bytes: the variables
                    of hi_netdev_soft.o (zeroed by plat_init, before any
                    network call), but for its outbuf and path, which do not
                    fit there with the 32-frame input window
     0x0400-0x06ff  the OS's pages 4-6: the variables of hi_ws.o, the
                    buffers named .bss.lowfree and hi_netdev_soft.o's outbuf
                    and path (zeroed by plat_init)
   (0xb400 the screen, 0xb800 the sprites: tools/build_atari.py.)
   tools/build_atari.py puts the code and fonts into the .xex as segments
   that the loader copies up (atari_hicopy). */
MEMORY {
    hifont (rw) : ORIGIN = 0xc000, LENGTH = 0x1000
    hiram (rwx) : ORIGIN = 0xd800, LENGTH = 0xfffa - 0xd800
    pmggap (rw) : ORIGIN = 0xb800, LENGTH = 0x300
    lowfree (rw) : ORIGIN = 0x0400, LENGTH = 0x300
}
SECTIONS {
    .hifont : { *(.rodata.atari_field_font) *(.rodata.atari_text_font)
                *(.rodata.atari_title_font) *(.rodata.atari_logo_font) } >hifont
    .hitext : { *hi_*.o(.text .text.* .rodata .rodata.*)
                *(.text.tcp_open .text.tcp_send .text.tcp_recv)
                *(.text.lobby_rows .text.menu_change) } >hiram
    .lowbss (NOLOAD) : { *hi_ws.o(.bss .bss.*) *(.bss.lowfree) *hi_netdev_soft.o(.bss.outbuf .bss.path) } >lowfree
    .hibss (NOLOAD) : { *hi_netdev_soft.o(.bss .bss.*) } >pmggap
} INSERT BEFORE .text;
/* The three TCP calls are placed by their section names: if a rename (or
   LTO's clone with a suffix) left the pattern matching nothing, they would
   drop back into the program unnoticed. (The plain build has none of
   them: DEFINED.) */
ASSERT(!DEFINED(tcp_open) || tcp_open >= 0xd800, "tcp_open is not under the ROM: see hiram.ld's .hitext");
ASSERT(!DEFINED(tcp_send) || tcp_send >= 0xd800, "tcp_send is not under the ROM: see hiram.ld's .hitext");
ASSERT(!DEFINED(tcp_recv) || tcp_recv >= 0xd800, "tcp_recv is not under the ROM: see hiram.ld's .hitext");
