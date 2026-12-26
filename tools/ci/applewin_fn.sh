#!/bin/sh
# FujiNetWIFI/AppleWin's libretro core for the Apple II network tests (tools/crossplay.py's apple2, docs/port-apple2.md):
#   tools/ci/applewin_fn.sh [DIR]     (default ~/src/applewin-fn-core; APPLEWIN_FN_COMMIT from tools/ci/toolchains.env)
# The FujiNet project's fork of AppleWin (its linux branch) has a "SmartPort over SLIP" card: SmartPort calls
# over TCP to FujiNet-PC, or to tools/apple2/fakefn.py. Cloned at the commit with the imgui submodule (a font
# its resources list), patched with tools/apple2/applewin-fn.patch (the card in the libretro core's slot
# options, its listener's port from APPLEWIN_SP_PORT, the //e's "any key down"), built (cmake, ninja; Boost's
# headers: libboost-dev, or BOOST_ROOT) and put in DIR as applewin_libretro.so. AppleWin's ROMs are in it.
set -eu
cd "$(dirname "$0")/../.."
root=$(pwd)
[ -n "${APPLEWIN_FN_COMMIT:-}" ] || APPLEWIN_FN_COMMIT=$(sed -n 's/^APPLEWIN_FN_COMMIT=//p' tools/ci/toolchains.env)
dir=${1:-$HOME/src/applewin-fn-core}
case $dir in /*) ;; *) dir=$root/$dir ;; esac   # (a relative one: under the repository, not the clone)
src=$(mktemp -d)
git clone -q -b linux https://github.com/FujiNetWIFI/AppleWin.git "$src/AppleWin"
cd "$src/AppleWin"
git checkout -q "$APPLEWIN_FN_COMMIT"
git submodule update -q --init --depth 1 source/frontends/sdl/imgui/imgui
git apply "$root/tools/apple2/applewin-fn.patch"
boost=${BOOST_ROOT:+"-isystem $BOOST_ROOT"}
cmake -S . -B build -G Ninja -DCMAKE_BUILD_TYPE=Release -DBUILD_LIBRETRO=ON -DENABLE_NETWORKING=OFF \
  ${BOOST_ROOT:+-DBoost_INCLUDE_DIR=$BOOST_ROOT} -DCMAKE_CXX_FLAGS="${boost:-}" > build.log 2>&1 || { tail -40 build.log; exit 1; }
ninja -C build -j "${JOBS:-4}" applewin_libretro > ninja.log 2>&1 || { tail -40 ninja.log; exit 1; }
mkdir -p "$dir"
cp build/source/frontends/libretro/applewin_libretro.so "$dir/"
rm -rf "$src"
echo "applewin_libretro.so (FujiNet fork, $APPLEWIN_FN_COMMIT) in $dir"
