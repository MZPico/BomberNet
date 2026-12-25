#!/bin/sh
# AppleWin's libretro core for the Apple II tests (tools/applewin.py, docs/port-apple2.md):
#   tools/ci/applewin.sh [DIR]     (default ~/src/applewin-core; APPLEWIN_COMMIT from tools/ci/toolchains.env)
# Clones github.com/audetto/AppleWin at the commit, with the imgui submodule (a font file its resources
# list), applies tools/apple2/applewin-akd.patch (the //e's "any key down" for a held key), builds
# applewin_libretro.so (cmake, ninja; no networking) and puts it in DIR. AppleWin's ROMs are in it.
set -eu
cd "$(dirname "$0")/../.."
root=$(pwd)
[ -n "${APPLEWIN_COMMIT:-}" ] || APPLEWIN_COMMIT=$(sed -n 's/^APPLEWIN_COMMIT=//p' tools/ci/toolchains.env)
dir=${1:-$HOME/src/applewin-core}
src=$(mktemp -d)
git clone -q https://github.com/audetto/AppleWin.git "$src/AppleWin"
cd "$src/AppleWin"
git checkout -q "$APPLEWIN_COMMIT"
git submodule update -q --init --depth 1 source/frontends/sdl/imgui/imgui
git apply "$root/tools/apple2/applewin-akd.patch"
cmake -S . -B build -G Ninja -DCMAKE_BUILD_TYPE=Release -DBUILD_LIBRETRO=ON -DENABLE_NETWORKING=OFF > build.log 2>&1 || { tail -40 build.log; exit 1; }
ninja -C build -j "${JOBS:-4}" applewin_libretro > ninja.log 2>&1 || { tail -40 ninja.log; exit 1; }
mkdir -p "$dir"
cp build/source/frontends/libretro/applewin_libretro.so "$dir/"
rm -rf "$src"
echo "applewin_libretro.so ($APPLEWIN_COMMIT) in $dir"
