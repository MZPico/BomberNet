#!/bin/sh
# The MSX-DOS 1 system files of the MSX tests (tools/openmsx.py's boot disk), from Nextor's tools at a pinned URL and
# checksum (tools/ci/toolchains.env); test-only, never shipped:
#   tools/ci/msxdos_files.sh [DEST]   (default ~/src/nextor/tools: MSXDOS.SYS, COMMAND.COM; MSXDOS_FILES for the tools)
set -eu
cd "$(dirname "$0")/../.."
. tools/ci/toolchains.env
dest=${1:-$HOME/src/nextor/tools}
tmp=$(mktemp -d)
curl -fsSL --retry 5 --retry-delay 5 -o "$tmp/tools.zip" "$NEXTOR_TOOLS_URL"
echo "$NEXTOR_TOOLS_SHA256  $tmp/tools.zip" | sha256sum -c -
mkdir -p "$dest"
unzip -o -q -j "$tmp/tools.zip" MSXDOS.SYS COMMAND.COM -d "$dest"
rm -rf "$tmp"
ls -l "$dest/MSXDOS.SYS" "$dest/COMMAND.COM"
