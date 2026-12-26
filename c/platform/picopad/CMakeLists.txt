# The Picopad's device build with the official Pico SDK (docs/port-picopad.md).
# tools/build_picopad.py --device runs it: PICO_SDK_PATH, PICO_BOARD (pico_w),
# BOMBERNET_C (the repository's c/), BOMBERNET_GEN (rec_data.h of a replay),
# BOMBERNET_WIFI (the network over the CYW43 and lwIP: tcp_lwip.c; a pico_w board),
# (the Wi-Fi's name and password: BOMBER/WIFI.TXT on the SD card), BOMBERNET_BOOT3_LD (an
# RP2040 build: the linker script for the Picopad's Boot3 loader, made by the
# script from the SDK's; a second target, bombernet_boot3, linked at 0x10008000).
cmake_minimum_required(VERSION 3.13)
include($ENV{PICO_SDK_PATH}/external/pico_sdk_import.cmake)
project(bombernet_picopad C CXX ASM)
pico_sdk_init()

set(C ${BOMBERNET_C})
set(SRC
  ${C}/core/bomber.c ${C}/core/netplay.c ${C}/core/data.c ${C}/core/map.c ${C}/core/game.c
  ${C}/core/input.c ${C}/core/video.c ${C}/core/enemy.c ${C}/core/bomb.c ${C}/core/player.c
  ${C}/platform/picopad/plat_picopad.c ${C}/platform/picopad/hw_pico.c ${C}/platform/amiga/tables.c)
if(BOMBERNET_WIFI)
  list(APPEND SRC ${C}/common/netdev_soft.c ${C}/common/ws.c ${C}/platform/picopad/tcp_lwip.c
    ${C}/platform/picopad/wifi_cfg.c ${C}/platform/picopad/sdfile.c ${C}/platform/picopad/sd_spi.c
    ${C}/platform/picopad/pff/pff.c)   # the Wi-Fi's file: Petit FatFs over the SD card on SPI1
  # lwIP has its own tcp_recv and tcp_close: tcp.h's functions are pp_tcp_* here (tcp_lwip.c)
  set_source_files_properties(${C}/common/netdev_soft.c ${C}/common/ws.c PROPERTIES COMPILE_DEFINITIONS
    "tcp_present=pp_tcp_present;tcp_open=pp_tcp_open;tcp_send=pp_tcp_send;tcp_recv=pp_tcp_recv;tcp_close=pp_tcp_close")
else()
  list(APPEND SRC ${C}/common/netdev_none.c)
endif()
set_source_files_properties(${C}/core/bomber.c PROPERTIES COMPILE_DEFINITIONS main=bomber_main)

function(bombernet_target T)
  add_executable(${T} ${SRC} ${ARGN})
  target_include_directories(${T} PRIVATE ${C}/core ${C}/common ${C}/platform/picopad ${C}/platform/picopad/pff
                             ${C}/platform/amiga ${BOMBERNET_GEN})
  target_compile_options(${T} PRIVATE -Wall -Wno-unused-function)
  if(BOMBERNET_REPLAY)
    target_compile_definitions(${T} PRIVATE PICOPAD_REPLAY)
  endif()
  target_link_libraries(${T} pico_stdlib hardware_spi hardware_pwm)
  if(BOMBERNET_WIFI)
    target_compile_definitions(${T} PRIVATE PICOPAD_WIFI)
    target_link_libraries(${T} pico_cyw43_arch_lwip_poll)
  endif()
  pico_enable_stdio_uart(${T} 1)      # UART0 (TX 0, RX 1): the replay's result
  pico_enable_stdio_usb(${T} 0)
  pico_add_extra_outputs(${T})
endfunction()

bombernet_target(bombernet)          # a plain UF2 (BOOTSEL, a bare Pico W, the PicoCalc's loader)
if(BOMBERNET_BOOT3_LD)               # the Picopad's loader: after it, with its vectors and the PPAD header (boot3_header.c)
  bombernet_target(bombernet_boot3 ${C}/platform/picopad/boot3_header.c)
  pico_set_linker_script(bombernet_boot3 ${BOMBERNET_BOOT3_LD})
  target_compile_definitions(bombernet_boot3 PRIVATE PICOPAD_BOOT3)   # Y: back to the loader
endif()
