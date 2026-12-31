#!/bin/bash
# ChromiumOS Super - Dual-Mode USB Metal Unlocker
# Supports:
#   1) ChromeOS Flex (Generic PC / MrChromebox Full ROM UEFI)
#   2) Chromebook (Stock ChromeOS — Dev Mode + RW_LEGACY / Depthcharge)
#
# Leaves STATE (p1) 100% untouched. Optionally offloads heavy app directories
# (Steam, Games, Flatpak, /opt, APT cache) to a secondary ext4 drive/SD card.
#
# Usage:
#   sudo ./superos-unlocker.sh                   # Auto-detect ChromeOS disk
#   sudo ./superos-unlocker.sh /dev/sdX          # SATA/USB SSD
#   sudo ./superos-unlocker.sh /dev/nvme0n1      # NVMe SSD
#   sudo ./superos-unlocker.sh /dev/mmcblk0      # Chromebook eMMC
#   sudo ./superos-unlocker.sh /dev/loop0        # VM virtual disk test

set -euo pipefail

# ==============================================================================
# [U0.0] GUARDRAILS, ARGUMENTS, AUTO-DETECT & CLEANUP TRAP
# ==============================================================================
if [ "$EUID" -ne 0 ]; then
    echo "ERROR: Please run with sudo."
    exit 1
fi

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ASSETS_DIR="$SCRIPT_DIR/assets"
SUPEROS_GITHUB_REPO="${SUPEROS_GITHUB_REPO:-CABLE353/ChromiumOS-Super}"
SUPEROS_VERSION="$(tr -d '\r\n ' < "$SCRIPT_DIR/VERSION" 2>/dev/null || echo "v1.0.0")"
DEFAULT_ROOTFS_URL="${SUPEROS_ROOTFS_URL:-http://192.168.1.156:8080/superos-rootfs.tar.gz}"

part_path() {
    local dev="$1" num="$2"
    if [[ "$dev" =~ [0-9]$ ]]; then
        echo "${dev}p${num}"
    else
        echo "${dev}${num}"
    fi
}

get_parent_disk() {
    local src="$1" pk
    [ -n "$src" ] || return 0
    pk="$(lsblk -no PKNAME "$src" 2>/dev/null | head -n1 | tr -d '[:space:]' || true)"
    if [ -n "$pk" ]; then
        echo "/dev/$pk"
    elif [ -b "$src" ]; then
        echo "$src"
    fi
}

TARGET_DEV="${1:-}"
if [ -n "$TARGET_DEV" ] && [ -b "$TARGET_DEV" ]; then
    TARGET_DEV="$(get_parent_disk "$TARGET_DEV")"
fi

# Auto-detect ChromeOS / Flex drive if no drive argument was passed
if [ -z "$TARGET_DEV" ]; then
    echo "[U0.0] No drive argument provided — scanning for ChromeOS disk..."
    LIVE_SRC=$(findmnt -no SOURCE /run/live/medium 2>/dev/null || findmnt -no SOURCE /lib/live/mount/medium 2>/dev/null || true)
    LIVE_DISK="$(get_parent_disk "$LIVE_SRC" || true)"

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

    if [ "${#CANDIDATES[@]}" -eq 1 ]; then
        TARGET_DEV="${CANDIDATES[0]}"
        echo "[U0.0] Auto-selected ChromeOS disk: $TARGET_DEV"
    elif [ "${#CANDIDATES[@]}" -gt 1 ]; then
        echo "[U0.0] Multiple ChromeOS disks found:"
        for i in "${!CANDIDATES[@]}"; do
            echo "  [$((i + 1))] $(lsblk -dn -o PATH,SIZE,TRAN,MODEL "${CANDIDATES[$i]}")"
        done
        read -r -p "Select drive [1-${#CANDIDATES[@]}]: " CHOICE
        if [[ "$CHOICE" =~ ^[0-9]+$ ]] && [ "$CHOICE" -ge 1 ] && [ "$CHOICE" -le "${#CANDIDATES[@]}" ]; then
            TARGET_DEV="${CANDIDATES[$((CHOICE - 1))]}"
        else
            echo "ERROR: Invalid selection."
            exit 1
        fi
    else
        echo "ERROR: No ChromeOS disk detected. Usage: sudo $0 <target-disk-device>"
        echo ""
        echo "Detected disks:"
        lsblk -d -o NAME,SIZE,MODEL,TRAN | sed 's/^/  /'
        exit 1
    fi
fi

if [ ! -b "$TARGET_DEV" ]; then
    echo "ERROR: '$TARGET_DEV' is not a valid block device."
    exit 1
fi

MNT_ROOT="/mnt/superos_unlock_root"
MNT_EFI="/mnt/superos_unlock_efi"
MNT_SEC="/mnt/superos_unlock_sec"

cleanup() {
    umount "$MNT_SEC" "$MNT_ROOT" "$MNT_EFI" 2>/dev/null || \
        umount -l "$MNT_SEC" "$MNT_ROOT" "$MNT_EFI" 2>/dev/null || true
    rmdir "$MNT_SEC" "$MNT_ROOT" "$MNT_EFI" 2>/dev/null || true
}
trap cleanup EXIT

# ==============================================================================
# [U1.0] TARGET DISK VERIFICATION & ACTIVE SLOT DETECTION (A vs B)
# ==============================================================================
EFI_PART=$(part_path "$TARGET_DEV" 12)
KERN_A=$(part_path "$TARGET_DEV" 2)
ROOT_A=$(part_path "$TARGET_DEV" 3)
KERN_B=$(part_path "$TARGET_DEV" 4)
ROOT_B=$(part_path "$TARGET_DEV" 5)

for p in "$EFI_PART" "$ROOT_A"; do
    if [ ! -b "$p" ]; then
        echo "ERROR: $p not found. Are you sure $TARGET_DEV has ChromeOS / ChromeOS Flex installed?"
        exit 1
    fi
done

EFI_LABEL=$(blkid -o value -s PARTLABEL "$EFI_PART" 2>/dev/null || true)
ROOTA_LABEL=$(blkid -o value -s PARTLABEL "$ROOT_A" 2>/dev/null || true)
if [ "$EFI_LABEL" != "EFI-SYSTEM" ] || [ "$ROOTA_LABEL" != "ROOT-A" ]; then
    echo "ERROR: Partition labels on $TARGET_DEV do not match ChromeOS (p12='$EFI_LABEL', p3='$ROOTA_LABEL')."
    echo "Refusing to modify this disk."
    exit 1
fi

ACTIVE_SLOT="A"
ACTIVE_ROOT="$ROOT_A"
ACTIVE_KERN="$KERN_A"
ACTIVE_KERN_NUM=2
INACTIVE_KERN_NUM=4
if command -v cgpt &>/dev/null && [ -b "$ROOT_B" ]; then
    PRIO_A=$(cgpt show -i 2 -P "$TARGET_DEV" 2>/dev/null || echo 1)
    PRIO_B=$(cgpt show -i 4 -P "$TARGET_DEV" 2>/dev/null || echo 0)
    if [ "$PRIO_B" -gt "$PRIO_A" ]; then
        ACTIVE_SLOT="B"
        ACTIVE_ROOT="$ROOT_B"
        ACTIVE_KERN="$KERN_B"
        ACTIVE_KERN_NUM=4
        INACTIVE_KERN_NUM=2
    fi
fi

# ==============================================================================
# [U1.5] INTERACTIVE SETUP WIZARD (DEVICE MODE + SECONDARY STORAGE OFFLOAD)
# ==============================================================================
echo "=================================================="
echo "  ChromiumOS Super - USB Metal Unlocker ($SUPEROS_VERSION)"
echo "=================================================="
echo "  Target Disk  : $TARGET_DEV (ROOT-$ACTIVE_SLOT)"
echo ""
echo "Select target device type:"
echo "  1) ChromeOS Flex  (Generic PC / MrChromebox Full ROM UEFI)"
echo "  2) Chromebook     (Stock ChromeOS — Dev Mode + RW_LEGACY)"
echo ""

