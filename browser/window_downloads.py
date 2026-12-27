# Files pages download, and the Downloads window. (A part of MainWindow, kept in a file of its own: window.py's
# MainWindow takes it in. Its methods use MainWindow's own attributes as if they were written there.)

import time

from PyQt6.QtCore import QTimer, QUrl

from . import download_library, prompts, webengine
from .downloads import (BrowserDownload, DownloadsWindow, edit_settings as edit_download_settings, mark_downloaded,
                        risky as downloads_risky)
from .little import LittleWindow
from .models import display_host
from .shortcuts import for_here

AGAIN_MS = 60 * 1000


class PageDownloads:
    def _on_download(self, download):
        if self.pdf_tabs.takes(download):
            return
        if download.isSavePageDownload():  # Save Page As: you already chose where it goes
            download.accept()
            download.isFinishedChanged.connect(lambda: self.toast(
                f"Saved {download.downloadFileName()}"
                if webengine.is_saved(download)
                else "Couldn't save the page"))
            return
        # (Download Again: the page it first came from, not the tab that's downloading it now. Taken first: left by one you
        # said no to, the next click on that file's link counted as it)
        again_from = self._downloading_again.pop(download.url().toString(), None)
        if not self._download_allowed(download):
            download.cancel()
            return
        private = self.private.is_private_download(download)  # noted now: the session forgets it when done
        if not download_library.go_ahead(self, download, private, again=again_from is not None):
            download.cancel()  # (a copy you already have: shown instead)
            return
        # The Save-to folder (Download Settings, ~/Downloads at first), or one your rules pick
        folder = download_library.place(self, download, private, page_url=again_from)
        download.accept()
        item = BrowserDownload(download)
        item.private = private
        if again_from is not None:
            item.page_url, item.page_title = again_from, ""
        self.downloads_window.add(item)
        download.isFinishedChanged.connect(lambda: self._download_finished(item, download))
        self.emit("download_started", item, download)  # (its icon flies to the Downloads button: download_arc.py)
        text = f"Downloading {download.downloadFileName()}" + (f" into “{folder}”" if folder else "") + "…"
        if (window := self._window_showing(download.page())) is not None:
            window._say(text, 4000)  # (said in the main window, it was said behind it)
        else:
            self.toast(text + "  (⌥⌘L shows downloads)")

    def _window_showing(self, page):
        """The Little window or private window `page` is in, or None."""
        if page is None:
            return None
        return next((w for w in self._extra_windows if isinstance(w, LittleWindow) and w.view is not None
                     and w.view.page() is page), None) or \
            next((w for w in self.private.windows if any(v.page() is page for v in w.views)), None)

    def download_again(self, url, page_url="", video=False):
        """A file downloaded before, downloaded again (from the Downloads window): by the page you're on, or in a
        new tab if there isn't one. Not asked whether you meant to; still checked as any download is, and sorted by
        the page it first came from. A video goes back to yt-dlp, in the Downloads window."""
        if video:
            self.show_downloads(url)
            return
        self._downloading_again[url] = page_url
        # (one that never starts, offline say, isn't left for the next click on that file's link)
        QTimer.singleShot(AGAIN_MS, lambda: self._downloading_again.pop(url, None))
        view = self._current_view()
        if view is not None:
            view.page().download(QUrl(url))
        else:
            self.open_url(url)

    def _download_allowed(self, download) -> bool:
        """Whether a page's download goes ahead. Not from a page that isn't in a tab or window (Browse for Me's and
        Live Folders' readers); a file that can run things on your Mac (an app, a script, an installer) asks first; and so
        does a page's second file within a few seconds, so a page can't fill your Downloads folder."""
        page = download.page()
        view = webengine.view_of(page)
        if page is not None and view is None:  # (a tab in the background is still yours: ⌘-clicking a file's link)
            print(f"Refused a download from a page with no window: {download.url().toString()[:120]}")
            return False
        name = download.downloadFileName()
        host = display_host(download.url().toString()) or "A page"
        over = self._window_showing(page) or self  # (asked on the window it's from)
        if downloads_risky(name):
            return prompts.confirm_now(over, "Download File", f"“{name}” can run programs on {for_here('your Mac')}. Download it "
                                       f"from {host} anyway?\n\nOnly download it if you trust where it came from.",
                                       action="Download")
        now, key = time.monotonic(), id(page)
        # (the pages done with let go: kept, the table grew with every page that downloaded, and a new page given
        # an old one's number was taken for it)
        self._recent_downloads = {k: v for k, v in self._recent_downloads.items() if v and now - v[-1] < 8}
        recent = [t for t in self._recent_downloads.get(key, []) if now - t < 8]
        self._recent_downloads[key] = recent + [now]
        if recent:
            return prompts.confirm_now(over, "Download Files", f"{host} wants to download several files. Allow "
                                       f"“{name}”?", action="Allow")
        return True

    def _download_finished(self, item, download):
        # Tidy Downloads: Claude gives the file a readable name (not for a private window's: that would
        # send where it came from to Claude)
        private = getattr(item, "private", False)
        if download.state() == download.DownloadState.DownloadCompleted:
            mark_downloaded(item.path)  # (from the internet: checked before it opens; Qt doesn't mark it)
        if download.state() == download.DownloadState.DownloadCompleted:
            self.emit("download_done", item, download)  # (Claude's readable names, say)

    @property
    def downloads_window(self) -> DownloadsWindow:
        if self._downloads is None:
            self._downloads = DownloadsWindow(self)
        return self._downloads

    def show_downloads(self, url=""):
        if self._native_downloads is None:
            from .downloads_native import chooser
            self._native_downloads = chooser(self)
        (self._native_downloads or self.downloads_window).open(url)
        if (button := self.feature("downloads_button")) is not None:
            button.looked()  # (what's finished is seen: its dot goes)

    def download_video(self, tab=None):
        tab = tab or self.current_tab
        self.show_downloads(tab.url if tab else "")

    def download_settings(self):
        edit_download_settings(self, self)
