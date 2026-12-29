# Bringing things over from another browser: a grid of the browsers on this computer, each with its own icon; pick one,
# choose what comes (bookmarks, history, passwords; Arc's Spaces and tabs), and watch it arrive. The welcome's import
# step is this, and so is Settings → General → Import…, File → Import from Another Browser… and ⌘T (welcome.py).
#
# Nothing is brought over unless you say so, and passwords only after macOS asks you about that browser's key. The
# reading's on a thread of its own (a big history takes a second), and goes on if the window's closed: a toast then
# says what came.

import logging
import math
import os
import threading
import time
from pathlib import Path

from PyQt6 import sip
from PyQt6.QtCore import QFileInfo, QObject, QPointF, QRectF, QSize, Qt, QThread, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QIcon, QPainter, QPen, QPixmap
from PyQt6.QtWidgets import (QAbstractButton, QFileDialog, QFileIconProvider, QFrame, QGridLayout, QHBoxLayout, QLabel,
                             QPushButton, QScrollArea, QSizePolicy, QStackedWidget, QVBoxLayout, QWidget)
import qtawesome as qta

from . import brand, browser_import, motion, password_store, shortcuts
from .browser_import import SAFARI
from .models import Folder
from .theme import rgba
from .theme import ink as as_ink

HEIGHT = 392  # (the same whichever part's showing, so the window stands still)
COLUMNS = 3
TILE = 124
ICON = 52
ARRIVE_MS, STAGGER_MS = 380, 45
AT_LEAST_MS = 1100  # (reading a small profile takes no time: what's happening would only flash by)
# A Mac app's name, where it isn't the browser's
APP_NAMES = {"Chrome": "Google Chrome", "Brave": "Brave Browser", "Edge": "Microsoft Edge",
             "Zen": ("Zen", "Zen Browser")}


def _count(n, word):
    return f"{n:,} {word}{'' if n == 1 else 's'}"


def _exported(name) -> str:
    return (f"For passwords, export them from {name}'s password manager, then choose that file in Settings → Passwords & "
            "Passkeys → Import.")


def sources(window) -> list[dict]:
    """What could come over from this computer: {name, what, kind, passwords, note}, the browsers here first."""
    with_passwords = set(password_store.browsers_installed())
    found = []
    arc = window.feature("arc_import")
    if arc is not None:
        from .arc_import import arc_installed
        if arc_installed():
            found.append({"name": "Arc", "what": "Spaces, tabs and history", "kind": "arc",
                          "passwords": "Arc" in with_passwords})
    for name in browser_import.chromium_installed():
        source = {"name": name, "what": "Bookmarks and history", "kind": "chromium", "passwords": name in with_passwords}
        if not browser_import.has_bookmarks(name):
            source["what"] = "History"
            if name == "Dia":
                source["note"] = "Dia locks its pinned tabs with a key of its own, so they can't come over."
        if password_store.WINDOWS or password_store.LINUX:
            source["note"] = _exported(name)
        found.append(source)
    for name in browser_import.firefox_installed():
        found.append({"name": name, "what": "Bookmarks and history", "kind": "firefox", "passwords": False,
                      "note": _exported(name)})
    if browser_import.safari_installed():
        readable = os.access(SAFARI / "Bookmarks.plist", os.R_OK)
        try:
            readable = readable and bool((SAFARI / "Bookmarks.plist").read_bytes()[:1])
        except OSError:
            readable = False  # (macOS's Full Disk Access: Safari's own files aren't Eclipse's to read)
        passwords = ("For passwords: in the Passwords app, File → Export All Passwords, then choose that file in "
                     "Settings → Passwords & Passkeys → Import.")
        found.append({"name": "Safari", "kind": "safari" if readable else "safari-file", "passwords": False,
                      "what": "Bookmarks and history" if readable else "Bookmarks",
                      "note": passwords if readable else
                      "First, in Safari: File → Export → Bookmarks…, then choose that file here.\n" + passwords})
    found.append({"name": "Another Browser", "what": "From a bookmarks file", "kind": "file", "passwords": False,
                  "note": "Nearly every browser can export its bookmarks as an HTML file, often from its bookmarks "
                          "manager. Choose that file here."})
    return found


