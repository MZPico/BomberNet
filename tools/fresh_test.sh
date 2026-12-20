#!/bin/sh
# A network match does not depend on what the machine played before
# (c/platform/host/fresh_test.c): builds c/build/fresh_test and runs it.
set -e
cd "$(dirname "$0")/../c"
mkdir -p build
cc -O1 -g -fsanitize=address,undefined -DHOST -Icore -Icommon -Iplatform/host -Iplatform/mz \
   platform/host/fresh_test.c platform/mz/tables.c core/video.c core/data.c core/game.c core/map.c \
   core/enemy.c core/bomb.c core/player.c core/input.c core/netplay.c -o build/fresh_test "$@"
build/fresh_test
