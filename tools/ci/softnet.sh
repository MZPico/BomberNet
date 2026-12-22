#!/bin/sh
# The software network device, two instances through the relay on $RELAY_PORT (default 8765): JSON input lines,
# then binary ones (tools/softnet_test.sh; c/build/softnet_test is built for each)
set -e
cd "$(dirname "$0")/../../c"
mkdir -p build
export NET_RELAY=127.0.0.1:${RELAY_PORT:-8765}
for v in "" -DNET_BINARY_INPUT; do
  echo "== softnet_test ${v:-(JSON input lines)}"
  cc -O1 -DHOST $v -Icore -Icommon -Iplatform/host platform/host/softnet_test.c \
     common/netdev_soft.c common/ws.c platform/host/tcp_posix.c -o build/softnet_test
  sh ../tools/softnet_test.sh 60
done
