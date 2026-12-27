# Downloads, at the foot of the sidebar on the left: a click opens the window (⌥⌘L). While something's coming in a ring
# round it fills, and once it's there a dot stays until you've looked. It gives way on a sidebar too narrow for it and
# SPACE_SHOWN Spaces (sidebar.py's _fit_switcher), but not while something's downloading; the search button's panel has
# Downloads too. Right-click it to hide it, or Settings → General.
#
# With the sidebar hidden and the top bar on, another at the bar's end does the same, there only while something's coming
# and LINGER_MS after (its dot, to click), whether or not the sidebar's out over the page: the address would jump about.

from PyQt6 import sip
from PyQt6.QtCore import QPoint, QRectF, QTimer, Qt
from PyQt6.QtGui import QColor, QPainter, QPen

from . import motion
from .features import Feature
from .sidebar_common import IconButton

SETTING = "sidebar_downloads"
TIP = "Downloads (⌥⌘L)"
LINGER_MS = 8000
UNKNOWN = 0.25  # (how much of the ring's filled when nobody's said how big the file is)


def progress(items) -> tuple[int, float | None]:
    """How many of `items` are still coming, and how far along they are together (None: they don't all say)."""
    running = [i for i in items if i.state == "running"]
    parts = [i.fraction for i in running]
    if not running or any(p is None for p in parts):
        return len(running), None
    return len(running), sum(parts) / len(parts)


class DownloadsButton(IconButton):
    def __init__(self):
        super().__init__("ph.download-simple", TIP)
        self.setProperty("gives_way", True)
        self.running, self.part, self.new = 0, None, False
        self.accent = QColor("#888")

    @property
    def busy(self) -> bool:
        return self.running > 0

    def say(self, running, part):
        self.running, self.part = running, part
        tip = TIP
        if running:
            tip += f"\n{running} downloading" + (f", {round(part * 100)}%" if part is not None else "")
        elif self.new:
            tip += "\nFinished since you last looked"
        if tip != self.toolTip():
            self.setToolTip(tip)
        self.update()

    def paintEvent(self, event):
        super().paintEvent(event)
        if not self.running and not self.new:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if self.running:
            ring, track = QRectF(self.rect()).adjusted(2, 2, -2, -2), QColor(self.accent)
            track.setAlphaF(0.25)
            p.setPen(QPen(track, 2))
            p.drawEllipse(ring)
            p.setPen(QPen(self.accent, 2, cap=Qt.PenCapStyle.RoundCap))
            p.drawArc(ring, 90 * 16, -round(360 * 16 * (UNKNOWN if self.part is None else self.part)))
        else:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(self.accent)
            p.drawEllipse(QRectF(self.width() - 8, 3, 5, 5))
        p.end()


class DownloadsButtonFeature(Feature):
    name = "downloads_button"

    def __init__(self, window):
        super().__init__(window)
        self.button, self._watched = None, set()
        self.in_bar, self._bar_shown = None, False
        self._linger = QTimer(window, singleShot=True, interval=LINGER_MS, timeout=self._lingered)

    def sidebar_buttons(self):
        self.button = self._made()
        self.button.setProperty("off", not self.has(SETTING))
        if not self.has(SETTING):  # (never shown here: not in the sidebar yet, it'd be a window of its own)
            self.button.hide()
        return [self.button]

    def _made(self):
        button = DownloadsButton()
        button.clicked.connect(self.open)
        button.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        button.customContextMenuRequested.connect(lambda pos: self._menu(button, pos))
        return button

    def theme_changed(self):
        for button in (self.button, self.in_bar):
            if button is not None:
                button.set_color(self.window.theme.text)
                button.accent = QColor(self.window.theme.accent)
                button.update()

    def ready(self):
        top = self.window.feature("top_bar")
        if top is not None and top.bar is not None:
            self.in_bar = self._made()
            self.in_bar.hide()
            top.bar.row.insertWidget(top.bar.row.indexOf(top.bar.add_btn), self.in_bar)
        self.theme_changed()

    def open(self):
        self.window.show_downloads()

    def looked(self):
        if self.button is None:
            return
        self.button.new = False
        self._linger.stop()
        self.refresh()

    def _menu(self, button, pos):
        window, menu = self.window, self.window._menu()
        window._act(menu, "ph.download-simple", "Show Downloads", self.open)
        window._act(menu, "ph.folder-open", "Open Downloads Folder", lambda: window.downloads_window.open_downloads_folder())
        menu.addSeparator()
        window._act(menu, "ph.eye-slash", "Hide This Button", self.hide)
        menu.exec(button.mapToGlobal(pos))

    # --- What's coming ---------------------------------------------------------------------------------------

    def _items(self) -> list:
        listed = self.window._downloads
        return [i for i in listed.items if not getattr(i, "private", False)] if listed is not None else []

    def downloads_listed(self):
        for item in self._items():
            if id(item) not in self._watched:
                self._watched.add(id(item))
                item.changed.connect(lambda item=item: self._changed(item))
                item.destroyed.connect(lambda _=None, key=id(item): self._watched.discard(key))
        self.refresh()

    def _changed(self, item):
        if item.state == "done" and not getattr(item, "_seen_done", False):
            item._seen_done = True
            self.button.new = not self._showing()
            if self.button.new:
                self._linger.start()
        self.refresh()

    def _showing(self) -> bool:
        """The Downloads window's open: what's finished is seen there."""
        window = self.window
        shown = window._native_downloads or window._downloads
        return shown is not None and shown.isVisible()

    def refresh(self):
        button = self.button
        if button is None:
            return
        was = button.busy
        button.say(*progress(self._items()))
        if button.busy != was:
            self.window.sidebar._fit_switcher()  # (out while something's coming, whatever the width)
        if self.in_bar is not None:
            self.in_bar.new = button.new
            self.in_bar.say(button.running, button.part)
            self.place()

    # --- In the top bar --------------------------------------------------------------------------------------

    def place(self):
        """In the bar or not, as things are now (the top bar asks too, as the sidebar comes or goes)."""
        button, window = self.in_bar, self.window
        if button is None or sip.isdeleted(button):
            return
        away = window.sidebar.isHidden() or window.floating_sidebar.active
        shown = away and self.has(SETTING) and (button.busy or self._linger.isActive())
        if shown != self._bar_shown:
            self._bar_shown = shown
            motion.fade(button, shown)
            button.parentWidget().layout().activate()  # (where it goes, now: a download's icon flies there)

    def _lingered(self):
        if self.in_bar is not None and self.in_bar.underMouse():
            self._linger.start()  # (you're about to click it)
        else:
            self.place()

    # --- Whether it's there ----------------------------------------------------------------------------------

    def has(self, setting) -> bool:
        return bool(self.window.store.settings.get(setting, True))

    def set_button(self, setting, on):
        self.window.store.settings[setting] = on
        self.window.store.schedule_save()
        self.button.setProperty("off", not on)
        self.window.sidebar._fit_switcher()
        self.place()

    def hide(self):
        self.set_button(SETTING, False)
        self.window.toast("Hidden. Settings → General brings it back", lambda: self.set_button(SETTING, True))


FEATURE = DownloadsButtonFeature