DEVICE_MODE=""
while [ -z "$DEVICE_MODE" ]; do
    read -r -p "Enter choice [1/2]: " MODE_CHOICE
    case "$MODE_CHOICE" in
        1) DEVICE_MODE="flex" ;;
        2) DEVICE_MODE="chromebook" ;;
        *) echo "Please enter 1 or 2." ;;
    esac
done

# Check dm-verity status on stock Chromebook (automatically stripped in [U6.3] if vbutil_kernel is present)
if [ "$DEVICE_MODE" = "chromebook" ]; then
    echo ""
    echo "[*] Chromebook (Stock ChromeOS / RW_LEGACY) mode selected."
    echo "    Skipping p12 GRUB/EFI patching to keep Depthcharge boot intact."
    if command -v vbutil_kernel >/dev/null 2>&1 && [ -f /usr/share/vboot/devkeys/kernel.keyblock ]; then
        echo "[+] vbutil_kernel + devkeys detected: [U6.3] will strip dm-verity and re-sign KERN-$ACTIVE_SLOT automatically."
    elif command -v dump_kernel_config >/dev/null 2>&1 && [ -b "$ACTIVE_KERN" ]; then
        KCFG="$(dump_kernel_config "$ACTIVE_KERN" 2>/dev/null || true)"
        if grep -qE 'dm_verity|root=/dev/dm-0|dm="' <<< "$KCFG"; then
            echo ""
            echo "ERROR: Rootfs verification (dm-verity) is still ENABLED on $ACTIVE_KERN (KERN-$ACTIVE_SLOT)"
            echo "       and vbutil_kernel is unavailable on this live USB."
            echo "Boot into stock ChromeOS (Dev Mode), open Crosh -> 'shell', run:"
            echo "  sudo /usr/share/vboot/bin/make_dev_ssd.sh --remove_rootfs_verification --partition $ACTIVE_KERN_NUM"
            echo "Then reboot ChromeOS once, boot back into this USB, and re-run this script."
            exit 1
        else
            echo "[+] Confirmed: dm-verity appears disabled on KERN-$ACTIVE_SLOT."
        fi
    else
        echo ""
        echo "[!] Neither vbutil_kernel nor dump_kernel_config is available on this live USB."
        echo "    Before continuing, ensure you already ran inside ChromeOS Dev Mode and rebooted:"
        echo "      sudo /usr/share/vboot/bin/make_dev_ssd.sh --remove_rootfs_verification --partition $ACTIVE_KERN_NUM"
        echo ""
        read -r -p "Type YES if rootfs verification is already disabled (anything else aborts): " VERITY_ACK
        if [ "$VERITY_ACK" != "YES" ]; then
            echo "Aborted. Nothing was modified."
            exit 1
        fi
    fi
fi

# Main storage capacity check (< 64GB triggers secondary drive recommendation)
TARGET_BYTES="$(lsblk -d -n -b -o SIZE "$TARGET_DEV" 2>/dev/null | head -n1 | tr -d '[:space:]' || echo 0)"
DETECTED_GB=$(( (TARGET_BYTES + 536870912) / 1073741824 ))
[ "$DETECTED_GB" -lt 1 ] && DETECTED_GB=0

echo ""
MAIN_GB=""
while [ -z "$MAIN_GB" ]; do
    read -r -p "Enter main storage capacity in GB [detected ~${DETECTED_GB} GB, Enter to accept]: " CAP_IN
    CAP_IN="$(tr -d '[:space:]' <<< "${CAP_IN:-}")"
    if [ -z "$CAP_IN" ] && [ "$DETECTED_GB" -gt 0 ]; then
        MAIN_GB="$DETECTED_GB"
    elif [[ "$CAP_IN" =~ ^[0-9]+$ ]] && [ "$CAP_IN" -gt 0 ]; then
        MAIN_GB="$CAP_IN"
    else
        echo "Please enter a positive whole number (e.g., 32, 64, 128)."
    fi
done

USE_SECONDARY=false
SEC_PART=""
SEC_UUID=""

if [ "$MAIN_GB" -lt 64 ]; then
    echo ""
    echo "[!] Main storage is ${MAIN_GB} GB (under 64 GB)."
    echo "    ChromeOS dual root slots leave limited space on STATE (p1) for Steam, Flatpaks, and apps."
    echo "    Recommended: offload app install directories to an SD card or secondary SSD/USB drive."
    echo ""
    echo "  1) Select an SD card or secondary drive for app install directories"
    echo "  2) Skip and install everything under one drive (main storage)"
    echo ""
    while :; do
        read -r -p "Enter choice [1/2]: " SEC_CHOICE
        case "$SEC_CHOICE" in
            1) USE_SECONDARY=true; break ;;
            2) USE_SECONDARY=false; break ;;
            *) echo "Please enter 1 or 2." ;;
        esac
    done
else
    echo ""
    echo "[+] Main storage is ${MAIN_GB} GB (>= 64 GB). Single-drive install is recommended."
    read -r -p "Optional: offload app install directories to a secondary drive anyway? [y/N]: " OPT_SEC
    case "${OPT_SEC,,}" in
        y|yes) USE_SECONDARY=true ;;
        *) USE_SECONDARY=false ;;
    esac
fi

