#!/bin/bash
# ChromiumOS Super - USB Metal Unlocker
# Unlocks an ALREADY-INSTALLED ChromeOS Flex disk (p12 EFI + active ROOT-A/B).
# Leaves STATE (p1) 100% untouched.
#
# Usage:
#   sudo ./superos-unlocker.sh /dev/sdX          # Real SATA/USB SSD
#   sudo ./superos-unlocker.sh /dev/nvme0n1      # Real NVMe SSD
#   sudo ./superos-unlocker.sh /dev/loop0        # VM virtual disk test

set -euo pipefail

# ==============================================================================
# [U0.0] GUARDRAILS, ARGUMENTS & CLEANUP TRAP
# ==============================================================================
if [ "$EUID" -ne 0 ]; then
    echo "ERROR: Please run with sudo."
    exit 1
fi

TARGET_DEV="${1:-}"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ASSETS_DIR="$SCRIPT_DIR/assets"
SUPEROS_GITHUB_REPO="${SUPEROS_GITHUB_REPO:-CABLE353/ChromiumOS-Super}"
SUPEROS_VERSION="$(tr -d '\r\n ' < "$SCRIPT_DIR/VERSION" 2>/dev/null || echo "v0.2.1")"
DEFAULT_ROOTFS_URL="${SUPEROS_ROOTFS_URL:-http://192.168.1.156:8080/superos-rootfs.tar.gz}"

if [ -z "$TARGET_DEV" ] || [ ! -b "$TARGET_DEV" ]; then
    echo "Usage: sudo $0 <target-disk-device>"
    echo ""
    echo "Detected disks:"
    lsblk -d -o NAME,SIZE,MODEL,TRAN | sed 's/^/  /'
    exit 1
fi

part_path() {
    local dev="$1" num="$2"
    if [[ "$dev" =~ [0-9]$ ]]; then
        echo "${dev}p${num}"
    else
        echo "${dev}${num}"
    fi
}

MNT_ROOT="/mnt/superos_unlock_root"
MNT_EFI="/mnt/superos_unlock_efi"

cleanup() {
    umount "$MNT_ROOT" "$MNT_EFI" 2>/dev/null || \
        umount -l "$MNT_ROOT" "$MNT_EFI" 2>/dev/null || true
    rmdir "$MNT_ROOT" "$MNT_EFI" 2>/dev/null || true
}
trap cleanup EXIT
# ==============================================================================
# [U1.0] TARGET DISK VERIFICATION & ACTIVE SLOT DETECTION (A vs B)
# ==============================================================================
EFI_PART=$(part_path "$TARGET_DEV" 12)
ROOT_A=$(part_path "$TARGET_DEV" 3)
ROOT_B=$(part_path "$TARGET_DEV" 5)

for p in "$EFI_PART" "$ROOT_A"; do
    if [ ! -b "$p" ]; then
        echo "ERROR: $p not found. Are you sure $TARGET_DEV has ChromeOS Flex installed?"
        exit 1
    fi
done

EFI_LABEL=$(blkid -o value -s PARTLABEL "$EFI_PART" 2>/dev/null || true)
ROOTA_LABEL=$(blkid -o value -s PARTLABEL "$ROOT_A" 2>/dev/null || true)
if [ "$EFI_LABEL" != "EFI-SYSTEM" ] || [ "$ROOTA_LABEL" != "ROOT-A" ]; then
    echo "ERROR: Partition labels on $TARGET_DEV do not match ChromeOS Flex (p12='$EFI_LABEL', p3='$ROOTA_LABEL')."
    echo "Refusing to modify this disk."
    exit 1
fi

ACTIVE_SLOT="A"
ACTIVE_ROOT="$ROOT_A"
if command -v cgpt &>/dev/null && [ -b "$ROOT_B" ]; then
    PRIO_A=$(cgpt show -i 2 -P "$TARGET_DEV" 2>/dev/null || echo 1)
    PRIO_B=$(cgpt show -i 4 -P "$TARGET_DEV" 2>/dev/null || echo 0)
    if [ "$PRIO_B" -gt "$PRIO_A" ]; then
        ACTIVE_SLOT="B"
        ACTIVE_ROOT="$ROOT_B"
    fi
fi

echo "=================================================="
echo "  ChromiumOS Super - USB Metal Unlocker"
echo "=================================================="
echo "  Target Disk  : $TARGET_DEV"
echo "  EFI Partition: $EFI_PART (EFI-SYSTEM)"
echo "  Active Root  : $ACTIVE_ROOT (ROOT-$ACTIVE_SLOT)"
echo "  Assets Dir   : $ASSETS_DIR"
echo "  STATE (p1)   : UNTOUCHED"
echo "=================================================="

# ==============================================================================
# [U2.0] UNLOCK READ-ONLY BIT & MOUNT ACTIVE ROOT + EFI
# ==============================================================================
echo "[U2.0] Clearing ChromeOS read-only bit and mounting $ACTIVE_ROOT + $EFI_PART..."
printf '\000' | dd of="$ACTIVE_ROOT" seek=$((0x464 + 3)) conv=notrunc count=1 bs=1 2>/dev/null
e2fsck -fy "$ACTIVE_ROOT" || true

mkdir -p "$MNT_ROOT" "$MNT_EFI"
mount "$ACTIVE_ROOT" "$MNT_ROOT"
mount "$EFI_PART" "$MNT_EFI"

# ==============================================================================
# [U3.0] UPDATE FREEZE & CUSTOM ANIMATED BOOT SPLASH
# ==============================================================================
# --- [U3.1] Freeze Stock Update Engine ---
echo "[U3.1] Freezing stock update-engine so Flex cannot re-lock EFI..."
echo "manual" > "$MNT_ROOT/etc/init/update-engine.override"

