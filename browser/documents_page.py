# Documents, on a Constellation's page: the files attached to it (documents.py), each opened, shown in its folder or taken out.
# Attached with the button, by dragging them onto the page, from Downloads or from ⌘T.

import datetime

from PyQt6.QtCore import QFileInfo, Qt
from PyQt6.QtWidgets import QFileIconProvider, QFrame, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from . import constellations, documents
from .days import day_words
from .icons import icon
from .shortcuts import for_here

ABOUT = {"paper": "The assignment sheet, a rubric, your notes, or the paper itself if you write it in Word.",
         "talk": "Your outline, notes, or the pictures that go on the slides.",
         "biochem": "The assignment sheet, lab data, your notes, or the paper itself if you write it in Word.",
         "study": "Slides, handouts, a study guide or your notes.",
         "code": "What goes with the project but not in its repo: a spec, a design, your notes."}

ICONS = {"document": "ph.article", "spreadsheets": "ph.table", "presentation": "ph.presentation"}


def added_words(at) -> str:
    day = datetime.date.fromtimestamp(at) if at else None
    return "" if day is None else "Added today" if day == datetime.date.today() else f"Added {day_words(day.isoformat())}"


class DocumentsView(QWidget):
    def __init__(self, page, one):
        super().__init__()
        from .constellation_page import _button, _label, _row
        self.page, self.one, self.feature = page, one, page.feature
        self.cards = []
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(12)
        v.addWidget(_label(f"{ABOUT[one['kind']]} Eclipse keeps a copy of each file in here and opens that one, so your changes stay with it."))
        self.attach = _button("Attach Documents…", lambda: self.feature.choose_documents(one), "Primary")
        v.addLayout(_row(self.attach, _label("Or drag them onto this page", "Hint", wrap=False), spacing=12))
        page.offer_open(v)  # (a Google Doc that's open in here)
        if one["documents"]:
            page._finder(v, one, "Find a document", len(one["documents"]))
        for entry in one["documents"]:
            card = DocumentCard(self, entry)
            self.cards.append(card)
            v.addWidget(card)
        v.addWidget(_label("Files stay on this computer. A Google Doc, Sheet or Slides open in here can be attached too: it stays in Google, and its link is kept. None of them are synced or put in a file you share, and Claude reads one only while you have it switched on under Ask.", "Hint"))


class DocumentCard(QFrame):
    def __init__(self, view, entry):
        super().__init__()
        from .constellation_page import _button, _label, _row
        self.page, self.feature, self.one, self.entry = view.page, view.feature, view.one, entry
        self.setObjectName("OptionsCard")
        self.path = self.feature.store.document(self.one, entry)
        name = self.path.name if self.path else entry["name"]
        across = QHBoxLayout(self)
        across.setContentsMargins(18, 14, 18, 12)
        across.setSpacing(14)
        picture = QLabel()
        url = entry.get("url")
        picture.setPixmap(icon(ICONS[documents.online(url)[0]], self.page.browser.theme.panel_text).pixmap(36, 36) if url else QFileIconProvider().icon(QFileInfo(str(self.path or entry["name"]))).pixmap(36, 36))
        across.addWidget(picture, 0, Qt.AlignmentFlag.AlignTop)
        v = QVBoxLayout()
        v.setSpacing(6)
        across.addLayout(v, 1)
        v.addWidget(_label(name, "InfoTitle"))
        try:
            size = self.path.stat().st_size if self.path else entry["size"]  # (as it is now: it may have been written in)
        except OSError:
            size = entry["size"]
        v.addWidget(_label(" · ".join(filter(None, [documents.what(name), documents.size_words(size), added_words(entry["added"]), entry.get("asks") and "Switched on under Ask"]))
                           if self.path else " · ".join(filter(None, [documents.ONLINE[documents.online(url)[0]], added_words(entry["added"])])) if url else
                           "Its file isn't here any more", "Hint"))
        folder = lambda: self.feature.show_document(self.one, entry)  # noqa: E731
        self.buttons = [_button("Open", lambda: self.feature.open_document(self.one, entry), says=f"Open {name}")] if url else []
        if self.path:
            self.buttons.append(_button("Open", lambda: self.feature.open_document(self.one, entry), says=f"Open {name}") if documents.opens(name) else
                                _button(for_here("Show in Finder"), folder, says=f"{for_here('Show in Finder')}: {name}"))
            if self.can_be_a_source():
                self.buttons.append(_button("Add as a Source", self.as_source, says=f"Add {name} as a source"))
        self.more = _button("•••", lambda: self.page.pop(self.more, self.fill_more), says=f"More for {name}")
        v.addLayout(_row(*self.buttons, self.more))

    def can_be_a_source(self) -> bool:
        return self.path is not None and documents.ending(self.path.name) == "pdf" and not constellations.is_code(self.one) and \
            not any(s["file"] == constellations.line(self.path.stem, 200) for s in self.one["sources"])

    def as_source(self):
        self.feature.add_pdf(str(self.path), self.one)

    def fill_more(self, menu):
        act = self.page.browser._act
        if self.path:
            if documents.opens(self.path.name):
                act(menu, "ph.folder-open", for_here("Show in Finder"), lambda: self.feature.show_document(self.one, self.entry))
            if self.one["kind"] in ("paper", "biochem") and documents.ending(self.path.name) in documents.READS:
                act(menu, "ph.clipboard-text", "Use as the Assignment…", lambda: self.feature.read_assignment(self.one, self.entry))
            if constellations.is_talk(self.one) and documents.ending(self.path.name) in documents.READS:
                act(menu, "ph.presentation", "Make Slides from It…", lambda: self.feature.outline_from(self.one, self.entry))
            menu.addSeparator()
        act(menu, "ph.trash", "Remove", self.remove)

    def remove(self):
        self.page.browser.toast(f"“{self.entry['name'][:60]}” removed", self.feature.store.remove_document(self.one, self.entry))
