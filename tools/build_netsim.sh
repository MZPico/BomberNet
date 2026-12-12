#!/bin/sh
# A networked machine on the PC (c/platform/host/netsim.c): the game with the
# software network device, driven over stdin by tools/lobby_test.py.
#   tools/build_netsim.sh [cc options, e.g. -DBUILD_ID=0x0604 -o build/netsim_old]
set -e
cd "$(dirname "$0")/../c"
mkdir -p build
cc -O1 -g -fsanitize=address,undefined -DHOST -DNET_PLATFORM='"pc-dos"' -Icore -Icommon -Iplatform/host \
   platform/host/netsim.c common/netdev_soft.c common/ws.c platform/host/tcp_posix.c \
   core/video.c core/data.c core/game.c core/map.c core/enemy.c core/bomb.c core/player.c \
   core/bomber.c core/input.c core/netplay.c -o build/netsim "$@"