# --- [U3.2] Dynamic Boot Splash Injector ---
echo "[U3.2] Injecting custom animated boot splash..."
ANIM_DIR="$ASSETS_DIR/splash_animation"
CROS_ASSETS="$MNT_ROOT/usr/share/chromeos-assets"

if [ -d "$ANIM_DIR" ] && ls "$ANIM_DIR"/*.png 1>/dev/null 2>&1; then
    mapfile -t SRC_FRAMES < <(ls -1v "$ANIM_DIR"/*.png)
    TOTAL_FRAMES=${#SRC_FRAMES[@]}
    if [ "$TOTAL_FRAMES" -ge 100 ]; then
        PAD_WIDTH=3
    else
        PAD_WIDTH=2
    fi

    mapfile -t SPLASH_DIRS < <(
        {
            find "$CROS_ASSETS" -type f -name 'boot_splash_frame*.png' -printf '%h\n' 2>/dev/null || true
            for d in \
                "$CROS_ASSETS/images_100_percent" \
                "$CROS_ASSETS/images_200_percent" \
                "$CROS_ASSETS/animated_splash_screen/splash_100_percent" \
                "$CROS_ASSETS/animated_splash_screen/splash_200_percent"; do
                [ -d "$d" ] && echo "$d"
            done
        } | sort -u
    )

    if [ ${#SPLASH_DIRS[@]} -eq 0 ]; then
        echo "       [!] WARNING: No splash asset directories found under $CROS_ASSETS!"
    else
        for IMG_DIR in "${SPLASH_DIRS[@]}"; do
            rm -f "$IMG_DIR"/boot_splash_frame*.png
            IDX=0
            for frame in "${SRC_FRAMES[@]}"; do
                F_NUM=$(printf "%0${PAD_WIDTH}d" "$IDX")
                cp "$frame" "$IMG_DIR/boot_splash_frame${F_NUM}.png"
                chown 0:0 "$IMG_DIR/boot_splash_frame${F_NUM}.png"
                chmod 0644 "$IMG_DIR/boot_splash_frame${F_NUM}.png"
                IDX=$((IDX + 1))
            done
            echo "       -> Patched ${IMG_DIR#$MNT_ROOT} ($TOTAL_FRAMES frames, ${PAD_WIDTH}-digit padding)"
        done

        if [ "$PAD_WIDTH" -eq 3 ] && [ -f "$MNT_ROOT/etc/init/boot-splash.conf" ]; then
            sed -i 's/boot_splash_frame01\.png/boot_splash_frame001.png/g' "$MNT_ROOT/etc/init/boot-splash.conf"
        fi
    fi
else
    echo "       [!] WARNING: No PNG frames found in $ANIM_DIR. Keeping stock splash."
fi

# ==============================================================================
# [U4.0] INJECT HOST SCRIPTS & UPSTART DAEMONS
# ==============================================================================
mkdir -p "$MNT_ROOT/etc/profile.d" "$MNT_ROOT/etc/init"

# --- [U4.1a] /usr/bin/install-superos (Guarded First-Time Installer) ---
echo "[U4.1a] Writing /usr/bin/install-superos (+ superos-install symlink)..."
echo "$SUPEROS_VERSION" > "$MNT_ROOT/etc/superos-version"
chmod 0644 "$MNT_ROOT/etc/superos-version"

cat << 'EOF_INSTALL' > "$MNT_ROOT/usr/bin/install-superos"
#!/bin/bash
# ChromiumOS Super - First-Time Debian Layer Installer (Anti-Wipe Protected)
set -euo pipefail

GITHUB_REPO="__GITHUB_REPO__"
DEFAULT_URL="https://github.com/${GITHUB_REPO}/releases/latest/download/superos-rootfs.tar.gz"
TARGET_DIR="/usr/local/super_os"
UPGRADE_DIR="/usr/local/super_os.new"
STAGING_DIR="/usr/local/.super_os_staging"
TMP_ARCHIVE="/usr/local/.superos-rootfs.tar.gz"

WIPE_MODE=false
URL=""

for arg in "$@"; do
    case "$arg" in
        --reinstall-wipe) WIPE_MODE=true ;;
        -h|--help)
            echo "Usage: sudo install-superos [url] [--reinstall-wipe]"
            echo "  Installs the Debian layer once. Refuses to overwrite an existing install."
            echo "  To update host configs & tools without touching Debian, run: sudo update-superos"
            exit 0
            ;;
        *) URL="$arg" ;;
    esac
done
URL="${URL:-$DEFAULT_URL}"

[ "$EUID" -eq 0 ] || { echo "ERROR: Run with sudo: sudo install-superos"; exit 1; }
[ ! -f /etc/debian_version ] || { echo "ERROR: Type 'exit' to return to ChromeOS Host Shell first."; exit 1; }
[ -d /usr/local ] || { echo "ERROR: /usr/local is missing. Verify cros_debug is active."; exit 1; }

# Hard anti-wipe guard
if [ -x "$TARGET_DIR/bin/bash" ] || [ -d "$TARGET_DIR/etc" ]; then
    if [ "$WIPE_MODE" != true ]; then
        echo "============================================================"
        echo "  [!] BLOCKED: SuperOS Debian is already installed at $TARGET_DIR"
        echo "============================================================"
        echo "  Running install-superos again would WIPE your installed apps"
        echo "  (Steam, games, dotfiles, etc.)."
        echo ""
        echo "  - To safely update host configs & SuperOS tools, run:"
        echo "      sudo update-superos"
        echo "  - If you intentionally want a factory wipe of Debian, run:"
        echo "      sudo install-superos --reinstall-wipe"
        exit 1
    fi

    echo "WARNING: --reinstall-wipe will permanently erase $TARGET_DIR and all Debian apps/data."
    read -r -p "Type WIPE (all caps) to continue: " CONFIRM
    [ "$CONFIRM" = "WIPE" ] || { echo "Aborted. Nothing was modified."; exit 1; }
fi

cleanup_tmp() { rm -rf "$STAGING_DIR" "$TMP_ARCHIVE" 2>/dev/null || true; }
trap cleanup_tmp EXIT

IS_LIVE=false
if mountpoint -q "$TARGET_DIR/proc" 2>/dev/null || \
   mountpoint -q "$TARGET_DIR/dev" 2>/dev/null || \
   pgrep -f "superos_sshd_config|super-bridge\.py" >/dev/null 2>&1; then
    IS_LIVE=true
fi

echo "[1/3] Downloading SuperOS Debian rootfs..."
echo "      Source: $URL"
curl -fL --progress-bar "$URL" -o "$TMP_ARCHIVE"

echo "[2/3] Extracting payload..."
rm -rf "$STAGING_DIR"
mkdir -p "$STAGING_DIR"
tar -xpf "$TMP_ARCHIVE" -C "$STAGING_DIR"
[ -x "$STAGING_DIR/super_os/bin/bash" ] || { echo "ERROR: Archive missing super_os/bin/bash."; exit 1; }

if [ "$IS_LIVE" = true ]; then
    echo "[3/3] Staging clean reinstall at $UPGRADE_DIR..."
    rm -rf "$UPGRADE_DIR"
    mv "$STAGING_DIR/super_os" "$UPGRADE_DIR"
    sync
    echo "[+] Clean reinstall staged. Run 'sudo reboot' to swap it in."
else
    echo "[3/3] Installing fresh rootfs into $TARGET_DIR..."
    rm -rf "$TARGET_DIR" "$UPGRADE_DIR"
    mv "$STAGING_DIR/super_os" "$TARGET_DIR"
    sync
    echo "[+] SuperOS installed! Run 'sudo reboot' once to activate all services."
fi
EOF_INSTALL

sed -i "s|__GITHUB_REPO__|${SUPEROS_GITHUB_REPO}|g" "$MNT_ROOT/usr/bin/install-superos"
chmod 0755 "$MNT_ROOT/usr/bin/install-superos"
ln -sf /usr/bin/install-superos "$MNT_ROOT/usr/bin/superos-install"

# --- [U4.1b] /usr/bin/update-superos (GitHub OTA: Host Configs & External Tools Only) ---
echo "[U4.1b] Writing /usr/bin/update-superos..."
cat << 'EOF_UPDATE' > "$MNT_ROOT/usr/bin/update-superos"
#!/bin/bash
# ChromiumOS Super - Non-Destructive Host & Tooling OTA Updater
# Updates host Upstart .conf files, Crosh hooks, /usr/bin/*-superos, and
# external wrapper tools ONLY. Never touches Debian packages or /home/chronos.
set -euo pipefail

GITHUB_REPO="__GITHUB_REPO__"
VERSION_FILE="/etc/superos-version"
CHROOT="/usr/local/super_os"
FORCE=false
CUSTOM_URL=""

while [ $# -gt 0 ]; do
    case "$1" in
        --force) FORCE=true; shift ;;
        --url)   CUSTOM_URL="${2:-}"; shift 2 ;;
        -h|--help)
            echo "Usage: sudo update-superos [--force] [--url <tarball-url>]"
            exit 0
            ;;
        *) echo "Unknown argument: $1"; exit 1 ;;
    esac
done

[ "$EUID" -eq 0 ] || { echo "ERROR: Run with sudo: sudo update-superos"; exit 1; }
[ ! -f /etc/debian_version ] || { echo "ERROR: Type 'exit' to return to ChromeOS Host Shell first."; exit 1; }

CURRENT_VER="$(tr -d '\r\n ' < "$VERSION_FILE" 2>/dev/null || echo "none")"
TARGET_VER="custom"
ASSET_URL="$CUSTOM_URL"

if [ -z "$ASSET_URL" ]; then
    echo "[1/4] Checking GitHub Releases ($GITHUB_REPO)..."
    API_URL="https://api.github.com/repos/${GITHUB_REPO}/releases/latest"
    RELEASE_JSON=$(curl -fsSL -H "Accept: application/vnd.github+json" "$API_URL")

    TARGET_VER=$(printf '%s\n' "$RELEASE_JSON" | sed -n 's/.*"tag_name"[[:space:]]*:[[:space:]]*"\([^"]*\)".*/\1/p' | head -n1)
    ASSET_URL=$(printf '%s\n' "$RELEASE_JSON" | sed -n 's/.*"browser_download_url"[[:space:]]*:[[:space:]]*"\([^"]*superos-host-update\.tar\.gz\)".*/\1/p' | head -n1)

    if [ -z "$TARGET_VER" ] || [ -z "$ASSET_URL" ]; then
        echo "ERROR: Could not find 'superos-host-update.tar.gz' in the latest GitHub release."
        exit 1
    fi

    echo "      Installed : $CURRENT_VER"
    echo "      Latest    : $TARGET_VER"
    if [ "$CURRENT_VER" = "$TARGET_VER" ] && [ "$FORCE" != true ]; then
        echo "[+] Already up to date ($CURRENT_VER). Pass --force to reinstall host files."
        exit 0
    fi
