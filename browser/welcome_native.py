# The welcome (and importing from another browser) in a window drawn by SwiftUI: native/Sources/Welcome.swift. It goes
# through the same steps as the Qt one (welcome.py, import_screen.py), says the same words, and brings things over with
# the same Importer. This holds where it's up to and does what's pressed; Swift draws it.

import time
from pathlib import Path

from PyQt6 import sip
from PyQt6.QtCore import QObject, QTimer, pyqtSignal
from PyQt6.QtGui import QPixmap

from . import brand, import_screen, mac_permissions, macos, motion, native, welcome
from .theme import PALETTE, make_theme

SYMBOLS = {
    "ph.arrow-square-in": "square.and.arrow.down", "ph.palette": "paintpalette", "ph.compass": "safari",
    "ph.lock-simple": "lock", "ph.star": "star", "ph.push-pin": "pin", "ph.archive": "archivebox",
    "ph.arrows-left-right": "arrow.left.arrow.right", "ph.plus": "plus", "ph.user-circle": "person.crop.circle",
    "ph.magnifying-glass": "magnifyingglass", "ph.pencil-simple": "pencil", "ph.lightning": "bolt",
    "ph.columns": "rectangle.split.2x1", "ph.app-window": "macwindow", "ph.book-open": "book",
    "ph.ghost": "eyeglasses", "ph.shield-check": "checkmark.shield", "ph.arrow-counter-clockwise": "arrow.counterclockwise",
    "ph.keyboard": "keyboard", "ph.video-camera": "video", "ph.microphone": "mic", "ph.map-pin": "mappin.and.ellipse",
    "ph.monitor-play": "rectangle.inset.filled.badge.record"}
WIDTH, HEIGHT = 580, 580


def look(theme) -> dict:
    """The colors the little window in the pictures is drawn in."""
    return {"stops": [c.name() for c in theme.stops], "text": theme.text.name(), "accent": theme.accent.name(),
            "accent_text": theme.accent_text.name(), "panel": theme.panel.name(), "panel_text": theme.panel_text.name(),
            "on_accent": theme.on_accent.name(), "dark": bool(theme.dark)}


