# Ask, on a Constellation's page: a conversation with Claude (or the assistant you chose) about that project and nothing else.
# What it's told and how its answers are checked is constellation_helper.py's; this asks, and shows them.
#
# Nothing's sent till you ask. Then: the assignment, the list of sources, your quotations, and the parts of the kept texts that
# go with the question; and, only while you've switched them on here, your draft and documents attached to it (what was answered
# from one that's been switched off since isn't sent again either). Never a source from what's now an Excluded Site. It only suggests: a quotation's kept, and a search
# made, when you click it.
#
# For a code project it's told instead of the code that's kept, the pages, and what's in the repo (never a file that looks like it
# holds keys), and code it writes can be kept with the rest.
#
# The page is made again whenever its Constellation changes, so what's being asked and typed is held here, in a Helper of the
# feature's (one for each Constellation), not in what's on screen. The conversation is in the Constellation's own file ("asked").

import html
import re
import time

from PyQt6 import sip
from PyQt6.QtCore import QObject, Qt, QTimer, QUrl, pyqtSignal
from PyQt6.QtGui import QTextDocument
from PyQt6.QtWidgets import QCheckBox, QFrame, QHBoxLayout, QLabel, QPlainTextEdit, QVBoxLayout, QWidget

from . import citations, constellation_helper as helper, documents, draft_text, prompt_fit
from .page_index import matches_site, skipped_sites
from .refused import Refused
from .theme import rgba


class Switch(QCheckBox):
    def sizeHint(self):
        size = super().sizeHint()
        size.setWidth(size.width() + 16)  # (it says it's narrower than it's drawn, and its name's end was cut off)
        return size


STARTERS = [("What do my sources say?", "What do my sources say between them, and where do they agree and disagree?"),
            ("What's missing?", "What's missing from my sources for this assignment? Say what to look for next."),
            ("Find quotations", "Find me the quotations most worth using for this assignment, from different sources."),
            ("Suggest an outline", "Suggest an outline for this, with which sources back each point.")]
FIRST = [("Where should I start?", "I have no sources yet. What should I look for first, and where?"),
         ("Break the assignment down", "Break this assignment down into the questions I need to answer.")]
CODE_STARTERS = [("What do I have?", "What does each thing I've gathered do, and how do they fit together?"),
                 ("Which should I use?", "Where I've gathered more than one way to do the same thing, compare them. Which should I use, and why?"),
                 ("What could go wrong?", "What could go wrong with this code? Look for bugs, unsafe input, and what it needs that I may not have."),
                 ("Fit it to my repo", "How would I use what I've gathered in what's already in my repo?")]
CODE_FIRST = [("Where should I start?", "I have no code yet. What will this need, and what should I search for first?")]
MOLECULE_STARTERS = [("What are these for?", "What does each of my molecules do in the body, and how are they related to one another?"),
                     ("Explain the bonds", "Explain what the bonds and links in my molecules mean for how each one behaves.")]
REACTION_STARTERS = [("Explain my reactions", "What happens in each of my reactions, step by step, and why does it happen in the cell?")]
CHECK = ("Check my {}", "{} what's asked? Go through the assignment and any instructions or rubric of mine you have, point by point: what's there, "
                        "what's missing, and which claims have no source.")
DRAFT = "draft"  # (your draft, among the ids of documents)
SWITCHES = 8  # (documents shown at first)
MOST_FILES, LONGEST_FILE, MOST_TEXT = 200, 200_000, 3_000_000  # (of the repo's, that it may know of)
SHOWN = 5  # (answers at first: a long one takes a moment to lay out, each time the page is made)
MARK = "\ue000{}\ue001"  # (where a link of ours goes, while the rest is made from Markdown)