fi

WORK_DIR=$(mktemp -d /tmp/superos-update.XXXXXX)
ROOT_RW=false
cleanup() {
    rm -rf "$WORK_DIR" 2>/dev/null || true
    if [ "$ROOT_RW" = true ]; then
        sync
        mount -o remount,ro / 2>/dev/null || true
    fi
}
trap cleanup EXIT

echo "[2/4] Downloading host update payload..."
echo "      Source: $ASSET_URL"
curl -fL --progress-bar "$ASSET_URL" -o "$WORK_DIR/update.tar.gz"
tar -xzf "$WORK_DIR/update.tar.gz" -C "$WORK_DIR"

PAYLOAD="$WORK_DIR/superos-host-update"
[ -d "$PAYLOAD" ] || { echo "ERROR: Invalid update archive (missing superos-host-update/ folder)."; exit 1; }
[ -f "$PAYLOAD/VERSION" ] && TARGET_VER="$(tr -d '\r\n ' < "$PAYLOAD/VERSION")"

echo "[3/4] Remounting ChromeOS root read-write & updating host configs/tools..."
mount -o remount,rw /
ROOT_RW=true

# 1. Host Upstart configs (/etc/init/superos-*.conf)
if [ -d "$PAYLOAD/host/etc/init" ]; then
    cp -f "$PAYLOAD/host/etc/init"/superos-*.conf /etc/init/
    chmod 0644 /etc/init/superos-*.conf
