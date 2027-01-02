#!/usr/bin/env python3
"""ChromiumOS Super Store & Native Shelf Bridge (Chromium Palette / Classic Play Layout)."""

# ==============================================================================
# [B0.0] IMPORTS, ENVIRONMENT & CURATED CATALOG
# ==============================================================================
import base64
import glob
import hashlib
import html as html_lib
import http.server
import json
import math
import os
import re
import shlex
import shutil
import struct
import subprocess
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import zlib

os.environ["PATH"] = (
    "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin:"
    "/usr/local/games:/usr/games:/var/lib/flatpak/exports/bin:/home/chronos/.local/bin:"
    + os.environ.get("PATH", "")
)
os.environ["HOME"] = "/home/chronos"
os.environ["XDG_CONFIG_HOME"] = "/home/chronos/.config"

CONFIG_DIR = "/home/chronos/.config/chromiumos-super"
ICON_CACHE_DIR = os.path.join(CONFIG_DIR, "icon_cache")
os.makedirs(ICON_CACHE_DIR, exist_ok=True)

STORE_NAME = "ChromiumOS Super Store"
USER_AGENT = "ChromiumOS-Super-Store/0.2.8.2"

CURATED_APPS = [
    {"name": "steam-installer", "bin": "steam", "title": "Steam", "cat": "Games", "flathub_id": "com.valvesoftware.Steam", "color": "#1B2838", "desc": "PC gaming client with Proton compatibility for Windows games."},
    {"name": "vlc", "bin": "vlc", "title": "VLC Media Player", "cat": "Media", "flathub_id": "org.videolan.VLC", "color": "#EF6C00", "desc": "Plays local video, audio, DVDs, and network streams with minimal overhead."},
    {"name": "gimp", "bin": "gimp", "title": "GIMP", "cat": "Graphics", "flathub_id": "org.gimp.GIMP", "color": "#5D4037", "desc": "Full-featured GNU Image Manipulation Program for photo editing and retouching."},
    {"name": "inkscape", "bin": "inkscape", "title": "Inkscape", "cat": "Graphics", "flathub_id": "org.inkscape.Inkscape", "color": "#37474F", "desc": "Vector graphics editor for SVG icons, logos, diagrams, and print layouts."},
    {"name": "libreoffice", "bin": "libreoffice", "title": "LibreOffice", "cat": "Office", "flathub_id": "org.libreoffice.LibreOffice", "color": "#2E7D32", "desc": "Complete open-source office suite with Writer, Calc, and Impress."},
    {"name": "thunar", "bin": "thunar", "title": "Thunar File Manager", "cat": "Tools", "flathub_id": "org.xfce.thunar", "color": "#1565C0", "desc": "Fast file manager with tabs, split view, and ChromeOS MyFiles access."},
    {"name": "geany", "bin": "geany", "title": "Geany IDE", "cat": "Tools", "flathub_id": "org.geany.Geany", "color": "#00838F", "desc": "Lightweight, snappy code editor and IDE for scripts, C, and Python."},
    {"name": "audacity", "bin": "audacity", "title": "Audacity", "cat": "Media", "flathub_id": "org.audacityteam.Audacity", "color": "#283593", "desc": "Multi-track audio editor, recorder, and sound mixing utility."},
    {"name": "firefox-esr", "bin": "firefox-esr", "title": "Firefox ESR", "cat": "Internet", "flathub_id": "org.mozilla.firefox", "color": "#D84315", "desc": "Desktop Mozilla Firefox browser running natively inside ChromiumOS Super."},
    {"name": "krita", "bin": "krita", "title": "Krita", "cat": "Graphics", "flathub_id": "org.kde.krita", "color": "#6A1B9A", "desc": "Digital painting, concept art, and illustration studio built for artists."},
    {"name": "filezilla", "bin": "filezilla", "title": "FileZilla", "cat": "Internet", "flathub_id": "org.filezillaproject.Filezilla", "color": "#C62828", "desc": "Fast FTP, FTPS, and SFTP file transfer client with queue management."},
    {"name": "obs-studio", "bin": "obs", "title": "OBS Studio", "cat": "Media", "flathub_id": "com.obsproject.Studio", "color": "#263238", "desc": "Screen recording and live streaming studio."},
    {"name": "retroarch", "bin": "retroarch", "title": "RetroArch", "cat": "Games", "flathub_id": "org.libretro.RetroArch", "color": "#455A64", "desc": "Unified frontend for classic retro console emulators and game engines."},
    {"name": "dosbox", "bin": "dosbox", "title": "DOSBox", "cat": "Games", "flathub_id": "", "color": "#5D4037", "desc": "x86 emulator for classic DOS games and legacy utilities."},
    {"name": "mousepad", "bin": "mousepad", "title": "Mousepad", "cat": "Tools", "flathub_id": "org.xfce.mousepad", "color": "#455A64", "desc": "Clean, lightweight plain-text editor."},
    {"name": "supertux", "bin": "supertux2", "title": "SuperTux", "cat": "Games", "flathub_id": "org.supertuxproject.SuperTux", "color": "#0277BD", "desc": "Classic 2D jump-and-run platformer inspired by retro arcade games."},
    {"name": "blender", "bin": "blender", "title": "Blender", "cat": "Graphics", "flathub_id": "org.blender.Blender", "color": "#E65100", "desc": "Open-source 3D modeling, animation, sculpting, and video editing suite."},
    {"name": "kdenlive", "bin": "kdenlive", "title": "Kdenlive", "cat": "Media", "flathub_id": "org.kde.kdenlive", "color": "#1976D2", "desc": "Non-linear multi-track video editor built for Linux desktops."},
    {"name": "kicad", "bin": "kicad", "title": "KiCad", "cat": "Tools", "flathub_id": "org.kicad.KiCad", "color": "#1A237E", "desc": "Electronics design automation suite for schematics and PCB layouts."},
    {"name": "thunderbird", "bin": "thunderbird", "title": "Thunderbird", "cat": "Internet", "flathub_id": "org.mozilla.Thunderbird", "color": "#0D47A1", "desc": "Full-featured desktop email, calendar, and RSS news client."},
]
CURATED_BY_NAME = {c["name"]: c for c in CURATED_APPS}
CURATED_BY_BIN = {c["bin"]: c for c in CURATED_APPS if c.get("bin")}


# ==============================================================================
# [B1.0] REPOSITORY HELPERS (APT & FLATPAK)
# ==============================================================================
def list_repositories():
    apt_repos = []
    for path in ["/etc/apt/sources.list"] + sorted(glob.glob("/etc/apt/sources.list.d/*.list")) + sorted(glob.glob("/etc/apt/sources.list.d/*.sources")):
        if not os.path.isfile(path):
            continue
        try:
            raw = open(path, "r", encoding="utf-8", errors="ignore").read().strip()
            lines = [ln.strip() for ln in raw.splitlines() if ln.strip() and not ln.strip().startswith("#")]
            if not lines:
                continue
            apt_repos.append({
                "file": os.path.basename(path),
                "path": path,
                "removable": path.startswith("/etc/apt/sources.list.d/"),
                "preview": " | ".join(lines[:3]),
                "content": raw,
            })
        except Exception:
            pass

    flatpak_remotes = []
    if shutil.which("flatpak"):
        for scope_flag, scope_name in (("--system", "System"), ("--user", "User")):
            try:
                res = subprocess.run(["flatpak", "remotes", scope_flag, "--columns=name,url"], capture_output=True, text=True, timeout=5)
                if res.returncode == 0:
                    for ln in res.stdout.splitlines():
                        parts = ln.split("\t")
                        if len(parts) >= 2 and parts[0].strip():
                            flatpak_remotes.append({"name": parts[0].strip(), "url": parts[1].strip(), "scope": scope_name, "flag": scope_flag})
            except Exception:
                pass
    return {"apt": apt_repos, "flatpak": flatpak_remotes, "flatpak_installed": shutil.which("flatpak") is not None}


# ==============================================================================
# [B2.0] STORE ICON (SVG + PURE-PYTHON PNG RASTERIZER + FALLBACK MONOGRAMS)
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
            buf[idx], buf[idx + 1], buf[idx + 2], buf[idx + 3] = r, g, b, a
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


def _fallback_color(name):
    palette = ["#1A73E8", "#185ABC", "#4285F4", "#00897B", "#3949AB", "#5E35B1", "#0277BD", "#546E7A"]
    return palette[int(hashlib.md5(name.encode()).hexdigest()[:4], 16) % len(palette)]


def make_monogram_svg(name, color=None):
    col = color or _fallback_color(name)
    words = [w for w in re.split(r"[\s_\-]+", (name or "S").strip()) if w]
    if len(words) >= 2:
        label = (words[0][0] + words[1][0]).upper()
    else:
        label = ((words[0] if words else "S")[:2]).upper()
    label = html_lib.escape(label)
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 192 192" width="192" height="192">'
        f'<rect x="12" y="12" width="168" height="168" rx="34" fill="{col}"/>'
        f'<rect x="12" y="12" width="168" height="168" rx="34" fill="url(#g)" opacity="0.18"/>'
        f'<defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1">'
        f'<stop offset="0%" stop-color="#FFFFFF"/><stop offset="100%" stop-color="#000000"/></linearGradient></defs>'
        f'<text x="96" y="118" text-anchor="middle" font-family="Roboto, Arial, Helvetica, sans-serif" '
        f'font-weight="700" font-size="72" fill="#FFFFFF">{label}</text></svg>'
    ).encode("utf-8")


def render_fallback_app_png(name, size=192):
    key = f"fb:{name.lower()}"
    if key in _PNG_CACHE:
        return _PNG_CACHE[key]
    svg = make_monogram_svg(name)
    png = _rasterize_svg_via_tool(svg, size)
    if not png:
        col = _fallback_color(name).lstrip("#")
        r0, g0, b0 = int(col[0:2], 16), int(col[2:4], 16), int(col[4:6], 16)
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
                    buf[idx], buf[idx + 1], buf[idx + 2] = r0, g0, b0
                    buf[idx + 3] = int(max(0.0, min(1.0, 1.0 - d)) * 255)
        png = _encode_png_rgba(size, size, buf)
    _PNG_CACHE[key] = png
    return png


# ==============================================================================
# [B3.0] LOCAL + APPSTREAM + FLATHUB ICON & SCREENSHOT RESOLVER
# ==============================================================================
_ICON_INDEX_LOCK = threading.Lock()
_ICON_INDEX = {"ts": 0.0, "map": {}}
_REMOTE_LOCK = threading.Lock()
_REMOTE_MISS = {}
_SCREENSHOT_CACHE = {}

_ICON_EXT_RANK = {".png": 3, ".svg": 2, ".ico": 1, ".xpm": 0}


def invalidate_icon_and_app_caches(clear_remote_misses=False):
    with _ICON_INDEX_LOCK:
        _ICON_INDEX["ts"] = 0.0
    if clear_remote_misses:
        with _REMOTE_LOCK:
            _REMOTE_MISS.clear()
    _APP_CACHE["ts"] = 0.0


def _detect_image_mime(data):
    if data.startswith(b"\x89PNG"):
        return "image/png", ".png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg", ".jpg"
    if len(data) > 12 and data[0:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp", ".webp"
    if b"<svg" in data[:400].lower():
        return "image/svg+xml", ".svg"
    return None, None


def _size_score(path):
    p = path.lower()
    if "symbolic" in p or "tray_mono" in p or "/panel/" in p or "/status/" in p:
        return -100
    if "scalable" in p:
        return 190
    m = re.search(r"/(\d+)x\d+(@2)?/", p)
    if m:
        sz = int(m.group(1))
        return sz * (2 if m.group(2) else 1)
    if "/pixmaps/" in p:
        return 60
    return 40


def _index_local_icons(force=False):
    now = time.monotonic()
    with _ICON_INDEX_LOCK:
        if not force and (now - _ICON_INDEX["ts"]) < 45.0 and _ICON_INDEX["map"]:
            return _ICON_INDEX["map"]

    roots = [
        "/home/chronos/.local/share/icons",
        "/usr/local/share/icons",
        "/usr/share/icons/hicolor",
        "/usr/share/icons/Papirus",
        "/usr/share/icons/Adwaita",
        "/usr/share/icons/breeze",
        "/usr/share/icons/gnome",
        "/usr/share/icons/Yaru",
        "/var/lib/flatpak/exports/share/icons",
        "/usr/share/swcatalog/icons",
        "/var/lib/swcatalog/icons",
        "/var/cache/swcatalog/icons",
        "/usr/share/app-info/icons",
        "/var/cache/app-info/icons",
        "/usr/share/pixmaps",
        "/home/chronos/.steam/debian-installation/deb-installer/steam-launcher/icons",
        "/home/chronos/.local/share/Steam/public",
    ]
    best = {}

    def add_candidate(key, path, ext):
        k = key.lower().strip()
        if not k:
            return
        sc = _size_score(path)
        if sc < 0:
            return
        er = _ICON_EXT_RANK.get(ext, 0)
        prev = best.get(k)
        if not prev or (sc, er) > (prev[0], prev[1]):
            best[k] = (sc, er, path)

    for root in roots:
        if not os.path.isdir(root):
            continue
        for dirpath, dirnames, filenames in os.walk(root):
            dl = dirpath.lower()
            if "/icons/" in dl and not any(tag in dl for tag in ("swcatalog", "app-info", "steam-launcher")):
                dirnames[:] = [d for d in dirnames if d.lower() not in ("actions", "animations", "devices", "emblems", "emotes", "mimetypes", "places", "status", "panel", "symbolic", "cursors", "stock")]
            for fn in filenames:
                stem, ext = os.path.splitext(fn)
                ext = ext.lower()
                if ext not in _ICON_EXT_RANK:
                    continue
                if "tray_mono" in stem.lower() or stem.lower().endswith("-symbolic"):
                    continue
                full = os.path.join(dirpath, fn)
                add_candidate(stem, full, ext)
                if stem.count(".") >= 2:
                    add_candidate(stem.rsplit(".", 1)[-1], full, ext)

    idx_map = {k: v[2] for k, v in best.items()}
    with _ICON_INDEX_LOCK:
        _ICON_INDEX["ts"] = now
        _ICON_INDEX["map"] = idx_map
    return idx_map


def find_icon_path(icon_name):
    if not icon_name:
        return None
    if icon_name.startswith("/"):
        return icon_name if os.path.isfile(icon_name) else None
    idx = _index_local_icons()
    low = icon_name.lower().strip()
    stem = os.path.splitext(low)[0]
    for k in (low, stem, low.rsplit(".", 1)[-1] if low.count(".") >= 2 else ""):
        if k and k in idx:
            return idx[k]
    return None


def _http_get(url, timeout=3.5):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def _http_post_json(url, payload, timeout=3.5):
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", "User-Agent": USER_AGENT},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8", errors="ignore"))


def _safe_cache_key(name):
    return re.sub(r"[^a-zA-Z0-9._\-]", "_", name.lower())[:80]


def _read_disk_icon_cache(key):
    base = _safe_cache_key(key)
    for ext, mime in ((".png", "image/png"), (".svg", "image/svg+xml"), (".webp", "image/webp"), (".jpg", "image/jpeg")):
        p = os.path.join(ICON_CACHE_DIR, base + ext)
        if os.path.isfile(p) and os.path.getsize(p) > 32:
            try:
                return open(p, "rb").read(), mime
            except Exception:
                pass
    return None, None


def _write_disk_icon_cache(key, data, ext):
    base = _safe_cache_key(key)
    try:
        with open(os.path.join(ICON_CACHE_DIR, base + ext), "wb") as f:
            f.write(data)
    except Exception:
        pass


def _download_icon_url(url):
    if not url or not url.startswith("http"):
        return None, None, None
    candidates = [url]
    if "/128x128@2/" in url:
        candidates.append(url.replace("/128x128@2/", "/128x128/"))
        candidates.append(url.replace("/128x128@2/", "/64x64/"))
    for u in candidates:
        try:
            raw = _http_get(u, timeout=3.5)
            mime, ext = _detect_image_mime(raw)
            if mime and len(raw) > 64:
                return raw, mime, ext
        except Exception:
            continue
    return None, None, None


def _fetch_flathub_appstream(flathub_id):
    if not flathub_id:
        return None
    try:
        raw = _http_get(f"https://flathub.org/api/v2/appstream/{urllib.parse.quote(flathub_id)}", timeout=3.5)
        return json.loads(raw.decode("utf-8", errors="ignore"))
    except Exception:
        return None


def _flathub_search_best(query):
    try:
        data = _http_post_json("https://flathub.org/api/v2/search", {"query": query, "filters": []}, timeout=3.5)
        hits = data.get("hits") if isinstance(data, dict) else []
        if not hits:
            return None
        q = query.lower().strip()
        q_clean = re.sub(r"(\-installer|\-esr|\-bin|\-gtk|\-qt|\-desktop|\-client)$", "", q)
        for h in hits[:8]:
            name = str(h.get("name", "")).lower()
            aid = str(h.get("app_id", "")).lower()
            tail = aid.rsplit(".", 1)[-1] if "." in aid else aid
            if q_clean and (tail == q_clean or name == q_clean or q == name):
                return h
        h0 = hits[0]
        if q_clean and (q_clean in str(h0.get("name", "")).lower() or q_clean in str(h0.get("app_id", "")).lower()):
            return h0
    except Exception:
        pass
    return None


def fetch_remote_icon(cache_key, query_name, flathub_id=""):
    raw, mime = _read_disk_icon_cache(cache_key)
    if raw:
        return raw, mime

    now = time.monotonic()
    with _REMOTE_LOCK:
        miss_ts = _REMOTE_MISS.get(cache_key, 0.0)
        if now - miss_ts < 900.0:
            return None, None

    icon_url = None
    if flathub_id:
        meta = _fetch_flathub_appstream(flathub_id)
        if isinstance(meta, dict):
            icon_url = meta.get("icon")

    if not icon_url:
        hit = _flathub_search_best(query_name)
        if isinstance(hit, dict):
            icon_url = hit.get("icon")
            if not icon_url and hit.get("app_id"):
                meta = _fetch_flathub_appstream(hit["app_id"])
                if isinstance(meta, dict):
                    icon_url = meta.get("icon")

    if icon_url:
        raw, mime, ext = _download_icon_url(icon_url)
        if raw and ext:
            _write_disk_icon_cache(cache_key, raw, ext)
            return raw, mime

    with _REMOTE_LOCK:
        _REMOTE_MISS[cache_key] = now
    return None, None


