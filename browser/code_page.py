# A code project's page (constellation_page.py makes it, and its top): the code you've kept, Find (GitHub, your folders, the
# web), the Files in its repo, and its History. What's typed and found is code_project.Project's: this only shows it.
#
# Code is only ever shown as plain text.

from PyQt6 import sip
from PyQt6.QtCore import QSize, Qt
from PyQt6.QtGui import QColor, QSyntaxHighlighter, QTextCharFormat
from PyQt6.QtWidgets import (QCheckBox, QComboBox, QFileDialog, QFrame, QHBoxLayout, QLabel, QLineEdit, QPlainTextEdit, QPushButton, QScrollArea,
                             QSizePolicy, QVBoxLayout, QWidget)

from . import code_find, code_repo
from .code_colors import DARK, LIGHT, spans
from .code_project import PLACES, said_path
from .downloads import open_folder, reveal_in_finder
from .icons import icon
from .shortcuts import for_here
from .sidebar_common import allow
from .theme import mono_font, quiet_scrollbars, rgba
from .theme import ink as as_ink
from .umbra import open_folder as open_in_umbra, umbra_opens

VIEWS = (("list", "Overview", "Your project, and the code you've kept for it"), ("find", "Find Code", "Find code on GitHub, in your folders or on the web"),
         ("files", "Files", "What's in your project, and its commits"), ("ask", "Ask Claude", "Ask Claude about the code"))
TRY = ("debounce", "parse csv", "retry backoff")  # (looked for on GitHub when pressed)
FEW, MANY = 12, 32  # (lines shown of a piece, and when it's opened up)
MOST_CHANGED = 60  # (files in one commit from here)
FIRST = 400  # (lines read into one that isn't)
LONGEST = 1000  # (of a line: squeezed code can be all one, and takes seconds to lay out)


def ago(at) -> str:
    import time
    then, now = time.localtime(at), time.localtime()
    return time.strftime("%b ", then) + str(then.tm_mday) + (f", {then.tm_year}" if then.tm_year != now.tm_year else "")


class Code(QPlainTextEdit):
    """Code to read. The page scrolls under the mouse, unless you've clicked in here."""

    def __init__(self, text, lines, name="Code", file="", dark=True):
        super().__init__()
        self.setReadOnly(True)
        self.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse | Qt.TextInteractionFlag.TextSelectableByKeyboard)
        self.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.setFont(mono_font(11))
        self.setStyleSheet(f"font-family: {', '.join(self.font().families())}; font-size: 12px;")
        self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.setAccessibleName(name)
        self.setPlainText("\n".join(line if len(line) <= LONGEST else line[:LONGEST] + " …" for line in text.split("\n")))
        self.colors = Colors(self.document(), code_find.language(file), dark) if code_find.language(file) else None
        self.ensurePolished()
        self.setTabStopDistance(self.fontMetrics().horizontalAdvance(" ") * 4)
        shown = min(lines, self.blockCount())
        self.setFixedHeight(self.fontMetrics().lineSpacing() * shown + 30)

    def sizeHint(self):
        return QSize(200, self.height())

    def minimumSizeHint(self):
        return QSize(80, self.height())

    def wheelEvent(self, event):
        if self.hasFocus() or abs(event.angleDelta().x()) > abs(event.angleDelta().y()):
            super().wheelEvent(event)
        else:
            event.ignore()


class Colors(QSyntaxHighlighter):
    def __init__(self, document, language, dark):
        super().__init__(document)
        self.language, self.how = language, {}
        for kind, color in (DARK if dark else LIGHT).items():
            self.how[kind] = QTextCharFormat()
            self.how[kind].setForeground(QColor(color))

    def highlightBlock(self, text):
        found, inside = spans(text, self.language, self.previousBlockState())
        for at, long, kind in found:
            self.setFormat(at, long, self.how[kind])
        self.setCurrentBlockState(inside)


class Changes(QSyntaxHighlighter):
    """What a commit added in green, and took away in red."""

    def __init__(self, document, dark):
        super().__init__(document)
        self.added, self.gone, self.where = QTextCharFormat(), QTextCharFormat(), QTextCharFormat()
        self.added.setForeground(QColor("#6fcf8f" if dark else "#1a7f37"))
        self.gone.setForeground(QColor("#ff8a80" if dark else "#b3261e"))
        self.where.setForeground(QColor("#9a9aa2" if dark else "#6e6e76"))

    def highlightBlock(self, text):
        how = self.where if text.startswith(("diff ", "index ", "@@", "+++", "---", "new file", "deleted file")) else \
            self.added if text.startswith("+") else self.gone if text.startswith("-") else None
        if how is not None:
            self.setFormat(0, len(text), how)