LINUX_ICONS = {"Chrome": ("google-chrome", "com.google.Chrome"), "Brave": ("brave-browser", "brave-desktop", "com.brave.Browser"),
               "Edge": ("microsoft-edge", "com.microsoft.Edge"), "Firefox": ("firefox", "org.mozilla.firefox", "firefox_firefox"),
               "Zen": ("zen-browser", "zen", "app.zen_browser.zen"), "Chromium": ("chromium", "chromium_chromium", "org.chromium.Chromium")}
PROGRAMS = {"Chrome": "chrome", "Brave": "brave", "Edge": "msedge"}  # (Windows': the rest are their names)


def _windows_program(name) -> str | None:
    """Where a browser's installed on Windows, from its App Paths entry, or None."""
    import winreg
    program = PROGRAMS.get(name, name.split()[0].lower()) + ".exe"
    for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        try:
            path = winreg.QueryValue(root, rf"Software\Microsoft\Windows\CurrentVersion\App Paths\{program}").strip('"')
        except OSError:
            continue
        if Path(path).exists():
            return path
    return None


def browser_icon(name, theme):
    """A browser's own icon, from its app; a globe if the app isn't here (its files can outlive it)."""
    if password_store.WINDOWS and (program := _windows_program(name)):
        return QFileIconProvider().icon(QFileInfo(program))
    if password_store.LINUX:
        for each in LINUX_ICONS.get(name, (name.lower(),)):
            if not (found := QIcon.fromTheme(each)).isNull():
                return found
    names = APP_NAMES.get(name, name)
    for folder in (Path("/Applications"), Path.home() / "Applications", Path("/System/Cryptexes/App/System/Applications")):
        for each in (names,) if isinstance(names, str) else names:
            app = folder / f"{each}.app"
            if app.exists():
                return QFileIconProvider().icon(QFileInfo(str(app)))
    return qta.icon("ph.file-arrow-up" if name == "Another Browser" else "ph.globe", color=theme.accent_text)


# --- The work ---------------------------------------------------------------------------------------------------

def _hand_over(found, thread):
    """Tabs read on a worker thread, made the main thread's (each is a QObject, which belongs to one)."""
    def move(nodes):
        for node in nodes:
            move(node.children) if isinstance(node, Folder) else node.moveToThread(thread)
    move(getattr(found, "favorites", []))
    for space in found.spaces:
        move(space.pinned)
        move(space.today)


def _read(source):
    kind = source["kind"]
    if kind == "arc":
        from .arc_import import read_arc
        return read_arc()
    if kind == "chromium":
        return browser_import.read_chromium(source["name"])
    if kind == "firefox":
        return browser_import.read_firefox(source["name"])
    if kind == "safari":
        return browser_import.read_safari()
    found = browser_import.read_bookmarks_file(Path(source["file"]),
                                               "Safari" if kind == "safari-file" else "Imported Bookmarks")
    found.adds = kind == "file"
    return found


