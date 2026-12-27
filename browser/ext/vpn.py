# VPN extensions: chrome.proxy, and Eclipse's protected mode.
#
# A page can find your own address through its video-call code (WebRTC) even with a proxy set, and Chromium only takes
# the setting that stops it as it starts. So connecting a VPN restarts Eclipse, protected: the setting's on, and
# everything goes to a relay on this Mac (relay.py) from the first page on. With the VPN off, a launch is an ordinary
# one, and none of this is there.
#
#   prepare()  before the app is made: was a VPN connected when Eclipse last closed? Then this launch is protected
#   Vpn        what the extension asks for: connect, disconnect, and the password its server wants
#
# vpn.json says whether the next launch is protected. vpn_session.json is the extension's own chrome.storage.session
# (which server it was on: Chrome keeps it in memory), read once as Eclipse opens again, then deleted.

import os
import secrets
import time

from PyQt6.QtCore import QObject, QProcess, QTimer, pyqtSignal
from PyQt6.QtNetwork import QNetworkProxy

from .. import brand, net, storage
from .relay import Bypass, Relay, Server, own_machine

NO_LEAK = "--force-webrtc-ip-handling-policy=disable_non_proxied_udp"
POLICY = "disable_non_proxied_udp"
FLAGS = "QTWEBENGINE_CHROMIUM_FLAGS"
# (for the programs Eclipse runs, yt-dlp and Claude Code among them, and Python's own requests)
VARIABLES = ("http_proxy", "https_proxy", "all_proxy", "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY")
MINE = "ECLIPSE_VPN_RELAY"  # (set beside them, so a relaunched copy knows they're the last one's)
WAITER_PORT = 9  # ("discard", on this Mac: where an extension points the proxy to stop everything)
SESSION_LASTS_S = 14 * 24 * 3600
ASKED_AGAIN_S = 60
TROUBLE_GAP_S = 5
STAYED_MS = 15_000
ERRORS = {"proxy": "net::ERR_PROXY_CONNECTION_FAILED", "tunnel": "net::ERR_TUNNEL_CONNECTION_FAILED"}
SYSTEM = {"mode": "system"}
RESTART = f"{brand.NAME} has to restart to connect a VPN"

relay: Relay | None = None  # (this launch's, if it's protected)
_launch: dict = {}          # what vpn.json said as Eclipse opened


def _note():
    return storage.data_dir() / "vpn.json"


def _session():
    return storage.data_dir() / "vpn_session.json"


def protected() -> bool:
    return relay is not None


def forget_variables():
    """The last launch's settings, taken off what this one (or a program it starts) was handed."""
    if os.environ.pop(MINE, None):
        for name in (*VARIABLES, "no_proxy", "NO_PROXY"):
            os.environ.pop(name, None)
    flags = os.environ.get(FLAGS, "")
    if NO_LEAK in flags:
        os.environ[FLAGS] = flags.replace(NO_LEAK, "").strip()


def prepare():
    """Before the QApplication: a protected launch, if a VPN was connected (or is about to be). Nothing's let out until
    its extension connects it again."""
    global relay, _launch
    forget_variables()
    _launch = storage.read_json(_note()) or {}
    if _launch.get("protected") is not True:
        return
    os.environ[FLAGS] = f"{os.environ.get(FLAGS, '')} {NO_LEAK}".strip()
    secret = secrets.token_urlsafe(24)
    made = Relay(secret, context=net.context)
    try:
        made.wait(Bypass(_launch.get("bypass") or ()))
    except ValueError:
        pass  # (nothing's left out, then)
    try:
        port = made.start()
    except OSError:
        port = WAITER_PORT  # (nothing gets out at all, rather than around it)
    relay = made
    QNetworkProxy.setApplicationProxy(QNetworkProxy(QNetworkProxy.ProxyType.HttpProxy, "127.0.0.1", port, "eclipse", secret))
    for name in VARIABLES:
        os.environ[name] = f"http://eclipse:{secret}@127.0.0.1:{port}"
    os.environ["no_proxy"] = os.environ["NO_PROXY"] = "localhost,127.0.0.1,::1"
    os.environ[MINE] = "1"


def read(value) -> tuple[Server | None, Bypass]:
    """chrome.proxy.settings' value: (the proxy, what's left out of it). No proxy: a dead end, for now. ValueError for
    what can't be done here: said so, never half done."""
    mode = value.get("mode")
    if mode != "fixed_servers":
        raise ValueError("Only one VPN server for every site works here (no list of sites that use the VPN)"
                         if mode == "pac_script" else f"The proxy mode {mode!r} doesn't work here")
    rules = value.get("rules") or {}
    single = rules.get("singleProxy") or {}
    host, scheme = str(single.get("host") or ""), single.get("scheme") or "http"
    if not host or scheme not in ("http", "https"):
        raise ValueError("Only a single http or https proxy for every site works here")
    port = int(single.get("port") or (443 if scheme == "https" else 80))
    left_out = Bypass(rules.get("bypassList") or ())
    if own_machine(host) and port == WAITER_PORT:
        return None, left_out
    return Server(scheme, host, port), left_out


