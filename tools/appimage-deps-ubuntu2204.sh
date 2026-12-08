#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Installs what d2d's AppImage build needs on Ubuntu 22.04 (glibc 2.35, stock
# glibc 2.35), the oldest base the AppImage catalog tests on: GCC 14 from the
# ubuntu-toolchain-r PPA (d2d needs <format>, GCC 13+; 22.04's GCC 12 has none),
# apt packages, CMake
# 3.28+ (22.04 has 3.22), Qt 6.8 from Qt's mirrors by aqtinstall (22.04 has
# 6.2; the launcher needs 6.5) and SDL3 built from source (22.04 has none).
# Run as root in an ubuntu:22.04 container (CI's appimage job, or locally):
#
#   tools/appimage-deps-ubuntu2204.sh <dir>
#
# Build with CC=gcc-14 CXX=g++-14 and -static-libstdc++ -static-libgcc: the
# PPA's libstdc++ needs GLIBCXX_3.4.33, which 22.04's lacks. <dir> gets Qt (<dir>/Qt/<version>/gcc_64) and SDL3 (<dir>/sdl3); it prints
# the cmake argument that finds both, as `D2D_APPIMAGE_PREFIX=...` on stdout's
# last line. Everything else goes to stderr.
set -euo pipefail

QT_VERSION=${QT_VERSION:-6.8.3}
AQTINSTALL_VERSION=3.3.0
CMAKE_VERSION=3.31.6
SDL3_VERSION=${SDL3_VERSION:-3.4.16}
SDL3_SHA256=${SDL3_SHA256:-7322236cd12090c3eb40b9728be4d49c76f66ad17d04369584d4ecad5cf77c68}

[[ $# -eq 1 ]] || { echo "usage: $0 <dir>" >&2; exit 2; }
mkdir -p "$1"
dest=$(cd "$1" && pwd)
exec 3>&1 1>&2   # progress to stderr; fd 3 is the answer

export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
apt-get install -y -qq --no-install-recommends \
    ca-certificates curl git ninja-build build-essential software-properties-common gnupg pkg-config file binutils \
    python3 python3-pip python3-venv xz-utils \
    libcurl4-openssl-dev libopenal-dev zlib1g-dev libbz2-dev libstorm-dev libgl1-mesa-dev \
    libx11-dev libxext-dev libxrandr-dev libxcursor-dev libxi-dev libxfixes-dev libxss-dev libxtst-dev \
    libxkbcommon-dev libwayland-dev wayland-protocols libdecor-0-dev libdrm-dev libgbm-dev \
    libegl1-mesa-dev libgles2-mesa-dev libasound2-dev libpulse-dev libudev-dev libdbus-1-dev \
    libxcb-cursor0 libxcb-icccm4 libxcb-image0 libxcb-keysyms1 libxcb-render-util0 \
    libxcb-xinerama0 libxcb-xkb1 libxkbcommon-x11-0 libfontconfig1 libfreetype6 libglib2.0-0

add-apt-repository -y ppa:ubuntu-toolchain-r/test
apt-get install -y -qq --no-install-recommends gcc-14 g++-14

# pipx-style isolation without pipx: one venv for the tools.
python3 -m venv "$dest/venv"
"$dest/venv/bin/pip" install -q "cmake==$CMAKE_VERSION" "aqtinstall==$AQTINSTALL_VERSION"
ln -sf "$dest/venv/bin/cmake" /usr/local/bin/cmake

(cd "$dest" && venv/bin/aqt install-qt linux desktop "$QT_VERSION" linux_gcc_64 -O "$dest/Qt")   # from $dest: aqt writes aqtinstall.log to its cwd

curl -fsSLo "$dest/sdl3.tar.gz" "https://github.com/libsdl-org/SDL/releases/download/release-$SDL3_VERSION/SDL3-$SDL3_VERSION.tar.gz"
printf '%s  %s\n' "$SDL3_SHA256" "$dest/sdl3.tar.gz" | sha256sum -c -
tar -xzf "$dest/sdl3.tar.gz" -C "$dest"
cmake -S "$dest/SDL3-$SDL3_VERSION" -B "$dest/sdl3-build" -G Ninja -DCMAKE_BUILD_TYPE=Release \
    -DCMAKE_INSTALL_PREFIX="$dest/sdl3" -DSDL_TESTS=OFF -DSDL_EXAMPLES=OFF -DSDL_INSTALL_TESTS=OFF
cmake --build "$dest/sdl3-build"
cmake --install "$dest/sdl3-build"
rm -rf "$dest/sdl3-build" "$dest/SDL3-$SDL3_VERSION" "$dest/sdl3.tar.gz"

# cmake --install's deploy finds the libraries to bundle through the system's
# loader cache: without these two folders in it, Qt Widgets and SDL3 are
# "not found" and left out of the package.
printf '%s\n' "$dest/Qt/$QT_VERSION/gcc_64/lib" "$dest/sdl3/lib" > /etc/ld.so.conf.d/d2d-appimage.conf
ldconfig

echo "D2D_APPIMAGE_PREFIX=$dest/Qt/$QT_VERSION/gcc_64;$dest/sdl3" >&3
