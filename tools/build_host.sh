#!/bin/sh
# Host simulator: the whole game on a PC (key bot, recording/replay, network card stub).
set -e
cd "$(dirname "$0")/../c"
. ../tools/host_sources.sh
mkdir -p build
cc -O1 -g -fsanitize=address,undefined -DHOST -Icore -Icommon -Iplatform/host -Iplatform/mz \
   platform/host/sim.c platform/host/nettest.c $HOST_TABLES common/netdev_card.c \
   core/bomber.c $HOST_CORE -o build/sim "$@"
echo "built c/build/sim"
