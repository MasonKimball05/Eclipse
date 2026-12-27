# PDFs in a tab: clicking one shows it (the engine's own viewer: its pages, zoom, print, save), as in any browser. Qt leaves
# that off, so each was downloaded instead: Settings → Downloads can have it so again.
#
# What's in one isn't in its page, only a picture drawn by the viewer: asked about, or kept as a source, the file's fetched
# again quietly (from the cache, mostly) to a folder of its own, read (pdf_source.py) and deleted.

import shutil
import tempfile
from pathlib import Path

from PyQt6 import sip
from PyQt6.QtCore import QObject, QTimer, QUrl

from . import webengine
from .errand import Errand

SETTING = "pdfs_in_tabs"
FETCH_MS = 60_000


class PdfTabs(QObject):
    def __init__(self, browser):
        super().__init__(browser)
        self.browser = browser
        self.errand = Errand(self)
        self._wanted = {}  # an address being fetched → those waiting for its file

    def apply(self, profiles):
        on = self.browser.store.settings.get(SETTING, True)
        for profile in profiles:
            webengine.show_pdfs(profile, on)

    @staticmethod
    def ask(view, done):
        """done(whether it's a PDF that `view` is showing)."""
        view.page().runJavaScript("document.contentType", webengine.OURS, lambda kind: done(kind == "application/pdf"))

    def words(self, view, done):
        """done(the words of the page in `view`), a PDF's too."""
        def then(pdf):
            if sip.isdeleted(view):
                return
            if pdf:
                from . import pdf_source
                url = view.url().toString()
                self.file(view, lambda path, over: self.errand.run(
                    lambda: pdf_source.read(path, url), lambda got: (over(), done("\n\n".join(got["pages"]).strip())),
                    lambda _why: (over(), done(""))), lambda: done(""))
            else:
                view.page().toPlainText(done)
        self.ask(view, then)

    def file(self, view, then, failed):
        """then(the file of the PDF in `view`, what to call when you've done with it), or failed()."""
        url = view.url().adjusted(QUrl.UrlFormattingOption.RemoveFragment)
        if url.isLocalFile():
            then(url.toLocalFile(), lambda: None)
            return
        folder = tempfile.mkdtemp(prefix="eclipse-pdf-")
        over = lambda: shutil.rmtree(folder, ignore_errors=True)  # noqa: E731
        waiting = {"folder": folder, "then": then, "over": over, "failed": failed}
        key = (id(view.page()), url.toString())
        self._wanted.setdefault(key, []).append(waiting)

        def too_long():
            if waiting in self._wanted.get(key, []):
                self._wanted[key].remove(waiting)
                over()
                failed()
        QTimer.singleShot(FETCH_MS, too_long)
        view.page().download(url, "page.pdf")

    def takes(self, download) -> bool:
        """A download that's one of these: kept out of Downloads, and never announced."""
        key = (id(download.page()), download.url().toString())
        if key not in self._wanted and download.mimeType() == "application/pdf":  # (sent on to another address on the way)
            key = next((k for k in self._wanted if k[0] == key[0]), key)
        waiting = self._wanted.get(key)
        if not waiting:
            return False
        one = waiting.pop(0)
        if not waiting:
            del self._wanted[key]
        download.setDownloadDirectory(one["folder"])
        download.setDownloadFileName("page.pdf")

        def finished():
            if webengine.is_saved(download):
                one["then"](str(Path(one["folder"]) / "page.pdf"), one["over"])
            else:
                one["over"]()
                one["failed"]()
        download.isFinishedChanged.connect(finished)
        download.accept()
        return True