fi

# 2. Host Crosh auto-entry hook
if [ -f "$PAYLOAD/host/etc/profile.d/99-superos-shell.sh" ]; then
    cp -f "$PAYLOAD/host/etc/profile.d/99-superos-shell.sh" /etc/profile.d/99-superos-shell.sh
    chmod 0644 /etc/profile.d/99-superos-shell.sh
fi

# 3. Host management commands
for cmd in install-superos update-superos; do
    if [ -f "$PAYLOAD/host/usr/bin/$cmd" ]; then
        cp -f "$PAYLOAD/host/usr/bin/$cmd" "/usr/bin/$cmd"
        chmod 0755 "/usr/bin/$cmd"
    fi
done
ln -sf /usr/bin/install-superos /usr/bin/superos-install

# 4. External wrapper tools inside Debian ONLY (Debian OS & /home/chronos untouched)
if [ -d "$CHROOT/usr/local/bin" ]; then
    for tool in super super-bridge.py update-superos superos-fix-bwrap superos-audio-feeder.py; do
        if [ -f "$PAYLOAD/debian-tools/$tool" ]; then
            cp -f "$PAYLOAD/debian-tools/$tool" "$CHROOT/usr/local/bin/$tool"
            chmod 0755 "$CHROOT/usr/local/bin/$tool"
        fi
    done
    if [ -x "$CHROOT/usr/bin/bwrap" ] && ! grep -aq "setuid use of bubblewrap is not supported" "$CHROOT/usr/bin/bwrap" 2>/dev/null; then
        chmod u+s "$CHROOT/usr/bin/bwrap" || true
    fi
fi

# 5. ChromeOS compositor hardware-overlay fix (prevents focus-loss flickering on Intel iGPUs)
touch /etc/chrome_dev.conf
grep -qxF -- "--enable-hardware-overlays=" /etc/chrome_dev.conf || \
    printf '\n--enable-hardware-overlays=\n' >> /etc/chrome_dev.conf
chmod 0644 /etc/chrome_dev.conf

# 6. Optional boot splash update
if [ -x "$PAYLOAD/apply-splash.sh" ]; then
    bash "$PAYLOAD/apply-splash.sh" "$PAYLOAD" || true
fi

echo "$TARGET_VER" > "$VERSION_FILE"
chmod 0644 "$VERSION_FILE"
[ -d "$CHROOT/etc" ] && cp -f "$VERSION_FILE" "$CHROOT/etc/superos-version" && chmod 0644 "$CHROOT/etc/superos-version" || true

echo "[4/4] Syncing and remounting ChromeOS root read-only..."
sync
mount -o remount,ro /
ROOT_RW=false

echo ""
echo "[+] SuperOS host & external tools updated to $TARGET_VER!"
echo "    Your Debian rootfs, Steam, and user files were NOT touched."
echo "    Run 'sudo reboot' to reload updated Upstart services."
EOF_UPDATE

sed -i "s|__GITHUB_REPO__|${SUPEROS_GITHUB_REPO}|g" "$MNT_ROOT/usr/bin/update-superos"
chmod 0755 "$MNT_ROOT/usr/bin/update-superos"