def get_app_icon_bytes(app, force_png=False):
    if app:
        candidates = [app.get("icon_name", ""), app.get("id", ""), os.path.basename(app.get("binary", ""))]
        for cname in candidates:
            path = find_icon_path(cname)
            if path:
                try:
                    raw = open(path, "rb").read()
                    mime, _ = _detect_image_mime(raw)
                    if path.endswith(".xpm"):
                        continue
                    if mime == "image/svg+xml" and force_png:
                        png = _rasterize_svg_via_tool(raw, 192)
                        if png:
                            return png, "image/png"
                    elif mime:
                        return raw, mime
                except Exception:
                    pass

        bin_name = os.path.basename(app.get("binary", "")).lower()
        cur = CURATED_BY_BIN.get(bin_name) or CURATED_BY_NAME.get(app["id"].lower())
        fh_id = cur.get("flathub_id", "") if cur else ""
        raw, mime = fetch_remote_icon(f"app_{app['id']}", app["name"], fh_id)
        if raw and mime:
            if mime == "image/svg+xml" and force_png:
                png = _rasterize_svg_via_tool(raw, 192)
                if png:
                    return png, "image/png"
            return raw, mime

    name = app["name"] if app else "App"
    if force_png:
        return render_fallback_app_png(name, 192), "image/png"
    return make_monogram_svg(name), "image/svg+xml"


def get_pkg_icon_bytes(pkg_name):
    pkg = pkg_name.strip().lower()
    cur = CURATED_BY_NAME.get(pkg)
    title = cur["title"] if cur else pkg
    fh_id = cur.get("flathub_id", "") if cur else ""
    base_name = re.sub(r"(\-installer|\-esr|\-bin|\-gtk|\-qt)$", "", pkg)

    for cname in (pkg, base_name, cur.get("bin", "") if cur else ""):
        path = find_icon_path(cname)
        if path and not path.endswith(".xpm"):
            try:
                raw = open(path, "rb").read()
                mime, _ = _detect_image_mime(raw)
                if mime:
                    return raw, mime
            except Exception:
                pass

    raw, mime = fetch_remote_icon(f"pkg_{pkg}", title if cur else base_name, fh_id)
    if raw and mime:
        return raw, mime

    return make_monogram_svg(title, cur.get("color") if cur else None), "image/svg+xml"


def get_pkg_screenshots(pkg_name):
    pkg = pkg_name.strip().lower()
    now = time.monotonic()
    with _REMOTE_LOCK:
        cached = _SCREENSHOT_CACHE.get(pkg)
        if cached and (now - cached[0]) < 1800.0:
            return cached[1]

    shots = []
    try:
        raw = _http_get(f"https://screenshots.debian.net/json/package/{urllib.parse.quote(pkg)}", timeout=3.5)
        data = json.loads(raw.decode("utf-8", errors="ignore"))
        for s in (data.get("screenshots") or [])[:6]:
            large = s.get("large_image_url") or ""
            small = s.get("small_image_url") or large
            if large:
                shots.append({"thumb": small, "large": large})
    except Exception:
        pass

    if not shots:
        cur = CURATED_BY_NAME.get(pkg)
        fh_id = cur.get("flathub_id", "") if cur else ""
        meta = _fetch_flathub_appstream(fh_id) if fh_id else None
        if not meta:
            hit = _flathub_search_best(cur["title"] if cur else pkg)
            if hit and hit.get("app_id"):
                meta = _fetch_flathub_appstream(hit["app_id"])
        if isinstance(meta, dict):
            for s in (meta.get("screenshots") or [])[:6]:
                sizes = s.get("sizes") or []
                if not sizes:
                    continue
                sizes_sorted = sorted(sizes, key=lambda x: int(x.get("width", 0)))
                thumb = sizes_sorted[0].get("src") or ""
                large = sizes_sorted[-1].get("src") or thumb
                if large:
                    shots.append({"thumb": thumb, "large": large})

    with _REMOTE_LOCK:
        _SCREENSHOT_CACHE[pkg] = (now, shots)
    return shots


# ==============================================================================
# [B4.0] APT / FLATPAK BACKGROUND TASK QUEUE
# ==============================================================================
apt_lock = threading.Lock()
apt_queue = []
install_progress = {
    "task": "",
    "pct": "0.0%",
    "done": True,
    "status": "idle",
    "pkg": "",
    "app_id": "",
    "action": "",
    "queued": [],
    "queued_items": [],
    "logs": [],
    "completed_seq": 0,
    "last_done_pkg": "",
    "last_done_app_id": "",
    "last_done_action": "",
    "last_done_status": "",
    "last_done_task": "",
}


def _progress_snapshot_unlocked():
    payload = dict(install_progress)
    payload["queued"] = list(install_progress["queued"])
    payload["queued_items"] = [dict(q) for q in install_progress["queued_items"]]
    payload["logs"] = list(install_progress["logs"])
    return payload


def get_progress_snapshot():
    with apt_lock:
        return _progress_snapshot_unlocked()


def _append_log(line):
    line = line.rstrip("\r\n")
    if not line:
        return
    with apt_lock:
        install_progress["logs"].append(line)
        if len(install_progress["logs"]) > 60:
            install_progress["logs"] = install_progress["logs"][-60:]


def _apt_cache_stale():
    lists_dir = "/var/lib/apt/lists"
    try:
        entries = [os.path.join(lists_dir, f) for f in os.listdir(lists_dir) if f != "lock" and not os.path.isdir(os.path.join(lists_dir, f))]
        if not entries:
            return True
        return (time.time() - max(os.path.getmtime(f) for f in entries)) > 3600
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
            if len(parts) >= 3:
                try:
                    raw_pct = float(parts[2])
                    dl_end = scale_start + (scale_end - scale_start) * 0.45
                    mapped = scale_start + (raw_pct / 100.0) * (dl_end - scale_start)
                    with apt_lock:
                        cur = float(install_progress["pct"].rstrip("%") or 0.0)
                        if mapped > cur:
                            install_progress["pct"] = f"{mapped:.1f}%"
                except Exception:
                    pass
            if len(parts) >= 4:
                _append_log(parts[3].strip())
        else:
            _append_log(line)
    return proc.wait()


def _sync_queue_fields_unlocked():
    install_progress["queued"] = [q["pkg"] for q in apt_queue]
    install_progress["queued_items"] = [
        {"pkg": q["pkg"], "app_id": q.get("app_id", ""), "action": q.get("action", ""), "task": q["task"]}
        for q in apt_queue
    ]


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
                    "app_id": item.get("app_id", ""),
                    "action": item.get("action", ""),
                    "logs": [f"==> {item['task']}"],
                })
                _sync_queue_fields_unlocked()
        if not item:
            time.sleep(0.2)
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

        # Refresh desktop app and icon indexes before advertising completion
        try:
            invalidate_icon_and_app_caches(clear_remote_misses=True)
            get_installed_apps(force=True)
        except Exception:
            pass

        with apt_lock:
            final_status = "ok" if rc == 0 else "error"
            install_progress["pct"] = "100.0%" if rc == 0 else install_progress["pct"]
            install_progress["done"] = True
            install_progress["status"] = final_status
            install_progress["completed_seq"] = int(install_progress.get("completed_seq", 0)) + 1
            install_progress["last_done_pkg"] = item["pkg"]
            install_progress["last_done_app_id"] = item.get("app_id", "")
            install_progress["last_done_action"] = item.get("action", "")
            install_progress["last_done_status"] = final_status
            install_progress["last_done_task"] = item["task"]
            _sync_queue_fields_unlocked()
            install_progress["logs"].append(
                f"[!] Task failed with exit code {rc}" if rc != 0 else "[+] Completed successfully."
            )


threading.Thread(target=apt_worker, daemon=True).start()


def queue_apt_task(task_name, pkg, steps, update_if_stale=False, post_relocate=None, action="repo", app_id=""):
    with apt_lock:
        if (not install_progress["done"] and install_progress.get("pkg") == pkg) or any(q["pkg"] == pkg for q in apt_queue):
            return False, _progress_snapshot_unlocked()
        apt_queue.append({
            "task": task_name,
            "pkg": pkg,
            "app_id": app_id or "",
            "action": action or "repo",
            "steps": steps,
            "update_if_stale": update_if_stale,
            "post_relocate": post_relocate,
        })
        _sync_queue_fields_unlocked()
        return True, _progress_snapshot_unlocked()


# ==============================================================================
# [B5.0] HOST OTA UPDATE ENGINE
# ==============================================================================
GITHUB_REPO = "CABLE353/ChromiumOS-Super"
ota_lock = threading.Lock()
_ota_check_cache = {"ts": 0.0, "data": None}
ota_state = {
    "running": False,
    "done": True,
    "status": "idle",
    "stage": 0,
    "stage_label": "Ready",
    "pct": 0.0,
    "target_ver": "",
    "reboot_required": False,
    "logs": [],
}

_ANSI_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
_CURL_PCT_RE = re.compile(r"(\d+(?:\.\d+)?)\s*%")
_CURL_BAR_RE = re.compile(r"^[#O=\-.\s]*\d+(?:\.\d+)?%$")
_CURL_SPIN_RE = re.compile(r"^[#O=\-\s]+$")


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _get_host_version():
    for vf in ("/etc/superos-version", "/proc/1/root/etc/superos-version"):
        if os.path.isfile(vf):
            try:
                v = open(vf, "r", encoding="utf-8", errors="ignore").read().strip()
                if v:
                    return v
            except Exception:
                pass
    return "unknown"


def _ver_tuple(v):
    """Parse arbitrary dot-separated version numbers (e.g. v0.2.8, v0.2.8.1, v0.2.9)."""
    m = re.match(r"^v?(\d+(?:\.\d+)*)", (v or "").strip())
    if not m:
        return None
    nums = [int(x) for x in m.group(1).split(".")]
    while len(nums) > 3 and nums[-1] == 0:
        nums.pop()
    return tuple(nums)


def _fetch_latest_tag_via_redirect():
    """Zero-API-quota fallback: read latest release tag from GitHub's 302 Location header."""
    url = f"https://github.com/{GITHUB_REPO}/releases/latest"
    opener = urllib.request.build_opener(_NoRedirect)
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Cache-Control": "no-cache"})
    loc = ""
    try:
        with opener.open(req, timeout=6.0) as resp:
            loc = resp.headers.get("Location") or resp.geturl() or ""
    except urllib.error.HTTPError as e:
        if e.code in (301, 302, 303, 307, 308):
            loc = e.headers.get("Location") or ""
        else:
            raise
    m = re.search(r"/releases/tag/([^/?#]+)$", loc)
    if not m:
        raise ValueError(f"Unexpected redirect target: {loc}")
    return urllib.parse.unquote(m.group(1)), loc


def check_ota_release(force=False):
    now = time.monotonic()
    with ota_lock:
        if not force and _ota_check_cache["data"] and (now - _ota_check_cache["ts"]) < 60.0:
            cached = dict(_ota_check_cache["data"])
            cached["installed"] = _get_host_version()
            return cached

    installed = _get_host_version()
    out = {
        "installed": installed,
        "latest": "",
        "update_available": False,
        "asset_size": 0,
        "published_at": "",
        "notes": "",
        "release_url": f"https://github.com/{GITHUB_REPO}/releases/latest",
        "error": "",
    }
    try:
        req = urllib.request.Request(
            f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest",
            headers={
                "Accept": "application/vnd.github+json",
                "User-Agent": USER_AGENT,
                "Cache-Control": "no-cache",
            },
        )
        with urllib.request.urlopen(req, timeout=6.0) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="ignore"))

        latest = str(data.get("tag_name") or "").strip()
        out["latest"] = latest
        out["published_at"] = str(data.get("published_at") or "")
        out["release_url"] = str(data.get("html_url") or out["release_url"])
        notes = str(data.get("body") or "").strip()
        out["notes"] = notes[:600] + ("…" if len(notes) > 600 else "")

        for asset in data.get("assets") or []:
            if asset.get("name") == "superos-host-update.tar.gz":
                out["asset_size"] = int(asset.get("size") or 0)
                break
    except Exception as api_err:
        try:
            latest, loc = _fetch_latest_tag_via_redirect()
            out["latest"] = latest
            out["release_url"] = loc
        except Exception:
            out["error"] = str(api_err)

    latest = out["latest"]
    t_inst = _ver_tuple(installed)
    t_lat = _ver_tuple(latest)
    if t_inst and t_lat:
        out["update_available"] = t_lat > t_inst
    elif latest:
        out["update_available"] = (installed != latest)

    with ota_lock:
        _ota_check_cache["ts"] = now
        _ota_check_cache["data"] = dict(out)
    return out


def _ota_log(line, replace_bar=False):
    with ota_lock:
        if replace_bar and ota_state["logs"] and ota_state["logs"][-1].startswith("    Downloading:"):
            ota_state["logs"][-1] = line
        else:
            ota_state["logs"].append(line)
            if len(ota_state["logs"]) > 60:
                ota_state["logs"] = ota_state["logs"][-60:]


def _run_ota_worker(force=False):
    cmd = ["sudo", "chroot", "/proc/1/root", "/usr/bin/update-superos"]
    if force:
        cmd.append("--force")

    rc = 1
    saw_uptodate = False
    proc = None
    try:
        proc = subprocess.Popen(
            cmd,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            bufsize=0,
        )
        fd = proc.stdout.fileno()
        pending = ""

        def handle_line(raw_line):
            nonlocal saw_uptodate
            seg = _ANSI_RE.sub("", raw_line).strip()
            if not seg:
                return

            if _CURL_SPIN_RE.match(seg) and ("#" in seg or "O" in seg):
                return

            if _CURL_BAR_RE.match(seg):
                m = _CURL_PCT_RE.search(seg)
                if m:
                    val = min(100.0, max(0.0, float(m.group(1))))
                    with ota_lock:
                        if ota_state["stage"] <= 2:
                            ota_state["stage"] = 2
                            ota_state["stage_label"] = f"Downloading payload ({val:.0f}%)"
                            ota_state["pct"] = max(ota_state["pct"], 15.0 + val * 0.50)
                    _ota_log(f"    Downloading: {val:.1f}%", replace_bar=True)
                return

            _ota_log(seg)
            if seg.startswith("[1/5]"):
                with ota_lock:
                    ota_state.update(stage=1, stage_label="Checking GitHub Releases…", pct=max(ota_state["pct"], 8.0))
            elif seg.startswith("Latest") and ":" in seg:
                ver = seg.split(":", 1)[1].strip()
                if ver:
                    with ota_lock:
                        ota_state["target_ver"] = ver
            elif "Already up to date" in seg:
                saw_uptodate = True
            elif seg.startswith("[2/5]"):
                with ota_lock:
                    ota_state.update(stage=2, stage_label="Downloading host update payload…", pct=max(ota_state["pct"], 15.0))
            elif "SHA-256" in seg and "OK" in seg:
                with ota_lock:
                    ota_state.update(stage_label="SHA-256 verified", pct=max(ota_state["pct"], 68.0))
            elif seg.startswith("[3/5]"):
                with ota_lock:
                    ota_state.update(stage=3, stage_label="Running pre-flight syntax & logical checks…", pct=max(ota_state["pct"], 72.0))
            elif "Validation: PASSED" in seg:
                with ota_lock:
                    ota_state.update(stage_label="Pre-flight validation passed", pct=max(ota_state["pct"], 84.0))
            elif seg.startswith("[4/5]"):
                with ota_lock:
                    ota_state.update(stage=4, stage_label="Applying host files atomically…", pct=max(ota_state["pct"], 86.0))
            elif seg.startswith("[5/5]"):
                with ota_lock:
                    ota_state.update(stage=5, stage_label="Syncing & remounting root read-only…", pct=max(ota_state["pct"], 95.0))

        while True:
            try:
                chunk = os.read(fd, 512)
            except OSError:
                break
            if not chunk:
                break
            pending += chunk.decode("utf-8", errors="replace")
            parts = re.split(r"[\r\n]+", pending)
            pending = parts.pop()
            for p in parts:
                handle_line(p)
        if pending.strip():
            handle_line(pending)

        rc = proc.wait()
    except Exception as e:
        _ota_log(f"ERROR: {e}")
        rc = 1
    finally:
        if proc and proc.stdout:
            try:
                proc.stdout.close()
            except Exception:
                pass

    with ota_lock:
        _ota_check_cache["ts"] = 0.0
        ota_state["running"] = False
        ota_state["done"] = True
        if rc == 0:
            ota_state["stage"] = 5
            ota_state["pct"] = 100.0
            if saw_uptodate:
                ota_state["status"] = "uptodate"
                ota_state["stage_label"] = "Already up to date"
                ota_state["reboot_required"] = False
            else:
                ota_state["status"] = "ok"
                ota_state["stage_label"] = "Update complete — reboot to reload Upstart services"
                ota_state["reboot_required"] = True
        else:
            ota_state["status"] = "error"
            ota_state["stage_label"] = f"Update failed (exit code {rc}) — check logs"


def start_ota_update(force=False):
    with ota_lock:
        if ota_state["running"]:
            return False
        ota_state.update({
            "running": True,
            "done": False,
            "status": "running",
            "stage": 1,
            "stage_label": "Starting host updater…",
            "pct": 5.0,
            "target_ver": "",
            "reboot_required": False,
            "logs": [f"==> sudo chroot /proc/1/root /usr/bin/update-superos{' --force' if force else ''}"],
        })
    threading.Thread(target=_run_ota_worker, args=(force,), daemon=True).start()
    return True


# ==============================================================================
# [B6.0] DESKTOP APP REGISTRY, PACKAGE METADATA & DEBOUNCED LAUNCHER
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
    if force:
        with _ICON_INDEX_LOCK:
            _ICON_INDEX["ts"] = 0.0
    if not force and (now - _APP_CACHE["ts"]) < 3.0 and _APP_CACHE["apps"]:
        return _APP_CACHE["apps"]

    search_globs = [
        "/usr/share/applications/*.desktop",
        "/usr/local/share/applications/*.desktop",
        "/var/lib/flatpak/exports/share/applications/*.desktop",
        "/home/chronos/.local/share/flatpak/exports/share/applications/*.desktop",
        "/home/chronos/.local/share/applications/*.desktop",
    ]
    by_id = {}
    for pattern in search_globs:
        for path in glob.glob(pattern):
            if not os.path.exists(path):
                continue
            entry = parse_desktop_file(path)
            if not entry:
                continue
            bin_cmd = entry.get("binary", "")
            if bin_cmd and not (os.path.isabs(bin_cmd) and os.path.exists(bin_cmd)) and not shutil.which(bin_cmd):
                continue
            by_id[entry["id"]] = entry

    apps = sorted(by_id.values(), key=lambda x: x["name"].lower())
    _APP_CACHE["ts"] = now
    _APP_CACHE["apps"] = apps
    _APP_CACHE["by_id"] = by_id
    return apps


