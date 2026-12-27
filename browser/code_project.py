# A code project (a Constellation of the "code" kind) at work: what's being looked for, what's found, and what's in its repo.
# Its page is made again whenever something changes, so what's typed and found is held here, one for each project. Everything
# that waits (git, GitHub, looking through folders) is done on a thread, and comes back here on the app's own.

import re
import threading
import time

from PyQt6 import sip
from PyQt6.QtCore import QObject, QUrl, pyqtSignal

from . import code_find, code_repo
from .errand import Errand
from .refused import Refused

PLACES = {"github": "GitHub", "here": "This Computer", "web": "The Web"}
KEPT_S = 600  # (what a search found is shown again without asking, for ten minutes)
SHARED = {"stackoverflow.com", "superuser.com", "serverfault.com", "askubuntu.com", "stackexchange.com"}  # (CC BY-SA, all of it)
_GIT = threading.Lock()  # (one at a time in a repo)


def around(text, words) -> tuple[int, int] | None:
    """The lines of a file that some words selected on its page are."""
    wanted = [w.strip() for w in words.strip().split("\n")]
    have = [w.strip() for w in text.split("\n")]
    if not any(wanted):
        return None
    fits = lambda i: wanted[0] in have[i] and wanted[-1] in have[i + len(wanted) - 1] and \
        have[i + 1:i + len(wanted) - 1] == wanted[1:-1]  # noqa: E731
    found = [i for i in range(len(have) - len(wanted) + 1) if fits(i)]
    return (found[0] + 1, found[0] + len(wanted)) if len(found) == 1 else None


def only(found, first, last) -> dict:
    """Those lines of a file from GitHub, with an address that goes to them."""
    lines = found["text"].split("\n")
    last = min(last, len(lines))
    if not 0 < first <= last:
        return found
    at = f"#L{first}" + (f"-L{last}" if last > first else "")
    return {**found, "text": "\n".join(lines[first - 1:last]) + "\n", "lines": f"{first}-{last}" if last > first else str(first),
            "url": found["url"] + at if found.get("url") else ""}


