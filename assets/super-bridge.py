#!/usr/bin/env python3
"""ChromiumOS Super Store & Native Shelf Bridge (Classic Play Store Front Edition)."""

import base64
import glob
import hashlib
import http.server
import json
import math
import os
import shlex
import shutil
import struct
import subprocess
import threading
import time
import urllib.parse
import zlib

os.environ["PATH"] = (
    "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin:"
    "/usr/local/games:/usr/games:/var/lib/flatpak/exports/bin:/home/chronos/.local/bin:"
    + os.environ.get("PATH", "")
)
os.environ["HOME"] = "/home/chronos"
os.environ["XDG_CONFIG_HOME"] = "/home/chronos/.config"

CONFIG_DIR = "/home/chronos/.config/chromiumos-super"
SHORTCUTS_FILE = os.path.join(CONFIG_DIR, "shortcuts.json")
os.makedirs(CONFIG_DIR, exist_ok=True)

STORE_NAME = "ChromiumOS Super Store"
SHORTCUTS_PORT = 18000

CURATED_APPS = [
    {"name": "steam-installer", "bin": "steam", "title": "Steam", "cat": "Games", "color": "#1B2838", "badge": "ST", "desc": "PC gaming client with Proton compatibility for Windows games like MTG Arena."},
    {"name": "vlc", "bin": "vlc", "title": "VLC Media Player", "cat": "Media", "color": "#EF6C00", "badge": "VL", "desc": "Plays local video, audio, DVDs, and network streams with minimal overhead."},
    {"name": "gimp", "bin": "gimp", "title": "GIMP", "cat": "Graphics", "color": "#5D4037", "badge": "GI", "desc": "Full-featured image manipulation program for editing and retouching."},
    {"name": "inkscape", "bin": "inkscape", "title": "Inkscape", "cat": "Graphics", "color": "#37474F", "badge": "IK", "desc": "Vector graphics editor for SVG icons, logos, and diagrams."},
    {"name": "libreoffice", "bin": "libreoffice", "title": "LibreOffice", "cat": "Office", "color": "#43A047", "badge": "LO", "desc": "Complete open-source office suite with Writer, Calc, and Impress."},
    {"name": "thunar", "bin": "thunar", "title": "Thunar File Manager", "cat": "Tools", "color": "#1E88E5", "badge": "TH", "desc": "Fast file manager with tabs, split view, and ChromeOS MyFiles access."},
    {"name": "geany", "bin": "geany", "title": "Geany IDE", "cat": "Tools", "color": "#00897B", "badge": "GE", "desc": "Lightweight, snappy code editor and IDE for scripts, C, and Python."},
    {"name": "audacity", "bin": "audacity", "title": "Audacity", "cat": "Media", "color": "#3949AB", "badge": "AU", "desc": "Multi-track audio editor, recorder, and sound mixing utility."},
    {"name": "firefox-esr", "bin": "firefox-esr", "title": "Firefox ESR", "cat": "Internet", "color": "#E65100", "badge": "FF", "desc": "Desktop Mozilla Firefox browser running inside ChromiumOS Super."},
    {"name": "krita", "bin": "krita", "title": "Krita", "cat": "Graphics", "color": "#7B1FA2", "badge": "KR", "desc": "Digital painting and illustration studio built for artists."},
    {"name": "filezilla", "bin": "filezilla", "title": "FileZilla", "cat": "Internet", "color": "#C62828", "badge": "FZ", "desc": "Fast FTP, FTPS, and SFTP file transfer client."},
    {"name": "obs-studio", "bin": "obs", "title": "OBS Studio", "cat": "Media", "color": "#263238", "badge": "OB", "desc": "Screen recording and live streaming studio."},
    {"name": "retroarch", "bin": "retroarch", "title": "RetroArch", "cat": "Games", "color": "#455A64", "badge": "RA", "desc": "Unified frontend for classic retro console emulators and cores."},
    {"name": "dosbox", "bin": "dosbox", "title": "DOSBox", "cat": "Games", "color": "#6D4C41", "badge": "DB", "desc": "x86 emulator for classic DOS games and legacy utilities."},
    {"name": "mousepad", "bin": "mousepad", "title": "Mousepad", "cat": "Tools", "color": "#546E7A", "badge": "MP", "desc": "Clean, lightweight plain-text editor."},
    {"name": "supertux", "bin": "supertux2", "title": "SuperTux", "cat": "Games", "color": "#0277BD", "badge": "TX", "desc": "Classic 2D jump-and-run platformer starring Tux."},
]

# ==============================================================================
# ICON GENERATION (SHOPPING BAG + CHROMIUM WHEEL + WHITE 'S')
# ==============================================================================
STORE_ICON_SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 192 192" width="192" height="192">
  <defs>
    <filter id="sh" x="-10%" y="-10%" width="120%" height="125%">
      <feDropShadow dx="0" dy="3" stdDeviation="3" flood-color="#000000" flood-opacity="0.22"/>
    </filter>
    <clipPath id="wheelClip">
      <circle cx="96" cy="116" r="44"/>
    </clipPath>
  </defs>
  <path d="M 68 54 C 68 24, 124 24, 124 54" fill="none" stroke="#CFD8DC" stroke-width="11" stroke-linecap="round"/>
  <path d="M 68 54 C 68 24, 124 24, 124 54" fill="none" stroke="#ECEFF1" stroke-width="6" stroke-linecap="round"/>
  <rect x="24" y="48" width="144" height="130" rx="14" fill="#FAFAFA" stroke="#E0E0E0" stroke-width="2" filter="url(#sh)"/>
  <path d="M 25 62 L 167 62 L 167 59 C 167 52, 162 49, 155 49 L 37 49 C 30 49, 25 52, 25 59 Z" fill="#EEEEEE"/>
  <circle cx="68" cy="61" r="4.5" fill="#B0BEC5"/>
  <circle cx="124" cy="61" r="4.5" fill="#B0BEC5"/>
  <g clip-path="url(#wheelClip)">
    <path d="M 96 95 L 152 95 L 152 55 L 40 55 L 40 95 L 77.8 126.5 Z" fill="#3367D6"/>
    <path d="M 96 95 L 152 95 L 152 170 L 82 170 L 114.2 126.5 Z" fill="#A6C8FF"/>
    <path d="M 77.8 126.5 L 40 62 L 40 170 L 82 170 L 114.2 126.5 Z" fill="#669DF6"/>
  </g>
  <circle cx="96" cy="116" r="21" fill="#FFFFFF"/>
  <circle cx="96" cy="116" r="17" fill="#1A73E8"/>
  <text x="96" y="124.5" text-anchor="middle" font-family="Roboto, Arial, Helvetica, sans-serif" font-weight="700" font-size="25" fill="#FFFFFF">S</text>
