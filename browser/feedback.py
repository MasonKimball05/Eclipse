# Send Feedback: telling Eclipse's maker what went wrong (or what you'd like), with what's needed to fix it.
#
# A small window takes what happened, and adds the technical details if you leave them in: Eclipse's version,
# macOS's, the Mac's chip, and the recent error and crash logs (crash.py), with your home folder's path shortened
# to ~ so your account's name isn't in it. You see all of it before it goes anywhere, and nothing is sent by
# itself: Open GitHub Issue starts an issue on Eclipse's GitHub with it filled in (you send it), and Copy Report
# puts it on the clipboard, for a message or an email instead.

import datetime
import os
import platform
import re
import plistlib
import sys
import time
from pathlib import Path
from urllib.parse import urlencode

from PyQt6.QtCore import QT_VERSION_STR, QObject, Qt
from PyQt6.QtGui import QGuiApplication
from PyQt6.QtWidgets import (QApplication, QCheckBox, QHBoxLayout, QLabel, QPlainTextEdit, QPushButton, QVBoxLayout,
                             QWidget)

from . import brand, native, verified
from .crash import logs_dir
from .motion import FadesIn
from .theme import stylesheet

ISSUES = f"https://github.com/{brand.ORGANIZATION}/{brand.NAME}/issues/new"
RECENT_DAYS = 14
LOG_LINES = 60
MAX_URL = 7500  # (GitHub, and browsers, stop taking longer addresses well before 8,000 characters)


def version() -> str:
    bundle = verified.app_bundle()
    if bundle is not None:
        try:
            info = plistlib.loads((bundle / "Contents" / "Info.plist").read_bytes())
            return f"{info.get('CFBundleShortVersionString', '?')} (build {info.get('CFBundleVersion', '?')})"
        except (OSError, plistlib.InvalidFileException):
            pass
    from .self_update import installed_build
    return installed_build() or "from source"


def _tail(path: Path, lines=LOG_LINES) -> str:
    try:
        text = path.read_text(errors="replace")
    except OSError:
        return ""
    return "\n".join(text.strip().splitlines()[-lines:])


def _recent(path: Path) -> bool:
    try:
        return time.time() - path.stat().st_mtime < RECENT_DAYS * 86400 and path.stat().st_size > 0
    except OSError:
        return False


def system() -> str:
    """The system and its version: "macOS 15.2", "Ubuntu 26.04.1 LTS (GNOME, X11)"."""
    if sys.platform != "linux":
        return f"macOS {platform.mac_ver()[0] or '?'}"
    try:
        name = platform.freedesktop_os_release().get("PRETTY_NAME") or "Linux"
    except OSError:
        name = "Linux"
    desktop = os.environ.get("XDG_CURRENT_DESKTOP", "").rpartition(":")[2]
    # (which of Linux's two ways of showing windows it's on matters to nearly everything about them)
    shown = {"xcb": "X11", "wayland": "Wayland"}.get(QGuiApplication.platformName(), "")
    more = ", ".join(filter(None, (desktop, shown)))
    return f"{name} ({more})" if more else name


def details(folder: Path | None = None) -> str:
    """The technical part: versions, then the recent error log and the newest crash's stack."""
    folder = folder or logs_dir()
    lines = [f"{brand.NAME} {version()}", f"{system()} ({platform.machine()})",
             f"Qt {QT_VERSION_STR}", f"Sent {datetime.datetime.now():%Y-%m-%d %H:%M}"]
    errors = folder / "errors.log"
    if _recent(errors):
        lines += ["", "Recent errors (logs/errors.log):", _tail(errors)]
    crashes = sorted((p for p in folder.glob("native-crash-*.log") if _recent(p)), key=lambda p: p.stat().st_mtime)
    if crashes:
        lines += ["", f"Last crash ({crashes[-1].name}):", _tail(crashes[-1])]
    return _private("\n".join(lines))


def _private(text: str) -> str:
    """Without what's yours: your home folder as ~ (it holds your account's name), web addresses without their
    query or fragment (where sign-in tokens and search terms go), and email addresses hidden."""
    text = text.replace(str(Path.home()), "~")
    text = re.sub(r"(https?://[^\s?#\"'<>]+)[?#][^\s\"'<>]*", r"\1?…", text)
    return re.sub(r"[\w.+-]+@[\w-]+(\.[\w-]+)+", "[email]", text)


def report(said: str, with_details: bool, folder: Path | None = None) -> str:
    body = said.strip() or "(nothing written)"
    if with_details:
        body += "\n\n---\n" + details(folder)
    return body


def issue_url(title: str, body: str) -> str:
    """A new GitHub issue with it filled in (trimmed from the logs' end when it's too long for an address)."""
    query = lambda text: urlencode({"title": title, "body": text})  # noqa: E731
    while len(ISSUES) + 1 + len(query(body)) > MAX_URL and len(body) > 200:
        body = body[:int(len(body) * 0.85)].rstrip() + "\n…(trimmed: Copy Report has all of it)"
    return f"{ISSUES}?{query(body)}"


