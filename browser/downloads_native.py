# Downloads, drawn by SwiftUI (native/Sources/Downloads.swift) on a Mac where the native pages are built.
# DownloadsWindow (downloads.py) is still the list: pages' downloads are added to it, it counts them on the Dock
# and runs yt-dlp. It's never shown here; this sends what it holds (the link, what yt-dlp found, the downloads
# and their progress) and does what's asked in the native window to it.

import json
import itertools
import os
import sys

from PyQt6 import sip
from PyQt6.QtCore import QObject, QTimer, QUrl
from PyQt6.QtGui import QDesktopServices
from PyQt6.QtWidgets import QApplication

from . import native
from .downloads import (DownloadRow, PastDownload, _file_mime, about, again_url, always_host, can_retry, quick_look,
                        reveal_in_finder)

POLL_MS = 250  # (while it's open: progress moves smoothly)
SYMBOLS = {"ph.music-note": "music.note", "ph.film-strip": "film", "ph.download-simple": "arrow.down.circle",
           "ph.image": "photo", "ph.file-text": "doc.text", "ph.package": "shippingbox", "ph.archive": "archivebox"}



_row_ids = itertools.count(1)


def _row_id(item) -> int:
    """A download's row, numbered once and never again (its address, id(), was a new download's after it was freed:
    that one took over the old row's selection, and a menu still open on it acted on the new one)."""
    if getattr(item, "_row_id", None) is None:
        item._row_id = next(_row_ids)
    return item._row_id

