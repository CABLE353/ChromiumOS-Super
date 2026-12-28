# ChromiumOS Super

A non-destructive, root-capable **Debian application layer** integrated directly into **ChromeOS Flex** and **Developer Mode Chromebooks (`RW_LEGACY`)**—bringing native `sudo`, full `apt`/Steam/Proton support, shared CRAS audio, ChromeOS Shelf pinning, and a classic Play Store–inspired app hub without a heavyweight VM.

![Version](https://img.shields.io/badge/version-v0.2.5-1A73E8?style=flat-square)
![Arch](https://img.shields.io/badge/arch-x86__64-4285F4?style=flat-square)
![Layer](https://img.shields.io/badge/layer-Debian-A81D33?style=flat-square)
![Targets](https://img.shields.io/badge/targets-ChromeOS%20Flex%20%7C%20Chromebook%20RW__LEGACY-5F6368?style=flat-square)

---

## Why ChromiumOS Super?

| Feature | ChromiumOS Super | Chromebrew | Crostini (Linux VM) |
| :--- | :--- | :--- | :--- |
| **`sudo` & System Daemons** | Full root inside a `suid,exec` Debian chroot (`sshd`, `pulseaudio`, `dbus`, `smbd`, setuid `bwrap`) | User-owned non-root prefix under `/usr/local` | Full root inside a VM |
| **Package Ecosystem** | Standard Debian (`apt`, multiarch `i386` for Steam, AppStream, `.deb` files) | Custom `crew` Ruby formulas | Standard Debian |
| **GUI & Shelf Integration** | Chromium-blue App Store, Store Pages, real icons, one-click Shelf pinning (`18001–18999`), `~/MyFiles` mount | Manual CLI/Sommelier launching | Native Launcher integration |
| **Audio Sharing** | Non-blocking, on-demand PulseAudio-to-CRAS bridge (speakers & Bluetooth A2DP) | Limited / manual | Built-in `virtio-snd` |
| **RAM Overhead** | Direct chroot (no VM memory reservation; ideal on 4 GB machines) | Minimal | Higher (`crosvm` guest VM) |

---

## System Architecture

```mermaid
flowchart TB
    subgraph HOST["ChromeOS / ChromeOS Flex Host (PID 1 Upstart)"]
        CRAS["CRAS Audio Server (/dev/snd)"]
        WAY["Wayland Compositor (/run/chrome/wayland-0)"]
        SHELF["ChromeOS Shelf & PWA Launcher"]
        IPT["iptables NAT (127.0.0.1:18000-18999 -> 8765)"]
        MYFILES["/home/chronos/user/MyFiles"]
        UPD["update-superos (GitHub OTA)"]
    end

    subgraph SERVICES["SuperOS Host Services (/etc/init/superos-*.conf)"]
        CORE["superos-core.conf\nMounts, D-Bus, PulseAudio, Samba, SSH :2222"]
        AUDIO["superos-audio.conf\ncras_test_client stdin feeder"]
        API["superos-api.conf\nStore & PWA bridge daemon"]
        FILES["superos-files.conf\nMyFiles bind mount"]
    end

    subgraph CHROOT["Debian Layer (/usr/local/super_os — suid,exec)"]
        PA["PulseAudio FIFO Sink\n/run/superos-audio/playback.pcm"]
        FEED["superos-audio-feeder.py\n(non-blocking, on-demand)"]
        SUP["assets/super\n(flock Xwayland + Sommelier + i915/AMD DRM)"]
        BRIDGE["super-bridge.py\n(:8765 Store + :18001-18999 PWAs)"]
        APPS["APT / Steam / Proton / Flatpak / Desktop Apps"]
    end

    subgraph SEC["Optional Secondary ext4 Storage (SD Card / SSD)"]
        SDIR["superos_apps/\nsteam | games | flatpak | opt | apt-archives"]
    end

    CORE --> CHROOT
    FILES --> MYFILES
    MYFILES <-->|"rbind ~/MyFiles"| CHROOT
    APPS --> PA --> FEED -->|"cras.pcm (paced)"| AUDIO --> CRAS
    APPS --> SUP --> WAY
    SHELF <--> IPT <--> BRIDGE
    BRIDGE --> SUP
    SDIR <-->|"UUID bind mounts\n(/etc/superos-storage.conf)"| APPS
    UPD -.->|"host configs & tools only"| SERVICES
```

---

## Interactive Unlocker Flow

`superos-unlocker.sh` runs offline from a Linux live USB and leaves **`STATE` (`p1`) untouched**. When main storage is under **64 GB** (common on 32 GB Chromebook eMMC models), it offers to offload heavy app install directories to a secondary `ext4` SD card or SSD mounted by `UUID`.

```mermaid
flowchart TD
    A["Boot Linux Live USB"] --> B["Run: sudo ./superos-unlocker.sh /dev/TARGET"]
    B --> C{"1. ChromeOS Flex\nor\n2. Chromebook (RW_LEGACY)?"}
    C -->|"1. Flex"| D["Will patch p12 GRUB/EFI + cros_debug"]
    C -->|"2. Chromebook"| E{"dm-verity disabled\non KERN-A/B?"}
    E -->|"No"| F["Stop & show make_dev_ssd.sh command"]
    E -->|"Yes"| G["Skip p12 patching (keep Depthcharge)"]
    D --> H["Confirm main storage capacity (GB)"]
    G --> H
    H --> I{"Capacity < 64 GB?"}
    I -->|"Yes"| J["Recommend SD card / secondary drive\nor Skip (single drive)"]
    I -->|"No"| K["Single-drive default\n(optional secondary drive prompt)"]
    J -->|"Secondary"| L["Menu of real connected drives\n(excludes OS disk & live USB)"]
    K -->|"Yes"| L
    L --> M["Reuse existing ext4 OR format GPT+ext4\nCreate superos_apps/ directories"]
    M --> N["Write /etc/superos-storage.conf (UUID)"]
    J -->|"Skip"| O["Write single-drive config"]
    K -->|"No"| O
    N --> P["Unlock ROOT-A/B, inject Upstart services,\nfreeze update-engine, verify with e2fsck"]
    O --> P
```

---

## Supported Devices & Prerequisites

- **Architecture:** `x86_64` only (Intel `i915`/`xe` and AMD `amdgpu`/`radeon` GPUs prioritized automatically in `assets/super`). ARM Chromebooks are not supported.
- **Mode 1 — ChromeOS Flex (`flex`):** Generic PCs or Chromebooks flashed with **MrChromebox UEFI Full ROM**.
- **Mode 2 — Stock Chromebook (`chromebook`):** Developer Mode enabled (with or without **MrChromebox `RW_LEGACY`**). Before running the offline USB unlocker on stock ChromeOS, remove rootfs verification inside ChromeOS Dev Mode and reboot once:
  ```bash
  # Use --partition 2 for Slot A (KERN-A) or --partition 4 for Slot B (KERN-B)
  sudo /usr/share/vboot/bin/make_dev_ssd.sh --remove_rootfs_verification --partition 2
  ```
- **Storage Recommendation:**
  - **64 GB or larger:** Single-drive install works comfortably.
  - **Under 64 GB (e.g., 32 GB eMMC):** Recommended to attach an SD card or USB SSD formatted as **`ext4`** (Linux permissions/symlinks/`suid,exec` are required; `exfat` and `fat32` will not work). The base OS stays in `/usr/local/super_os`, while these directories bind-mount from the secondary drive:
    - `superos_apps/steam` → `~/.local/share/Steam`
    - `superos_apps/games` → `~/Games`
    - `superos_apps/flatpak` → `/var/lib/flatpak`
    - `superos_apps/opt` → `/opt`
    - `superos_apps/apt-archives` → `/var/cache/apt/archives`

---

## Installation

### 1. Unlock From a Linux Live USB

Clone or download this repo onto a Linux live USB, then target the ChromeOS internal drive (`/dev/sda`, `/dev/nvme0n1`, or `/dev/mmcblk0`):

```bash
sudo ./superos-unlocker.sh /dev/mmcblk0
```

Follow the interactive prompts (Flex vs. Chromebook, storage capacity, and optional secondary drive).

### 2. Install the Debian Layer

1. Remove the USB and reboot into ChromeOS.
2. Sign in, open **Crosh** (`Ctrl+Alt+T`), type `shell`, and run:
   ```bash
   sudo superos-install
   ```
   *(Anti-wipe protected: refuses to overwrite an existing install unless `--reinstall-wipe` is explicitly passed.)*
3. Reboot once to activate mounts, secondary storage bindings, D-Bus, PulseAudio/CRAS bridge, Samba, SSH (`127.0.0.1:2222`), and the Store API (`127.0.0.1:8765`).

### 3. Open & Pin the Store

Open **`http://127.0.0.1:8765`** in Chrome and click **Pin Store** (top-right) to dock **ChromiumOS Super Store** onto your Shelf with its shopping-bag / Chromium-wheel / white-`S` icon.

---

## Key Features

### ChromiumOS Super Store (`assets/super-bridge.py`)
- **Classic Pre-Android 7 Play Store Layout in Chromium Palette:** Elevated `#1A73E8` blue bar, `#F1F3F4` canvas, hairline dividers, white cards, and `#E8F0FE` tint callouts.
- **Store Front (`Discover`):** Shows featured **uninstalled** apps and hero spotlights; switches cleanly between **Games**, **Installed Apps** (with a **Show system utilities** filter), and **My Apps & Updates**.
- **Tiles or List View:** Persistent layout toggle in the subbar lets you switch between grid tiles and single-column Play-style rows.
- **Full App Store Pages:** Clicking any card or search result opens a detail page (`#/app/...` or `#/pkg/...`) with themed hero banner, stat badge strip (size, version, category, source), expandable **Read More** details/dependencies, async screenshots (`screenshots.debian.net` / Flathub), and similar apps.
- **Real App Icons:** Resolves icons across local themes, Flatpak exports, Debian AppStream `swcatalog` caches, Steam launcher paths, and Flathub API v2 (cached on disk under `~/.config/chromiumos-super/icon_cache/`). Install `librsvg2-bin` inside Debian for crisp SVG-to-PNG Shelf icon rasterization.
- **Lock-Safe APT Queue:** Threaded backend (`ThreadingHTTPServer`) with live progress bars, expandable logs, real exit statuses, and `dpkg -S` package resolution on uninstall.

### Native Shelf Pinning
- Per-app PWA wrappers serve deterministic ports in **`18001–18999`** (redirected by `iptables` to `super-bridge.py` on `8765`) with real PNG icons, Service Workers, and `launch_handler` existing-window focus.
- Launches are debounced (2.5 s) and routed through `assets/super` with `flock`-locked Xwayland display allocation to prevent duplicate-launch races.

### Non-Blocking Shared CRAS Audio (`assets/superos-audio-feeder.py`)
- Replaces blocking FIFO reads (which previously stalled ChromeOS CRAS and Bluetooth A2DP headsets when Debian went quiet).
- Opens `cras_test_client` **on demand** when Debian plays audio, streams 4 KB non-blocking chunks with reduced pipe buffer sizes, and cleanly disconnects after ~4 s of silence—so ChromeOS and Debian mix smoothly over both speakers and Bluetooth.

### Steam & Gaming Tips
- `assets/super` automatically includes `/usr/games` and `/usr/local/games` in `PATH`, checks `/usr/bin/bwrap` for SteamRT3, passes `-no-cef-sandbox -cef-disable-gpu` (and `-silent` for direct game launches), and runs Steam under `nice -n 10`.
- **MTG Arena Mulligan / Scry Fix:** Use **Proton 10** (or latest **GE-Proton10**) under *Properties → Compatibility* in Steam to resolve drag/hitbox issues seen on older Proton 9 builds.
- **Intel iGPU Focus-Loss Flickering:** `--enable-hardware-overlays=` is appended to `/etc/chrome_dev.conf` to stabilize window compositing.

### Zero-Drift GitHub OTA Updates
- Every push to `main` touching `superos-unlocker.sh`, `build_host_update.sh`, `assets/**`, or `VERSION` triggers `.github/workflows/ota-build.yml`, publishing `superos-host-update.tar.gz` (+ `.sha256`) to GitHub Releases.
- Run `update-superos` (or `sudo update-superos --force` from the ChromeOS host shell) to update Upstart configs, host commands, and Debian wrapper scripts **without touching your Debian packages, `/home/chronos`, or `/etc/superos-storage.conf`**.

---

## Repository Structure

```text
ChromiumOS-Super/
├── .github/workflows/ota-build.yml   # Builds & publishes host OTA release tarballs
├── assets/
│   ├── super                         # Sommelier/Xwayland + Wayland + DRM + Steam wrapper
│   ├── super-bridge.py               # ChromiumOS Super Store & Shelf PWA server
│   ├── superos-audio-feeder.py       # Non-blocking on-demand PulseAudio -> CRAS feeder
│   ├── superos-fix-bwrap             # Bubblewrap sandbox helper for SteamRT3
│   └── update-superos                # Wrapper to invoke host OTA from inside Debian
├── build_host_update.sh              # Extracts host heredocs from superos-unlocker.sh
├── superos-unlocker.sh               # Dual-mode USB unlocker + secondary drive wizard
└── VERSION                           # Current OTA release tag (e.g., v0.2.5)
```

---

## Useful Commands & Troubleshooting

| Task | Command |
| :--- | :--- |
| Check GPU, Sommelier, Steam, `bwrap`, PulseAudio & D-Bus | `super --info` |
| Update host configs & wrapper tools from GitHub | `update-superos` |
| Force-reinstall latest OTA payload | `update-superos --force` |
| Restart the Store API (no reboot needed) | `sudo chroot /proc/1/root restart superos-api` |
| Restart the CRAS audio bridge (no reboot needed) | `sudo chroot /proc/1/root restart superos-audio` |
| Inspect boot/mount/secondary-storage log | `cat /run/superos-core.log` |
| Inspect Store / app launch log | `tail -n 60 /tmp/super-bridge.log` |
| Enable crisp SVG → PNG Shelf icons | `sudo apt-get install -y librsvg2-bin` |
| Return from SuperOS shell to bare-metal ChromeOS host | `exit` |

### Restoring Stock ChromeOS Flex Bootloader
In Flex mode, the unlocker backs up the original bootloader to `/efi/boot/.superos_backup/` on `p12` before making any EFI edits.

---

## Current Notes
- Animated custom boot splash frame injection (`assets/splash_animation`) is still being tuned across ChromeOS Flex asset directories.
- Optional screenshots can be placed in `docs/screenshots/` and linked directly under a **Screenshots** section once added to the repo.