</svg>"""

_PNG_CACHE = {}


def _encode_png_rgba(w, h, rgba_bytes):
    def chunk(ctype, data):
        return struct.pack("!I", len(data)) + ctype + data + struct.pack("!I", zlib.crc32(ctype + data) & 0xFFFFFFFF)

    raw = bytearray()
    stride = w * 4
    for y in range(h):
        raw.append(0)
        start = y * stride
        raw.extend(rgba_bytes[start:start + stride])
    ihdr = struct.pack("!IIBBBBB", w, h, 8, 6, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(bytes(raw), 6)) + chunk(b"IEND", b"")


def _rasterize_svg_via_tool(svg_bytes, size=192):
    rsvg = shutil.which("rsvg-convert")
    if rsvg:
        try:
            res = subprocess.run([rsvg, "-w", str(size), "-h", str(size), "-f", "png"], input=svg_bytes, capture_output=True, timeout=5)
            if res.returncode == 0 and res.stdout.startswith(b"\x89PNG"):
                return res.stdout
        except Exception:
            pass
    return None


def _render_store_icon_png_pure(size=192):
    s = size / 192.0
    buf = bytearray(size * size * 4)

    def blend(idx, r, g, b, a):
        if a <= 0:
            return
        if a >= 255 or buf[idx + 3] == 0:
            buf[idx] = r
            buf[idx + 1] = g
            buf[idx + 2] = b
            buf[idx + 3] = a
            return
        fa = a / 255.0
        inv = 1.0 - fa
        buf[idx] = int(r * fa + buf[idx] * inv)
        buf[idx + 1] = int(g * fa + buf[idx + 1] * inv)
        buf[idx + 2] = int(b * fa + buf[idx + 2] * inv)
        buf[idx + 3] = min(255, int(a + buf[idx + 3] * inv))

    def dist_s(px, py):
        cx, cy, rad = 96.0, 116.0, 5.4
        dx1, dy1 = px - cx, py - (cy - rad)
        ang1 = math.degrees(math.atan2(dy1, dx1))
        if -28.0 < ang1 < 90.0:
            ex1 = cx + rad * math.cos(math.radians(-28.0))
            ey1 = (cy - rad) + rad * math.sin(math.radians(-28.0))
            d1 = math.hypot(px - ex1, py - ey1)
        else:
            d1 = abs(math.hypot(dx1, dy1) - rad)

        dx2, dy2 = px - cx, py - (cy + rad)
        ang2 = math.degrees(math.atan2(dy2, dx2))
        if ang2 > 152.0 or ang2 < -90.0:
            ex2 = cx + rad * math.cos(math.radians(152.0))
            ey2 = (cy + rad) + rad * math.sin(math.radians(152.0))
            d2 = math.hypot(px - ex2, py - ey2)
        else:
            d2 = abs(math.hypot(dx2, dy2) - rad)
        return min(d1, d2)

    cx, cy = 96.0, 116.0
    r_outer, r_ring, r_core = 44.0, 21.0, 17.0

    for y in range(size):
        py = (y + 0.5) / s
        for x in range(size):
            px = (x + 0.5) / s
            idx = (y * size + x) * 4

            if py <= 54.0:
                hd = abs(math.hypot(px - 96.0, py - 52.0) - 28.0)
                if hd < 6.0:
                    alpha = int(max(0.0, min(1.0, 6.0 - hd)) * 255)
                    col = (232, 236, 239) if hd < 2.8 else (196, 204, 210)
                    blend(idx, col[0], col[1], col[2], alpha)

            bx = max(abs(px - 96.0) - 58.0, 0.0)
            by = max(abs(py - 113.0) - 51.0, 0.0)
            bd = math.hypot(bx, by) - 14.0

            sbx = max(abs(px - 96.0) - 58.0, 0.0)
            sby = max(abs(py - 116.0) - 51.0, 0.0)
            sbd = math.hypot(sbx, sby) - 14.0
            if 0.0 <= sbd < 5.0 and bd > 0.0:
                blend(idx, 0, 0, 0, int((1.0 - sbd / 5.0) * 55))

            if bd < 1.0:
                ba = int(max(0.0, min(1.0, 1.0 - bd)) * 255)
                if bd > -1.5:
                    blend(idx, 216, 220, 224, ba)
                elif py < 62.0:
                    blend(idx, 238, 240, 242, ba)
                else:
                    blend(idx, 250, 250, 250, ba)

                for ex in (68.0, 124.0):
                    ed = math.hypot(px - ex, py - 61.0) - 4.2
                    if ed < 1.0:
                        blend(idx, 176, 190, 197, int(max(0.0, min(1.0, 1.0 - ed)) * 255))

                dx, dy = px - cx, py - cy
                r = math.hypot(dx, dy)
                if r < r_outer + 1.0:
                    wa = int(max(0.0, min(1.0, r_outer + 0.5 - r)) * 255)
                    if r > r_ring - 0.5:
                        ratio = min(1.0, max(-1.0, r_ring / max(r, r_ring)))
                        eff = (math.degrees(math.atan2(dy, dx) - math.acos(ratio)) + 90.0) % 360.0
                        if eff < 120.0:
                            col = (166, 200, 255)
                        elif eff < 240.0:
                            col = (102, 157, 246)
                        else:
                            col = (51, 103, 214)
                        blend(idx, col[0], col[1], col[2], wa)

                    if r < r_ring + 0.8:
                        blend(idx, 255, 255, 255, int(max(0.0, min(1.0, r_ring + 0.5 - r)) * 255))
                    if r < r_core + 0.8:
                        blend(idx, 26, 115, 232, int(max(0.0, min(1.0, r_core + 0.5 - r)) * 255))
                    if r < r_core:
                        sd = dist_s(px, py) - 2.1
                        if sd < 1.0:
                            blend(idx, 255, 255, 255, int(max(0.0, min(1.0, 1.0 - sd)) * 255))

    return _encode_png_rgba(size, size, buf)


def get_store_icon_png():
    if "store_png" not in _PNG_CACHE:
        png = _rasterize_svg_via_tool(STORE_ICON_SVG.encode("utf-8"), 192)
        if not png:
            png = _render_store_icon_png_pure(192)
        _PNG_CACHE["store_png"] = png
    return _PNG_CACHE["store_png"]


def render_fallback_app_png(name, size=192):
    key = f"fb:{name.lower()}"
    if key in _PNG_CACHE:
        return _PNG_CACHE[key]
    palette = [
        (104, 159, 56), (25, 118, 210), (0, 137, 123),
        (245, 124, 0), (123, 31, 162), (194, 24, 91),
    ]
    r0, g0, b0 = palette[int(hashlib.md5(name.encode()).hexdigest()[:4], 16) % len(palette)]
    letter = (name.strip()[:1] or "S").upper()
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 192 192" width="192" height="192">'
        f'<rect x="12" y="12" width="168" height="168" rx="34" fill="rgb({r0},{g0},{b0})"/>'
        f'<text x="96" y="126" text-anchor="middle" font-family="Roboto, Arial, sans-serif" '
        f'font-weight="700" font-size="94" fill="#FFFFFF">{letter}</text></svg>'
    ).encode("utf-8")
    png = _rasterize_svg_via_tool(svg, size)
    if not png:
        buf = bytearray(size * size * 4)
        half = size / 2.0
        lim = half - size * 0.06
        rad = size * 0.18
        for y in range(size):
            for x in range(size):
                bx = max(abs(x + 0.5 - half) - (lim - rad), 0.0)
                by = max(abs(y + 0.5 - half) - (lim - rad), 0.0)
                d = math.hypot(bx, by) - rad
                if d < 1.0:
                    idx = (y * size + x) * 4
                    buf[idx] = r0
                    buf[idx + 1] = g0
                    buf[idx + 2] = b0
                    buf[idx + 3] = int(max(0.0, min(1.0, 1.0 - d)) * 255)
        png = _encode_png_rgba(size, size, buf)
    _PNG_CACHE[key] = png
    return png


# ==============================================================================
# APT BACKGROUND QUEUE (LOCK-SAFE WITH LIVE LOGS & EXIT STATUS)
# ==============================================================================
apt_lock = threading.Lock()
apt_queue = []
install_progress = {
    "task": "",
    "pct": "0.0%",
    "done": True,
    "status": "idle",
    "pkg": "",
    "queued": [],
    "logs": [],
}


def _append_log(line):
    line = line.rstrip("\r\n")
    if not line:
        return
    with apt_lock:
        install_progress["logs"].append(line)
        if len(install_progress["logs"]) > 40:
            install_progress["logs"] = install_progress["logs"][-40:]


def _apt_cache_stale():
    lists_dir = "/var/lib/apt/lists"
    try:
        entries = [os.path.join(lists_dir, f) for f in os.listdir(lists_dir) if f != "lock" and not os.path.isdir(os.path.join(lists_dir, f))]
        if not entries:
            return True
        newest = max(os.path.getmtime(f) for f in entries)
        return (time.time() - newest) > 3600
    except Exception:
        return True


def _run_step(cmd, scale_start=0.0, scale_end=100.0):
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1)
    for line in iter(proc.stdout.readline, ""):
        if line.startswith("pmstatus:"):
            parts = line.split(":")
            if len(parts) >= 3:
                try:
                    raw_pct = float(parts[2])
                    mapped = scale_start + (raw_pct / 100.0) * (scale_end - scale_start)
                    with apt_lock:
                        install_progress["pct"] = f"{mapped:.1f}%"
                except Exception:
                    pass
            if len(parts) >= 4:
                _append_log(parts[3].strip())
        elif line.startswith("dlstatus:"):
            parts = line.split(":")
            if len(parts) >= 4:
                _append_log(parts[3].strip())
        else:
            _append_log(line)
    return proc.wait()


def apt_worker():
    while True:
        item = None
        with apt_lock:
            if apt_queue:
                item = apt_queue.pop(0)
                install_progress.update({
                    "task": item["task"],
                    "pct": "2.0%",
                    "done": False,
                    "status": "running",
                    "pkg": item["pkg"],
                    "queued": [q["pkg"] for q in apt_queue],
                    "logs": [f"==> {item['task']}"],
                })
        if not item:
            time.sleep(0.4)
            continue

        rc = 0
        try:
            steps = item["steps"]
            if item.get("update_if_stale") and _apt_cache_stale():
                steps = [
                    (["sudo", "env", "DEBIAN_FRONTEND=noninteractive", "apt-get", "update", "-y"], 2.0, 20.0),
                    *[(c, 20.0, 99.0) for c, _, _ in steps],
                ]
            for cmd, s0, s1 in steps:
                rc = _run_step(cmd, s0, s1)
                if rc != 0:
                    break
        except Exception as e:
            _append_log(f"ERROR: {e}")
            rc = 1

        with apt_lock:
            install_progress["pct"] = "100.0%" if rc == 0 else install_progress["pct"]
            install_progress["done"] = True
            install_progress["status"] = "ok" if rc == 0 else "error"
            install_progress["queued"] = [q["pkg"] for q in apt_queue]
            install_progress["logs"].append(f"[!] Task failed with exit code {rc}" if rc != 0 else "[+] Completed successfully.")


threading.Thread(target=apt_worker, daemon=True).start()


def queue_apt_task(task_name, pkg, steps, update_if_stale=False):
    with apt_lock:
        if (not install_progress["done"] and install_progress.get("pkg") == pkg) or any(q["pkg"] == pkg for q in apt_queue):
            return False
        apt_queue.append({
            "task": task_name,
            "pkg": pkg,
            "steps": steps,
            "update_if_stale": update_if_stale,
        })
        install_progress["queued"] = [q["pkg"] for q in apt_queue]
        return True


# ==============================================================================
# DESKTOP APP REGISTRY, ICON RESOLVER & DEBOUNCED LAUNCHER
# ==============================================================================
_APP_CACHE = {"ts": 0.0, "apps": [], "by_id": {}}
_LAUNCH_LOCK = threading.Lock()
_LAUNCH_COOLDOWN = {}
LAUNCH_DEBOUNCE_SEC = 2.5


def get_deterministic_port(app_id):
    return 18001 + (int(hashlib.md5(app_id.encode()).hexdigest()[:8], 16) % 999)


def _strip_field_codes(tokens):
    cleaned = []
    for tok in tokens:
        if tok in ("%f", "%F", "%u", "%U", "%d", "%D", "%n", "%N", "%i", "%c", "%k", "%v", "%m"):
            continue
        cleaned.append(tok.replace("%U", "").replace("%u", "").replace("%F", "").replace("%f", ""))
    return [t for t in cleaned if t]


def _classify_category(cats_raw):
    c = cats_raw.lower()
    if "game" in c:
        return "Games"
    if any(k in c for k in ("audiovideo", "audio", "video", "music", "player")):
        return "Media"
    if any(k in c for k in ("network", "webbrowser", "email", "chat")):
        return "Internet"
    if any(k in c for k in ("graphics", "2dgraphics", "3dgraphics", "photography")):
        return "Graphics"
    if any(k in c for k in ("office", "spreadsheet", "wordprocessor", "publishing")):
        return "Office"
    if any(k in c for k in ("development", "ide", "programming")):
        return "Tools"
    return "Tools"


def parse_desktop_file(filepath):
    in_entry = False
    data = {}
    try:
        with open(filepath, "r", encoding="utf-8", errors="ignore") as f:
            for raw in f:
                line = raw.strip()
                if not line or line.startswith("#"):
                    continue
                if line.startswith("["):
                    if line == "[Desktop Entry]":
                        in_entry = True
                    elif in_entry:
                        break
                    continue
                if not in_entry or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                k = k.strip()
                if k not in data:
                    data[k] = v.strip()
    except Exception:
        return None

    if data.get("Type", "Application") != "Application":
        return None
    if data.get("NoDisplay", "").lower() == "true" or data.get("Hidden", "").lower() == "true":
        return None
    name = data.get("Name", "").strip()
    exec_raw = data.get("Exec", "").strip()
    if not name or not exec_raw:
        return None

    try:
        tokens = _strip_field_codes(shlex.split(exec_raw))
    except Exception:
        tokens = _strip_field_codes(exec_raw.split())
    if not tokens or tokens[0] == "sommelier-run":
        return None

    cats_raw = data.get("Categories", "")
    cats_low = cats_raw.lower()
    only_show = data.get("OnlyShowIn", "").lower()
    is_system = (
        "settings" in cats_low
        or "desktopsettings" in cats_low
        or "hardwaresettings" in cats_low
        or "x-xfce-settingsdialog" in cats_low
        or data.get("X-XFCE-SettingsDialog", "").lower() == "true"
        or (bool(only_show) and "xfce" in only_show and not any(k in cats_low for k in ("game", "audiovideo", "network", "graphics", "office", "development")))
        or name.lower().endswith(" settings")
        or name.lower() in ("bulk rename", "clipboard manager", "about xfce", "dictionary")
    )

    base_name = os.path.basename(filepath)
    app_id = os.path.splitext(base_name)[0].lower()
    app_id = "".join(ch if (ch.isalnum() or ch in "._-") else "_" for ch in app_id)

    return {
        "id": app_id,
        "name": name,
        "comment": data.get("Comment", data.get("GenericName", "")).strip(),
        "exec_tokens": tokens,
        "binary": tokens[0],
        "path": data.get("Path", "").strip(),
        "terminal": data.get("Terminal", "").lower() == "true",
        "icon_name": data.get("Icon", "").strip(),
        "category": _classify_category(cats_raw),
        "is_system": is_system,
        "port": get_deterministic_port(app_id),
        "desktop_file": filepath,
    }


def get_installed_apps(force=False):
    now = time.monotonic()
    if not force and (now - _APP_CACHE["ts"]) < 3.0 and _APP_CACHE["apps"]:
        return _APP_CACHE["apps"]

    search_globs = [
        "/usr/share/applications/*.desktop",
        "/usr/local/share/applications/*.desktop",
        "/var/lib/flatpak/exports/share/applications/*.desktop",
        "/home/chronos/.local/share/applications/*.desktop",
    ]
    by_id = {}
    for pattern in search_globs:
        for path in glob.glob(pattern):
            entry = parse_desktop_file(path)
            if entry:
                by_id[entry["id"]] = entry

    apps = sorted(by_id.values(), key=lambda x: x["name"].lower())
    _APP_CACHE["ts"] = now
    _APP_CACHE["apps"] = apps
    _APP_CACHE["by_id"] = by_id
    return apps


def get_app_by_id(app_id):
    get_installed_apps()
    return _APP_CACHE["by_id"].get(app_id)


def find_icon_path(icon_name):
    if not icon_name:
        return None
    if icon_name.startswith("/"):
        return icon_name if os.path.isfile(icon_name) else None

    search_dirs = [
        "/usr/share/icons/hicolor/256x256/apps",
        "/usr/share/icons/hicolor/128x128/apps",
        "/usr/share/icons/hicolor/96x96/apps",
        "/usr/share/icons/hicolor/64x64/apps",
        "/usr/share/icons/hicolor/48x48/apps",
        "/usr/share/icons/hicolor/scalable/apps",
        "/usr/share/icons/Papirus/64x64/apps",
        "/usr/share/icons/Papirus/48x48/apps",
        "/usr/share/icons/Adwaita/48x48/apps",
        "/usr/share/icons/Adwaita/scalable/apps",
        "/usr/share/pixmaps",
        "/var/lib/flatpak/exports/share/icons/hicolor/128x128/apps",
        "/var/lib/flatpak/exports/share/icons/hicolor/scalable/apps",
        "/home/chronos/.local/share/icons/hicolor/128x128/apps",
    ]
    for d in search_dirs:
        if not os.path.isdir(d):
            continue
        for ext in (".png", ".svg", ""):
            p = os.path.join(d, icon_name + ext)
            if os.path.isfile(p):
                return p
    return None


def get_app_icon_bytes(app, force_png=False):
    path = find_icon_path(app["icon_name"]) if app else None
    if path:
        try:
            with open(path, "rb") as f:
                raw = f.read()
            if path.endswith(".png") or raw.startswith(b"\x89PNG"):
                return raw, "image/png"
            if path.endswith(".svg") or b"<svg" in raw[:300].lower():
                if force_png:
                    png = _rasterize_svg_via_tool(raw, 192)
                    if png:
                        return png, "image/png"
                else:
                    return raw, "image/svg+xml"
        except Exception:
            pass
    name = app["name"] if app else "App"
    return render_fallback_app_png(name, 192), "image/png"


def resolve_debian_package(app):
    candidates = []
    if app.get("desktop_file"):
        candidates.append(app["desktop_file"])
    binary = app.get("binary", "")
    resolved = shutil.which(binary) if binary and not binary.startswith("/") else binary
    if resolved and os.path.exists(resolved):
        candidates.append(resolved)

    for target in candidates:
        try:
            res = subprocess.run(["dpkg", "-S", target], capture_output=True, text=True, timeout=5)
            if res.returncode == 0 and ":" in res.stdout:
                return res.stdout.split(":", 1)[0].split(",")[0].strip()
        except Exception:
            pass
    return os.path.basename(binary) or app["id"]


def launch_application(app):
    now = time.monotonic()
    with _LAUNCH_LOCK:
        last_ts = _LAUNCH_COOLDOWN.get(app["id"], 0.0)
        if now - last_ts < LAUNCH_DEBOUNCE_SEC:
            return True
        _LAUNCH_COOLDOWN[app["id"]] = now

    tokens = list(app["exec_tokens"])
    env = os.environ.copy()

    if tokens and os.path.basename(tokens[0]) == "env":
        idx = 1
        while idx < len(tokens) and "=" in tokens[idx] and not tokens[idx].startswith("-"):
            k, v = tokens[idx].split("=", 1)
            env[k] = v
            idx += 1
        if idx < len(tokens):
            tokens = tokens[idx:]

    if app.get("terminal"):
        term = shutil.which("xfce4-terminal") or shutil.which("x-terminal-emulator") or shutil.which("xterm")
        if term:
            tokens = [term, "-e", shlex.join(tokens)]

    if tokens and not tokens[0].startswith("/"):
        found = shutil.which(tokens[0], path=env.get("PATH"))
        if found:
            tokens[0] = found

    cwd = app.get("path") if app.get("path") and os.path.isdir(app["path"]) else "/home/chronos"
    cmd = ["/usr/local/bin/super", *tokens]
    try:
        logf = open("/tmp/super-bridge.log", "a")
        logf.write(f"[{time.strftime('%H:%M:%S')}] Launch {app['name']}: {shlex.join(cmd)}\n")
        logf.flush()
        subprocess.Popen(cmd, env=env, cwd=cwd, stdin=subprocess.DEVNULL, stdout=logf, stderr=subprocess.STDOUT, start_new_session=True)
        return True
    except Exception as e:
        print(f"Launch error for {app['name']}: {e}", flush=True)
        return False


def load_shortcuts():
    try:
        with open(SHORTCUTS_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
            if isinstance(data, list):
                return data
    except Exception:
        pass
    return []


def save_shortcuts(items):
    with open(SHORTCUTS_FILE, "w", encoding="utf-8") as f:
        json.dump(items, f, indent=2)


# ==============================================================================
# HTML TEMPLATES (CLASSIC PRE-ANDROID 7 GOOGLE PLAY STORE FRONT)
# ==============================================================================
SW_JS = """
self.addEventListener('install', (e) => self.skipWaiting());
self.addEventListener('activate', (e) => e.waitUntil(self.clients.claim()));
self.addEventListener('fetch', (e) => {
  e.respondWith(fetch(e.request).catch(() => new Response('Offline', {status: 503})));
});
"""

STORE_HTML = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>ChromiumOS Super Store</title>
<link rel="icon" type="image/png" href="/store-icon.png">
<link rel="manifest" href="/manifest.json">
<meta name="theme-color" content="#689F38">
<style>
  :root {
    --play-green: #689F38;
    --play-green-dark: #558B2F;
    --play-teal: #00897B;
    --play-blue: #1976D2;
    --play-red: #D32F2F;
    --canvas: #EEEEEE;
    --card: #FFFFFF;
    --text: #212121;
    --muted: #757575;
    --divider: #E0E0E0;
  }
  * { box-sizing: border-box; }
  body {
    margin: 0;
    background: var(--canvas);
    color: var(--text);
    font-family: Roboto, "Segoe UI", Helvetica, Arial, sans-serif;
    display: flex;
    flex-direction: column;
    height: 100vh;
    overflow: hidden;
  }

  /* Classic Play Green Header */
  .topbar {
    background: var(--play-green);
    color: #fff;
    height: 60px;
    padding: 0 20px;
    display: flex;
    align-items: center;
    gap: 18px;
    box-shadow: 0 2px 4px rgba(0,0,0,0.22);
    z-index: 20;
    flex-shrink: 0;
  }
  .brand {
    display: flex;
    align-items: center;
    gap: 10px;
    width: 224px;
    flex-shrink: 0;
    cursor: pointer;
  }
  .brand img { width: 34px; height: 34px; }
  .brand-title { font-size: 17px; font-weight: 500; line-height: 1.1; }
  .brand-sub { font-size: 11px; opacity: 0.9; }

  .search-wrap {
    flex: 1;
    max-width: 620px;
    display: flex;
    background: #fff;
    border-radius: 2px;
    box-shadow: 0 1px 2px rgba(0,0,0,0.2);
    overflow: hidden;
  }
  .search-wrap input {
    flex: 1;
    border: none;
    outline: none;
    padding: 10px 14px;
    font-size: 14px;
    color: var(--text);
  }
  .search-btn {
    background: #4285F4;
    color: #fff;
    border: none;
    padding: 0 18px;
    font-size: 13px;
    font-weight: 600;
    cursor: pointer;
    letter-spacing: 0.3px;
  }
  .search-btn:hover { background: #3367D6; }

  .top-actions { margin-left: auto; display: flex; gap: 8px; }
  .top-btn {
    background: rgba(255,255,255,0.16);
    color: #fff;
    border: 1px solid rgba(255,255,255,0.28);
    border-radius: 2px;
    padding: 7px 12px;
    font-size: 12px;
    font-weight: 500;
    text-transform: uppercase;
    cursor: pointer;
  }
  .top-btn:hover { background: rgba(255,255,255,0.26); }

  /* Left Navigation Rail */
  .shell { display: flex; flex: 1; overflow: hidden; }
  .rail {
    width: 224px;
    background: #FAFAFA;
    border-right: 1px solid var(--divider);
    display: flex;
    flex-direction: column;
    padding: 10px 0;
    flex-shrink: 0;
    overflow-y: auto;
  }
  .rail-item {
    display: flex;
    align-items: center;
    gap: 12px;
    padding: 13px 20px;
    font-size: 14px;
    font-weight: 500;
    color: #424242;
    cursor: pointer;
    border-left: 4px solid transparent;
    transition: background 0.12s;
  }
  .rail-item:hover { background: #EEEEEE; }
  .rail-item.active {
    background: #FFFFFF;
    color: var(--play-green-dark);
    border-left-color: var(--play-green);
    font-weight: 600;
  }
  .rail-item.active.blue { color: var(--play-blue); border-left-color: var(--play-blue); }
  .rail-item.active.teal { color: var(--play-teal); border-left-color: var(--play-teal); }
  .rail-sep { height: 1px; background: var(--divider); margin: 10px 16px; }
  .rail-badge {
    margin-left: auto;
    background: var(--play-green);
    color: #fff;
    border-radius: 10px;
    padding: 1px 7px;
    font-size: 11px;
    font-weight: 600;
  }
  .rail-footer {
    margin-top: auto;
    padding: 14px 20px;
    font-size: 11px;
    color: var(--muted);
    border-top: 1px solid var(--divider);
  }

  /* Sub-Header Category Strip */
  .main-col { flex: 1; display: flex; flex-direction: column; overflow: hidden; }
  .subbar {
    background: #FFFFFF;
    border-bottom: 1px solid var(--divider);
    padding: 0 28px;
    display: flex;
    align-items: center;
    gap: 4px;
    min-height: 44px;
    flex-shrink: 0;
    overflow-x: auto;
  }
  .cat-tab {
    padding: 12px 14px;
    font-size: 13px;
    font-weight: 500;
    text-transform: uppercase;
    color: var(--muted);
    cursor: pointer;
    border-bottom: 3px solid transparent;
    white-space: nowrap;
  }
  .cat-tab:hover { color: var(--text); }
  .cat-tab.active { color: var(--play-green-dark); border-bottom-color: var(--play-green); }

  .content { flex: 1; overflow-y: auto; padding: 20px 28px 90px 28px; }

  /* Classic Store Front Hero Banner */
  .hero {
    display: flex;
    align-items: stretch;
    background: #fff;
    border-radius: 2px;
    box-shadow: 0 1px 3px rgba(0,0,0,0.2);
    overflow: hidden;
    margin-bottom: 14px;
    min-height: 170px;
  }
  .hero-art {
    width: 300px;
    flex-shrink: 0;
    display: flex;
    align-items: center;
    justify-content: center;
    color: #fff;
    font-size: 46px;
    font-weight: 700;
    letter-spacing: 1px;
    position: relative;
  }
  .hero-art::after {
    content: "";
    position: absolute;
    inset: 0;
    background: linear-gradient(135deg, rgba(255,255,255,0.14), rgba(0,0,0,0.18));
  }
  .hero-art span { position: relative; z-index: 1; text-shadow: 0 2px 6px rgba(0,0,0,0.3); }
  .hero-body {
    flex: 1;
    padding: 24px 28px;
    display: flex;
    flex-direction: column;
    justify-content: center;
  }
  .hero-kicker { font-size: 11px; font-weight: 700; text-transform: uppercase; color: var(--play-green); letter-spacing: 0.6px; margin-bottom: 6px; }
  .hero-title { font-size: 26px; font-weight: 400; margin: 0 0 8px 0; color: #212121; }
  .hero-desc { font-size: 14px; color: #616161; margin: 0 0 16px 0; max-width: 560px; line-height: 1.45; }
  .hero-dots { display: flex; gap: 8px; margin-bottom: 22px; align-items: center; }
  .hero-dot {
    background: #fff;
    border: 1px solid #BDBDBD;
    border-radius: 2px;
    padding: 4px 10px;
    font-size: 11px;
    font-weight: 500;
    color: #616161;
    cursor: pointer;
    text-transform: uppercase;
  }
  .hero-dot.active { background: var(--play-green); color: #fff; border-color: var(--play-green); }

  /* Classic Section Shelf Headers */
  .shelf { margin-bottom: 26px; }
  .section-head {
    display: flex;
    align-items: center;
    justify-content: space-between;
    margin: 0 0 12px 0;
    gap: 12px;
  }
  .section-title { font-size: 20px; font-weight: 400; color: #333; margin: 0; }
  .section-sub { font-size: 12px; color: var(--muted); margin-top: 2px; }
  .more-btn {
    background: var(--play-green);
    color: #fff;
    border: none;
    border-radius: 2px;
    padding: 6px 14px;
    font-size: 11px;
    font-weight: 700;
    text-transform: uppercase;
    letter-spacing: 0.4px;
    cursor: pointer;
    box-shadow: 0 1px 2px rgba(0,0,0,0.16);
  }
  .more-btn:hover { background: var(--play-green-dark); }

  /* Store Front & Installed Cards */
  .grid {
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(178px, 1fr));
    gap: 12px;
  }
  .grid.store-row {
    grid-template-columns: repeat(auto-fill, minmax(168px, 1fr));
  }
  .grid.wide {
    grid-template-columns: repeat(auto-fill, minmax(260px, 1fr));
  }
  .card {
    background: var(--card);
    border-radius: 2px;
    box-shadow: 0 1px 2px rgba(0,0,0,0.16);
    padding: 13px;
    display: flex;
    flex-direction: column;
    transition: box-shadow 0.15s;
    position: relative;
  }
  .card:hover { box-shadow: 0 3px 8px rgba(0,0,0,0.22); }
  .card-click { cursor: pointer; display: flex; flex-direction: column; flex: 1; }
  .card-icon-wrap {
    display: flex;
    justify-content: center;
    align-items: center;
    height: 76px;
    margin-bottom: 10px;
  }
  .card-icon { width: 64px; height: 64px; object-fit: contain; }
  .badge-tile {
    width: 66px;
    height: 66px;
    border-radius: 10px;
    display: flex;
    align-items: center;
    justify-content: center;
    color: #fff;
    font-size: 24px;
    font-weight: 700;
    letter-spacing: 0.5px;
    box-shadow: inset 0 -3px 0 rgba(0,0,0,0.16);
  }
  .card-title {
    font-size: 14px;
    font-weight: 500;
    color: var(--text);
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }
  .card-meta {
    font-size: 12px;
    color: var(--muted);
    margin: 2px 0 8px 0;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }
  .card-desc {
    font-size: 12px;
    color: #616161;
    line-height: 1.4;
    margin-bottom: 10px;
    flex: 1;
  }
  .card-actions { display: flex; gap: 6px; margin-top: auto; }

  .btn {
    border: none;
    border-radius: 2px;
    padding: 7px 12px;
    font-size: 12px;
    font-weight: 600;
    text-transform: uppercase;
    letter-spacing: 0.3px;
    cursor: pointer;
    transition: background 0.12s;
  }
  .btn-play { background: var(--play-green); color: #fff; flex: 1; }
  .btn-play:hover { background: var(--play-green-dark); }
  .btn-blue { background: var(--play-blue); color: #fff; }
  .btn-blue:hover { background: #1565C0; }
  .btn-flat { background: #F5F5F5; color: #424242; border: 1px solid #DCDCDC; }
  .btn-flat:hover { background: #EAEAEA; }
  .btn-danger { background: #fff; color: var(--play-red); border: 1px solid #EF9A9A; }
  .btn-danger:hover { background: #FFEBEE; }

  .star-btn {
    position: absolute;
    top: 7px;
    right: 7px;
    background: none;
    border: none;
    font-size: 17px;
    color: #BDBDBD;
    cursor: pointer;
    padding: 2px 4px;
  }
  .star-btn.pinned { color: #F9A825; }
  .star-btn:hover { color: #F57F17; }

  .sys-toggle {
    display: flex;
    align-items: center;
    gap: 6px;
    font-size: 12px;
    color: #616161;
    cursor: pointer;
    user-select: none;
  }

  .panel {
    background: #fff;
    border-radius: 2px;
    box-shadow: 0 1px 2px rgba(0,0,0,0.16);
    padding: 22px;
    margin-bottom: 18px;
  }
  .pkg-row {
    display: flex;
    align-items: center;
    justify-content: space-between;
    padding: 9px 0;
    border-bottom: 1px solid #F0F0F0;
    font-size: 13px;
  }
  .pkg-row:last-child { border-bottom: none; }

  /* Details Modal */
  .modal-bg {
    position: fixed;
    inset: 0;
    background: rgba(0,0,0,0.45);
    display: none;
    align-items: center;
    justify-content: center;
    z-index: 50;
  }
  .modal-bg.open { display: flex; }
  .modal {
    background: #fff;
    width: 520px;
    max-width: 92vw;
    border-radius: 2px;
    box-shadow: 0 8px 24px rgba(0,0,0,0.3);
    overflow: hidden;
  }
  .modal-head {
    display: flex;
    gap: 18px;
    padding: 22px;
    border-bottom: 1px solid var(--divider);
    align-items: center;
  }
  .modal-head img { width: 72px; height: 72px; object-fit: contain; }
  .modal-body { padding: 18px 22px; font-size: 13px; color: #424242; line-height: 1.5; }
  .modal-cmd {
    background: #F5F5F5;
    border: 1px solid #E0E0E0;
    padding: 8px 10px;
    font-family: monospace;
    font-size: 12px;
    border-radius: 2px;
    word-break: break-all;
    margin-top: 10px;
  }
  .modal-foot {
    padding: 14px 22px;
    background: #FAFAFA;
    border-top: 1px solid var(--divider);
    display: flex;
    gap: 8px;
    flex-wrap: wrap;
    justify-content: flex-end;
  }

  /* Live APT Progress Box */
  #task-box {
    position: fixed;
    bottom: 18px;
    right: 22px;
    width: 390px;
    max-width: 92vw;
    background: #fff;
    border-radius: 2px;
    box-shadow: 0 4px 16px rgba(0,0,0,0.28);
    border-top: 3px solid var(--play-green);
    padding: 14px 16px;
    display: none;
    z-index: 60;
  }
  #task-box.error { border-top-color: var(--play-red); }
  .prog-track { width: 100%; height: 5px; background: #E0E0E0; margin: 10px 0 8px 0; overflow: hidden; }
  .prog-fill { height: 100%; width: 0%; background: var(--play-green); transition: width 0.25s; }
  #task-box.error .prog-fill { background: var(--play-red); }
  .log-box {
    margin-top: 8px;
    background: #212121;
    color: #E0E0E0;
    font-family: monospace;
    font-size: 11px;
    padding: 8px;
    max-height: 140px;
    overflow-y: auto;
    border-radius: 2px;
    display: none;
    white-space: pre-wrap;
  }
  .empty { text-align: center; color: var(--muted); padding: 48px 16px; font-size: 14px; }
</style>
</head>
<body>

<div class="topbar">
  <div class="brand" onclick="switchView('discover')">
    <img src="/store-icon.png" alt="Store">
    <div>
      <div class="brand-title">ChromiumOS Super</div>
      <div class="brand-sub">Store Front &amp; Launcher</div>
    </div>
  </div>
  <div class="search-wrap">
    <input id="search-input" type="text" placeholder="Search apps, games, or Debian packages..." onkeydown="onSearchKey(event)" oninput="onSearchInput()">
    <button class="search-btn" onclick="triggerSearch()">SEARCH</button>
  </div>
  <div class="top-actions">
    <button id="install-store-btn" class="top-btn" style="display:none;" onclick="installStorePWA()">Pin Store</button>
    <button class="top-btn" onclick="pinShortcutsDrawer()">Pin Shortcuts</button>
  </div>
</div>

<div class="shell">
  <div class="rail">
    <div class="rail-item active" id="nav-discover" onclick="switchView('discover')">
      <span>Discover</span>
    </div>
    <div class="rail-item" id="nav-games" onclick="switchView('games')">
      <span>Games</span>
    </div>
    <div class="rail-item" id="nav-apps" onclick="switchView('apps')">
      <span>Installed Apps</span><span class="rail-badge" id="badge-apps">0</span>
    </div>
    <div class="rail-sep"></div>
    <div class="rail-item" id="nav-shortcuts" onclick="switchView('shortcuts')">
      <span>Desktop Shortcuts</span>
    </div>
    <div class="rail-item" id="nav-updates" onclick="switchView('updates')">
      <span>My Apps &amp; Updates</span><span class="rail-badge" id="badge-updates" style="display:none;background:#00897B;">0</span>
    </div>
    <div class="rail-footer">
      <b>ChromiumOS Super</b><br>
      Host: <span id="host-ver">...</span>
    </div>
  </div>

  <div class="main-col">
    <div class="subbar" id="subbar"></div>
    <div class="content" id="content">
      <div class="empty">Loading ChromiumOS Super Store...</div>
    </div>
  </div>
</div>

<div class="modal-bg" id="modal-bg" onclick="if(event.target===this) closeModal()">
  <div class="modal">
    <div class="modal-head">
      <div id="m-icon-wrap"></div>
      <div style="min-width:0;flex:1;">
        <div id="m-name" style="font-size:20px;font-weight:500;"></div>
        <div id="m-cat" style="font-size:12px;color:#689F38;font-weight:600;margin-top:3px;"></div>
        <div id="m-pkg" style="font-size:12px;color:#757575;margin-top:2px;"></div>
      </div>
    </div>
    <div class="modal-body">
      <div id="m-desc"></div>
      <div class="modal-cmd" id="m-cmd" style="display:none;"></div>
    </div>
    <div class="modal-foot" id="m-foot"></div>
  </div>
</div>

<div id="task-box">
  <div style="display:flex;justify-content:space-between;align-items:center;">
    <b id="t-title" style="font-size:13px;">Working...</b>
    <span id="t-pct" style="font-size:12px;color:#689F38;font-weight:600;">0%</span>
  </div>
  <div class="prog-track"><div class="prog-fill" id="t-fill"></div></div>
  <div style="display:flex;justify-content:space-between;align-items:center;font-size:11px;color:#757575;">
    <span id="t-queue"></span>
    <div>
      <button class="btn btn-flat" style="padding:3px 7px;font-size:10px;" onclick="toggleLogs()">Details</button>
      <button id="t-close" class="btn btn-flat" style="padding:3px 7px;font-size:10px;display:none;" onclick="hideTaskBox()">Dismiss</button>
    </div>
  </div>
  <div class="log-box" id="t-logs"></div>
</div>

<script>
const HERO_SLIDES = [
  {
    kicker: "Featured Spotlight",
    title: "PC Gaming with Steam & Proton",
    desc: "Run Steam titles and indie classics directly inside ChromiumOS Super with automatic audio sharing, lower UI overhead, and Shelf pinning.",
    pkg: "steam-installer",
    color: "#1B2838",
    label: "STEAM"
  },
  {
    kicker: "Editor's Pick • Media",
    title: "VLC Media Player",
    desc: "Smooth local video, audio, and network streaming wired right through the non-blocking ChromeOS CRAS audio bridge.",
    pkg: "vlc",
    color: "#EF6C00",
    label: "VLC"
  },
  {
    kicker: "Creative & Productivity",
    title: "GIMP & LibreOffice Suite",
    desc: "Desktop-class photo editing, vector design, and office documents integrated natively alongside ChromeOS MyFiles.",
    pkg: "gimp",
    color: "#00897B",
    label: "STUDIO"
  }
];

let allApps = [];
let featured = [];
let shortcuts = [];
let upgradable = [];
let hostVersion = "unknown";
let currentView = "discover";
let currentCat = "Home";
let heroIdx = 0;
let showSystem = false;
let searchResults = null;
let deferredStorePrompt = null;
let lastProgressDone = true;

if ('serviceWorker' in navigator) {
  navigator.serviceWorker.register('/sw.js').catch(() => {});
}
if ('launchQueue' in window) {
  window.launchQueue.setConsumer(() => {
    try { window.focus(); } catch (e) {}
  });
}

window.addEventListener('beforeinstallprompt', (e) => {
  e.preventDefault();
  deferredStorePrompt = e;
  document.getElementById('install-store-btn').style.display = 'inline-block';
});

async function installStorePWA() {
  if (!deferredStorePrompt) return;
  deferredStorePrompt.prompt();
  await deferredStorePrompt.userChoice;
  deferredStorePrompt = null;
  document.getElementById('install-store-btn').style.display = 'none';
}

function esc(s) {
  return String(s || '').replace(/[&<>"']/g, m => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[m]));
}

function visibleInstalledApps() {
  return showSystem ? allApps : allApps.filter(a => !a.is_system);
}

async function init() {
  await Promise.all([refreshApps(), refreshShortcuts(), refreshFeatured(), refreshUpgradable()]);
  render();
}

async function refreshApps() {
  const res = await fetch('/api/apps');
  allApps = await res.json();
  document.getElementById('badge-apps').innerText = allApps.filter(a => !a.is_system).length;
}

async function refreshShortcuts() {
  const res = await fetch('/api/shortcuts');
  shortcuts = await res.json();
}

async function refreshFeatured() {
  const res = await fetch('/api/featured');
  featured = await res.json();
}

async function refreshUpgradable() {
  try {
    const res = await fetch('/api/upgradable');
    const data = await res.json();
    upgradable = data.packages || [];
    hostVersion = data.host_version || 'unknown';
    document.getElementById('host-ver').innerText = hostVersion;
    const b = document.getElementById('badge-updates');
    if (upgradable.length > 0) {
      b.style.display = 'inline-block';
      b.innerText = upgradable.length;
    } else {
      b.style.display = 'none';
    }
  } catch (e) {}
}

function switchView(view, cat) {
  currentView = view;
  currentCat = cat || (view === 'discover' ? 'Home' : 'All');
  if (view !== 'discover') searchResults = null;
  document.querySelectorAll('.rail-item').forEach(el => el.classList.remove('active', 'blue', 'teal'));
  const nav = document.getElementById('nav-' + view);
  if (nav) {
    nav.classList.add('active');
    if (view === 'shortcuts') nav.classList.add('blue');
    if (view === 'updates') nav.classList.add('teal');
  }
  render();
}

function onSearchInput() {
  const q = document.getElementById('search-input').value.trim();
  if (!q) searchResults = null;
  if (currentView !== 'updates') render();
}

function onSearchKey(e) {
  if (e.key === 'Enter') triggerSearch();
}

async function triggerSearch() {
  const q = document.getElementById('search-input').value.trim();
  if (!q) { searchResults = null; render(); return; }
  if (currentView === 'apps' || currentView === 'shortcuts') {
    render();
    return;
  }
  currentView = 'discover';
  document.querySelectorAll('.rail-item').forEach(el => el.classList.remove('active', 'blue', 'teal'));
  document.getElementById('nav-discover').classList.add('active');
  const content = document.getElementById('content');
  content.innerHTML = '<div class="empty">Searching Debian repositories for "' + esc(q) + '"...</div>';
  const res = await fetch('/api/search?q=' + encodeURIComponent(q));
  searchResults = await res.json();
  render();
}

function renderSubbar(tabs) {
  const sb = document.getElementById('subbar');
  if (!tabs || !tabs.length) {
    sb.style.display = 'none';
    return;
  }
  sb.style.display = 'flex';
  sb.innerHTML = tabs.map(t =>
    `<div class="cat-tab ${currentCat===t?'active':''}" onclick="currentCat='${esc(t)}';searchResults=null;render()">${esc(t)}</div>`
  ).join('');
}

function render() {
  const q = document.getElementById('search-input').value.trim().toLowerCase();
  const content = document.getElementById('content');

  if (currentView === 'discover') {
    renderSubbar(['Home', 'Tools', 'Media', 'Graphics', 'Office', 'Internet', 'Games']);
    if (searchResults !== null) {
      content.innerHTML = `
        <div class="section-head">
          <div>
            <h2 class="section-title">Search Results</h2>
            <div class="section-sub">${searchResults.length} Debian packages found</div>
          </div>
          <button class="btn btn-flat" onclick="searchResults=null;document.getElementById('search-input').value='';render()">Back to Store Front</button>
        </div>
        ${searchResults.length ? `<div class="grid wide">${searchResults.map(storeCard).join('')}</div>` : '<div class="empty">No packages matched your search.</div>'}
      `;
      return;
    }

    if (currentCat === 'Home' && !q) {
      const slide = HERO_SLIDES[heroIdx];
      const slidePkg = featured.find(f => f.name === slide.pkg);
      const slideInstalledId = slidePkg ? slidePkg.installed_id : null;
      const recommended = featured.slice(0, 6);
      const mediaCreative = featured.filter(f => f.cat === 'Media' || f.cat === 'Graphics');
      const toolsOffice = featured.filter(f => f.cat === 'Tools' || f.cat === 'Office' || f.cat === 'Internet');
      const gamesRow = featured.filter(f => f.cat === 'Games');
      const quickInstalled = visibleInstalledApps().slice(0, 6);

      content.innerHTML = `
        <div class="hero">
          <div class="hero-art" style="background:${slide.color};"><span>${esc(slide.label)}</span></div>
          <div class="hero-body">
            <div class="hero-kicker">${esc(slide.kicker)}</div>
            <h1 class="hero-title">${esc(slide.title)}</h1>
            <p class="hero-desc">${esc(slide.desc)}</p>
            <div>
              ${slideInstalledId
                ? `<button class="btn btn-play" style="padding:10px 22px;" onclick="launchApp('${esc(slideInstalledId)}')">Open Now</button>`
                : `<button class="btn btn-play" style="padding:10px 22px;" onclick="installPkg('${esc(slide.pkg)}')">Install</button>`
              }
            </div>
          </div>
        </div>
        <div class="hero-dots">
          ${HERO_SLIDES.map((s, i) => `<button class="hero-dot ${i===heroIdx?'active':''}" onclick="heroIdx=${i};render()">${esc(s.label)}</button>`).join('')}
        </div>

        <div class="shelf">
          <div class="section-head">
            <div><h2 class="section-title">Recommended for You</h2></div>
            <button class="more-btn" onclick="switchView('discover','Tools')">More</button>
          </div>
          <div class="grid store-row">${recommended.map(storeCard).join('')}</div>
        </div>

        <div class="shelf">
          <div class="section-head">
            <div><h2 class="section-title">Media &amp; Creative</h2></div>
            <button class="more-btn" onclick="switchView('discover','Media')">More</button>
          </div>
          <div class="grid store-row">${mediaCreative.map(storeCard).join('')}</div>
        </div>

        <div class="shelf">
          <div class="section-head">
            <div><h2 class="section-title">Essential Tools &amp; Office</h2></div>
            <button class="more-btn" onclick="switchView('discover','Office')">More</button>
          </div>
          <div class="grid store-row">${toolsOffice.map(storeCard).join('')}</div>
        </div>

        <div class="shelf">
          <div class="section-head">
            <div><h2 class="section-title">Games &amp; Emulators</h2></div>
            <button class="more-btn" onclick="switchView('games')">More</button>
          </div>
          <div class="grid store-row">${gamesRow.map(storeCard).join('')}</div>
        </div>

        ${quickInstalled.length ? `
        <div class="shelf">
          <div class="section-head">
            <div><h2 class="section-title">Installed on This Device</h2></div>
            <button class="more-btn" onclick="switchView('apps')">See All</button>
          </div>
          <div class="grid store-row">${quickInstalled.map(appCard).join('')}</div>
        </div>` : ''}
      `;
    } else {
      let list = featured.filter(f => (currentCat === 'Home' || f.cat === currentCat));
      if (q) list = list.filter(f => (f.title || f.name).toLowerCase().includes(q) || f.desc.toLowerCase().includes(q));
      content.innerHTML = `
        <div class="section-head">
          <div>
            <h2 class="section-title">${esc(currentCat === 'Home' ? 'Matching Apps' : currentCat)}</h2>
            <div class="section-sub">${q ? 'Press Enter or click Search to query all Debian APT repositories' : list.length + ' curated picks'}</div>
          </div>
          ${q ? `<button class="btn btn-blue" onclick="triggerSearch()">Search All APT Packages</button>` : ''}
        </div>
        ${list.length ? `<div class="grid wide">${list.map(storeCard).join('')}</div>` : '<div class="empty">No featured picks matched. Press Enter to search Debian APT repositories.</div>'}
      `;
    }
  } else if (currentView === 'games') {
    renderSubbar([]);
    let instGames = allApps.filter(a => !a.is_system && (a.category === 'Games' || a.name.toLowerCase().includes('steam')));
    if (q) instGames = instGames.filter(a => a.name.toLowerCase().includes(q));
    const gamePicks = featured.filter(f => f.cat === 'Games');
    content.innerHTML = `
      <div class="shelf">
        <div class="section-head"><h2 class="section-title">My Games &amp; Launchers</h2></div>
        ${instGames.length ? `<div class="grid">${instGames.map(appCard).join('')}</div>` : '<div class="panel" style="color:#757575;">No games installed yet. Pick one from the catalog below.</div>'}
      </div>
      <div class="shelf">
        <div class="section-head"><h2 class="section-title">Discover Games</h2></div>
        <div class="grid wide">${gamePicks.map(storeCard).join('')}</div>
      </div>
    `;
  } else if (currentView === 'apps') {
    const base = visibleInstalledApps();
    const cats = ['All', ...Array.from(new Set(base.map(a => a.category))).sort()];
    if (!cats.includes(currentCat)) currentCat = 'All';
    renderSubbar(cats);
    let list = base.filter(a => (currentCat === 'All' || a.category === currentCat));
    if (q) list = list.filter(a => a.name.toLowerCase().includes(q) || a.binary.toLowerCase().includes(q));
    content.innerHTML = `
      <div class="section-head">
        <div>
          <h2 class="section-title">Installed Apps</h2>
          <div class="section-sub">${list.length} applications shown</div>
        </div>
        <div style="display:flex;align-items:center;gap:14px;">
          <label class="sys-toggle">
            <input type="checkbox" ${showSystem?'checked':''} onchange="showSystem=this.checked;render()">
            Show system utilities
          </label>
          <button class="btn btn-flat" onclick="refreshApps().then(render)">Refresh</button>
        </div>
      </div>
      ${list.length ? `<div class="grid">${list.map(appCard).join('')}</div>` : '<div class="empty">No matching installed apps. Try Discover to install software.</div>'}
    `;
  } else if (currentView === 'shortcuts') {
    renderSubbar([]);
    let list = shortcuts.map(id => allApps.find(a => a.id === id)).filter(Boolean);
    if (q) list = list.filter(a => a.name.toLowerCase().includes(q));
    content.innerHTML = `
      <div class="section-head">
        <div>
          <h2 class="section-title">Desktop Shortcuts</h2>
          <div class="section-sub">Star any app to add it here, or click "Pin Shortcuts" above to dock this quick-launch drawer on ChromeOS</div>
        </div>
        <button class="btn btn-blue" onclick="pinShortcutsDrawer()">Pin Drawer to Shelf</button>
      </div>
      ${list.length ? `<div class="grid">${list.map(appCard).join('')}</div>` : '<div class="empty">No shortcuts pinned yet. Click the ★ icon on any app in Installed Apps to add it here.</div>'}
    `;
  } else if (currentView === 'updates') {
    renderSubbar([]);
    content.innerHTML = `
      <div class="panel">
        <div style="display:flex;justify-content:space-between;align-items:center;gap:16px;flex-wrap:wrap;">
          <div>
            <h2 style="margin:0 0 4px 0;font-weight:500;">Debian App &amp; System Updates</h2>
            <div style="font-size:13px;color:#757575;">${upgradable.length} package update(s) currently available</div>
          </div>
          <div style="display:flex;gap:8px;">
            <button class="btn btn-flat" onclick="refreshUpgradable().then(render)">Check Again</button>
            <button class="btn btn-play" onclick="runUpdateAll()">Update All</button>
          </div>
        </div>
        ${upgradable.length ? `<div style="margin-top:16px;">${upgradable.map(u => `<div class="pkg-row"><b>${esc(u.name)}</b><span style="color:#757575;font-family:monospace;">${esc(u.version)}</span></div>`).join('')}</div>` : '<div style="margin-top:16px;color:#689F38;font-size:13px;">All installed Debian packages are up to date.</div>'}
      </div>
      <div class="panel">
        <h3 style="margin:0 0 6px 0;font-weight:500;">ChromiumOS Super Host OTA</h3>
        <div style="font-size:13px;color:#616161;line-height:1.5;">
          Installed host layer version: <b>${esc(hostVersion)}</b><br>
          To pull host and wrapper updates from GitHub without touching Debian apps or files, run <code>update-superos</code> in Crosh.
        </div>
      </div>
    `;
  }
}

function appCard(app) {
  const isPinned = shortcuts.includes(app.id);
  return `
    <div class="card">
      <button class="star-btn ${isPinned?'pinned':''}" title="${isPinned?'Remove from Desktop Shortcuts':'Add to Desktop Shortcuts'}" onclick="toggleShortcut('${esc(app.id)}')">${isPinned?'★':'☆'}</button>
      <div class="card-click" onclick="openAppModal('${esc(app.id)}')">
        <div class="card-icon-wrap">
          <img class="card-icon" src="/api/icon/${encodeURIComponent(app.id)}" alt="">
        </div>
        <div class="card-title" title="${esc(app.name)}">${esc(app.name)}</div>
        <div class="card-meta">${esc(app.category)}</div>
      </div>
      <div class="card-actions">
        <button class="btn btn-play" onclick="launchApp('${esc(app.id)}')">Open</button>
        <button class="btn btn-flat" onclick="pinApp(${app.port}, '${esc(app.id)}')">Pin</button>
      </div>
    </div>
  `;
}

function storeCard(pkg) {
  const title = pkg.title || pkg.name;
  const col = pkg.color || '#689F38';
  const badge = pkg.badge || title.slice(0, 2).toUpperCase();
  const iconHtml = pkg.installed_id
    ? `<img class="card-icon" src="/api/icon/${encodeURIComponent(pkg.installed_id)}" alt="">`
    : `<div class="badge-tile" style="background:${esc(col)};">${esc(badge)}</div>`;

  return `
    <div class="card">
      <div class="card-click" onclick="openPkgModal('${esc(pkg.name)}')">
        <div class="card-icon-wrap">${iconHtml}</div>
        <div class="card-title" title="${esc(title)}">${esc(title)}</div>
        <div class="card-meta">${esc(pkg.cat || 'Debian Package')}</div>
      </div>
      <div class="card-actions">
        ${pkg.installed_id
          ? `<button class="btn btn-play" onclick="launchApp('${esc(pkg.installed_id)}')">Open</button>`
          : (pkg.installed
              ? `<button class="btn btn-flat" style="flex:1;color:#689F38;" onclick="switchView('apps')">Installed</button>`
              : `<button class="btn btn-play" onclick="installPkg('${esc(pkg.name)}')">Install</button>`
            )
        }
      </div>
    </div>
  `;
}

function openAppModal(appId) {
  const app = allApps.find(a => a.id === appId);
  if (!app) return;
  const isPinned = shortcuts.includes(app.id);
  document.getElementById('m-icon-wrap').innerHTML = `<img src="/api/icon/${encodeURIComponent(app.id)}" alt="">`;
  document.getElementById('m-name').innerText = app.name;
  document.getElementById('m-cat').innerText = app.category;
  document.getElementById('m-pkg').innerText = 'App ID: ' + app.id + ' • Shelf Port: ' + app.port;
  document.getElementById('m-desc').innerText = app.comment || 'Installed Debian application managed by ChromiumOS Super.';
  const cmdEl = document.getElementById('m-cmd');
  cmdEl.style.display = 'block';
  cmdEl.innerText = 'super ' + app.exec_tokens.join(' ');
  document.getElementById('m-foot').innerHTML = `
    <button class="btn btn-danger" onclick="removeApp('${esc(app.id)}', '${esc(app.name)}')">Uninstall</button>
    <button class="btn btn-flat" onclick="toggleShortcut('${esc(app.id)}');openAppModal('${esc(app.id)}')">${isPinned?'Unstar Shortcut':'Add Shortcut'}</button>
    <button class="btn btn-flat" onclick="pinApp(${app.port}, '${esc(app.id)}')">Pin to Shelf</button>
    <button class="btn btn-play" style="flex:0;" onclick="launchApp('${esc(app.id)}');closeModal()">Open</button>
  `;
  document.getElementById('modal-bg').classList.add('open');
}

function openPkgModal(pkgName) {
  const pkg = (searchResults || []).find(p => p.name === pkgName) || featured.find(p => p.name === pkgName);
  if (!pkg) return;
  if (pkg.installed_id) { openAppModal(pkg.installed_id); return; }
  const title = pkg.title || pkg.name;
  const col = pkg.color || '#689F38';
  const badge = pkg.badge || title.slice(0, 2).toUpperCase();
  document.getElementById('m-icon-wrap').innerHTML = `<div class="badge-tile" style="background:${esc(col)};">${esc(badge)}</div>`;
  document.getElementById('m-name').innerText = title;
  document.getElementById('m-cat').innerText = pkg.cat || 'Debian Repository';
  document.getElementById('m-pkg').innerText = 'APT Package: ' + pkg.name;
  document.getElementById('m-desc').innerText = pkg.desc || 'Installable Debian repository package.';
  document.getElementById('m-cmd').style.display = 'none';
  document.getElementById('m-foot').innerHTML = `
    <button class="btn btn-flat" onclick="closeModal()">Close</button>
    ${pkg.installed
      ? `<button class="btn btn-flat" style="color:#689F38;" onclick="closeModal();switchView('apps')">Installed</button>`
      : `<button class="btn btn-play" style="flex:0;" onclick="installPkg('${esc(pkg.name)}');closeModal()">Install</button>`
    }
  `;
  document.getElementById('modal-bg').classList.add('open');
}

function closeModal() {
  document.getElementById('modal-bg').classList.remove('open');
}

async function toggleShortcut(appId) {
  if (shortcuts.includes(appId)) shortcuts = shortcuts.filter(x => x !== appId);
  else shortcuts.push(appId);
  await fetch('/api/shortcuts', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify(shortcuts),
  });
  render();
}

function launchApp(appId) {
  fetch('/api/exec/' + encodeURIComponent(appId));
}

function pinApp(port, appId) {
  window.open('http://127.0.0.1:' + port + '/pin?app=' + encodeURIComponent(appId), 'superos_pin_' + port);
}

function pinShortcutsDrawer() {
  window.open('http://127.0.0.1:18000/pin', 'superos_pin_18000');
}

async function installPkg(pkg) {
  await fetch('/api/install/' + encodeURIComponent(pkg));
  pollProgress();
}

async function removeApp(appId, name) {
  if (!confirm('Uninstall ' + name + '?')) return;
  closeModal();
  await fetch('/api/remove/' + encodeURIComponent(appId));
  pollProgress();
}

async function runUpdateAll() {
  await fetch('/api/update');
  pollProgress();
}

function toggleLogs() {
  const el = document.getElementById('t-logs');
  el.style.display = el.style.display === 'block' ? 'none' : 'block';
}

function hideTaskBox() {
  document.getElementById('task-box').style.display = 'none';
}

async function pollProgress() {
  try {
    const res = await fetch('/api/progress');
    const data = await res.json();
    const box = document.getElementById('task-box');
    const closeBtn = document.getElementById('t-close');

    if (!data.done || (data.queued && data.queued.length > 0)) {
      lastProgressDone = false;
      box.style.display = 'block';
      box.classList.remove('error');
      closeBtn.style.display = 'none';
      document.getElementById('t-title').innerText = data.task || 'Working...';
      document.getElementById('t-pct').innerText = data.pct;
      document.getElementById('t-fill').style.width = data.pct;
      document.getElementById('t-queue').innerText = data.queued.length ? ('Queued: ' + data.queued.join(', ')) : 'Running via APT...';
      const logs = document.getElementById('t-logs');
      logs.innerText = (data.logs || []).join('\n');
      logs.scrollTop = logs.scrollHeight;
    } else if (!lastProgressDone) {
      lastProgressDone = true;
      document.getElementById('t-pct').innerText = data.status === 'error' ? 'Failed' : 'Done';
      document.getElementById('t-fill').style.width = '100%';
      document.getElementById('t-queue').innerText = data.status === 'error' ? 'Check Details for APT error.' : 'Completed successfully.';
      const logs = document.getElementById('t-logs');
      logs.innerText = (data.logs || []).join('\n');
      closeBtn.style.display = 'inline-block';
      if (data.status === 'error') {
        box.classList.add('error');
        logs.style.display = 'block';
      } else {
        setTimeout(() => { if (lastProgressDone) box.style.display = 'none'; }, 3000);
      }
      await Promise.all([refreshApps(), refreshFeatured(), refreshUpgradable()]);
      render();
    }
  } catch (e) {}
}

setInterval(pollProgress, 900);
init();
</script>
</body>
</html>
"""

