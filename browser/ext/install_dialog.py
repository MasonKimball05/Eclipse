# The "Add this extension?" window: its icon and name, what it will be able to do in plain words, and (under Details) the
# permissions as Chrome names them. Only what matters is in the list, as in Chrome's own: every extension keeps
# settings and sets timers. What it needs that isn't here is said quietly: it's no fault of the extension's.
#
# The extension wrote its own name and description, so everything from it is shown as plain text: it can't restyle or hide
# what this window says about it.

import qtawesome as qta
from PyQt6.QtCore import QObject, QSize, Qt, QTimer
from PyQt6.QtGui import QPixmap
from PyQt6.QtWidgets import QDialog, QDialogButtonBox, QHBoxLayout, QLabel, QPushButton, QVBoxLayout

from .. import brand, native
from ..theme import stylesheet

ICON = 48
# permission: (icon, what it can do). Those not here, such as storage and alarms, are nothing to weigh up
CAN = {
    "tabs": ("ph.browsers", "See the addresses and titles of your tabs"),
    "webNavigation": ("ph.browsers", "See which pages you go to"),
    "webRequest": ("ph.arrows-left-right", "See what pages load"),
    "declarativeNetRequest": ("ph.prohibit", "Block parts of pages from loading"),
    "declarativeNetRequestWithHostAccess": ("ph.prohibit", "Block parts of pages from loading"),
    "clipboardRead": ("ph.clipboard-text", "Read what you've copied"),
    "clipboardWrite": ("ph.clipboard-text", "Change what you've copied"),
    "downloads": ("ph.download-simple", "Manage your downloads"),
    "geolocation": ("ph.map-pin", "Know your location"),
    "nativeMessaging": ("ph.desktop", "Talk to other apps on this computer"),
    "notifications": ("ph.bell", "Show notifications"),
    "proxy": ("ph.shield-check", "Send everything you open through its own servers, as a VPN does"),
}
SEEN_ANYWAY = {"tabs", "webNavigation", "webRequest"}  # (nothing more than every website's data)
# What Eclipse doesn't let any extension do (chrome.UNSUPPORTED_PERMISSIONS), as "it can't …"
MISSING = {
    "bookmarks": "use your bookmarks", "cookies": "read cookies directly", "debugger": "use the page debugger",
    "declarativeContent": "change its button by page", "desktopCapture": "record your screen",
    "devtools": "add developer tools", "history": "use your history", "identity": "sign in through the browser",
    "management": "manage other extensions", "privacy": "change the browser's privacy settings",
    "sidePanel": "open a side panel", "tabCapture": "record a tab",
    "tabGroups": "group tabs", "webRequestBlocking": "change what pages load as they load it",
}


def site(pattern) -> str:
    """"https://*.example.com/*" as you'd say it: example.com."""
    return pattern.split("://", 1)[-1].split("/", 1)[0].removeprefix("*.") or pattern


def listed(words) -> str:
    words = list(words)
    return words[0] if len(words) == 1 else ", ".join(words[:-1]) + " or " + words[-1]


def missing_words(ext) -> str:
    """What it needs and can't do here ("" for nothing)."""
    return listed(MISSING.get(p, p) for p in ext.missing) if ext.missing else ""


def abilities(ext) -> list[tuple[str, str]]:
    """(icon, words) for each thing worth knowing it can do."""
    perms = [p for p in ext.manifest.get("permissions", []) if isinstance(p, str)]
    sites = {p for p in ext.manifest.get("host_permissions", []) if isinstance(p, str)}
    sites |= {p for p in perms if "://" in p or p == "<all_urls>"}
    sites |= {m for cs in ext.manifest.get("content_scripts", []) for m in cs.get("matches", []) if isinstance(m, str)}
    everywhere, found = any(p == "<all_urls>" or site(p) == "*" for p in sites), []
    if everywhere:
        found.append(("ph.globe", "Read and change your data on all websites"))
    elif sites:
        some = sorted({site(p) for p in sites})
        found.append(("ph.globe", "Read and change your data on " + ", ".join(some[:4]) +
                      (f" and {len(some) - 4} more" if len(some) > 4 else "")))
    for perm in perms:
        if perm in CAN and CAN[perm] not in found and not (everywhere and perm in SEEN_ANYWAY):
            found.append(CAN[perm])
    return found