class Importer(QObject):
    """One browser's things coming over: its bookmarks and history (or Arc's setup), then its passwords. The app's,
    not the screen's: closed while macOS asks for the browser's key, the rest still comes.

    results: [(it worked, what came or why not)]"""
    step = pyqtSignal(str)
    finished = pyqtSignal()
    _back = pyqtSignal(object)  # (something to call on the main thread)

    def __init__(self, window, source, things=True, passwords=False):
        super().__init__(window)
        self.window_, self.source, self.things, self.passwords = window, dict(source), things, passwords
        self.results = []
        self._back.connect(lambda call: call())

    def start(self):
        self._things() if self.things else self._ask_for_key()

    def _off_thread(self, work, then):
        """then(result, error) on the main thread, once work() is done on another."""
        main = QThread.currentThread()

        def run():
            result = error = None
            try:
                result = work()
                if hasattr(result, "spaces"):
                    _hand_over(result, main)
            except Exception as problem:  # (a damaged file, or one shaped other than expected: said, never nothing)
                logging.getLogger(__name__).warning("Importing from %s", self.source["name"], exc_info=True)
                error = problem
            if not sip.isdeleted(self):  # (quit meanwhile)
                self._back.emit(lambda: then(result, error))
        threading.Thread(target=run, daemon=True).start()

    def _things(self):
        self.step.emit(f"Reading from {self.source['name']}: {self.source['what']}…"
                       if self.source["kind"] != "file" else "Reading your bookmarks…")
        self._off_thread(lambda: _read(self.source), self._bring_in)

    def _bring_in(self, found, error):
        try:
            if error is not None:
                raise error
            if self.source["kind"] == "arc":
                self.window_.feature("arc_import").bring_in(found)
                self.results += [(True, _count(len(found.spaces), "Space")), (True, _count(found.tab_count, "tab"))]
            else:
                self._apply(found)
                self.results += [(True, _count(found.bookmark_count, "bookmark"))] if found.bookmark_count else []
            if found.history:
                self.results.append((True, _count(len(found.history), "page") + " of history"))
            if not self.results:
                self.results.append((False, f"{self.source['name']} has nothing to bring"
                                     if self.source["kind"] != "file" else "There are no bookmarks in that file"))
        except Exception as problem:  # (the passwords can still come)
            why = (f"{self.source['name']} is using its files: quit it, then try again"  # (Windows lets one hold them)
                   if isinstance(problem, PermissionError) and self.source["kind"] in ("chromium", "firefox") else problem)
            self.results.append((False, f"{self.source['what']}: couldn't be brought over ({why})"))
        self._ask_for_key() if self.passwords else self._over()

    def _apply(self, found):
        window = self.window_
        before = list(window.store.all_tabs())
        browser_import.apply(window.store, found)
        remaining = set(map(id, window.store.all_tabs()))
        for tab in before:  # (bookmarks imported again: the old ones' pages go)
            if id(tab) not in remaining:
                window._remove_view(tab)
        if window.current_tab is not None and id(window.current_tab) not in remaining:
            window.current_tab = None
        window.apply_theme()
        window._restore_space_tab()

    def _ask_for_key(self):
        name = self.source["name"]
        self.step.emit(f"macOS is asking about {name}'s passwords: choose Allow…")

        def work():
            key = password_store.browser_secret(name)
            return None if key is None else password_store.read_browser(name, key)
        self._off_thread(work, self._save_passwords)

    def _save_passwords(self, rows, error):
        try:
            if error is not None:
                raise error
            if rows is None:
                self.results.append((False, "Passwords: not brought over (macOS wasn't allowed to share its key)"))
            else:
                brought = password_store.import_rows(rows, self.source["name"])
                added, changed, same = brought
                same += getattr(brought, "kept", 0)  # (here, and newer)
                self.results.append((True, _count(added + changed, "password") +
                                     (f" ({same:,} already here)" if same else "")))
        except Exception as problem:  # (locked, a damaged database: say so)
            self.results.append((False, f"Passwords: couldn't be brought over ({problem or 'locked'})"))
        self._over()

    def _over(self):
        self.finished.emit()
        self.deleteLater()

    @property
    def summary(self) -> str:
        return f"{self.source['name']}: " + ", ".join(text for _ok, text in self.results)


# --- What it says (this screen, and the native one: welcome_native.py) ---------------------------------------------

def from_file(source) -> bool:
    return source["kind"] in ("file", "safari-file")


def grid_words() -> tuple[str, str]:
    return ("Bring your things over", f"Which browser are you coming from? {brand.NAME} only copies: it stays as it is, and "
            "you can import again any time.")


def choose_words(source) -> tuple[str, str, str]:
    """(title, about, note) once a browser's picked."""
    notes = [source.get("note", "")]
    if source["passwords"]:
        notes.insert(0, f"For passwords, macOS asks about {source['name']}'s key: choose Allow.")
    return ("Bookmarks from a file" if source["kind"] == "file" else f"From {source['name']}",
            "They come as pinned tabs, in a Space of their own." if from_file(source) else "What should come with you?",
            shortcuts.for_here("\n".join(filter(None, notes))))


def landed_words(results) -> tuple[str, str]:
    """(title, about) once it's over."""
    worked = any(ok for ok, _text in results)
    return ("All here" if worked and all(ok for ok, _ in results) else "Most of it's here" if worked else
            "Nothing came over",
            "" if not worked else "Your bookmarks are pinned tabs, in a Space of their own."
            if any("bookmark" in text for _ok, text in results) else f"It's in {brand.NAME} now.")


def said_elsewhere(importer) -> str:
    """For the browser's window to say, when the screen isn't there to."""
    return f"Brought over from {importer.summary}" if any(ok for ok, _ in importer.results) else importer.summary