class Step(QPushButton):
    """Something to do, as a row to press: a picture, what it is, and what comes of it."""

    def __init__(self, theme, picture, title, about):
        super().__init__()
        self.setAccessibleName(f"{title}: {about}")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setObjectName("Step")
        text = theme.panel_text
        self.setStyleSheet(f"QPushButton#Step {{ background: {rgba(text, 0.05)}; border: 1px solid {rgba(text, 0.09)}; border-radius: 12px; }}"
                           f"QPushButton#Step:hover, QPushButton#Step:focus {{ background: {rgba(text, 0.1)}; }}")
        line = QHBoxLayout(self)
        line.setContentsMargins(18, 14, 18, 14)
        line.setSpacing(16)
        image, arrow, words = QLabel(), QLabel(), QVBoxLayout()
        image.setPixmap(icon(picture, theme.accent_text).pixmap(24, 24))
        arrow.setPixmap(icon("ph.caret-right", theme.panel_text).pixmap(14, 14))
        words.setSpacing(2)
        self.title, self.about = QLabel(title), QLabel(about)
        self.title.setObjectName("InfoTitle")
        self.about.setObjectName("Hint")
        for label in (self.title, self.about):
            label.setTextFormat(Qt.TextFormat.PlainText)
            label.setWordWrap(True)
            words.addWidget(label)
        line.addWidget(image)
        line.addLayout(words, 1)
        line.addWidget(arrow)
        for part in (image, arrow, self.title, self.about):
            part.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)

    def sizeHint(self):  # (a button's own is its text's, and it has none)
        return self.layout().sizeHint()

    def minimumSizeHint(self):
        return self.layout().minimumSize()