# --- [U4.2] /etc/profile.d/99-superos-shell.sh (Crosh Auto-Entry SSH Hook) ---
echo "[U4.2] Writing /etc/profile.d/99-superos-shell.sh..."
cat << 'EOF_PROFILE' > "$MNT_ROOT/etc/profile.d/99-superos-shell.sh"
# [U4.2] SuperOS Crosh Shell Hook (Connects to PID-1 Localhost SSH Bridge on 127.0.0.1:2222)
if [[ $- == *i* ]] && [ ! -f "/etc/debian_version" ] && [ -z "${SUPEROS_HOST_ONLY:-}" ]; then
    CHROOT="/usr/local/super_os"
    KEY="$CHROOT/home/chronos/.ssh/superos_local_key"

    _superos_port_up() {
        grep -qi '0100007F:08AE .* 0A' /proc/net/tcp 2>/dev/null || \
            (exec 3<>/dev/tcp/127.0.0.1/2222) 2>/dev/null
    }

    if [ -r "$KEY" ] && _superos_port_up; then
        SSH_OPTS=(
            -F /dev/null
            -q -t
            -p 2222
            -i "$KEY"
            -o StrictHostKeyChecking=no
            -o UserKnownHostsFile=/dev/null
            -o IdentitiesOnly=yes
            -o ConnectTimeout=3
            -o LogLevel=ERROR
        )

        clear
        echo "Starting SuperOS Environment..."
        echo ">>> Type 'exit' at any time to drop back to the bare-metal ChromeOS Host Shell."

        if command -v ssh >/dev/null 2>&1; then
            ssh "${SSH_OPTS[@]}" chronos@127.0.0.1
        elif [ -x "$CHROOT/lib64/ld-linux-x86-64.so.2" ] && [ -x "$CHROOT/usr/bin/ssh" ]; then
            "$CHROOT/lib64/ld-linux-x86-64.so.2" \
                --library-path "$CHROOT/lib/x86_64-linux-gnu:$CHROOT/usr/lib/x86_64-linux-gnu" \
                "$CHROOT/usr/bin/ssh" "${SSH_OPTS[@]}" chronos@127.0.0.1
        else
            echo "[!] No SSH client found on host or inside $CHROOT/usr/bin/ssh."
        fi

        echo ""
        echo "[!] SuperOS Container Closed. You are now on the bare-metal ChromeOS Host."
    elif [ -x "/usr/local/super_os.new/bin/bash" ]; then
        echo "[*] SuperOS update is staged at /usr/local/super_os.new. Run 'sudo reboot' to apply it."
    elif [ -x "$CHROOT/bin/bash" ]; then
        echo "[*] SuperOS is installed at $CHROOT, but the local SSH bridge (127.0.0.1:2222) is not running."
        echo "    Reboot once after installing/updating, or inspect: cat /run/superos-core.log"
    else
        echo "[*] SuperOS Debian layer not installed yet. Run: sudo superos-install"
    fi

    unset -f _superos_port_up
    unset CHROOT KEY SSH_OPTS
fi
EOF_PROFILE
chmod 0644 "$MNT_ROOT/etc/profile.d/99-superos-shell.sh"