class Helper(QObject):
    """One Constellation's conversation: what's being asked, what's typed, and the answer as it comes."""
    moved = pyqtSignal()  # (more of the answer came, or it's doing something else)

    def __init__(self, feature, its_id):
        super().__init__(feature.window)
        self.feature, self.store, self.id = feature, feature.store, its_id
        self.draft = self.wrong = ""
        self.focused = False  # (you were typing when the page was made again)
        self.showing = SHOWN
        self.all_documents = False  # (shown, however many)
        self.request = None
        self.files = None  # {a file in the repo: its text}, as it was when last asked
        self.now = None  # {"question", "answer" so far, "doing", "extra", "looks", "tags"}: the one being asked
        self.texts, self.found = {}, {}

    @property
    def one(self):
        return self.store.get(self.id)

    def ai(self):
        return self.feature.window.assistant()

    def name(self) -> str:
        claude, ai = self.feature.window.feature("claude"), self.ai()
        return claude.assistant_name(ai) if ai is not None else "Claude"

    def sources(self) -> list[dict]:
        """Those it may know of: a site you've excluded since isn't sent."""
        skip = skipped_sites(self.feature.window.store.settings)
        hosts = lambda s: [QUrl(s[k] if "://" in s[k] else f"https://{s[k]}").host() for k in ("url", "page") if s.get(k)]  # noqa: E731
        return [s for s in self.one["sources"] if not any(matches_site(h, site) for h in hosts(s) for site in skip)]

    @property
    def code(self) -> bool:
        return self.one is not None and self.one["kind"] == "code"

    def items(self) -> list[dict]:
        """A code project's: what's kept, the pages, and what's in the repo."""
        from . import code_find, code_repo
        one, url_fine = self.one, lambda url: not url or not any(matches_site(QUrl(url).host(), site) for site in skip)
        skip = skipped_sites(self.feature.window.store.settings)
        out = [{"id": p["id"], "called": p["file"] or p["title"] or "Code", "url": p["url"], "about": " · ".join(filter(None, [
            f"from {p['title'] or 'somewhere not known'}", p["lines"] and f"lines {p['lines']}", f"license: {p['license'] or 'not known'}",
            p["note"] and f"their note: {p['note']}", p["placed"] and f"put in their repo as {p['placed']['file']}"]))}
            for p in one["pieces"] if url_fine(p["url"])]
        out += [{"id": s["id"], "called": s["title"] or s["url"], "url": s["url"], "about": " · ".join(filter(None, ["a web page", s["note"] and f"their note: {' '.join(s['note'][:1000].split())}"]))}
                for s in self.sources()]
        project = self.feature.project(self.id)
        copies = {p["placed"]["file"] for p in one["pieces"] if p["placed"]}
        files = [f for f in (project.files or [] if self.files is None else self.files) if self._may_send(f)]
        files.sort(key=lambda f: f in copies)  # (what they've put there from here is above already, if there's a lot)
        return out + [{"id": f"file:{f}", "called": f, "url": "", "about": "in their repo"} for f in files[:MOST_FILES]]

    @staticmethod
    def _may_send(name) -> bool:
        from . import code_find, code_repo
        return bool(code_find.language(name)) and not code_repo.guarded(name) and name != code_repo.ORIGINS

    def names(self) -> dict:
        """What each thing's called, in the answers. (A file named in one is a file, whether or not the repo's been read yet.)"""
        if not self.code:
            return {}
        said = {i for turn in self.one["asked"] for i in turn["tags"].values() if i.startswith("file:")}
        return {i: i.removeprefix("file:") for i in said} | {i["id"]: i["called"] for i in self.items()}

    def _read_repo(self, then):
        """The text of what's in the repo now, on a thread."""
        from . import code_repo
        now, repo = self.now, self.one["repo"]

        def work():
            out = {}
            for name in [f for f in code_repo.files(repo) if self._may_send(f)][:MOST_FILES] if repo and code_repo.is_repo(repo) else []:
                try:
                    text = code_repo.read(repo, name)
                except code_repo.Refused:
                    continue
                out[name] = text if len(text) <= LONGEST_FILE else ""
            return out

        def done(files):
            if self.now is now:  # (not stopped meanwhile)
                self.files = files
                then()
        self.feature.project(self.id).run(work, done, lambda _why: done({}))

    # --- What of yours it may read ---

    def draft_data(self) -> dict | None:
        """Your draft as it is now, if there's anything in it."""
        open_ = self.feature.drafts.get(self.id)
        if self.one is None or self.one["kind"] in ("code", "study"):
            return None
        data = open_.data() if open_ is not None else self.store.draft(self.one)
        return data if draft_text.words(data) else None

    def readable(self) -> list[tuple]:
        """The documents whose words can be read: [(entry, its file)]."""
        some = [(entry, self.store.document(self.one, entry)) for entry in self.one["documents"]]
        return [(entry, path) for entry, path in some if path is not None and documents.ending(path.name) in documents.READS]

    def let_read(self, entry, on):
        """A document switched on or off. On at once (you may ask straight away), and looked through: one with no words to read says so now,
        and goes off again."""
        one = self.one
        path = self.store.document(one, entry)
        self.store.let_read(one, entry, on)

        def not_so(why):
            self.feature.window.toast(f"“{entry['name'][:60]}” can't be read: {why[:1].lower()}{why[1:]}")
            if self.one is one and entry["asks"] and any(e is entry for e in one["documents"]):
                self.store.let_read(one, entry, False)
        if on and path is not None:
            self.feature.errand.run(lambda: documents.words(path), lambda _said: None, not_so)

    def check(self, what):
        """Your draft (or slides) against what's asked of it. Pressing it is saying the draft may be read, which its switch then shows."""
        if self.now is None and self.ai() is not None:
            if self.draft_data() is not None and not self.one["draft_asks"]:
                self.store.let_read(self.one, None, True)
            self.ask(CHECK[1].format("Do my slides meet" if what == "slides" else "Does my draft meet"))

    def _read_theirs(self, then):
        """What you've switched on: the draft, and the documents' words, on a thread (only if there are any)."""
        now, one = self.now, self.one
        if one["draft_asks"] and (data := self.draft_data()) is not None:
            now["theirs"] = [(f"The draft they're writing ({draft_text.words(data):,} words)", draft_text.as_plain(data, self.sources(), one["style"], one["name"]))]  # (nor one from an Excluded Site, in its list)
            now["gave"] = [DRAFT]
        some = [(entry["id"], path) for entry, path in self.readable() if entry["asks"]]
        if not some:
            then()
            return

        def work():
            out = []
            for _id, path in some:
                try:
                    out.append((path.name, documents.words(path)))
                except Refused as why:
                    raise Refused(f"“{path.name}” couldn't be read. {why}. Switch it off to ask without it") from None
            return out

        def done(said):
            if self.now is now:  # (not stopped meanwhile)
                now["theirs"] += said
                now["gave"] += [its_id for its_id, _path in some]
                then()
        now["doing"] = "Reading your documents…"
        self.moved.emit()
        self.feature.errand.run(work, done, lambda why: self._failed(why) if self.now is now else None)

    def _read(self):
        """The words of everything it may be given."""
        if not self.code:
            return {s["id"]: helper.words_of(article) for s in self.sources() if (article := self.store.article(self.one, s))}
        out, left = {}, MOST_TEXT
        pieces, pages = {p["id"]: p for p in self.one["pieces"]}, {s["id"]: s for s in self.one["sources"]}
        for item in self.items():
            its_id, text = item["id"], ""
            if its_id in pieces:
                text = self.store.code(self.one, pieces[its_id])
            elif its_id in pages:
                article = self.store.article(self.one, pages[its_id])
                text = helper.words_of(article) if article else ""
            else:
                text = self.files.get(its_id.removeprefix("file:"), "")
            if text.strip() and len(text) <= left:
                out[its_id] = text
                left -= len(text)
        return out

    def ask(self, question):
        question = question.strip()
        if not question or self.now is not None or self.one is None or self.ai() is None:
            return
        self.wrong = ""
        self.now = {"question": question[:helper.LONGEST_QUESTION], "answer": "", "doing": "Reading your code…" if self.code else "Reading your sources…", "extra": [], "looks": 0,
                    "tags": {}, "theirs": [], "gave": []}
        self.found = {}

        def read():
            self.texts = self._read()
            self._send()

        def rest():
            if self.code:
                self.now["doing"] = "Reading your code…"
                self.moved.emit()
                self._read_repo(read)
            else:
                read()
        self._read_theirs(rest)

    def _send(self):
        now, ai = self.now, self.ai()
        if ai is None:
            self._failed("The assistant was turned off")
            return
        allowed = self.items() if self.code else self.sources()
        ids, there = {s["id"] for s in allowed}, {s["id"] for s in self.one["sources"] + self.one["pieces"]}
        # (what was said when a site excluded since was still sent may have come from it)
        # (and the same for a document that's been switched off or removed)
        before = [t for t in self.one["asked"] if not (set(t["tags"].values()) & there) - ids and set(t["gave"]) <= set(now["gave"])]
        claude = self.feature.window.feature("claude")
        text, now["tags"] = (helper.code_prompt if self.code else helper.prompt)(self.one, allowed, {s["id"]: self.texts[s["id"]] for s in allowed if s["id"] in self.texts},
                                          now["question"], before, now["extra"], final=now["looks"] >= helper.LOOKS,
                                          room=helper.ROOM if claude is None or ai is claude.claude else helper.SMALL_ROOM, theirs=now["theirs"])
        now["more"] = helper.MORE in text  # (there's more it could be given)
        request = self.request = ai.ask(text)
        request.partial.connect(lambda said: self.request is request and self._partial(said))
        request.finished.connect(lambda said: self.request is request and self._finished(said))
        request.failed.connect(lambda why: self.request is request and self._failed(why))
        self.moved.emit()

    def _partial(self, said):
        if not helper.asking(said):
            self.now["answer"] = said
            self.moved.emit()

    def _finished(self, said):
        now, one = self.now, self.one
        if one is None:
            self.stop()
            return
        asked = helper.wants(said, now["tags"])
        wanted = [w for w in asked if w not in now["extra"]]
        if asked and not wanted and now["more"]:  # (only for what it's been given: it's to answer with that)
            now["looks"] = helper.LOOKS
            self._send()
            return
        if wanted and now["more"]:
            now["looks"] += 1
            now["extra"] += wanted
            called = self.names() or {s["id"]: s["title"] for s in one["sources"]}
            named = [f"“{called.get(what) or 'a source'}”" if kind == "read" else f"for “{what}”"
                    for kind, what in wanted]
            now["answer"] = ""  # ("Let me look closer")
            now["doing"] = f"Looking {'in ' if wanted[0][0] == 'read' else ''}{named[0]}{' and more' if len(named) > 1 else ''}…"
            self._send()
            return
        said = helper.without(said)
        if not said or asked and len(said.split()) <= helper.CHATTER:
            self._failed("There wasn't an answer. Try asking it another way")
            return
        turn = {"question": now["question"], "answer": said, "tags": now["tags"], "at": time.time(), "gave": now["gave"],
                "quotes": {} if self.code else helper.checked(said, now["tags"], self._text, now["question"],
                                                                           [(name, helper.Text(text)) for name, text in now["theirs"]])}
        self._over()
        self.store.asked(one, turn)

    def _text(self, source_id):
        """A source's words to look for a quotation in: those you've taken from it count too (a book's, typed in)."""
        if source_id not in self.found:
            words = [self.texts.get(source_id, ""), *(q["text"] for q in self.one["quotes"] if q["source"] == source_id)]
            self.found[source_id] = helper.Text("\n\n".join(words)) if any(words) else None
        return self.found[source_id]

    def _failed(self, why):
        self.draft = self.draft or self.now["question"]  # (to try again)
        self.wrong = why
        self._over()
        self.moved.emit()

    def _over(self):
        self.now = self.request = None
        self.texts, self.found = {}, {}

    def stop(self):
        request, asked = self.request, self.now
        if asked is None:
            return
        self.draft = self.draft or asked["question"]
        self._over()
        if request is not None:
            request.cancel()
        self.moved.emit()


