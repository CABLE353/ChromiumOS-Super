#!/bin/bash
# ChromiumOS Super - Auto-Running Metal Unlocker ISO Builder
# Outputs: dist/superos-unlocker.iso (+ .sha256)
# Usage:   sudo ./build_unlocker_iso.sh

set -euo pipefail

# ==============================================================================
# [I0.0] GUARDRAILS, DEPENDENCY CHECK, PATHS & CLEANUP TRAP
# ==============================================================================
if [ "$EUID" -ne 0 ]; then
    echo "ERROR: Please run this script with sudo."
    exit 1
fi

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
UNLOCKER_SCRIPT="$SCRIPT_DIR/superos-unlocker.sh"
ASSETS_DIR="$SCRIPT_DIR/assets"
OUT_DIR="$SCRIPT_DIR/dist"
OUT_ISO="$OUT_DIR/superos-unlocker.iso"
WORK_DIR=""
CHROOT_DIR=""

for tool in debootstrap mksquashfs grub-mkrescue grub-mkimage xorriso mformat; do
    if ! command -v "$tool" >/dev/null 2>&1; then
        echo "ERROR: Missing required host tool: '$tool'"
        echo "Install prerequisites on WSL2 with:"
        echo "  sudo apt-get update && sudo apt-get install -y debootstrap squashfs-tools xorriso grub-pc-bin grub-efi-amd64-bin grub-common mtools dosfstools vboot-utils vboot-kernel-utils"
        exit 1
    fi
done

if [ ! -f "$UNLOCKER_SCRIPT" ]; then
    echo "ERROR: $UNLOCKER_SCRIPT not found."
    exit 1
fi

if [ ! -d "$ASSETS_DIR" ]; then
    echo "ERROR: $ASSETS_DIR directory not found."
    exit 1
fi

unmount_chroot() {
    if [ -n "$CHROOT_DIR" ] && [ -d "$CHROOT_DIR" ]; then
        for mnt in dev/pts dev proc sys; do
            if mountpoint -q "$CHROOT_DIR/$mnt" 2>/dev/null; then
                umount "$CHROOT_DIR/$mnt" 2>/dev/null || umount -l "$CHROOT_DIR/$mnt" 2>/dev/null || true
            fi
        done
    fi
}

cleanup() {
    unmount_chroot
    if [ -n "$WORK_DIR" ] && [ -d "$WORK_DIR" ]; then
        rm -rf "$WORK_DIR" 2>/dev/null || true
    fi
}
trap cleanup EXIT

WORK_DIR=$(mktemp -d /tmp/superos_iso.XXXXXX)
CHROOT_DIR="$WORK_DIR/chroot"
ISO_DIR="$WORK_DIR/iso"
mkdir -p "$CHROOT_DIR" "$ISO_DIR/live" "$ISO_DIR/boot/grub" "$OUT_DIR"

# ==============================================================================
# [I1.0] MINIMAL DEBIAN BOOKWORM ROOTFS & LIVE KERNEL STACK
# ==============================================================================
echo "[I1.0] Bootstrapping minimal Debian Bookworm live system..."
debootstrap --arch=amd64 --variant=minbase bookworm "$CHROOT_DIR" http://deb.debian.org/debian

mount --bind /dev     "$CHROOT_DIR/dev"
mount --bind /dev/pts "$CHROOT_DIR/dev/pts"
mount --bind /proc    "$CHROOT_DIR/proc"
mount --bind /sys     "$CHROOT_DIR/sys"

cp -L /etc/resolv.conf "$CHROOT_DIR/etc/resolv.conf" 2>/dev/null || true
echo "superos-unlocker" > "$CHROOT_DIR/etc/hostname"
echo "127.0.0.1 localhost superos-unlocker" > "$CHROOT_DIR/etc/hosts"

