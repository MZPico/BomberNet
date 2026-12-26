#!/bin/sh
# DucaSP's ESPUNAPI ROM (TCP/IP UNAPI) for openMSX's smxwifi extension, the MSX network tests (tools/msx_match.py),
# at a pinned commit and checksum (tools/ci/toolchains.env); test-only, never shipped:
#   tools/ci/msx_roms.sh [DEST]   (default ~/src/msx-roms: ESPUNAPI_IO.rom; ESPUNAPI_ROM for the tools)
set -eu
cd "$(dirname "$0")/../.."
. tools/ci/toolchains.env
dest=${1:-$HOME/src/msx-roms}
mkdir -p "$dest"
curl -fsSL --retry 5 --retry-delay 5 -o "$dest/ESPUNAPI_IO.rom" \
  "https://raw.githubusercontent.com/ducasp/MSX-Development/$ESPUNAPI_COMMIT/UNAPI_BIOS_CUSTOM_ESP_V2/ESPUNAPI_IO.rom"
echo "$ESPUNAPI_SHA256  $dest/ESPUNAPI_IO.rom" | sha256sum -c -