if [ "$USE_SECONDARY" = true ]; then
    # Exclude the target OS disk AND any disk backing the live USB environment
    LIVE_DISKS=()
    for mp in / /run/live/medium /cdrom /lib/live/mount/medium; do
        if [ -d "$mp" ]; then
            src="$(findmnt -no SOURCE "$mp" 2>/dev/null || true)"
            pd="$(get_parent_disk "$src" || true)"
            [ -n "$pd" ] && LIVE_DISKS+=("$pd")
        fi
    done

    SEC_DISKS=()
    while read -r dev dtype size_b ro_flag; do
        [ "$dtype" = "disk" ] || continue
        [ "$ro_flag" = "0" ] || continue
        [ "$dev" = "$TARGET_DEV" ] && continue
        skip_live=false
        for ld in "${LIVE_DISKS[@]:-}"; do
            [ -n "$ld" ] && [ "$dev" = "$ld" ] && { skip_live=true; break; }
        done
        [ "$skip_live" = true ] && continue
        case "$dev" in
            /dev/loop*|/dev/zram*|/dev/ram*|/dev/sr*|/dev/dm-*|*boot[0-9]*|*rpmb*) continue ;;
        esac
        [ "${size_b:-0}" -ge 1073741824 ] 2>/dev/null || continue
        SEC_DISKS+=("$dev")
    done < <(lsblk -d -n -b -p -o NAME,TYPE,SIZE,RO 2>/dev/null || true)

    if [ ${#SEC_DISKS[@]} -eq 0 ]; then
        echo ""
        echo "[!] No other real connected drives or SD cards were detected."
        read -r -p "Continue installing everything under one drive instead? [Y/n]: " FALLBACK_ONE
        case "${FALLBACK_ONE,,}" in
            n|no) echo "Aborted. Insert an SD card / secondary drive and re-run."; exit 1 ;;
            *) USE_SECONDARY=false ;;
        esac
    else
        echo ""
        echo "Connected secondary drives / SD cards:"
        for i in "${!SEC_DISKS[@]}"; do
            d="${SEC_DISKS[$i]}"
            dsize="$(lsblk -d -n -o SIZE "$d" 2>/dev/null | xargs || echo "?")"
            dtran="$(lsblk -d -n -o TRAN "$d" 2>/dev/null | xargs || echo "unknown")"
            dmodel="$(lsblk -d -n -o MODEL "$d" 2>/dev/null | xargs || echo "Unknown Drive")"
            printf "  %d) %-16s %8s  [%-7s]  %s\n" "$((i + 1))" "$d" "$dsize" "$dtran" "$dmodel"
        done
        echo "  0) Skip — install everything under one drive"
        echo ""

        CHOSEN_DISK=""
        while :; do
            read -r -p "Select secondary drive number [0-${#SEC_DISKS[@]}]: " D_IDX
            if [ "$D_IDX" = "0" ]; then
                USE_SECONDARY=false
                break
            elif [[ "$D_IDX" =~ ^[0-9]+$ ]] && [ "$D_IDX" -ge 1 ] && [ "$D_IDX" -le ${#SEC_DISKS[@]} ]; then
                CHOSEN_DISK="${SEC_DISKS[$((D_IDX - 1))]}"
                break
            else
                echo "Please enter a number from 0 to ${#SEC_DISKS[@]}."
            fi
        done

        if [ "$USE_SECONDARY" = true ] && [ -n "$CHOSEN_DISK" ]; then
            echo ""
            echo "Selected drive: $CHOSEN_DISK"
            lsblk -p -o NAME,SIZE,FSTYPE,LABEL,MOUNTPOINT "$CHOSEN_DISK" | sed 's/^/  /'
            echo ""
            echo "App directories require Linux permissions & symlinks (ext4)."
            echo "  1) Use an existing ext4 partition on $CHOSEN_DISK (non-destructive)"
            echo "  2) Format entire $CHOSEN_DISK as GPT + ext4 (WIPES all data on $CHOSEN_DISK)"
            echo "  3) Skip secondary storage and install everything under one drive"
            echo ""

            while [ -z "$SEC_PART" ] && [ "$USE_SECONDARY" = true ]; do
                read -r -p "Enter choice [1/2/3]: " P_MODE
                case "$P_MODE" in
                    1)
                        EXT4_PARTS=()
                        while read -r pname ptype pfstype; do
                            [ "$ptype" = "part" ] && [ "$pfstype" = "ext4" ] && EXT4_PARTS+=("$pname")
                        done < <(lsblk -n -p -o NAME,TYPE,FSTYPE "$CHOSEN_DISK" 2>/dev/null || true)

                        if [ ${#EXT4_PARTS[@]} -eq 0 ]; then
                            echo "[!] No existing ext4 partitions found on $CHOSEN_DISK. Choose 2 to format or 3 to skip."
                            continue
                        fi

                        echo "Available ext4 partitions:"
                        for j in "${!EXT4_PARTS[@]}"; do
                            ep="${EXT4_PARTS[$j]}"
                            esize="$(lsblk -n -o SIZE "$ep" 2>/dev/null | xargs || echo "?")"
                            elbl="$(lsblk -n -o LABEL "$ep" 2>/dev/null | xargs || echo "")"
                            printf "  %d) %-18s %8s  %s\n" "$((j + 1))" "$ep" "$esize" "$elbl"
                        done
                        read -r -p "Pick ext4 partition [1-${#EXT4_PARTS[@]}]: " E_IDX
                        if [[ "$E_IDX" =~ ^[0-9]+$ ]] && [ "$E_IDX" -ge 1 ] && [ "$E_IDX" -le ${#EXT4_PARTS[@]} ]; then
                            SEC_PART="${EXT4_PARTS[$((E_IDX - 1))]}"
                        else
                            echo "Invalid selection."
                        fi
                        ;;
                    2)
                        MOUNTED_CHECK="$(lsblk -n -o MOUNTPOINT "$CHOSEN_DISK" 2>/dev/null | tr -d '[:space:]' || true)"
                        if [ -n "$MOUNTED_CHECK" ]; then
                            echo "[!] Refusing to format $CHOSEN_DISK because a partition on it is currently mounted."
                            continue
                        fi
                        echo ""
                        echo "WARNING: Formatting $CHOSEN_DISK will permanently ERASE ALL DATA on it."
                        read -r -p "Type FORMAT (all caps) to proceed: " FMT_ACK
                        if [ "$FMT_ACK" != "FORMAT" ]; then
                            echo "Format canceled."
                            continue
                        fi
                        echo "[*] Partitioning & formatting $CHOSEN_DISK as ext4..."
                        if command -v parted >/dev/null 2>&1; then
                            parted -s "$CHOSEN_DISK" mklabel gpt mkpart SUPEROS_APPS ext4 1MiB 100%
                        elif command -v sgdisk >/dev/null 2>&1; then
                            sgdisk -Z "$CHOSEN_DISK"
                            sgdisk -n 1:2048:0 -t 1:8300 -c 1:SUPEROS_APPS "$CHOSEN_DISK"
                        else
                            echo "ERROR: Neither 'parted' nor 'sgdisk' is installed on this live USB."
                            exit 1
                        fi
                        partprobe "$CHOSEN_DISK" 2>/dev/null || udevadm settle 2>/dev/null || sleep 2
                        CAND_PART="$(part_path "$CHOSEN_DISK" 1)"
                        for _ in 1 2 3 4 5; do
                            [ -b "$CAND_PART" ] && break
                            sleep 1
                        done
                        [ -b "$CAND_PART" ] || { echo "ERROR: Partition $CAND_PART did not appear after partitioning."; exit 1; }
                        mkfs.ext4 -F -L SUPEROS_APPS "$CAND_PART"
                        SEC_PART="$CAND_PART"
                        ;;
                    3)
                        USE_SECONDARY=false
                        ;;
                    *)
                        echo "Please enter 1, 2, or 3."
                        ;;
                esac
            done
        fi
    fi
fi

# Prepare SD card & optionally migrate existing eMMC super_os (from STATE p1)
if [ "$USE_SECONDARY" = true ] && [ -n "$SEC_PART" ]; then
    echo ""
    echo "[*] Preparing SD card / secondary drive ($SEC_PART) for full SuperOS rootfs..."
    SEC_UUID="$(blkid -s UUID -o value "$SEC_PART" 2>/dev/null || true)"
    [ -n "$SEC_UUID" ] || { echo "ERROR: Could not read UUID for $SEC_PART."; exit 1; }

    mkdir -p "$MNT_SEC"
    mount -o rw,suid,exec,noatime "$SEC_PART" "$MNT_SEC"

    STATE_PART="$(part_path "$TARGET_DEV" 1)"
    MNT_STATE_MIG="$(mktemp -d /tmp/superos_state_mig.XXXXXX)"
    if [ -b "$STATE_PART" ] && mount "$STATE_PART" "$MNT_STATE_MIG" 2>/dev/null; then
        EMMC_ROOTFS="$MNT_STATE_MIG/dev_image/super_os"
        if [ -x "$EMMC_ROOTFS/bin/bash" ]; then
            EMMC_SIZE="$(du -sh "$EMMC_ROOTFS" 2>/dev/null | awk '{print $1}')"
            echo ""
            echo "[+] Found existing SuperOS Debian rootfs on eMMC ($EMMC_SIZE)!"
            echo "  1) Move entire Debian rootfs directly to SD card (frees eMMC space)"
            echo "  2) Backup as .tar.gz on SD card, then move to SD card (frees eMMC space)"
            echo "  3) Copy to SD card only (leave eMMC copy intact as backup)"
            echo "  4) Skip migration (start fresh on SD card)"
            while :; do
                read -r -p "Choose migration option [1-4]: " MIG_CHOICE
                case "$MIG_CHOICE" in
                    1|2|3|4) break ;;
                    *) echo "Please enter 1, 2, 3, or 4." ;;
                esac
            done

            if [ "$MIG_CHOICE" = "2" ]; then
                BAK_TAR="$MNT_SEC/superos-emmc-backup-$(date +%Y%m%d-%H%M).tar.gz"
                echo "[*] Archiving eMMC rootfs to $BAK_TAR..."
                tar -czpf "$BAK_TAR" -C "$MNT_STATE_MIG/dev_image" super_os
            fi

            if [ "$MIG_CHOICE" = "1" ] || [ "$MIG_CHOICE" = "2" ] || [ "$MIG_CHOICE" = "3" ]; then
                echo "[*] Copying super_os to $MNT_SEC/super_os (preserving permissions & symlinks)..."
                rm -rf "$MNT_SEC/super_os"
                cp -a "$EMMC_ROOTFS" "$MNT_SEC/super_os"
                sync
                if [ -x "$MNT_SEC/super_os/bin/bash" ]; then
                    echo "[+] Verified $MNT_SEC/super_os on SD card."
                    if [ "$MIG_CHOICE" = "1" ] || [ "$MIG_CHOICE" = "2" ]; then
                        echo "[*] Removing old eMMC copy to free up STATE (p1)..."
                        rm -rf "$EMMC_ROOTFS"
                        sync
                    fi
                else
                    echo "[!] Copy verification failed — leaving eMMC copy untouched."
                fi
            fi
        else
            echo "[*] No existing super_os found on eMMC. Fresh installs will unpack straight to the SD card."
        fi
        umount "$MNT_STATE_MIG" 2>/dev/null || true
    fi
    rmdir "$MNT_STATE_MIG" 2>/dev/null || true

    sync
    umount "$MNT_SEC"
    echo "[+] Secondary rootfs configured on $SEC_PART (UUID=$SEC_UUID)"
