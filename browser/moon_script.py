# A Moon a script writes: how far a render is, which test is running. From Shortcuts (Run AppleScript), Script Editor or a
# shell, by a name the script gives it (scripting.py has the commands):
#
#   tell application "Eclipse" to update moon "Render" to "Frame 120 of 300" & linefeed & "40%"
#
# Its first line is large, the rest are small; a percentage anywhere in it is a bar too. It's made the first time, and
# each time after says something else. A script can only write in, list and remove its own: never your notes, or a Moon of
# a page. One you remove stays gone while the script goes on: till it's been quiet a while, or says it's done with it.
# (There's no link that does this: any page could open one.)

import re
import time

from .moon_native import Native, _words
from .moon_numbers import day

LONGEST_NAME, LONGEST = 60, 400
MOST_LINES = 5
QUIET_S = 10 * 60
REMOVED, REMEMBERED_S = "moon_scripts_removed", 24 * 3600  # (the setting: {a name you removed: when its script last wrote in it})
PERCENT = re.compile(r"(?<![\w.,-])(\d{1,3}(?:[.,]\d+)?)\s?%")


def clean_text(text) -> str:
    text = "".join(c for c in str(text)[:4 * LONGEST].replace("\r\n", "\n").replace("\r", "\n") if c == "\n" or c.isprintable())
    return "\n".join([" ".join(line.split()) for line in text.split("\n") if line.strip()][:MOST_LINES])[:LONGEST]


def done(text) -> float | None:
    """How far along it says it is, from 0 to 1."""
    said = PERCENT.search(text)
    share = float(said[1].replace(",", ".")) / 100 if said else None
    return share if share is not None and share <= 1 else None


class Script(Native):
    """what: {"name": the script's for it, "text", "at": when it said that}"""

    TELLS = RULES = True

    def __init__(self, browser, what, parent):
        super().__init__(browser, what, parent)
        self.words = what["text"]

    @staticmethod
    def clean(what):
        name = _words(what.get("name"), LONGEST_NAME) if isinstance(what, dict) else ""
        if not name:
            return None
        text, at = what.get("text"), what.get("at")
        number = isinstance(at, (int, float)) and not isinstance(at, bool) and 0 <= at < 1e11
        return {"name": name, "text": clean_text(text) if isinstance(text, str) else "", "at": at if number else 0}

    @staticmethod
    def title(what):
        return what["name"]

    def face(self):
        first, *rest = self.what["text"].split("\n")
        share = done(self.what["text"])
        return {"icon": "ph.terminal-window", "title": self.what["name"], "big": first or "Nothing yet",
                "small": day(self.what["at"]) if self.what["at"] else "",
                "rows": [("plain", line, "") for line in rest], **({"done": share} if share is not None else {})}

    def start(self):
        self.show_face()

    def tell(self, on):
        if on:
            self.says.emit(self.words, "")  # (what it says to begin with)

    def write(self, text):
        self.what.update(text=text, at=time.time())
        self.words = text
        self.show_face()
        self.says.emit(text, "")


class Written:
    """What scripts ask for."""

    def __init__(self, moons):
        self.moons = moons
        saved = self.settings.get(REMOVED)
        recent = [n for n, at in saved.items() if isinstance(at, (int, float)) and 0 <= time.time() - at < REMEMBERED_S] \
            if isinstance(saved, dict) else []
        # {a name you removed: when its script last wrote in it}, by a clock that stops as the computer sleeps, its scripts
        # with it. (From before you quit too: its script may have gone on writing. As if it just had, to see if it does)
        self.unwanted = dict.fromkeys(recent, time.monotonic())
        if saved:
            self.settings[REMOVED] = {n: saved[n] for n in recent}

    settings = property(lambda self: self.moons.window.store.settings)

    def _keep_away(self, key):
        self.unwanted[key] = time.monotonic()
        self.settings[REMOVED] = {**self.settings.get(REMOVED, {}), key: time.time()}

    def _let_back(self, key):
        self.unwanted.pop(key, None)
        self.settings.get(REMOVED, {}).pop(key, None)

    def _named(self, name):
        wanted = name.casefold()
        return next((m for m in self.moons.kept if m["kind"] == "script" and m["what"]["name"].casefold() == wanted), None)

    def names(self) -> list[str]:
        return [m["what"]["name"] for m in self.moons.kept if m["kind"] == "script"]

    def update(self, name, text) -> str:
        """Why it couldn't be, or ""."""
        name, text = _words(name, LONGEST_NAME), clean_text(text)
        if not name:
            return "update moon takes a name for it."
        moon, now = self._named(name), time.monotonic()
        if moon is None:
            key = name.casefold()
            if now - self.unwanted.get(key, float("-inf")) < QUIET_S:
                self._keep_away(key)
                return ""
            self._let_back(key)
            return self.moons.make_script({"name": name, "text": text, "at": time.time()})
        kind = self.moons.kind_of(moon["id"])
        if kind is not None:
            kind.write(text)
        else:  # (hidden, with no card up to draw it)
            moon["what"].update(text=text, at=time.time())
            self.moons.alerts.words[moon["id"]] = text
            self.moons.alerts.heard(moon, text, "")
        return ""  # (not saved each time: it goes with the next thing that is)

    def remove(self, name):
        name = _words(name, LONGEST_NAME)
        self._let_back(name.casefold())
        moon = self._named(name)
        if moon is not None:
            self.moons.remove(moon["id"])

    def taken_away(self, moon):
        if moon["kind"] == "script":
            self._keep_away(moon["what"]["name"].casefold())
            self.moons.window.store.schedule_save()
