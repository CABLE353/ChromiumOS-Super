#!/usr/bin/env python3
import http.server
import socketserver
import subprocess
import urllib.parse
import os
import json
import glob
import base64
import threading
import time
import hashlib

os.environ["PATH"] = "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin:" + os.environ.get("PATH", "")
os.environ["HOME"] = "/home/chronos"
os.environ["XDG_CONFIG_HOME"] = "/home/chronos/.config"

C_BG, C_SURFACE, C_BORDER, C_PRIMARY, C_TEXT, C_MUTED, C_DANGER = "#202124", "#292a2d", "#5f6368", "#8ab4f8", "#e8eaed", "#9aa0a6", "#f28b82"

apt_queue = []
install_progress = {"task": "", "pct": "0.0%", "done": True, "pkg": "", "queued": []}

def apt_worker():
    global install_progress, apt_queue
    while True:
        if apt_queue:
            task_name, pkg, cmd = apt_queue.pop(0)
            install_progress = {"task": task_name, "pct": "0.0%", "done": False, "pkg": pkg, "queued": [q[1] for q in apt_queue]}
            proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, text=True, bufsize=1)
            for line in iter(proc.stdout.readline, ''):
                if line.startswith("pmstatus:"):
                    parts = line.split(":")
                    if len(parts) >= 3:
                        try: install_progress["pct"] = f"{float(parts[2]):.1f}%"
                        except: pass
            install_progress["pct"] = "100.0%"
            install_progress["done"] = True
            install_progress["pkg"] = ""
        else: time.sleep(0.5)

threading.Thread(target=apt_worker, daemon=True).start()

def queue_apt_task(task_name, pkg, cmd):
    if install_progress.get("pkg") == pkg or any(q[1] == pkg for q in apt_queue): return
    apt_queue.append((task_name, pkg, cmd))

def encode_bin(binary): return base64.urlsafe_b64encode(binary.encode()).decode()
def decode_bin(b64): return base64.urlsafe_b64decode(b64.encode()).decode()
def get_deterministic_port(binary): return int(hashlib.md5(binary.encode()).hexdigest()[:4], 16) % 50000 + 10000

def find_icon_path(icon_name):
    if not icon_name: return None
    if icon_name.startswith('/'): return icon_name if os.path.exists(icon_name) else None
    search_dirs = ["/usr/share/icons/hicolor/48x48/apps", "/usr/share/icons/hicolor/scalable/apps", "/usr/share/icons/Papirus/48x48/apps", "/usr/share/pixmaps"]
    for d in search_dirs:
        for ext in ['.png', '.svg', '.xpm', '']:
            p = os.path.join(d, icon_name + ext)
            if os.path.exists(p) and not os.path.isdir(p): return p
    return None

def get_icon_data_uri(app_name, icon_name=None):
    path = find_icon_path(icon_name) if icon_name else find_icon_path(app_name)
    if path and path.endswith('.png'):
        with open(path, 'rb') as f: return f"data:image/png;base64,{base64.b64encode(f.read()).decode('utf-8')}"
    elif path and path.endswith('.svg'):
        with open(path, 'r', encoding='utf-8', errors='ignore') as f: return f"data:image/svg+xml;base64,{base64.b64encode(f.read().encode('utf-8')).decode('utf-8')}"
    letter = app_name[0].upper() if app_name else 'S'
    svg = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100"><rect width="100" height="100" rx="20" fill="{C_PRIMARY}"/><text x="50" y="68" font-size="50" fill="{C_BG}" font-family="sans-serif" font-weight="bold" text-anchor="middle">{letter}</text></svg>'
    return f"data:image/svg+xml;base64,{base64.b64encode(svg.encode('utf-8')).decode('utf-8')}"

def launch_application(binary):
    subprocess.Popen(["super", binary], env=os.environ.copy(), start_new_session=True)

class HubHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format, *args): pass
    
    def get_installed_apps(self):
        apps = []
        for file in glob.glob("/usr/share/applications/*.desktop"):
            with open(file, 'r', encoding='utf-8', errors='ignore') as f:
                content = f.read()
                if "NoDisplay=true" in content: continue
                name_line = [l for l in content.split('\n') if l.startswith('Name=')]
                exec_line = [l for l in content.split('\n') if l.startswith('Exec=')]
                icon_line = [l for l in content.split('\n') if l.startswith('Icon=')]
                
                if name_line and exec_line:
                    name = name_line[0].split('=')[1].strip()
                    binary = exec_line[0].split('=')[1].split()[0].replace('%U', '').replace('%f', '').strip()
                    icon = icon_line[0].split('=')[1].strip() if icon_line else ""
                    if binary and binary != "sommelier-run":
                        apps.append({"name": name, "binary": binary, "icon_name": icon, "port": get_deterministic_port(binary), "b64": encode_bin(binary)})
        return sorted(apps, key=lambda x: x['name'].lower())

    def do_GET(self):
        host_header = self.headers.get('Host', '')
        req_port = 8765
        if ':' in host_header:
            try: req_port = int(host_header.split(':')[1])
            except: pass

        parsed = urllib.parse.urlparse(self.path)
        qs = urllib.parse.parse_qs(parsed.query)

        # ---------------------------------------------------------
        # EXPLICIT PWA ROUTING (No more hash collisions!)
        # ---------------------------------------------------------
        if req_port != 8765 and 10000 <= req_port <= 60000:
            b64_str = qs.get('b64', [None])[0]
            if not b64_str:
                # If accessed blindly, ask the user to re-pin from the UI
                self.send_response(400)
                self.end_headers()
                self.wfile.write(b"Error: Missing binary identifier. Please launch from the SuperOS Software Center.")
                return
                
            pkg = decode_bin(b64_str)
            icon_uri = get_icon_data_uri(pkg)

            if parsed.path == "/manifest.json":
                manifest = {
                    "name": pkg.capitalize(),
                    "short_name": pkg.capitalize(),
                    "start_url": f"/?b64={b64_str}",
                    "display": "standalone",
                    "theme_color": C_BG,
                    "background_color": C_BG,
                    "icons": [{"src": icon_uri, "sizes": "192x192", "type": "image/png"}]
                }
                self.send_response(200)
                self.send_header("Content-type", "application/json")
                self.end_headers()
                self.wfile.write(json.dumps(manifest).encode())
                return
                
            if parsed.path == "/pin":
                html = f"""<!DOCTYPE html><html><head><meta charset="utf-8"><title>Pin {pkg}</title>
                <link rel="icon" href="{icon_uri}">
                <link rel="manifest" href="/manifest.json?b64={b64_str}">
                <style>
                    body {{ background-color: {C_BG}; color: {C_TEXT}; font-family: sans-serif; text-align: center; padding: 50px; margin: 0; }}
                    img {{ width: 96px; height: 96px; margin-bottom: 20px; border-radius: 16px; }}
                    button {{ background-color: {C_PRIMARY}; color: {C_BG}; border: none; padding: 14px 28px; border-radius: 28px; font-size: 15px; font-weight: bold; cursor: pointer; margin-top: 20px; transition: 0.2s; }}
                    button:hover {{ background-color: #aecbfa; }}
                </style>
                </head>
                <body>
                    <img src="{icon_uri}">
                    <h2 style="margin-bottom: 8px;">Pin {pkg.capitalize()}</h2>
                    <p style="color: {C_MUTED}; font-size: 14px;">To add this app natively to your ChromeOS shelf, click the button below.</p>
                    <button id="install-btn" style="display: none;">Add to Shelf</button>
                    <p id="fallback-txt" style="display: none; color: {C_PRIMARY}; font-weight: bold;">Click the Install icon (⤓) in the URL bar above!</p>
                    <script>
                        let deferredPrompt;
                        window.addEventListener('beforeinstallprompt', (e) => {{
                            e.preventDefault(); deferredPrompt = e;
                            document.getElementById('install-btn').style.display = 'inline-block';
                        }});
                        document.getElementById('install-btn').addEventListener('click', async () => {{
                            deferredPrompt.prompt();
                            const {{ outcome }} = await deferredPrompt.userChoice;
                            if(outcome === 'accepted') window.close();
                        }});
                        setTimeout(() => {{ if(!deferredPrompt) document.getElementById('fallback-txt').style.display = 'block'; }}, 1000);
                    </script>
                </body></html>"""
                self.send_response(200)
                self.send_header("Content-type", "text/html; charset=utf-8")
                self.end_headers()
                self.wfile.write(html.encode('utf-8'))
                return

            if parsed.path == "/" or parsed.path == "/launch":
                if subprocess.run(["which", pkg], capture_output=True).returncode != 0:
                    cmd = ["sudo", "env", "DEBIAN_FRONTEND=noninteractive", "apt-get", "-o", "APT::Status-Fd=1", "install", "-y", pkg]
                    queue_apt_task(f"Installing {pkg}", pkg, cmd)
                    
                    html = f"""<!DOCTYPE html><html><head><meta charset="utf-8"><title>Installing {pkg}</title>
                    <link rel="icon" href="{icon_uri}">
                    <style>
                        body {{ background-color: {C_BG}; color: {C_TEXT}; font-family: sans-serif; text-align: center; padding: 80px; margin: 0; }}
                        .box {{ background: {C_SURFACE}; padding: 40px; border-radius: 16px; border: 1px solid {C_BORDER}; max-width: 400px; margin: 0 auto; }}
                        .bar {{ width: 100%; height: 8px; background: {C_BG}; border-radius: 4px; overflow: hidden; margin-top: 20px; }}
                        .fill {{ height: 100%; background: {C_PRIMARY}; width: 0%; transition: width 0.3s; }}
                    </style>
                    </head>
                    <body>
                        <div class="box">
                            <img src="{icon_uri}" style="width:64px; height:64px; border-radius:12px; margin-bottom:15px;">
                            <h3>Installing Synced App</h3>
                            <p style="color:{C_MUTED};">Fetching <b>{pkg}</b> from Debian repositories...</p>
                            <h1 id="pct">Queued...</h1>
                            <div class="bar"><div class="fill" id="fill"></div></div>
                        </div>
                        <script>
                            let interval = setInterval(async () => {{
                                let res = await fetch('http://127.0.0.1:8765/api/progress');
                                let data = await res.json();
                                if(data.pkg === "{pkg}") {{
                                    document.getElementById('pct').innerText = data.pct;
                                    document.getElementById('fill').style.width = data.pct;
                                }} else {{ document.getElementById('pct').innerText = "Waiting in Queue..."; }}
                                if(data.done && data.pkg === "{pkg}") {{
                                    clearInterval(interval);
                                    document.getElementById('pct').innerText = "Complete! Launching...";
                                    setTimeout(() => window.location.reload(), 1000);
                                }}
                            }}, 500);
                        </script>
                    </body></html>"""
                    self.send_response(200)
                    self.send_header("Content-type", "text/html; charset=utf-8")
                    self.end_headers()
                    self.wfile.write(html.encode('utf-8'))
                    return
                else:
                    launch_application(pkg)
                    html = f"""<!DOCTYPE html><html><head><script>window.close();</script></head><body></body></html>"""
                    self.send_response(200)
                    self.send_header("Content-type", "text/html; charset=utf-8")
                    self.end_headers()
                    self.wfile.write(html.encode('utf-8'))
                    return
            return

        # ---------------------------------------------------------
        # MAIN SOFTWARE CENTER UI ROUTING
        # ---------------------------------------------------------
        if parsed.path == "/api/progress":
            install_progress["queued"] = [q[1] for q in apt_queue]
            self.send_response(200)
            self.send_header("Content-type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps(install_progress).encode())
            return
            
        if parsed.path == "/" or parsed.path == "/index.html":
            html = f"""
            <!DOCTYPE html>
            <html>
            <head>
                <meta charset="utf-8">
                <title>Software Center</title>
                <style>
                    body {{ background-color: {C_BG}; color: {C_TEXT}; font-family: 'Segoe UI', Roboto, Helvetica, Arial, sans-serif; margin: 0; display: flex; flex-direction: column; height: 100vh; overflow: hidden; }}
                    .header {{ display: flex; align-items: center; justify-content: space-between; padding: 16px 32px; background-color: {C_BG}; border-bottom: 1px solid #3c4043; }}
                    .logo {{ font-size: 20px; font-weight: 500; color: {C_TEXT}; display: flex; align-items: center; gap: 10px; width: 250px; }}
                    .search-container {{ flex-grow: 1; max-width: 600px; }}
                    .search-bar {{ width: 100%; padding: 12px 24px; border-radius: 24px; background-color: #303134; border: 1px solid transparent; color: white; font-size: 15px; outline: none; transition: 0.2s; box-sizing: border-box; }}
                    .search-bar:focus {{ background-color: {C_BG}; border-color: {C_PRIMARY}; }}
                    .tabs {{ display: flex; justify-content: center; gap: 32px; padding: 12px 0; background-color: {C_BG}; border-bottom: 1px solid #3c4043; }}
                    .tab {{ cursor: pointer; font-size: 14px; font-weight: 500; color: {C_MUTED}; padding-bottom: 8px; position: relative; transition: 0.2s; }}
                    .tab.active {{ color: {C_PRIMARY}; }}
                    .tab.active::after {{ content: ''; position: absolute; bottom: -1px; left: 0; right: 0; height: 3px; background-color: {C_PRIMARY}; border-radius: 3px 3px 0 0; }}
                    .content {{ flex-grow: 1; padding: 32px; overflow-y: auto; }}
                    .grid {{ display: grid; grid-template-columns: repeat(auto-fill, minmax(280px, 1fr)); gap: 20px; }}
                    .card {{ background-color: {C_SURFACE}; border: 1px solid #3c4043; border-radius: 12px; padding: 20px; display: flex; flex-direction: column; transition: 0.2s; position: relative; }}
                    .card:hover {{ background-color: #35363a; transform: translateY(-2px); }}
                    .card-header {{ display: flex; align-items: center; gap: 16px; margin-bottom: 16px; }}
                    .app-icon {{ width: 48px; height: 48px; border-radius: 12px; object-fit: contain; }}
                    .app-name {{ font-size: 16px; font-weight: 500; word-wrap: break-word; line-height: 1.2; padding-right: 20px; }}
                    .app-desc {{ font-size: 13px; color: {C_MUTED}; flex-grow: 1; margin-bottom: 20px; line-height: 1.4; }}
                    .btn-group {{ display: flex; gap: 10px; }}
                    .btn {{ flex: 1; background-color: transparent; color: {C_PRIMARY}; border: 1px solid {C_BORDER}; border-radius: 18px; padding: 8px 16px; font-size: 13px; font-weight: 500; cursor: pointer; transition: 0.2s; text-align: center; }}
                    .btn:hover {{ background-color: rgba(138, 180, 248, 0.08); border-color: {C_PRIMARY}; }}
                    .btn-filled {{ background-color: {C_PRIMARY}; color: {C_BG}; border: none; }}
                    .btn-filled:hover {{ background-color: #aecbfa; }}
                    .remove-btn {{ position: absolute; top: 10px; right: 10px; color: {C_MUTED}; cursor: pointer; font-size: 16px; background: none; border: none; transition: 0.2s; }}
                    .remove-btn:hover {{ color: {C_DANGER}; }}
                    
                    #global-task-ui {{ position: fixed; bottom: 20px; right: 20px; width: 350px; background: {C_SURFACE}; border: 1px solid {C_BORDER}; border-radius: 12px; padding: 20px; box-shadow: 0 10px 20px rgba(0,0,0,0.5); display: none; z-index: 1000; }}
                    .progress-container {{ width: 100%; height: 6px; background-color: #3c4043; border-radius: 3px; overflow: hidden; margin-top: 10px; margin-bottom: 10px; }}
                    .progress-bar {{ width: 0%; height: 100%; background-color: {C_PRIMARY}; transition: width 0.3s ease; }}
                    .queue-list {{ font-size: 12px; color: {C_MUTED}; max-height: 60px; overflow-y: auto; margin-top: 10px; }}
                    .update-panel {{ max-width: 800px; margin: 0 auto; text-align: center; padding: 40px; }}
                </style>
            </head>
            <body>
                <div class="header">
                    <div class="logo"><div style="background:{C_PRIMARY}; color:{C_BG}; border-radius:8px; padding:4px 8px; font-weight:bold; margin-right:8px;">OS</div>Software Center</div>
                    <div class="search-container"><input type="text" id="search-bar" class="search-bar" placeholder="Search installed apps..." onkeyup="handleSearch(event)"></div>
                    <div style="width: 250px;"></div>
                </div>
                <div class="tabs">
                    <div class="tab active" id="tab-btn-library" onclick="switchTab('library')">Library</div>
                    <div class="tab" id="tab-btn-store" onclick="switchTab('store')">Discover Packages</div>
                    <div class="tab" id="tab-btn-update" onclick="switchTab('update')">System Updates</div>
                </div>
                <div class="content">
                    <div id="tab-library"><div class="grid" id="library-grid">Loading apps...</div></div>
                    
                    <div id="tab-store" style="display: none;">
                        <div style="color:{C_MUTED}; text-align:center; margin-bottom:24px;">Press Enter in the search bar to search the Debian repository.</div>
                        <div class="grid" id="store-grid"></div>
                    </div>
                    
                    <div id="tab-update" style="display: none;" class="update-panel">
                        <h2>Keep SuperOS Secure</h2>
                        <p style="color:{C_MUTED}; margin-bottom: 30px;">Regularly check for and install the latest security patches and framework updates.</p>
                        <button class="btn btn-filled" style="padding: 12px 24px; font-size: 16px;" onclick="runAptTask('update', 'System Update')">Check & Install Updates</button>
                    </div>
                </div>

                <div id="global-task-ui">
                    <div style="font-weight: bold; font-size: 14px;" id="g-task-title">Processing...</div>
                    <div class="progress-container"><div class="progress-bar" id="g-bar"></div></div>
                    <div style="font-size: 12px; color: {C_PRIMARY};" id="g-task-pct">0.0%</div>
                    <div class="queue-list" id="g-queue-list"></div>
                </div>

                <script>
                    let allApps = [];
                    let currentTab = 'library';

                    function switchTab(tab) {{
                        currentTab = tab;
                        document.querySelectorAll('.tab').forEach(el => el.classList.remove('active'));
                        document.getElementById('tab-btn-' + tab).classList.add('active');
                        document.getElementById('tab-library').style.display = tab === 'library' ? 'block' : 'none';
                        document.getElementById('tab-store').style.display = tab === 'store' ? 'block' : 'none';
                        document.getElementById('tab-update').style.display = tab === 'update' ? 'block' : 'none';
                        
                        const sb = document.getElementById('search-bar');
                        sb.style.visibility = tab === 'update' ? 'hidden' : 'visible';
                        sb.placeholder = tab === 'library' ? 'Search installed apps...' : 'Search packages and press Enter...';
                        sb.value = '';
                        if(tab === 'library') renderLibrary(allApps);
                    }}

                    function handleSearch(e) {{
                        const query = e.target.value.toLowerCase();
                        if (currentTab === 'library') renderLibrary(allApps.filter(app => app.name.toLowerCase().includes(query)));
                        else if (currentTab === 'store' && e.key === 'Enter' && query.length >= 2) searchStore(query);
                    }}

                    async function fetchLibrary() {{
                        const res = await fetch('/api/apps');
                        allApps = await res.json();
                        if(currentTab === 'library') renderLibrary(allApps);
                    }}

                    function renderLibrary(apps) {{
                        const grid = document.getElementById('library-grid');
                        grid.innerHTML = '';
                        apps.forEach(app => {{
                            grid.innerHTML += `
                                <div class="card">
                                    <button class="remove-btn" onclick="runAptTask('remove', '${{app.binary}}', '${{app.b64}}')" title="Uninstall">&#10006;</button>
                                    <div class="card-header">
                                        <img src="/api/icon/${{app.b64}}" class="app-icon" onerror="this.style.display='none'">
                                        <div class="app-name">${{app.name}}</div>
                                    </div>
                                    <div class="btn-group">
                                        <button class="btn btn-filled" onclick="launchApp('${{app.b64}}')">Launch</button>
                                        <button class="btn" onclick="pinApp('${{app.port}}', '${{app.b64}}')">Pin to Shelf</button>
                                    </div>
                                </div>
                            `;
                        }});
                    }}

                    async function searchStore(query) {{
                        const grid = document.getElementById('store-grid');
                        grid.innerHTML = '<div style="grid-column: 1/-1; text-align:center; padding: 40px;">Searching repository...</div>';
                        const res = await fetch('/api/search/' + encodeURIComponent(query));
                        const packages = await res.json();
                        grid.innerHTML = packages.length === 0 ? '<div style="grid-column: 1/-1; text-align:center;">No packages found.</div>' : '';
                        packages.forEach(pkg => {{
                            grid.innerHTML += `
                                <div class="card">
                                    <div class="app-name" style="margin-bottom: 8px;">${{pkg.name}}</div>
                                    <div class="app-desc">${{pkg.desc}}</div>
                                    <button class="btn btn-filled" onclick="runAptTask('install', '${{pkg.name}}')">Install Package</button>
                                </div>
                            `;
                        }});
                    }}

                    function launchApp(b64) {{ fetch('/api/exec/' + b64); }}
                    function pinApp(port, b64) {{ window.open('http://127.0.0.1:' + port + '/pin?b64=' + b64, '_blank'); }}

                    async function runAptTask(action, name, b64='') {{
                        let url = '';
                        if(action === 'install') url = '/api/install/' + name;
                        else if (action === 'remove') {{
                            if(!confirm("Are you sure you want to uninstall " + name + "?")) return;
                            url = '/api/remove/' + b64;
                        }} else if (action === 'update') {{
                            url = '/api/update';
                        }}
                        fetch(url); 
                    }}
                    
                    setInterval(async () => {{
                        try {{
                            let res = await fetch('/api/progress');
                            let data = await res.json();
                            let ui = document.getElementById('global-task-ui');
                            
                            if(!data.done || data.queued.length > 0) {{
                                ui.style.display = 'block';
                                document.getElementById('g-task-title').innerText = data.task || "Waiting...";
                                document.getElementById('g-bar').style.width = data.pct;
                                document.getElementById('g-task-pct').innerText = data.pct;
                                
                                let qHtml = "";
                                data.queued.forEach(q => qHtml += `<div>⏱ Queued: ${{q}}</div>`);
                                document.getElementById('g-queue-list').innerHTML = qHtml;
                            }} else {{
                                if(ui.style.display === 'block') {{
                                    ui.style.display = 'none';
                                    fetchLibrary();
                                }}
                            }}
                        }} catch(e) {{}}
                    }}, 800);

                    fetchLibrary();
                </script>
            </body>
            </html>
            """
            self.send_response(200)
            self.send_header("Content-type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(html.encode('utf-8'))
            return

        if parsed.path.startswith("/api/icon/"):
            b64 = parsed.path.split("/api/icon/")[1]
            binary = decode_bin(b64)
            app = next((a for a in self.get_installed_apps() if a['binary'] == binary), None)
            icon_uri = get_icon_data_uri(app['name'] if app else binary, app['icon_name'] if app else None)
            mime = icon_uri.split(';')[0].split(':')[1]
            b64_data = icon_uri.split(',')[1]
            self.send_response(200)
            self.send_header("Content-type", mime)
            self.end_headers()
            self.wfile.write(base64.b64decode(b64_data))
            return

        if parsed.path.startswith("/api/apps"):
            self.send_response(200)
            self.send_header("Content-type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps(self.get_installed_apps()).encode())
            return
            
        if parsed.path.startswith("/api/search/"):
            query = urllib.parse.unquote(parsed.path.split("/api/search/")[1])
            try:
                output = subprocess.check_output(f"apt-cache search {query} | head -n 30", shell=True, text=True)
                results = [{"name": line.split(' - ', 1)[0].strip(), "desc": line.split(' - ', 1)[1].strip()} for line in output.strip().split('\n') if ' - ' in line]
                self.send_response(200)
            except:
                results = []
                self.send_response(500)
            self.send_header("Content-type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps(results).encode())
            return

        if parsed.path.startswith("/api/exec/"):
            binary = decode_bin(parsed.path.split("/api/exec/")[1])
            launch_application(binary)
            self.send_response(204)
            self.end_headers()
            return

        if parsed.path.startswith("/api/install/"):
            pkg = urllib.parse.unquote(parsed.path.split("/api/install/")[1])
            cmd = ["sudo", "env", "DEBIAN_FRONTEND=noninteractive", "apt-get", "-o", "APT::Status-Fd=1", "install", "-y", pkg]
            queue_apt_task(f"Installing {pkg}", pkg, cmd)
            self.send_response(200)
            self.end_headers()
            return
            
        if parsed.path.startswith("/api/remove/"):
            pkg = os.path.basename(decode_bin(parsed.path.split("/api/remove/")[1]))
            cmd = ["sudo", "env", "DEBIAN_FRONTEND=noninteractive", "apt-get", "-o", "APT::Status-Fd=1", "remove", "--purge", "-y", pkg]
            queue_apt_task(f"Removing {pkg}", pkg, cmd)
            self.send_response(200)
            self.end_headers()
            return
            
        if parsed.path == "/api/update":
            def update_thread():
                subprocess.run(["sudo", "apt-get", "update", "-y"])
                cmd = ["sudo", "env", "DEBIAN_FRONTEND=noninteractive", "apt-get", "-o", "APT::Status-Fd=1", "upgrade", "-y"]
                queue_apt_task("System Update", "upgrade", cmd)
            threading.Thread(target=update_thread, daemon=True).start()
            self.send_response(200)
            self.end_headers()
            return

socketserver.TCPServer.allow_reuse_address = True
with socketserver.TCPServer(("127.0.0.1", 8765), HubHandler) as httpd:
    print("Software Center Hub running on port 8765...")
    httpd.serve_forever()