#!/bin/sh
# A network match does not depend on what the machine played before
# (c/platform/host/fresh_test.c): builds c/build/fresh_test and runs it.
set -e
cd "$(dirname "$0")/../c"
. ../tools/host_sources.sh
mkdir -p build
cc -O1 -g -fsanitize=address,undefined -DHOST -Icore -Icommon -Iplatform/host -Iplatform/mz \
   platform/host/fresh_test.c $HOST_TABLES $HOST_CORE -o build/fresh_test "$@"
build/fresh_test