SYMBOLS = {  # (each icon as an SF Symbol, for the native window)
    "ph.globe": "globe", "ph.browsers": "macwindow.on.rectangle", "ph.arrows-left-right": "arrow.left.arrow.right",
    "ph.prohibit": "nosign", "ph.clipboard-text": "doc.on.clipboard", "ph.download-simple": "arrow.down.circle",
    "ph.map-pin": "mappin.and.ellipse", "ph.desktop": "desktopcomputer", "ph.bell": "bell", "ph.shield-check": "checkmark.shield"}


def notes_for(ext) -> list[str]:
    notes = []
    if ext.missing:
        notes.append(f"{brand.NAME} doesn't let extensions {missing_words(ext)}. Anything in it that needs that won't work.")
    if ext.has_permission("proxy"):
        notes.append(f"If it's a VPN: {brand.NAME} asks to restart when you connect it, and video calls may be worse, or not "
                     "connect, while it's on.")
    return notes


def version_words(ext, replacing) -> str:
    words = f"Version {ext.version}"
    if replacing is not None:
        words += f", replacing {replacing.version}" if replacing.version != ext.version else ", already added"
    return words


def details_for(ext) -> str:
    asked = [p for p in ext.manifest.get("permissions", []) + ext.manifest.get("host_permissions", []) if isinstance(p, str)]
    # (asking for these later gives it nothing more: ext/chrome.py goes by the ones above)
    later = [p for p in ext.manifest.get("optional_permissions", []) + ext.manifest.get("optional_host_permissions", [])
             if isinstance(p, str)]
    return "Permissions: " + (", ".join(asked) or "none") + ("\nOptional: " + ", ".join(later) if later else "")


def extension_state(ext, replacing) -> dict:
    """What the native window says (native/Sources/SmallPages.swift): the same as ExtensionDialog."""
    able, picture = abilities(ext), QPixmap()
    if ext.icon_data:
        picture.loadFromData(ext.icon_data)
    state = {"title": "Update Extension" if replacing else "Add Extension", "name": ext.name,
             "version": version_words(ext, replacing), "about": ext.description or "",
             "able_title": "It will be able to:" if able else "It doesn't ask for anything special.",
             "able": [{"symbol": SYMBOLS.get(icon, "puzzlepiece.extension"), "text": words} for icon, words in able], "notes": notes_for(ext),
             "details": details_for(ext), "action": "Update" if replacing else "Add Extension"}
    if not picture.isNull():
        state["icons_add"] = {"icon": native.png(picture.scaled(2 * ICON, 2 * ICON, Qt.AspectRatioMode.KeepAspectRatio,
                                                               Qt.TransformationMode.SmoothTransformation))}
    return state


def script_state(script, replacing) -> dict:
    """A userscript's, in the same window."""
    sites = script.matches or ["every website"]
    grants = [g for g in script.grants if g != "none"]
    able = [{"symbol": "globe", "text": "Run on " + ", ".join(sites[:8]) + (f" and {len(sites) - 8} more" if len(sites) > 8 else "")}]
    if grants:
        able.append({"symbol": "wrench.and.screwdriver", "text": "Use " + ", ".join(grants)})
    if script.requires:
        able.append({"symbol": "arrow.down.circle", "text": f"Load {len(script.requires)} library file"
                                                             f"{'s' if len(script.requires) != 1 else ''} from the web"})
    notes = []
    if script.unsupported_grants:
        notes.append(f"Not supported here: {', '.join(script.unsupported_grants)}. Parts of the script may not work.")
    notes.append("Only install scripts from sources you trust: a userscript can read and change the websites it runs on.")
    return {"title": "Update Userscript" if replacing else "Install Userscript", "name": script.name,
            "version": version_words(script, replacing) if script.version else "Userscript", "about": script.description or "",
            "able_title": "It will be able to:", "able": able, "notes": notes, "symbol": "curlybraces",
            "details": f"From {script.origin}" if script.origin else "", "action": "Update" if replacing else "Install"}


class NativeAsk(QObject):
    """The question in a native sheet: `answered(yes)`, once, however it's put away."""

    def __init__(self, parent, spec, answered):
        super().__init__(parent)
        self.answered, self.yes = answered, False
        self.page = native.NativePage(spec, self)
        self.page.action.connect(self._act)
        self.page.closed.connect(self._closed)

    def _act(self, name, _event):
        if name in ("add", "cancel"):
            self.yes = name == "add"
            self.page.close()

    def _closed(self):
        # (on the next pass: the sheet's away by then, and what follows may ask something itself)
        QTimer.singleShot(0, self._answer)

    def _answer(self):
        answered, self.answered = self.answered, None
        self.deleteLater()
        if answered is not None:
            answered(self.yes)