_FENCE = re.compile(r"(?ms)^[ \t]*```[ \t]*([\w+#.-]*)[^\n]*\n(.*?)(?:^[ \t]*```[ \t]*$|\Z)")
_INLINE = re.compile(r"(?<!`)`([^`\n]+)`(?!`)")


def fenced(code, language, theme) -> str:
    """Code in an answer, in color."""
    from .code_colors import DARK, LIGHT, spans
    from .code_find import KINDS
    from .theme import MONO_CSS
    known = {**{k.lower(): v for k, v in KINDS.items()}, **{v.lower(): v for v in KINDS.values()}, "bash": "Shell"}.get(language.lower(), "")
    colors, out, inside = DARK if theme.panel_text.lightness() > 128 else LIGHT, [], -1
    for line in code.rstrip("\n").split("\n"):
        found, inside = spans(line, known, inside)
        said, at = "", 0
        for start, long, kind in found:
            said += html.escape(line[at:start]) + f'<span style="color: {colors[kind]};">{html.escape(line[start:start + long])}</span>'
            at = start + long
        out.append(said + html.escape(line[at:]))
    back = rgba(theme.panel_text, 0.06)
    return (f'<table width="100%" cellpadding="10" style="background-color: {back};"><tr><td><pre style="font-family: {MONO_CSS.replace(chr(34), chr(39))}; '
            f'font-size: 12px; white-space: pre-wrap; margin: 0;">' + "\n".join(out) + "</pre></td></tr></table>")


