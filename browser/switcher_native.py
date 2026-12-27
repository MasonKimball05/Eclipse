# ⌃Tab's cards drawn by SwiftUI (native/Sources/Overlay.swift), in a panel over the browser window that never takes the
# keyboard: the page keeps it, so tab_switcher.py still hears Tab, Esc and Control let go, and says where the cards are.

import base64

from PyQt6.QtCore import QBuffer, QIODevice, QObject, Qt

from . import native
from .models import display_host
from .sidebar import tab_icon

PICTURE_WIDTH = 400  # (a card's picture, at a Retina screen's density)


def _picture(pixmap) -> str:
    """The top of a page, as big as a card shows it, as JPEG (a PNG took five times as long to make)."""
    high = min(pixmap.height(), round(pixmap.width() * 0.75))
    small = pixmap.copy(0, 0, pixmap.width(), high).scaledToWidth(PICTURE_WIDTH, Qt.TransformationMode.SmoothTransformation)
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    small.save(buffer, "JPG", 85)
    return base64.b64encode(bytes(buffer.data())).decode()


class NativeCards(QObject):
    def __init__(self, switcher):
        super().__init__(switcher)
        self.switcher = switcher
        self._sent = {}  # (tab id: the picture sent of it, so one that hasn't changed isn't sent again)
        browser = switcher.browser
        self.page = native.NativePage({"page": "tab_switcher", "over_view": int(browser.winId()), "shown": False,
                                       **native.theme_state(browser.theme)}, self, embed=True)
        self.page.action.connect(self._act)
        self.shown = False

    @property
    def ok(self) -> bool:
        return bool(self.page.id)

    def show(self):
        switcher, browser = self.switcher, self.switcher.browser
        tabs, icons, sent = [], {}, {}
        for tab in switcher.tabs:
            thumb = browser.thumbnails.get(tab.id)
            if thumb is not None:
                sent[tab.id] = thumb.cacheKey()
                if self._sent.get(tab.id) != sent[tab.id]:
                    icons[f"page:{tab.id}"] = _picture(thumb)
            else:
                icons[f"icon:{tab.id}"] = native.png(tab_icon(tab, browser.theme).pixmap(64, 64))
            tabs.append({"id": tab.id, "title": tab.label, "site": display_host(tab.url), "pictured": thumb is not None})
        self._sent |= sent
        rects = switcher._layout()
        around = switcher.around(rects)
        area = switcher.parentWidget().rect()
        at = switcher.parentWidget().mapTo(browser, area.topLeft())
        self.shown = True
        self.page.update({
            "tabs": tabs, "index": switcher.index % len(tabs), "frames": [[r.x(), r.y(), r.width(), r.height()] for r in rects],
            "around": [around.x(), around.y(), around.width(), around.height()],
            "at": [at.x(), at.y(), area.width(), area.height()], "shown": True,
            **native.theme_state(browser.theme), **({"icons_add": icons} if icons else {})})

    def move(self):
        if self.shown:
            self.page.update({"index": self.switcher.index % len(self.switcher.tabs)})

    def hide(self):
        if self.shown:
            self.shown = False
            self.page.update({"shown": False})

    def _act(self, name, event):
        if not self.switcher.active:
            return
        if name == "cancel":
            self.switcher.cancel()
        elif name == "choose" and 0 <= (index := event.get("index", -1)) < len(self.switcher.tabs):
            self.switcher.index = index
            self.switcher.commit()