HEADINGS = {False: ("Send Feedback", "What went wrong, or what would you like? Nothing is sent until you send it."),
            True: (f"{brand.NAME} quit unexpectedly", "What were you doing when it happened? Anything helps.")}


def written(said: str, shown: str) -> str:
    """What's sent: what you wrote, then the details as they were `shown` ("" to leave them out)."""
    return (said.strip() or "(nothing written)") + (f"\n\n---\n{shown}" if shown else "")


def subject(said: str, crashed: bool) -> str:
    first = (said.strip().splitlines() or [""])[0][:80]
    return ("Crash: " if crashed else "Feedback: ") + (first or f"{brand.NAME} {version()}")


def copy_report(browser, title, body):
    QApplication.clipboard().setText(f"{title}\n\n{body}")
    browser.toast("Report copied: paste it into a message or an email")


def start_issue(browser, title, body):
    browser.open_url(issue_url(title, body))
    browser.toast("Look it over on GitHub, then Submit (you'll need to be signed in)")


class NativeFeedback(QObject):
    """Send Feedback in a window drawn by SwiftUI (native/Sources/SmallPages.swift)."""

    def __init__(self, browser, crashed=False):
        super().__init__(browser)
        self.browser, self.crashed = browser, crashed
        self.details = details()  # (what's sent is what's shown: not read again when it is)
        heading, about = HEADINGS[crashed]
        self.page = native.NativePage({
            "page": "feedback", "title": "Send Feedback", "heading": heading, "about": about, "details": self.details,
            "width": 560, "height": 420, "min_width": 460, "min_height": 340, **native.theme_state(browser.theme)}, self)
        self.page.action.connect(self._act)

    def _act(self, name, event):
        if name not in ("copy", "issue"):
            return
        said = str(event.get("said", ""))
        body = written(said, self.details if event.get("include") else "")
        (copy_report if name == "copy" else start_issue)(self.browser, subject(said, self.crashed), body)
        if name == "issue":
            self.page.close()

    def show(self):
        self.page.front()

    raise_ = activateWindow = show

    def isVisible(self) -> bool:
        return self.page.is_open()


def window_for(browser, crashed=False):
    """Send Feedback, natively where that's built, else Qt's window."""
    if native.available():
        made = NativeFeedback(browser, crashed)
        if made.page.id:
            return made
    return FeedbackWindow(browser, crashed)


class FeedbackWindow(FadesIn, QWidget):
    esc_closes = False  # (what you've written would be gone)

    def __init__(self, browser, crashed=False):
        super().__init__(None, Qt.WindowType.Window)
        self.browser = browser
        self.crashed = crashed
        self.setWindowTitle("Send Feedback")
        self.setProperty("panel", True)
        self.setStyleSheet(stylesheet(browser.theme))
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.resize(520, 460)
        self.setMinimumSize(440, 380)
        v = QVBoxLayout(self)
        v.setContentsMargins(24, 20, 24, 18)
        v.setSpacing(10)
        title = QLabel(HEADINGS[crashed][0])
        title.setStyleSheet("font-size: 20px; font-weight: 600;")
        v.addWidget(title)
        about = QLabel(HEADINGS[crashed][1])
        about.setObjectName("Hint")
        about.setWordWrap(True)
        v.addWidget(about)
        self.said = QPlainTextEdit()
        self.said.setPlaceholderText("I was… / It would be nice if…")
        v.addWidget(self.said, 1)
        self.include = QCheckBox("Include technical details: version, "
                                 + ("macOS" if sys.platform == "darwin" else "system") + ", recent error and crash logs")
        self.include.setChecked(True)
        v.addWidget(self.include)
        # (what's sent is what's shown here: read again when sent, log lines written since went that you'd never seen)
        self.preview = QPlainTextEdit(details())
        self.preview.setReadOnly(True)
        self.preview.setMaximumHeight(160)
        self.preview.hide()
        show = QPushButton("See What's Included")
        show.setFlat(True)
        show.clicked.connect(lambda: (self.preview.setVisible(not self.preview.isVisible()),
                                      show.setText("Hide Details" if self.preview.isVisible()
                                                   else "See What's Included")))
        self.include.toggled.connect(show.setEnabled)
        row = QHBoxLayout()
        row.addWidget(show)
        row.addStretch(1)
        v.addLayout(row)
        v.addWidget(self.preview)
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        copy = QPushButton("Copy Report")
        copy.clicked.connect(self.copy)
        issue = QPushButton("Open GitHub Issue")
        issue.setObjectName("PermissionAllow")
        issue.clicked.connect(self.open_issue)
        for button in (copy, issue):
            button.setMinimumHeight(32)
            buttons.addWidget(button)
        v.addLayout(buttons)

    def text(self) -> str:
        return written(self.said.toPlainText(), self.preview.toPlainText() if self.include.isChecked() else "")

    def title(self) -> str:
        return subject(self.said.toPlainText(), self.crashed)

    def copy(self):
        copy_report(self.browser, self.title(), self.text())

    def open_issue(self):
        start_issue(self.browser, self.title(), self.text())
        self.close()
