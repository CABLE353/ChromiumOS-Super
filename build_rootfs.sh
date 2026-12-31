#!/bin/bash
# ChromiumOS Super - Debian Rootfs Layer Builder
# Outputs: dist/superos-rootfs.tar.gz (+ .sha256)
# Usage:   sudo ./build_rootfs.sh

set -euo pipefail

# ==============================================================================
# [R0.0] GUARDRAILS, PATHS & CLEANUP TRAP
# ==============================================================================
if [ "$EUID" -ne 0 ]; then
    echo "ERROR: Please run this script with sudo."
    exit 1
fi

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PAYLOAD="$SCRIPT_DIR/superos_payload.tar.gz"
ASSETS_DIR="$SCRIPT_DIR/assets"
OUT_DIR="$SCRIPT_DIR/dist"
OUT_TAR="$OUT_DIR/superos-rootfs.tar.gz"
STAGE_DIR=""

cleanup() {
    if [ -n "$STAGE_DIR" ] && [ -d "$STAGE_DIR" ]; then
        rm -rf "$STAGE_DIR" 2>/dev/null || true
    fi
}
trap cleanup EXIT

if [ ! -d "$ASSETS_DIR" ]; then
    echo "ERROR: 'assets' directory not found at $ASSETS_DIR."
    exit 1
fi

# ==============================================================================
# [R1.0] BASE PAYLOAD CHECK & STAGING EXTRACTION
# ==============================================================================
if [ ! -f "$PAYLOAD" ]; then
    echo "[R1.0] Base payload not found. Triggering tarballInjector.sh..."
    if [ -f "$ASSETS_DIR/tarballInjector.sh" ]; then
        chmod +x "$ASSETS_DIR/tarballInjector.sh"
        (cd "$ASSETS_DIR" && ./tarballInjector.sh)
        mv "$ASSETS_DIR/superos_payload.tar.gz" "$PAYLOAD" 2>/dev/null || mv "$ASSETS_DIR/"*.tar.gz "$PAYLOAD"
    else
        echo "ERROR: tarballInjector.sh not found in $ASSETS_DIR!"
        exit 1
    fi
fi

STAGE_DIR=$(mktemp -d /tmp/superos_rootfs.XXXXXX)
CHROOT_DIR="$STAGE_DIR/super_os"
mkdir -p "$CHROOT_DIR" "$OUT_DIR"

echo "[R1.0] Extracting base payload into $CHROOT_DIR..."
tar -xf "$PAYLOAD" -C "$CHROOT_DIR"

# ==============================================================================
# [R2.0] USER ACCOUNT, CHROMEOS HOST GIDS & DIRECTORY SCAFFOLDING
# ==============================================================================
echo "[R2.0] Configuring chronos (1000:1000), host GIDs (18/600/601), sudoers & dirs..."

chroot "$CHROOT_DIR" groupadd -g 1000 chronos 2>/dev/null || true
if ! chroot "$CHROOT_DIR" id chronos >/dev/null 2>&1; then
    chroot "$CHROOT_DIR" useradd -m -u 1000 -g 1000 -s /bin/bash chronos
else
    chroot "$CHROOT_DIR" usermod -u 1000 -g 1000 -s /bin/bash chronos 2>/dev/null || true
fi

# Unlock shadow entry for key-only SSH auth when UsePAM=no (passwords stay disabled in sshd)
chroot "$CHROOT_DIR" usermod -p '*' chronos || true
chroot "$CHROOT_DIR" usermod -aG sudo,adm,video,audio,plugdev chronos || true

# Sync ChromeOS numeric host GIDs so bare-metal /dev/snd, /run/cras & Wayland permissions match
add_host_gid() {
    local gid="$1" name="$2" existing
    existing=$(chroot "$CHROOT_DIR" getent group "$gid" 2>/dev/null | cut -d: -f1 || true)
    if [ -z "$existing" ]; then
        chroot "$CHROOT_DIR" groupadd -g "$gid" "$name"
        existing="$name"
    fi
    chroot "$CHROOT_DIR" usermod -aG "$existing" chronos
}
add_host_gid 18  cros-audio
add_host_gid 600 cros-cras
add_host_gid 601 cros-wayland
add_host_gid 402 cros-serial

mkdir -p "$CHROOT_DIR/etc/sudoers.d"
echo "chronos ALL=(ALL) NOPASSWD: ALL" > "$CHROOT_DIR/etc/sudoers.d/chronos"
chmod 0440 "$CHROOT_DIR/etc/sudoers.d/chronos"