SHORTCUTS_DRAWER_HTML = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>ChromiumOS Super Shortcuts</title>
<link rel="icon" type="image/png" href="/store-icon.png">
<link rel="manifest" href="/manifest.json">
<meta name="theme-color" content="#1976D2">
<style>
  body { margin:0; background:#EEEEEE; color:#212121; font-family:Roboto,Arial,sans-serif; }
  .bar { background:#1976D2; color:#fff; padding:14px 20px; display:flex; justify-content:space-between; align-items:center; box-shadow:0 2px 4px rgba(0,0,0,0.2); }
  .grid { display:grid; grid-template-columns:repeat(auto-fill,minmax(130px,1fr)); gap:12px; padding:18px; }
  .tile { background:#fff; border-radius:2px; box-shadow:0 1px 2px rgba(0,0,0,0.16); padding:14px 10px; text-align:center; cursor:pointer; }
  .tile:hover { box-shadow:0 3px 8px rgba(0,0,0,0.24); }
  .tile img { width:52px; height:52px; object-fit:contain; margin-bottom:8px; }
  .tile div { font-size:13px; font-weight:500; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }
  .btn { background:rgba(255,255,255,0.2); color:#fff; border:none; border-radius:2px; padding:7px 12px; font-size:12px; font-weight:600; cursor:pointer; text-transform:uppercase; }
</style>
</head>
<body>
  <div class="bar">
    <b>ChromiumOS Super — Desktop Shortcuts</b>
    <button class="btn" onclick="openStore()">Open Store</button>
  </div>
  <div class="grid" id="grid">Loading...</div>
<script>
if ('serviceWorker' in navigator) navigator.serviceWorker.register('/sw.js').catch(()=>{});
if ('launchQueue' in window) {
  window.launchQueue.setConsumer(() => { try { window.focus(); } catch(e) {} });
}
function openStore() {
  const win = window.open('http://127.0.0.1:8765/', 'chromiumos_super_store');
  if (win) { try { win.focus(); } catch(e) {} }
}
async function load() {
  const [apps, pins] = await Promise.all([
    fetch('http://127.0.0.1:8765/api/apps').then(r=>r.json()),
    fetch('http://127.0.0.1:8765/api/shortcuts').then(r=>r.json())
  ]);
  const list = pins.length
    ? pins.map(id=>apps.find(a=>a.id===id)).filter(Boolean)
    : apps.filter(a=>!a.is_system).slice(0, 12);
  document.getElementById('grid').innerHTML = list.map(a =>
    `<div class="tile" onclick="fetch('http://127.0.0.1:8765/api/exec/${encodeURIComponent(a.id)}')">
       <img src="http://127.0.0.1:8765/api/icon/${encodeURIComponent(a.id)}">
       <div>${a.name.replace(/[<>&]/g,'')}</div>
     </div>`
  ).join('') || '<div style="padding:20px;color:#757575;">Star apps in ChromiumOS Super Store to pin them here.</div>';
}
load();
</script>
</body>
</html>
"""


def build_pin_page(title, manifest_url, icon_url, accent="#689F38", subtitle="Add this app natively to your ChromeOS Shelf and App Launcher."):
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>Pin {title} — ChromiumOS Super</title>
<link rel="icon" type="image/png" href="{icon_url}">
<link rel="manifest" href="{manifest_url}">
<meta name="theme-color" content="{accent}">
<style>
  body {{ margin:0; background:#EEEEEE; color:#212121; font-family:Roboto,Arial,sans-serif; display:flex; align-items:center; justify-content:center; min-height:100vh; }}
  .card {{ background:#fff; padding:34px 30px; border-radius:2px; box-shadow:0 2px 10px rgba(0,0,0,0.18); text-align:center; width:380px; max-width:90vw; border-top:4px solid {accent}; }}
  img {{ width:84px; height:84px; object-fit:contain; margin-bottom:14px; }}
  h2 {{ margin:0 0 8px 0; font-weight:500; }}
  p {{ margin:0 0 20px 0; font-size:13px; color:#616161; line-height:1.5; }}
  button {{ background:{accent}; color:#fff; border:none; border-radius:2px; padding:12px 24px; font-size:13px; font-weight:600; text-transform:uppercase; cursor:pointer; display:none; }}
  .hint {{ font-size:12px; color:#1976D2; background:#E3F2FD; padding:10px; border-radius:2px; display:none; margin-top:14px; }}
</style>
</head>
<body>
  <div class="card">
    <img src="{icon_url}" alt="">
    <h2>{title}</h2>
    <p>{subtitle}</p>
    <button id="pin-btn">Add to ChromeOS Shelf</button>
    <div id="hint" class="hint">Click the <b>Install</b> icon in Chrome's address bar above (or Menu &rarr; Cast, save, and share &rarr; Install), then right-click the icon on the Shelf &rarr; <b>Pin</b>.</div>
  </div>
<script>
  if ('serviceWorker' in navigator) navigator.serviceWorker.register('/sw.js').catch(()=>{{}});
  let deferredPrompt = null;
  const btn = document.getElementById('pin-btn');
  const hint = document.getElementById('hint');
  window.addEventListener('beforeinstallprompt', (e) => {{
    e.preventDefault();
    deferredPrompt = e;
    btn.style.display = 'inline-block';
    hint.style.display = 'none';
  }});
  btn.addEventListener('click', async () => {{
    if (!deferredPrompt) return;
    deferredPrompt.prompt();
    const {{ outcome }} = await deferredPrompt.userChoice;
    if (outcome === 'accepted') setTimeout(() => window.close(), 400);
  }});
  setTimeout(() => {{ if (!deferredPrompt) hint.style.display = 'block'; }}, 1200);
</script>
</body>
</html>"""


def build_launch_stub(app):
    return f"""<!DOCTYPE html>
<html><head><meta charset="utf-8"><title>Launching {app['name']}</title>
<link rel="icon" type="image/png" href="/icon.png?app={urllib.parse.quote(app['id'])}">
<style>
  body {{ margin:0; background:#EEEEEE; color:#424242; font-family:Roboto,Arial,sans-serif; display:flex; align-items:center; justify-content:center; height:100vh; text-align:center; }}
  button {{ background:#689F38; color:#fff; border:none; border-radius:2px; padding:10px 18px; font-weight:600; cursor:pointer; margin:6px; }}
</style></head>
<body>
  <div>
    <h3>Launched {app['name']}</h3>
    <p style="font-size:13px;color:#757575;">You can close this window if it stays open.</p>
    <button onclick="window.close()">Close</button>
  </div>
<script>setTimeout(() => window.close(), 150);</script>
</body></html>"""


# ==============================================================================
# HTTP REQUEST HANDLER
# ==============================================================================
class HubHandler(http.server.BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        pass

    def _send(self, code, content_type, body, cors=True):
        if isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-cache")
        if cors:
            self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()

    def do_POST(self):
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path == "/api/shortcuts":
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length)
            try:
                data = json.loads(raw.decode("utf-8"))
                if isinstance(data, list):
                    save_shortcuts([str(x) for x in data])
                    self._send(200, "application/json", json.dumps({"ok": True}))
                    return
            except Exception:
                pass
            self._send(400, "application/json", json.dumps({"error": "Invalid JSON"}))
            return
        self._send(404, "text/plain", "Not Found")

    def do_GET(self):
        host_header = self.headers.get("Host", "")
        req_port = 8765
        if ":" in host_header:
            try:
                req_port = int(host_header.split(":")[1])
            except Exception:
                pass

        parsed = urllib.parse.urlparse(self.path)
        qs = urllib.parse.parse_qs(parsed.query)

        if parsed.path == "/sw.js":
            self._send(200, "application/javascript; charset=utf-8", SW_JS)
            return
        if parsed.path == "/store-icon.svg":
            self._send(200, "image/svg+xml", STORE_ICON_SVG)
            return
        if parsed.path == "/store-icon.png":
            self._send(200, "image/png", get_store_icon_png())
            return

        # PORT 18000: DESKTOP SHORTCUTS DRAWER PWA
        if req_port == SHORTCUTS_PORT:
            if parsed.path == "/manifest.json":
                manifest = {
                    "id": "/shortcuts",
                    "name": "ChromiumOS Super Shortcuts",
                    "short_name": "Super Shortcuts",
                    "start_url": "/",
                    "scope": "/",
                    "display": "standalone",
                    "launch_handler": {"client_mode": ["focus-existing", "navigate-existing", "auto"]},
                    "theme_color": "#1976D2",
                    "background_color": "#EEEEEE",
                    "icons": [{"src": "/store-icon.png", "sizes": "192x192", "type": "image/png"}],
                }
                self._send(200, "application/manifest+json", json.dumps(manifest))
                return
            if parsed.path == "/pin":
                html = build_pin_page(
                    "Desktop Shortcuts",
                    "/manifest.json",
                    "/store-icon.png",
                    accent="#1976D2",
                    subtitle="Pin a single quick-launch drawer to your ChromeOS Shelf for all your starred Debian apps.",
                )
                self._send(200, "text/html; charset=utf-8", html)
                return
            self._send(200, "text/html; charset=utf-8", SHORTCUTS_DRAWER_HTML)
            return

        # PORTS 18001..18999: PER-APP SHELF PWA BRIDGE
        if 18001 <= req_port <= 18999:
            app_id = qs.get("app", [None])[0]
            app = get_app_by_id(app_id) if app_id else None
            if not app:
                app = next((a for a in get_installed_apps() if a["port"] == req_port), None)
            if not app:
                self._send(404, "text/html; charset=utf-8", "<h3>App not found. Re-pin it from ChromiumOS Super Store.</h3>")
                return

            q_id = urllib.parse.quote(app["id"])
            if parsed.path == "/icon.png":
                png_bytes, mime = get_app_icon_bytes(app, force_png=True)
                self._send(200, mime, png_bytes)
                return
            if parsed.path == "/manifest.json":
                manifest = {
                    "id": f"/?app={q_id}",
                    "name": app["name"],
                    "short_name": app["name"][:18],
                    "start_url": f"/?app={q_id}",
                    "scope": "/",
                    "display": "standalone",
                    "launch_handler": {"client_mode": ["focus-existing", "navigate-existing", "auto"]},
                    "theme_color": "#689F38",
                    "background_color": "#EEEEEE",
                    "icons": [{"src": f"/icon.png?app={q_id}", "sizes": "192x192", "type": "image/png"}],
                }
                self._send(200, "application/manifest+json", json.dumps(manifest))
                return
            if parsed.path == "/pin":
                html = build_pin_page(app["name"], f"/manifest.json?app={q_id}", f"/icon.png?app={q_id}")
                self._send(200, "text/html; charset=utf-8", html)
                return
            if parsed.path in ("/", "/launch"):
                launch_application(app)
                self._send(200, "text/html; charset=utf-8", build_launch_stub(app))
                return
            self._send(404, "text/plain", "Not Found")
            return

        # PORT 8765: MAIN CHROMIUMOS SUPER STORE
        if parsed.path in ("/", "/index.html"):
            self._send(200, "text/html; charset=utf-8", STORE_HTML)
            return

        if parsed.path == "/manifest.json":
            manifest = {
                "id": "/",
                "name": STORE_NAME,
                "short_name": "Super Store",
                "start_url": "/",
                "scope": "/",
                "display": "standalone",
                "launch_handler": {"client_mode": ["focus-existing", "navigate-existing", "auto"]},
                "theme_color": "#689F38",
                "background_color": "#EEEEEE",
                "icons": [{"src": "/store-icon.png", "sizes": "192x192", "type": "image/png"}],
            }
            self._send(200, "application/manifest+json", json.dumps(manifest))
            return

        if parsed.path == "/api/apps":
            self._send(200, "application/json", json.dumps(get_installed_apps(force=True)))
            return

        if parsed.path == "/api/shortcuts":
            self._send(200, "application/json", json.dumps(load_shortcuts()))
            return

        if parsed.path == "/api/featured":
            apps = get_installed_apps()
            out = []
            for item in CURATED_APPS:
                target_bin = (item.get("bin") or item["name"]).lower()
                title_low = item["title"].lower()
                match = next(
                    (
                        a for a in apps
                        if os.path.basename(a["binary"]).lower() == target_bin
                        or a["id"].lower() == target_bin
                        or a["name"].lower() == title_low
                    ),
                    None,
                )
                is_inst = (match is not None) or (shutil.which(target_bin) is not None)
                out.append({**item, "installed": is_inst, "installed_id": match["id"] if match else None})
            self._send(200, "application/json", json.dumps(out))
            return

        if parsed.path.startswith("/api/icon/"):
            app_id = urllib.parse.unquote(parsed.path[len("/api/icon/"):])
            app = get_app_by_id(app_id)
            raw, mime = get_app_icon_bytes(app, force_png=False)
            self._send(200, mime, raw)
            return

        if parsed.path.startswith("/api/exec/"):
            app_id = urllib.parse.unquote(parsed.path[len("/api/exec/"):])
            app = get_app_by_id(app_id)
            if not app:
                self._send(404, "application/json", json.dumps({"error": "App not found"}))
                return
            ok = launch_application(app)
            self._send(200 if ok else 500, "application/json", json.dumps({"ok": ok}))
            return

        if parsed.path == "/api/search":
            q = qs.get("q", [""])[0].strip()
            if len(q) < 2:
                self._send(200, "application/json", "[]")
                return
            try:
                res = subprocess.run(["apt-cache", "search", "--", q], capture_output=True, text=True, timeout=10)
                results = []
                for line in res.stdout.splitlines()[:40]:
                    if " - " in line:
                        name, desc = line.split(" - ", 1)
                        n = name.strip()
                        results.append({"name": n, "desc": desc.strip(), "installed": shutil.which(n) is not None, "installed_id": None})
                self._send(200, "application/json", json.dumps(results))
            except Exception:
                self._send(500, "application/json", "[]")
            return

        if parsed.path.startswith("/api/install/"):
            pkg = urllib.parse.unquote(parsed.path[len("/api/install/"):]).strip()
            if not pkg or pkg.startswith("-"):
                self._send(400, "application/json", json.dumps({"error": "Invalid package"}))
                return
            cmd = ["sudo", "env", "DEBIAN_FRONTEND=noninteractive", "apt-get", "-o", "APT::Status-Fd=1", "install", "-y", "--", pkg]
            queue_apt_task(f"Installing {pkg}", pkg, [(cmd, 2.0, 99.0)], update_if_stale=True)
            self._send(200, "application/json", json.dumps({"queued": pkg}))
            return

        if parsed.path.startswith("/api/remove/"):
            app_id = urllib.parse.unquote(parsed.path[len("/api/remove/"):]).strip()
            app = get_app_by_id(app_id)
            pkg = resolve_debian_package(app) if app else app_id
            cmd = ["sudo", "env", "DEBIAN_FRONTEND=noninteractive", "apt-get", "-o", "APT::Status-Fd=1", "remove", "--purge", "-y", "--", pkg]
            queue_apt_task(f"Uninstalling {pkg}", pkg, [(cmd, 2.0, 99.0)], update_if_stale=False)
            self._send(200, "application/json", json.dumps({"queued": pkg}))
            return

        if parsed.path == "/api/upgradable":
            pkgs = []
            try:
                res = subprocess.run(["apt", "list", "--upgradable"], capture_output=True, text=True, timeout=10)
                for line in res.stdout.splitlines():
                    if "/" in line and not line.startswith("Listing"):
                        parts = line.split()
                        pkgs.append({"name": line.split("/", 1)[0], "version": parts[1] if len(parts) > 1 else ""})
            except Exception:
                pass
            host_ver = "unknown"
            for vf in ("/proc/1/root/etc/superos-version", "/etc/superos-version"):
                if os.path.isfile(vf):
                    try:
                        host_ver = open(vf).read().strip()
                        break
                    except Exception:
                        pass
            self._send(200, "application/json", json.dumps({"packages": pkgs, "host_version": host_ver}))
            return

        if parsed.path == "/api/update":
            steps = [
                (["sudo", "env", "DEBIAN_FRONTEND=noninteractive", "apt-get", "update", "-y"], 2.0, 25.0),
                (["sudo", "env", "DEBIAN_FRONTEND=noninteractive", "apt-get", "-o", "APT::Status-Fd=1", "upgrade", "-y"], 25.0, 99.0),
            ]
            queue_apt_task("Updating Debian Packages", "__system_update__", steps, update_if_stale=False)
            self._send(200, "application/json", json.dumps({"ok": True}))
            return

        if parsed.path == "/api/progress":
            with apt_lock:
                payload = dict(install_progress)
            self._send(200, "application/json", json.dumps(payload))
            return

        self._send(404, "text/plain", "Not Found")


class ThreadedHTTPServer(http.server.ThreadingHTTPServer):
    allow_reuse_address = True
    daemon_threads = True


if __name__ == "__main__":
    with ThreadedHTTPServer(("127.0.0.1", 8765), HubHandler) as httpd:
        print("ChromiumOS Super Store running on http://127.0.0.1:8765 ...", flush=True)
        httpd.serve_forever()