class Vpn(QObject):
    """The extension host's VPN side: which extension has it, and what it's connected to."""

    _asked = pyqtSignal(int, object, str)  # (from the relay's thread)
    _trouble = pyqtSignal(str)

    def __init__(self, host):
        super().__init__(host)
        self.host, self.browser = host, host.browser
        self.owner: str | None = None  # the extension whose VPN it is
        self.value = None              # what it set
        self._waits = {}               # number → the extension waiting to hear about the restart
        self._numbers = 0
        self._no_until = {}            # extension → till when a restart you turned down isn't asked for again
        self._told = {}
        self._restarting = False
        self._asked.connect(self._get_password)
        self._trouble.connect(self._had_trouble)
        if not protected():
            _session().unlink(missing_ok=True)
            return
        relay.ask = lambda number, server, realm: self._asked.emit(number, server, realm)
        relay.trouble = self._trouble.emit
        self.owner = _launch.get("extension")
        kept = storage.read_json(_session()) or {}
        _session().unlink(missing_ok=True)
        ext = host.extensions.get(self.owner)
        if ext is None or not ext.enabled or not ext.has_permission("proxy"):
            self.let_go(self.owner)
        elif kept.get("extension") == self.owner and time.time() - kept.get("at", 0) < SESSION_LASTS_S:
            host._area(self.owner, "session").update(kept.get("session") or {})

    # --- What the extension asks ------------------------------------------------------------------------

    def _extension(self, ext_id):
        ext = self.host.extensions.get(ext_id)
        if ext is None or not ext.has_permission("proxy"):
            raise PermissionError("needs the proxy permission")
        return ext

    def get(self, ext_id) -> dict:
        self._extension(ext_id)
        if self.owner == ext_id and self.value is not None:
            return {"levelOfControl": "controlled_by_this_extension", "value": self.value}
        if self.owner not in (None, ext_id):
            return {"levelOfControl": "controlled_by_other_extensions", "value": SYSTEM}
        return {"levelOfControl": "controllable_by_this_extension", "value": SYSTEM}

    def set(self, ext_id, value) -> int | None:
        """None: done. A number: it waits for `proxyAnswered` (Eclipse has to restart first)."""
        ext = self._extension(ext_id)
        value = value if isinstance(value, dict) else {}
        if value.get("mode") in ("direct", "system"):
            return self.clear(ext_id)
        if self.owner not in (None, ext_id):
            raise PermissionError("Another extension's VPN is on")
        server, left_out = read(value)
        if not protected():
            if server is None:
                return None  # (closed off as it starts, till it knows whether it was connected: nothing's on yet)
            return self._ask_to_restart(ext, value, left_out)
        self.owner, self.value = ext_id, value
        if server is None:
            relay.wait(left_out)
            return None
        relay.upstream(server, left_out)
        self._write(True, left_out)
        self._keep_session()  # (now, not only as Eclipse closes: after a crash, it still comes back connected)
        return None

    def clear(self, ext_id):
        self._extension(ext_id)
        if self.owner in (None, ext_id):
            self.let_go(ext_id)

    def let_go(self, ext_id, say=False):
        """This extension's VPN is off (disconnected, turned off, or gone): ordinary browsing again."""
        if self._restarting or not protected() or self.owner != ext_id:
            return
        self.owner = self.value = None
        relay.direct()
        self._write(False)
        _session().unlink(missing_ok=True)
        if say:  # (the extension is told, or it would think it's still on)
            self.host.broadcast(f"proxyChanged:{ext_id}", [{"levelOfControl": "controllable_by_this_extension",
                                                            "value": SYSTEM}], only_extension=ext_id)
        QTimer.singleShot(0, lambda: self.browser.toast(
            "The VPN is off. Video calls may not work until Eclipse restarts.", self.restart, "Restart"))

    def webrtc(self, ext_id) -> dict:
        """chrome.privacy's setting for what video-call code may tell a page."""
        if not protected():
            return {"levelOfControl": "not_controllable", "value": "default"}
        return {"levelOfControl": "controlled_by_this_extension" if ext_id == self.owner else "not_controllable",
                "value": POLICY}

    # --- Restarting, protected --------------------------------------------------------------------------

    def _ask_to_restart(self, ext, value, left_out) -> int:
        at_it = any(b.extension_id == ext.id and b.page not in self.host.backgrounds.values() for b in self.host.bridges)
        others = set(self._waits.values()) - {ext.id}
        if others or (not at_it and time.monotonic() < self._no_until.get(ext.id, 0)):
            raise PermissionError(RESTART)
        asked = bool(self._waits)
        self._numbers += 1
        number = self._numbers
        self._waits[number] = ext.id
        self._left_out = left_out  # (the latest it asked for)
        if asked:  # (Proton VPN's asks twice at once, connecting. Refused, it gave up and forgot its server)
            return number
        yes = lambda: self._restart_for(ext)  # noqa: E731
        losing = self._would_lose()
        # Asked every time, even as you press Connect: Eclipse closing by itself looks like a crash.
        # (After this has answered: the extension has to know the number first)
        QTimer.singleShot(0, lambda: self._ask(ext, losing, yes, lambda: self._turned_down(ext.id)))
        return number

    def _would_lose(self) -> list[str]:
        """What a restart would cut short."""
        window, losing = self.browser, []
        if window.permissions._capturing:
            losing.append("a page is using your camera, microphone or screen")
        downloads = window._downloads
        if downloads is not None and downloads.active_count:
            losing.append("a download is still running")
        if window.private.windows:
            losing.append("private windows close and aren't reopened")
        return losing

    def _ask(self, ext, losing, yes, no):
        from .. import prompts
        text = ("So that nothing gets around it. Your tabs come back, but anything you've typed into a page and not sent "
                "is lost. While it's on, video calls may be worse, or not connect.")
        if losing:
            text += f"\n\nRight now, {' and '.join(losing)}."
        prompts.choose(self.browser, "Connect the VPN", f"Restart {brand.NAME} to connect {ext.name}?", ["Restart"],
                       lambda _: yes(), detail=text, on_cancel=no)

    def _turned_down(self, ext_id):
        self._no_until[ext_id] = time.monotonic() + ASKED_AGAIN_S
        waiting, self._waits = list(self._waits), {}
        for number in waiting:
            self.host.broadcast(f"proxyAnswered:{ext_id}", [number, RESTART], only_extension=ext_id)

    def _restart_for(self, ext):
        if ext.id not in self.host.extensions or not ext.enabled:
            self._waits = {}
            return  # (removed as it was asking)
        self.owner = ext.id
        self._write(True, self._left_out)
        self._restarting = True
        self.restart()
        QTimer.singleShot(STAYED_MS, self._stayed)

    def _stayed(self):
        """Still here: something called the quit off."""
        ext_id, self.owner, self._restarting = self.owner, None, False
        self._write(False)
        self._turned_down(ext_id)

    def restart(self):
        """Eclipse again, as vpn.json says."""
        from .. import quitting, self_update
        updates = self.browser.feature("self_update")
        forget_variables()  # (the new copy's handed this one's)
        if updates is not None:
            updates.updater._restart()  # (an update that's ready goes in on the way)
            return
        again = self_update.relaunch_after(os.getpid(), self_update.relaunch_command())
        QProcess.startDetached(again[0], again[1:])
        quitting.quit_now()

    def _write(self, on, left_out=None):
        storage.write_json(_note(), {"protected": on, "extension": self.owner,
                                     "bypass": left_out.patterns if left_out else []}, private=True)

    def shutdown(self):
        """Eclipse is closing with its VPN on: what the extension needs to connect it again next time."""
        self._keep_session()

    def _keep_session(self):
        if self.owner is not None:
            storage.write_json(_session(), {"extension": self.owner, "at": time.time(),
                                            "session": self.host._area(self.owner, "session")}, private=True)

    # --- What the relay says ----------------------------------------------------------------------------

    def _get_password(self, number, server, realm):
        listener = next(((i, l) for i, l in self.host.web_request_listeners.items() if l["event"] == "onAuthRequired"
                         and l["ext"] == self.owner and l["bridge"] in self.host.bridges), None)
        if listener is None:
            relay.answer(number)
            return
        where = f"{server.scheme}://{server.host}:{server.port}/"
        listener[1]["bridge"].send(f"webRequest:{self.owner}", [listener[0], {
            "requestId": f"vpn-{number}", "url": where, "method": "CONNECT", "type": "other", "tabId": -1, "frameId": -1,
            "parentFrameId": -1, "timeStamp": time.time() * 1000, "isProxy": True, "scheme": "basic", "realm": realm,
            "challenger": {"host": server.host, "port": server.port}, "statusCode": 407,
            "statusLine": "HTTP/1.1 407 Proxy Authentication Required", "responseHeaders": []}, number])

    def password(self, ext_id, number, said):
        """What its onAuthRequired listener answered."""
        if relay is None or ext_id != self.owner or not isinstance(number, int):
            return
        given = (said or {}).get("authCredentials") if isinstance(said, dict) else None
        if isinstance(given, dict) and given.get("username") is not None:
            relay.answer(number, str(given["username"]), str(given.get("password") or ""))
        else:
            relay.answer(number)

    def _had_trouble(self, what):
        now = time.monotonic()
        if now - self._told.get(what, -TROUBLE_GAP_S) < TROUBLE_GAP_S or self.owner is None:
            return
        self._told[what] = now
        if what == "gave up":
            self.browser.toast("The VPN hasn't connected, so pages are being held back.", self.turn_off, "Browse Without It")
        else:
            self.host.broadcast(f"proxyError:{self.owner}", [{"fatal": True, "error": ERRORS[what], "details": ""}],
                                only_extension=self.owner)

    # --- Yours ------------------------------------------------------------------------------------------

    def turn_off(self):
        self.let_go(self.owner, say=True)

    def commands(self) -> list:
        if not protected():
            return []
        if self.owner is not None:
            return [("Turn Off the VPN", "ph.shield-slash", self.turn_off)]
        return [("Restart for Video Calls (the VPN Is Off)", "ph.arrow-clockwise", self.restart)]