mkdir -p \
    "$CHROOT_DIR/home/chronos/.local/share/applications" \
    "$CHROOT_DIR/home/chronos/.ssh" \
    "$CHROOT_DIR/home/chronos/SuperOS_Share" \
    "$CHROOT_DIR/var/dpkg-tmp" \
    "$CHROOT_DIR/var/run/samba" \
    "$CHROOT_DIR/var/log/samba" \
    "$CHROOT_DIR/run/sshd" \
    "$CHROOT_DIR/etc/apt/apt.conf.d" \
    "$CHROOT_DIR/tmp"

chmod 1777 "$CHROOT_DIR/var/dpkg-tmp" "$CHROOT_DIR/tmp"
chmod 0755 "$CHROOT_DIR/run/sshd" "$CHROOT_DIR/home/chronos"
chmod 0700 "$CHROOT_DIR/home/chronos/.ssh"
chmod 0777 "$CHROOT_DIR/home/chronos/SuperOS_Share"
chroot "$CHROOT_DIR" chown -R 1000:1000 /home/chronos

# ==============================================================================
# [R3.0] MULTIARCH (i386), APT PACKAGE STACK & BINARY VERIFICATION
# ==============================================================================
echo "[R3.0] Synchronizing multiarch & Debian package stack..."
cp -L /etc/resolv.conf "$CHROOT_DIR/etc/resolv.conf" 2>/dev/null || true
chroot "$CHROOT_DIR" dpkg --add-architecture i386 || true

cat << 'EOF_APT' > "$CHROOT_DIR/etc/apt/sources.list"
deb http://deb.debian.org/debian bookworm main contrib non-free non-free-firmware
deb http://deb.debian.org/debian bookworm-updates main contrib non-free non-free-firmware
deb http://security.debian.org/debian-security bookworm-security main contrib non-free non-free-firmware
EOF_APT

chroot "$CHROOT_DIR" env DEBIAN_FRONTEND=noninteractive LC_ALL=C.UTF-8 LANG=C.UTF-8 \
    apt-get update -y

chroot "$CHROOT_DIR" env DEBIAN_FRONTEND=noninteractive LC_ALL=C.UTF-8 LANG=C.UTF-8 \
    apt-get install -y \
    openssh-server openssh-client \
    gdebi-core ca-certificates pciutils \
    samba dbus-x11 xwayland openbox xfwm4 x11-utils x11-xserver-utils xdotool wmctrl zenity xterm \
    pulseaudio pulseaudio-utils vlc qtwayland5 bubblewrap \
    libgl1-mesa-dri libgl1-mesa-dri:i386 mesa-vulkan-drivers mesa-vulkan-drivers:i386 mesa-utils \
    libgl1 libgl1:i386 libegl1 libegl1:i386 libgbm1 libgbm1:i386 libc6:i386 \
    libasound2:i386 libasound2-plugins:i386 libpulse0:i386 libdbus-1-3:i386 libudev1:i386 \
    hicolor-icon-theme adwaita-icon-theme librsvg2-common desktop-file-utils xdg-utils \
    librsvg2-bin \
    libxcb-composite0 libxcb-shape0 libxcb-xfixes0 \
    libpixman-1-0 libxkbcommon0 libwayland-client0 libwayland-server0

chroot "$CHROOT_DIR" apt-get clean || true

for bin in /usr/sbin/sshd /usr/bin/ssh /usr/sbin/smbd /usr/bin/pulseaudio /usr/bin/dbus-daemon /bin/bash; do
    if [ ! -x "$CHROOT_DIR$bin" ]; then
        echo "ERROR: Expected binary missing from chroot: $bin"
        exit 1
    fi
done

# ==============================================================================
# [R4.0] BASE CONFIGS, SUPER-BRIDGE, GTK DARK THEME & GLOBAL LOGIN ENV
# ==============================================================================
echo "[R4.0] Injecting hosts, super-bridge.py, GTK theme & /etc/profile.d/99-superos-theme.sh..."
echo "127.0.0.1 localhost" > "$CHROOT_DIR/etc/hosts"

mkdir -p "$CHROOT_DIR/usr/local/bin"
if [ -f "$ASSETS_DIR/super-bridge.py" ]; then
    cp "$ASSETS_DIR/super-bridge.py" "$CHROOT_DIR/usr/local/bin/"
    chmod 0755 "$CHROOT_DIR/usr/local/bin/super-bridge.py"