def shown(answer, tags, quotes, one, theme, names=None) -> tuple[str, list]:
    """(an answer as HTML, the quotations in it that can be kept: [source id, words]). Its own links and pictures aren't
    shown as any: the only links are ours. `names` {id: what it's called}: a code project's, whose blocks of code can be kept
    ([None, the code, its language])."""
    answer = re.sub("[\ue000\ue001]", "", answer)
    links, keep, markdown, blocks = [], [], "", set()

    def mark(markup):
        links.append(markup)
        return MARK.format(len(links) - 1)
    if names is not None:  # (first: brackets, quotation marks and @3 in code are only code)
        def block(found):
            keep.append((None, found[2], found[1]))
            blocks.add(len(links))
            made = mark(fenced(found[2], found[1], theme) + f'<p style="margin-top: 2px;"><a href="code:{len(keep) - 1}" '
                        f'style="color: {theme.accent_text.name()};">Keep This Code</a></p>')
            return f"\n\n{made}\n\n"
        answer = _INLINE.sub(lambda m: mark(f"<code>{html.escape(m[1])}</code>"), _FENCE.sub(block, answer))
    answer = re.sub(r"!?\[([^\]\n]*)\]\([^)\n]*\)", r"\1", answer)
    sources = {s["id"]: s for s in one["sources"]}
    ink, dim = theme.accent_text.name(), rgba(theme.panel_text, 0.55)

    def cite(source):
        runs = citations.mention(source, one["style"], one["sources"])
        return f'<a href="source:{source["id"]}" style="color: {ink}; text-decoration: none;">{citations.as_html(runs)}</a>'
    if names is not None:
        link = lambda i: f'<a href="source:{html.escape(i)}" style="color: {ink}; text-decoration: none;">{html.escape(names[i])}</a>'  # noqa: E731
        for kind, *what in helper.pieces(answer, tags, {}):
            markdown += what[0] if kind == "text" else mark(link(what[0]) if what[0] in names else "something since removed") if kind == "name" else \
                mark("(" + (", ".join(link(i) for i in what[0] if i in names) or "since removed") + ")")
        return _made(markdown, links, blocks), keep
    said, held = helper.pieces(answer, tags, quotes), None  # (held: what goes after a quotation, once its citation's been)
    for at, (kind, *what) in enumerate(said):
        if held is not None and (kind != "cite" and (kind != "text" or what[0].strip())):
            markdown, held = markdown + held + ("" if kind == "text" else " "), None
        if kind == "text":
            markdown += what[0]
        elif kind == "name":
            source = sources.get(what[0])
            named = citations.as_html(citations.named(source, one["style"], one["sources"])) if source else "a source since removed"
            markdown += mark(f'<a href="source:{what[0]}" style="color: {ink}; text-decoration: none;">{named}</a>' if source else named)
        elif kind == "cite":
            if held is not None and keep[-1][0] not in what[0]:
                what = [[keep[-1][0]]]  # (it named the wrong one: where the words really are)
            markdown += mark(" ".join(cite(sources[i]) for i in what[0] if i in sources) or
                             f'<span style="color: {dim};">(a source since removed)</span>')
            if held is not None:
                rest = said[at + 1][1].lstrip(" ")  # (there's always text after one)
                if rest[:1] and rest[0] in ".,;:!?)":
                    ended, said[at + 1] = rest[0], ("text", rest[1:])
                markdown, held = markdown + ended + held, None
        else:
            words, its_id, exact = what
            if not its_id:
                markdown += mark(f'“{html.escape(words)}” <span style="color: {dim};">(not found word for word in the source)</span> ')
            elif its_id in sources:
                keep.append((its_id, exact))
                have = any(q["source"] == its_id and q["text"].split() == exact.split() for q in one["quotes"])
                after = f'<span style="color: {dim};">Kept</span>' if have else \
                    f'<a href="keep:{len(keep) - 1}" style="color: {ink};">Keep</a>'
                markdown += mark(f"“{html.escape(exact)}”")
                held, ended = " " + mark(after), "." if words.rstrip()[-1:] == "." else ""
            else:
                where = its_id.removeprefix(helper.IN) if its_id.startswith(helper.IN) else ""  # (not the source its tag says)
                where = f'<span style="color: {dim};">(in {html.escape(where[:80])})</span> ' if where else ""
                markdown += mark(f"“{html.escape(exact)}” {where}")
    markdown += held or ""
    return _made(markdown, links, blocks), keep


