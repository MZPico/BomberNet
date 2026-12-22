#!/bin/bash
# Z80 builds side by side for the tests (zsdcc takes about 100 s a build), each one's output shown when it is done:
#   tools/ci/build_z80.sh PLATFORM:DIR ...      e.g. zx:build/zx mz:build/c zx:build/v031/build/zx
# DIR is two levels under the tree it builds (build/zx: c/; build/v031/build/zx: build/v031/c/). z88dk on PATH
# (CI: tools/ci/z88dk, the pinned Docker image). No listings (Z80_LIST=OFF): the tests need the programs and maps.
cd "$(dirname "$0")/../.." || exit 1
build() {
  mkdir -p "$2" && cd "$2" && cmake -DPLATFORM="$1" -DZ80_LIST=OFF ../../c > /dev/null && make > build.log 2>&1 && r=0 || r=$?
  echo "== $1 in $2"; cat build.log; return $r
}
pids=()
for t in "$@"; do (build "${t%%:*}" "${t#*:}") & pids+=($!); done
fail=0; for p in "${pids[@]}"; do wait "$p" || fail=1; done
exit $fail
