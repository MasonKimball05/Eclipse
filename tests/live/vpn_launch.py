# Eclipse opened for real, twice, on a throwaway profile, for test_vpn.py: a program of its own, as protection starts
# with Chromium. `python vpn_launch.py first|second <data folder> <facts.json>`; prints what it found, as JSON.

import json
import os
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

which, folder, facts = sys.argv[1], sys.argv[2], json.loads(Path(sys.argv[3]).read_text())
here = Path(__file__).resolve().parent
sys.path[:0] = [str(here.parent.parent), str(here.parent), str(here)]
os.environ.update(ECLIPSE_DATA_DIR=folder, QT_QPA_PLATFORM="offscreen", ECLIPSE_NO_NATIVE="1",
                  QTWEBENGINE_CHROMIUM_FLAGS='--host-resolver-rules="MAP *.test 127.0.0.1"')
# Every .test address is this Mac: anything going straight out is heard, not lost
_real = socket.getaddrinfo
socket.getaddrinfo = lambda host, *a, **k: _real("127.0.0.1" if str(host).endswith(".test") else host, *a, **k)

import conftest  # noqa: E402,F401  (tests/live's or tests': your own folders stood in for)
import ssl  # noqa: E402
from browser import app as eclipse, features, net, storage  # noqa: E402
net.context = lambda: ssl.create_default_context(cafile=facts["ca"])
from PyQt6.QtCore import QUrl  # noqa: E402
from PyQt6.QtNetwork import QNetworkAccessManager, QNetworkRequest  # noqa: E402
from PyQt6.QtWidgets import QApplication  # noqa: E402

features.before_app()
features.before_pages()
qt = QApplication(["eclipse"])
from browser.ext import chrome, vpn  # noqa: E402
from browser.models import Store  # noqa: E402
from browser.webview import build_profile  # noqa: E402
from browser.window import MainWindow  # noqa: E402

out = {"protected": vpn.protected()}
heard = []
ear = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
ear.bind(("0.0.0.0", 0))
threading.Thread(target=lambda: [heard.append(ear.recvfrom(2048)) for _ in iter(int, 1)], daemon=True).start()
SITE = f"http://site.test:{facts['site']}"