def choose_file(parent) -> str:
    return QFileDialog.getOpenFileName(parent, "Exported Bookmarks", os.path.expanduser("~/Downloads"),
                                       "Exported bookmarks (*.html *.htm)")[0]


# --- What it's drawn with -----------------------------------------------------------------------------------------

class Tile(QAbstractButton):
    """A browser to pick: its icon, its name and what it can bring. It grows into place, and lifts under the mouse."""

    def __init__(self, source, theme, parent=None):
        super().__init__(parent)
        self.source, self.theme = source, theme
        self.icon_ = browser_icon(source["name"], theme)
        self.arrived, self.lift = 1.0, 0.0
        self._arriving = QObject(self)  # (whose animation it is: the hover's own can run at the same time)
        self.setFixedHeight(TILE)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setProperty("own_focus", True)
        self.setAccessibleName(f"{source['name']}: {source['what']}")

    def arrive(self, after):
        if motion.reduced():
            return
        self._at(0.0)
        QTimer.singleShot(after, lambda: None if sip.isdeleted(self) else motion.animate(
            self._arriving, 0, 1, self._at, ARRIVE_MS, easing=motion.spring()))

    def _at(self, value):
        self.arrived = value
        self.update()

    def _lifted(self, value):
        self.lift = value
        self.update()

    def enterEvent(self, event):
        super().enterEvent(event)
        motion.animate(self, self.lift, 1, self._lifted, motion.FAST)

    def leaveEvent(self, event):
        super().leaveEvent(event)
        motion.animate(self, self.lift, 0, self._lifted, motion.FAST)

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.click()
        else:
            super().keyPressEvent(event)

    def sizeHint(self):
        return QSize(140, TILE)

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        theme, near = self.theme, max(0.0, self.arrived)
        p.setOpacity(min(1.0, near))
        size = 0.82 + 0.18 * min(1.0, near)  # (grown from its middle: moved up from below, its foot was cut off)
        p.translate(self.width() / 2, self.height() / 2)
        p.scale(size, size)
        p.translate(-self.width() / 2, -self.height() / 2)
        ink = QColor(theme.panel_text)
        fill = QColor(ink)
        fill.setAlphaF(0.05 + 0.05 * self.lift)
        active = self.hasFocus() or self.isDown()
        edge = QColor(theme.accent_text)
        edge.setAlphaF(0.9 if active else 0.55 * self.lift)
        p.setPen(QPen(edge, 1.5))
        p.setBrush(fill)
        p.drawRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), 14, 14)
        size = ICON * (0.8 + 0.2 * near) * (1 + 0.09 * self.lift) * (0.95 if self.isDown() else 1)
        middle = QPointF(self.width() / 2, 14 + ICON / 2 - 2 * self.lift)
        _draw_icon(p, self.icon_, middle, size, self.devicePixelRatioF())
        name = QFont(self.font())
        name.setPixelSize(13)
        name.setWeight(QFont.Weight.DemiBold)
        p.setFont(name)
        p.setPen(ink)
        across = QRectF(6, 74, self.width() - 12, 18)
        p.drawText(across, Qt.AlignmentFlag.AlignCenter, self.source["name"])
        about = QFont(self.font())
        about.setPixelSize(11)
        p.setFont(about)
        ink.setAlphaF(as_ink(ink, 0.65))
        p.setPen(ink)
        p.drawText(across.translated(0, 19), Qt.AlignmentFlag.AlignCenter,
                   p.fontMetrics().elidedText(self.source["what"], Qt.TextElideMode.ElideRight, int(across.width())))


def _draw_icon(p, icon, middle, size, ratio):
    # (drawn from one size, whatever the animation's at: asked for at each, it would be made again every frame)
    picture = icon.pixmap(QSize(96, 96), max(ratio, 2.0))
    p.drawPixmap(QRectF(middle.x() - size / 2, middle.y() - size / 2, size, size), picture, QRectF(picture.rect()))