# --- [U4.3] /etc/init/superos-core.conf (Core Mounts, D-Bus, PulseAudio, Samba & SSH Bridge) ---
echo "[U4.3] Writing /etc/init/superos-core.conf..."
cat << 'EOF_CORE' > "$MNT_ROOT/etc/init/superos-core.conf"
description "SuperOS Core Mounts, Session D-Bus, PulseAudio, Samba & Local SSH Bridge"
start on started system-services
task
script
    # --- [U4.3a] Logging & Atomic Staged Rootfs Swap ---
    exec >>/run/superos-core.log 2>&1
    echo "=== SuperOS Core Boot: $(date) ==="

    CHROOT="/usr/local/super_os"
    NEW_CHROOT="/usr/local/super_os.new"

    if [ -x "$NEW_CHROOT/bin/bash" ]; then
        echo "[U4.3a] Applying staged SuperOS rootfs update..."
        if [ -d "$CHROOT/home/chronos/SuperOS_Share" ] && [ ! -L "$CHROOT/home/chronos/SuperOS_Share" ]; then
            mkdir -p "$NEW_CHROOT/home/chronos/SuperOS_Share"
            cp -a "$CHROOT/home/chronos/SuperOS_Share/." "$NEW_CHROOT/home/chronos/SuperOS_Share/" 2>/dev/null || true
        fi
        rm -rf "$CHROOT"
        mv "$NEW_CHROOT" "$CHROOT"
        sync
    fi

    [ -x "$CHROOT/bin/bash" ] || { echo "[U4.3a] No rootfs at $CHROOT; exiting."; exit 0; }

    # --- [U4.3b] SUID/Exec Remount, Kernel Bind Mounts & DNS Sync ---
    mountpoint -q "$CHROOT" || mount --bind "$CHROOT" "$CHROOT"
    mount -o remount,suid,exec "$CHROOT"

    for dir in dev sys proc run run/chrome run/cras var/log/samba; do
        mkdir -p "$CHROOT/$dir"
    done
    mkdir -p "$CHROOT/dev/shm" "$CHROOT/dev/pts" "$CHROOT/tmp" "$CHROOT/tmp/.X11-unix"
    chmod 1777 "$CHROOT/tmp" "$CHROOT/tmp/.X11-unix"

    mountpoint -q "$CHROOT/dev" || mount --bind /dev "$CHROOT/dev"
    mountpoint -q "$CHROOT/dev/pts" || mount --bind /dev/pts "$CHROOT/dev/pts"
    mountpoint -q "$CHROOT/dev/shm" || mount --bind /dev/shm "$CHROOT/dev/shm"
    mountpoint -q "$CHROOT/sys" || mount --bind /sys "$CHROOT/sys"
    mountpoint -q "$CHROOT/proc" || mount --bind /proc "$CHROOT/proc"
    mountpoint -q "$CHROOT/run" || mount --bind /run "$CHROOT/run"
    if [ -d /run/chrome ]; then
        mountpoint -q "$CHROOT/run/chrome" || mount --bind /run/chrome "$CHROOT/run/chrome"
    fi
    if [ -d /run/cras ] && mountpoint -q /run/cras 2>/dev/null; then
        mountpoint -q "$CHROOT/run/cras" || mount --bind /run/cras "$CHROOT/run/cras"
    fi

    if [ -f /run/shill/resolv.conf ]; then
        ln -sf /run/shill/resolv.conf "$CHROOT/etc/resolv.conf" || true
    fi
    ln -sf /proc/self/mounts "$CHROOT/etc/mtab" || true

    # --- [U4.3c] Post-/run-Mount Runtime Directories (Must Stay After /run Bind Mount) ---
    mkdir -p "$CHROOT/run/sshd" "$CHROOT/run/samba" "$CHROOT/run/user/1000" "$CHROOT/run/superos-audio"
    chown 0:0 "$CHROOT/run/sshd"
    chmod 0755 "$CHROOT/run/sshd"
    chown 1000:1000 "$CHROOT/run/user/1000" "$CHROOT/run/superos-audio"
    chmod 0700 "$CHROOT/run/user/1000"
    chmod 0755 "$CHROOT/run/superos-audio"
    ln -sf /run/chrome/wayland-0 "$CHROOT/run/user/1000/wayland-0"

    # --- [U4.3d] Desktop Shortcuts Bind Mount, Drop-Box & Samba ---
    HOST_APP_DIR="/home/chronos/.local/share/applications"
    CHROOT_APP_DIR="$CHROOT/home/chronos/.local/share/applications"
    mkdir -p "$CHROOT_APP_DIR" "$HOST_APP_DIR" "$CHROOT/home/chronos/SuperOS_Share"
    chown 1000:1000 "$CHROOT/home/chronos"
    chmod 0755 "$CHROOT/home/chronos"
    chmod 0777 "$CHROOT/home/chronos/SuperOS_Share"
    chown -R 1000:1000 /home/chronos/.local 2>/dev/null || true
    mountpoint -q "$CHROOT_APP_DIR" || mount --bind "$HOST_APP_DIR" "$CHROOT_APP_DIR" || true

    if [ -x "$CHROOT/usr/sbin/smbd" ]; then
        chroot "$CHROOT" /usr/sbin/smbd -D || true
        chroot "$CHROOT" /usr/sbin/nmbd -D || true
    fi

    # --- [U4.3e] Persistent Session D-Bus & Debian PulseAudio FIFO Daemon ---
    if [ -x "$CHROOT/usr/bin/dbus-daemon" ]; then
        if ! pgrep -u 1000 -f "dbus-daemon.*user/1000/bus" >/dev/null 2>&1; then
            rm -f "$CHROOT/run/user/1000/bus"
            chroot --userspec=1000:1000 "$CHROOT" /usr/bin/dbus-daemon \
                --session --address="unix:path=/run/user/1000/bus" --fork --nopidfile || true
        fi
    fi

    if [ -x "$CHROOT/usr/bin/pulseaudio" ] && [ -f "$CHROOT/etc/pulse/superos.pa" ]; then
        rm -f "$CHROOT/run/superos-audio/playback.pcm" "$CHROOT/run/superos-audio/pulse.sock"
        chroot --userspec=1000:1000 "$CHROOT" /usr/bin/env HOME=/home/chronos XDG_RUNTIME_DIR=/run/user/1000 \
            /usr/bin/pulseaudio -n -F /etc/pulse/superos.pa --daemonize=yes --exit-idle-time=-1 --disallow-exit || true
        mkdir -p "$CHROOT/run/user/1000/pulse"
        chown 1000:1000 "$CHROOT/run/user/1000/pulse"
        ln -sf /run/superos-audio/pulse.sock "$CHROOT/run/user/1000/pulse/native"
        echo "[U4.3e] Debian PulseAudio FIFO bridge started at /run/superos-audio/"
    fi

    # --- [U4.3f] Localhost SSH Bridge (127.0.0.1:2222) ---
    if [ -x "$CHROOT/usr/sbin/sshd" ]; then
        SHADOW_PW=$(awk -F: '$1=="chronos"{print $2}' "$CHROOT/etc/shadow" 2>/dev/null || true)
        case "$SHADOW_PW" in
            ""|"!"*) chroot "$CHROOT" usermod -p '*' chronos || true ;;
        esac

        mkdir -p "$CHROOT/etc/ssh" "$CHROOT/home/chronos/.ssh"
        [ -f "$CHROOT/etc/ssh/ssh_host_ed25519_key" ] || \
            chroot "$CHROOT" ssh-keygen -t ed25519 -N "" -f /etc/ssh/ssh_host_ed25519_key >/dev/null 2>&1

        KEY_FILE="$CHROOT/home/chronos/.ssh/superos_local_key"
        AUTH_KEYS="$CHROOT/home/chronos/.ssh/authorized_keys"
        if [ ! -f "$KEY_FILE" ]; then
            chroot "$CHROOT" ssh-keygen -t ed25519 -N "" -f /home/chronos/.ssh/superos_local_key >/dev/null 2>&1
        fi
        if [ -f "${KEY_FILE}.pub" ]; then
            PUBKEY=$(cat "${KEY_FILE}.pub")
            touch "$AUTH_KEYS"
            grep -qxF "$PUBKEY" "$AUTH_KEYS" 2>/dev/null || echo "$PUBKEY" >> "$AUTH_KEYS"
        fi

        chown -R 1000:1000 "$CHROOT/home/chronos/.ssh"
        chmod 0700 "$CHROOT/home/chronos/.ssh"
        chmod 0600 "$KEY_FILE" "$AUTH_KEYS"

        cat << 'EOF_SSH' > "$CHROOT/etc/ssh/superos_sshd_config"