echo "[I1.0] Installing live kernel, live-boot, storage drivers & unlocker tools..."
chroot "$CHROOT_DIR" env DEBIAN_FRONTEND=noninteractive LC_ALL=C.UTF-8 LANG=C.UTF-8 \
    apt-get update -y

chroot "$CHROOT_DIR" env DEBIAN_FRONTEND=noninteractive LC_ALL=C.UTF-8 LANG=C.UTF-8 \
    apt-get install -y --no-install-recommends \
    linux-image-amd64 live-boot systemd-sysv udev kmod \
    bash coreutils findutils util-linux e2fsprogs dosfstools cgpt \
    vboot-utils vboot-kernel-utils \
    sed gawk grep pciutils usbutils

chroot "$CHROOT_DIR" apt-get clean
unmount_chroot

# ==============================================================================
# [I2.0] EMBED SUPEROS-UNLOCKER.SH, ASSETS & OFFLINE BOOTX64.EFI
# ==============================================================================
echo "[I2.0] Embedding superos-unlocker.sh, assets & forging offline bootx64.efi..."
mkdir -p "$CHROOT_DIR/opt/superos/assets"
cp "$UNLOCKER_SCRIPT" "$CHROOT_DIR/opt/superos/superos-unlocker.sh"
sed -i 's/\r$//' "$CHROOT_DIR/opt/superos/superos-unlocker.sh"
chmod 0755 "$CHROOT_DIR/opt/superos/superos-unlocker.sh"

cp -a "$ASSETS_DIR/." "$CHROOT_DIR/opt/superos/assets/"

# Always bundle a fresh offline GRUB bootx64.efi so [U5.3] needs no network or grub-mkimage
grub-mkimage -O x86_64-efi -o "$CHROOT_DIR/opt/superos/assets/bootx64.efi" -p /efi/boot \
    part_gpt fat ext2 normal boot linux configfile loopback chain \
    efifwsetup efi_gop efi_uga ls search search_label search_fs_uuid \
    search_fs_file echo test all_video minicmd

# ==============================================================================
# [I3.0] AUTO-DETECTION & HANDS-FREE UNLOCKER LAUNCHER (/usr/local/bin/superos-autorun.sh)
# ==============================================================================
echo "[I3.0] Writing /usr/local/bin/superos-autorun.sh..."
cat << 'EOF_AUTORUN' > "$CHROOT_DIR/usr/local/bin/superos-autorun.sh"
#!/bin/bash
# ChromiumOS Super - Automatic Metal Unlocker Live Runner

set -uo pipefail

part_path() {
    local dev="$1" num="$2"
    if [[ "$dev" =~ [0-9]$ ]]; then
        echo "${dev}p${num}"
    else
        echo "${dev}${num}"
    fi
}

clear
echo "============================================================"
echo "        ChromiumOS Super - USB Metal Unlocker (Live)        "
echo "============================================================"
echo "[*] Scanning storage devices for ChromeOS Flex..."
udevadm settle --timeout=10 2>/dev/null || sleep 2

# Identify the live USB/CD backing disk so we never touch it
LIVE_SRC=$(findmnt -no SOURCE /run/live/medium 2>/dev/null || findmnt -no SOURCE /lib/live/mount/medium 2>/dev/null || true)
LIVE_DISK=""
if [ -n "$LIVE_SRC" ] && [ -b "$LIVE_SRC" ]; then
    PK=$(lsblk -no PKNAME "$LIVE_SRC" 2>/dev/null | head -n1 || true)
    if [ -n "$PK" ]; then
        LIVE_DISK="/dev/$PK"
    else
        LIVE_DISK="$LIVE_SRC"
    fi
fi