class Journey(QWidget):
    """The browser on one side, Eclipse on the other, and what's coming over crossing between them."""
    DOTS = 7

    def __init__(self, theme, parent=None):
        super().__init__(parent)
        self.theme, self.icon_ = theme, None
        self.apart, self.flow, self.landed = 1.0, 0.0, 0.0
        self.state = "ready"  # (then going, done, failed)
        self.setFixedHeight(104)
        self._landing = QObject(self)
        self._tick = QTimer(self, interval=motion.FRAME_MS * 2, timeout=self._flow)
        self._moon = QPixmap.fromImage(brand.icon_image(192, tile=True))

    def show_browser(self, icon):
        self.icon_, self.state, self.landed = icon, "ready", 0.0
        self._tick.stop()
        motion.animate(self, 0, 1, self._part, 420, easing=motion.spring())

    def set_state(self, state):
        self.state = state
        if state == "going" and not motion.reduced():
            self._tick.start()
        else:
            self._tick.stop()
        if state in ("done", "failed"):
            motion.animate(self._landing, 0, 1, self._land, 420, easing=motion.spring())
        self.update()

    def hideEvent(self, event):
        super().hideEvent(event)
        self._tick.stop()

    def showEvent(self, event):
        super().showEvent(event)
        if self.state == "going" and not motion.reduced():
            self._tick.start()

    def _part(self, value):
        self.apart = value
        self.update()

    def _land(self, value):
        self.landed = value
        self.update()

    def _flow(self):
        self.flow = (self.flow + 0.016) % 1
        self.update()

    def paintEvent(self, _event):
        if self.icon_ is None:
            return
        p = QPainter(self)
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        middle, y, reach = self.width() / 2, self.height() / 2, 40 + 84 * self.apart
        left, right = middle - reach, middle + reach
        color = QColor(self.theme.accent_text)
        start, end = left + 42, right - 42
        p.setPen(Qt.PenStyle.NoPen)
        for i in range(self.DOTS if end > start else 0):
            at = (i + (self.flow if self.state == "going" else 0.5)) / self.DOTS
            shown = math.sin(math.pi * at) if self.state == "going" else 0.35  # (in from one, out into the other)
            color.setAlphaF(max(0.0, min(1.0, shown * self.apart)))
            p.setBrush(color)
            p.drawEllipse(QPointF(start + (end - start) * at, y), 3.2, 3.2)
        beat = 1 + 0.035 * math.sin(2 * math.pi * self.flow * 2) if self.state == "going" else 1.0
        ratio = self.devicePixelRatioF()
        _draw_icon(p, self.icon_, QPointF(left, y), 64, ratio)
        size = 68 * beat
        p.drawPixmap(QRectF(right - size / 2, y - size / 2, size, size), self._moon, QRectF(self._moon.rect()))
        if self.landed > 0:
            good = self.state == "done"
            p.setBrush(QColor("#30a14e" if good else "#d9822b"))
            badge = 13 * self.landed
            at = QPointF(right + 26, y + 24)
            p.drawEllipse(at, badge, badge)
            p.setPen(QPen(QColor("white"), 2.4 * min(1.0, self.landed), Qt.PenStyle.SolidLine,
                          Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            s = badge / 13
            marks = ([(-5, 0), (-1.5, 3.8), (5, -3.8)],) if good else ([(0, -6), (0, 1.5)], [(0, 5.6), (0, 5.7)])
            for mark in marks:
                p.drawPolyline([QPointF(at.x() + a * s, at.y() + b * s) for a, b in mark])


class Chip(QPushButton):
    """Something to pick: filled in with a check while it is, an outline with a plus while it isn't."""

    def __init__(self, text, theme):
        super().__init__(text)
        self.theme = theme
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setIconSize(QSize(13, 13))
        self.setFixedHeight(30)
        self.toggled.connect(lambda _: self._look())
        self._look()

    def _look(self):
        theme, on = self.theme, self.isChecked()
        self.setIcon(qta.icon("ph.check-bold" if on else "ph.plus", color=theme.accent_text if on else theme.panel_text))
        fill = rgba(theme.accent, 0.24) if on else "transparent"
        self.setStyleSheet(
            f"QPushButton {{ background: {fill}; color: {rgba(theme.panel_text)}; border-radius: 15px; "
            f"padding: 4px 14px 4px 11px; border: 1px solid {'transparent' if on else rgba(theme.panel_text, 0.22)}; }}"
            f"QPushButton:hover, QPushButton:focus {{ border: 1px solid {rgba(theme.accent_text)}; }}")


# --- The screen ------------------------------------------------------------------------------------------------------

class ImportScreen(QWidget):
    """stage: "pick" (the grid), "choose" (what comes from the one picked), "going", "done". Its buttons (Import, Back)
    are the window's it's in, which hears `changed`."""
    changed = pyqtSignal()

    def __init__(self, window, found, parent=None):
        super().__init__(parent)
        self.window_, self.found = window, found
        self.stage, self.source, self.importer = "pick", None, None
        self.things = self.passwords = None  # (the chips, for the browser picked)
        self._arrived = False
        self.setFixedHeight(HEIGHT)
        self.pages = QStackedWidget()
        self.pages.addWidget(self._grid_page())
        self.pages.addWidget(self._work_page())
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.pages)

    def sizeHint(self):
        return QSize(480, HEIGHT)  # (not the whole grid's: three rows of browsers made the welcome taller)

    def heightForWidth(self, _width):
        return HEIGHT

    def _hint(self, text="", centered=False):
        label = QLabel(text)
        label.setObjectName("Hint")
        label.setWordWrap(True)
        if centered:
            label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        return label

    def _grid_page(self):
        page = QWidget()
        v = QVBoxLayout(page)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(10)
        heading, about = grid_words()
        title = QLabel(heading)
        title.setObjectName("WelcomeTitle")
        title.setStyleSheet("font-size: 22px; font-weight: 600;")
        v.addWidget(title)
        v.addWidget(self._hint(about))
        v.addSpacing(4)
        inside = QWidget()
        inside.setObjectName("BrowserTiles")
        inside.setStyleSheet("#BrowserTiles { background: transparent; }")
        grid = QGridLayout(inside)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(12)
        self.tiles = []
        for i, source in enumerate(self.found):
            tile = Tile(source, self.window_.theme)
            tile.clicked.connect(lambda _=False, s=source: self.pick(s))
            grid.addWidget(tile, i // COLUMNS, i % COLUMNS)
            self.tiles.append(tile)
        for column in range(COLUMNS):
            grid.setColumnStretch(column, 1)
        grid.setRowStretch(grid.rowCount(), 1)
        # (with more browsers than fit, the grid scrolls: the window squeezed them to fit the screen)
        self.scroll = QScrollArea()
        self.scroll.setFocusPolicy(Qt.FocusPolicy.ClickFocus)  # (Tab goes to the browsers in it)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setStyleSheet("QScrollArea { background: transparent; }")
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.setWidgetResizable(True)
        self.scroll.setWidget(inside)
        self.scroll.viewport().setAutoFillBackground(False)
        v.addWidget(self.scroll, 1)
        return page

    def _work_page(self):
        page = QWidget()
        v = QVBoxLayout(page)
        v.setContentsMargins(0, 8, 0, 0)
        v.setSpacing(10)
        self.journey = Journey(self.window_.theme)
        v.addWidget(self.journey)
        self.title = QLabel()
        self.title.setStyleSheet("font-size: 20px; font-weight: 600;")
        self.title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        v.addWidget(self.title)
        self.about = self._hint(centered=True)
        v.addWidget(self.about)
        v.addSpacing(4)
        self.rows = QWidget()  # (the chips, then what came)
        QVBoxLayout(self.rows).setContentsMargins(0, 0, 0, 0)
        v.addWidget(self.rows)
        self.note = self._hint(centered=True)
        v.addSpacing(4)
        v.addWidget(self.note)
        v.addStretch(1)
        self.another = QPushButton("Import from Another Browser")
        self.another.clicked.connect(self.start_over)
        v.addWidget(self.another, 0, Qt.AlignmentFlag.AlignHCenter)
        return page

    def _new_rows(self):
        """An empty place for the chips, or for what came."""
        old, self.rows = self.rows, QWidget()
        self.pages.widget(1).layout().replaceWidget(old, self.rows)
        old.hide()
        old.deleteLater()
        self.rows.show()
        return self.rows

    # --- Picking one -------------------------------------------------------------------------------------------

    def showEvent(self, event):
        super().showEvent(event)
        if not self._arrived:
            self._arrived = True
            self._arrive()

    def _arrive(self):
        for i, tile in enumerate(self.tiles):
            tile.arrive(i * STAGGER_MS)

    def start_over(self):
        """Back to the grid."""
        self._arrive()
        self._go("pick", lambda: self.pages.setCurrentIndex(0))

    def _go(self, stage, change):
        self.stage = stage
        motion.crossfade(self, self.pages, change)
        self.changed.emit()

    def pick(self, source):
        if self.stage == "going":
            return
        self.source = source
        source.pop("file", None)  # (chosen the last time round)
        theme = self.window_.theme

        def change():
            self.pages.setCurrentIndex(1)
            title, about, note = choose_words(source)
            self.title.setText(title)
            self.about.setText(about)
            row = QHBoxLayout(self._new_rows())
            row.setContentsMargins(0, 0, 0, 0)
            row.setSpacing(8)
            row.addStretch(1)
            self.things = Chip("Choose the File…" if self._from_file else source["what"], theme)
            self.things.setAccessibleName(f"{source['name']}: {source['what']}")
            row.addWidget(self.things)
            self.passwords = None
            if source["passwords"]:
                self.passwords = Chip("Passwords", theme)
                self.passwords.setAccessibleName(f"{source['name']}'s saved passwords")
                row.addWidget(self.passwords)
            row.addStretch(1)
            if self._from_file:
                self.things.clicked.connect(self._choose_file)
            for chip in (self.things, self.passwords):
                if chip is not None:
                    chip.setChecked(not self._from_file)
                    chip.toggled.connect(lambda _: self.changed.emit())
            self.note.setText(note)
            self.another.hide()
        self._go("choose", change)
        self.journey.show_browser(browser_icon(source["name"], theme))

    @property
    def _from_file(self):
        return from_file(self.source)

    def _choose_file(self):
        if path := choose_file(self):
            self.source["file"] = path
            self.things.setText(Path(path).name)
        self.things.setChecked(bool(self.source.get("file")))
        self.changed.emit()

    @property
    def can_import(self) -> bool:
        return self.stage == "choose" and any(c is not None and c.isChecked() for c in (self.things, self.passwords))

    # --- Bringing it over ----------------------------------------------------------------------------------------

    def bring_over(self):
        if not self.can_import:
            return
        window, importer = self.window_, Importer(
            self.window_, self.source, self.things.isChecked(), self.passwords is not None and self.passwords.isChecked())
        self.importer = importer
        importer.step.connect(self._say)

        def finished():  # (said by the screen if it's there to see, else by the browser's window)
            if sip.isdeleted(self) or not self.isVisible():
                window.toast(said_elsewhere(importer))
            if not sip.isdeleted(self):
                self._landed(importer.results)
        began = time.monotonic()

        def soon():
            left = 0 if motion.reduced() else AT_LEAST_MS - (time.monotonic() - began) * 1000
            QTimer.singleShot(max(0, int(left)), finished)
        importer.finished.connect(soon)
        self._new_rows()
        self.note.setText("")
        self.title.setText("Bringing it over…")
        self.stage = "going"
        self.journey.set_state("going")
        self.changed.emit()
        importer.start()

    def _say(self, text):
        self.about.setText(text)

    def _landed(self, results):
        worked = any(ok for ok, _text in results)
        self.importer, self.stage = None, "done"
        self.journey.set_state("done" if worked else "failed")
        title, about = landed_words(results)
        self.title.setText(title)
        self.about.setText(about)
        self.about.setVisible(bool(self.about.text()))
        column = QVBoxLayout(self._new_rows())
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(6)
        for i, (ok, text) in enumerate(results):
            line = QWidget()
            row = QHBoxLayout(line)
            row.setContentsMargins(0, 0, 0, 0)
            row.setSpacing(8)
            sign = QLabel()
            sign.setPixmap(qta.icon("ph.check-circle-fill" if ok else "ph.warning-circle-fill",
                                    color="#30a14e" if ok else "#d9822b").pixmap(18, 18))
            words = QLabel(text)
            words.setObjectName("ImportResult")
            words.setWordWrap(not ok)
            row.addStretch(1)
            row.addWidget(sign)
            row.addWidget(words, 0 if ok else 8)
            row.addStretch(1)
            column.addWidget(line)
            if not motion.reduced() and self.isVisible():
                line.hide()
                keep = line.sizePolicy()
                keep.setRetainSizeWhenHidden(True)
                line.setSizePolicy(keep)
                QTimer.singleShot(120 + i * 110, lambda each=line: None if sip.isdeleted(each) else
                                  motion.fade(each, True, motion.NORMAL))
        self.another.show()
        self.changed.emit()
