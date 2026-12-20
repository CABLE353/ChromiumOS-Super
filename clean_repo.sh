#!/bin/bash
# ChromiumOS Super - Project Directory Cleaner
# Usage: ./clean_repo.sh [--remove-recovery]

set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

echo "[C1.0] Deleting Windows Zone.Identifier alternate data stream files..."
find . -type f -name '*:Zone.Identifier' -print -delete

echo "[C2.0] Removing legacy monolithic .bin builders, flashers & old asset shims..."
LEGACY_FILES=(
    "build_base_image.sh"
    "build_super_osV2.sh"
    "chromeOS-Super.bin"
    "flasher.sh"
    "v11-chromeos-install.sh"
    "v11-write_gpt.sh"
    "assets/99-super-os.sh"
    "assets/sommelier-run"
    "assets/super-launcher"
    "assets/update-sommelier-shortcuts.sh"
)

for f in "${LEGACY_FILES[@]}"; do
    if [ -e "$f" ]; then
        rm -vf "$f"
    fi
done

if [ "${1:-}" = "--remove-recovery" ]; then
    echo "[C3.0] Removing stock Flex recovery .bin..."
    rm -vf chromeos_*_reven_recovery_*.bin
else
    echo "[C3.0] Kept stock Flex recovery .bin (pass --remove-recovery to delete it too)."
fi

[ -f VERSION ] || echo "v0.2.0" > VERSION

echo ""
echo "[+] Clean project tree:"
tree -L 2