class NativeDownloads(QObject):
    def __init__(self, browser):
        super().__init__(browser)
        self.browser = browser
        self.page = None
        self._sent = ""
        self._looking = None
        self._poll = QTimer(self, interval=POLL_MS, timeout=self.refresh)
        history = getattr(browser, "download_history", None)
        if history is not None:  # (one remembered, forgotten or renamed: Earlier made again, while it's open)
            # (not that moment: a download just done is remembered before it's known to be the one listed above, and it
            # was under Earlier as well)
            history.changed.connect(lambda: self.qt._past_soon.start() if self.isVisible() else None)

    @property
    def qt(self):
        return self.browser.downloads_window  # (the list itself: made once, kept, never shown here)

    def open(self, url=""):
        qt = self.qt
        qt.drawn_natively = True
        qt._check_tools()
        qt.show_past()  # (their files looked at again)
        if url and url.startswith(("http://", "https://")):
            qt.url.setText(url)
            qt.fetch()
        if self.page is not None and self.page.is_open():
            self.refresh()
            self.page.front()
            return
        state = self.describe()
        self._sent = json.dumps(state)
        self.page = native.NativePage({"page": "downloads", "title": "Downloads", "width": 560, "height": 600,
                                       "min_width": 460, "min_height": 380, "show_title": True, **state,
                                       **native.theme_state(self.browser.theme)}, self)
        self.page.action.connect(self._act)
        self.page.closed.connect(self._closed)
        self._poll.start()

    def _closed(self):
        self._poll.stop()
        self.page = None

    def isVisible(self) -> bool:
        return self.page is not None and self.page.is_open()

    def close(self):
        if self.page is not None:
            self.page.close()

    def apply_theme(self):
        if self.page is not None:
            self.page.update(native.theme_state(self.browser.theme))

    # --- What it shows -------------------------------------------------------------------------------------

    def describe(self) -> dict:
        qt = self.qt
        options = None
        if qt.info is not None and not qt.options.isHidden():
            options = {"title": qt.info_title.text(), "meta": qt.info_meta.text().replace("  ·  ", " · "),
                       "video_enabled": qt.video_btn.isEnabled(), "video": qt.video_btn.isChecked(),
                       "video_formats": [qt.video_format.itemText(i) for i in range(qt.video_format.count())],
                       "video_format": qt.video_format.currentIndex(),
                       "qualities": [qt.quality.itemText(i) for i in range(qt.quality.count())],
                       "quality": qt.quality.currentIndex(),
                       "audio_formats": [qt.audio_format.itemText(i) for i in range(qt.audio_format.count())],
                       "audio_format": qt.audio_format.currentIndex(), "subs": qt.subs.text(),
                       "embed": qt.embed_subs.isChecked(), "folder": qt.folder.folder,
                       "folder_name": qt.folder.folder.replace(os.path.expanduser("~"), "~", 1),
                       "download": qt.download_btn.text()}
        words = qt.search.text().lower().split()
        items = [self._row(i) for i in qt.items if all(w in i.title.lower() for w in words)]
        past = [self._row(i) for i in qt.past]  # (found by the search already: DownloadsWindow.past_entries)
        more = getattr(qt, "more_count", 0)
        return {"url": qt.url.text(), "message": qt.message.text(), "can_fetch": qt.fetch_btn.isEnabled(),
                "options": options, "items": items, "past": past, "query": qt.search.text(),
                "more": f"{more:,} more: search to find them" if more else "",
                "finder": "Show in Finder" if sys.platform == "darwin" else "Show in Folder"}

    def _row(self, item) -> dict:
        there = getattr(item, "checked", False) or (item.path and os.path.exists(item.path))  # (Earlier's: looked at)
        path = item.path if item.state == "done" and item.path and there else ""
        page = getattr(item, "page_url", "") or getattr(item, "url", "")
        return {"id": _row_id(item), "title": item.title, "status": item.status, "state": item.state, "tip": about(item),
                "fraction": item.fraction, "can_pause": item.can_pause, "paused": bool(item.paused), "path": path,
                "symbol": SYMBOLS.get(item.icon, "arrow.down.circle"),
                "from_page": page.startswith(("http://", "https://")),
                "actions": [label for label, _ in self.qt.file_actions(item)] if path else [],
                "can_again": bool(again_url(item)), "retry": can_retry(item), "always": always_host(item)}

    def refresh(self):
        if self.page is None or sip.isdeleted(self.qt):
            return
        state = self.describe()
        text = json.dumps(state)
        if text != self._sent:
            self._sent = text
            self.page.update(state)

    # --- What's done in the native window ------------------------------------------------------------------

    def _act(self, name, event):
        qt, value = self.qt, event.get("value")
        if name in ("settings", "folder", "fetch") and (frame := self.page.frame()) is not None:
            qt.setGeometry(frame)  # (a dialog it opens, over the native window)
        if name == "url" and isinstance(value, str):
            qt.url.setText(value)
            if event.get("submit"):
                qt.fetch()
        elif name == "fetch":
            qt.fetch()
        elif name == "settings":
            qt.open_settings(on_page=self.page)  # (a sheet on this window)
        elif qt.info is not None and name in ("kind", "video_format", "quality", "audio_format", "subs", "embed",
                                               "folder", "download"):
            self._option(name, value)
        elif name == "show_folder":
            qt.open_downloads_folder()
        elif name == "clear":
            qt.clear_finished()
        elif name == "search" and isinstance(value, str):
            qt.search.setText(value)
            qt.show_past()  # (now, not after the Qt field's pause: this is the window you're typing in)
        elif name in ("open", "reveal", "look", "copy", "pause", "cancel", "remove", "open_page", "again", "retry", "always",
                      "file_action"):
            item = next((i for i in [*qt.items, *qt.past] if _row_id(i) == event.get("id")), None)
            if item is not None:
                if name == "file_action":
                    self.qt.do_file_action(item, event.get("index", 0))
                else:
                    self._item(item, name)
        elif name != "focus":
            return
        self.refresh()

    def _option(self, name, value):
        qt = self.qt
        combos = {"video_format": qt.video_format, "quality": qt.quality, "audio_format": qt.audio_format}
        if name == "kind":
            (qt.video_btn if value == "video" and qt.video_btn.isEnabled() else qt.audio_btn).setChecked(True)
        elif name in combos and isinstance(value, int) and 0 <= value < combos[name].count():
            combos[name].setCurrentIndex(value)
        elif name == "subs" and isinstance(value, str):
            qt.subs.setText(value)
        elif name == "embed":
            qt.embed_subs.setChecked(bool(value))
        elif name == "folder":
            qt.folder.click()  # (its folder picker)
        elif name == "download":
            qt.start_download()

    def _item(self, item, name):
        path = item.path if item.state == "done" and item.path and os.path.exists(item.path) else None
        if name == "open" and path:
            QDesktopServices.openUrl(QUrl.fromLocalFile(path))
        elif name == "reveal" and path:
            reveal_in_finder(path)
        elif name == "look" and path:
            self._looking = quick_look(path, self._looking)
        elif name == "copy" and path:
            QApplication.clipboard().setMimeData(_file_mime(path))
        elif name == "pause" and item.state == "running":
            item.toggle_pause()
        elif name == "cancel":
            item.cancel()
        elif name == "open_page":
            page = getattr(item, "page_url", "") or getattr(item, "url", "")
            if page.startswith(("http://", "https://")):
                self.browser.open_url(page)
        elif name == "retry":
            self.qt.try_again(item)
        elif name == "again" and again_url(item):
            self.qt.download_again(item)
        elif name == "always" and always_host(item):
            self.qt.always_here(item)
        elif name == "remove" and item.state != "running":
            if isinstance(item, PastDownload):
                self.qt.forget_past(item)
            else:
                row = next((r for r in self.qt.findChildren(DownloadRow) if r.item is item), None)
                if row is not None:
                    self.qt._remove(row)


def chooser(browser):
    """Downloads, natively where that's built (None: Qt's window)."""
    return NativeDownloads(browser) if native.available() else None