fi

mkdir -p "$CHROOT_DIR/etc/gtk-3.0" "$CHROOT_DIR/home/chronos/.config/gtk-3.0"
cat << 'EOF_GTK' > "$CHROOT_DIR/etc/gtk-3.0/settings.ini"
[Settings]
gtk-theme-name=Adwaita-dark
gtk-icon-theme-name=Adwaita
gtk-font-name=Roboto 10
gtk-cursor-theme-name=Adwaita
gtk-decoration-layout=menu:minimize,maximize,close
gtk-dialogs-use-header=1
gtk-application-prefer-dark-theme=1
EOF_GTK
cp "$CHROOT_DIR/etc/gtk-3.0/settings.ini" "$CHROOT_DIR/home/chronos/.config/gtk-3.0/settings.ini"
chroot "$CHROOT_DIR" chown -R 1000:1000 /home/chronos/.config

mkdir -p "$CHROOT_DIR/etc/profile.d"
cat << 'EOF_THEME' > "$CHROOT_DIR/etc/profile.d/99-superos-theme.sh"
# SuperOS Global Session Environment (Wayland, D-Bus, PulseAudio & Dark Theme)
export LC_ALL=C.UTF-8
export LANG=C.UTF-8
export XDG_RUNTIME_DIR="/run/user/1000"
export WAYLAND_DISPLAY="wayland-0"
export DBUS_SESSION_BUS_ADDRESS="unix:path=/run/user/1000/bus"
export PULSE_SERVER="unix:/run/superos-audio/pulse.sock"
export GDK_BACKEND="wayland"
export GTK_CSD=1
export GTK_THEME="Adwaita:dark"
export QT_QPA_PLATFORM="wayland"
export QT_QPA_PLATFORMTHEME="gtk3"
export QT_WAYLAND_DISABLE_WINDOWDECORATION=0
export QT_WAYLAND_SHELL_INTEGRATION="xdg-shell"
export QT_WAYLAND_DECORATION="adwaita"
EOF_THEME
chmod 0755 "$CHROOT_DIR/etc/profile.d/99-superos-theme.sh"

cp "$ASSETS_DIR/99tempdir" "$CHROOT_DIR/etc/apt/apt.conf.d/99tempdir" 2>/dev/null || true

chroot "$CHROOT_DIR" bash -c "mkdir -p /var/lib/dbus && dbus-uuidgen > /var/lib/dbus/machine-id && cp /var/lib/dbus/machine-id /etc/machine-id" || true

# ==============================================================================
# [R5.0] AUDIO BRIDGE & SAMBA CONFIGURATIONS
# ==============================================================================
# --- [R5.1] PulseAudio-to-CRAS FIFO & ALSA Default Routing ---
echo "[R5.1] Writing PulseAudio & ALSA bridge configs..."
mkdir -p "$CHROOT_DIR/etc/pulse"

cat << 'EOF_PA' > "$CHROOT_DIR/etc/pulse/superos.pa"
load-module module-pipe-sink sink_name=superos_cras file=/run/superos-audio/playback.pcm format=s16le rate=48000 channels=2
set-default-sink superos_cras
load-module module-native-protocol-unix auth-anonymous=1 socket=/run/superos-audio/pulse.sock
EOF_PA

cat << 'EOF_PACLIENT' > "$CHROOT_DIR/etc/pulse/client.conf"
default-server = unix:/run/superos-audio/pulse.sock
autospawn = no
EOF_PACLIENT

cat << 'EOF_ASOUND' > "$CHROOT_DIR/etc/asound.conf"
pcm.!default { type pulse }
ctl.!default { type pulse }
EOF_ASOUND

# --- [R5.2] Localhost Samba Share Config ---
echo "[R5.2] Writing Samba config..."
mkdir -p "$CHROOT_DIR/etc/samba"
cat << 'EOF_SMB' > "$CHROOT_DIR/etc/samba/smb.conf"
[global]
workgroup = WORKGROUP
server string = SuperOS
security = user
map to guest = Bad User
guest account = chronos
bind interfaces only = yes
interfaces = lo

[SuperOS]
path = /home/chronos/SuperOS_Share
browseable = yes
writable = yes
guest ok = yes
read only = no
force user = chronos
create mask = 0777
directory mask = 0777
EOF_SMB