fi

echo ""
echo "=================================================="
echo "  ChromiumOS Super - Configuration Summary"
echo "=================================================="
echo "  Device Mode  : $DEVICE_MODE"
echo "  Target Disk  : $TARGET_DEV (~${MAIN_GB} GB)"
echo "  EFI Partition: $EFI_PART ($( [ "$DEVICE_MODE" = "flex" ] && echo "PATCH" || echo "UNTOUCHED" ))"
echo "  Active Root  : $ACTIVE_ROOT (ROOT-$ACTIVE_SLOT)"
echo "  App Storage  : $( [ "$USE_SECONDARY" = true ] && echo "$SEC_PART (UUID=$SEC_UUID)" || echo "Single drive (STATE p1)" )"
echo "  Assets Dir   : $ASSETS_DIR"
echo "  STATE (p1)   : UNTOUCHED (except optional lsb-release AUSERVER lock)"
echo "=================================================="
read -r -p "Press Enter to begin unlocking (or Ctrl+C to abort)... " _

# ==============================================================================
# [U2.0] UNLOCK READ-ONLY BIT & MOUNT ACTIVE ROOT (+ EFI ON FLEX)
# ==============================================================================
echo "[U2.0] Clearing ChromeOS read-only bit and mounting $ACTIVE_ROOT..."
printf '\000' | dd of="$ACTIVE_ROOT" seek=$((0x464 + 3)) conv=notrunc count=1 bs=1 2>/dev/null
e2fsck -fy "$ACTIVE_ROOT" || true

mkdir -p "$MNT_ROOT" "$MNT_EFI"
mount "$ACTIVE_ROOT" "$MNT_ROOT"
if [ "$DEVICE_MODE" = "flex" ]; then
    mount "$EFI_PART" "$MNT_EFI"
fi

# ==============================================================================
# [U3.0] UPDATE FREEZE & CUSTOM ANIMATED BOOT SPLASH
# ==============================================================================
# --- [U3.1] Freeze Stock Update Engine ---
echo "[U3.1] Freezing stock update-engine so updates cannot re-lock rootfs..."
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
# [U4.0] INJECT HOST SCRIPTS, STORAGE CONFIG & UPSTART DAEMONS
# ==============================================================================
mkdir -p "$MNT_ROOT/etc/profile.d" "$MNT_ROOT/etc/init"

# Write device mode & secondary storage config
if [ "$USE_SECONDARY" = true ] && [ -n "$SEC_UUID" ]; then
    cat << EOF_STOR > "$MNT_ROOT/etc/superos-storage.conf"
DEVICE_MODE="$DEVICE_MODE"
MODE="secondary"
FS_UUID="$SEC_UUID"
MOUNT_POINT="/run/superos-storage"
APPS_SUBDIR="superos_apps"
EOF_STOR
else
    cat << EOF_STOR > "$MNT_ROOT/etc/superos-storage.conf"
DEVICE_MODE="$DEVICE_MODE"
MODE="single"
FS_UUID=""
MOUNT_POINT="/run/superos-storage"
APPS_SUBDIR="superos_apps"
EOF_STOR
fi
chmod 0644 "$MNT_ROOT/etc/superos-storage.conf"

# --- [U4.1a] /usr/bin/install-superos (Guarded First-Time Installer) ---
echo "[U4.1a] Writing /usr/bin/install-superos (+ superos-install symlink)..."
echo "$SUPEROS_VERSION" > "$MNT_ROOT/etc/superos-version"
chmod 0644 "$MNT_ROOT/etc/superos-version"

cat << 'EOF_INSTALL' > "$MNT_ROOT/usr/bin/install-superos"
#!/bin/bash
# ChromiumOS Super - First-Time Debian Layer Installer (Anti-Wipe Protected)
set -euo pipefail

GITHUB_REPO="__GITHUB_REPO__"
DEFAULT_URL="https://github.com/${GITHUB_REPO}/releases/download/rootfs-latest/superos-rootfs.tar.gz"
BASE_DIR="/usr/local"
if [ -f /etc/superos-storage.conf ]; then
    . /etc/superos-storage.conf
    if [ "${MODE:-single}" = "secondary" ] && [ -n "${FS_UUID:-}" ]; then
        SEC_MNT="${MOUNT_POINT:-/run/superos-storage}"
        SEC_DEV="$(blkid -U "$FS_UUID" 2>/dev/null || findfs "UUID=$FS_UUID" 2>/dev/null || true)"
        if [ -n "$SEC_DEV" ] && [ -b "$SEC_DEV" ]; then
            mkdir -p "$SEC_MNT"
            mountpoint -q "$SEC_MNT" || mount -o rw,suid,exec,noatime "$SEC_DEV" "$SEC_MNT"
            BASE_DIR="$SEC_MNT"
            echo "[*] Secondary SD rootfs detected — installing directly to $BASE_DIR/super_os"
        fi
    fi
fi

TARGET_DIR="$BASE_DIR/super_os"
UPGRADE_DIR="$BASE_DIR/super_os.new"
STAGING_DIR="$BASE_DIR/.super_os_staging"
TMP_ARCHIVE="$BASE_DIR/.superos-rootfs.tar.gz"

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
[ -d /usr/local ] || { echo "ERROR: /usr/local is missing. Verify Developer Mode / cros_debug is active."; exit 1; }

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

# --- [U4.1b] /usr/bin/update-superos (Atomic + Pre-Flight Validated GitHub OTA) ---
echo "[U4.1b] Writing /usr/bin/update-superos..."
cat << 'EOF_UPDATE' > "$MNT_ROOT/usr/bin/update-superos"
#!/bin/bash
# ChromiumOS Super - Non-Destructive, Atomic & Validated Host OTA Updater
# Updates host Upstart .conf files, Crosh hooks, /usr/bin/*-superos, and
# external wrapper tools ONLY. Never touches Debian packages, /home/chronos,
# or /etc/superos-storage.conf.
set -euo pipefail

GITHUB_REPO="__GITHUB_REPO__"
VERSION_FILE="/etc/superos-version"
CHROOT="/usr/local/super_os"

WORK_DIR=""
BACKUP_DIR=""
ROOT_RW=false

cleanup() {
    if [ -n "$WORK_DIR" ] && [ -d "$WORK_DIR" ]; then
        rm -rf "$WORK_DIR" 2>/dev/null || true
    fi
    if [ "$ROOT_RW" = true ]; then
        sync
        mount -o remount,ro / 2>/dev/null || true
    fi
}
trap cleanup EXIT

log_err()  { echo "  [FAIL] $*" >&2; }
log_warn() { echo "  [WARN] $*" >&2; }

atomic_install() {
    local src="$1" dst="$2" mode="$3"
    local tmp="${dst}.superos-tmp.$$"
    if cp -f "$src" "$tmp" && chmod "$mode" "$tmp" && mv -f "$tmp" "$dst"; then
        return 0
    fi
    rm -f "$tmp" 2>/dev/null || true
    return 1
}

check_no_crlf() {
    local file="$1" label="$2"
    if LC_ALL=C grep -q $'\r' "$file"; then
        log_err "$label: contains Windows CRLF line endings"
        return 1
    fi
    return 0
}

