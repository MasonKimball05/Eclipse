# The menu a page has on a right click, in Eclipse's own style. Qt makes it (createStandardContextMenu: what fits what
# was clicked, and does it), with its own old icons, its wording ("Save page") and what can't be used now left in, gray.
# Here it's put in order by what each item is about, with the same icons, words and shape as Eclipse's other menus.
#
# A feature's own item (features.py: page_menu, selection_menu) says where it goes, and its icon, with `menu_item`; one that
# doesn't goes with the page's.

import time

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QAction, QColor
from PyQt6.QtWebEngineCore import QWebEnginePage

from .icons import icon as line_icon

ORDER = ("spelling", "link", "link more", "image", "media", "edit", "selection", "go", "page", "developer")
PAGES = ("go", "page")  # (the whole page's: not when it's a link, a picture, a video or a field you clicked)
ASKED_S = 3.0  # (how long after choosing Open Link in New Tab the page's new window is taken for that)

_A = QWebEnginePage.WebAction
STANDARD = {  # what Qt puts in: (which part, the words, the icon)
    _A.OpenLinkInNewTab: ("link", "Open Link in New Tab", "ph.plus"),
    _A.OpenLinkInNewWindow: ("link", "Open Link in Little Window", "ph.app-window"),
    _A.OpenLinkInThisWindow: ("link", "Open Link", "ph.arrow-right"),
    _A.CopyLinkToClipboard: ("link more", "Copy Link", "ph.link"),
    _A.DownloadLinkToDisk: ("link more", "Save Link As…", "ph.download-simple"),
    _A.CopyImageToClipboard: ("image", "Copy Image", "ph.image"),
    _A.CopyImageUrlToClipboard: ("image", "Copy Image Address", "ph.link-simple"),
    _A.DownloadImageToDisk: ("image", "Save Image As…", "ph.download-simple"),
    _A.ToggleMediaPlayPause: ("media", "Play or Pause", "ph.play"),
    _A.ToggleMediaMute: ("media", "Mute or Unmute", "ph.speaker-slash"),
    _A.ToggleMediaLoop: ("media", "Loop", "ph.repeat"),
    _A.ToggleMediaControls: ("media", "Show Controls", "ph.sliders-horizontal"),
    _A.CopyMediaUrlToClipboard: ("media", "Copy Video or Audio Address", "ph.link-simple"),
    _A.DownloadMediaToDisk: ("media", "Save Video or Audio As…", "ph.download-simple"),
    _A.Undo: ("edit", "Undo", "ph.arrow-u-up-left"),
    _A.Redo: ("edit", "Redo", "ph.arrow-u-up-right"),
    _A.Cut: ("edit", "Cut", "ph.scissors"),
    _A.Copy: ("edit", "Copy", "ph.copy"),
    _A.Paste: ("edit", "Paste", "ph.clipboard"),
    _A.PasteAndMatchStyle: ("edit", "Paste and Match Style", "ph.clipboard-text"),
    _A.SelectAll: ("edit", "Select All", "ph.selection-all"),
    _A.Back: ("go", "Back", "ph.arrow-left"),
    _A.Forward: ("go", "Forward", "ph.arrow-right"),
    _A.Reload: ("go", "Reload", "ph.arrow-clockwise"),
    _A.Stop: ("go", "Stop Loading", "ph.x"),
    _A.ExitFullScreen: ("go", "Exit Full Screen", "ph.arrows-in"),
    _A.SavePage: ("page", "Save Page As…", "ph.floppy-disk"),
    _A.ViewSource: ("developer", "View Page Source", "ph.code"),
    _A.InspectElement: ("developer", "Inspect", "ph.magnifying-glass"),
}


PAGE_ITEMS = (_A.Back, _A.Forward, _A.Reload, _A.SavePage)  # (Qt leaves these out once a word's selected)


def menu_item(action: QAction, part: str, icon: str = "") -> QAction:
    """`action`'s place in a page's menu (one of ORDER) and its icon."""
    action.setProperty("part", part)
    action.setProperty("line_icon", icon)
    return action


def rounded(menu):
    """`menu` see-through at its corners, so they can be round. (Before it's shown.)"""
    menu.setWindowFlags(menu.windowFlags() | Qt.WindowType.FramelessWindowHint)
    menu.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)


def _opening(page, action, asked, menu, words):
    """The page's own "open in a new…", remembered as chosen: the page asks for the window just as it does for a click on
    a link that opens one, and that goes by the tab's kind (Peek, from a pinned one)."""
    chosen = QAction(words, menu)

    def go():
        page.asked_for = (asked, time.monotonic())
        action.trigger()
    chosen.triggered.connect(go)
    return chosen


def asked_for(page) -> str:
    """"tab" or "little", if the window `page` wants now was chosen from its menu (once); else ""."""
    asked, when = getattr(page, "asked_for", None) or ("", 0.0)
    page.asked_for = None
    return asked if time.monotonic() - when < ASKED_S else ""


def arrange(menu, page, theme, misspelled=False, field=False):
    """`menu`, as Qt and the features filled it, in Eclipse's order, words and icons."""
    ours = {page.action(which): (which, *what) for which, what in STANDARD.items()}
    private = page.profile().isOffTheRecord()
    parts = {part: [] for part in ORDER}
    listed = menu.actions()
    if not field and not any(page.action(which) in listed for which, what in STANDARD.items()
                             if what[0] in ("link", "image", "media")):
        listed += [page.action(which) for which in PAGE_ITEMS if page.action(which) not in listed]
    first = True  # (a typo's corrections come before everything, and are the only ones nobody claims there)
    for action in listed:
        if action.isSeparator():
            first = False
            continue
        if action in ours:
            first = False
            which, part, words, name = ours[action]
            if not action.isEnabled() or (which == _A.OpenLinkInNewWindow and private):
                continue  # (a private window's links stay in it)
            if which in (_A.OpenLinkInNewTab, _A.OpenLinkInNewWindow):
                action = _opening(page, action, "tab" if which == _A.OpenLinkInNewTab else "little", menu, words)
            else:
                action.setText(words)
        else:
            part = action.property("part") or ("spelling" if first and misspelled else "page")
            name = action.property("line_icon")
        if name:
            action.setIcon(line_icon(name, theme.panel_text, color_active=QColor(theme.on_accent)))
        parts[part].append(action)
    for action in menu.actions():
        menu.removeAction(action)
    # (words aren't something on it: a Mac selects the one you right-click, so nearly every click is on some)
    on_something = field or any(parts[part] for part in ("spelling", "link", "image", "media"))
    for part in ORDER:
        if parts[part] and not (on_something and part in PAGES):
            if menu.actions():
                menu.addSeparator()
            menu.addActions(parts[part])
    rounded(menu)