# ==============================================================================
# [R6.0] /usr/local/bin/super APPLICATION LAUNCHER WRAPPER
# ==============================================================================
echo "[R6.0] Installing assets/super into /usr/local/bin/super..."
cp "$ASSETS_DIR/super" "$CHROOT_DIR/usr/local/bin/super"
chmod 0755 "$CHROOT_DIR/usr/local/bin/super"
cp "$ASSETS_DIR/update-superos" "$CHROOT_DIR/usr/local/bin/update-superos"
chmod 0755 "$CHROOT_DIR/usr/local/bin/update-superos"
for tool in sommelier super super-bridge.py superos-audio-feeder.py superos-fix-bwrap update-superos; do
    if [ -f "$ASSETS_DIR/$tool" ]; then
        cp "$ASSETS_DIR/$tool" "$CHROOT_DIR/usr/local/bin/$tool"
        chmod 0755 "$CHROOT_DIR/usr/local/bin/$tool"
    fi
done

# ==============================================================================
# [R6.1] BUILD SOMMELIER FROM SOURCE (SPARSE CHECKOUT INSIDE CHROOT)
# ==============================================================================
if [ ! -x "$CHROOT_DIR/usr/local/bin/sommelier" ]; then
    echo "[R6.1] Building sommelier from chromiumos/platform2 inside chroot..."
    SOMMELIER_BUILD_DEPS="git build-essential meson ninja-build pkg-config python3-jinja2 \
        libwayland-dev libwayland-bin libgbm-dev libdrm-dev libpixman-1-dev \
        libxkbcommon-dev libxcb1-dev libxcb-composite0-dev libxcb-shape0-dev \
        libxcb-xfixes0-dev libsystemd-dev"

    chroot "$CHROOT_DIR" env DEBIAN_FRONTEND=noninteractive LC_ALL=C.UTF-8 LANG=C.UTF-8 \
        apt-get install -y --no-install-recommends $SOMMELIER_BUILD_DEPS

    chroot "$CHROOT_DIR" /bin/bash -e -c '
        rm -rf /tmp/platform2
        git clone --depth=1 --filter=blob:none --sparse \
            https://chromium.googlesource.com/chromiumos/platform2 /tmp/platform2
        cd /tmp/platform2
        git sparse-checkout set vm_tools/sommelier
        cd vm_tools/sommelier
        meson setup build -Dwith_tests=false -Dxwayland_path=/usr/bin/Xwayland
        meson compile -C build
        meson install -C build
        rm -rf /tmp/platform2
    '

    # Strip build-only dependencies so the final rootfs tarball stays lean
    chroot "$CHROOT_DIR" env DEBIAN_FRONTEND=noninteractive \
        apt-get purge -y --auto-remove $SOMMELIER_BUILD_DEPS || true
        echo "[R6.1] Verifying sommelier shared libraries & rsvg-convert..."
if chroot "$CHROOT_DIR" ldd /usr/local/bin/sommelier | grep -q "not found"; then
    chroot "$CHROOT_DIR" ldd /usr/local/bin/sommelier | grep "not found"
    echo "ERROR: sommelier has missing shared libraries!"
    exit 1
fi
if [ ! -x "$CHROOT_DIR/usr/bin/rsvg-convert" ]; then
    echo "ERROR: rsvg-convert (librsvg2-bin) is missing!"
    exit 1
fi
    chroot "$CHROOT_DIR" apt-get clean || true

    if [ ! -x "$CHROOT_DIR/usr/local/bin/sommelier" ]; then
        echo "ERROR: sommelier failed to build/install into /usr/local/bin/sommelier"
        exit 1
    fi
fi

# ==============================================================================
# [R7.0] SCRUB DEVICE NODES, COMPRESS ARCHIVE & GENERATE SHA256
# ==============================================================================
echo "[R7.0] Scrubbing special files and compressing $OUT_TAR..."
rm -rf "$CHROOT_DIR"/dev/*
find "$CHROOT_DIR" \( -type s -o -type p -o -type c -o -type b \) -delete 2>/dev/null || true

tar -czf "$OUT_TAR" -C "$STAGE_DIR" super_os
sha256sum "$OUT_TAR" > "${OUT_TAR}.sha256"

if [ -n "${SUDO_USER:-}" ]; then
    chown -R "$SUDO_USER:$SUDO_USER" "$OUT_DIR"
fi

echo "[+] Built: $(ls -lh "$OUT_TAR")"