class CodeView(QWidget):
    """The part under the top, whichever it's on."""

    def __init__(self, page, one, project):
        super().__init__()
        self.page, self.one, self.project, self.store = page, one, project, page.store
        self.v = QVBoxLayout(self)
        self.v.setContentsMargins(0, 0, 0, 0)
        self.v.setSpacing(12)
        self.pieces, self.pages, self.hits, self.box = [], [], [], None
        self.shows = one["view"]
        self.dark = page.browser.theme.panel_text.lightness() > 128
        {"list": self._kept, "find": self._find, "files": self._files, "history": self._history}[one["view"]]()

    def _parts(self):
        from .constellation_page import _button, _label, _row
        return _button, _label, _row

    def _card(self, *inside):
        card = QFrame()
        card.setObjectName("OptionsCard")
        v = QVBoxLayout(card)
        v.setContentsMargins(18, 14, 18, 12)
        v.setSpacing(8)
        for part in inside:
            v.addWidget(part) if isinstance(part, QWidget) else v.addLayout(part)
        self.v.addWidget(card)
        return card

    # --- Kept ------------------------------------------------------------------------------------------------

    def _start(self):
        """With nothing kept yet: what can be done here, each a click."""
        _button, _label, _row = self._parts()
        project, theme = self.project, self.page.browser.theme
        many = len(project.files or [])
        self.steps = {
            "find": Step(theme, "ph.magnifying-glass", "Find code to use", "Search GitHub, your own folders or the web, and keep the parts you want"),
            "files": Step(theme, "ph.folder", "Look through your files", "Reading…" if project.files is None else
                          f"{many} file{'' if many == 1 else 's'} in {said_path(self.one['repo'])}" if many else "Your folder's empty so far"),
            "ask": Step(theme, "ph.chat-circle", "Ask Claude about it", "What a part does, what could go wrong, or what to do next")}
        if project.files == [] and not project.commits and not project.trouble:
            if project.other is None:
                project.other = code_repo.called(self.one["name"], code_repo.yours()) or False
            if project.other:
                self.use = _button("Use That One", lambda: self._use(project.other), "Primary")
                self._card(_label("Is this the right folder?", "InfoTitle"),
                           _label(f"This one's empty, and you have a project called {project.other.name} in {said_path(str(project.other))}."), _row(self.use))
        self.v.addWidget(_label("Where to start", "InfoTitle"))
        for view, step in self.steps.items():
            step.clicked.connect(lambda _on=False, w=view: self.page.set_view(w))
            self.v.addWidget(step)
        self.v.addWidget(_label(for_here("Seen some code on a page? Select it, right-click and choose Keep Code in. On a file's page on GitHub, "
                                         "⌥⌘K keeps the whole file."), "Hint"))

    def _use(self, folder):
        before = self.one["repo"]

        def put(repo):
            self.one["repo"] = str(repo)
            self.store.save(self.one)
            self.project.look()
        put(folder)
        self.page.browser.toast(f"Your project's folder is {said_path(str(folder))} now", lambda: put(before))

    def _kept(self):
        _button, _label, _row = self._parts()
        one, project = self.one, self.project
        if not self.page.looking.strip():
            self._repo_top(latest=True)
        if not one["pieces"] and not one["sources"]:
            self._start()
        elif one["pieces"]:
            self.v.addWidget(_label("Code you've kept", "InfoTitle"))
        self.page._finder(self.v, one, "Find in what's kept: names, notes and code", len(one["pieces"]) + len(one["sources"]))
        newest, pages = self.page.kept("pieces")[::-1], self.page.kept("sources")[::-1]
        self.fit = len(newest) + len(pages)  # (how many say what's being looked for)
        for piece in newest[:project.showing]:
            card = PieceCard(self, piece)
            self.pieces.append(card)
            self.v.addWidget(card)
        if left := len(newest) - project.showing:
            if left > 0:
                def more():
                    project.showing += 20
                    self.page.refresh()
                self.v.addLayout(_row(_button(f"Show Earlier ({left})", more)))
        if pages:
            self.v.addWidget(_label("Pages", "InfoTitle"))
        for source in pages:
            buttons = [_button("Open", lambda s=source: self.page.browser.open_url(s["url"]))] if source["url"] else []
            if source["offline"]:
                buttons.append(_button("Kept Text", lambda s=source: self.page.feature.open_kept(one, s)))
            buttons.append(_button("Edit Note…" if source["note"] else "Add a Note…", lambda s=source: self._note(s)))
            buttons.append(_button("Remove", lambda s=source: self.page.browser.toast("Page removed", self.store.remove_source(one, s)), "Link"))
            self.pages.append(self._card(_label(source["title"] or source["file"] or source["url"]),
                                         _label(source["container"] or source["url"] or "PDF", "Hint"), *([_label(f"Note: {source['note']}")] if source["note"] else []),
                                         _row(*buttons)))
            self.pages[-1].source = source

    def _note(self, source):
        from .constellation_page import NoteForm
        self.page.feature._show(NoteForm(self.page.feature, self.one, source))

    # --- Find ------------------------------------------------------------------------------------------------

    def _find(self):
        _button, _label, _row = self._parts()
        project, one = self.project, self.one
        self.places = {}
        for place, called in PLACES.items():
            button = self.places[place] = _button(called, lambda p=place: self._look_in(p), "Segment", f"Look for code: {called}")
            button.setCheckable(True)
            button.setChecked(place == project.place)
        self.language = QComboBox()
        self.language.setAccessibleName("Language")
        self.language.addItem("Any language", "")
        for called in sorted(set(code_find.KINDS.values())):
            self.language.addItem(called, called)
        self.language.setCurrentIndex(max(0, self.language.findData(project.language)))
        self.language.activated.connect(lambda _i: setattr(project, "language", self.language.currentData()))
        self.box = QLineEdit(project.query)
        self.box.setPlaceholderText({"github": "Words that would be in the code, such as debounce", "here": "Code to find in your folders",
                                     "web": "What to search the web for"}[project.place])
        self.box.setAccessibleName("Find code")
        self.box.textEdited.connect(lambda text: setattr(project, "query", text))
        self.box.returnPressed.connect(self._go)
        self.go = _button("Searching…" if project.busy else "Search", self._go, "Primary")
        self.go.setEnabled(not project.busy)
        across = QHBoxLayout()
        across.addWidget(self.box, 1)
        across.addWidget(self.go)
        parts = [_row(_label("Look in", wrap=False), *self.places.values(), self.language, spacing=4), across]
        if project.place == "here":
            for folder in one["folders"]:
                parts.append(_row(_label(said_path(folder), "Hint", wrap=False),
                                  _button("Remove", lambda f=folder: self._folders([k for k in one["folders"] if k != f]), "Link", f"Don't look in {folder}")))
            parts.append(_row(_button("Add a Folder…", self._add_folder)))
            parts.append(_label("Only these folders are looked in, and nothing in them is sent anywhere. Hidden files, and ones that look like "
                                "they hold keys or passwords, are left out.", "Hint"))
        elif project.place == "web":
            parts.append(_label("Opens in a tab in here. On a page you like, select the code, right-click and choose Keep Code in.", "Hint"))
        else:
            if not project.query and not project.results:
                self.tries = [_button(words, lambda w=words: self._try(w), says=f"Search GitHub for {words}") for words in TRY]
                parts.append(_row(_label("Try", "Hint", wrap=False), *self.tries))
            parts.append(_label("Searches with your GitHub account, so your own private repos are in it. GitHub allows ten searches a minute.", "Hint"))
        self._card(*parts)
        self.said = _label(project.said, "Hint")
        self.said.setVisible(bool(project.said))
        self.v.addWidget(self.said)
        for hit in project.results or []:
            self._hit(hit)
        if not project.results and not project.busy and not project.said:
            self.v.addWidget(_label("What happens next", "InfoTitle"))
            for n, words in enumerate(("Press Keep on anything useful. It goes in your Overview, with where it came from and its license.",
                                       "There, select only the lines you need, if you don't want it all.",
                                       "Press Add to Repo… to put it in your project as a commit of its own. Nothing's sent to GitHub.")[:1 if project.place == "web" else 3], 1):
                self.v.addWidget(_label(f"{n}.  {words}" if project.place != "web" else "What you keep goes in your Overview, with where it came from.", "Hint"))

    def _try(self, words):
        self.project.query = words
        self._go()

    def _hit(self, hit):
        _button, _label, _row = self._parts()
        keep = _button("Keep", lambda: self._keep(keep, hit), "Primary", f"Keep {hit['file']}")
        see = _button("Open", lambda: self.page.browser.open_url(hit["url"])) if hit.get("url") else \
            _button(for_here("Show in Finder"), lambda: reveal_in_finder(hit["path"]))
        where = hit["title"] + (" · private" if hit.get("private") else "") + (f" · line {hit['line']}" if hit.get("line") else "")
        card = self._card(_label(hit["file"]), _label(where, "Hint"), *([Code(hit["lines"], 8, hit["file"], hit["file"], self.dark)] if hit["lines"] else []), _row(keep, see))
        card.keep, card.hit = keep, hit
        self.hits.append(card)

    def _keep(self, button, hit):
        button.setEnabled(False)
        button.setText("Keeping…")

        def kept(_piece, fresh):
            self.page.browser.toast(f"{hit['file'].rsplit('/', 1)[-1]} {'kept' if fresh else 'was already here'}",
                                    lambda: sip.isdeleted(self.page) or self.page.set_view("list"), "Show")

        def failed(why):
            self.page.browser.toast(why)
            if not sip.isdeleted(button):
                button.setEnabled(True)
                button.setText("Keep")
        self.project.keep(hit, kept, failed)

    def _look_in(self, place):
        self.project.place = place
        self.project.clear()
        self.project.focused = True
        self.page.refresh()

    def _go(self):
        self.project.focused = True
        self.project.search()

    def _folders(self, folders):
        self.one["folders"] = folders
        self.project.clear()
        self.store.save(self.one)

    def _add_folder(self):
        picked = QFileDialog.getExistingDirectory(self.page.browser, "Look for Code In", str(code_repo.Path.home()))
        if picked:
            self.add_folder(picked)

    def add_folder(self, picked):
        if picked not in self.one["folders"]:
            self._folders([*self.one["folders"], picked][-20:])

    # --- Files, and History -------------------------------------------------------------------------------------

    def _repo_top(self, latest=False) -> bool:
        """Where the repo is, and what's not committed; and its `latest` commit. False if there's nothing to show under it."""
        _button, _label, _row = self._parts()
        project, one = self.project, self.one
        if project.trouble:
            self._card(_label(project.trouble), _row(_button("Name and Folder…", self.page.edit_assignment, "Primary")))
            return False
        if project.files is None:
            self.v.addWidget(_label("Reading…", "Hint"))
            return False
        buttons = [_button(for_here("Show in Finder"), lambda: open_folder(one["repo"])), _button("Look Again", project.look, "Link", "Read the repo again")]
        if umbra_opens():
            buttons.insert(1, _button("Open in Umbra", lambda: open_in_umbra(one["repo"]), says="Open a terminal in the repo, in Umbra"))
        if project.dirty:
            self.commit = _button("Commit…", lambda: self.page.feature._show(commit_form(self.page.feature, one)), "Primary", "Commit your changes")
            buttons.insert(0, self.commit)
        if project.remote:
            buttons.insert(1, _button("Open Its Website", lambda: self.page.browser.open_url(project.remote)))
        if latest:
            many, last = len(project.files), project.commits[0] if project.commits else None
            card = [_label("Your project", "InfoTitle"), _label(f"{many or 'No'} file{'' if many == 1 else 's'}{'' if many else ' yet'} in {said_path(one['repo'])}")]
            if last is not None:
                card.append(_label(f"Last commit: {last['title']} · {ago(last['at'])}", "Hint"))
        else:
            card = [_label(said_path(one["repo"]))]
        self._card(*card, *([_label(
            f"Not committed: {', '.join(project.dirty[:4])}{f' and {len(project.dirty) - 4} more' if len(project.dirty) > 4 else ''}", "Hint")]
            if project.dirty else []), _row(*buttons))
        return True

    def _files_or_history(self):
        _button, _label, _row = self._parts()
        self.kinds = {}
        for view, called, says in (("files", "Browse", "What's in it"), ("history", "Commits", "What's been committed, newest first")):
            button = self.kinds[view] = _button(called, lambda w=view: self.page.set_view(w), "Segment", says)
            button.setCheckable(True)
            button.setChecked(view == self.one["view"])
        self.v.addLayout(_row(*self.kinds.values(), spacing=4))

    def _files(self):
        _button, _label, _row = self._parts()
        project = self.project
        if not self._repo_top():
            return
        self._files_or_history()
        self.names = {}
        if project.file is not None:
            name, text = project.file

            def close():
                project.file = None
                self.page.refresh()
            self.opened = Code(text, MANY, name, name, self.dark)
            path = code_repo.Path(self.one["repo"], name)
            self._card(_label(name), self.opened, _row(_button(for_here("Show in Finder"), lambda: reveal_in_finder(str(path))), _button("Close", close, "Link")))
        if not project.files:
            self.v.addWidget(_label("Nothing in it yet. Add to Repo…, on something you've kept, puts it here.", "Hint"))
            return
        if len(project.files) > 10:
            self.box = QLineEdit(project.wanted)
            self.box.setPlaceholderText("Find a file by name")
            self.box.setAccessibleName("Find a file")
            self.box.setClearButtonEnabled(True)
            self.box.textChanged.connect(self._want)
            self.v.addWidget(self.box)
        self.listed = self._card()
        self.listed.layout().setSpacing(0)
        self._list_files()

    def _want(self, text):
        self.project.wanted = text
        self._list_files()

    def go_to(self, folder):
        self.project.folder = folder
        self._list_files()

    def _list_files(self):
        """The folder you're in: its folders, then its files; or every file whose name has what's typed."""
        _button, _label, _row = self._parts()
        project, box, theme = self.project, self.listed.layout(), self.page.browser.theme
        while box.count():
            old = box.takeAt(0).widget()
            old.hide()  # (now: it's a moment before it's gone, and the new ones would be drawn over it)
            old.deleteLater()
        self.names, self.folders = {}, {}
        color = QColor(theme.panel_text)
        color.setAlphaF(as_ink(color, 0.6))
        pictures = {name: icon(name, color) for name in ("ph.folder", "ph.file", "ph.arrow-left")}

        def line(name, does, picture, says):
            button = _button(name, does, "Link", says)
            button.setIcon(pictures[picture])
            button.setStyleSheet(f"text-align: left; color: {theme.panel_text.name()};")
            box.addWidget(button)
            return button
        wanted = project.wanted.casefold().split()
        if wanted:
            found = [f for f in project.files if all(w in f.casefold() for w in wanted)]
        else:
            if project.folder and not any(f.startswith(project.folder) for f in project.files):
                project.folder = ""  # (it's gone)
            here = project.folder
            if here:
                up = here.rstrip("/").rpartition("/")[0]
                self.up = line(f"Back to {up or 'the top'}", lambda: self.go_to(up and up + "/"), "ph.arrow-left", "Back a folder")
                box.addWidget(_label(here, "Hint"))
            inside = [f[len(here):] for f in project.files if f.startswith(here)]
            for name in sorted({f.partition("/")[0] for f in inside if "/" in f}, key=str.casefold):
                many = sum(f.startswith(name + "/") for f in inside)
                self.folders[name] = line(f"{name}   ({many})", lambda n=name: self.go_to(f"{here}{n}/"), "ph.folder", f"Open the folder {name}")
            found = [here + f for f in inside if "/" not in f]
        for name in found[:300]:
            self.names[name] = line(name if wanted else name.rpartition("/")[2], lambda n=name: project.open_file(n), "ph.file", f"Show {name}")
        if len(found) > 300:
            box.addWidget(_label(f"And {len(found) - 300} more", "Hint"))
        if wanted and not found:
            box.addWidget(_label("No file by that name", "Hint"))

    def _history(self):
        _button, _label, _row = self._parts()
        project = self.project
        if not self._repo_top():
            return
        self._files_or_history()
        if not project.commits:
            self.v.addWidget(_label("No commits yet. Each thing you add from here is one.", "Hint"))
        self.commits = {}
        for entry in project.commits:
            opened = project.commit is not None and project.commit[0]["commit"] == entry["commit"]

            def show(entry=entry, opened=opened):
                if opened:
                    project.commit = None
                    self.page.refresh()
                else:
                    project.open_commit(entry)
            button = self.commits[entry["commit"]] = _button("Hide" if opened else "What Changed", show, says=f"What changed in {entry['title']}")
            parts = [_label(entry["title"]), _label(f"{entry['commit'][:7]} · {entry['who']} · {ago(entry['at'])}", "Hint")]
            if opened:
                if entry["more"]:
                    parts.append(_label(entry["more"], "Hint"))
                self.opened = Code(project.commit[1] or "Nothing to show", MANY, "What changed")
                self.colors = Changes(self.opened.document(), self.dark)
                parts.append(self.opened)
            self._card(*parts, _row(button))