Port 2222
ListenAddress 127.0.0.1
PidFile /run/superos-sshd.pid
HostKey /etc/ssh/ssh_host_ed25519_key
PubkeyAuthentication yes
PasswordAuthentication no
KbdInteractiveAuthentication no
ChallengeResponseAuthentication no
UsePAM no
AllowUsers chronos
AcceptEnv LANG LC_* TERM
PrintMotd no
Subsystem sftp internal-sftp
EOF_SSH

        if [ -f "$CHROOT/run/superos-sshd.pid" ]; then
            kill "$(cat "$CHROOT/run/superos-sshd.pid")" 2>/dev/null || true
            rm -f "$CHROOT/run/superos-sshd.pid"
        fi

        if chroot "$CHROOT" /usr/sbin/sshd -t -f /etc/ssh/superos_sshd_config; then
            chroot "$CHROOT" /usr/sbin/sshd -f /etc/ssh/superos_sshd_config
            echo "[U4.3f] SuperOS SSH bridge listening on 127.0.0.1:2222"
        else
            echo "[!] [U4.3f] sshd config validation failed!"
        fi
    else
        echo "[!] [U4.3f] $CHROOT/usr/sbin/sshd not found; rebuild rootfs with openssh-server."
    fi
end script
EOF_CORE
chmod 0644 "$MNT_ROOT/etc/init/superos-core.conf"

# --- [U4.4] /etc/init/superos-api.conf (Software Center API & Port Redirect) ---
echo "[U4.4] Writing /etc/init/superos-api.conf..."
cat << 'EOF_API' > "$MNT_ROOT/etc/init/superos-api.conf"
description "SuperOS Software Center API & Routing"
start on stopped superos-core
respawn
pre-start script
    [ -x /usr/local/super_os/usr/local/bin/super-bridge.py ] || { stop; exit 0; }
    mountpoint -q /usr/local/super_os/proc || { stop; exit 0; }
end script
script
    iptables -t nat -A OUTPUT -o lo -p tcp -d 127.0.0.1 --dport 18000:18999 -j REDIRECT --to-ports 8765 || true
    CHROOT="/usr/local/super_os"
    exec chroot --userspec=1000:1000 "$CHROOT" /usr/bin/env HOME=/home/chronos USER=chronos /bin/bash -c "python3 /usr/local/bin/super-bridge.py > /tmp/super-bridge.log 2>&1"
end script
post-stop script
    iptables -t nat -D OUTPUT -o lo -p tcp -d 127.0.0.1 --dport 18000:18999 -j REDIRECT --to-ports 8765 || true
end script
EOF_API
chmod 0644 "$MNT_ROOT/etc/init/superos-api.conf"

# --- [U4.5] /etc/init/superos-audio.conf (Non-Blocking On-Demand PulseAudio-to-CRAS Bridge) ---
echo "[U4.5] Writing /etc/init/superos-audio.conf..."
cat << 'EOF_AUDIO' > "$MNT_ROOT/etc/init/superos-audio.conf"
description "SuperOS Non-Blocking On-Demand PulseAudio-to-CRAS Audio Bridge"
start on stopped superos-core
respawn
pre-start script
    [ -x /usr/bin/cras_test_client ] || { stop; exit 0; }
    [ -x /usr/local/super_os/bin/bash ] || { stop; exit 0; }
end script
script
    CHROOT="/usr/local/super_os"
    PA_FIFO="/run/superos-audio/playback.pcm"
    CRAS_FIFO="/run/superos-audio/cras.pcm"
    FEEDER="/usr/local/bin/superos-audio-feeder.py"

    for _ in 1 2 3 4 5 6 7 8 9 10; do
        [ -p "$PA_FIFO" ] && [ -S /run/cras/.cras_socket ] && break
        sleep 1
    done
    [ -p "$PA_FIFO" ] || exit 0

    if [ -x "$CHROOT$FEEDER" ] && [ -x "$CHROOT/usr/bin/python3" ]; then
        rm -f "$CRAS_FIFO"
        mkfifo "$CRAS_FIFO"
        chown 1000:1000 "$CRAS_FIFO"
        chmod 0666 "$CRAS_FIFO"

        chroot --userspec=1000:1000 "$CHROOT" /usr/bin/python3 "$FEEDER" "$PA_FIFO" "$CRAS_FIFO" &
        FEEDER_PID=$!
        trap 'kill "$FEEDER_PID" 2>/dev/null || true; rm -f "$CRAS_FIFO"' EXIT TERM INT

        while [ -p "$CRAS_FIFO" ]; do
            /usr/bin/cras_test_client --playback_file - --rate 48000 --num_channels 2 --block_size 2048 < "$CRAS_FIFO" >/dev/null 2>&1 || true
            sleep 0.05
        done
    else
        while [ -p "$PA_FIFO" ]; do
            /usr/bin/cras_test_client --playback_file "$PA_FIFO" --rate 48000 --num_channels 2 --block_size 2048 >/dev/null 2>&1 || true
            sleep 2
        done
    fi
end script
post-stop script
    pkill -f "superos-audio-feeder.py" 2>/dev/null || true
    rm -f /run/superos-audio/cras.pcm
end script
EOF_AUDIO
chmod 0644 "$MNT_ROOT/etc/init/superos-audio.conf"

# --- [U4.6] /etc/init/superos-files.conf (Native ChromeOS MyFiles Bind Mount) ---
echo "[U4.6] Writing /etc/init/superos-files.conf..."
cat << 'EOF_FILES' > "$MNT_ROOT/etc/init/superos-files.conf"
description "SuperOS Native ChromeOS MyFiles Bind Mount"
start on start-user-session
stop on stopping-user-session