class NativeWelcome(QObject):
    """tour=True: all of it. Else only the importing. stage is the import step's: "pick", "choose", "going", "done"."""
    closed = pyqtSignal()

    def __init__(self, window, tour=False):
        super().__init__(window)
        self.window_, self.tour = window, tour
        self.found = welcome.sources(window)
        self.found_one = any(source["kind"] != "file" for source in self.found)
        self.steps = welcome.tour_steps(self.found_one) if tour else ["import"]
        self.at, self.stage, self.source, self.importer = 0, "pick", None, None
        self.things = self.passwords = False
        self.said, self.results = "", []
        self._asked = set()  # (macOS asks only once: from then on it's for System Settings)
        self._default_asked = False
        self._watch = QTimer(self, interval=1000, timeout=self._look_again)
        heading, about = import_screen.grid_words()
        icons = {f"browser:{i}": native.png(import_screen.browser_icon(s["name"], window.theme).pixmap(128, 128))
                 for i, s in enumerate(self.found)}
        icons["eclipse"] = native.png(QPixmap.fromImage(brand.icon_image(384, tile=True)))
        permissions = welcome.permissions_words()
        self.page = native.NativePage({
            "page": "welcome", "title": f"Welcome to {brand.NAME}" if tour else "Import from Another Browser",
            "width": WIDTH, "height": HEIGHT if tour else HEIGHT - 40, "min_width": WIDTH, "min_height": HEIGHT - 40,
            "tour": tour, "steps": self.steps, "icons_add": icons,
            "words": {step: {**words, "rows": [{"symbol": SYMBOLS[icon], "text": text, "keys": keys}
                                               for icon, text, keys in words["rows"]]}
                      for step, words in (welcome.tour_words(window, self.found_one) if tour else {}).items()},
            "grid_title": heading, "grid_about": about,
            "sources": [{"name": s["name"], "what": s["what"]} for s in self.found],
            "palette": [{"name": name, "color": color} for name, color in PALETTE],
            "permissions_title": permissions[0], "permissions_about": permissions[1],
            **self._state(), **native.theme_state(window.theme)}, self)
        self.page.action.connect(self._act)
        self.page.closed.connect(self._gone)

    # --- For the feature, as the Qt one has them ------------------------------------------------------------------

    @property
    def step(self) -> str:
        return self.steps[self.at]

    def go_to(self, step):
        if step in self.steps:
            self._to(self.steps.index(step))

    def raise_(self):
        self.page.front()

    def activateWindow(self):
        pass  # (front() does both)

    def close(self):
        self.page.close()

    def _gone(self):
        self._watch.stop()
        self.closed.emit()
        self.deleteLater()

    # --- What it shows ---------------------------------------------------------------------------------------------

    @property
    def can_import(self) -> bool:
        return self.stage == "choose" and (self.things or self.passwords)

    def _buttons(self) -> dict:
        last, stage = self.at == len(self.steps) - 1, self.stage if self.step == "import" else ""
        return {
            "back_shown": self.tour or stage == "choose",
            "back": stage != "going" and (self.at > 0 or stage == "choose"),
            "skip_shown": self.tour and stage in ("pick", "choose", "going"),
            "go_shown": stage != "pick",
            "go": stage != "going" and (stage != "choose" or self.can_import),
            "go_text": {"choose": "Import", "going": "Importing…"}.get(stage) or
            ("Get Started" if self.step == "hello" else "Done" if last and not self.tour else
             "Start Browsing" if last else "Continue")}

    def _import_state(self) -> dict:
        if self.source is None:
            return {"chosen": -1, "results": []}
        title, about, note = import_screen.choose_words(self.source)
        if self.stage == "going":
            title, about, note = "Bringing it over…", self.said, ""
        elif self.stage == "done":
            (title, about), note = import_screen.landed_words(self.results), ""
        file = self.source.get("file")
        return {"chosen": self.found.index(self.source), "import_title": title, "import_about": about, "import_note": note,
                "from_file": import_screen.from_file(self.source), "things": self.things,
                "things_text": Path(file).name if file else "Choose the File…"
                if import_screen.from_file(self.source) else self.source["what"],
                "has_passwords": self.source["passwords"], "passwords": self.passwords,
                "worked": any(ok for ok, _text in self.results),
                "results": [{"ok": ok, "text": text} for ok, text in self.results]}

    def _permissions(self) -> dict:
        rows = []
        for kind, (icon, name, use, _pane) in mac_permissions.KINDS.items():
            now = mac_permissions.status(kind)
            settings = now == mac_permissions.DENIED or kind in self._asked
            rows.append({"kind": kind, "symbol": SYMBOLS[icon], "name": name, "use": use,
                         "said": {mac_permissions.ALLOWED: "Allowed", mac_permissions.DENIED: "Not allowed"}.get(now, ""),
                         "allowed": now == mac_permissions.ALLOWED,
                         "button": "" if now == mac_permissions.ALLOWED else "Open Settings…" if settings else "Allow…"})
        return {"permissions": rows, "can_ask": mac_permissions.can_ask(),
                "permissions_note": "" if mac_permissions.can_ask() else
                f"{brand.NAME} is running from a terminal here: macOS only asks for the built app."}

    def _yours(self) -> dict:
        window, space = self.window_, self.window_.store.active_space
        others = [make_theme(color, dark=window.theme.dark) for _name, color in PALETTE[1:4]
                  if color.lower() != window.theme.accent.name().lower()]
        return {"is_default": macos.is_ours(macos.default_browser()), "default_asked": self._default_asked,
                "space": space.name, "color": space.color,
                "looks": [look(theme) for theme in (window.theme, *others[:2])]}

    def _state(self) -> dict:
        state = {"step": self.step, "stage": self.stage, **self._buttons(), **self._import_state()}
        if self.tour:  # (the Space an import has made yours: the starter one may have made way)
            state |= self._yours()
        if self.step == "permissions":
            state |= self._permissions()
        return state

    def _show(self):
        self.page.update(self._state())

    # --- Going through it ------------------------------------------------------------------------------------------

    def _to(self, at):
        self.at = at
        self._watch.start() if self.step == "permissions" else self._watch.stop()
        self._show()

    def _next(self):
        self._to(self.at + 1) if self.at + 1 < len(self.steps) else self.page.close()

    def _act(self, name, event):
        buttons = self._buttons()
        if name == "go" and buttons["go"] and buttons["go_shown"]:
            self.bring_over() if self.step == "import" and self.stage == "choose" else self._next()
        elif name == "skip" and buttons["skip_shown"]:
            self._next()
        elif name == "back" and buttons["back"]:
            self.start_over() if self.step == "import" and self.stage != "pick" else self._to(self.at - 1)
        elif name == "another" and self.stage == "done":
            self.start_over()
        elif name == "pick" and self.stage != "going" and 0 <= (index := event.get("index", -1)) < len(self.found):
            self.pick(self.found[index])
        elif name in ("things", "passwords") and self.stage == "choose":
            self._toggle(name)
        elif name == "default":
            self._default_asked = True
            self.window_.set_as_default_browser()
            self._show()
        elif name == "color" and event.get("color") in [color for _name, color in PALETTE]:
            self.window_.set_space_color(self.window_.store.active_space, event["color"])
            self.page.update({**self._state(), **native.theme_state(self.window_.theme)})
        elif name == "permission" and event.get("kind") in mac_permissions.KINDS:
            self._permission(event["kind"])
        elif name == "focus" and self.step in ("yours", "permissions"):
            self._show()  # (back from System Settings, or macOS's own question)

    # --- What macOS asks first --------------------------------------------------------------------------------------

    def _look_again(self):
        self.page.update(self._permissions())

    def _permission(self, kind):
        if not mac_permissions.can_ask() or mac_permissions.status(kind) == mac_permissions.ALLOWED:
            return
        if mac_permissions.status(kind) == mac_permissions.DENIED or kind in self._asked:
            mac_permissions.open_settings(kind)
            return
        if kind == "screen":
            self._asked.add(kind)
        mac_permissions.ask(kind, lambda: None if sip.isdeleted(self) else self._look_again())

    # --- Bringing things over --------------------------------------------------------------------------------------

    def start_over(self):
        if self.stage != "going":
            self.stage, self.source, self.results = "pick", None, []
            self._show()

    def pick(self, source):
        source.pop("file", None)  # (chosen the last time round)
        self.source, self.stage, self.results = source, "choose", []
        self.things = not import_screen.from_file(source)
        self.passwords = bool(source["passwords"])
        self._show()

    def _toggle(self, name):
        if name == "passwords":
            self.passwords = self.source["passwords"] and not self.passwords
        elif not import_screen.from_file(self.source):
            self.things = not self.things
        else:
            path = import_screen.choose_file(None)
            if sip.isdeleted(self) or self.stage != "choose":  # (closed, or gone back, with the picker up)
                return
            if path:
                self.source["file"] = path
            self.things = bool(self.source.get("file"))
        self._show()

    def bring_over(self):
        if not self.can_import:
            return
        window, importer = self.window_, import_screen.Importer(self.window_, self.source, self.things, self.passwords)
        self.importer, self.stage, self.said = importer, "going", ""
        importer.step.connect(self._say)

        def finished():  # (said here if it's there to see, else by the browser's window)
            gone = sip.isdeleted(self)
            if gone or not self.page.is_open() or self.step != "import":
                window.toast(import_screen.said_elsewhere(importer))
            if not gone:
                self.importer, self.stage, self.results = None, "done", list(importer.results)
                self._show()
        began = time.monotonic()

        def soon():
            left = 0 if motion.reduced() else import_screen.AT_LEAST_MS - (time.monotonic() - began) * 1000
            QTimer.singleShot(max(0, int(left)), finished)
        importer.finished.connect(soon)
        self._show()
        importer.start()

    def _say(self, text):
        self.said = text
        self._show()

