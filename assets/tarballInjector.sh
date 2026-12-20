#!/bin/bash
# SuperOS Tarball Generator - Fully Baked Multi-Arch & Window Management Payload
set -e

echo "[*] Building SuperOS Debian Multi-Arch Payload via mmdebstrap..."

if ! command -v mmdebstrap &> /dev/null; then
    echo "[*] Installing mmdebstrap..."
    sudo apt-get update -y
    sudo apt-get install -y mmdebstrap
fi

# Core tools & package managers
PKGS="sudo,wget,curl,nano,python3,gdebi-core,ca-certificates,pciutils,"

# Window managers, X11/Wayland control tools, and Fonts (for Steam Bootstrap / xterm)
PKGS+="dbus-x11,xwayland,openbox,xfwm4,x11-utils,x11-xserver-utils,xdotool,wmctrl,zenity,xterm,"
PKGS+="xfonts-base,xfonts-75dpi,xfonts-100dpi,fonts-liberation,"

# Audio, media, sandbox, and sharing
PKGS+="pulseaudio,vlc,qtwayland5,samba,bubblewrap,"

# 64-bit & 32-bit 3D Graphics / Mesa / Vulkan Stack for Steam & Games
PKGS+="libgl1-mesa-dri,libgl1-mesa-dri:i386,"
PKGS+="mesa-vulkan-drivers,mesa-vulkan-drivers:i386,"
PKGS+="mesa-utils,libgl1,libgl1:i386,libegl1,libegl1:i386,libgbm1,libgbm1:i386,libc6:i386,"

# 32-bit dependencies for Steam UI and runtime
PKGS+="libasound2:i386,libasound2-plugins:i386,libpulse0:i386,libdbus-1-3:i386,libudev1:i386,"
PKGS+="libx11-6:i386,libxext6:i386,libxfixes3:i386,libxi6:i386,libxrandr2:i386,libxrender1:i386,libxss1:i386"

sudo mmdebstrap \
    --architectures=amd64,i386 \
    --components="main,contrib,non-free,non-free-firmware" \
    --variant=minbase \
    --include="$PKGS" \
    bookworm \
    superos_payload.tar.gz

echo "[+] Complete Multi-Arch SuperOS Payload successfully built! (superos_payload.tar.gz)"