def get_app_by_id(app_id):
    get_installed_apps()
    return _APP_CACHE["by_id"].get(app_id)


def find_installed_app_for_pkg(pkg_name, apps=None):
    if not pkg_name:
        return None
    if apps is None:
        apps = get_installed_apps(force=True)
    nl = pkg_name.strip().lower()
    cur = CURATED_BY_NAME.get(nl)
    target_bin = (cur.get("bin") if cur else nl).lower()
    title_low = (cur.get("title") if cur else "").lower()
    base_name = re.sub(r"(\-installer|\-esr|\-bin|\-gtk|\-qt)$", "", nl)

    for a in apps:
        abin = os.path.basename(a["binary"]).lower()
        aid = a["id"].lower()
        aname = a["name"].lower()
        if abin in (nl, target_bin, base_name) or aid in (nl, target_bin, base_name) or (title_low and aname == title_low):
            return a

    # Fallback: check if dpkg owns a .desktop file for this package
    try:
        res = subprocess.run(["dpkg-query", "-L", "--", pkg_name.strip()], capture_output=True, text=True, timeout=4)
        if res.returncode == 0:
            by_desktop = {a.get("desktop_file"): a for a in apps if a.get("desktop_file")}
            for line in res.stdout.splitlines():
                ln = line.strip()
                if ln.endswith(".desktop") and ln in by_desktop:
                    return by_desktop[ln]
    except Exception:
        pass
    return None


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


def _fmt_bytes(n):
    try:
        val = float(n)
    except Exception:
        return "—"
    if val >= 1024 ** 3:
        return f"{val / (1024 ** 3):.1f} GB"
    if val >= 1024 ** 2:
        return f"{val / (1024 ** 2):.1f} MB"
    if val >= 1024:
        return f"{val / 1024:.0f} KB"
    return f"{int(val)} B"


def _parse_deb_stanza(text):
    fields = {}
    desc_lines = []
    in_desc = False
    for raw in text.splitlines():
        if not raw.strip() and fields:
            break
        if in_desc:
            if raw.startswith(" ") or raw.startswith("\t"):
                ln = raw.strip()
                desc_lines.append("" if ln == "." else ln)
                continue
            else:
                in_desc = False
        if ":" in raw:
            k, v = raw.split(":", 1)
            k = k.strip()
            v = v.strip()
            if k in ("Description", "Description-en"):
                fields["summary"] = v
                in_desc = True
            else:
                fields[k] = v
    fields["description"] = "\n".join(desc_lines).strip()
    return fields


def get_package_details(pkg_name="", app_id=""):
    apps = get_installed_apps(force=True)
    app = _APP_CACHE["by_id"].get(app_id) if app_id else None
    resolved_pkg = pkg_name.strip()
    if app and not resolved_pkg:
        resolved_pkg = resolve_debian_package(app)
    elif not app and resolved_pkg:
        app = find_installed_app_for_pkg(resolved_pkg, apps=apps)

    meta = {}
    pkg_installed = app is not None
    if resolved_pkg:
        for cmd in (["apt-cache", "show", "--", resolved_pkg], ["dpkg-query", "-s", "--", resolved_pkg]):
            try:
                res = subprocess.run(cmd, capture_output=True, text=True, timeout=5)
                if res.returncode == 0 and res.stdout.strip():
                    meta = _parse_deb_stanza(res.stdout)
                    if meta.get("Package") or meta.get("Version"):
                        break
            except Exception:
                pass
        if not pkg_installed:
            try:
                chk = subprocess.run(["dpkg-query", "-W", "-f=${Status}", "--", resolved_pkg], capture_output=True, text=True, timeout=3)
                if chk.returncode == 0 and "install ok installed" in chk.stdout:
                    pkg_installed = True
            except Exception:
                pass

    cur = CURATED_BY_NAME.get(resolved_pkg.lower()) if resolved_pkg else None
    dl_bytes = meta.get("Size")
    inst_kib = meta.get("Installed-Size")
    size_label = _fmt_bytes(int(dl_bytes)) if (dl_bytes and dl_bytes.isdigit()) else (_fmt_bytes(int(inst_kib) * 1024) if (inst_kib and inst_kib.isdigit()) else "—")
    installed_size_label = _fmt_bytes(int(inst_kib) * 1024) if (inst_kib and inst_kib.isdigit()) else "—"

    maintainer = meta.get("Maintainer", "")
    publisher = re.sub(r"<[^>]+>", "", maintainer).strip() or ("Debian Repository" if resolved_pkg else "Local App")

    return {
        "package": meta.get("Package", resolved_pkg),
        "title": app["name"] if app else (cur["title"] if cur else resolved_pkg),
        "version": meta.get("Version", "—"),
        "arch": meta.get("Architecture", "—"),
        "section": meta.get("Section", app["category"] if app else (cur["cat"] if cur else "Apps")),
        "category": app["category"] if app else (cur["cat"] if cur else meta.get("Section", "Tools").capitalize()),
        "publisher": publisher,
        "download_size": size_label,
        "installed_size": installed_size_label,
        "homepage": meta.get("Homepage", ""),
        "summary": (app["comment"] if app and app.get("comment") else "") or meta.get("summary") or (cur["desc"] if cur else "Debian software package."),
        "description": meta.get("description") or (cur["desc"] if cur else ""),
        "depends": meta.get("Depends", ""),
        "installed": pkg_installed,
        "app_id": app["id"] if app else None,
        "port": app["port"] if app else None,
        "exec_cmd": ("super " + " ".join(app["exec_tokens"])) if app else "",
        "icon_url": f"/api/icon/{urllib.parse.quote(app['id'])}" if app else f"/api/pkg-icon/{urllib.parse.quote(resolved_pkg)}",
        "is_flatpak": bool(app and "flatpak" in app.get("desktop_file", "")),
        "flathub_id": cur.get("flathub_id", "") if cur else "",
    }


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


