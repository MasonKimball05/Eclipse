# The Python side of the extension runtime: keeps the installed userscripts and Chrome
# extensions, installs their scripts into every browser profile, and answers the calls
# their JavaScript makes (see runtime.js for the other side).
#
# Two kinds of caller, each tied to exactly one extension or userscript:
#   - Extension pages (pbext://<id>/…: popups, options, background) talk over a web channel
#     in their main world. They can only act for the extension in their URL.
#   - Content scripts and userscripts run in an isolated JavaScript world of their own (one
#     per extension or script), invisible to the page and to each other. Qt allows a web
#     channel in only one world per page, so these send their calls as console messages
#     stamped with a secret token for their world, and get answers by Python running code
#     back in that world. A page can't forge calls: it can't see any world's token.
#     With all_frames they also run in subframes (a cross-origin ad inside your bank, say), so
#     each world bridge is pinned to the frame it really runs in: the top frame is the page, and
#     a subframe is found by asking every frame's copy of that world which one holds its name.
#     Senders get that frame's address as the browser sees it, never the top page's.

import itertools
import json
import secrets
import shutil
import time
import traceback
from pathlib import Path

from PyQt6 import sip
from PyQt6.QtCore import pyqtSignal, QFile, QIODevice, QObject, QTimer, QUrl
from PyQt6.QtNetwork import QNetworkAccessManager, QNetworkReply
from PyQt6.QtWebChannel import QWebChannel

from .. import storage, webengine
from ..sites import STORE_BUTTON
from ..webview import EXTENSION_CALL
from . import chrome, native, userscripts
from .chrome import BACKGROUND_PAGE, ChromeExtension, ExtensionScheme
from .netrules import NetRules
from .vpn import Vpn
from .patterns import match_pattern, matches
from .host_bridges import (_origin, _subframes, EXT, ExternalBridge, PageBridge, REPLY_TIMEOUT_MS, USERSCRIPT,
                           WorldBridge)
from .host_messages import Messages
from .host_tabs import TabCalls
from .host_userscripts import UserscriptCalls

SCRIPT_PREFIX = "pbx-"
FIRST_WORLD, LAST_WORLD = 10, 250  # Qt allows world ids up to 256
MAIN = webengine.THEIRS
ISOLATED = webengine.OURS
# chrome.declarativeNetRequest calls, answered by NetRules
DNR_METHODS = {"updateDynamic", "getDynamic", "updateSession", "getSession", "updateEnabledRulesets",
               "getEnabledRulesets", "updateStatic", "getDisabledRuleIds", "setActionOptions", "getMatchedRules",
               "isRegexSupported", "testMatchOutcome"}
# What a content script may do (as in Chrome): storage, messaging and ports, nothing that reaches other tabs
CONTENT_SCRIPT_METHODS = ("storage.", "runtime.sendMessage", "runtime.reply", "runtime.noReply",
                          "runtime.openOptionsPage", "port.")


def _runtime_source() -> tuple[str, str]:
    # Qt ships qwebchannel.js as a resource; both files are wrapped in one function so
    # nothing they define leaks into the page as a global
    qrc = QFile(":/qtwebchannel/qwebchannel.js")
    qrc.open(QIODevice.OpenModeFlag.ReadOnly)
    channel = bytes(qrc.readAll()).decode()
    runtime = (Path(__file__).with_name("runtime.js")).read_text(encoding="utf-8")
    return channel, runtime


def _script(name, source, world, point=webengine.AT_START, subframes=True):
    script = webengine.script(SCRIPT_PREFIX + name, source, when=point, world=world, frames=subframes)
    return script


INSTALL_OFFER_GAP_S = 3.0  # (a second .user.js offer this soon after one isn't put up)