def until(condition, timeout=10.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end and not condition():
        qt.processEvents()
        time.sleep(0.01)
    return bool(condition())


def js(page, code):
    box = []
    page.runJavaScript(code, 0, box.append)
    until(lambda: box, 5)
    return box[0] if box else None


store = Store(storage.session_path())
store.is_new = False
store.settings.update(handoff=False, power_saver=False, memory_saver=False, up_next=False, prepare_spaces=False)
window = MainWindow(store, build_profile(qt))
window.feature("github").repos.fetched = float("inf")
window.favicons.want = lambda urls: None
toasts = []
window.toast = lambda text, action=None, label="Undo": toasts.append(text)
window.show()
extensions = window.feature("extensions").host
restarts = []
extensions.vpn.restart = lambda: restarts.append(1)
from browser import prompts  # noqa: E402
prompts.choose = lambda parent, title, text, buttons, on_choice, **more: on_choice(0)  # (Restart, pressed)

if which == "first":
    ext_id = chrome.install_folder(here.parent / "fixtures" / "vpn_extension")
    extensions.add_extension(ext_id)
    until(lambda: ext_id in extensions.backgrounds and not extensions.backgrounds[ext_id].isLoading())
    background = extensions.backgrounds[ext_id]
    until(lambda: False, 0.5)
    until(lambda: js(background, "typeof self.firefox") == "boolean")  # (a slow machine: its script hasn't run yet)
    out["firefox"], out["quiet"] = js(background, "self.firefox"), restarts == []
    window.open_url(SITE + "/kept")
    until(lambda: window.current_tab.view is not None and window.current_tab.title == "the site")
    kept = window.current_tab
    popup = window.open_url(extensions.extensions[ext_id].url("popup.html"))
    until(lambda: window.current_tab is not kept and js(window.current_tab.view.page(), "typeof window.connect") == "function")
    js(window.current_tab.view.page(), f"window.connect({{host: '127.0.0.1', port: {facts['vpn']}}}); 1")
    out["restarts"] = until(lambda: restarts)
    out["said"] = js(background, "self.said || null")  # (nothing: it's still connecting)
    window.activate_tab(kept)
else:
    ext_id = next(iter(extensions.extensions))
    tab = next(t for t in window.store.all_tabs() if t.url.endswith("/kept"))
    window.activate_tab(tab)  # (at once: before the VPN's connected)
    out["reopened"] = until(lambda: tab is not None and tab.view is not None and js(tab.view.page(), "document.title") == "the site", 15)
    background = extensions.backgrounds[ext_id]
    until(lambda: js(background, "Boolean(self.said)"))
    out["said"], out["challenge"] = js(background, "self.said"), js(background, "self.challenge")

    # Everything else that loads things
    def load(page, path):
        got = []
        page.loadFinished.connect(got.append)
        page.load(QUrl(SITE + path))
        until(lambda: got)
        page.loadFinished.disconnect(got.append)
        return bool(got and got[0]) and js(page, "document.title") == "the site"
    page = tab.view.page()
    out["page"] = load(page, "/page")
    private = window.private.new_window()
    until(lambda: False, 0.3)
    from PyQt6.QtWebEngineCore import QWebEnginePage
    hidden = QWebEnginePage(window.private.profile)
    out["private"] = load(hidden, "/private")
    manager = QNetworkAccessManager()
    reply = manager.get(QNetworkRequest(QUrl(SITE + "/qt")))
    until(reply.isFinished)
    out["qt"] = b"the site" in bytes(reply.readAll())
    box = []
    threading.Thread(target=lambda: box.append(net.urlopen(SITE + "/python", timeout=8).read()), daemon=True).start()
    until(lambda: box)
    out["python"] = bool(box) and b"the site" in box[0]
    from browser.downloads import _environment
    env = {k: _environment().value(k) for k in _environment().keys()}
    helper = subprocess.Popen([sys.executable, "-c", "import sys, urllib.request as u; print(u.urlopen(sys.argv[1], timeout=8).read())",
                               SITE + "/program"], env=env, stdout=subprocess.PIPE)
    until(lambda: helper.poll() is not None)
    out["program"] = b"the site" in helper.stdout.read()

    # A page trying to find the way around: WebRTC (in a frame of its own too), WebTransport, prefetching
    ways = f"""(() => {{
      const f = document.createElement('iframe'); document.body.append(f);
      for (const R of [window.RTCPeerConnection, f.contentWindow.RTCPeerConnection]) {{
        const p = new R({{ iceServers: [{{ urls: 'stun:127.0.0.1:{ear.getsockname()[1]}' }}, {{ urls: 'stun:site.test:{ear.getsockname()[1]}' }}] }});
        p.onicecandidate = (e) => {{ if (e.candidate && e.candidate.candidate) (window.found ||= []).push(e.candidate.candidate); }};
        p.createDataChannel('x'); p.createOffer().then((o) => p.setLocalDescription(o));
      }}
      try {{ new WebTransport('https://site.test:{ear.getsockname()[1]}/').ready.catch(() => {{}}); }} catch (e) {{}}
      const l = document.createElement('link'); l.rel = 'prefetch'; l.href = '{SITE}/prefetch'; document.head.append(l);
      return 1; }})()"""
    for where in (page, hidden):
        js(where, ways)
    until(lambda: False, 2.5)
    out["leaked"], out["found"] = len(heard), js(page, "window.found || []")
    out["left out"] = load(page, "/x") and js(page, f"fetch('http://api.test:{facts['site']}/left-out', {{mode: 'no-cors'}}).then(() => 1); 1")
    until(lambda: False, 0.5)

    # Its server drops: nothing loads
    Path(facts["drop"]).write_text("1")
    until(lambda: not Path(facts["drop"]).exists(), 5)
    until(lambda: False, 0.3)
    out["dropped"] = [load(page, "/dropped"), load(hidden, "/dropped")]
    out["errors"] = until(lambda: js(background, "self.log.length > 0")) and js(background, "self.log")
    # Turned off from Eclipse: its extension hears, and pages load the ordinary way at once
    extensions.vpn.turn_off()
    out["off"] = [load(page, "/off"), load(hidden, "/off")]
    out["log"] = js(background, "self.log")
    out["toasts"] = toasts
out["note"] = storage.read_json(Path(folder) / "vpn.json")
window.store.save()
window.shutdown()
out["session kept"] = (Path(folder) / "vpn_session.json").exists()
print("\nFOUND " + json.dumps(out), flush=True)
os._exit(0)