class PieceCard(QFrame):
    """Something you've kept: where it's from, its code, and into the repo."""

    def __init__(self, view, piece):
        super().__init__()
        _button, _label, _row = view._parts()
        self.view, self.page, self.store, self.one, self.piece = view, view.page, view.store, view.one, piece
        self.setObjectName("OptionsCard")
        self.v = QVBoxLayout(self)
        self.v.setContentsMargins(18, 14, 18, 12)
        self.v.setSpacing(8)
        lines = piece["lines"]
        self.v.addWidget(_label(piece["file"] or piece["title"] or "Code"))
        self.v.addWidget(_label(" · ".join(filter(None, [
            piece["title"] if piece["file"] else "", f"line{'s' if '-' in lines else ''} {lines}" if lines else "",
            piece["license"] or "license not known", "may be private" if piece["private"] else ""])), "Hint"))
        self.text = self.store.code(self.one, piece)
        whole = self.text.rstrip("\n").split("\n")
        self.open = piece["id"] in view.page.opened
        self.code = Code("\n".join(whole if self.open else whole[:FIRST]), MANY if self.open else FEW, piece["file"] or "Code",
                         piece["file"], view.dark)
        self.v.addWidget(self.code)
        from .constellations import waiting
        coming = waiting(piece)
        self.code.setVisible(bool(self.text) or not coming)
        if coming:
            self.v.addWidget(_label("Its code is on its way from your other computer", "Hint"))
        if piece["note"]:
            self.v.addWidget(_label(piece["note"], "Hint"))
        if piece["placed"]:
            commit = piece["placed"].get("commit")
            self.v.addWidget(_label(f"In the repo as {piece['placed']['file']}" + (f" · {commit[:7]}" if commit else " · not committed"), "Hint"))
        self.put = _button("Add to Repo Again…" if piece["placed"] else "Add to Repo…", self.add_to_repo, "" if piece["placed"] else "Primary")
        allow(self.put, self.text and self.page.one["repo"], "Choose a folder for the project's code first" if self.text else "Its code isn't on this computer yet")
        self.trim = _button("Keep Only What's Selected", self.keep_selected)
        self.trim.setVisible(False)
        self.code.selectionChanged.connect(lambda: self.trim.setVisible(self.code.textCursor().hasSelection()))
        buttons = [self.put, self.trim]
        if len(whole) > FEW:
            buttons.append(_button("Show Less" if self.open else f"Show More ({len(whole)} lines)", self.toggle))
        if piece["url"]:
            buttons.append(_button("Open", lambda: self.page.browser.open_url(piece["url"]), says="Open where it's from"))
        buttons.append(_button("Remove", self.remove, "Link", "Remove this from here"))
        self.v.addLayout(_row(*buttons))

    def toggle(self):
        self.page.opened ^= {self.piece["id"]}
        self.page.refresh()

    def keep_selected(self):
        """The lines the selection's in, whole."""
        cursor, document = self.code.textCursor(), self.code.document()
        first = document.findBlock(cursor.selectionStart()).blockNumber()
        end = document.findBlock(cursor.selectionEnd())
        last = end.blockNumber() - (1 if cursor.selectionEnd() == end.position() and end.blockNumber() > first else 0)
        text = "\n".join(self.text.split("\n")[first:last + 1]) + "\n"
        if not text.strip():
            return
        from_file = bool(self.piece["file"]) and not self.piece["part"]
        began = int(self.piece["lines"].split("-")[0]) if self.piece["lines"] else 1
        first, last = began + first, began + last
        lines = (f"{first}-{last}" if last > first else str(first)) if from_file else ""
        url = self.piece["url"]
        if code_find.blob(url) and lines:
            url = url.split("#")[0] + f"#L{first}" + (f"-L{last}" if last > first else "")
        back = self.store.trim(self.one, self.piece, text, lines, url)
        self.page.browser.toast(f"Kept {last - first + 1} line{'' if last == first else 's'}", back)

    def add_to_repo(self):
        self.page.feature._show(put_form(self.page.feature, self.one, self.piece))

    def remove(self):
        self.page.browser.toast("Removed from here" + (". It's still in the repo" if self.piece["placed"] else ""),
                                self.store.remove_piece(self.one, self.piece))