# ==============================================================================
# [B7.0] FRONTEND TEMPLATES (SW_JS, STORE_HTML, PIN & LAUNCH STUBS)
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
<meta name="theme-color" content="#1A73E8">
<!-- [B7.1] CSS STYLES -->
<style>
  :root {
    --chr-primary: #1A73E8;
    --chr-primary-dark: #1557B0;
    --chr-accent: #4285F4;
    --chr-accent-dark: #3367D6;
    --chr-tint: #E8F0FE;
    --chr-tint-text: #1967D2;
    --chr-red: #D93025;
    --canvas: #F1F3F4;
    --rail: #F8F9FA;
    --card: #FFFFFF;
    --text: #202124;
    --muted: #5F6368;
    --divider: #DADCE0;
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

  .topbar {
    background: var(--chr-primary);
    color: #fff;
    height: 60px;
    padding: 0 20px;
    display: flex;
    align-items: center;
    gap: 18px;
    box-shadow: 0 2px 4px rgba(26,115,232,0.28), 0 1px 2px rgba(0,0,0,0.18);
    z-index: 20;
    flex-shrink: 0;
  }
  .brand { display: flex; align-items: center; gap: 10px; width: 224px; flex-shrink: 0; cursor: pointer; }
  .brand img { width: 34px; height: 34px; }
  .brand-title { font-size: 17px; font-weight: 500; line-height: 1.1; }
  .brand-sub { font-size: 11px; opacity: 0.9; }

  .search-wrap {
    flex: 1; max-width: 640px; display: flex; background: #fff;
    border-radius: 2px; box-shadow: 0 1px 2px rgba(0,0,0,0.18); overflow: hidden;
  }
  .search-wrap input { flex: 1; border: none; outline: none; padding: 10px 14px; font-size: 14px; color: var(--text); }
  .search-btn {
    background: var(--chr-primary-dark); color: #fff; border: none; padding: 0 18px;
    font-size: 12px; font-weight: 600; cursor: pointer; letter-spacing: 0.4px;
  }
  .search-btn:hover { background: #174EA6; }

  .top-actions { margin-left: auto; display: flex; gap: 8px; }
  .top-btn {
    background: rgba(255,255,255,0.16); color: #fff; border: 1px solid rgba(255,255,255,0.34);
    border-radius: 2px; padding: 7px 12px; font-size: 12px; font-weight: 500; text-transform: uppercase; cursor: pointer;
  }
  .top-btn:hover { background: rgba(255,255,255,0.26); }

  .shell { display: flex; flex: 1; overflow: hidden; }
  .rail {
    width: 224px; background: var(--rail); border-right: 1px solid var(--divider);
    display: flex; flex-direction: column; padding: 10px 0; flex-shrink: 0; overflow-y: auto;
  }
  .rail-item {
    display: flex; align-items: center; gap: 12px; padding: 13px 20px; font-size: 14px;
    font-weight: 500; color: #3C4043; cursor: pointer; border-left: 4px solid transparent; transition: background 0.12s;
  }
  .rail-item:hover { background: #ECEFF1; }
  .rail-item.active { background: var(--chr-tint); color: var(--chr-tint-text); border-left-color: var(--chr-primary); font-weight: 600; }
  .rail-sep { height: 1px; background: var(--divider); margin: 10px 16px; }
  .rail-badge {
    margin-left: auto; background: var(--chr-primary); color: #fff;
    border-radius: 10px; padding: 1px 7px; font-size: 11px; font-weight: 600;
  }
  .rail-footer {
    margin-top: auto; padding: 14px 20px; font-size: 11px; color: var(--muted);
    border-top: 1px solid var(--divider); line-height: 1.5;
  }
  .rail-ota-link { display: inline-block; margin-top: 3px; color: var(--chr-primary); font-weight: 600; cursor: pointer; }
  .rail-ota-link:hover { text-decoration: underline; }

  .main-col { flex: 1; display: flex; flex-direction: column; overflow: hidden; }
  .subbar {
    background: #FFFFFF; border-bottom: 1px solid var(--divider); padding: 0 28px;
    display: flex; align-items: center; justify-content: space-between; gap: 12px; min-height: 46px; flex-shrink: 0;
  }
  .cat-strip { display: flex; align-items: center; gap: 4px; overflow-x: auto; }
  .cat-tab {
    padding: 13px 14px; font-size: 12px; font-weight: 600; text-transform: uppercase; letter-spacing: 0.3px;
    color: var(--muted); cursor: pointer; border-bottom: 3px solid transparent; white-space: nowrap;
  }
  .cat-tab:hover { color: var(--text); }
  .cat-tab.active { color: var(--chr-primary); border-bottom-color: var(--chr-primary); }

  .layout-toggle { display: flex; border: 1px solid var(--divider); border-radius: 2px; overflow: hidden; flex-shrink: 0; }
  .layout-btn {
    background: #fff; border: none; padding: 6px 10px; font-size: 11px; font-weight: 600;
    text-transform: uppercase; color: var(--muted); cursor: pointer; display: flex; align-items: center; gap: 5px;
  }
  .layout-btn + .layout-btn { border-left: 1px solid var(--divider); }
  .layout-btn.active { background: var(--chr-tint); color: var(--chr-tint-text); }

  .content { flex: 1; overflow-y: auto; padding: 20px 28px 90px 28px; }
  .content.detail-mode { padding: 0 0 90px 0; background: #fff; }

  .hero-shell {
    background: #fff; border-radius: 2px; box-shadow: 0 1px 3px rgba(0,0,0,0.16);
    overflow: hidden; margin-bottom: 12px;
  }
  .hero {
    display: flex; align-items: stretch; min-height: 172px;
  }
  .hero-art {
    width: 280px; flex-shrink: 0; display: flex; align-items: center; justify-content: center;
    position: relative; padding: 24px; cursor: pointer;
  }
  .hero-art::after { content: ""; position: absolute; inset: 0; background: linear-gradient(135deg, rgba(255,255,255,0.18), rgba(0,0,0,0.22)); }
  .hero-art img { width: 96px; height: 96px; object-fit: contain; position: relative; z-index: 1; filter: drop-shadow(0 4px 10px rgba(0,0,0,0.28)); }
  .hero-body { flex: 1; padding: 24px 28px; display: flex; flex-direction: column; justify-content: center; }
  .hero-kicker { font-size: 11px; font-weight: 700; text-transform: uppercase; color: var(--chr-primary); letter-spacing: 0.6px; margin-bottom: 6px; }
  .hero-title { font-size: 26px; font-weight: 400; margin: 0 0 8px 0; color: var(--text); cursor: pointer; }
  .hero-desc { font-size: 14px; color: var(--muted); margin: 0 0 16px 0; max-width: 580px; line-height: 1.45; }
  .hero-dots { display: flex; gap: 8px; margin-bottom: 22px; flex-wrap: wrap; }
  .hero-dot {
    background: #fff; border: 1px solid var(--divider); border-radius: 2px; padding: 4px 10px;
    font-size: 11px; font-weight: 600; color: var(--muted); cursor: pointer; text-transform: uppercase;
  }
  .hero-dot.active { background: var(--chr-primary); color: #fff; border-color: var(--chr-primary); }

  .shelf { margin-bottom: 26px; }
  .section-head { display: flex; align-items: center; justify-content: space-between; margin: 0 0 12px 0; gap: 12px; }
  .section-title { font-size: 20px; font-weight: 400; color: var(--text); margin: 0; }
  .section-sub { font-size: 12px; color: var(--muted); margin-top: 2px; }
  .more-btn {
    background: var(--chr-primary); color: #fff; border: none; border-radius: 2px; padding: 6px 14px;
    font-size: 11px; font-weight: 700; text-transform: uppercase; letter-spacing: 0.4px; cursor: pointer; box-shadow: 0 1px 2px rgba(0,0,0,0.16);
  }
  .more-btn:hover { background: var(--chr-primary-dark); }

  .grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(174px, 1fr)); gap: 12px; }
  .card-wrap {
    display: flex; flex-direction: column;
  }
  .card {
    background: var(--card); border-radius: 2px; box-shadow: 0 1px 2px rgba(0,0,0,0.14);
    padding: 13px; display: flex; flex-direction: column; flex: 1; transition: box-shadow 0.15s;
  }
  .card-wrap:hover .card { box-shadow: 0 3px 8px rgba(0,0,0,0.2); }
  .card-click { cursor: pointer; display: flex; flex-direction: column; flex: 1; }
  .card-icon-wrap { display: flex; justify-content: center; align-items: center; height: 78px; margin-bottom: 10px; }
  .card-icon { width: 64px; height: 64px; object-fit: contain; }
  .card-title { font-size: 14px; font-weight: 500; color: var(--text); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .card-meta { font-size: 12px; color: var(--muted); margin: 2px 0 10px 0; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .card-actions { display: flex; gap: 6px; margin-top: auto; }

  .list-stack { display: flex; flex-direction: column; background: #fff; border-radius: 2px; box-shadow: 0 1px 2px rgba(0,0,0,0.14); overflow: hidden; }
  .list-row-wrap { border-bottom: 1px solid #ECEFF1; }
  .list-row-wrap:last-child { border-bottom: none; }
  .list-row { display: flex; align-items: center; gap: 16px; padding: 12px 18px; transition: background 0.12s; }
  .list-row:hover { background: #F8F9FA; }
  .row-click { display: flex; align-items: center; gap: 16px; flex: 1; min-width: 0; cursor: pointer; }
  .row-icon { width: 48px; height: 48px; object-fit: contain; flex-shrink: 0; }
  .row-info { flex: 1; min-width: 0; }
  .row-title { font-size: 15px; font-weight: 500; color: var(--text); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .row-meta { font-size: 12px; color: var(--chr-primary); font-weight: 500; margin: 1px 0; }
  .row-desc { font-size: 12px; color: var(--muted); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .row-actions { display: flex; gap: 8px; flex-shrink: 0; }

  /* Classic Play Store Inline Progress Bar (directly beneath app blocks) */
  .app-prog-under {
    display: none;
    background: #F8F9FA;
    border-top: 1px solid #E8EAED;
    padding: 7px 12px 9px 12px;
    font-size: 11px;
    color: #3C4043;
  }
  .card-wrap .app-prog-under {
    margin-top: 2px;
    border-radius: 0 0 2px 2px;
    box-shadow: 0 1px 2px rgba(0,0,0,0.14);
    border-top: 2px solid #D2E3FC;
  }
  .list-row-wrap .app-prog-under {
    padding: 6px 18px 10px 82px;
    background: #FAFBFC;
  }
  .hero-shell .app-prog-under {
    padding: 9px 28px 12px 28px;
    background: #F8F9FA;
  }
  .sp-wrap .app-prog-under {
    margin: 0 28px 16px 28px;
    padding: 10px 14px 12px 14px;
    border: 1px solid #D2E3FC;
    border-radius: 2px;
    background: #F8FAFE;
  }
  .app-prog-under.active { display: block; }
  .app-prog-under.error { background: #FCE8E6; border-color: #F28B82; color: #C5221F; }
  .app-prog-meta {
    display: flex; justify-content: space-between; align-items: center; gap: 6px;
    margin-bottom: 5px; line-height: 1.25;
  }
  .app-prog-label {
    white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
    font-weight: 500; color: var(--chr-tint-text);
  }
  .app-prog-under.error .app-prog-label { color: #C5221F; }
  .app-prog-right { display: flex; align-items: center; gap: 6px; flex-shrink: 0; }
  .app-prog-pct { font-weight: 700; color: var(--chr-primary); }
  .app-prog-under.error .app-prog-pct { color: #C5221F; }
  .app-prog-log-btn {
    background: none; border: none; padding: 0; color: var(--muted);
    font-size: 10px; font-weight: 600; text-transform: uppercase; cursor: pointer;
  }
  .app-prog-log-btn:hover { color: var(--chr-primary); text-decoration: underline; }
  .app-prog-track {
    width: 100%; height: 4px; background: #D2E3FC; border-radius: 2px; overflow: hidden; position: relative;
  }
  .app-prog-fill {
    height: 100%; width: 0%; background: var(--chr-primary); border-radius: 2px; transition: width 0.25s ease;
  }
  .app-prog-fill.indet {
    position: absolute; top: 0; bottom: 0; width: 38%;
    animation: ota-slide 1.05s ease-in-out infinite;
  }
  .app-prog-under.error .app-prog-track { background: #FAD2CF; }
  .app-prog-under.error .app-prog-fill { background: var(--chr-red); }

  .btn {
    border: none; border-radius: 2px; padding: 7px 14px; font-size: 12px; font-weight: 600;
    text-transform: uppercase; letter-spacing: 0.35px; cursor: pointer; transition: background 0.12s;
  }
  .btn:disabled { opacity: 0.55; cursor: not-allowed; }
  .btn-play { background: var(--chr-primary); color: #fff; }
  .btn-play:hover:not(:disabled) { background: var(--chr-primary-dark); }
  .btn-flex { flex: 1; }
  .btn-outline { background: #fff; color: var(--chr-primary); border: 1px solid var(--chr-primary); }
  .btn-outline:hover:not(:disabled) { background: var(--chr-tint); }
  .btn-flat { background: #F8F9FA; color: #3C4043; border: 1px solid var(--divider); }
  .btn-flat:hover:not(:disabled) { background: #ECEFF1; }
  .btn-danger { background: #fff; color: var(--chr-red); border: 1px solid #F28B82; }
  .btn-danger:hover:not(:disabled) { background: #FCE8E6; }

  .sys-toggle { display: flex; align-items: center; gap: 6px; font-size: 12px; color: var(--muted); cursor: pointer; user-select: none; }
  .panel { background: #fff; border-radius: 2px; box-shadow: 0 1px 2px rgba(0,0,0,0.14); padding: 22px; margin-bottom: 18px; }
  .pkg-row { display: flex; align-items: center; justify-content: space-between; padding: 9px 0; border-bottom: 1px solid #ECEFF1; font-size: 13px; }
  .pkg-row:last-child { border-bottom: none; }

  /* Full App Store Page */
  .sp-wrap { max-width: 860px; margin: 0 auto; background: #fff; min-height: 100%; }
  .sp-hero { height: 190px; position: relative; overflow: hidden; display: flex; align-items: center; justify-content: center; }
  .sp-hero-bg { position: absolute; inset: -20px; background-size: cover; background-position: center; filter: blur(18px) brightness(0.75); opacity: 0.55; }
  .sp-hero-geo { position: relative; z-index: 1; width: 112px; height: 112px; object-fit: contain; filter: drop-shadow(0 8px 18px rgba(0,0,0,0.32)); }
  .sp-nav { position: absolute; top: 14px; left: 14px; right: 14px; z-index: 2; display: flex; justify-content: space-between; }
  .sp-circle-btn {
    width: 38px; height: 38px; border-radius: 50%; border: none; background: rgba(0,0,0,0.32);
    color: #fff; font-size: 18px; cursor: pointer; display: flex; align-items: center; justify-content: center;
  }
  .sp-circle-btn:hover { background: rgba(0,0,0,0.5); }
  .sp-head { padding: 20px 28px 16px 28px; display: flex; gap: 20px; align-items: flex-start; }
  .sp-icon { width: 82px; height: 82px; object-fit: contain; flex-shrink: 0; border-radius: 10px; }
  .sp-title { font-size: 26px; font-weight: 500; margin: 0 0 4px 0; color: var(--text); }
  .sp-pub { font-size: 14px; color: var(--chr-primary); font-weight: 500; margin-bottom: 6px; }
  .sp-badge-line { font-size: 12px; color: var(--muted); display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
  .sp-pill { display: inline-block; border: 1px solid var(--divider); padding: 1px 7px; border-radius: 2px; font-size: 11px; font-weight: 600; color: #3C4043; background: #F8F9FA; }
  .sp-actions { padding: 4px 28px 16px 28px; display: flex; gap: 12px; flex-wrap: wrap; }
  .sp-actions .btn { padding: 11px 22px; font-size: 13px; min-width: 140px; }
  .sp-divider { height: 1px; background: var(--divider); margin: 0 28px; }
  .sp-badges { display: grid; grid-template-columns: repeat(4, 1fr); gap: 12px; padding: 20px 28px; text-align: center; }
  .sp-stat-circle {
    width: 62px; height: 62px; border-radius: 50%; border: 2.5px solid var(--chr-primary); margin: 0 auto 8px auto;
    display: flex; flex-direction: column; align-items: center; justify-content: center; color: var(--text); font-weight: 600; font-size: 13px; line-height: 1.1;
  }
  .sp-stat-circle.solid { background: var(--chr-primary); color: #fff; border-color: var(--chr-primary); }
  .sp-stat-circle.oct { border-radius: 16px; background: var(--chr-tint); border-color: var(--chr-primary); color: var(--chr-tint-text); font-size: 11px; padding: 4px; word-break: break-all; }
  .sp-stat-label { font-size: 12px; color: var(--muted); }
  .sp-tagline { text-align: center; font-size: 15px; color: #3C4043; padding: 18px 28px; margin: 0; }
  .sp-info-box { background: var(--chr-tint); padding: 18px 28px; margin: 0 0 8px 0; }
  .sp-info-title { font-size: 12px; font-weight: 700; text-transform: uppercase; color: var(--chr-tint-text); letter-spacing: 0.5px; margin-bottom: 8px; }
  .sp-info-list { margin: 0; padding-left: 18px; font-size: 13px; color: #3C4043; line-height: 1.6; }
  .sp-info-list code { background: rgba(26,115,232,0.1); padding: 1px 5px; border-radius: 2px; font-size: 12px; }
  .sp-readmore-wrap { text-align: center; padding: 10px 28px 18px 28px; }
  .sp-readmore { background: none; border: none; color: var(--chr-primary); font-size: 13px; font-weight: 700; text-transform: uppercase; letter-spacing: 0.5px; cursor: pointer; }
  .sp-full-desc { display: none; padding: 0 28px 20px 28px; font-size: 13px; color: #3C4043; line-height: 1.6; white-space: pre-wrap; border-bottom: 1px solid var(--divider); }
  .sp-full-desc.open { display: block; }
  .sp-shots-sec { padding: 18px 28px 12px 28px; }
  .sp-shots { display: flex; gap: 12px; overflow-x: auto; padding-bottom: 8px; }
  .sp-shot { height: 190px; border-radius: 2px; box-shadow: 0 1px 4px rgba(0,0,0,0.22); cursor: zoom-in; flex-shrink: 0; }
  .sp-similar { padding: 18px 28px 28px 28px; background: var(--canvas); border-top: 1px solid var(--divider); }

  #lightbox { position: fixed; inset: 0; background: rgba(0,0,0,0.82); display: none; align-items: center; justify-content: center; z-index: 90; cursor: zoom-out; }
  #lightbox.open { display: flex; }
  #lightbox img { max-width: 92vw; max-height: 90vh; border-radius: 2px; box-shadow: 0 8px 30px rgba(0,0,0,0.6); }

  #task-box {
    position: fixed; bottom: 18px; right: 22px; width: 390px; max-width: 92vw; background: #fff;
    border-radius: 2px; box-shadow: 0 4px 16px rgba(0,0,0,0.26); border-top: 3px solid var(--chr-primary);
    padding: 14px 16px; display: none; z-index: 60;
  }
  #task-box.error { border-top-color: var(--chr-red); }
  .prog-track { width: 100%; height: 5px; background: #DADCE0; margin: 10px 0 8px 0; overflow: hidden; }
  .prog-fill { height: 100%; width: 0%; background: var(--chr-primary); transition: width 0.25s; }
  #task-box.error .prog-fill { background: var(--chr-red); }
  .log-box {
    margin-top: 8px; background: #202124; color: #E8EAED; font-family: monospace; font-size: 11px;
    padding: 8px; max-height: 160px; overflow-y: auto; border-radius: 2px; display: none; white-space: pre-wrap;
  }

  /* Host OTA & App Updates Progress UI */
  .ota-head { display:flex; justify-content:space-between; align-items:flex-start; gap:16px; flex-wrap:wrap; }
  .ota-pill {
    display:inline-block; font-size:10px; font-weight:700; text-transform:uppercase;
    letter-spacing:0.5px; padding:3px 8px; border-radius:2px; margin-left:8px; vertical-align:middle;
    background:#ECEFF1; color:#5F6368;
  }
  .ota-pill.avail { background:#E8F0FE; color:#1967D2; }
  .ota-pill.ok { background:#E6F4EA; color:#137333; }
  .ota-pill.run { background:#FEF7E0; color:#B06000; }
  .ota-pill.err { background:#FCE8E6; color:#C5221F; }
  .ota-vers { display:flex; gap:18px; flex-wrap:wrap; margin:14px 0 6px 0; font-size:13px; color:#3C4043; align-items:center; }
  .ota-checked-ts { font-size:11px; color:var(--muted); margin-left:auto; }
  .ota-checking-bar {
    margin:12px 0 6px 0; padding:10px 12px; background:var(--chr-tint); border-radius:2px;
    font-size:12px; color:var(--chr-tint-text); font-weight:500;
  }
  .ota-indet-track { width:100%; height:4px; background:#D2E3FC; border-radius:2px; overflow:hidden; margin-top:8px; position:relative; }
  .ota-indet-fill { position:absolute; top:0; bottom:0; width:38%; background:var(--chr-primary); border-radius:2px; animation:ota-slide 1.05s ease-in-out infinite; }
  @keyframes ota-slide { 0% { left:-38%; } 100% { left:100%; } }
  .ota-spin {
    display:inline-block; width:11px; height:11px; border:2px solid #BDC1C6; border-top-color:var(--chr-primary);
    border-radius:50%; animation:ota-rot 0.7s linear infinite; vertical-align:-1px; margin-right:6px;
  }
  @keyframes ota-rot { to { transform:rotate(360deg); } }
  .ota-notes {
    margin:10px 0 14px 0; padding:10px 14px; background:#F8F9FA; border-left:3px solid var(--chr-primary);
    font-size:12px; color:#3C4043; white-space:pre-wrap; line-height:1.5; max-height:110px; overflow-y:auto;
  }
  .ota-steps { display:grid; grid-template-columns:repeat(5, 1fr); gap:6px; margin:14px 0 10px 0; }
  .ota-step { text-align:center; font-size:11px; color:var(--muted); }
  .ota-dot {
    width:22px; height:22px; border-radius:50%; margin:0 auto 4px auto;
    border:2px solid #DADCE0; background:#fff; color:#5F6368; font-size:11px; font-weight:700;
    display:flex; align-items:center; justify-content:center;
  }
  .ota-step.active .ota-dot { border-color:var(--chr-primary); background:#E8F0FE; color:var(--chr-primary); }
  .ota-step.done .ota-dot { border-color:var(--chr-primary); background:var(--chr-primary); color:#fff; }
  .ota-step.err .ota-dot { border-color:var(--chr-red); background:var(--chr-red); color:#fff; }
  .ota-track { width:100%; height:8px; background:#E0E3E7; border-radius:2px; overflow:hidden; }
  .ota-fill { height:100%; width:0%; background:var(--chr-primary); transition:width 0.25s ease; }
  .ota-fill.running {
    background:repeating-linear-gradient(-45deg, #1A73E8, #1A73E8 10px, #4285F4 10px, #4285F4 20px);
    background-size:28px 28px; animation:ota-stripes 0.8s linear infinite;
  }
  .ota-fill.ok { background:#188038; }
  .ota-fill.error { background:var(--chr-red); }
  @keyframes ota-stripes { from { background-position:0 0; } to { background-position:28px 0; } }
  .ota-meta-row { display:flex; justify-content:space-between; align-items:center; margin-top:7px; font-size:12px; color:var(--muted); gap:10px; flex-wrap:wrap; }
  .ota-log {
    margin-top:10px; background:#202124; color:#E8EAED; font-family:monospace; font-size:11px;
    padding:10px; border-radius:2px; max-height:175px; overflow-y:auto; white-space:pre-wrap; display:none;
  }
  .ota-log.open { display:block; }

  .empty { text-align: center; color: var(--muted); padding: 48px 16px; font-size: 14px; }
</style>
</head>
<body>

<!-- [B7.2] TOPBAR, LEFT RAIL & HTML SHELL -->
<div class="topbar">
  <div class="brand" onclick="goHome()">
    <img src="/store-icon.png" alt="Store">
    <div>
      <div class="brand-title">ChromiumOS Super</div>
      <div class="brand-sub">App Store</div>
    </div>
  </div>
  <div class="search-wrap">
    <input id="search-input" type="text" placeholder="Search apps, games, or Debian packages..." onkeydown="onSearchKey(event)" oninput="onSearchInput()">
    <button class="search-btn" onclick="triggerSearch()">SEARCH</button>
  </div>
  <div class="top-actions">
    <button id="install-store-btn" class="top-btn" style="display:none;" onclick="installStorePWA()">Pin Store</button>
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
    <div class="rail-item" id="nav-updates" onclick="switchView('updates')">
      <span>My Apps &amp; Updates</span><span class="rail-badge" id="badge-updates" style="display:none;background:#1557B0;">0</span>
    </div>
    <div class="rail-item" id="nav-repos" onclick="switchView('repos')">
      <span>Repositories</span>
    </div>
    <div class="rail-footer">
      <b>ChromiumOS Super</b><br>
      Host: <span id="host-ver">...</span><br>
      <span id="host-ota-mini"></span>
    </div>
  </div>

  <div class="main-col">
    <div class="subbar" id="subbar"></div>
    <div class="content" id="content">
      <div class="empty">Loading ChromiumOS Super Store...</div>
    </div>
  </div>
</div>

<div id="lightbox" onclick="this.classList.remove('open')"><img id="lightbox-img" src="" alt=""></div>

<div id="task-box">
  <div style="display:flex;justify-content:space-between;align-items:center;">
    <b id="t-title" style="font-size:13px;">Working...</b>
    <span id="t-pct" style="font-size:12px;color:#1A73E8;font-weight:600;">0%</span>
  </div>
  <div class="prog-track"><div class="prog-fill" id="t-fill"></div></div>
  <div style="display:flex;justify-content:space-between;align-items:center;font-size:11px;color:#5F6368;">
    <span id="t-queue"></span>
    <div>
      <button class="btn btn-flat" style="padding:3px 7px;font-size:10px;" onclick="toggleLogs()">Details</button>
      <button id="t-close" class="btn btn-flat" style="padding:3px 7px;font-size:10px;" onclick="hideTaskBox()">Dismiss</button>
    </div>
  </div>
  <div class="log-box" id="t-logs"></div>
</div>

<script>
// [B7.3] JS STATE, NAVIGATION & MAIN VIEWS
const HERO_CANDIDATES = [
  { pkg: "steam-installer", kicker: "Featured Spotlight • Gaming", title: "PC Gaming with Steam & Proton", color: "#1B2838" },
  { pkg: "vlc", kicker: "Editor's Pick • Media", title: "VLC Media Player", color: "#E65100" },
  { pkg: "gimp", kicker: "Creative Studio • Graphics", title: "GIMP Photo Editor", color: "#455A64" },
  { pkg: "libreoffice", kicker: "Productivity • Office", title: "LibreOffice Suite", color: "#1967D2" },
  { pkg: "blender", kicker: "3D & Animation", title: "Blender Studio", color: "#D84315" },
  { pkg: "krita", kicker: "Digital Painting", title: "Krita Studio", color: "#5E35B1" }
];

let allApps = [];
let featured = [];
let upgradable = [];
let appsLoadError = "";
let featuredLoadError = "";
let hostVersion = "unknown";
let currentView = "discover";
let currentCat = "Home";
let heroIdx = 0;
let showSystem = false;
let searchResults = null;
let lastSearchQuery = "";
let layoutMode = localStorage.getItem('superos_layout') || 'tiles';
let detailRoute = null;
let deferredStorePrompt = null;

// Icon cache-busting token (refreshed on every page load, view switch, and post-install refresh)
let iconBust = Date.now();

// APT progress & completion tracking
let currentProgress = null;
let seenCompletedSeq = null;
let taskBoxPinnedOpen = false;
let dismissedErrorSeq = -1;

// Debian App Updates checking state
let appUpdatesChecking = false;
let appUpdatesLastChecked = "";
let appUpdatesError = "";
let appUpdateLogsOpen = false;

// Host OTA state
let otaInfo = null;
let otaState = { running: false, done: true, status: 'idle', stage: 0, stage_label: 'Ready', pct: 0, target_ver: '', reboot_required: false, logs: [] };
let otaLogsOpen = false;
let otaChecking = false;
let otaLastChecked = "";
let lastAutoCheckTs = 0;

function bumpIconBust() {
  iconBust = Date.now();
}

function bustIcon(url) {
  if (!url) return '';
  return url + (url.includes('?') ? '&' : '?') + 'v=' + iconBust;
}

if ('serviceWorker' in navigator) {
  navigator.serviceWorker.register('/sw.js').catch(() => {});
}
if ('launchQueue' in window) {
  window.launchQueue.setConsumer(() => {
    try { window.focus(); } catch (e) {}
    bumpIconBust();
    refreshAllData();
    if (!otaState.running) refreshOta(true);
  });
}

window.addEventListener('pageshow', (e) => {
  if (e.persisted) {
    bumpIconBust();
    refreshAllData();
    if (!otaState.running) refreshOta(true);
  }
});

document.addEventListener('visibilitychange', () => {
  if (document.visibilityState === 'visible' && !otaState.running && (Date.now() - lastAutoCheckTs) > 15000) {
    refreshOta(true);
  }
});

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

function uninstalledFeatured() {
  return featured.filter(f => !f.installed && !f.installed_id);
}

function setLayout(mode) {
  layoutMode = mode;
  localStorage.setItem('superos_layout', mode);
  render();
}

function layoutToggleHTML() {
  return `
    <div class="layout-toggle" title="Switch layout">
      <button class="layout-btn ${layoutMode==='tiles'?'active':''}" onclick="setLayout('tiles')">&#9638; Tiles</button>
      <button class="layout-btn ${layoutMode==='list'?'active':''}" onclick="setLayout('list')">&#9776; List</button>
    </div>
  `;
}

function updateNavHighlight(view) {
  document.querySelectorAll('.rail-item').forEach(el => el.classList.remove('active'));
  const nav = document.getElementById('nav-' + view);
  if (nav) nav.classList.add('active');
}

function updateFooterOtaStatus() {
  const mini = document.getElementById('host-ota-mini');
  if (!mini) return;
  if (otaChecking) {
    mini.innerHTML = '<span class="ota-spin"></span>Checking updates…';
  } else if (otaInfo && otaInfo.update_available) {
    mini.innerHTML = `<span class="rail-ota-link" onclick="switchView('updates')">Update: ${esc(otaInfo.latest)}</span>`;
  } else if (otaInfo && otaInfo.latest) {
    mini.innerHTML = '<span style="color:#137333;">Up to date</span>';
  } else {
    mini.innerHTML = '';
  }
}

function updateUpdatesBadge() {
  const count = upgradable.length + (otaInfo && otaInfo.update_available ? 1 : 0);
  const b = document.getElementById('badge-updates');
  if (count > 0) {
    b.style.display = 'inline-block';
    b.innerText = count;
  } else {
    b.style.display = 'none';
  }
  updateFooterOtaStatus();
}

function parseHash() {
  const h = location.hash || '';
  if (h.startsWith('#/app/')) return { type: 'app', id: decodeURIComponent(h.slice(6)) };
  if (h.startsWith('#/pkg/')) return { type: 'pkg', id: decodeURIComponent(h.slice(6)) };
  return null;
}

window.addEventListener('hashchange', () => {
  bumpIconBust();
  detailRoute = parseHash();
  if (detailRoute) openStorePage(detailRoute.type, detailRoute.id, false);
  else render();
});

function goHome() {
  detailRoute = null;
  searchResults = null;
  lastSearchQuery = "";
  document.getElementById('search-input').value = '';
  if (location.hash) location.hash = '';
  switchView('discover', 'Home');
}

function openAppPage(appId) { location.hash = '#/app/' + encodeURIComponent(appId); }
function openPkgPage(pkgName) { location.hash = '#/pkg/' + encodeURIComponent(pkgName); }

function goBackFromDetail() {
  if (history.length > 1) history.back();
  else { detailRoute = null; location.hash = ''; render(); }
}

async function init() {
  bumpIconBust();
  refreshOta(true);
  await Promise.all([refreshApps(), refreshFeatured(), refreshUpgradable(false), pollProgress()]);
  detailRoute = parseHash();
  if (detailRoute) openStorePage(detailRoute.type, detailRoute.id, false);
  else render();
}

async function refreshApps() {
  try {
    const res = await fetch('/api/apps', { cache: 'no-store' });
    if (!res.ok) throw new Error('HTTP ' + res.status);
    allApps = await res.json();
    appsLoadError = "";
    document.getElementById('badge-apps').innerText = allApps.filter(a => !a.is_system).length;
  } catch (e) {
    appsLoadError = String(e.message || e);
  }
}

async function refreshFeatured() {
  try {
    const res = await fetch('/api/featured', { cache: 'no-store' });
    if (!res.ok) throw new Error('HTTP ' + res.status);
    featured = await res.json();
    featuredLoadError = "";
  } catch (e) {
    featuredLoadError = String(e.message || e);
  }
}

async function refreshUpgradable(forceRefresh=false) {
  try {
    const url = '/api/upgradable' + (forceRefresh ? '?refresh=1' : '');
    const res = await fetch(url, { cache: 'no-store' });
    if (!res.ok) throw new Error('HTTP ' + res.status);
    const data = await res.json();
    upgradable = data.packages || [];
    hostVersion = data.host_version || 'unknown';
    appUpdatesError = data.error || "";
    appUpdatesLastChecked = new Date().toLocaleTimeString([], { hour: 'numeric', minute: '2-digit', second: '2-digit' });
    document.getElementById('host-ver').innerText = hostVersion;
    updateUpdatesBadge();
  } catch (e) {
    appUpdatesError = 'Could not check Debian package updates.';
  }
}

async function checkAppUpdates() {
  if (appUpdatesChecking) return;
  appUpdatesChecking = true;
  appUpdatesError = "";
  if (currentView === 'updates' && !detailRoute) syncAppUpdatesPanel();

  const minDelay = new Promise(r => setTimeout(r, 450));
  try {
    await Promise.all([refreshUpgradable(true), minDelay]);
  } finally {
    appUpdatesChecking = false;
    if (currentView === 'updates' && !detailRoute) syncAppUpdatesPanel();
  }
}

async function refreshAllData() {
  bumpIconBust();
  const tasks = [refreshApps(), refreshFeatured(), refreshUpgradable(false)];
  if (searchResults !== null && lastSearchQuery) {
    tasks.push(
      fetch('/api/search?q=' + encodeURIComponent(lastSearchQuery), { cache: 'no-store' })
        .then(r => r.ok ? r.json() : searchResults)
        .then(data => { searchResults = data; })
        .catch(() => {})
    );
  }
  await Promise.all(tasks);
  if (detailRoute) {
    openStorePage(detailRoute.type, detailRoute.id, false);
  } else {
    render();
  }
}

async function refreshOta(force=false) {
  if (otaChecking) return;
  otaChecking = true;
  lastAutoCheckTs = Date.now();
  updateFooterOtaStatus();
  if (currentView === 'updates' && !detailRoute) syncOtaPanel();

  const minDelay = force ? new Promise(r => setTimeout(r, 400)) : Promise.resolve();
  try {
    const [infoRes, stRes] = await Promise.all([
      fetch('/api/ota/check' + (force ? '?force=1' : ''), { cache: 'no-store' }),
      fetch('/api/ota/status', { cache: 'no-store' }),
      minDelay,
    ]);
    otaInfo = await infoRes.json();
    otaState = await stRes.json();
    otaLastChecked = new Date().toLocaleTimeString([], { hour: 'numeric', minute: '2-digit', second: '2-digit' });
    if (otaInfo.installed) {
      hostVersion = otaInfo.installed;
      document.getElementById('host-ver').innerText = hostVersion;
    }
    updateUpdatesBadge();
  } catch (e) {
    otaInfo = otaInfo || { installed: hostVersion, latest: '', update_available: false, asset_size: 0, published_at: '', notes: '' };
    otaInfo.error = 'Could not reach Store OTA endpoint.';
  } finally {
    otaChecking = false;
    updateFooterOtaStatus();
    if (currentView === 'updates' && !detailRoute) syncOtaPanel();
  }
}

function switchView(view, cat) {
  bumpIconBust();
  detailRoute = null;
  if (location.hash) history.pushState('', document.title, window.location.pathname + window.location.search);
  currentView = view;
  currentCat = cat || (view === 'discover' ? 'Home' : 'All');
  if (view !== 'discover') {
    searchResults = null;
    lastSearchQuery = "";
  }
  updateNavHighlight(view);
  render();
}

function onSearchInput() {
  const q = document.getElementById('search-input').value.trim();
  if (!q) {
    searchResults = null;
    lastSearchQuery = "";
  }
  if (!detailRoute && currentView !== 'updates' && currentView !== 'repos') render();
}

function onSearchKey(e) { if (e.key === 'Enter') triggerSearch(); }

async function triggerSearch() {
  const q = document.getElementById('search-input').value.trim();
  if (!q) { searchResults = null; lastSearchQuery = ""; render(); return; }
  if (detailRoute) {
    detailRoute = null;
    history.pushState('', document.title, window.location.pathname + window.location.search);
  }
  if (currentView === 'apps') { render(); return; }
  currentView = 'discover';
  lastSearchQuery = q;
  bumpIconBust();
  updateNavHighlight('discover');
  const content = document.getElementById('content');
  content.classList.remove('detail-mode');
  content.innerHTML = '<div class="empty">Searching Debian repositories for "' + esc(q) + '"...</div>';
  const res = await fetch('/api/search?q=' + encodeURIComponent(q), { cache: 'no-store' });
  searchResults = await res.json();
  render();
}

function renderSubbar(tabs, showToggle=true) {
  const sb = document.getElementById('subbar');
  if ((!tabs || !tabs.length) && !showToggle) { sb.style.display = 'none'; return; }
  sb.style.display = 'flex';
  const strip = (tabs || []).map(t =>
    `<div class="cat-tab ${currentCat===t?'active':''}" onclick="bumpIconBust();currentCat='${esc(t)}';searchResults=null;lastSearchQuery='';render()">${esc(t)}</div>`
  ).join('');
  sb.innerHTML = `<div class="cat-strip">${strip}</div>${showToggle ? layoutToggleHTML() : ''}`;
}

function renderCollection(items, isStore=false) {
  if (layoutMode === 'list') {
    return `<div class="list-stack">${items.map(item => isStore ? storeListRow(item) : appListRow(item)).join('')}</div>`;
  }
  return `<div class="grid">${items.map(item => isStore ? storeTile(item) : appTile(item)).join('')}</div>`;
}

function appProgressSlotHTML(pkg, appId) {
  return `
    <div class="app-prog-under" data-prog-pkg="${esc(pkg || '')}" data-prog-app="${esc(appId || '')}">
      <div class="app-prog-meta">
        <span class="app-prog-label">Installing…</span>
        <div class="app-prog-right">
          <span class="app-prog-pct"></span>
          <button class="app-prog-log-btn" onclick="openTaskDetails(event)">Details</button>
        </div>
      </div>
      <div class="app-prog-track"><div class="app-prog-fill"></div></div>
    </div>
  `;
}

function render() {
  const content = document.getElementById('content');
  content.classList.remove('detail-mode');
  const q = document.getElementById('search-input').value.trim().toLowerCase();

  if (currentView === 'discover') {
    if (featuredLoadError) {
      renderSubbar(['Home', 'Tools', 'Media', 'Graphics', 'Office', 'Internet', 'Games'], true);
      content.innerHTML = `<div class="panel" style="text-align:center;"><h3>Could not load Store catalog</h3><p style="color:#5F6368;">${esc(featuredLoadError)}</p><button class="btn btn-play" onclick="init()">Retry</button></div>`;
      return;
    }
    const avail = uninstalledFeatured();
    renderSubbar(['Home', 'Tools', 'Media', 'Graphics', 'Office', 'Internet', 'Games'], true);

    if (searchResults !== null) {
      content.innerHTML = `
        <div class="section-head">
          <div>
            <h2 class="section-title">Search Results</h2>
            <div class="section-sub">${searchResults.length} Debian packages found</div>
          </div>
          <button class="btn btn-flat" onclick="searchResults=null;lastSearchQuery='';document.getElementById('search-input').value='';render()">Back to Store Front</button>
        </div>
        ${searchResults.length ? renderCollection(searchResults, true) : '<div class="empty">No packages matched your search.</div>'}
      `;
      syncInlineProgressBars();
      return;
    }

    if (currentCat === 'Home' && !q) {
      const heroSlides = HERO_CANDIDATES
        .map(h => {
          const pkg = avail.find(f => f.name === h.pkg);
          return pkg ? { ...h, desc: pkg.desc, pkgObj: pkg } : null;
        })
        .filter(Boolean);
      if (heroIdx >= heroSlides.length) heroIdx = 0;

      const recommended = avail.slice(0, 6);
      const mediaCreative = avail.filter(f => f.cat === 'Media' || f.cat === 'Graphics');
      const toolsOffice = avail.filter(f => f.cat === 'Tools' || f.cat === 'Office' || f.cat === 'Internet');
      const gamesRow = avail.filter(f => f.cat === 'Games');

      let html = '';
      if (heroSlides.length) {
        const s = heroSlides[heroIdx];
        html += `
          <div class="hero-shell">
            <div class="hero">
              <div class="hero-art" style="background:${s.color};" onclick="openPkgPage('${esc(s.pkg)}')">
                <img src="${bustIcon('/api/pkg-icon/' + encodeURIComponent(s.pkg))}" alt="">
              </div>
              <div class="hero-body">
                <div class="hero-kicker">${esc(s.kicker)}</div>
                <h1 class="hero-title" onclick="openPkgPage('${esc(s.pkg)}')">${esc(s.title)}</h1>
                <p class="hero-desc">${esc(s.desc)}</p>
                <div style="display:flex;gap:10px;">
                  <button class="btn btn-play" style="padding:10px 22px;" data-action-pkg="${esc(s.pkg)}" data-orig-label="Install" onclick="installPkg('${esc(s.pkg)}')">Install</button>
                  <button class="btn btn-outline" style="padding:10px 18px;" onclick="openPkgPage('${esc(s.pkg)}')">View Page</button>
                </div>
              </div>
            </div>
            ${appProgressSlotHTML(s.pkg, '')}
          </div>
          <div class="hero-dots">
            ${heroSlides.map((sl, i) => `<button class="hero-dot ${i===heroIdx?'active':''}" onclick="heroIdx=${i};render()">${esc(sl.pkgObj.title)}</button>`).join('')}
          </div>
        `;
      }

      if (!avail.length) {
        html += `<div class="panel" style="text-align:center;color:#5F6368;">All curated featured apps are already installed. Search any Debian package in the bar above to discover more!</div>`;
      } else {
        if (recommended.length) html += `<div class="shelf"><div class="section-head"><h2 class="section-title">Recommended for You</h2><button class="more-btn" onclick="switchView('discover','Tools')">More</button></div>${renderCollection(recommended, true)}</div>`;
        if (mediaCreative.length) html += `<div class="shelf"><div class="section-head"><h2 class="section-title">Media &amp; Creative</h2><button class="more-btn" onclick="switchView('discover','Media')">More</button></div>${renderCollection(mediaCreative, true)}</div>`;
        if (toolsOffice.length) html += `<div class="shelf"><div class="section-head"><h2 class="section-title">Essential Tools &amp; Office</h2><button class="more-btn" onclick="switchView('discover','Office')">More</button></div>${renderCollection(toolsOffice, true)}</div>`;
        if (gamesRow.length) html += `<div class="shelf"><div class="section-head"><h2 class="section-title">Games &amp; Emulators</h2><button class="more-btn" onclick="switchView('games')">More</button></div>${renderCollection(gamesRow, true)}</div>`;
      }
      content.innerHTML = html;
    } else {
      let list = avail.filter(f => (currentCat === 'Home' || f.cat === currentCat));
      if (q) list = list.filter(f => (f.title || f.name).toLowerCase().includes(q) || f.desc.toLowerCase().includes(q));
      content.innerHTML = `
        <div class="section-head">
          <div>
            <h2 class="section-title">${esc(currentCat === 'Home' ? 'Matching Available Apps' : currentCat)}</h2>
            <div class="section-sub">${q ? 'Press Enter to search the full Debian APT catalog' : list.length + ' apps not yet installed'}</div>
          </div>
          ${q ? `<button class="btn btn-play" onclick="triggerSearch()">Search All APT Packages</button>` : ''}
        </div>
        ${list.length ? renderCollection(list, true) : '<div class="empty">Nothing left to install in this category. Press Enter to search Debian APT!</div>'}
      `;
    }
  } else if (currentView === 'games') {
    renderSubbar([], true);
    let instGames = allApps.filter(a => !a.is_system && (a.category === 'Games' || a.name.toLowerCase().includes('steam')));
    if (q) instGames = instGames.filter(a => a.name.toLowerCase().includes(q));
    const gamePicks = uninstalledFeatured().filter(f => f.cat === 'Games');
    content.innerHTML = `
      <div class="shelf">
        <div class="section-head"><h2 class="section-title">My Games &amp; Launchers</h2></div>
        ${instGames.length ? renderCollection(instGames, false) : '<div class="panel" style="color:#5F6368;">No games installed yet. Browse available titles below.</div>'}
      </div>
      ${gamePicks.length ? `<div class="shelf"><div class="section-head"><h2 class="section-title">Discover Games</h2></div>${renderCollection(gamePicks, true)}</div>` : ''}
    `;
  } else if (currentView === 'apps') {
    if (appsLoadError) {
      renderSubbar([], true);
      content.innerHTML = `<div class="panel" style="text-align:center;"><h3>Could not load Installed Apps</h3><p style="color:#5F6368;">${esc(appsLoadError)}</p><button class="btn btn-play" onclick="bumpIconBust();refreshApps().then(render)">Retry</button></div>`;
      return;
    }
    const base = visibleInstalledApps();
    const cats = ['All', ...Array.from(new Set(base.map(a => a.category))).sort()];
    if (!cats.includes(currentCat)) currentCat = 'All';
    renderSubbar(cats, true);
    let list = base.filter(a => (currentCat === 'All' || a.category === currentCat));
    if (q) list = list.filter(a => a.name.toLowerCase().includes(q) || a.binary.toLowerCase().includes(q));
    content.innerHTML = `
      <div class="section-head">
        <div>
          <h2 class="section-title">Installed Apps</h2>
          <div class="section-sub">${list.length} applications on this device</div>
        </div>
        <div style="display:flex;align-items:center;gap:14px;">
          <label class="sys-toggle">
            <input type="checkbox" ${showSystem?'checked':''} onchange="showSystem=this.checked;render()">
            Show system utilities
          </label>
          <button class="btn btn-flat" onclick="bumpIconBust();refreshApps().then(render)">Refresh</button>
        </div>
      </div>
      ${list.length ? renderCollection(list, false) : '<div class="empty">No matching installed apps.</div>'}
    `;
  } else if (currentView === 'updates') {
    renderSubbar([], false);
    content.innerHTML = `
      <div class="panel" id="app-updates-panel"></div>
      <div class="panel" id="ota-panel"></div>
    `;
    syncAppUpdatesPanel();
    syncOtaPanel();
  } else if (currentView === 'repos') {
    renderSubbar([], false);
    content.innerHTML = '<div class="empty">Loading repositories...</div>';
    fetch('/api/repos', { cache: 'no-store' }).then(r => r.json()).then(data => {
      if (currentView !== 'repos' || detailRoute) return;
      content.innerHTML = `
        <div class="panel">
          <h2 style="margin:0 0 10px 0;font-weight:500;">APT Repositories</h2>
          <div style="display:flex;gap:8px;flex-wrap:wrap;margin-bottom:14px;">
            <input id="apt-name" placeholder="Name (e.g. myrepo)" style="padding:8px;border:1px solid #DADCE0;width:150px;">
            <input id="apt-line" placeholder="deb https://example.com/debian bookworm main" style="padding:8px;border:1px solid #DADCE0;flex:1;min-width:260px;">
            <input id="apt-key" placeholder="Optional GPG Key URL (.gpg/.asc)" style="padding:8px;border:1px solid #DADCE0;width:240px;">
            <button class="btn btn-play" onclick="addAptRepo()">Add APT Repo</button>
          </div>
          ${(data.apt || []).map((r, idx) => `
            <div class="pkg-row" style="flex-direction:column;align-items:stretch;gap:8px;">
              <div style="display:flex;align-items:center;justify-content:space-between;gap:10px;">
                <div style="min-width:0;">
                  <b>${esc(r.file)}</b>
                  <div style="font-size:11px;color:#5F6368;font-family:monospace;word-break:break-all;">${esc(r.preview)}</div>
                </div>
                <div style="display:flex;gap:6px;flex-shrink:0;">
                  ${r.removable ? `<button class="btn btn-flat" onclick="toggleEditApt(${idx})">Edit</button><button class="btn btn-danger" onclick="removeAptRepo('${esc(r.file)}')">Remove</button>` : '<span style="font-size:11px;color:#5F6368;">Core</span>'}
                </div>
              </div>
              ${r.removable ? `
                <div id="edit-apt-${idx}" style="display:none;gap:8px;flex-direction:column;">
                  <textarea id="edit-apt-txt-${idx}" rows="3" style="width:100%;font-family:monospace;font-size:12px;padding:8px;border:1px solid #DADCE0;">${esc(r.content || r.preview)}</textarea>
                  <div style="display:flex;gap:8px;justify-content:flex-end;">
                    <button class="btn btn-flat" onclick="toggleEditApt(${idx})">Cancel</button>
                    <button class="btn btn-play" onclick="saveAptRepo('${esc(r.file)}', ${idx})">Save &amp; Update</button>
                  </div>
                </div>` : ''}
            </div>
          `).join('')}
        </div>
        <div class="panel">
          <h2 style="margin:0 0 10px 0;font-weight:500;">Flatpak Remotes</h2>
          <div style="display:flex;gap:8px;flex-wrap:wrap;margin-bottom:14px;">
            <input id="fp-name" placeholder="Name (e.g. flathub)" style="padding:8px;border:1px solid #DADCE0;width:160px;">
            <input id="fp-url" placeholder="https://dl.flathub.org/repo/flathub.flatpakrepo" style="padding:8px;border:1px solid #DADCE0;flex:1;min-width:280px;">
            <button class="btn btn-play" onclick="addFlatpakRemote()">Add Remote</button>
          </div>
          ${(data.flatpak || []).length ? data.flatpak.map((r, idx) => `
            <div class="pkg-row" style="flex-direction:column;align-items:stretch;gap:8px;">
              <div style="display:flex;align-items:center;justify-content:space-between;gap:10px;">
                <div><b>${esc(r.name)}</b> <span class="sp-pill">${esc(r.scope)}</span><div style="font-size:11px;color:#5F6368;">${esc(r.url)}</div></div>
                <div style="display:flex;gap:6px;flex-shrink:0;">
                  <button class="btn btn-flat" onclick="toggleEditFp(${idx})">Edit</button>
                  <button class="btn btn-danger" onclick="removeFlatpakRemote('${esc(r.name)}','${esc(r.flag)}')">Remove</button>
                </div>
              </div>
              <div id="edit-fp-${idx}" style="display:none;gap:8px;align-items:center;">
                <input id="edit-fp-url-${idx}" value="${esc(r.url)}" style="flex:1;padding:7px;border:1px solid #DADCE0;font-size:12px;">
                <button class="btn btn-flat" onclick="toggleEditFp(${idx})">Cancel</button>
                <button class="btn btn-play" onclick="saveFlatpakRemote('${esc(r.name)}','${esc(r.flag)}',${idx})">Save</button>
              </div>
            </div>
          `).join('') : '<div style="font-size:13px;color:#5F6368;">No Flatpak remotes configured yet.</div>'}
        </div>
      `;
    }).catch(() => {
      content.innerHTML = '<div class="empty">Failed to load repositories.</div>';
    });
  }

  syncInlineProgressBars();
}

// [B7.4] JS DETAIL PAGE, INLINE PROGRESS, REPO ACTIONS & OTA POLLING
function appTile(app) {
  return `
    <div class="card-wrap">
      <div class="card">
        <div class="card-click" onclick="openAppPage('${esc(app.id)}')">
          <div class="card-icon-wrap"><img class="card-icon" loading="lazy" src="${bustIcon('/api/icon/' + encodeURIComponent(app.id))}" alt=""></div>
          <div class="card-title" title="${esc(app.name)}">${esc(app.name)}</div>
          <div class="card-meta">${esc(app.category)}</div>
        </div>
        <div class="card-actions">
          <button class="btn btn-play btn-flex" data-action-app="${esc(app.id)}" data-orig-label="Open" onclick="launchApp('${esc(app.id)}')">Open</button>
          <button class="btn btn-flat" onclick="pinApp(${app.port}, '${esc(app.id)}')">Pin</button>
        </div>
      </div>
      ${appProgressSlotHTML('', app.id)}
    </div>
  `;
}

function appListRow(app) {
  return `
    <div class="list-row-wrap">
      <div class="list-row">
        <div class="row-click" onclick="openAppPage('${esc(app.id)}')">
          <img class="row-icon" loading="lazy" src="${bustIcon('/api/icon/' + encodeURIComponent(app.id))}" alt="">
          <div class="row-info">
            <div class="row-title">${esc(app.name)}</div>
            <div class="row-meta">${esc(app.category)}</div>
            <div class="row-desc">${esc(app.comment || app.binary)}</div>
          </div>
        </div>
        <div class="row-actions">
          <button class="btn btn-flat" onclick="pinApp(${app.port}, '${esc(app.id)}')">Pin</button>
          <button class="btn btn-play" data-action-app="${esc(app.id)}" data-orig-label="Open" onclick="launchApp('${esc(app.id)}')">Open</button>
        </div>
      </div>
      ${appProgressSlotHTML('', app.id)}
    </div>
  `;
}

function storeTile(pkg) {
  const title = pkg.title || pkg.name;
  const rawIcon = pkg.installed_id ? `/api/icon/${encodeURIComponent(pkg.installed_id)}` : `/api/pkg-icon/${encodeURIComponent(pkg.name)}`;
  const iconSrc = bustIcon(rawIcon);
  const clickFn = pkg.installed_id ? `openAppPage('${esc(pkg.installed_id)}')` : `openPkgPage('${esc(pkg.name)}')`;
  const btnHtml = pkg.installed_id
    ? `<button class="btn btn-play btn-flex" data-action-pkg="${esc(pkg.name)}" data-action-app="${esc(pkg.installed_id)}" data-orig-label="Open" onclick="launchApp('${esc(pkg.installed_id)}')">Open</button>`
    : (pkg.installed ? `<button class="btn btn-flat btn-flex" data-action-pkg="${esc(pkg.name)}" data-orig-label="Installed" onclick="${clickFn}">Installed</button>`
                     : `<button class="btn btn-play btn-flex" data-action-pkg="${esc(pkg.name)}" data-orig-label="Install" onclick="installPkg('${esc(pkg.name)}')">Install</button>`);
  return `
    <div class="card-wrap">
      <div class="card">
        <div class="card-click" onclick="${clickFn}">
          <div class="card-icon-wrap"><img class="card-icon" loading="lazy" src="${iconSrc}" alt=""></div>
          <div class="card-title" title="${esc(title)}">${esc(title)}</div>
          <div class="card-meta">${esc(pkg.cat || 'Debian Package')}</div>
        </div>
        <div class="card-actions">${btnHtml}</div>
      </div>
      ${appProgressSlotHTML(pkg.name, pkg.installed_id || '')}
    </div>
  `;
}

function storeListRow(pkg) {
  const title = pkg.title || pkg.name;
  const rawIcon = pkg.installed_id ? `/api/icon/${encodeURIComponent(pkg.installed_id)}` : `/api/pkg-icon/${encodeURIComponent(pkg.name)}`;
  const iconSrc = bustIcon(rawIcon);
  const clickFn = pkg.installed_id ? `openAppPage('${esc(pkg.installed_id)}')` : `openPkgPage('${esc(pkg.name)}')`;
  const btnHtml = pkg.installed_id
    ? `<button class="btn btn-play" data-action-pkg="${esc(pkg.name)}" data-action-app="${esc(pkg.installed_id)}" data-orig-label="Open" onclick="launchApp('${esc(pkg.installed_id)}')">Open</button>`
    : (pkg.installed ? `<button class="btn btn-flat" data-action-pkg="${esc(pkg.name)}" data-orig-label="Installed" onclick="${clickFn}">Installed</button>`
                     : `<button class="btn btn-play" data-action-pkg="${esc(pkg.name)}" data-orig-label="Install" onclick="installPkg('${esc(pkg.name)}')">Install</button>`);
  return `
    <div class="list-row-wrap">
      <div class="list-row">
        <div class="row-click" onclick="${clickFn}">
          <img class="row-icon" loading="lazy" src="${iconSrc}" alt="">
          <div class="row-info">
            <div class="row-title">${esc(title)}</div>
            <div class="row-meta">${esc(pkg.cat || pkg.name)}</div>
            <div class="row-desc">${esc(pkg.desc || 'Debian repository package')}</div>
          </div>
        </div>
        <div class="row-actions">${btnHtml}</div>
      </div>
      ${appProgressSlotHTML(pkg.name, pkg.installed_id || '')}
    </div>
  `;
}

async function openStorePage(type, id) {
  document.getElementById('subbar').style.display = 'none';
  const content = document.getElementById('content');
  content.classList.add('detail-mode');
  content.innerHTML = '<div class="empty">Loading store page...</div>';

  const qs = type === 'app' ? ('app_id=' + encodeURIComponent(id)) : ('pkg=' + encodeURIComponent(id));
  const res = await fetch('/api/details?' + qs, { cache: 'no-store' });
  const d = await res.json();
  const detailIconUrl = bustIcon(d.icon_url);

  const tints = ['#1A73E8', '#174EA6', '#1967D2', '#185ABC', '#283593', '#0277BD'];
  let hash = 0;
  for (let i = 0; i < (d.title || '').length; i++) hash = (hash * 31 + d.title.charCodeAt(i)) | 0;
  const heroBg = tints[Math.abs(hash) % tints.length];

  const shortVer = (d.version || '—').split('-')[0].split(':').pop().slice(0, 12);
  const similar = (d.installed ? allApps.filter(a => !a.is_system && a.id !== d.app_id && a.category === d.category)
                               : uninstalledFeatured().filter(f => f.name !== d.package && f.cat === d.category)).slice(0, 4);

  let actionBtns = '';
  if (d.app_id) {
    actionBtns = `<button class="btn btn-outline btn-flex" data-action-pkg="${esc(d.package || '')}" data-action-app="${esc(d.app_id)}" data-orig-label="Uninstall" onclick="removeApp('${esc(d.app_id)}', '${esc(d.title)}')">Uninstall</button>
     <button class="btn btn-play btn-flex" onclick="launchApp('${esc(d.app_id)}')">Open</button>
     <button class="btn btn-flat" onclick="pinApp(${d.port}, '${esc(d.app_id)}')">Pin to Shelf</button>`;
  } else if (d.installed) {
    actionBtns = `<button class="btn btn-outline btn-flex" data-action-pkg="${esc(d.package || '')}" data-orig-label="Uninstall" onclick="removeApp('${esc(d.package)}', '${esc(d.title)}')">Uninstall</button>
     <button class="btn btn-flat btn-flex" disabled>Installed (CLI / Library)</button>`;
  } else {
    actionBtns = `<button class="btn btn-play btn-flex" data-action-pkg="${esc(d.package || '')}" data-orig-label="Install" onclick="installPkg('${esc(d.package)}')">Install</button>`;
  }

  const infoItems = [];
  if (d.package) infoItems.push(`<li>Package: <code>${esc(d.package)}</code> (${esc(d.arch)})</li>`);
  if (d.installed_size && d.installed_size !== '—') infoItems.push(`<li>Installed size: ${esc(d.installed_size)}</li>`);
  if (d.exec_cmd) infoItems.push(`<li>Launch command: <code>${esc(d.exec_cmd)}</code></li>`);
  if (d.homepage) infoItems.push(`<li>Homepage: <a href="${esc(d.homepage)}" target="_blank" style="color:#1967D2;">${esc(d.homepage)}</a></li>`);

  const extraDescParts = [];
  if (d.description) extraDescParts.push(d.description);
  if (d.depends) extraDescParts.push('\nDependencies:\n' + d.depends);
  const extraDesc = extraDescParts.join('\n').trim();

  content.innerHTML = `
    <div class="sp-wrap">
      <div class="sp-hero" style="background:${heroBg};">
        <div class="sp-hero-bg" id="sp-hero-bg" style="background-image:url('${detailIconUrl}');"></div>
        <div class="sp-nav">
          <button class="sp-circle-btn" onclick="goBackFromDetail()" title="Back">&#8592;</button>
          <button class="sp-circle-btn" onclick="document.getElementById('search-input').focus()" title="Search">&#128269;</button>
        </div>
        <img class="sp-hero-geo" src="${detailIconUrl}" alt="">
      </div>
      <div class="sp-head">
        <img class="sp-icon" src="${detailIconUrl}" alt="">
        <div style="min-width:0;flex:1;">
          <h1 class="sp-title">${esc(d.title)}</h1>
          <div class="sp-pub">${esc(d.publisher)}</div>
          <div class="sp-badge-line">
            <span class="sp-pill">${d.installed ? 'INSTALLED' : 'APT'}</span>
            <span>${esc(d.category)}</span>
            ${d.section ? `<span>&bull; ${esc(d.section)}</span>` : ''}
          </div>
        </div>
      </div>
      <div class="sp-actions">${actionBtns}</div>
      ${appProgressSlotHTML(d.package || '', d.app_id || '')}
      <div class="sp-divider"></div>
      <div class="sp-badges">
        <div><div class="sp-stat-circle">${esc(d.download_size)}</div><div class="sp-stat-label">${d.installed ? 'Disk / Pkg' : 'Download'}</div></div>
        <div><div class="sp-stat-circle oct">${esc(shortVer)}</div><div class="sp-stat-label">Version</div></div>
        <div><div class="sp-stat-circle solid">&#10003;</div><div class="sp-stat-label">${esc(d.category)}</div></div>
        <div><div class="sp-stat-circle solid" style="background:#4285F4;border-color:#4285F4;">${d.app_id ? 'SHF' : 'DEB'}</div><div class="sp-stat-label">${d.app_id ? 'Shelf Ready' : 'Debian Repo'}</div></div>
      </div>
      <div class="sp-divider"></div>
      <p class="sp-tagline">${esc(d.summary)}</p>
      <div class="sp-info-box">
        <div class="sp-info-title">Package Details</div>
        <ul class="sp-info-list">${infoItems.join('') || '<li>Managed by ChromiumOS Super</li>'}</ul>
      </div>
      ${extraDesc ? `
        <div class="sp-readmore-wrap">
          <button class="sp-readmore" id="sp-rm-btn" onclick="const b=document.getElementById('sp-full');b.classList.toggle('open');this.innerText=b.classList.contains('open')?'Show Less':'Read More'">Read More</button>
        </div>
        <div class="sp-full-desc" id="sp-full">${esc(extraDesc)}</div>
      ` : ''}
      <div class="sp-shots-sec" id="sp-shots-sec" style="display:none;"><div class="sp-shots" id="sp-shots"></div></div>
      ${similar.length ? `
        <div class="sp-similar">
          <div class="section-head"><h2 class="section-title">Similar in ${esc(d.category)}</h2></div>
          <div class="grid">${similar.map(item => d.installed ? appTile(item) : storeTile(item)).join('')}</div>
        </div>
      ` : ''}
    </div>
  `;

  syncInlineProgressBars();

  if (d.package) {
    try {
      const sres = await fetch('/api/screenshots/' + encodeURIComponent(d.package));
      const shots = await sres.json();
      if (Array.isArray(shots) && shots.length && detailRoute) {
        const sec = document.getElementById('sp-shots-sec');
        const box = document.getElementById('sp-shots');
        const bg = document.getElementById('sp-hero-bg');
        if (sec && box) {
          if (bg) bg.style.backgroundImage = `url('${shots[0].large}')`;
          box.innerHTML = shots.map(s => `<img class="sp-shot" loading="lazy" src="${esc(s.thumb)}" onclick="openLightbox('${esc(s.large)}')" alt="Screenshot">`).join('');
          sec.style.display = 'block';
        }
      }
    } catch (e) {}
  }
}

function openLightbox(url) { document.getElementById('lightbox-img').src = url; document.getElementById('lightbox').classList.add('open'); }
function launchApp(appId) { fetch('/api/exec/' + encodeURIComponent(appId)); }
function pinApp(port, appId) { window.open('http://127.0.0.1:' + port + '/pin?app=' + encodeURIComponent(appId), 'superos_pin_' + port); }

async function installPkg(pkg) {
  const res = await fetch('/api/install/' + encodeURIComponent(pkg), { cache: 'no-store' });
  const data = await res.json().catch(() => null);
  if (data && data.progress) {
    applyProgressSnapshot(data.progress);
  }
  pollProgress();
}

async function addAptRepo() {
  const body = {
    name: document.getElementById('apt-name').value,
    line: document.getElementById('apt-line').value,
    key_url: document.getElementById('apt-key').value
  };
  const res = await fetch('/api/repos/apt/add', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
  if (!res.ok) return alert((await res.json().catch(() => ({}))).error || 'Failed to add APT repo');
  pollProgress();
}

function toggleEditApt(idx) {
  const el = document.getElementById('edit-apt-' + idx);
  if (el) el.style.display = el.style.display === 'flex' ? 'none' : 'flex';
}

async function saveAptRepo(file, idx) {
  const content = document.getElementById('edit-apt-txt-' + idx).value;
  const res = await fetch('/api/repos/apt/edit', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ file, content }) });
  if (!res.ok) return alert((await res.json().catch(() => ({}))).error || 'Failed to save repo');
  pollProgress();
}

async function removeAptRepo(file) {
  if (!confirm('Remove ' + file + '?')) return;
  await fetch('/api/repos/apt/remove', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ file }) });
  pollProgress();
}

async function addFlatpakRemote() {
  const body = {
    name: document.getElementById('fp-name').value,
    url: document.getElementById('fp-url').value
  };
  const res = await fetch('/api/repos/flatpak/add', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
  if (!res.ok) return alert((await res.json().catch(() => ({}))).error || 'Failed to add Flatpak remote');
  pollProgress();
}

function toggleEditFp(idx) {
  const el = document.getElementById('edit-fp-' + idx);
  if (el) el.style.display = el.style.display === 'flex' ? 'none' : 'flex';
}

async function saveFlatpakRemote(name, flag, idx) {
  const url = document.getElementById('edit-fp-url-' + idx).value;
  const res = await fetch('/api/repos/flatpak/edit', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ name, flag, url }) });
  if (!res.ok) return alert((await res.json().catch(() => ({}))).error || 'Failed to update remote');
  pollProgress();
}

async function removeFlatpakRemote(name, flag) {
  if (!confirm('Remove Flatpak remote ' + name + '?')) return;
  await fetch('/api/repos/flatpak/remove', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ name, flag }) });
  pollProgress();
}

async function removeApp(appId, name) {
  if (!confirm('Uninstall ' + name + '?')) return;
  const res = await fetch('/api/remove/' + encodeURIComponent(appId), { cache: 'no-store' });
  const data = await res.json().catch(() => null);
  if (data && data.progress) {
    applyProgressSnapshot(data.progress);
  }
  pollProgress();
}

async function runUpdateAll() {
  const res = await fetch('/api/update', { cache: 'no-store' });
  const data = await res.json().catch(() => null);
  if (data && data.progress) {
    applyProgressSnapshot(data.progress);
  }
  pollProgress();
}

function toggleLogs() {
  const el = document.getElementById('t-logs');
  el.style.display = el.style.display === 'block' ? 'none' : 'block';
}

function openTaskDetails(ev) {
  if (ev) ev.stopPropagation();
  taskBoxPinnedOpen = true;
  const box = document.getElementById('task-box');
  const logs = document.getElementById('t-logs');
  box.style.display = 'block';
  logs.style.display = 'block';
  if (currentProgress) updateTaskBoxContents(currentProgress);
}

function hideTaskBox() {
  taskBoxPinnedOpen = false;
  if (currentProgress && currentProgress.last_done_status === 'error') {
    dismissedErrorSeq = currentProgress.completed_seq || 0;
  }
  document.getElementById('task-box').style.display = 'none';
  syncInlineProgressBars();
}

function getBlockTaskState(pkg, appId) {
  const d = currentProgress;
  if (!d) return null;

  const matchesActive = !d.done && (
    (pkg && d.pkg && d.pkg === pkg) ||
    (appId && d.app_id && d.app_id === appId)
  );
  if (matchesActive) {
    const pctNum = parseFloat(String(d.pct || '0').replace('%', '')) || 0;
    const verb = d.action === 'remove' ? 'Uninstalling…' : 'Installing…';
    return {
      state: 'running',
      label: verb,
      pctText: pctNum > 2 ? `${Math.round(pctNum)}%` : '',
      pctNum: pctNum,
      indet: pctNum <= 2,
      action: d.action || 'install',
    };
  }

  const qItem = (d.queued_items || []).find(q =>
    (pkg && q.pkg && q.pkg === pkg) ||
    (appId && q.app_id && q.app_id === appId)
  );
  if (qItem) {
    return {
      state: 'queued',
      label: qItem.action === 'remove' ? 'Queued for uninstall…' : 'Queued…',
      pctText: '',
      pctNum: 0,
      indet: true,
      action: qItem.action || 'install',
    };
  }

  const matchesRecentError = d.done &&
    d.last_done_status === 'error' &&
    (d.completed_seq || 0) !== dismissedErrorSeq &&
    (
      (pkg && d.last_done_pkg && d.last_done_pkg === pkg) ||
      (appId && d.last_done_app_id && d.last_done_app_id === appId)
    );
  if (matchesRecentError) {
    return {
      state: 'error',
      label: d.last_done_action === 'remove' ? 'Uninstall failed' : 'Install failed',
      pctText: 'Error',
      pctNum: 100,
      indet: false,
      action: d.last_done_action || 'install',
    };
  }

  return null;
}

function syncInlineProgressBars() {
  document.querySelectorAll('.app-prog-under').forEach(slot => {
    const pkg = slot.getAttribute('data-prog-pkg') || '';
    const appId = slot.getAttribute('data-prog-app') || '';
    const st = getBlockTaskState(pkg, appId);

    if (!st) {
      slot.classList.remove('active', 'error');
      return;
    }

    slot.classList.add('active');
    slot.classList.toggle('error', st.state === 'error');
    const lbl = slot.querySelector('.app-prog-label');
    const pct = slot.querySelector('.app-prog-pct');
    const fill = slot.querySelector('.app-prog-fill');
    if (lbl) lbl.textContent = st.label;
    if (pct) pct.textContent = st.pctText;
    if (fill) {
      if (st.indet) {
        fill.classList.add('indet');
        fill.style.width = '';
      } else {
        fill.classList.remove('indet');
        fill.style.width = Math.min(100, Math.max(0, st.pctNum)).toFixed(1) + '%';
      }
    }
  });

  document.querySelectorAll('button[data-action-pkg], button[data-action-app]').forEach(btn => {
    const pkg = btn.getAttribute('data-action-pkg') || '';
    const appId = btn.getAttribute('data-action-app') || '';
    const orig = btn.getAttribute('data-orig-label') || btn.textContent;
    const st = getBlockTaskState(pkg, appId);

    if (st && (st.state === 'running' || st.state === 'queued')) {
      btn.disabled = true;
      if (st.state === 'queued') {
        btn.textContent = 'Queued';
      } else {
        btn.textContent = st.action === 'remove' ? 'Removing…' : 'Installing…';
      }
    } else {
      btn.disabled = false;
      btn.textContent = orig;
    }
  });
}

function updateTaskBoxContents(data) {
  const box = document.getElementById('task-box');
  const pct = data.done ? (data.status === 'error' ? 'Failed' : 'Done') : (data.pct || '0%');
  document.getElementById('t-title').innerText = data.task || data.last_done_task || 'Working...';
  document.getElementById('t-pct').innerText = pct;
  document.getElementById('t-fill').style.width = data.done ? '100%' : (data.pct || '0%');
  document.getElementById('t-queue').innerText = (!data.done && data.queued && data.queued.length)
    ? ('Queued: ' + data.queued.join(', '))
    : (data.done ? (data.status === 'error' ? 'Task failed — see log below.' : 'Completed successfully.') : 'Running via APT...');
  box.classList.toggle('error', data.status === 'error');
  const logs = document.getElementById('t-logs');
  logs.innerText = (data.logs || []).join('\n');
  logs.scrollTop = logs.scrollHeight;
}

function applyProgressSnapshot(data) {
  currentProgress = data;
  const seq = Number(data.completed_seq || 0);
  const completedNow = (seenCompletedSeq !== null && seq > seenCompletedSeq);
  if (seenCompletedSeq === null) {
    seenCompletedSeq = seq;
  } else if (completedNow) {
    seenCompletedSeq = seq;
  }

  // Relocated progress bars: app install/remove bars render inline under each app block;
  // Debian system updates render inline inside the Updates panel.
  // Keep floating #task-box strictly for repo operations or when manually expanded via Details.
  const isRepoTask = (!data.done && data.action === 'repo') ||
                     (data.done && data.last_done_action === 'repo' && completedNow);
  const box = document.getElementById('task-box');
  if (isRepoTask || taskBoxPinnedOpen) {
    box.style.display = 'block';
    updateTaskBoxContents(data);
    if (isRepoTask && data.done && !taskBoxPinnedOpen && data.status !== 'error') {
      setTimeout(() => { if (!taskBoxPinnedOpen && currentProgress && currentProgress.done) box.style.display = 'none'; }, 2500);
    }
  } else if (box.style.display === 'block' && !taskBoxPinnedOpen) {
    box.style.display = 'none';
  }

  syncInlineProgressBars();
  if (currentView === 'updates' && !detailRoute) {
    syncAppUpdatesPanel();
  }

  return completedNow;
}

async function pollProgress() {
  try {
    const res = await fetch('/api/progress', { cache: 'no-store' });
    if (!res.ok) return;
    const data = await res.json();
    const completedNow = applyProgressSnapshot(data);
    if (completedNow) {
      await refreshAllData();
    }
  } catch (e) {}
}

function syncAppUpdatesPanel() {
  const el = document.getElementById('app-updates-panel');
  if (!el) return;

  const d = currentProgress || { done: true, status: 'idle', pct: '0%', pkg: '', action: '', logs: [] };
  const isSysUpdating = !d.done && d.pkg === '__system_update__';
  const showSysBar = isSysUpdating || (d.done && d.last_done_pkg === '__system_update__' && (d.last_done_status === 'ok' || d.last_done_status === 'error'));
  const pctNum = isSysUpdating ? (parseFloat(String(d.pct || '0').replace('%', '')) || 0) : 100;

  let pillCls = 'ok', pillTxt = 'UP TO DATE';
  if (appUpdatesChecking) { pillCls = 'avail'; pillTxt = 'CHECKING…'; }
  else if (isSysUpdating) { pillCls = 'run'; pillTxt = 'UPDATING'; }
  else if (appUpdatesError) { pillCls = 'err'; pillTxt = 'CHECK WARNING'; }
  else if (upgradable.length > 0) { pillCls = 'avail'; pillTxt = `${upgradable.length} AVAILABLE`; }

  const fillCls = isSysUpdating ? 'running' : (d.last_done_status === 'error' ? 'error' : 'ok');
  const busy = appUpdatesChecking || isSysUpdating;
  const lastLog = (d.logs && d.logs.length) ? d.logs[d.logs.length - 1] : '';

  el.innerHTML = `
    <div class="ota-head">
      <div>
        <h2 style="margin:0 0 4px 0;font-weight:500;">Debian App &amp; System Updates <span class="ota-pill ${pillCls}">${pillTxt}</span></h2>
        <div style="font-size:13px;color:#5F6368;">
          ${appUpdatesChecking ? 'Checking Debian repositories for package updates…' : `${upgradable.length} package update(s) available`}
          ${appUpdatesLastChecked && !appUpdatesChecking ? ` &bull; Checked at ${esc(appUpdatesLastChecked)}` : ''}
        </div>
      </div>
      <div style="display:flex;gap:8px;flex-wrap:wrap;">
        <button class="btn btn-flat" ${busy ? 'disabled' : ''} onclick="checkAppUpdates()">${appUpdatesChecking ? '<span class="ota-spin"></span>Checking…' : 'Check Again'}</button>
        <button class="btn btn-play" ${busy ? 'disabled' : ''} onclick="runUpdateAll()">${isSysUpdating ? '<span class="ota-spin"></span>Updating…' : 'Update All'}</button>
      </div>
    </div>

    ${appUpdatesChecking ? `
      <div class="ota-checking-bar">
        Refreshing Debian package lists &amp; checking for app updates…
        <div class="ota-indet-track"><div class="ota-indet-fill"></div></div>
      </div>
    ` : ''}

    ${appUpdatesError ? `<div style="margin-top:10px;font-size:12px;color:#C5221F;">${esc(appUpdatesError)}</div>` : ''}

    ${showSysBar ? `
      <div style="margin-top:14px;">
        <div class="ota-track"><div class="ota-fill ${fillCls}" style="width:${Math.min(100, Math.max(0, pctNum)).toFixed(1)}%;"></div></div>
        <div class="ota-meta-row">
          <span style="min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">${esc(isSysUpdating ? (lastLog || 'Upgrading Debian packages…') : (d.last_done_status === 'error' ? 'System update failed — see details' : 'Debian packages updated successfully.'))}</span>
          <div style="display:flex;align-items:center;gap:8px;flex-shrink:0;">
            <b>${pctNum.toFixed(0)}%</b>
            <button class="btn btn-flat" style="padding:3px 8px;font-size:10px;" onclick="toggleAppUpdateLogs()">${appUpdateLogsOpen ? 'Hide Log' : 'Details'}</button>
          </div>
        </div>
        <div class="ota-log ${appUpdateLogsOpen ? 'open' : ''}" id="app-update-log-box">${esc((d.logs || []).join('\n'))}</div>
      </div>
    ` : ''}

    ${upgradable.length
      ? `<div style="margin-top:16px;">${upgradable.map(u => `<div class="pkg-row"><b>${esc(u.name)}</b><span style="color:#5F6368;font-family:monospace;">${esc(u.version)}</span></div>`).join('')}</div>`
      : (!appUpdatesChecking ? '<div style="margin-top:16px;color:#1A73E8;font-size:13px;">All installed Debian packages are up to date.</div>' : '')
    }
  `;

  if (appUpdateLogsOpen) {
    const lb = document.getElementById('app-update-log-box');
    if (lb) lb.scrollTop = lb.scrollHeight;
  }
}

function toggleAppUpdateLogs() { appUpdateLogsOpen = !appUpdateLogsOpen; syncAppUpdatesPanel(); }

function fmtSize(b) {
  if (!b) return '';
  if (b >= 1048576) return (b / 1048576).toFixed(1) + ' MB';
  return Math.max(1, Math.round(b / 1024)) + ' KB';
}

function syncOtaPanel() {
  const el = document.getElementById('ota-panel');
  if (!el) return;

  const info = otaInfo || { installed: hostVersion, latest: '', update_available: false, asset_size: 0, published_at: '', notes: '', error: '' };
  const st = otaState;
  const labels = ['Check', 'Download', 'Validate', 'Install', 'Finalize'];

  let pillCls = '', pillTxt = 'CHECKING…';
  if (otaChecking) { pillCls = 'avail'; pillTxt = 'CHECKING…'; }
  else if (st.running) { pillCls = 'run'; pillTxt = 'UPDATING'; }
  else if (st.status === 'error') { pillCls = 'err'; pillTxt = 'FAILED'; }
  else if (st.reboot_required) { pillCls = 'ok'; pillTxt = 'REBOOT READY'; }
  else if (info.error) { pillCls = 'err'; pillTxt = 'OFFLINE'; }
  else if (info.update_available) { pillCls = 'avail'; pillTxt = 'UPDATE AVAILABLE'; }
  else if (info.latest) { pillCls = 'ok'; pillTxt = 'UP TO DATE'; }

  const fillCls = st.running ? 'running' : (st.status === 'ok' || st.status === 'uptodate' ? 'ok' : (st.status === 'error' ? 'error' : ''));
  const showBar = st.running || st.status !== 'idle';
  const pubDate = info.published_at ? info.published_at.slice(0, 10) : '';
  const sizeTxt = fmtSize(info.asset_size);

  const stepsHtml = labels.map((lbl, idx) => {
    const n = idx + 1;
    let cls = '';
    if (st.status === 'error' && st.stage === n) cls = 'err';
    else if (st.stage > n || (st.done && (st.status === 'ok' || st.status === 'uptodate') && st.stage >= n)) cls = 'done';
    else if (st.running && st.stage === n) cls = 'active';
    const mark = cls === 'done' ? '&#10003;' : (cls === 'err' ? '!' : n);
    return `<div class="ota-step ${cls}"><div class="ota-dot">${mark}</div>${lbl}</div>`;
  }).join('');

  const busy = st.running || otaChecking;

  el.innerHTML = `
    <div class="ota-head">
      <div>
        <h3 style="margin:0;font-weight:500;">ChromiumOS Super Host OTA <span class="ota-pill ${pillCls}">${pillTxt}</span></h3>
        <div style="font-size:12px;color:#5F6368;margin-top:3px;">Updates Upstart services, host commands, and wrapper tools without touching Debian apps or files</div>
      </div>
      <div style="display:flex;gap:8px;flex-wrap:wrap;">
        <button class="btn btn-flat" ${busy ? 'disabled' : ''} onclick="refreshOta(true)">${otaChecking ? '<span class="ota-spin"></span>Checking…' : 'Check'}</button>
        ${info.update_available
          ? `<button class="btn btn-play" ${busy ? 'disabled' : ''} onclick="runOta(false)">Update to ${esc(info.latest)}</button>`
          : `<button class="btn btn-outline" ${busy ? 'disabled' : ''} onclick="runOta(true)">Reinstall Host</button>`
        }
        ${st.reboot_required ? `<button class="btn btn-play" onclick="rebootHost()">Reboot Now</button>` : ''}
      </div>
    </div>

    ${otaChecking ? `
      <div class="ota-checking-bar">
        Getting latest release info from GitHub…
        <div class="ota-indet-track"><div class="ota-indet-fill"></div></div>
      </div>
    ` : ''}

    <div class="ota-vers">
      <span>Installed: <b>${esc(info.installed || hostVersion)}</b></span>
      <span>Latest on GitHub: <b>${esc(info.latest || (otaChecking ? 'Checking…' : '—'))}</b></span>
      ${sizeTxt ? `<span>Bundle: <b>${sizeTxt}</b></span>` : ''}
      ${pubDate ? `<span>Published: <b>${pubDate}</b></span>` : ''}
      ${otaLastChecked && !otaChecking ? `<span class="ota-checked-ts">Checked at ${esc(otaLastChecked)}</span>` : ''}
    </div>

    ${info.error ? `<div style="font-size:12px;color:#C5221F;margin-bottom:8px;">GitHub check error: ${esc(info.error)}</div>` : ''}
    ${info.notes ? `<div class="ota-notes">${esc(info.notes)}</div>` : ''}

    ${showBar ? `
      <div class="ota-steps">${stepsHtml}</div>
      <div class="ota-track"><div class="ota-fill ${fillCls}" style="width:${Math.min(100, Math.max(0, Number(st.pct) || 0)).toFixed(1)}%;"></div></div>
      <div class="ota-meta-row">
        <span>${esc(st.stage_label || '')}</span>
        <div style="display:flex;align-items:center;gap:8px;">
          <b>${(Number(st.pct) || 0).toFixed(0)}%</b>
          ${st.reboot_required ? `<button class="btn btn-flat" style="padding:3px 8px;font-size:10px;" onclick="restartStoreApi()">Restart Store</button>` : ''}
          <button class="btn btn-flat" style="padding:3px 8px;font-size:10px;" onclick="toggleOtaLogs()">${otaLogsOpen ? 'Hide Log' : 'Details'}</button>
        </div>
      </div>
      <div class="ota-log ${otaLogsOpen ? 'open' : ''}" id="ota-log-box">${esc((st.logs || []).join('\n'))}</div>
    ` : ''}
  `;

  if (otaLogsOpen) {
    const lb = document.getElementById('ota-log-box');
    if (lb) lb.scrollTop = lb.scrollHeight;
  }
}

function toggleOtaLogs() { otaLogsOpen = !otaLogsOpen; syncOtaPanel(); }

async function runOta(force=false) {
  if (force && !confirm('Reinstall the current host OTA bundle from GitHub?')) return;
  const res = await fetch('/api/ota/update' + (force ? '?force=1' : ''), { method: 'POST' });
  if (!res.ok) return;
  otaState.running = true;
  otaState.done = false;
  otaState.status = 'running';
  syncOtaPanel();
  pollOta();
}

async function pollOta() {
  try {
    const wasRunning = otaState.running;
    const res = await fetch('/api/ota/status', { cache: 'no-store' });
    otaState = await res.json();
    if (currentView === 'updates' && !detailRoute) syncOtaPanel();
    if (wasRunning && !otaState.running) {
      if (otaState.status === 'error') otaLogsOpen = true;
      await refreshOta(true);
    }
  } catch (e) {}
}

async function restartStoreApi() {
  await fetch('/api/ota/restart-api', { method: 'POST' });
  const el = document.getElementById('ota-panel');
  if (el) el.insertAdjacentHTML('beforeend', '<div style="margin-top:8px;font-size:12px;color:#1A73E8;">Restarting Store service… reloading in 2s.</div>');
  setTimeout(() => location.reload(), 2200);
}

async function rebootHost() {
  if (!confirm('Reboot ChromiumOS Super now to apply updated Upstart services?')) return;
  await fetch('/api/ota/reboot', { method: 'POST' });
  document.body.innerHTML = '<div style="display:flex;align-items:center;justify-content:center;height:100vh;font-family:Roboto,sans-serif;background:#F1F3F4;color:#202124;"><h2>Rebooting ChromiumOS Super…</h2></div>';
}

setInterval(pollProgress, 750);
setInterval(() => { if (otaState.running || (currentView === 'updates' && !detailRoute)) pollOta(); }, 800);
init();
</script>
</body>
</html>
"""


def build_pin_page(title, manifest_url, icon_url, accent="#1A73E8", subtitle="Add this app natively to your ChromeOS Shelf and App Launcher."):
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>Pin {title} — ChromiumOS Super</title>
<link rel="icon" type="image/png" href="{icon_url}">
<link rel="manifest" href="{manifest_url}">
<meta name="theme-color" content="{accent}">
<style>
  body {{ margin:0; background:#F1F3F4; color:#202124; font-family:Roboto,Arial,sans-serif; display:flex; align-items:center; justify-content:center; min-height:100vh; }}
  .card {{ background:#fff; padding:34px 30px; border-radius:2px; box-shadow:0 2px 10px rgba(0,0,0,0.16); text-align:center; width:380px; max-width:90vw; border-top:4px solid {accent}; }}
  img {{ width:84px; height:84px; object-fit:contain; margin-bottom:14px; }}
  h2 {{ margin:0 0 8px 0; font-weight:500; }}
  p {{ margin:0 0 20px 0; font-size:13px; color:#5F6368; line-height:1.5; }}
  button {{ background:{accent}; color:#fff; border:none; border-radius:2px; padding:12px 24px; font-size:13px; font-weight:600; text-transform:uppercase; cursor:pointer; display:none; }}
  .hint {{ font-size:12px; color:#1967D2; background:#E8F0FE; padding:10px; border-radius:2px; display:none; margin-top:14px; }}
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
    e.preventDefault(); deferredPrompt = e; btn.style.display = 'inline-block'; hint.style.display = 'none';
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
  body {{ margin:0; background:#F1F3F4; color:#3C4043; font-family:Roboto,Arial,sans-serif; display:flex; align-items:center; justify-content:center; height:100vh; text-align:center; }}
  button {{ background:#1A73E8; color:#fff; border:none; border-radius:2px; padding:10px 18px; font-weight:600; cursor:pointer; margin:6px; }}
</style></head>
<body>
  <div>
    <h3>Launched {app['name']}</h3>
    <p style="font-size:13px;color:#5F6368;">You can close this window if it stays open.</p>
    <button onclick="window.close()">Close</button>
  </div>
<script>setTimeout(() => window.close(), 150);</script>
</body></html>"""


# ==============================================================================
# [B8.0] HTTP REQUEST HANDLER
# ==============================================================================
class HubHandler(http.server.BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        pass

    def _send(self, code, content_type, body, cors=True, cache="no-cache"):
        if isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", cache)
        if cors:
            self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(body)

    # --- [B8.1] POST ROUTES (OTA & REPOS) ---
    def do_POST(self):
        parsed = urllib.parse.urlparse(self.path)
        qs = urllib.parse.parse_qs(parsed.query)

        content_len = int(self.headers.get("Content-Length", "0") or 0)
        body_json = {}
        if content_len > 0:
            try:
                body_json = json.loads(self.rfile.read(content_len).decode("utf-8", errors="ignore"))
            except Exception:
                pass

        if parsed.path == "/api/ota/update":
            force = qs.get("force", ["0"])[0] in ("1", "true", "yes")
            started = start_ota_update(force=force)
            self._send(200 if started else 409, "application/json", json.dumps({"started": started}))
            return

        if parsed.path == "/api/ota/restart-api":
            subprocess.Popen(
                ["sudo", "chroot", "/proc/1/root", "/bin/sh", "-c", "sleep 0.5; restart superos-api"],
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True,
            )
            self._send(200, "application/json", json.dumps({"ok": True}))
            return

        if parsed.path == "/api/ota/reboot":
            subprocess.Popen(
                ["sudo", "chroot", "/proc/1/root", "/bin/sh", "-c", "sleep 1; /sbin/reboot"],
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True,
            )
            self._send(200, "application/json", json.dumps({"ok": True}))
            return

        if parsed.path == "/api/repos/apt/add":
            name = re.sub(r"[^a-zA-Z0-9_-]", "", str(body_json.get("name", "")).strip())
            line = str(body_json.get("line", "")).strip()
            key_url = str(body_json.get("key_url", "")).strip()
            if not name or not line.startswith("deb "):
                self._send(400, "application/json", json.dumps({"error": "Provide a repo name and a valid 'deb ...' line."}))
                return
            cmds = ["mkdir -p /etc/apt/keyrings"]
            if key_url.startswith("http"):
                keyring = f"/etc/apt/keyrings/{name}.gpg"
                cmds.append(f"curl -fsSL {shlex.quote(key_url)} | gpg --dearmor --yes -o {shlex.quote(keyring)}")
                if "signed-by=" not in line:
                    line = line.replace("deb ", f"deb [signed-by={keyring}] ", 1)
            list_path = f"/etc/apt/sources.list.d/{name}.list"
            cmds.append(f"printf '%s\\n' {shlex.quote(line)} > {shlex.quote(list_path)}")
            steps = [
                (["sudo", "/bin/sh", "-c", " && ".join(cmds)], 5.0, 35.0),
                (["sudo", "env", "DEBIAN_FRONTEND=noninteractive", "apt-get", "update", "-y"], 35.0, 99.0),
            ]
            queue_apt_task(f"Adding APT repo: {name}", f"repo:{name}", steps, action="repo")
            self._send(200, "application/json", json.dumps({"ok": True}))
            return

        if parsed.path == "/api/repos/apt/edit":
            fname = os.path.basename(str(body_json.get("file", "")).strip())
            content = str(body_json.get("content", "")).strip()
            if not fname or not (fname.endswith(".list") or fname.endswith(".sources")) or not content:
                self._send(400, "application/json", json.dumps({"error": "Invalid source file or empty content."}))
                return
            list_path = f"/etc/apt/sources.list.d/{fname}"
            steps = [
                (["sudo", "/bin/sh", "-c", f"printf '%s\\n' {shlex.quote(content)} > {shlex.quote(list_path)}"], 5.0, 30.0),
                (["sudo", "env", "DEBIAN_FRONTEND=noninteractive", "apt-get", "update", "-y"], 30.0, 99.0),
            ]
            queue_apt_task(f"Updating APT repo: {fname}", f"editrepo:{fname}", steps, action="repo")
            self._send(200, "application/json", json.dumps({"ok": True}))
            return

        if parsed.path == "/api/repos/apt/remove":
            fname = os.path.basename(str(body_json.get("file", "")).strip())
            if not fname or not (fname.endswith(".list") or fname.endswith(".sources")):
                self._send(400, "application/json", json.dumps({"error": "Invalid source file."}))
                return
            steps = [
                (["sudo", "rm", "-f", f"/etc/apt/sources.list.d/{fname}"], 5.0, 30.0),
                (["sudo", "env", "DEBIAN_FRONTEND=noninteractive", "apt-get", "update", "-y"], 30.0, 99.0),
            ]
            queue_apt_task(f"Removing APT repo: {fname}", f"rmrepo:{fname}", steps, action="repo")
            self._send(200, "application/json", json.dumps({"ok": True}))
            return

        if parsed.path == "/api/repos/flatpak/add":
            name = re.sub(r"[^a-zA-Z0-9_-]", "", str(body_json.get("name", "")).strip())
            url = str(body_json.get("url", "")).strip()
            if not name or not url.startswith("http") or not shutil.which("flatpak"):
                self._send(400, "application/json", json.dumps({"error": "Provide a name, valid .flatpakrepo URL, and ensure flatpak is installed."}))
                return
            steps = [
                (["sudo", "flatpak", "remote-add", "--if-not-exists", "--system", name, url], 5.0, 50.0),
                (["flatpak", "remote-add", "--if-not-exists", "--user", name, url], 50.0, 99.0),
            ]
            queue_apt_task(f"Adding Flatpak remote: {name}", f"fp:{name}", steps, action="repo")
            self._send(200, "application/json", json.dumps({"ok": True}))
            return

        if parsed.path == "/api/repos/flatpak/edit":
            name = re.sub(r"[^a-zA-Z0-9_-]", "", str(body_json.get("name", "")).strip())
            flag = body_json.get("flag", "--system")
            url = str(body_json.get("url", "")).strip()
            if flag not in ("--system", "--user") or not name or not url.startswith("http"):
                self._send(400, "application/json", json.dumps({"error": "Provide a valid remote name and URL."}))
                return
            cmd = (["sudo"] if flag == "--system" else []) + ["flatpak", "remote-modify", flag, name, f"--url={url}"]
            queue_apt_task(f"Updating Flatpak remote: {name}", f"editfp:{name}", [(cmd, 10.0, 99.0)], action="repo")
            self._send(200, "application/json", json.dumps({"ok": True}))
            return

        if parsed.path == "/api/repos/flatpak/remove":
            name = re.sub(r"[^a-zA-Z0-9_-]", "", str(body_json.get("name", "")).strip())
            flag = body_json.get("flag", "--system")
            if flag not in ("--system", "--user") or not name:
                self._send(400, "application/json", json.dumps({"error": "Invalid remote parameters."}))
                return
            cmd = (["sudo"] if flag == "--system" else []) + ["flatpak", "remote-delete", "--force", flag, name]
            queue_apt_task(f"Removing Flatpak remote: {name}", f"rmfp:{name}", [(cmd, 10.0, 99.0)], action="repo")
            self._send(200, "application/json", json.dumps({"ok": True}))
            return

        self._send(404, "text/plain", "Not Found")

    # --- [B8.2] GET ROUTES (ASSETS & PER-APP SHELF PWA BRIDGE) ---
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
            self._send(200, "image/svg+xml", STORE_ICON_SVG, cache="public, max-age=86400")
            return
        if parsed.path == "/store-icon.png":
            self._send(200, "image/png", get_store_icon_png(), cache="public, max-age=86400")
            return

        if 18001 <= req_port <= 18999:
            app_id = qs.get("app", [None])[0]
            app = get_app_by_id(app_id) if app_id else None
            if not app:
                app = next((a for a in get_installed_apps(force=True) if a["port"] == req_port), None)
            if not app:
                self._send(404, "text/html; charset=utf-8", "<h3>App not found. Re-pin it from ChromiumOS Super Store.</h3>")
                return

            q_id = urllib.parse.quote(app["id"])
            if parsed.path == "/icon.png":
                png_bytes, mime = get_app_icon_bytes(app, force_png=True)
                self._send(200, mime, png_bytes, cache="no-cache")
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
                    "theme_color": "#1A73E8",
                    "background_color": "#F1F3F4",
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

        # --- [B8.3] GET ROUTES (STORE UI & JSON API) ---
        if parsed.path in ("/", "/index.html"):
            invalidate_icon_and_app_caches(clear_remote_misses=True)
            self._send(200, "text/html; charset=utf-8", STORE_HTML, cache="no-store, no-cache, must-revalidate")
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
                "theme_color": "#1A73E8",
                "background_color": "#F1F3F4",
                "icons": [{"src": "/store-icon.png", "sizes": "192x192", "type": "image/png"}],
            }
            self._send(200, "application/manifest+json", json.dumps(manifest))
            return

        if parsed.path == "/api/repos":
            self._send(200, "application/json", json.dumps(list_repositories()), cache="no-store")
            return

        if parsed.path == "/api/apps":
            self._send(200, "application/json", json.dumps(get_installed_apps(force=True)), cache="no-store")
            return

        if parsed.path == "/api/featured":
            apps = get_installed_apps(force=True)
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
            self._send(200, "application/json", json.dumps(out), cache="no-store")
            return

        if parsed.path.startswith("/api/icon/"):
            app_id = urllib.parse.unquote(parsed.path[len("/api/icon/"):])
            app = get_app_by_id(app_id)
            raw, mime = get_app_icon_bytes(app, force_png=False)
            self._send(200, mime, raw, cache="no-store, no-cache, must-revalidate")
            return

        if parsed.path.startswith("/api/pkg-icon/"):
            pkg_name = urllib.parse.unquote(parsed.path[len("/api/pkg-icon/"):])
            raw, mime = get_pkg_icon_bytes(pkg_name)
            self._send(200, mime, raw, cache="no-store, no-cache, must-revalidate")
            return

        if parsed.path == "/api/details":
            pkg_name = qs.get("pkg", [""])[0]
            app_id = qs.get("app_id", [""])[0]
            self._send(200, "application/json", json.dumps(get_package_details(pkg_name, app_id)), cache="no-store")
            return

        if parsed.path.startswith("/api/screenshots/"):
            pkg_name = urllib.parse.unquote(parsed.path[len("/api/screenshots/"):])
            self._send(200, "application/json", json.dumps(get_pkg_screenshots(pkg_name)))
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
                apps = get_installed_apps(force=True)
                res = subprocess.run(["apt-cache", "search", "--", q], capture_output=True, text=True, timeout=10)
                results = []
                for line in res.stdout.splitlines()[:40]:
                    if " - " in line:
                        name, desc = line.split(" - ", 1)
                        n = name.strip()
                        nl = n.lower()
                        cur = CURATED_BY_NAME.get(nl)
                        target_bin = (cur.get("bin") if cur else nl).lower()
                        match = next(
                            (a for a in apps if a["id"].lower() in (nl, target_bin) or os.path.basename(a["binary"]).lower() in (nl, target_bin)),
                            None,
                        )
                        results.append({
                            "name": n,
                            "title": cur["title"] if cur else n,
                            "cat": cur["cat"] if cur else "Debian Package",
                            "desc": desc.strip(),
                            "installed": (match is not None) or (shutil.which(target_bin) is not None),
                            "installed_id": match["id"] if match else None,
                        })
                self._send(200, "application/json", json.dumps(results), cache="no-store")
            except Exception:
                self._send(500, "application/json", "[]")
            return

        if parsed.path.startswith("/api/install/"):
            pkg = urllib.parse.unquote(parsed.path[len("/api/install/"):]).strip()
            if not pkg or pkg.startswith("-"):
                self._send(400, "application/json", json.dumps({"error": "Invalid package"}))
                return
            cmd = ["sudo", "env", "DEBIAN_FRONTEND=noninteractive", "apt-get", "-o", "APT::Status-Fd=1", "install", "-y", "--", pkg]
            _, snap = queue_apt_task(f"Installing {pkg}", pkg, [(cmd, 2.0, 99.0)], update_if_stale=True, action="install")
            self._send(200, "application/json", json.dumps({"queued": pkg, "progress": snap}), cache="no-store")
            return

        if parsed.path.startswith("/api/remove/"):
            app_id = urllib.parse.unquote(parsed.path[len("/api/remove/"):]).strip()
            app = get_app_by_id(app_id)
            pkg = resolve_debian_package(app) if app else app_id
            cmd = ["sudo", "env", "DEBIAN_FRONTEND=noninteractive", "apt-get", "-o", "APT::Status-Fd=1", "remove", "--purge", "-y", "--", pkg]
            _, snap = queue_apt_task(
                f"Uninstalling {pkg}",
                pkg,
                [(cmd, 2.0, 99.0)],
                update_if_stale=False,
                action="remove",
                app_id=app["id"] if app else app_id,
            )
            self._send(200, "application/json", json.dumps({"queued": pkg, "progress": snap}), cache="no-store")
            return

        if parsed.path == "/api/upgradable":
            refresh = qs.get("refresh", ["0"])[0] in ("1", "true", "yes")
            err_msg = ""
            if refresh:
                with apt_lock:
                    apt_busy = not install_progress["done"]
                if apt_busy:
                    err_msg = "APT is currently busy with another task; showing cached update list."
                else:
                    try:
                        upd = subprocess.run(
                            ["sudo", "env", "DEBIAN_FRONTEND=noninteractive", "apt-get", "update", "-y"],
                            capture_output=True, text=True, timeout=35,
                        )
                        if upd.returncode != 0:
                            err_msg = (upd.stderr or upd.stdout or "apt-get update failed").strip().splitlines()[-1][:180]
                    except Exception as e:
                        err_msg = f"Repository refresh error: {e}"

            pkgs = []
            try:
                res = subprocess.run(["apt", "list", "--upgradable"], capture_output=True, text=True, timeout=10)
                for line in res.stdout.splitlines():
                    if "/" in line and not line.startswith("Listing"):
                        parts = line.split()
                        pkgs.append({"name": line.split("/", 1)[0], "version": parts[1] if len(parts) > 1 else ""})
            except Exception:
                pass
            self._send(
                200,
                "application/json",
                json.dumps({"packages": pkgs, "host_version": _get_host_version(), "error": err_msg}),
                cache="no-store",
            )
            return

        if parsed.path == "/api/update":
            steps = [
                (["sudo", "env", "DEBIAN_FRONTEND=noninteractive", "apt-get", "update", "-y"], 2.0, 25.0),
                (["sudo", "env", "DEBIAN_FRONTEND=noninteractive", "apt-get", "-o", "APT::Status-Fd=1", "upgrade", "-y"], 25.0, 99.0),
            ]
            _, snap = queue_apt_task("Updating Debian Packages", "__system_update__", steps, update_if_stale=False, action="update")
            self._send(200, "application/json", json.dumps({"ok": True, "progress": snap}), cache="no-store")
            return

        if parsed.path == "/api/ota/check":
            force = qs.get("force", ["0"])[0] in ("1", "true", "yes")
            self._send(200, "application/json", json.dumps(check_ota_release(force=force)), cache="no-store")
            return

        if parsed.path == "/api/ota/status":
            with ota_lock:
                payload = dict(ota_state)
                payload["logs"] = list(ota_state["logs"])
            self._send(200, "application/json", json.dumps(payload), cache="no-store")
            return

        if parsed.path == "/api/progress":
            self._send(200, "application/json", json.dumps(get_progress_snapshot()), cache="no-store")
            return

        self._send(404, "text/plain", "Not Found")


# ==============================================================================
# [B9.0] SERVER ENTRYPOINT
# ==============================================================================
class ThreadedHTTPServer(http.server.ThreadingHTTPServer):
    allow_reuse_address = True
    daemon_threads = True


if __name__ == "__main__":
    with ThreadedHTTPServer(("127.0.0.1", 8765), HubHandler) as httpd:
        print("ChromiumOS Super Store running on http://127.0.0.1:8765 ...", flush=True)
        httpd.serve_forever()
