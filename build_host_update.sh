#!/bin/bash
# ChromiumOS Super - Host OTA Update Bundle Builder
# Outputs: dist/superos-host-update.tar.gz (+ .sha256)
# Usage:   ./build_host_update.sh

set -euo pipefail

# ==============================================================================
# [H0.0] PATHS, VERSION & CLEANUP TRAP
# ==============================================================================
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ASSETS_DIR="$SCRIPT_DIR/assets"
OUT_DIR="$SCRIPT_DIR/dist"
OUT_TAR="$OUT_DIR/superos-host-update.tar.gz"
VERSION="$(tr -d '\r\n ' < "$SCRIPT_DIR/VERSION" 2>/dev/null || echo "v0.2.1")"
GITHUB_REPO="${SUPEROS_GITHUB_REPO:-CABLE353/ChromiumOS-Super}"

WORK_DIR=$(mktemp -d /tmp/superos_host_update.XXXXXX)
trap 'rm -rf "$WORK_DIR" 2>/dev/null || true' EXIT

PKG="$WORK_DIR/superos-host-update"
mkdir -p "$PKG/host/etc/init" "$PKG/host/etc/profile.d" "$PKG/host/usr/bin" "$PKG/debian-tools" "$OUT_DIR"

# ==============================================================================
# [H1.0] EXTRACT HOST FILES DIRECTLY FROM superos-unlocker.sh (ZERO DRIFT)
# ==============================================================================
echo "[H1.0] Extracting host scripts & Upstart configs from superos-unlocker.sh ($VERSION)..."
extract_heredoc() {
    local marker="$1" dest="$2"
    awk "/cat << '${marker}'/{flag=1;next} /^${marker}\$/{flag=0} flag" "$SCRIPT_DIR/superos-unlocker.sh" > "$dest"
    [ -s "$dest" ] || { echo "ERROR: Failed to extract $marker from superos-unlocker.sh"; exit 1; }
}

extract_heredoc_optional() {
    local marker="$1" dest="$2"
    awk "/cat << '${marker}'/{flag=1;next} /^${marker}\$/{flag=0} flag" "$SCRIPT_DIR/superos-unlocker.sh" > "$dest"
    [ -s "$dest" ] || rm -f "$dest"
}

extract_heredoc "EOF_INSTALL" "$PKG/host/usr/bin/install-superos"
extract_heredoc "EOF_UPDATE"  "$PKG/host/usr/bin/update-superos"
extract_heredoc "EOF_PROFILE" "$PKG/host/etc/profile.d/99-superos-shell.sh"
extract_heredoc "EOF_CORE"    "$PKG/host/etc/init/superos-core.conf"
extract_heredoc "EOF_API"     "$PKG/host/etc/init/superos-api.conf"
extract_heredoc "EOF_AUDIO"   "$PKG/host/etc/init/superos-audio.conf"
extract_heredoc_optional "EOF_FILES" "$PKG/host/etc/init/superos-files.conf"

sed -i "s|__GITHUB_REPO__|${GITHUB_REPO}|g" \
    "$PKG/host/usr/bin/install-superos" \
    "$PKG/host/usr/bin/update-superos"

chmod 0755 "$PKG/host/usr/bin/install-superos" "$PKG/host/usr/bin/update-superos"
chmod 0644 "$PKG/host/etc/profile.d/99-superos-shell.sh" "$PKG/host/etc/init"/superos-*.conf

# ==============================================================================
# [H2.0] BUNDLE EXTERNAL WRAPPER TOOLS & VERSION TAG
# ==============================================================================
echo "[H2.0] Bundling assets/super, assets/update-superos, optional helpers & VERSION..."
cp "$ASSETS_DIR/super" "$PKG/debian-tools/super"
chmod 0755 "$PKG/debian-tools/super"
cp "$ASSETS_DIR/update-superos" "$PKG/debian-tools/update-superos"
chmod 0755 "$PKG/debian-tools/update-superos"

for opt_tool in super-bridge.py superos-fix-bwrap; do
    if [ -f "$ASSETS_DIR/$opt_tool" ]; then
        cp "$ASSETS_DIR/$opt_tool" "$PKG/debian-tools/$opt_tool"
        chmod 0755 "$PKG/debian-tools/$opt_tool"
        for opt_tool in super-bridge.py superos-fix-bwrap superos-audio-feeder.py; do
    fi
done

echo "$VERSION" > "$PKG/VERSION"

# ==============================================================================
# [H3.0] PACK ARCHIVE & SHA256
# ==============================================================================
echo "[H3.0] Packing $OUT_TAR..."
tar -czf "$OUT_TAR" -C "$WORK_DIR" superos-host-update
sha256sum "$OUT_TAR" > "${OUT_TAR}.sha256"
echo "[+] Built: $(ls -lh "$OUT_TAR") ($VERSION)"