check_bash_file() {
    local file="$1" label="$2" err_file="${WORK_DIR}/bash_chk.err"
    [ -s "$file" ] || { log_err "$label: file is empty"; return 1; }
    check_no_crlf "$file" "$label" || return 1
    if ! bash -n "$file" 2>"$err_file"; then
        log_err "$label: bash syntax error: $(head -n 3 "$err_file" | tr '\n' ' ')"
        return 1
    fi
    if command -v shellcheck >/dev/null 2>&1; then
        if ! shellcheck -S error "$file" 2>"$err_file"; then
            log_err "$label: shellcheck error: $(head -n 3 "$err_file" | tr '\n' ' ')"
            return 1
        fi
    fi
    return 0
}

check_upstart_file() {
    local conf="$1" label="$2"
    [ -s "$conf" ] || { log_err "$label: file is empty"; return 1; }
    check_no_crlf "$conf" "$label" || return 1
    if ! grep -qE '^[[:space:]]*start on[[:space:]]+' "$conf"; then
        log_err "$label: missing 'start on' directive"
        return 1
    fi

    local tmpdir block_file="" in_blk=0 block_count=0 line_no=0 line trimmed bf
    tmpdir=$(mktemp -d "${WORK_DIR}/upstart_chk.XXXXXX")

    while IFS= read -r line || [ -n "$line" ]; do
        line_no=$((line_no + 1))
        trimmed="${line#"${line%%[![:space:]]*}"}"
        trimmed="${trimmed%"${trimmed##*[![:space:]]}"}"

        if [[ "$trimmed" =~ ^((pre-start|post-start|pre-stop|post-stop)[[:space:]]+)?script$ ]]; then
            if [ "$in_blk" -eq 1 ]; then
                log_err "$label: Upstart block structure error: nested script block at line $line_no"
                rm -rf "$tmpdir"
                return 1
            fi
            in_blk=1
            block_count=$((block_count + 1))
            block_file="${tmpdir}/block_${block_count}.sh"
            : > "$block_file"
        elif [[ "$trimmed" =~ ^end[[:space:]]+script$ ]]; then
            if [ "$in_blk" -eq 0 ]; then
                log_err "$label: Upstart block structure error: stray 'end script' at line $line_no"
                rm -rf "$tmpdir"
                return 1
            fi
            in_blk=0
            block_file=""
        elif [ "$in_blk" -eq 1 ]; then
            printf '%s\n' "$line" >> "$block_file"
        fi
    done < "$conf"

    if [ "$in_blk" -eq 1 ]; then
        log_err "$label: Upstart block structure error: unclosed script block $block_count"
        rm -rf "$tmpdir"
        return 1
    fi

    for bf in "$tmpdir"/block_*.sh; do
        [ -f "$bf" ] || continue
        if ! cat "$bf" | sh -n 2>"$tmpdir/sh.err"; then
            log_err "$label (${bf##*/}): POSIX sh syntax error: $(head -n 3 "$tmpdir/sh.err" | tr '\n' ' ')"
            rm -rf "$tmpdir"
            return 1
        fi
    done

    rm -rf "$tmpdir"
    if [ "$block_count" -eq 0 ] && ! grep -qE '^[[:space:]]*exec[[:space:]]+' "$conf"; then
        log_err "$label: no script block or exec directive found"
        return 1
    fi
    return 0
}

check_python_file() {
    local pyfile="$1" label="$2" err_file="${WORK_DIR}/py_chk.err"
    [ -s "$pyfile" ] || { log_err "$label: file is empty"; return 1; }
    check_no_crlf "$pyfile" "$label" || return 1

    if command -v python3 >/dev/null 2>&1; then
        if ! python3 -c 'import ast, sys; ast.parse(sys.stdin.buffer.read(), filename=sys.argv[1])' "$label" < "$pyfile" 2>"$err_file"; then
            log_err "$label: Python syntax error: $(tail -n 3 "$err_file" | tr '\n' ' ')"
            return 1
        fi
    elif [ -x "$CHROOT/usr/bin/python3" ]; then
        if ! chroot "$CHROOT" /usr/bin/python3 -c 'import ast, sys; ast.parse(sys.stdin.buffer.read(), filename=sys.argv[1])' "$label" < "$pyfile" 2>"$err_file"; then
            log_err "$label: Python syntax error: $(tail -n 3 "$err_file" | tr '\n' ' ')"
            return 1
        fi
    else
        log_warn "$label: python3 unavailable on host/chroot; skipping AST syntax check"
    fi

    if grep -qE '^[[:space:]]*sudo[[:space:]]+chmod[[:space:]]+[0-7]' "$pyfile"; then
        log_err "$label: detected stray shell paste artifact ('sudo chmod ...')"
        return 1
    fi
    return 0
}

validate_payload() {
    local payload="$1" errs=0 rel f placeholder
    placeholder="__GITHUB""_REPO__"

    for rel in \
        "host/usr/bin/install-superos" \
        "host/usr/bin/update-superos" \
        "host/etc/profile.d/99-superos-shell.sh" \
        "host/etc/init/superos-core.conf" \
        "host/etc/init/superos-api.conf" \
        "host/etc/init/superos-audio.conf" \
        "debian-tools/super" \
        "debian-tools/update-superos" \
        "VERSION"; do
        if [ ! -s "$payload/$rel" ]; then
            log_err "Missing or empty required file: $rel"
            errs=$((errs + 1))
        fi
    done

    if [ -s "$payload/VERSION" ]; then
        local pv
        pv="$(tr -d '\r\n ' < "$payload/VERSION")"
        if ! printf '%s' "$pv" | grep -qE '^v?[0-9]+(\.[0-9]+)*([.-][0-9A-Za-z._-]+)?$'; then
            log_err "VERSION tag looks malformed: '$pv'"
            errs=$((errs + 1))
        fi
    fi

    for rel in \
        "host/usr/bin/install-superos" \
        "host/usr/bin/update-superos" \
        "host/etc/profile.d/99-superos-shell.sh" \
        "debian-tools/super" \
        "debian-tools/update-superos" \
        "debian-tools/superos-fix-bwrap" \
        "apply-splash.sh"; do
        [ -f "$payload/$rel" ] || continue
        check_bash_file "$payload/$rel" "$rel" || errs=$((errs + 1))
    done

    for f in "$payload/host/usr/bin"/*; do
        [ -f "$f" ] || continue
        if grep -qF "$placeholder" "$f"; then
            log_err "host/usr/bin/${f##*/}: unreplaced placeholder token found"
            errs=$((errs + 1))
        fi
    done

    for f in "$payload/host/etc/init"/superos-*.conf; do
        [ -f "$f" ] || continue
        check_upstart_file "$f" "host/etc/init/${f##*/}" || errs=$((errs + 1))
    done

    for f in "$payload/debian-tools"/*.py; do
        [ -f "$f" ] || continue
        check_python_file "$f" "debian-tools/${f##*/}" || errs=$((errs + 1))
    done

    if [ -f "$payload/host/etc/init/superos-core.conf" ]; then
        if ! grep -q 'ln -sf /run/shill/resolv\.conf' "$payload/host/etc/init/superos-core.conf" || \
           grep -qE '/proc/self/mounts.*resolv\.conf' "$payload/host/etc/init/superos-core.conf"; then
            log_err "superos-core.conf: DNS symlink (/run/shill/resolv.conf -> etc/resolv.conf) looks broken"
            errs=$((errs + 1))
        fi
    fi
    if [ -f "$payload/host/etc/init/superos-api.conf" ]; then
        if ! grep -q '18000:18999' "$payload/host/etc/init/superos-api.conf" || \
           ! grep -q '8765' "$payload/host/etc/init/superos-api.conf"; then
            log_err "superos-api.conf: missing expected 18000:18999 -> 8765 redirect"
            errs=$((errs + 1))
        fi
    fi
    if [ -f "$payload/host/etc/init/superos-audio.conf" ]; then
        if ! grep -q 'cras_test_client' "$payload/host/etc/init/superos-audio.conf"; then
            log_err "superos-audio.conf: missing cras_test_client feeder"
            errs=$((errs + 1))
        fi
    fi
    if [ -f "$payload/host/usr/bin/update-superos" ]; then
        if ! grep -q 'remount,ro /' "$payload/host/usr/bin/update-superos" || \
           ! grep -q 'mv -f' "$payload/host/usr/bin/update-superos"; then
            log_err "host/usr/bin/update-superos: missing read-only remount or atomic mv -f guard"
            errs=$((errs + 1))
        fi
    fi
    if [ -f "$payload/debian-tools/super-bridge.py" ]; then
        if ! grep -q '8765' "$payload/debian-tools/super-bridge.py"; then
            log_err "debian-tools/super-bridge.py: missing port 8765 server binding"
            errs=$((errs + 1))
        fi
    fi
    if [ -f "$payload/debian-tools/superos-audio-feeder.py" ]; then
        if ! grep -q 'playback\.pcm' "$payload/debian-tools/superos-audio-feeder.py"; then
            log_err "debian-tools/superos-audio-feeder.py: missing playback.pcm FIFO reference"
            errs=$((errs + 1))
        fi
    fi

    [ "$errs" -eq 0 ]
}

