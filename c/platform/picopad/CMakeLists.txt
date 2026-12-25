# The Picopad's device build with the official Pico SDK (docs/port-picopad.md).
# tools/build_picopad.py --device runs it: PICO_SDK_PATH, PICO_BOARD (pico_w),
# BOMBERNET_C (the repository's c/), BOMBERNET_GEN (rec_data.h of a replay),
# BOMBERNET_WIFI (the network over the CYW43 and lwIP: tcp_lwip.c; a pico_w board),
# WIFI_SSID, WIFI_PASSWORD (provisional: compiled in).
cmake_minimum_required(VERSION 3.13)
include($ENV{PICO_SDK_PATH}/external/pico_sdk_import.cmake)
project(bombernet_picopad C CXX ASM)
pico_sdk_init()

set(C ${BOMBERNET_C})
add_executable(bombernet
  ${C}/core/bomber.c ${C}/core/netplay.c ${C}/core/data.c ${C}/core/map.c ${C}/core/game.c
  ${C}/core/input.c ${C}/core/video.c ${C}/core/enemy.c ${C}/core/bomb.c ${C}/core/player.c
  ${C}/platform/picopad/plat_picopad.c ${C}/platform/picopad/hw_pico.c ${C}/platform/amiga/tables.c)
if(BOMBERNET_WIFI)
  target_sources(bombernet PRIVATE ${C}/common/netdev_soft.c ${C}/common/ws.c ${C}/platform/picopad/tcp_lwip.c)
  # lwIP has its own tcp_recv and tcp_close: tcp.h's functions are pp_tcp_* here (tcp_lwip.c)
  set_source_files_properties(${C}/common/netdev_soft.c ${C}/common/ws.c PROPERTIES COMPILE_DEFINITIONS
    "tcp_present=pp_tcp_present;tcp_open=pp_tcp_open;tcp_send=pp_tcp_send;tcp_recv=pp_tcp_recv;tcp_close=pp_tcp_close")
  target_compile_definitions(bombernet PRIVATE PICOPAD_WIFI WIFI_SSID="${WIFI_SSID}" WIFI_PASSWORD="${WIFI_PASSWORD}")
  target_link_libraries(bombernet pico_cyw43_arch_lwip_poll)
else()
  target_sources(bombernet PRIVATE ${C}/common/netdev_none.c)
endif()
set_source_files_properties(${C}/core/bomber.c PROPERTIES COMPILE_DEFINITIONS main=bomber_main)
target_include_directories(bombernet PRIVATE ${C}/core ${C}/common ${C}/platform/picopad ${C}/platform/amiga ${BOMBERNET_GEN})
target_compile_options(bombernet PRIVATE -Wall -Wno-unused-function)
if(BOMBERNET_REPLAY)
  target_compile_definitions(bombernet PRIVATE PICOPAD_REPLAY)
endif()
target_link_libraries(bombernet pico_stdlib hardware_spi hardware_pwm)
pico_enable_stdio_uart(bombernet 1)    # UART0 (TX 0, RX 1): the replay's result
pico_enable_stdio_usb(bombernet 0)
pico_add_extra_outputs(bombernet)