class Project(QObject):
    changed = pyqtSignal()

    def __init__(self, feature, its_id):
        super().__init__(feature.window)
        self.feature, self.store, self.id = feature, feature.store, its_id
        self.query, self.language, self.place = "", "", "github"
        self.results, self.said, self.busy, self.focused = None, "", False, False
        self._before = {}  # {(where, what): (when, results, what was said)}
        self.files = self.commits = self.dirty = None  # (None: not read yet)
        self.trouble, self.remote = "", ""
        self.file = self.commit = None  # (name, text) and (its entry, what it changed): the ones being shown
        self.showing = 20
        self.other = None  # (the repo you have by its name, when its own is empty; False: there's none)
        self.folder, self.wanted = "", ""  # (in its files: the folder you're in, and the name you're after)
        self._look = 0
        self.errand = Errand(self)

    @property
    def one(self):
        return self.store.get(self.id)

    def run(self, work, done, failed=None):
        """`work()` on a thread, then done(what it gave), or failed(why not, in words)."""
        there = lambda then: lambda result: self.one is not None and then(result)  # noqa: E731 (deleted meanwhile: nobody's waiting)
        self.errand.run(work, there(done), there(failed or self._say))

    def _say(self, wrong):
        self.feature.window.toast(wrong)

    # --- Finding it ----------------------------------------------------------------------------------------

    def search(self):
        query, one = " ".join(self.query.split()), self.one
        if not query or self.busy or one is None:
            return
        if self.place == "web":
            from .command_bar import search_url
            words = " ".join(filter(None, [self.language, query]))
            self.feature.window.open_url(search_url(words, self.store_settings().get("search_engine", "google")))
            return
        folders = tuple(one["folders"])
        if self.place == "here" and not folders:
            self.said = "Add a folder to look in first"
            self.changed.emit()
            return
        key = (self.place, query, self.language, folders if self.place == "here" else ())
        when, results, said = self._before.get(key, (0, None, ""))
        if self.place == "github" and time.monotonic() - when < KEPT_S and results is not None:
            self.results, self.said = results, said
            self.changed.emit()
            return
        self.busy, self.said, self.results = True, "Looking…", None
        place, language, repo = self.place, self.language, one["repo"]

        def work():
            if place == "github":
                found, whole = code_find.github(query, language), True
                found = [h for h in found if not self.feature.refusal(h["url"])]
            else:
                found, whole = code_find.here(query, folders, language, code_repo.Path(repo).resolve() if repo else None)
            said = f"{len(found)} file{'' if len(found) == 1 else 's'}" + (", the best matches" if len(found) >= code_find.MOST else "") \
                if found else "Nothing found. Try fewer words, or how it would be written in the code"
            return found, said + ("" if whole or len(found) >= code_find.MOST else ". Stopped after a while: there's more in there than it could look through")

        def done(got):
            self.busy, (self.results, self.said) = False, got
            self._before[key] = time.monotonic(), *got
            self.changed.emit()

        def failed(why):
            self.busy, self.said = False, why
            self.changed.emit()
        self.changed.emit()
        self.errand.run(work, done, failed)  # (even if it's deleted meanwhile: brought back, it was looking for ever)

    def store_settings(self):
        return self.feature.window.store.settings

    def clear(self):
        if not self.busy:
            self.results, self.said = None, ""

    def keep(self, hit, then=None, failed=None):
        """What a search found, whole."""
        path = hit.get("path")
        self.run(lambda: code_find.from_here(path) if path else code_find.from_github(hit["url"]), lambda found: self._kept(
            {**found, "private": hit.get("private") is True or found.get("private") is True}, then), failed)

    def _kept(self, found, then=None):
        one = self.one
        if one is None or not found["text"].strip():
            self._say("There's nothing in it")
            return
        piece, fresh = self.store.add_piece(one, found)
        if then is not None:
            then(piece, fresh)

    # --- From the page you're on ---------------------------------------------------------------------------

    def keep_page(self, url, then):
        """The file whose page on GitHub this is: the lines its address points at, or all of it."""
        at = re.fullmatch(r"L(\d+)(?:C\d+)?(?:-L(\d+)(?:C\d+)?)?", QUrl(url).fragment())

        def work():
            found = code_find.from_github(url)
            return only(found, int(at[1]), int(at[2] or at[1])) if at else found
        self.run(work, lambda found: self._kept(found, then))

    def keep_words(self, words, url, title, then):
        """Code selected on a page. On a file's page on GitHub: those lines of the file, at the commit it's at."""
        words = words.replace("\r\n", "\n").replace("\u2029", "\n").replace("\u2028", "\n").replace("\xa0", " ").strip("\n")
        if len(words.encode()) > code_repo.LARGEST:
            self._say("That's too much to keep. Select less of it")
            return
        host = QUrl(url).host().removeprefix("www.")
        shared = host in SHARED or any(host.endswith("." + s) for s in SHARED)
        plain = {"text": words + "\n", "title": title or host, "file": "", "url": url, "license": "CC BY-SA" if shared else ""}
        if host not in ("github.com", "raw.githubusercontent.com"):
            self._kept(plain, then)
            return
        plain["private"] = True  # (till GitHub's said it isn't)
        if code_find.blob(url) is None:
            self.run(lambda: {**plain, "private": code_find.hidden(url)}, lambda found: self._kept(found, then), lambda _why: self._kept(plain, then))
            return

        def work():
            found = code_find.from_github(url)
            lines = around(found["text"], words)
            return only(found, *lines) if lines else {**plain, "file": found["file"], "title": found["title"], "license": found["license"],
                                                      "url": found["url"], "private": found["private"], "part": True}
        self.run(work, lambda found: self._kept(found, then), lambda _why: self._kept(plain, then))

    # --- Its repo ------------------------------------------------------------------------------------------

    def look(self):
        """Read the repo again: you may have changed things in it yourself."""
        one = self.one
        if one is None:
            return
        self._look += 1
        turn, repo = self._look, one["repo"]
        shown = self.file[0] if self.file else None

        def work():
            if not repo:
                return [], [], [], "Choose a folder for its code first", "", None
            if not code_repo.is_repo(repo):
                return [], [], [], f"There's no repo at {said_path(repo)} any more", "", None
            if code_repo.find_git() is None:
                return [], [], [], "Git isn't installed on this computer", "", None
            from .live_folders import web_url
            remote = web_url(code_repo.git(repo, "remote", "get-url", "origin")[1]) or ""
            try:
                file = (shown, code_repo.read(repo, shown)) if shown else None
            except Refused:
                file = None
            return code_repo.files(repo), code_repo.history(repo), code_repo.changed(repo), "", remote, file

        def done(got):
            if turn != self._look:
                return
            before = self.files, self.commits, self.dirty, self.trouble, self.remote, self.file
            if shown != (self.file[0] if self.file else None):
                got = (*got[:5], self.file)  # (another was opened meanwhile)
            self.files, self.commits, self.dirty, self.trouble, self.remote, self.file = got
            if tuple(got) != before:
                self.changed.emit()
        self.run(work, done)

    def open_file(self, name):
        repo = self.one["repo"]

        def done(text):
            self.file = name, text
            self.changed.emit()
        self.run(lambda: code_repo.read(repo, name), done)

    def open_commit(self, entry):
        repo = self.one["repo"]

        def done(text):
            self.commit = entry, text
            self.changed.emit()
        self.run(lambda: code_repo.difference(repo, entry["commit"]), done)

    def commit_files(self, names, message, done, failed):
        """What you've changed yourself, of the files you chose."""
        repo = self.one["repo"]

        def work():
            with _GIT:
                return code_repo.commit(repo, names, message)

        def committed(sha):
            self.look()
            done(sha)
        self.run(work, committed, failed)

    def put(self, piece, name, note, more, done, failed):
        """A piece into the repo, committed."""
        one = self.one
        repo, text = one["repo"], self.store.code(one, piece)
        origin = {k: piece[k] for k in ("title", "url", "lines", "license")} | {"note": note, "day": time.strftime("%Y-%m-%d")}

        def work():
            if not text.strip():
                raise Refused("Its text isn't kept any more")
            with _GIT:
                return code_repo.add(repo, name, text, origin, more)

        def added(got):
            piece["note"], piece["placed"] = note, {"file": got["file"], "commit": got["commit"]}
            self.store.save(one)
            self.look()
            done(got)
        self.run(work, added, failed)


def said_path(path) -> str:
    """A folder as you'd say it: ~ for your own."""
    home = str(code_repo.Path.home())
    return "~" + str(path)[len(home):] if str(path) == home or str(path).startswith((home + "/", home + "\\")) else str(path)