# Scan all real disks for ChromeOS Flex partition labels (p12=EFI-SYSTEM, p3=ROOT-A)
CANDIDATES=()
while IFS= read -r dev; do
    [ -n "$dev" ] || continue
    [[ "$dev" == /dev/loop* || "$dev" == /dev/ram* || "$dev" == /dev/sr* || "$dev" == /dev/zram* ]] && continue
    [ "$dev" = "$LIVE_DISK" ] && continue

    P12=$(part_path "$dev" 12)
    P3=$(part_path "$dev" 3)
    if [ -b "$P12" ] && [ -b "$P3" ]; then
        L12=$(blkid -o value -s PARTLABEL "$P12" 2>/dev/null || true)
        L3=$(blkid -o value -s PARTLABEL "$P3" 2>/dev/null || true)
        if [ "$L12" = "EFI-SYSTEM" ] && [ "$L3" = "ROOT-A" ]; then
            CANDIDATES+=("$dev")
        fi
    fi
done < <(lsblk -dn -o PATH,TYPE | awk '$2=="disk"{print $1}')

TARGET=""

if [ "${#CANDIDATES[@]}" -eq 0 ]; then
    echo ""
    echo "[!] No installed ChromeOS Flex drive detected."
    echo "    Make sure ChromeOS Flex is installed on an internal drive first."
    echo ""
    lsblk -o NAME,SIZE,TYPE,TRAN,MODEL,PARTLABEL
    echo ""
    echo "Dropping to root shell. You can run manually:"
    echo "  /opt/superos/superos-unlocker.sh /dev/<disk>"
    exit 0

elif [ "${#CANDIDATES[@]}" -eq 1 ]; then
    TARGET="${CANDIDATES[0]}"
    echo ""
    echo "[+] Detected ChromeOS Flex disk:"
    lsblk -d -o PATH,SIZE,TRAN,MODEL "$TARGET" | sed 's/^/    /'
    echo ""
    echo "    - Patches EFI-SYSTEM (p12) and active ROOT-A/B only"
    echo "    - STATE (p1) user data remains 100% untouched"
    echo ""

    for sec in 5 4 3 2 1; do
        printf "\r[*] Auto-unlocking %s in %ds (ENTER = start now, 'c' = cancel to shell)... " "$TARGET" "$sec"
        KEY=""
        if read -r -t 1 -n 1 KEY; then
            echo ""
            if [[ "${KEY,,}" == "c" ]] || [[ "${KEY,,}" == "q" ]]; then
                echo "[*] Cancelled. Dropping to root shell."
                exit 0
            else
                break
            fi
        fi
    done
    echo ""

else
    echo ""
    echo "[*] Multiple ChromeOS Flex disks detected:"
    for i in "${!CANDIDATES[@]}"; do
        IDX=$((i + 1))
        INFO=$(lsblk -dn -o PATH,SIZE,TRAN,MODEL "${CANDIDATES[$i]}")
        echo "    [$IDX] $INFO"
    done
    echo ""
    read -r -p "Select drive number [1-${#CANDIDATES[@]}] (or 'q' for shell): " CHOICE
    if [[ "$CHOICE" =~ ^[0-9]+$ ]] && [ "$CHOICE" -ge 1 ] && [ "$CHOICE" -le "${#CANDIDATES[@]}" ]; then
        TARGET="${CANDIDATES[$((CHOICE - 1))]}"
    else
        echo "[*] Cancelled. Dropping to root shell."
        exit 0
    fi
fi

echo ""
if bash /opt/superos/superos-unlocker.sh "$TARGET"; then
    echo ""
    echo "============================================================"
    echo "  [+] METAL UNLOCK SUCCEEDED ON $TARGET!"
    echo "============================================================"
    echo "  Next steps:"
    echo "    1. Unplug this USB drive."
    echo "    2. Ensure UEFI Secure Boot is OFF in BIOS/UEFI."
    echo "    3. Boot ChromeOS Flex, open Crosh (Ctrl+Alt+T) -> 'shell'"
    echo "    4. Run: sudo superos-install"
    echo "============================================================"
    echo ""
    read -r -p "Unplug USB and press ENTER to reboot (or type 's' for shell): " ACTION
    if [[ "${ACTION,,}" != "s" ]]; then
        sync
        systemctl reboot -i || reboot -f
    fi