backup_host_files() {
    BACKUP_DIR="$WORK_DIR/backup"
    mkdir -p "$BACKUP_DIR/init" "$BACKUP_DIR/bin"
    local f
    for f in /etc/init/superos-*.conf; do
        [ -f "$f" ] && cp -af "$f" "$BACKUP_DIR/init/" || true
    done
    [ -f /etc/profile.d/99-superos-shell.sh ] && cp -af /etc/profile.d/99-superos-shell.sh "$BACKUP_DIR/" || true
    for f in install-superos update-superos; do
        [ -f "/usr/bin/$f" ] && cp -af "/usr/bin/$f" "$BACKUP_DIR/bin/" || true
    done
    [ -f "$VERSION_FILE" ] && cp -af "$VERSION_FILE" "$BACKUP_DIR/superos-version" || true
}

restore_backup() {
    [ -n "$BACKUP_DIR" ] && [ -d "$BACKUP_DIR" ] || return 0
    echo "[!] Restoring previous host files from backup..." >&2
    local f
    for f in "$BACKUP_DIR/init"/superos-*.conf; do
        [ -f "$f" ] && atomic_install "$f" "/etc/init/${f##*/}" 0644 || true
    done
    [ -f "$BACKUP_DIR/99-superos-shell.sh" ] && atomic_install "$BACKUP_DIR/99-superos-shell.sh" /etc/profile.d/99-superos-shell.sh 0644 || true
    for f in install-superos update-superos; do
        [ -f "$BACKUP_DIR/bin/$f" ] && atomic_install "$BACKUP_DIR/bin/$f" "/usr/bin/$f" 0755 || true
    done
    [ -f "$BACKUP_DIR/superos-version" ] && atomic_install "$BACKUP_DIR/superos-version" "$VERSION_FILE" 0644 || true
}

