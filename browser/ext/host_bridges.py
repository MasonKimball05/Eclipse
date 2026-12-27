# The line between a page and Eclipse for extensions and userscripts: one bridge for each page or isolated world, and
# the origins it goes by.

import json

from PyQt6.QtCore import pyqtSignal, pyqtSlot, QObject, QUrl

REPLY_TIMEOUT_MS = 10_000
EXT, USERSCRIPT = "ext", "us"  # the two kinds of owner; they never share a world, a token or an API


def _origin(url: QUrl) -> str:
    """A URL's origin as a page sees it (location.origin): scheme://host[:port], or "null"."""
    scheme = url.scheme()
    if scheme == "blob":
        return _origin(QUrl(url.path()))
    if scheme == "file":
        return "file://"
    if scheme not in ("http", "https", "ws", "wss", "ftp", "pbext") or not url.host():
        return "null"  # data:, about: and the like have no origin of their own
    host = url.host(QUrl.ComponentFormattingOption.FullyEncoded)
    if ":" in host:
        host = f"[{host}]"  # an IPv6 address
    port = url.port()
    default = {"http": 80, "https": 443, "ws": 80, "wss": 443, "ftp": 21}.get(scheme, -1)
    return f"{scheme}://{host}" + (f":{port}" if port not in (-1, default) else "")


def _subframes(page):
    """Every frame of a page but the top one, each with the frame it sits in."""
    stack = [(child, page.mainFrame()) for child in page.mainFrame().children()]
    while stack:
        frame, parent = stack.pop()
        stack.extend((child, frame) for child in frame.children())
        yield frame, parent


def _site_origin(url: str) -> str:
    """A web page's origin (scheme, host and port), for activeTab: "" for anything else."""
    q = QUrl(url)
    if q.scheme() not in ("http", "https"):
        return ""
    return f"{q.scheme()}://{q.host().lower()}:{q.port(443 if q.scheme() == 'https' else 80)}"


class PageBridge(QObject):
    """One page's connection to the runtime."""
    event = pyqtSignal(str, str)  # (kind, JSON payload) → listeners in the page

    def __init__(self, host, page):
        super().__init__(page)
        self.host = host
        self.page = page

    @property
    def extension_id(self) -> str | None:
        url = self.page.url()
        return url.host() if url.scheme() == "pbext" else None

    @property
    def owner(self) -> str | None:
        """The extension or userscript this caller may act for (None: nobody, e.g. a website)."""
        return self.extension_id

    @property
    def kind(self) -> str | None:
        """EXT, USERSCRIPT, or None for a caller that may use no API at all."""
        return EXT if self.extension_id else None

    def send(self, kind, payload):
        if self.owner is None:
            return  # a website's own page: nothing of ours listens there
        # Events named for one extension ("storage:<id>") only go to that extension
        if ":" in kind and not kind.startswith("port") and kind.rsplit(":", 1)[1] != self.owner:
            return
        self.event.emit(kind, json.dumps(payload))

    @pyqtSlot(str, str, result=str)
    def call(self, method, args_json):
        try:
            value = self.host.dispatch(self, method, json.loads(args_json))
            return json.dumps({"value": value})
        except Exception as error:  # reported to the calling script as a rejected promise
            return json.dumps({"error": f"{type(error).__name__}: {error}"})


class WorldBridge(PageBridge):
    """One extension's (or userscript's) isolated world in one frame of a page."""

    def __init__(self, host, page, owner_kind, owner, world, frame):
        super().__init__(host, page)
        self._kind = owner_kind
        self._owner = owner
        self.world = world
        self.frame = frame  # "top", or the random name the runtime gave a subframe
        # Which of the page's frames this is (found by the host; see ExtensionHost._locate), its
        # parent (whose origin an about:blank frame shares), and chrome's frameId for it
        self.qframe = None
        self.parent = None
        self.frame_id = 0 if frame == "top" else None
        self.backlog = []  # a subframe's calls from before it was found

    @property
    def located(self) -> bool:
        return self.frame_id is not None

    @property
    def kind(self):
        return self._kind

    @property
    def extension_id(self):
        return None  # content scripts aren't extension pages (runtime.sendMessage skips them)

    @property
    def owner(self):
        return self._owner

    def _run(self, code):
        if self.frame == "top":
            self.page.runJavaScript(code, self.world)
            return
        if self.qframe is not None:
            self.qframe.runJavaScript(code, self.world)
            return
        # A subframe not found yet: every frame checks the name
        for frame, _parent in _subframes(self.page):
            frame.runJavaScript(code, self.world)

    def send(self, kind, payload):
        # Only what concerns this world: its extension's events, and replies to its own calls
        if not (kind.endswith(":" + self._owner) or kind in ("reply", "xhr") or kind.startswith("port")):
            return
        self._run(f"window.__pbEvent && window.__pbEvent({json.dumps(self.frame)}, {json.dumps(kind)}, "
                  f"{json.dumps(json.dumps(payload))})")

    def answer(self, call_id: int, raw):
        self._run(f"window.__pbReply && window.__pbReply({json.dumps(self.frame)}, {call_id}, {json.dumps(raw)})")


class ExternalBridge(PageBridge):
    """A website listed in an extension's externally_connectable, messaging it from its main world."""

    def __init__(self, host, page):
        super().__init__(host, page)
        self.calls: dict[int, int] = {}  # reply id → the page's call id

    @property
    def extension_id(self):
        return None

    @property
    def owner(self):
        return None  # can't use any chrome.* API, only message the extension

    @property
    def kind(self):
        return None

    def send(self, kind, payload):
        if kind == "reply" and payload["id"] in self.calls:
            self.page.runJavaScript(f"window.__pbExternalReply && window.__pbExternalReply("
                                    f"{self.calls.pop(payload['id'])}, {json.dumps(json.dumps(payload['value']))})", 0)