def commit_form(feature, one):
    from .constellation_page import _button, _Form, _label

    class CommitForm(_Form):
        """Your own changes: choose the files, say what you did."""

        def __init__(self):
            super().__init__(feature, "Commit")
            self.project, self.boxes = feature.project(one["id"]), {}
            self.message = QLineEdit()
            self.message.setPlaceholderText("What you changed")
            self.message.setMaxLength(300)
            self.message.textEdited.connect(lambda _text: self.say(""))
            self.form.addRow("Message", self.message)
            inside = QWidget()
            v = QVBoxLayout(inside)
            v.setContentsMargins(0, 0, 0, 0)
            held = False
            for name in self.project.dirty[:MOST_CHANGED]:
                box = self.boxes[name] = QCheckBox(name.replace("&", "&&"))
                inner = name.endswith("/")
                box.setChecked(not inner and not code_repo.guarded(name))
                allow(box, not inner, "It's a repo of its own: commit what's in it from there")
                held |= not inner and code_repo.guarded(name)
                see = _button("What Changed", lambda n=name: self.show_change(n), "Link", f"What changed in {name}")
                see.setAutoDefault(False)
                across = QHBoxLayout()
                across.addWidget(box, 1)
                across.addWidget(see)
                v.addLayout(across)
            v.addStretch(1)
            scroll = quiet_scrollbars(QScrollArea())
            scroll.setWidgetResizable(True)
            scroll.setFrameShape(QFrame.Shape.NoFrame)
            scroll.setWidget(inside)
            for behind in (inside, scroll.viewport()):
                behind.setAutoFillBackground(False)
            scroll.setFixedHeight(min(190, 34 * len(self.boxes) + 8))
            self.v.addWidget(scroll)
            if (left := len(self.project.dirty) - MOST_CHANGED) > 0:
                self.v.addWidget(_label(f"And {left} more, for another commit.", "Hint"))
            if held:
                self.v.addWidget(_label("Files that look like they hold keys or passwords start switched off. A commit keeps them for good.", "Hint"))
            self.change = QVBoxLayout()
            self.v.addLayout(self.change)
            self.finish("Commit")
            self.resize(600, 0)
            self.message.setFocus()

        def show_change(self, name):
            repo = one["repo"]

            def done(text):
                if sip.isdeleted(self):
                    return
                while self.change.count():
                    self.change.takeAt(0).widget().deleteLater()
                self.shown = Code(text or "Nothing to show", 14, f"What changed in {name}")
                self.colors = Changes(self.shown.document(), feature.window.theme.panel_text.lightness() > 128)
                self.change.addWidget(self.shown)
            self.project.run(lambda: code_repo.working(repo, name), done)

        def save(self):
            names = [n for n, box in self.boxes.items() if box.isChecked()]
            if not names or not self.message.text().strip():
                self.say("Say what you changed first" if names else "Choose a file first")
                return
            self.save_btn.setEnabled(False)

            def done(_sha):
                if not sip.isdeleted(self):
                    self.close()
                feature.window.toast(f"Committed {len(names)} file{'' if len(names) == 1 else 's'}")

            def failed(why):
                if not sip.isdeleted(self):
                    self.save_btn.setEnabled(True)
                    self.say(why)
            self.project.commit_files(names, self.message.text(), done, failed)
    return CommitForm()