main() {
    local FORCE=false CUSTOM_URL="" SKIP_SHA256=false

    while [ $# -gt 0 ]; do
        case "$1" in
            --force)       FORCE=true; shift ;;
            --url)         CUSTOM_URL="${2:-}"; shift 2 ;;
            --skip-sha256) SKIP_SHA256=true; shift ;;
            -h|--help)
                echo "Usage: sudo update-superos [--force] [--url <tarball-url>] [--skip-sha256]"
                exit 0
                ;;
            *) echo "Unknown argument: $1"; exit 1 ;;
        esac
    done

    [ "$EUID" -eq 0 ] || { echo "ERROR: Run with sudo: sudo update-superos"; exit 1; }
    [ ! -f /etc/debian_version ] || { echo "ERROR: Type 'exit' to return to ChromeOS Host Shell first."; exit 1; }

    local CURRENT_VER TARGET_VER ASSET_URL
    CURRENT_VER="$(tr -d '\r\n ' < "$VERSION_FILE" 2>/dev/null || echo "none")"
    TARGET_VER="custom"
    ASSET_URL="$CUSTOM_URL"

    if [ -z "$ASSET_URL" ]; then
        echo "[1/5] Checking GitHub Releases ($GITHUB_REPO)..."
        local API_URL="https://api.github.com/repos/${GITHUB_REPO}/releases/latest"
        local RELEASE_JSON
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

    echo "[2/5] Downloading host update payload..."
    echo "      Source: $ASSET_URL"
    local ATTEMPT EXPECTED_SHA ACTUAL_SHA SHA_OK=false
    for ATTEMPT in 1 2; do
        curl -fL --progress-bar -H "Cache-Control: no-cache" -H "Pragma: no-cache" \
            "$ASSET_URL" -o "$WORK_DIR/update.tar.gz"

        if [ "$SKIP_SHA256" = true ]; then
            SHA_OK=true
            break
        fi

        if curl -fsSL -H "Cache-Control: no-cache" -H "Pragma: no-cache" \
            "${ASSET_URL}.sha256" -o "$WORK_DIR/update.tar.gz.sha256" 2>/dev/null; then
            EXPECTED_SHA="$(awk '{print $1}' "$WORK_DIR/update.tar.gz.sha256" | head -n1 | tr 'A-F' 'a-f')"
            ACTUAL_SHA="$(sha256sum "$WORK_DIR/update.tar.gz" | awk '{print $1}' | tr 'A-F' 'a-f')"
            if [ "${#EXPECTED_SHA}" -eq 64 ] && [ "$EXPECTED_SHA" = "$ACTUAL_SHA" ]; then
                echo "      SHA-256   : OK"
                SHA_OK=true
                break
            fi
            if [ "$ATTEMPT" -eq 1 ]; then
                log_warn "SHA-256 mismatch on attempt 1 (CDN cache skew); retrying in 3s..."
                sleep 3
            fi
        else
            log_warn "No .sha256 sidecar found at ${ASSET_URL}.sha256 (continuing with payload checks)"
            SHA_OK=true
            break
        fi
    done

    if [ "$SHA_OK" != true ]; then
        echo "ERROR: SHA-256 verification failed! Aborting update (nothing modified)."
        echo "       Expected: ${EXPECTED_SHA:-none}"
        echo "       Actual  : ${ACTUAL_SHA:-none}"
        exit 1
    fi

    tar -xzf "$WORK_DIR/update.tar.gz" -C "$WORK_DIR"
    local PAYLOAD="$WORK_DIR/superos-host-update"
    [ -d "$PAYLOAD" ] || { echo "ERROR: Invalid update archive (missing superos-host-update/ folder)."; exit 1; }
    [ -f "$PAYLOAD/VERSION" ] && TARGET_VER="$(tr -d '\r\n ' < "$PAYLOAD/VERSION")"

    echo "[3/5] Running pre-flight syntax & logical checks (before touching /)..."
    if ! validate_payload "$PAYLOAD"; then
        echo ""
        echo "ERROR: Pre-flight validation FAILED for $TARGET_VER."
        echo "       Update aborted. Your system was NOT modified."
        exit 1
    fi
    echo "      Validation: PASSED ($TARGET_VER)"

    echo "[4/5] Remounting ChromeOS root read-write & applying files atomically..."
    mount -o remount,rw /
    ROOT_RW=true
    backup_host_files

    local f cmd tool
    if [ -d "$PAYLOAD/host/etc/init" ]; then
        for f in "$PAYLOAD/host/etc/init"/superos-*.conf; do
            [ -f "$f" ] || continue
            atomic_install "$f" "/etc/init/${f##*/}" 0644
        done
    fi

    if [ -f "$PAYLOAD/host/etc/profile.d/99-superos-shell.sh" ]; then
        atomic_install "$PAYLOAD/host/etc/profile.d/99-superos-shell.sh" /etc/profile.d/99-superos-shell.sh 0644
    fi

    for cmd in install-superos update-superos; do
        if [ -f "$PAYLOAD/host/usr/bin/$cmd" ]; then
            atomic_install "$PAYLOAD/host/usr/bin/$cmd" "/usr/bin/$cmd" 0755
        fi
    done
    ln -sf /usr/bin/install-superos /usr/bin/superos-install

    if [ -d "$CHROOT/usr/local/bin" ]; then
        for tool in super super-bridge.py update-superos superos-fix-bwrap superos-audio-feeder.py; do
            if [ -f "$PAYLOAD/debian-tools/$tool" ]; then
                atomic_install "$PAYLOAD/debian-tools/$tool" "$CHROOT/usr/local/bin/$tool" 0755
            fi
        done
        if [ -x "$CHROOT/usr/bin/bwrap" ] && ! grep -aq "setuid use of bubblewrap is not supported" "$CHROOT/usr/bin/bwrap" 2>/dev/null; then
            chmod u+s "$CHROOT/usr/bin/bwrap" || true
        fi
    fi

    touch /etc/chrome_dev.conf
    grep -qxF -- "--enable-hardware-overlays=" /etc/chrome_dev.conf || \
        printf '\n--enable-hardware-overlays=\n' >> /etc/chrome_dev.conf
    chmod 0644 /etc/chrome_dev.conf

    if [ -x "$PAYLOAD/apply-splash.sh" ]; then
        bash "$PAYLOAD/apply-splash.sh" "$PAYLOAD" || true
    fi

    if ! bash -n /usr/bin/update-superos /usr/bin/install-superos /etc/profile.d/99-superos-shell.sh; then
        log_err "Post-install syntax check failed!"
        restore_backup
        exit 1
    fi

    echo "$TARGET_VER" > "${VERSION_FILE}.superos-tmp.$$"
    chmod 0644 "${VERSION_FILE}.superos-tmp.$$"
    mv -f "${VERSION_FILE}.superos-tmp.$$" "$VERSION_FILE"
    if [ -d "$CHROOT/etc" ]; then
        atomic_install "$VERSION_FILE" "$CHROOT/etc/superos-version" 0644 || true
    fi

    echo "[5/5] Syncing and remounting ChromeOS root read-only..."
    sync
    rm -rf "$WORK_DIR" 2>/dev/null || true
    WORK_DIR=""
    ROOT_RW=false
    trap - EXIT

    # exec closes Bash's O_CLOEXEC script FD (255) on the replaced old binary so
    # `mount -o remount,ro /` doesn't hit EBUSY (exit code 32).
    exec /bin/sh -c '
        ver="$1"
        ok=0
        for _ in 1 2 3; do
            if mount -o remount,ro / 2>/tmp/superos-remount.err; then
                ok=1
                break
            fi
            sleep 0.5
        done
        if [ "$ok" -eq 1 ]; then
            rm -f /tmp/superos-remount.err 2>/dev/null || true
            echo ""
            echo "[+] SuperOS host & external tools updated to $ver!"
            echo "    Your Debian rootfs, Steam, and user files were NOT touched."
            echo "    Run: sudo reboot (to reload updated Upstart services)."
            exit 0
        else
            echo "  [WARN] Could not remount / read-only yet: $(tr "\n" " " < /tmp/superos-remount.err)" >&2
            rm -f /tmp/superos-remount.err 2>/dev/null || true
            for fd in /proc/[0-9]*/fd/*; do
                tgt=$(readlink "$fd" 2>/dev/null) || continue
                case "$tgt" in
                    "/usr/bin/"*|"/etc/"*|"/lib"*|"/sbin/"*)
                        case "$tgt" in *"(deleted)"*) echo "    $fd -> $tgt" ;; esac
                        ;;
                esac
            done | head -n 8 >&2
            echo "  [WARN] All files were installed and synced; reboot to remount / read-only." >&2
            echo ""
            echo "[+] SuperOS host & external tools updated to $ver (reboot recommended to finish RO remount)."
            exit 0
        fi
    ' _ "$TARGET_VER"
}

main "$@"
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
        echo "Starting ChromiumOS Super Environment..."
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

# --- [U4.3] /etc/init/superos-core.conf (Core Mounts, Secondary Storage, D-Bus, PulseAudio, Samba & SSH Bridge) ---
echo "[U4.3] Writing /etc/init/superos-core.conf..."
cat << 'EOF_CORE' > "$MNT_ROOT/etc/init/superos-core.conf"
description "SuperOS Core Mounts, Secondary Storage, Session D-Bus, PulseAudio, Samba & Local SSH Bridge"
start on started system-services
task
script
    # --- [U4.3a] Logging & Atomic Staged Rootfs Swap ---
    exec >>/run/superos-core.log 2>&1
    echo "=== SuperOS Core Boot: $(date) ==="

    CHROOT="/usr/local/super_os"
    NEW_CHROOT="/usr/local/super_os.new"
    
    # --- [U4.3a0] Probe & Bind Full SD-Card Rootfs ---
    SD_ROOTFS=0
    if [ "$SD_ROOTFS" -eq 0 ] && [ -x "$NEW_CHROOT/bin/bash" ]; then
        . /etc/superos-storage.conf
        if [ "${MODE:-single}" = "secondary" ] && [ -n "${FS_UUID:-}" ]; then
            SEC_MNT="${MOUNT_POINT:-/run/superos-storage}"
            SEC_DEV=""
            for _ in 1 2 3 4 5; do
                SEC_DEV="$(blkid -U "$FS_UUID" 2>/dev/null || findfs "UUID=$FS_UUID" 2>/dev/null || true)"
                [ -n "$SEC_DEV" ] && break
                sleep 1
            done
            if [ -n "$SEC_DEV" ] && [ -b "$SEC_DEV" ]; then
                mkdir -p "$SEC_MNT"
                mountpoint -q "$SEC_MNT" || mount -o rw,suid,exec,noatime "$SEC_DEV" "$SEC_MNT" || true
                if mountpoint -q "$SEC_MNT"; then
                    if [ -x "$SEC_MNT/super_os.new/bin/bash" ]; then
                        rm -rf "$SEC_MNT/super_os"
                        mv "$SEC_MNT/super_os.new" "$SEC_MNT/super_os"
                        sync
                    fi
                    if [ -x "$SEC_MNT/super_os/bin/bash" ]; then
                        mkdir -p "$CHROOT"
                        mountpoint -q "$CHROOT" || mount --bind "$SEC_MNT/super_os" "$CHROOT"
                        SD_ROOTFS=1
                        echo "[U4.3a0] Bound full SD-card rootfs ($SEC_DEV) to $CHROOT."
                    fi
                fi
            else
                echo "[!] [U4.3a0] SD card UUID=$FS_UUID not found; falling back to eMMC."
            fi
        fi
    fi
    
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
    if [ -f /etc/superos-version ] && [ ! -f "$CHROOT/etc/superos-version" ]; then
        cp -f /etc/superos-version "$CHROOT/etc/superos-version" 2>/dev/null || true
    fi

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

    # --- [U4.3d2] Optional Secondary Storage Offload (by UUID, POSIX sh safe) ---
    if [ "$SD_ROOTFS" -eq 0 ] && [ -f /etc/superos-storage.conf ]; then
        . /etc/superos-storage.conf
        if [ "${MODE:-single}" = "secondary" ] && [ -n "${FS_UUID:-}" ]; then
            SEC_MNT="${MOUNT_POINT:-/run/superos-storage}"
            SEC_SUB="${APPS_SUBDIR:-superos_apps}"
            SEC_DEV=""
            for _ in 1 2 3 4 5; do
                SEC_DEV="$(blkid -U "$FS_UUID" 2>/dev/null || findfs "UUID=$FS_UUID" 2>/dev/null || true)"
                [ -n "$SEC_DEV" ] && break
                sleep 1
            done
            if [ -n "$SEC_DEV" ] && [ -b "$SEC_DEV" ]; then
                mkdir -p "$SEC_MNT"
                if ! mountpoint -q "$SEC_MNT"; then
                    mount -o rw,suid,exec,noatime "$SEC_DEV" "$SEC_MNT" || echo "[!] [U4.3d2] Failed to mount $SEC_DEV"
                fi
                if mountpoint -q "$SEC_MNT"; then
                    SEC_BASE="$SEC_MNT/$SEC_SUB"
                    mkdir -p \
                        "$SEC_BASE/steam" \
                        "$SEC_BASE/games" \
                        "$SEC_BASE/flatpak" \
                        "$SEC_BASE/opt" \
                        "$SEC_BASE/apt-archives/partial"
                    chown 1000:1000 "$SEC_BASE/steam" "$SEC_BASE/games" 2>/dev/null || true

                    seed_and_bind() {
                        src="$1"
                        dst="$2"
                        mkdir -p "$src" "$dst"
                        if [ -z "$(ls -A "$src" 2>/dev/null)" ] && [ -n "$(ls -A "$dst" 2>/dev/null)" ]; then
                            cp -a "$dst/." "$src/" 2>/dev/null || true
                        fi
                        mountpoint -q "$dst" || mount --bind "$src" "$dst" || true
                    }

                    seed_and_bind "$SEC_BASE/steam" "$CHROOT/home/chronos/.local/share/Steam"
                    seed_and_bind "$SEC_BASE/games" "$CHROOT/home/chronos/Games"
                    seed_and_bind "$SEC_BASE/flatpak" "$CHROOT/var/lib/flatpak"
                    seed_and_bind "$SEC_BASE/opt" "$CHROOT/opt"
                    seed_and_bind "$SEC_BASE/apt-archives" "$CHROOT/var/cache/apt/archives"
                    mkdir -p "$CHROOT/var/cache/apt/archives/partial"
                    chroot "$CHROOT" chown _apt:root /var/cache/apt/archives/partial 2>/dev/null || true
                    echo "[U4.3d2] Mounted secondary app storage ($SEC_DEV, UUID=$FS_UUID) into Debian."
                fi
            else
                echo "[!] [U4.3d2] Secondary storage UUID=$FS_UUID not found; continuing on main storage."
            fi
        fi
    fi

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
# [U5.0] EFI BOOTLOADER PATCHING (CHROMEOS FLEX MODE ONLY)
# ==============================================================================
if [ "$DEVICE_MODE" = "flex" ]; then
    echo "[U5.1] Backing up original EFI bootloader..."
    BACKUP_DIR="$MNT_EFI/efi/boot/.superos_backup"
    if [ ! -d "$BACKUP_DIR" ]; then
        mkdir -p "$BACKUP_DIR"
        cp -a "$MNT_EFI/efi/boot/bootx64.efi" "$BACKUP_DIR/" 2>/dev/null || true
        cp -a "$MNT_EFI/efi/boot/grub.cfg" "$BACKUP_DIR/" 2>/dev/null || true
    fi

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
else
    echo "[U5.0] Skipped EFI/GRUB patching (Chromebook RW_LEGACY / Depthcharge mode)."
fi

# ==============================================================================
# [U6.0] DEPTHCHARGE KERNEL UNLOCK, GPT SLOT LOCK & ANTI-SELF-HEAL
# ==============================================================================
echo "[U6.0] Finalizing Depthcharge boot compatibility, GPT lock & anti-self-heal..."

STATE_PART=$(part_path "$TARGET_DEV" 1)

# --- [U6.1] Disable ChromeOS A/B Auto-Updates (Reversible) ---
echo "[U6.1] Disabling ChromeOS update_engine on rootfs & stateful..."
if [ -d "$MNT_ROOT/etc/init" ]; then
    echo "manual" > "$MNT_ROOT/etc/init/update-engine.override"
fi

if [ -b "$STATE_PART" ]; then
    U6_STATE_MNT=$(mktemp -d /tmp/superos_u6_state.XXXXXX)
    if mount "$STATE_PART" "$U6_STATE_MNT" 2>/dev/null; then
        mkdir -p "$U6_STATE_MNT/etc"
        if [ -f "$MNT_ROOT/etc/lsb-release" ]; then
            grep -v '^CHROMEOS_AUSERVER=' "$MNT_ROOT/etc/lsb-release" > "$U6_STATE_MNT/etc/lsb-release"
        fi
        echo 'CHROMEOS_AUSERVER=http://127.0.0.1' >> "$U6_STATE_MNT/etc/lsb-release"
        sync
        umount "$U6_STATE_MNT"
    fi
    rmdir "$U6_STATE_MNT" 2>/dev/null || true
fi

# Unmount rootfs BEFORE clearing the superblock bit so the kernel doesn't overwrite it on unmount
sync
if mountpoint -q "$MNT_ROOT" 2>/dev/null; then
    umount "$MNT_ROOT"
fi

# --- [U6.2] Clear ChromeOS ext2/ext4 RO-Compat Bit (Offset 0x467 / 1127) ---
echo "[U6.2] Clearing ChromeOS RO-compat superblock bit on $ACTIVE_ROOT..."
printf '\x00' | dd of="$ACTIVE_ROOT" bs=1 seek=1127 count=1 conv=notrunc status=none
sync

# --- [U6.3] Strip dm-verity & Re-Sign Kernel for Depthcharge (Skipped on UEFI/Flex) ---
if command -v vbutil_kernel >/dev/null 2>&1 && vbutil_kernel --verify "$ACTIVE_KERN" >/dev/null 2>&1; then
    echo "[U6.3] Stripping dm-verity and re-signing $ACTIVE_KERN with ChromeOS devkeys..."
    U6_KTMP=$(mktemp -d /tmp/superos_u6_kern.XXXXXX)

    vbutil_kernel --verify "$ACTIVE_KERN" --verbose | tail -n 1 > "$U6_KTMP/config.orig"
    sed -E \
        -e 's/\bro\b/rw/g' \
        -e 's|root=/dev/dm-0|root=PARTUUID=%U/PARTNROFF=1|g' \
        -e 's/dm_verity\.[^ ]*//g' \
        -e 's/dm="[^"]*"//g' \
        -e 's/verity\.[^ ]*//g' \
        -e 's/  +/ /g' \
        "$U6_KTMP/config.orig" > "$U6_KTMP/config.new"

    vbutil_kernel --repack "$ACTIVE_KERN" \
        --oldblob "$ACTIVE_KERN" \
        --config "$U6_KTMP/config.new" \
        --keyblock /usr/share/vboot/devkeys/kernel.keyblock \
        --signprivate /usr/share/vboot/devkeys/kernel_data_key.vbprivk \
        --version 1

    rm -rf "$U6_KTMP"