# The page side of externally_connectable: chrome.runtime.sendMessage(extensionId, message) on sites
# an extension allows. Calls travel like a world's (console messages), with "external" for a token;
# Python checks the page's address against the extension's list before delivering anything.
EXTERNAL_SHIM = """(() => {
  const allowed = Object.entries(%s)
    .filter(([id, patterns]) => patterns.some((p) => { try { return new RegExp(p).test(location.href); } catch (e) { return false; } }))
    .map(([id]) => id);
  if (!allowed.length) return;
  const log = console.debug.bind(console), stringify = JSON.stringify;
  const callbacks = {}, sent = {};
  let next = 0;
  const fixed = (name, fn) => Object.defineProperty(window, name, { value: fn, writable: false, configurable: false });
  fixed('__pbExternalReply', (id, raw) => { const fn = callbacks[id]; delete callbacks[id]; if (fn) fn(JSON.parse(raw)); });
  // Python asks this (top) frame to vouch for each call, so an iframe can't speak for the page
  fixed('__pbExternalVerify', (id, payload) => { const ok = sent[id] === payload; delete sent[id]; return ok; });
  const sendMessage = (extensionId, message, options, callback) => {
    if (typeof options === 'function') callback = options;
    return new Promise((resolve) => {
      const id = ++next;
      callbacks[id] = (value) => { value = value === null ? undefined : value; resolve(value); if (callback) callback(value); };
      const payload = stringify([extensionId, message]);
      sent[id] = payload;
      log('\\u2063pbx:' + stringify(['external', 'top', id, 'external.sendMessage', payload]));
    });
  };
  const runtime = { sendMessage, connect: () => { throw new Error('runtime.connect from websites is not supported'); } };
  window.chrome = window.chrome || {};
  try { window.chrome.runtime = Object.assign(window.chrome.runtime || {}, runtime); }
  catch (e) { Object.defineProperty(window.chrome, 'runtime', { value: runtime, configurable: true }); }
})();"""


# The Chrome Web Store only offers "Add to Chrome" in Chrome, so extension pages there get our own
# button. It lives in an isolated world (the store's scripts can't touch it) and asks the browser
# through a console message; installing always shows a confirmation first.
STORE_MESSAGE = "ECLIPSE_ADD_EXTENSION:"