def ask(browser, over, state: dict, answered) -> "NativeAsk | None":
    """Asked over `over`'s window, natively: None where it can't be (the caller shows Qt's)."""
    if not native.available():
        return None
    mirror = getattr(over.window(), "native_page", None)  # (native Settings, in front of the hidden Qt one)
    where = {"sheet_page": mirror.id} if mirror is not None and mirror.is_open() else \
        {"sheet_view": int(over.window().winId())} if over.window().isVisible() else {}
    made = NativeAsk(browser, {"page": "add_extension", "width": 460, "height": 360, "min_width": 460, "min_height": 160,
                               "sheet": True, **where, **state, **native.theme_state(browser.theme)}, answered)
    if made.page.id:
        return made
    made.answered = None
    made.deleteLater()
    return None


class ExtensionDialog(QDialog):
    def __init__(self, ext, replacing, theme, parent):
        super().__init__(parent)
        self.setWindowTitle("Update Extension" if replacing else "Add Extension")
        self.setStyleSheet(stylesheet(theme))
        self.setProperty("panel", True)
        self.setFixedWidth(440)
        self.theme = theme
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 22, 24, 18)
        layout.setSpacing(14)

        head = QHBoxLayout()
        head.setSpacing(14)
        self.icon = QLabel()
        self.icon.setFixedSize(ICON, ICON)
        self.icon.setPixmap(self._picture(ext))
        head.addWidget(self.icon, 0, Qt.AlignmentFlag.AlignTop)
        names = QVBoxLayout()
        names.setSpacing(2)
        names.addWidget(self._words(ext.name, "PanelTitle"))
        names.addWidget(self._words(version_words(ext, replacing), "Hint"))
        head.addLayout(names, 1)
        layout.addLayout(head)
        if ext.description:
            layout.addWidget(self._words(ext.description))

        able = abilities(ext)
        layout.addWidget(self._words("It will be able to:" if able else "It doesn't ask for anything special."))
        rows = QVBoxLayout()
        rows.setSpacing(8)
        for name, words in able:
            rows.addLayout(self._row(name, words))
        layout.addLayout(rows)
        for note in notes_for(ext):
            layout.addWidget(self._words(note, "Hint"))
        self.details = self._words(details_for(ext), "Hint")
        self.details.hide()
        layout.addWidget(self.details)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        self.add = buttons.addButton("Update" if replacing else "Add Extension", QDialogButtonBox.ButtonRole.AcceptRole)
        self.add.setObjectName("Primary")
        self.add.setDefault(True)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        self.more = QPushButton("Details")
        self.more.setAutoDefault(False)
        self.more.clicked.connect(self._toggle_details)
        foot = QHBoxLayout()
        foot.addWidget(self.more)
        foot.addWidget(buttons, 1)
        layout.addLayout(foot)
        self._fit()

    def _words(self, text, kind=""):
        label = QLabel(text)
        label.setTextFormat(Qt.TextFormat.PlainText)
        label.setWordWrap(True)
        if kind:
            label.setObjectName(kind)
        return label

    def _row(self, name, words):
        row = QHBoxLayout()
        row.setSpacing(10)
        mark = QLabel()
        mark.setPixmap(qta.icon(name, color=self.theme.panel_text).pixmap(QSize(18, 18)))
        row.addWidget(mark, 0, Qt.AlignmentFlag.AlignTop)
        row.addWidget(self._words(words), 1)
        return row

    def _picture(self, ext) -> QPixmap:
        picture, ratio = QPixmap(), self.devicePixelRatioF()
        data = ext.icon_data
        if data:
            picture.loadFromData(data)
        if picture.isNull():
            return qta.icon("ph.puzzle-piece", color=self.theme.panel_text).pixmap(QSize(ICON, ICON))
        picture = picture.scaled(round(ICON * ratio), round(ICON * ratio), Qt.AspectRatioMode.KeepAspectRatio,
                                 Qt.TransformationMode.SmoothTransformation)
        picture.setDevicePixelRatio(ratio)
        return picture

    def _toggle_details(self):
        self.details.setVisible(self.details.isHidden())
        self.more.setText("Details" if self.details.isHidden() else "Hide Details")
        self._fit()

    def _fit(self):
        self.layout().activate()
        self.setFixedHeight(self.layout().totalHeightForWidth(self.width()))