else
    echo "[U6.3] $ACTIVE_KERN is not a vboot-signed kernel (UEFI/Flex mode) — skipping vbutil_kernel."
fi

# --- [U6.4] Lock GPT Boot Priority to Patched Slot ---
echo "[U6.4] Locking GPT boot priority to KERN-${ACTIVE_KERN_NUM} (and zeroing KERN-${INACTIVE_KERN_NUM})..."
cgpt add -i "$ACTIVE_KERN_NUM"   -P 15 -T 15 -S 1 "$TARGET_DEV"
cgpt add -i "$INACTIVE_KERN_NUM" -P 0  -T 0  -S 0 "$TARGET_DEV"
sync

# ==============================================================================
# [U7.0] CLEAN UNMOUNT & STRICT FILESYSTEM VERIFICATION
# ==============================================================================
echo "[U7.0] Unmounting and verifying $ACTIVE_ROOT..."
sync
mountpoint -q "$MNT_ROOT" && umount "$MNT_ROOT"
[ "$DEVICE_MODE" = "flex" ] && mountpoint -q "$MNT_EFI" && umount "$MNT_EFI"
e2fsck -fy "$ACTIVE_ROOT" || true
e2fsck -fn "$ACTIVE_ROOT"
sync

echo ""
echo "[+] Unlock complete on $TARGET_DEV (mode=$DEVICE_MODE, ROOT-$ACTIVE_SLOT)!"
if [ "$USE_SECONDARY" = true ]; then
    echo "    Secondary app storage configured (UUID=$SEC_UUID)."
    echo "    Bind targets: ~/.local/share/Steam, ~/Games, /var/lib/flatpak, /opt, /var/cache/apt/archives"
fi
echo "    1. Remove this USB and reboot into ChromeOS."
echo "    2. Sign in, open Crosh (Ctrl+Alt+T) -> 'shell', and run: sudo superos-install"
echo "    3. Reboot once after install to activate mounts, D-Bus, Audio, Samba, API & SSH."