def _made(markdown, links, blocks) -> str:
    document = QTextDocument()
    document.setMarkdown(markdown, QTextDocument.MarkdownFeature.MarkdownDialectGitHub | QTextDocument.MarkdownFeature.MarkdownNoHTML)
    body = re.search(r"<body[^>]*>(.*)</body>", document.toHtml(), re.DOTALL)
    made = re.sub(r"</?a\b[^>]*>|<img\b[^>]*>", "", body[1] if body else "")
    made = re.sub(r"\bfont-(?:family|size):[^;\"]*;", "", made)  # (the page's own)
    if blocks:  # (a block of code stands by itself, not in a paragraph)
        made = re.sub("<p[^>]*>(?:<span[^>]*>)?\ue000(\\d+)\ue001(?:</span>)?</p>", lambda m: links[int(m[1])] if int(m[1]) in blocks else m[0], made)
    return re.sub("\ue000(\\d+)\ue001", lambda m: links[int(m[1])], made)


class Box(QPlainTextEdit):
    """Where you type: Return asks, ⇧Return is a new line. As tall as what's in it, up to a point."""
    asked = pyqtSignal()

    def __init__(self):
        super().__init__()
        self.setTabChangesFocus(True)
        self.textChanged.connect(self._fit)
        self._fit()

    def _fit(self):
        lines = min(9, max(2, self.document().size().toSize().height()))
        self.setFixedHeight(self.fontMetrics().lineSpacing() * lines + 18)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._fit()

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and not event.modifiers() & Qt.KeyboardModifier.ShiftModifier:
            self.asked.emit()
            return
        super().keyPressEvent(event)


