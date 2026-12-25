#!/bin/sh
# The Picopad's device toolchain (docs/port-picopad.md), the versions of tools/ci/toolchains.env, into DIR:
#   tools/ci/picopad_toolchain.sh [DIR]     (default ~/picopad-tc)
# DIR/arm-gnu (the Arm GNU toolchain: ARM_GNU=DIR/arm-gnu), DIR/pico-sdk (with the submodules the builds use:
# PICO_SDK_PATH), DIR/picotool (built without USB: picotool_DIR=DIR/picotool/picotool), DIR/LOADER.UF2
# (PICOPAD_LOADER). Needs cmake, make, a host C++ compiler, curl, git.
set -eu
cd "$(dirname "$0")/../.."
v() { sed -n "s/^$1=//p" tools/ci/toolchains.env; }
dir=${1:-$HOME/picopad-tc}
mkdir -p "$dir"
arm=$(v ARM_GNU_VERSION) sdk=$(v PICO_SDK_VERSION) pt=$(v PICOTOOL_VERSION) pls=$(v PICOLIBSDK_COMMIT)
if [ ! -x "$dir/arm-gnu/bin/arm-none-eabi-gcc" ]; then
  curl -fsSL --retry 5 --retry-delay 5 -o "$dir/arm.tar.xz" \
    "https://developer.arm.com/-/media/Files/downloads/gnu/$arm/binrel/arm-gnu-toolchain-$arm-x86_64-arm-none-eabi.tar.xz"
  mkdir -p "$dir/arm-gnu" && tar -xJf "$dir/arm.tar.xz" -C "$dir/arm-gnu" --strip-components=1 && rm "$dir/arm.tar.xz"
fi
[ -f "$dir/pico-sdk/pico_sdk_init.cmake" ] ||
  git clone -q --depth 1 -b "$sdk" https://github.com/raspberrypi/pico-sdk.git "$dir/pico-sdk"
git -C "$dir/pico-sdk" submodule update -q --init --depth 1 lib/cyw43-driver lib/lwip lib/btstack   # (again: an interrupted run)
if [ ! -f "$dir/picotool/picotool/picotoolConfig.cmake" ]; then
  git clone -q --depth 1 -b "$pt" https://github.com/raspberrypi/picotool.git "$dir/picotool-src"
  PICO_SDK_PATH="$dir/pico-sdk" cmake -S "$dir/picotool-src" -B "$dir/picotool-src/build" -DPICOTOOL_NO_LIBUSB=1 \
    -DPICOTOOL_FLAT_INSTALL=1 -DCMAKE_INSTALL_PREFIX="$dir/picotool" > /dev/null
  make -C "$dir/picotool-src/build" -j 4 install > /dev/null
  rm -rf "$dir/picotool-src"
fi
if [ ! -f "$dir/LOADER.UF2" ]; then                  # a temporary name: a partial download is never taken for the loader
  curl -fsSL --retry 5 --retry-delay 5 -o "$dir/LOADER.UF2.part" \
    "https://raw.githubusercontent.com/Panda381/PicoLibSDK/$pls/%21PicoPad10/LOADER.UF2"
  mv "$dir/LOADER.UF2.part" "$dir/LOADER.UF2"
fi
"$dir/arm-gnu/bin/arm-none-eabi-gcc" --version | head -1
ls -l "$dir/LOADER.UF2"
