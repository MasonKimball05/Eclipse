# Mark up a PDF: highlight it, put notes and words on it, draw, sign, and fill in its form, then Save a Copy…. A
# window of its own around Apple's PDFKit (native/Sources/PdfMarkup.swift), so only on a Mac with the native pages.
# From a download's right-click menu (or the message as a PDF finishes downloading), File → Mark Up PDF…, ⌘T, or a
# PDF opened with Eclipse from the Finder.
#
# The original is never written to. Quitting with marks not saved keeps them in a copy beside it, and says so at the
# next launch.

from pathlib import Path

from PyQt6.QtCore import QTimer
from PyQt6.QtWidgets import QFileDialog

from . import native
from .features import Feature

KEPT_SETTING = "pdf_kept"  # (the copies made as Eclipse quit, to tell you about at the next launch)


def is_pdf(path) -> bool:
    return Path(path).suffix.lower() == ".pdf"


def copy_path(source: Path) -> Path:
    """Where a copy kept at quitting goes: beside the original, never over a file that's there."""
    n, name = 1, f"{source.stem} (marked up)"
    while (path := source.with_name(f"{name}{f' {n}' if n > 1 else ''}.pdf")).exists():
        n += 1
    return path


class PdfMarkupFeature(Feature):
    name = "pdf_markup"

    def __init__(self, window):
        super().__init__(window)
        self.pages: dict[str, native.NativePage] = {}  # (each open PDF's window)

    def ready(self):
        kept = self.window.store.settings.pop(KEPT_SETTING, None)
        if kept:
            QTimer.singleShot(1500, lambda: self._say_kept(kept))

    def _say_kept(self, kept):
        from .downloads import reveal_in_finder
        there = [p for p in kept if Path(p).exists()]
        if there:
            self.window.toast(f"Your marks were kept in “{Path(there[0]).name}”", lambda: reveal_in_finder(there[0]), "Show")

    def open(self, path) -> bool:
        path = str(Path(path).resolve())
        page = self.pages.get(path)
        if page is not None and page.is_open():
            page.front()
            return True
        if not native.available():
            self.window.toast("Marking up PDFs needs a Mac")
            return False
        page = native.NativePage({"page": "pdf", "path": path, "title": Path(path).name, "width": 900, "height": 900,
                                  "min_width": 640, "min_height": 420,
                                  **native.theme_state(self.window.theme)}, self.window)
        if not page.id:
            self.window.toast(f"Couldn't open “{Path(path).name}”: it may be damaged, or not a PDF")
            return False
        self.pages[path] = page
        page.action.connect(self._act)
        page.closed.connect(lambda: self.pages.pop(path, None))
        return True

    def _act(self, name, event):
        if name == "link" and str(event.get("url", "")).lower().startswith(("http://", "https://")):
            self.window.open_url(event["url"])  # (never another app's link, or a file: the PDF came from anywhere)
            self.window.bring_to_front()
        elif name == "saved":
            from .downloads import reveal_in_finder
            path = event.get("path", "")
            self.window.toast(f"Saved “{Path(path).name}”", lambda: reveal_in_finder(path), "Show")

    def choose(self):
        def opened(path):
            if path:
                self.open(path)
        from .downloads import ytdlp_settings
        folder = ytdlp_settings(self.window.store)["folder"]
        opened(QFileDialog.getOpenFileName(self.window, "Mark Up PDF", folder, "PDF (*.pdf)")[0])

    # --- Where it's offered ---------------------------------------------------------------------------------

    def file_actions(self, path):
        return [("Mark Up", lambda: self.open(path))] if is_pdf(path) and native.available() else []

    def open_file(self, path):
        return True if is_pdf(path) and native.available() and self.open(path) else None

    def commands(self):
        return [("Mark Up a PDF (Highlight, Sign, Fill In)…", "ph.file-pdf", self.choose)] if native.available() else []

    def menus(self, add, menus, bar):
        if native.available():
            add(menus["File"], "Mark Up PDF…", "", self.choose)

    def theme_changed(self):
        for page in self.pages.values():
            page.update(native.theme_state(self.window.theme))

    def shutdown(self):
        kept = []
        for path, page in list(self.pages.items()):
            copy = copy_path(Path(path))
            page.update({"command": {"do": "keep", "path": str(copy)}})
            if page.state().get("unsaved"):  # (its folder can't be written to: Downloads)
                copy = copy_path(Path.home() / "Downloads" / Path(path).name)
                page.update({"command": {"do": "keep", "path": str(copy)}})
            if copy.exists():
                kept.append(str(copy))
            page.close()
        if kept:
            self.window.store.settings[KEPT_SETTING] = kept
            self.window.store.save()


FEATURE = PdfMarkupFeature