pre-start script
    CHROOT="/usr/local/super_os"
    TARGET="$CHROOT/home/chronos/MyFiles"
    for _ in 1 2 3 4 5; do
        [ -d /home/chronos/user/MyFiles ] && break
        sleep 1
    done
    [ -d /home/chronos/user/MyFiles ] && [ -d "$CHROOT/home/chronos" ] || exit 0
    REAL_MYFILES="$(readlink -f /home/chronos/user/MyFiles 2>/dev/null || echo /home/chronos/user/MyFiles)"
    mkdir -p "$TARGET"
    chown 1000:1000 "$TARGET"
    mountpoint -q "$TARGET" || mount --rbind "$REAL_MYFILES" "$TARGET"
end script

post-stop script
    TARGET="/usr/local/super_os/home/chronos/MyFiles"
    mountpoint -q "$TARGET" && umount -l "$TARGET" || true
end script
EOF_FILES
chmod 0644 "$MNT_ROOT/etc/init/superos-files.conf"

# --- [U4.7] ChromeOS Compositor Hardware-Overlay Fix ---
echo "[U4.7] Applying --enable-hardware-overlays= to /etc/chrome_dev.conf..."
touch "$MNT_ROOT/etc/chrome_dev.conf"
grep -qxF -- "--enable-hardware-overlays=" "$MNT_ROOT/etc/chrome_dev.conf" || \
    printf '\n--enable-hardware-overlays=\n' >> "$MNT_ROOT/etc/chrome_dev.conf"
chmod 0644 "$MNT_ROOT/etc/chrome_dev.conf"

# ==============================================================================
# [U5.0] EFI BOOTLOADER PATCHING (REVERSIBLE BACKUP + GRUB + CROS_DEBUG)
# ==============================================================================
# --- [U5.1] Backup Stock EFI Files ---
echo "[U5.1] Backing up original EFI bootloader..."
BACKUP_DIR="$MNT_EFI/efi/boot/.superos_backup"
if [ ! -d "$BACKUP_DIR" ]; then
    mkdir -p "$BACKUP_DIR"
    cp -a "$MNT_EFI/efi/boot/bootx64.efi" "$BACKUP_DIR/" 2>/dev/null || true
    cp -a "$MNT_EFI/efi/boot/grub.cfg" "$BACKUP_DIR/" 2>/dev/null || true
fi

# --- [U5.2] Patch GRUB & Syslinux Configs ---
echo "[U5.2] Patching GRUB & Syslinux configs (cros_debug + slot priorities)..."
for CFG in $(find "$MNT_EFI" "$MNT_ROOT/boot" -name "grub.cfg" 2>/dev/null); do
    sed -i \
        -e 's/^defaultA=.*/defaultA=0/' \
        -e 's/^defaultB=.*/defaultB=1/' \
        -e '/^[[:space:]]*linux / { /cros_debug/! s/cros_efi/cros_efi cros_debug/ }' \
        "$CFG"
    grep -q '^set prioA=' "$CFG" || sed -i '/^gptpriority .* prioA/i set prioA=15\nset prioB=0' "$CFG"
done

if [ -f "$MNT_EFI/syslinux/default.cfg" ]; then
    sed -i 's/chromeos-vhd\.A/chromeos-hd.A/g; s/chromeos-vhd\.B/chromeos-hd.B/g' "$MNT_EFI/syslinux/default.cfg"
fi
for SYSCFG in $(find "$MNT_EFI/syslinux" -name "*.cfg" 2>/dev/null); do
    sed -i '/^[[:space:]]*append / { /cros_debug/! s/cros_legacy/cros_legacy cros_debug/ }' "$SYSCFG"
done

# --- [U5.3] Install Offline or Forged GRUB bootx64.efi ---
echo "[U5.3] Installing generic GRUB bootx64.efi..."
if [ -f "$ASSETS_DIR/bootx64.efi" ]; then
    echo "       -> Copying bundled offline assets/bootx64.efi..."
    cp "$ASSETS_DIR/bootx64.efi" "$MNT_EFI/efi/boot/bootx64.efi"
elif command -v grub-mkimage &>/dev/null; then
    echo "       -> Forging generic GRUB bootx64.efi..."
    grub-mkimage -O x86_64-efi -o "$MNT_EFI/efi/boot/bootx64.efi" -p /efi/boot \
        part_gpt fat ext2 normal boot linux configfile loopback chain \
        efifwsetup efi_gop efi_uga ls search search_label search_fs_uuid \
        search_fs_file echo test all_video minicmd
else
    echo "ERROR: Neither assets/bootx64.efi nor grub-mkimage found!"
    exit 1
fi

[ -d "$MNT_ROOT/boot/efi/boot" ] && cp "$MNT_EFI/efi/boot/bootx64.efi" "$MNT_ROOT/boot/efi/boot/bootx64.efi"

# ==============================================================================
# [U6.0] CLEAN UNMOUNT & STRICT FILESYSTEM VERIFICATION
# ==============================================================================
echo "[U6.0] Unmounting and verifying $ACTIVE_ROOT..."
sync
umount "$MNT_ROOT"
umount "$MNT_EFI"
e2fsck -fy "$ACTIVE_ROOT" || true
e2fsck -fn "$ACTIVE_ROOT"
sync

echo ""
echo "[+] Metal Unlock complete on $TARGET_DEV (ROOT-$ACTIVE_SLOT)!"
echo "    1. Remove this USB and reboot into ChromeOS Flex."
echo "    2. Sign in, open Crosh (Ctrl+Alt+T) -> 'shell', and run: sudo superos-install"
echo "    3. Reboot once after install to activate mounts, D-Bus, Audio, Samba, API & SSH."
