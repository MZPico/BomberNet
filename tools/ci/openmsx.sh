#!/bin/sh
# openMSX for the MSX tests, built from its source with its own libraries (make staticbindist: SDL3, SDL3_ttf, Tcl,
# GLEW, FreeType, libpng, zlib, Ogg, Vorbis, Theora downloaded and built; CMake and the X11, GL and ALSA headers
# from the system):
#   tools/ci/openmsx.sh [DEST] [SRC]   (default ~/openmsx, its source in ~/src/openmsx; OPENMSX_COMMIT from toolchains.env)
# DEST gets bin/openmsx and share/ (C-BIOS among the machines): OPENMSX=DEST/bin/openmsx for tools/openmsx.py.
# GLEW's header wants GL/glu.h: without libglu1-mesa-dev an empty stand-in in the build's include folder does (openMSX
# uses no GLU). The configure step races the libraries' build under make -j: the first run may stop there, a second
# goes through.
set -eu
cd "$(dirname "$0")/../.."
[ -n "${OPENMSX_COMMIT:-}" ] || OPENMSX_COMMIT=$(sed -n 's/^OPENMSX_COMMIT=//p' tools/ci/toolchains.env)
dest=${1:-$HOME/openmsx}
src=${2:-$HOME/src/openmsx}
[ -d "$src/.git" ] || git clone -q https://github.com/openMSX/openMSX "$src"
git -C "$src" fetch -q origin "$OPENMSX_COMMIT" 2>/dev/null || git -C "$src" fetch -q origin
git -C "$src" checkout -q "$OPENMSX_COMMIT"
cd "$src"
j=$(nproc); [ "$j" -le 4 ] || j=4
inc=derived/x86_64-linux-opt-3rd/3rdparty/install/include/GL
glu() {
  [ -f /usr/include/GL/glu.h ] || [ ! -d "$inc" ] || [ -f "$inc/glu.h" ] ||
    printf '/* stand-in: no libglu1-mesa-dev; openMSX uses no GLU */\n#ifndef __glu_h__\n#define __glu_h__\n#include <GL/gl.h>\n#endif\n' > "$inc/glu.h"
}
# zlib.net/fossils answered a CI runner with a 12 KB page instead of the tarball: zlib from its GitHub release
# (the same file; openMSX checks its length and checksums)
zv=$(sed -n "/^class ZLib/,/version/ s/.*version = '\(.*\)'.*/\1/p" build/packages.py)
mkdir -p derived/3rdparty/download
[ -z "$zv" ] || [ -f "derived/3rdparty/download/zlib-$zv.tar.gz" ] ||
  curl -fsSL --retry 5 --retry-delay 5 -o "derived/3rdparty/download/zlib-$zv.tar.gz" \
    "https://github.com/madler/zlib/releases/download/v$zv/zlib-$zv.tar.gz"
nice -n 19 make -j"$j" staticbindist || { glu; nice -n 19 make -j"$j" staticbindist; }
rm -rf "$dest" && mkdir -p "$dest"
cp -a derived/x86_64-linux-opt-3rd/bindist/install/. "$dest/"
"$dest/bin/openmsx" -v | head -1