else
    echo ""
    echo "============================================================"
    echo "  [!] UNLOCKER FAILED — INSPECT ERRORS ABOVE"
    echo "============================================================"
    echo "Dropping to root shell."
fi
EOF_AUTORUN
chmod 0755 "$CHROOT_DIR/usr/local/bin/superos-autorun.sh"

# ==============================================================================
# [I4.0] CONFIGURE TTY1 ROOT AUTOLOGIN & ONE-SHOT PROFILE LAUNCH
# ==============================================================================
echo "[I4.0] Configuring tty1 autologin and one-shot auto-launcher..."
mkdir -p "$CHROOT_DIR/etc/systemd/system/getty@tty1.service.d"
cat << 'EOF_GETTY' > "$CHROOT_DIR/etc/systemd/system/getty@tty1.service.d/autologin.conf"
[Service]
ExecStart=
ExecStart=-/sbin/agetty --autologin root --noclear %I $TERM
EOF_GETTY

cat << 'EOF_PROFILE' > "$CHROOT_DIR/root/.profile"
export PATH="/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"
if [ "$(tty 2>/dev/null)" = "/dev/tty1" ] && [ -z "${SUPEROS_AUTORUN_DONE:-}" ]; then
    export SUPEROS_AUTORUN_DONE=1
    /usr/local/bin/superos-autorun.sh
fi
EOF_PROFILE

# ==============================================================================
# [I5.0] EXTRACT KERNEL/INITRD, SCRUB CHROOT & BUILD SQUASHFS
# ==============================================================================
echo "[I5.0] Copying kernel & initrd into ISO tree and packing filesystem.squashfs..."
VMLINUZ=$(ls -1v "$CHROOT_DIR"/boot/vmlinuz-* | tail -n1)
INITRD=$(ls -1v "$CHROOT_DIR"/boot/initrd.img-* | tail -n1)

cp "$VMLINUZ" "$ISO_DIR/live/vmlinuz"
cp "$INITRD"  "$ISO_DIR/live/initrd.img"

# Scrub redundant files to keep the ISO lean
rm -rf "$CHROOT_DIR"/boot/* \
       "$CHROOT_DIR"/var/lib/apt/lists/* \
       "$CHROOT_DIR"/var/cache/apt/archives/* \
       "$CHROOT_DIR"/usr/share/doc/* \
       "$CHROOT_DIR"/usr/share/man/* \
       "$CHROOT_DIR"/tmp/*

mksquashfs "$CHROOT_DIR" "$ISO_DIR/live/filesystem.squashfs" \
    -comp xz -b 1M -no-recovery -noappend

# ==============================================================================
# [I6.0] WRITE GRUB CONFIG & GENERATE HYBRID UEFI + BIOS ISO
# ==============================================================================
echo "[I6.0] Generating hybrid UEFI + Legacy BIOS ISO: $OUT_ISO..."
cat << 'EOF_GRUB' > "$ISO_DIR/boot/grub/grub.cfg"
set default=0
set timeout=2

menuentry "ChromiumOS Super - Auto Metal Unlocker" {
    linux /live/vmlinuz boot=live quiet loglevel=3
    initrd /live/initrd.img
}

menuentry "ChromiumOS Super - Verbose / Debug Boot" {
    linux /live/vmlinuz boot=live
    initrd /live/initrd.img
}
EOF_GRUB

grub-mkrescue -o "$OUT_ISO" "$ISO_DIR"
sha256sum "$OUT_ISO" > "${OUT_ISO}.sha256"

if [ -n "${SUDO_USER:-}" ]; then
    chown -R "$SUDO_USER:$SUDO_USER" "$OUT_DIR"
fi

echo ""
echo "[+] Built: $(ls -lh "$OUT_ISO")"
echo "    Flash to USB with Rufus (DD or ISO mode), BalenaEtcher, Ventoy, or dd."