class Turn(QFrame):
    """A question, and its answer: what it cites opens in the list, and its quotations can be kept."""

    def __init__(self, view, question, turn=None):
        super().__init__()
        from .constellation_page import _button, _label, _row
        self.view, self.turn, self.keep, self.searches = view, turn, [], []
        self.setObjectName("OptionsCard")
        v = QVBoxLayout(self)
        v.setContentsMargins(18, 14, 18, 12)
        v.setSpacing(8)
        asked = _label(question if len(question) < 600 else question[:600] + "…", "InfoTitle")
        prompt_fit.selectable(asked)
        v.addWidget(asked)
        self.doing = _label("", "Hint")
        self.doing.hide()
        v.addWidget(self.doing)
        self.answer = QLabel()
        self.answer.setTextFormat(Qt.TextFormat.RichText)
        self.answer.setWordWrap(True)
        self.answer.setTextInteractionFlags(Qt.TextInteractionFlag.TextBrowserInteraction)
        self.answer.setOpenExternalLinks(False)
        self.answer.linkActivated.connect(self._link)
        v.addWidget(self.answer)
        if turn is None:
            self.stop = _button("Stop", view.helper.stop)
            v.addLayout(_row(self.stop))
            return
        said, self.searches = helper.searches(turn["answer"])
        self.say(said, turn["tags"], turn["quotes"])
        self.search_buttons = [_button(f"Search “{words}”", lambda w=words: view.page.search(w)) for words in self.searches]
        if self.search_buttons:
            v.addLayout(_row(*self.search_buttons))
        v.addLayout(_row(_button("Remove", self.remove, "Link", "Remove this question and its answer")))

    def say(self, answer, tags, quotes):
        view = self.view
        said, self.keep = shown(answer, tags, quotes, view.one, view.page.browser.theme, view.names)
        self.answer.setText(said)
        self.answer.setVisible(bool(answer.strip()))

    def _link(self, link):
        kind, _, what = link.partition(":")
        page = self.view.page
        if kind == "source":
            page.show_source(what)
        elif kind == "code" and self.turn is not None and what.isdigit() and int(what) < len(self.keep):
            from .code_find import ending
            _none, text, language = self.keep[int(what)]
            piece, fresh = page.store.add_piece(self.view.one, {"text": text, "title": f"Written by {self.view.helper.name()}",
                                                                   "file": f"snippet.{ending(language)}", "license": "written for you"})
            page.browser.toast("Code kept with the rest" if fresh else "It's kept already", lambda: page.show_source(piece["id"]), "Show")
        elif kind == "keep" and what.isdigit() and int(what) < len(self.keep):
            its_id, words = self.keep[int(what)]
            source = page.store.source(self.view.one, its_id)
            if source is not None:
                quote = page.store.quote(self.view.one, source, words)
                page.browser.toast("Quotation kept with its source", lambda: page.store.remove_quote(self.view.one, quote))

    def remove(self):
        self.view.page.browser.toast("Question removed", self.view.page.store.remove_asked(self.view.one, self.turn))