def suggest(piece, there) -> str:
    """A name for it in the repo that isn't taken."""
    name = piece["file"] or (code_repo.folder_name(piece["title"])[:40] + ".txt")
    stem, dot, end = name.rpartition(".")
    stem, end = (stem, dot + end) if stem else (name, "")
    taken, at = {n.casefold() for n in there}, 2
    while name.casefold() in taken:
        name, at = f"{stem}-{at}{end}", at + 1
    return name


def put_form(feature, one, piece):
    from .constellation_page import _Form, _label

    class PutForm(_Form):
        def __init__(self):
            super().__init__(feature, "Add to Repo")
            self.project = feature.project(one["id"])
            there = [f for f in self.project.files or [] if f != code_repo.ORIGINS]
            self.name = QLineEdit(suggest(piece, self.project.files or []))
            self.name.setPlaceholderText("lib/debounce.py")
            self.name.textEdited.connect(lambda _text: self.say(""))
            self.more = QCheckBox("Add it to the end of a file that's there")
            self.more.setVisible(bool(there))
            self.end_of = QComboBox()
            self.end_of.addItems(there)
            self.more.toggled.connect(self._which)
            self.note = QLineEdit(piece["note"])
            self.note.setPlaceholderText("What it's for (goes in the commit)")
            self.note.setMaxLength(1000)
            self.form.addRow("File", self.name)
            self.form.addRow("Add to", self.end_of)
            self.form.addRow("", self.more)
            self.form.addRow("Note", self.note)
            self.form.addRow("From", _label(" · ".join(filter(None, [piece["title"], piece["lines"] and f"lines {piece['lines']}"])) or "Not known"))
            self.form.addRow("License", _label(piece["license"] or "Not known. Code with no license is still its author's: check before you share or use it."))
            self.v.addWidget(_label(f"Goes in {said_path(one['repo'])} as a commit of its own, with where it's from in {code_repo.ORIGINS}. "
                                    "Nothing's sent to GitHub.", "Hint"))
            self.finish("Add")
            self.resize(520, 0)
            self._which(False)
            self.name.setFocus()

        def _which(self, more):
            self.say("")
            self.form.setRowVisible(self.end_of, more)
            self.form.setRowVisible(self.name, not more)

        def save(self):
            more = self.more.isChecked()
            name = self.end_of.currentText() if more else self.name.text()
            self.save_btn.setEnabled(False)
            self.save_btn.setText("Adding…")

            def done(got):
                if not sip.isdeleted(self):
                    self.close()
                window = feature.window
                if got["wrong"]:
                    window.toast(f"{got['file']} is in the folder, but Git wouldn't commit it: {got['wrong'].splitlines()[-1][:140]}")
                else:
                    window.toast(f"Added {got['file']}", lambda: feature.open_in(one["id"], "files", got["file"]), "Show")

            def failed(why):
                if not sip.isdeleted(self):
                    self.save_btn.setEnabled(True)
                    self.save_btn.setText("Add")
                    self.say(why)
            self.project.put(piece, name, " ".join(self.note.text().split()), more, done, failed)
    return PutForm()
