#!/bin/sh
# The software network device, two instances through the relay on $RELAY_PORT (default 8765), the input lines
# binary as in every build (tools/softnet_test.sh; c/build/softnet_test)
set -e
cd "$(dirname "$0")/../../c"
mkdir -p build
export NET_RELAY=127.0.0.1:${RELAY_PORT:-8765}
echo "== softnet_test"
cc -O1 -DHOST -Icore -Icommon -Iplatform/host platform/host/softnet_test.c \
   common/netdev_soft.c common/ws.c platform/host/tcp_posix.c -o build/softnet_test
sh ../tools/softnet_test.sh 60