class ExtensionHost(UserscriptCalls, TabCalls, Messages, QObject):
    badges_changed = pyqtSignal()
    changed = pyqtSignal()  # something was installed, removed, turned on or off

    def __init__(self, browser):
        super().__init__(browser)
        self.browser = browser
        self.store = browser.store
        self.profiles = []
        self.bridges: list[PageBridge] = []
        self.scheme = ExtensionScheme(self)
        self.network = QNetworkAccessManager(self)
        self._channel_js, self._runtime_js = _runtime_source()

        self.scripts: dict[str, userscripts.Userscript] = {}
        self._gm_values: dict[str, dict] = {}
        for record in self.store.settings.get("userscripts", []):
            source_file = self._userscripts_dir() / f"{record['id']}.user.js"
            if source_file.exists():
                self.scripts[record["id"]] = userscripts.Userscript(**record, source=source_file.read_text())

        self.extensions: dict[str, ChromeExtension] = {}
        self._removed: set[str] = set()  # (removed while Eclipse runs: their pages still open can do nothing)
        self._active_grants: dict[str, tuple] = {}  # (activeTab: ext id → the tab you invoked it on, and its site)
        self._offered_install = -INSTALL_OFFER_GAP_S  # (when a userscript was last offered to install)
        for record in self.store.settings.get("extensions", []):
            folder = chrome.extensions_dir() / record["id"]
            try:
                self.extensions[record["id"]] = ChromeExtension.load(record["id"], folder, record.get("enabled", True))
            except (OSError, ValueError):
                continue  # deleted or broken; dropped from the list on the next save
        self._ext_storage: dict[str, dict] = {}
        self._dirty_storage: set[str] = set()
        self._save_timer = QTimer(self, singleShot=True, interval=500, timeout=self._flush_storage)
        self._reinstall_timer = QTimer(self, singleShot=True, interval=400, timeout=self._reinstall_all)

        self._ids = itertools.count(1)
        self._pending: dict[int, dict] = {}   # message replies we're waiting for
        self._ports: dict[int, dict] = {}     # open runtime.connect ports
        self.menus: dict[str, list[dict]] = {}  # each extension's context menu items
        self._xhrs: dict[int, QNetworkReply] = {}
        self._tab_ids: dict[str, int] = {}     # our tab ids (strings) ↔ chrome's (numbers)
        self._tab_numbers = itertools.count(1)
        self._frames: dict = {}                # page → [(subframe, chrome's frameId)] in its document
        self._frame_numbers = itertools.count(1)  # never reused, so an old frameId can't reach a new frame
        self._refused_helpers: set[str] = set()
        self.web_request_listeners: dict[int, dict] = {}  # chrome.webRequest listeners (watch-only)
        self._request_ids = itertools.count(1)
        self._worlds: dict[tuple, tuple[int, str]] = {}  # (kind, id) → (world id, secret token)
        self._tokens: dict[str, tuple] = {}              # token → (kind, id)
        # The Web Store button proves it's ours with a secret the store's own scripts can't see
        self.store_prefix = f"{STORE_MESSAGE}{secrets.token_hex(12)}:"
        self.backgrounds: dict[str, webengine.Page] = {}
        self._just_installed: dict[str, dict] = {}  # extension → its onInstalled details

        # Extensions' blocking rules run inside the ad blocker's request interceptor
        self.net = NetRules(self)
        self.net.matched.connect(self.badges_changed)
        browser.adblock.extension_rules = self.net.intercept
        self.net.rebuild()
        self.vpn = Vpn(self)  # (chrome.proxy)

        # Background pages start a moment after the window is up, so they don't slow launch. (With a VPN on, at once:
        # every page is waiting for it)
        QTimer.singleShot(0 if self.vpn.owner else 1500, self._start_backgrounds)

    # --- Profiles and pages ---------------------------------------------------------------------

    def attach_profile(self, profile):
        self.profiles.append(profile)
        profile.installUrlSchemeHandler(chrome.SCHEME, self.scheme)
        self._install(profile)

    def attach_page(self, page, extension_page=False):
        # extension_page: a popup or background page, which only ever shows pbext:// pages
        bridge = PageBridge(self, page)
        channel = QWebChannel(page)
        channel.registerObject("pbHost", bridge)
        # On websites the channel is parked in the application world, where none of our scripts run;
        # it answers nothing there anyway (dispatch only serves extension pages and our worlds)
        world = MAIN if extension_page else ISOLATED
        page.setWebChannel(channel, world.value)
        page.setProperty("pbx_world", world.value)
        if not extension_page:
            page.navigation_filter = lambda url, main, kind=None: self._before_navigation(page, url, main, kind)
            page.extension_messages = lambda message: self.world_call(page, message)
            # A new document starts fresh worlds (their runtimes say hello again), and a fresh connection for the page
            # itself: kept, a tab's extension page (options.html) left its ports open (a native helper running for
            # each reload), and one extension's replies and port messages went on to the next one's page there
            page.loadStarted.connect(lambda: self._new_document(page, channel))
        self.bridges.append(bridge)
        page.destroyed.connect(lambda: self._drop_bridges(page))
        return bridge

    def world(self, kind, owner) -> tuple[int, str]:
        """The isolated world (and its secret) for an extension's content scripts (kind EXT) or a
        userscript (USERSCRIPT). The kind is part of the key, so ids can't collide across kinds."""
        key = (kind, owner)
        if key not in self._worlds:
            world = FIRST_WORLD + len(self._worlds)
            if world > LAST_WORLD:
                raise RuntimeError("too many extensions and userscripts")
            token = secrets.token_hex(16)
            self._worlds[key] = (world, token)
            self._tokens[token] = key
        return self._worlds[key]

    def world_runtime(self, kind, owner) -> str:
        world, token = self.world(kind, owner)
        return (f"(() => {{\nconst PB_TOKEN = {json.dumps(token)}, PB_OWNER = {json.dumps(owner)};\n"
                f"{self._runtime_js}\n}})();")

    def world_call(self, page, message):
        """A call from a content script or userscript, sent as a console message. Anything a page
        could forge is checked here: this runs inside Qt, where an exception would end the app."""
        try:
            self._world_call(page, message)
        except Exception:  # never let a page's message take the browser down
            traceback.print_exc()

    def _world_call(self, page, message):
        try:
            token, frame, call_id, method, args_json, *rest = json.loads(message[len(EXTENSION_CALL):])
        except (ValueError, TypeError):
            return
        href = rest[0] if rest else None  # where the world's frame says it is (the external shim sends none)
        if not (isinstance(token, str) and isinstance(frame, str) and isinstance(method, str)
                and isinstance(args_json, str) and isinstance(call_id, int) and not isinstance(call_id, bool)):
            return
        if token == "external":
            self._external_call(page, call_id, method, args_json)
            return
        key = self._tokens.get(token)
        if key is None or not isinstance(href, str):
            return  # not from one of our worlds
        world = self._worlds[key][0]
        bridge = next((b for b in self.bridges if isinstance(b, WorldBridge) and b.page is page
                       and b.world == world and b.frame == frame), None)
        if bridge is None:
            bridge = WorldBridge(self, page, key[0], key[1], world, frame)
            self.bridges.append(bridge)
            if frame != "top":
                self._locate(bridge)
        if not bridge.located:
            bridge.backlog.append((call_id, method, args_json, href))  # answered once it's found
            return
        self._serve(bridge, call_id, method, args_json, href)

    def _serve(self, bridge, call_id, method, args_json, href):
        if self._honest(bridge, href):
            raw = bridge.call(method, args_json)
        else:  # its document has gone, or it isn't where it says it is
            raw = json.dumps({"error": "PermissionError: this frame isn't at that address"})
        if method != "hello":  # a runtime saying hello doesn't wait for an answer
            bridge.answer(call_id, raw)

    # Which frame a world is in ---------------------------------------------------------------------

    def _locate(self, bridge):
        """Find the subframe a world bridge lives in: each frame's copy of the world is asked whether
        the name is its own. Only the runtime there knows its name, and it answers from inside the
        frame, so the answer comes from the frame Qt ran it in, whatever the page claims."""
        ask = f"window.__pbFrameIs && window.__pbFrameIs({json.dumps(bridge.frame)})"
        for frame, parent in _subframes(bridge.page):
            frame.runJavaScript(ask, bridge.world, lambda yes, f=frame, p=parent: yes is True and self._found(bridge, f, p))
        QTimer.singleShot(REPLY_TIMEOUT_MS, lambda: bridge.located or bridge.backlog.clear())

    def _found(self, bridge, frame, parent):
        if bridge not in self.bridges or sip.isdeleted(bridge.page):
            return
        if bridge.qframe is not None:
            if not bridge.qframe == frame:  # two frames claim one name: trust neither
                self._forget_bridge(bridge)
            return
        bridge.qframe, bridge.parent = frame, parent
        bridge.frame_id = self._frame_number(bridge.page, frame)
        # An earlier document in the same frame and world has gone; its bridge goes with it
        for old in [b for b in self.bridges if isinstance(b, WorldBridge) and b is not bridge and b.page is bridge.page
                    and b.world == bridge.world and b.qframe is not None and b.qframe == frame]:
            self._forget_bridge(old)
        backlog, bridge.backlog = bridge.backlog, []
        for call in backlog:
            self._serve(bridge, *call)

    def _frame_number(self, page, frame) -> int:
        """chrome's frameId for a subframe: the same for every extension in that frame."""
        known = self._frames.setdefault(page, [])
        for other, number in known:
            if other == frame:
                return number
        number = next(self._frame_numbers)
        known.append((frame, number))
        return number

    def _where(self, bridge) -> tuple[QUrl, str] | None:
        """A world bridge's frame as the browser sees it: (its URL, its origin), or None once it's gone."""
        if bridge.frame == "top":
            return bridge.page.url(), _origin(bridge.page.url())
        frame = bridge.qframe
        if frame is None or not frame.isValid():
            return None
        url = frame.url()
        if url.scheme() == "about" and bridge.parent is not None and bridge.parent.isValid():
            return url, _origin(bridge.parent.url())  # about:blank and srcdoc frames share their parent's
        return url, _origin(url)

    def _honest(self, bridge, href) -> bool:
        """Whether a world's frame is where its runtime says (same origin; the path may have moved on)."""
        where = self._where(bridge)
        if where is None:
            return False
        url, origin = where
        reported = QUrl(href)
        if url.scheme() == "about":
            return reported.scheme() == "about"
        return _origin(reported) == origin

    def _before_navigation(self, page, url: QUrl, main_frame: bool, kind=None) -> bool:
        if not main_frame:
            return True
        if url.scheme() in ("http", "https", "file") and url.path().endswith(".user.js") and self._offer_install(url, kind):
            return False  # (the page stays as it was: its bridge too)
        # Extension pages run their code in the main world, so the bridge has to move there
        world = MAIN if url.scheme() == "pbext" else ISOLATED
        channel = page.webChannel()
        if channel is not None and page.property("pbx_world") != world.value:
            page.setWebChannel(channel, world.value)
            page.setProperty("pbx_world", world.value)
        return True

    def _offer_install(self, url: QUrl, kind) -> bool:
        """A .user.js link: offered as a userscript to install, if you clicked it or typed it, and not just offered
        it (a page sending you to one again and again, or a redirect, put up install box after install box). Else it
        opens as the text it is."""
        chosen = kind is None or webengine.was_meant(kind)
        now = time.monotonic()
        if not chosen or now - self._offered_install < INSTALL_OFFER_GAP_S:
            return False
        self._offered_install = now
        QTimer.singleShot(0, lambda: self.browser.feature("extensions").installer.userscript_from_url(url.toString()))
        return True

    def _external_call(self, page, call_id, method, args_json):
        try:
            ext_id, message = json.loads(args_json)
        except (ValueError, TypeError):
            return
        if not isinstance(ext_id, str) or method != "external.sendMessage":
            return
        # Only the page itself (its top frame, where the shim lives) may speak for its address: an
        # iframe can log the same console message, but it can't make the top frame vouch for it
        verify = f"window.__pbExternalVerify && window.__pbExternalVerify({call_id}, {json.dumps(args_json)})"
        page.runJavaScript(verify, 0, lambda ok: ok is True and self._external_deliver(page, call_id, ext_id, message))

    def _external_deliver(self, page, call_id, ext_id, message):
        if sip.isdeleted(page):
            return
        ext = self.extensions.get(ext_id)
        bridge = next((b for b in self.bridges if isinstance(b, ExternalBridge) and b.page is page), None)
        if bridge is None:
            bridge = ExternalBridge(self, page)
            self.bridges.append(bridge)
        url = bytes(page.url().toEncoded()).decode()
        if ext is None or not ext.enabled or not matches(url, self._external_patterns(ext)):
            reply_id = -next(self._ids)
            bridge.calls[reply_id] = call_id
            bridge.send("reply", {"id": reply_id, "value": None})  # nobody's listening, as far as the page knows
            return
        recipients = [b for b in self.bridges if b.extension_id == ext_id]
        reply_id = self._deliver(bridge, recipients, ext_id, message, kind="messageExternal:")
        bridge.calls[reply_id] = call_id

    @staticmethod
    def _external_patterns(ext) -> list[str]:
        patterns = (ext.manifest.get("externally_connectable") or {}).get("matches") or []
        return [r for r in map(match_pattern, patterns) if r]

    def _new_document(self, page, channel):
        old = [b for b in self.bridges if b.page is page and type(b) is PageBridge]
        self._drop_bridges(page)
        for bridge in old:
            channel.deregisterObject(bridge)
        if old:
            bridge = PageBridge(self, page)
            channel.registerObject("pbHost", bridge)
            self.bridges.append(bridge)

    def _drop_bridges(self, page, worlds_only=False):
        self._frames.pop(page, None)  # a new document has new frames
        for bridge in [b for b in self.bridges if b.page is page and (isinstance(b, (WorldBridge, ExternalBridge)) or not worlds_only)]:
            self._forget_bridge(bridge)

    def _forget_bridge(self, bridge):
        if bridge in self.bridges:
            self.bridges.remove(bridge)
        self._no_answer_from(bridge)
        for port_id, port in list(self._ports.items()):  # its ports close with it
            if port["opener"] is bridge or bridge in port["others"]:
                self._m_port_close(bridge, port["ext"], port_id)
            elif bridge in port.get("offered", ()):
                # Offered, never answered (its page went somewhere else first): as if it said no, or the port stayed
                # open for good, waiting
                self._m_port_reject(bridge, port["ext"], port_id)
        if not sip.isdeleted(bridge):
            # Its page's child no more, so it goes once nothing here uses it: kept, there was one more for every page a
            # tab went to, till the tab closed. (Never deleteLater(): that has Qt call its event(), which is a signal
            # here: an error for every page)
            bridge.setParent(None)

    def _content_bridges(self, page, ext_id, frame_id=None) -> list[WorldBridge]:
        """An extension's content scripts in a page (one per frame they run in), or in just one frame."""
        if frame_id is not None and (not isinstance(frame_id, int) or isinstance(frame_id, bool)):
            raise TypeError("frameId must be a number")
        return [b for b in self.bridges if isinstance(b, WorldBridge) and b.page is page
                and b.kind == EXT and b.owner == ext_id and (frame_id is None or b.frame_id == frame_id)]

    @property
    def active(self) -> bool:
        return any(s.enabled for s in self.scripts.values()) or any(e.enabled for e in self.extensions.values())

    # --- Installing scripts into profiles --------------------------------------------------------

    def _install(self, profile):
        collection = profile.scripts()
        for script in collection.toList():
            if script.name().startswith(SCRIPT_PREFIX):
                collection.remove(script)
        collection.insert(_script("store-button", STORE_BUTTON % self.store_prefix, ISOLATED,
                                  webengine.WHEN_READY, subframes=False))
        if not self.active:
            return
        # Extension pages: the same runtime in their main world, plus window.chrome for that extension
        ext_page = f"""(() => {{
  if (location.protocol !== 'pbext:') return;
  {self._channel_js}
  {self._runtime_js}
  const request = new XMLHttpRequest();
  request.open('GET', '/__pb_meta.json', false);
  request.send();
  const api = window.__pbChrome(location.host, JSON.parse(request.responseText));
  try {{ Object.defineProperty(window, 'chrome', {{ value: api, configurable: true, writable: true }}); }}
  catch (e) {{ window.chrome = api; }}
  window.browser = api;
  // Extensions may fetch other sites without CORS; plain GETs try the page's own fetch first (it has
  // the browser's cookies), anything else, or a GET that CORS blocks, goes through Python
  const nativeFetch = window.fetch.bind(window);
  const viaPython = async (request) => {{
    const body = ['GET', 'HEAD'].includes(request.method) ? null : await request.text();
    const r = await window.__pb.request('net.fetch', location.host, {{
      method: request.method, url: request.url, headers: Object.fromEntries(request.headers), data: body }});
    if (r.type === 'error' || !r.status) throw new TypeError('Failed to fetch');
    const headers = new Headers();
    for (const line of (r.headers || '').split('\\r\\n')) {{
      const i = line.indexOf(':');
      if (i > 0) try {{ headers.append(line.slice(0, i).trim(), line.slice(i + 1).trim()); }} catch (e) {{}}
    }}
    const nullBody = [101, 204, 205, 304].includes(r.status) || request.method === 'HEAD';
    const response = new Response(nullBody ? null : window.__pb.decode(r.body), {{ status: r.status, statusText: r.statusText, headers }});
    Object.defineProperty(response, 'url', {{ value: r.finalUrl }});
    return response;
  }};
  window.fetch = async (input, init) => {{
    const request = new Request(input, init);
    const url = new URL(request.url);
    if (url.protocol === location.protocol) {{
      // A file it hasn't got fails, as in Chrome. (Qt answers 404, then never ends it: Proton VPN's popup, looking for
      // a config.json that's seldom there, waited on its loading screen for ever)
      const response = await nativeFetch(input, init);
      if (!response.ok) throw new TypeError('Failed to fetch');
      return response;
    }}
    if (!/^https?:$/.test(url.protocol)) return nativeFetch(input, init);
    if (request.method === 'GET') {{
      try {{ return await nativeFetch(input, init); }} catch (e) {{ /* blocked by CORS: retry below */ }}
    }}
    return viaPython(request);
  }};
}})();"""
        collection.insert(_script("ext-pages", ext_page, MAIN))
        # Websites an extension accepts messages from (externally_connectable) get chrome.runtime.sendMessage
        external = {e.id: self._external_patterns(e) for e in self.extensions.values() if e.enabled}
        external = {k: v for k, v in external.items() if v}
        if external:
            collection.insert(_script("external", EXTERNAL_SHIM % json.dumps(external), MAIN, subframes=False))
        # Each userscript that uses GM_* APIs, and each extension's content scripts, get a world
        # of their own, with the runtime installed first
        # (The runtime only goes into subframes when a script there could use it.)
        for script in self.scripts.values():
            if script.enabled:
                world = None
                if script.uses_gm:
                    world = self.world(USERSCRIPT, script.id)[0]
                    collection.insert(_script("runtime-us-" + script.id, self.world_runtime(USERSCRIPT, script.id),
                                              world, subframes=not script.noframes))
                collection.insert(userscripts.build_script(script, self._required_code(script),
                                                           self._values(script.id), world))
        for ext in self.extensions.values():
            if ext.enabled and ext.manifest.get("content_scripts"):
                world = self.world(EXT, ext.id)[0]
                all_frames = any(cs.get("all_frames") for cs in ext.manifest["content_scripts"])
                collection.insert(_script("runtime-ext-" + ext.id, self.world_runtime(EXT, ext.id), world,
                                          subframes=all_frames))
                for script in ext.content_scripts(world):
                    collection.insert(script)

    def _reinstall_all(self):
        for profile in self.profiles:
            self._install(profile)

    def reinstall(self):
        self._reinstall_timer.start()

    # --- Calls from pages ------------------------------------------------------------------------

    def dispatch(self, bridge: PageBridge, method: str, args: list):
        owner = args[0] if args else None
        kind = bridge.kind
        if kind is None or bridge.owner is None or owner != bridge.owner:
            raise PermissionError("this page can't act for that extension")
        if kind == EXT and (owner in self._removed or not getattr(self.extensions.get(owner), "enabled", True)):
            # Removed or turned off, its pages still open (an options tab, a page its scripts were in): they kept
            # every API, and a removed one's storage came back from its next save
            raise PermissionError("that extension is turned off or removed")
        if method != "hello":
            if kind == USERSCRIPT and not method.startswith("gm."):
                raise PermissionError("userscripts can only use GM_* functions")
            if kind == EXT and method.startswith("gm."):
                raise PermissionError("GM_* functions are for userscripts")
            if isinstance(bridge, WorldBridge) and kind == EXT and not method.startswith(CONTENT_SCRIPT_METHODS):
                raise PermissionError(f"content scripts can't use {method}")
            if kind == USERSCRIPT and not getattr(self.scripts.get(owner), "enabled", False):
                # (as for an extension, a userscript in a page that was open as you removed it or turned it off:
                # its GM_ calls went on, and GM_setValue wrote its values file back after it was deleted)
                raise PermissionError("that userscript is turned off or removed")
        if method.startswith("dnr.") and method[4:] in DNR_METHODS:
            ext = self.extensions.get(owner)
            if ext is None or not ext.has_permission("declarativeNetRequest", "declarativeNetRequestWithHostAccess"):
                raise PermissionError("needs the declarativeNetRequest permission")
            return getattr(self.net, method[4:])(*args)
        handler = getattr(self, "_m_" + method.replace(".", "_"), None)
        if handler is None:
            raise NotImplementedError(method)
        return handler(bridge, *args)

    # chrome.storage ---------------------------------------------------------------------------

    # chrome.runtime messaging --------------------------------------------------------------------

    # Ports ----------------------------------------------------------------------------------------

    # Native messaging (helper programs on this Mac; see native.py) -----------------------------

    def _m_hello(self, bridge, owner):
        pass  # a world's runtime announcing itself, so messages can reach it before it calls anything

    def _m_runtime_openOptionsPage(self, bridge, ext_id):
        self.open_options(ext_id)

    # chrome.tabs ---------------------------------------------------------------------------------

    PRIVATE_TAB_FIELDS = ("url", "title", "favIconUrl", "pendingUrl")

    # chrome.webRequest (watch only: Qt can't pause a request while an extension decides) ----------

    # (onAuthRequired: only for a VPN's own server asking its extension for the password, in vpn.py)
    WEB_REQUEST_EVENTS = {"onBeforeRequest", "onBeforeSendHeaders", "onSendHeaders"}

    # chrome.proxy, chrome.privacy (vpn.py) ---------------------------------------------------------

    # chrome.action, notifications ------------------------------------------------------------------

    # chrome.contextMenus -----------------------------------------------------------------------

    # chrome.scripting, offscreen, downloads ------------------------------------------------------------

    # --- Managing extensions ------------------------------------------------------------------------

    def add_extension(self, ext_id, enabled=True):
        """Load an extension that's just been copied into the extensions folder (new, or an update)."""
        self._removed.discard(ext_id)  # (installed again)
        self.stop_background(ext_id)
        previous = self.extensions.get(ext_id)
        ext = ChromeExtension.load(ext_id, chrome.extensions_dir() / ext_id, enabled)
        self.extensions[ext_id] = ext
        # What chrome.runtime.onInstalled will say once its background page is running
        self._just_installed[ext_id] = ({"reason": "update", "previousVersion": previous.version}
                                        if previous else {"reason": "install"})
        self._save_records()
        self.start_background(ext)
        return ext

    def set_extension_enabled(self, ext_id, enabled):
        ext = self.extensions[ext_id]
        ext.enabled = enabled
        self._save_records()
        if enabled:
            self.start_background(ext)
        else:
            self.vpn.let_go(ext_id)
            self.stop_background(ext_id)

    def remove_extension(self, ext_id):
        self._removed.add(ext_id)
        self.vpn.let_go(ext_id)
        self._dirty_storage.discard(ext_id)  # (a change it made just now isn't written back once it's gone)
        self._ext_storage.pop(ext_id, None)
        self.stop_background(ext_id)
        ext = self.extensions.pop(ext_id, None)
        self._save_records()
        if ext is not None:
            shutil.rmtree(ext.path, ignore_errors=True)
        self._storage_file(ext_id).unlink(missing_ok=True)
        self._menu_file(ext_id).unlink(missing_ok=True)
        self._ext_storage.pop(ext_id, None)
        self.menus.pop(ext_id, None)
        self.net.forget(ext_id)

    def open_options(self, ext_id):
        ext = self.extensions.get(ext_id)
        if ext is not None and ext.options_page:
            self.browser.open_url(ext.url(ext.options_page))

    def _save_records(self):
        self.store.settings["userscripts"] = [s.to_record() for s in self.scripts.values()]
        self.store.settings["extensions"] = [{"id": e.id, "enabled": e.enabled} for e in self.extensions.values()]
        self.store.schedule_save()
        self._reinstall_all()
        self.net.rebuild()
        self.changed.emit()
        self.badges_changed.emit()

    # --- Background pages ---------------------------------------------------------------------------

    def _start_backgrounds(self):
        for ext in self.extensions.values():
            if ext.enabled:
                self.start_background(ext)

    def start_background(self, ext):
        # (one that's off stays off: updated while it was, its page ran, and turning it on then did nothing)
        if not ext.enabled or not ext.background or ext.id in self.backgrounds or not self.profiles:
            return
        page = webengine.new_page(self.profiles[0], self)
        self.attach_page(page, extension_page=True)
        if ext.id in self._just_installed:
            details = self._just_installed.pop(ext.id)
            page.loadFinished.connect(lambda ok, e=ext.id: QTimer.singleShot(
                300, lambda: self.broadcast("installed:" + e, [details], only_extension=e)))
        page.load(QUrl(ext.url(BACKGROUND_PAGE)))
        self.backgrounds[ext.id] = page

    def stop_background(self, ext_id):
        for key in (ext_id, f"{ext_id}#offscreen"):
            page = self.backgrounds.pop(key, None)
            if page is not None:
                page.deleteLater()

    def shutdown(self):
        self._flush_storage()
        self.vpn.shutdown()
        for port_id in [i for i, p in self._ports.items() if p.get("native") is not None]:
            self._close_port(port_id, [])  # helper programs end with the browser
        for reply in list(self._xhrs.values()):
            reply.abort()
        for ext_id in list(self.backgrounds):
            page = self.backgrounds.pop(ext_id)
            if not sip.isdeleted(page):
                sip.delete(page)  # before the profile goes, or Qt complains