class AskView(QWidget):
    """The box, then the conversation, the newest first."""

    def __init__(self, page, one, helper_):
        super().__init__()
        from .constellation_page import _button, _label, _row
        self.page, self.one, self.helper = page, one, helper_
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(12)
        code = helper_.code
        self.names = helper_.names() if code else None
        self.on = helper_.ai() is not None
        name = helper_.name()
        self.box = Box()
        self.box.setAccessibleName("Ask about this project")
        self.box.setPlaceholderText("Ask about your code, or say what you're trying to do" if code else
                                    "Ask about your molecules" if (one["molecules"] or one["reactions"]) and not one["sources"] else "Ask about your sources, or paste some of your draft to check it" if one["sources"] else
                                    "Ask where to start, or anything about your topic")
        self.box.setPlainText(helper_.draft)
        self.box.moveCursor(self.box.textCursor().MoveOperation.End)
        self.box.textChanged.connect(self._typed)
        self.box.asked.connect(self.ask)
        across = QHBoxLayout()
        across.setSpacing(8)
        across.addWidget(self.box, 1)
        self.ask_button = _button("Ask", self.ask, "Primary", f"Ask {name}")
        across.addWidget(self.ask_button, 0, Qt.AlignmentFlag.AlignBottom)
        v.addLayout(across)
        self.wrong = _label("", "Hint")
        v.addWidget(self.wrong)
        first = FIRST if one["assignment"]["notes"].strip() else FIRST[:1]  # (no assignment written down: none to break down)
        starters = (CODE_STARTERS if one["pieces"] else CODE_FIRST) if code else \
            [*(REACTION_STARTERS if one["reactions"] else []), *(MOLECULE_STARTERS if one["molecules"] else []),
             *(STARTERS if one["sources"] else first[1:] if one["molecules"] or one["reactions"] else first)]
        self.starters = [_button(label, lambda q=question: self.helper.ask(q)) for label, question in starters]
        draft = helper_.draft_data()
        what = "draft" if draft is not None or not one["slides"] else "slides"
        if one["kind"] in ("paper", "biochem", "talk") and (draft is not None or sum(entry["asks"] for entry, _path in helper_.readable()) >= (1 if one["slides"] else 2)):
            # (with none written here, it's in Word: the rubric and that, both switched on)
            self.starters.insert(0, _button(CHECK[0].format(what), lambda: helper_.check(what), says=f"Check my {what} against what's asked"))
        v.addLayout(_row(*self.starters))
        self.switches = []
        if self.on:
            self._add_switches(v, name, draft)
        with_these = ", with what's switched on above" if any(s.isChecked() for s in self.switches) else ""
        self.about = _label(f"{name} works from this Constellation only. Asking sends it the code and pages you've kept, private ones too, and what's in "
                            f"the repo, or the parts that go with your question{with_these}. Never files that look like they hold keys or passwords." if self.on and code
                            else f"{name} works from this Constellation only. Asking sends it your assignment, your list of sources, your "
                            f"quotations{', your molecules' if one['molecules'] else ''}{', your reactions' if one['reactions'] else ''} and parts of the text that was kept{with_these}." if self.on else
                            "Turn on Claude features (View → Claude Features) to ask about your sources.", "Hint")
        v.addWidget(self.about)
        self.live = None
        self.above = QVBoxLayout()
        v.addLayout(self.above)
        self.turns = []
        for turn in one["asked"][:-helper_.showing - 1:-1]:
            card = Turn(self, turn["question"], turn)
            self.turns.append(card)
            v.addWidget(card)
        self.earlier = None
        if (more := len(one["asked"]) - helper_.showing) > 0:
            self.earlier = _button(f"Show Earlier ({more})", self._show_earlier, says="Show earlier questions")
            v.addLayout(_row(self.earlier))
        self._soon = QTimer(self, singleShot=True, interval=60, timeout=self._moved)  # (not for every few letters)
        helper_.moved.connect(self._soon.start)
        self._moved()
        if helper_.focused:
            QTimer.singleShot(0, lambda: sip.isdeleted(self) or self.box.setFocus())

    def _add_switches(self, v, name, draft):
        """What of yours it may read: each off till you switch it on."""
        from .constellation_page import _button, _label, _row
        one, some = self.one, self.helper.readable()
        for label, on, let in [*([("Your draft", one["draft_asks"], lambda on: self.page.store.let_read(one, None, on))] if draft is not None else []),
                               *((path.name, entry["asks"], lambda on, e=entry: self.helper.let_read(e, on)) for i, (entry, path) in enumerate(some)
                                 if i < SWITCHES or entry["asks"] or self.helper.all_documents)]:
            switch = Switch(label if len(label) <= 48 else f"{label[:30]}…{label[-15:]}")
            switch.setText(switch.text().replace("&", "&&"))
            switch.setAccessibleName(f"{name} can read {label}")
            switch.setChecked(on)
            switch.clicked.connect(let)
            self.switches.append(switch)
        more = [_button(f"Show All {len(some)}", self._show_documents, "Link")] if len(some) > SWITCHES and not self.helper.all_documents else []
        if self.switches:
            v.addLayout(_row(_label(f"{name} can read:", "Hint", wrap=False), *self.switches, *more, spacing=12))
        else:
            v.addLayout(_row(_button("Attach a Spec or a Design…" if self.helper.code else "Attach Notes or a Study Guide…" if one["kind"] == "study" else "Attach a Rubric or Assignment Sheet…",
                                     lambda: self.page.feature.choose_documents(one)),
                             _label(f"{name} can read it with your question, if you switch it on", "Hint", wrap=False), spacing=12))
        ids = {entry["id"] for entry, _path in some}
        # (nobody expects it to read a picture or a recording, and a presentation has one for every slide)
        seen = ("Picture", "Recording", "Video")
        if cant := [d for d in one["documents"] if d["id"] not in ids and (d.get("url") or documents.what(d["name"]) not in seen)]:
            named = ", ".join(f"“{d['name'][:40]}”" for d in cant[:3]) + (f" and {len(cant) - 3} more" if len(cant) > 3 else "")
            v.addWidget(_label(f"{name} can't read {named}." + (" For one that's in Google, download it from there as Word or PDF and attach that." if any(d.get("url") for d in cant) else ""), "Hint"))

    def _show_documents(self):
        self.helper.all_documents = True
        self.page.refresh()

    def _show_earlier(self):
        self.helper.showing += 2 * SHOWN
        self.page.refresh()

    def _typed(self):
        self.helper.draft = self.box.toPlainText()
        self._ready()

    def _ready(self):
        free = self.on and self.helper.now is None
        self.ask_button.setEnabled(free and bool(self.box.toPlainText().strip()))
        for button in self.starters:
            button.setEnabled(free)
        self.box.setEnabled(self.on)

    def ask(self):
        question = self.box.toPlainText().strip()
        if question and self.on and self.helper.now is None:
            self.box.clear()
            self.helper.ask(question)

    def _moved(self):
        """What's being asked, as far as it's come."""
        now = self.helper.now
        if now is None:
            if self.live is not None:
                self.live.hide()
                self.live.deleteLater()
                self.live = None
            if self.helper.draft != self.box.toPlainText():
                self.box.setPlainText(self.helper.draft)  # (it failed, or was stopped: to try again)
        else:
            if self.live is None:
                self.live = Turn(self, now["question"])
                self.above.addWidget(self.live)
            said = now["answer"]
            self.live.doing.setText(now["doing"])
            self.live.doing.setVisible(not said)
            self.live.say(helper.searches(said)[0], now["tags"], {})
        self.wrong.setText(self.helper.wrong)
        self.wrong.setVisible(bool(self.helper.wrong))
        self._ready()
