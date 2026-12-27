# "Tell Me When", in a Moon's menu: a score changes, a price drops below $200, a page says "In Stock", a build's done.
#
# A Kind says what it says now (Kind.says), and Alerts compares that with what it said before. What counts is up to the
# Kind: a piece of a page says its words, once they've held still; a build says how it came out, and nothing of how many
# checks are running. Dates, times and "3 minutes ago" are never a change, unless they're all there is. For a piece of a
# page you can say what counts instead: moon_rules.py.
#
# You're told on the Moon itself, as it's there over whatever app you're in: a ring round it, and what changed along its
# foot (Mark), till you point at it. And as Watched Pages tell you: a banner in Eclipse, and its Dock icon bouncing. Only
# the first change does that till you've looked: a live score would never stop.
#
# What it said is only ever kept in memory (it can be from a page you're signed in to), so what changed while Eclipse was
# closed isn't told, unless a rule of yours was met. Hidden Moons go on telling you: one with no page in it goes on as it
# was, and the page of one that has is loaded now and then to see (moon_glances.py).

from PyQt6.QtCore import QObject, QRectF, Qt, QUrl, pyqtSignal
from PyQt6.QtGui import QColor, QImage, QPainter, QPen
from PyQt6.QtWidgets import QWidget

from . import moon_rules, prompts
from .moon_cards import called
from .moon_kinds import PagePiece, every
from .moon_numbers import YET
from .moon_words import differs
from .page_watch import diff_summary

FOOT = 24       # the line of what changed
ROOM_FOR_IT = 76  # (a shorter Moon only has the ring: the line would hide what's in it)
RING, RADIUS = 3, 12
MOST_SAID = 120
MOST_CHOICES = 4
RULES = {"says": ("It Says…", "What should it say?"), "stops": ("It Stops Saying…", "What should it stop saying?"),
         "below": ("A Number Goes Below…", "Below what?"), "above": ("A Number Goes Above…", "Above what?")}


class Notice(QObject):
    """As a site's notification is (notify.NotificationCenter shows these)."""
    closed = pyqtSignal()

    def __init__(self, moons, moon, line):
        super().__init__(moons)
        self.moons, self.moon, self.line = moons, moon, line
        self.where = "" if self.origin().host() else "Moons"  # (a script's, or a countdown: from no site)

    def title(self):
        return f"{called(self.moon)} changed"

    def message(self):
        return self.line

    def origin(self):
        return QUrl({"github": "https://github.com", "weather": "https://open-meteo.com", "eclipse": "https://eclipse.gsfc.nasa.gov"}.get(
            self.moon["kind"]) or self.moon["what"].get("url") or "")

    def exact_url(self):
        return "moon:"  # (it's no tab's: none is marked, or gone to)

    def icon(self):
        return QImage()

    def show(self):
        pass

    def close(self):
        self.closed.emit()

    def click(self):
        self.moons.alerts.looked(self.moon)
        kind = self.moons.kind_of(self.moon["id"])
        if kind is not None:
            kind.open()
        elif self.moon["kind"] == "page":  # (hidden)
            PagePiece.open_page(self.moons.window, self.moon["what"])


class Mark(QWidget):
    """Over a Moon that's changed: a ring, and what changed. (The mouse goes through it.)"""

    def __init__(self, parent):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.line, self.color = "", QColor("#8b7cf6")
        self.hide()

    def say(self, line, color):
        self.line, self.color = line, QColor(color)
        self.setAccessibleName(line)
        self.setVisible(bool(line))
        self.update()

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if self.height() >= ROOM_FOR_IT:
            foot = QRectF(0, self.height() - FOOT, self.width(), FOOT)
            p.fillRect(foot, self.color)
            font = self.font()
            font.setPixelSize(12)
            font.setWeight(font.Weight.DemiBold)
            p.setFont(font)
            p.setPen(QColor("black" if self.color.lightnessF() > 0.7 else "white"))
            p.drawText(foot.adjusted(10, 0, -10, -1), Qt.AlignmentFlag.AlignVCenter, p.fontMetrics().elidedText(
                self.line, Qt.TextElideMode.ElideRight, round(foot.width()) - 20))
        p.setPen(QPen(self.color, RING))
        p.setBrush(Qt.BrushStyle.NoBrush)
        half = RING / 2
        p.drawRoundedRect(QRectF(self.rect()).adjusted(half, half, -half, -half), RADIUS - half, RADIUS - half)
        p.end()


class Alerts(QObject):
    def __init__(self, moons):
        super().__init__(moons)
        self.moons = moons
        self.said = {}  # {a Moon's id: what it said last}
        self.news = {}  # {a Moon's id: what changed, till you've looked}
        self.fresh = set()  # (ids of those whose piece was picked again: what they say next is where they start from)
        self.words = {}  # {a hidden Moon's id: what it said as it was put away}

    def connect(self, moon, kind):
        kind.says.connect(lambda key, line: self.heard(moon, key, line))
        kind.starts_over.connect(lambda: self.said.pop(moon["id"], None))
        kind.tell(self.listens(moon))

    @staticmethod
    def listens(moon) -> bool:
        """What it says is wanted: to tell you, or for its number to be remembered."""
        return moon["alert"] or moon["track"] is not None

    def heard(self, moon, key, line):
        """`line`: how to put it, or "" for what's different, or None if it isn't news."""
        if not self.listens(moon) or moon not in self.moons.kept:
            return
        before = self.said.get(moon["id"])
        if moon["id"] in self.fresh:
            self.fresh.discard(moon["id"])
            self._start_again(moon, key)
            return
        yet = self.moons.numbers.hear(moon, key) if moon["track"] else None
        if not moon["alert"]:
            self.said[moon["id"]] = key
            return
        if moon["rule"] is not None:
            self.said[moon["id"]] = key
            line = self._met(moon, key) if moon["rule"]["when"] not in YET else \
                f"{YET[yet]}: {moon_rules.now(moon['track'], key).text}" if yet == moon["rule"]["when"] else None
            before = key
        else:
            if before is not None and not differs(before, key):
                return
            self.said[moon["id"]] = key
        made = self.moons.windows.get(moon["id"])
        always = self.moons.class_of(moon).EVERY_TIME
        if before is None or line is None or not always and made is not None and made.underMouse():  # (you're looking at it)
            return
        first = always or moon["id"] not in self.news
        self.news[moon["id"]] = line = (line or diff_summary(before, key))[:MOST_SAID]
        self.show(moon)
        if first:
            window = self.moons.window
            window.notifications.present(window.profile, Notice(self.moons, moon, line))

    def _met(self, moon, words) -> str | None:
        """How to put it, if its rule is met now and wasn't."""
        rule = moon["rule"]
        now, line = moon_rules.look(rule, words)
        was = rule["met"]
        if now is None or now == was:
            return None
        rule["met"] = now
        self.moons.save()
        return line if now and was is False else None

    def moved(self, moon):
        self.forget(moon["id"])
        self.show(moon)
        if self.listens(moon):
            self.fresh.add(moon["id"])

    def _start_again(self, moon, words):
        """What its new piece says is known. Whether its rule can be told by that is, too: a number's found by the words
        beside it, and one that's never found would never be told of."""
        self.said[moon["id"]], rule = words, moon["rule"]
        if moon["track"]:
            self.moons.numbers.hear(moon, words)
            if moon_rules.now(moon["track"], words) is None:
                self.moons.window.toast(f"{called(moon)} can’t find the number it remembers in its new piece",
                                        lambda: self.moons.numbers.ask(moon), "Choose Again")
                return
        if rule is None or rule["when"] in YET:
            return
        rule["met"] = moon_rules.look(rule, words)[0]
        self.moons.save()
        if rule["met"] is None:
            self.moons.window.toast(f"{called(moon)} can’t find the number it was watching in its new piece",
                                    lambda: self.ask(moon, rule["when"]), "Choose Again")

    def show(self, moon):
        """The mark on it, wherever it is."""
        made = self.moons.windows.get(moon["id"])
        if made is not None:
            line = self.news.get(moon["id"], "")
            made.mark.say(line, self.moons.window.theme.accent)
            made.show_through()  # (a see-through one's solid while it has news)
            made.hint()
        elif moon["away"]:
            self.moons.redraw_cards()

    def looked(self, moon):
        if self.news.pop(moon["id"], None) is not None:
            self.show(moon)

    def forget(self, moon_id):
        self.said.pop(moon_id, None)
        self.news.pop(moon_id, None)
        self.words.pop(moon_id, None)
        self.fresh.discard(moon_id)

    def put_away(self, moon, kind):
        """It's about to be hidden."""
        self.words[moon["id"]] = kind.words

    def words_of(self, moon) -> str:
        """What it says, as far as is known."""
        kind = self.moons.kind_of(moon["id"])
        return self.said.get(moon["id"]) or (kind.words if kind is not None else self.words.get(moon["id"], ""))

    def turn(self, moon, on, rule=None):
        """`rule`: what counts; None, any change."""
        if not (on and self.listens(moon)):  # (listened to already, what it says is known)
            self.said.pop(moon["id"], None)
        self.news.pop(moon["id"], None)
        moon["alert"], moon["rule"] = on, rule if on else None
        self.show(moon)
        self.moons.save()
        kind = self.moons.kind_of(moon["id"])
        if kind is not None:
            kind.tell(self.listens(moon))
        if on:
            what = self.moons.class_of(moon).TELL[1]
            what = f"{called(moon)} {moon_rules.about(rule)}" if what == "it changes" else what
            now = " the next time (it does now)" if rule and rule["met"] else ""
            self.moons.window.toast(f"You'll be told{now} when {what}{self._often(moon, kind)}")
        self.moons.watch_hidden()

    @staticmethod
    def _often(moon, kind) -> str:
        if kind is not None:
            return kind.how_often()
        minutes = moon["what"].get("reload")
        return f" · it looks {every(minutes)}" if minutes else " · once it's out: it never reloads"

    def fill_menu(self, menu, moon, kind):
        """`kind`: its class."""
        if not kind.TELLS:
            return
        can = kind.can_tell(moon["what"])
        if can and kind.RULES:
            self._fill_rules(menu, moon)
            return
        choice = menu.addAction(kind.TELL[0] if can else f"{kind.TELL[0]} (It Has No Words)")
        choice.setCheckable(True)
        choice.setChecked(moon["alert"] and can)
        choice.setEnabled(can)
        choice.triggered.connect(lambda on: self.turn(moon, on))

    def _fill_rules(self, menu, moon):
        sub, rule = self.moons.window._submenu(menu, "ph.bell", "Tell Me When"), moon["rule"]

        def add(name, on, slot):
            choice = sub.addAction(name.replace("&", "&&"), slot)
            choice.setCheckable(True)
            choice.setChecked(on)
        add("It Changes", moon["alert"] and rule is None, lambda: self.turn(moon, True))
        for when, (name, _question) in RULES.items():
            on = moon["alert"] and rule is not None and rule["when"] == when
            if when == "says" and moon["track"]:  # (first: it's what it's remembered for)
                for yet in YET:
                    add(f"Its Number Is the {YET[yet].title()}", moon["alert"] and rule is not None and rule["when"] == yet,
                        lambda y=yet: self.turn(moon, True, {"when": y, "met": None}))
            if on:
                name = f"{name[:-1]} {moon_rules.limit(rule) if 'than' in rule else '“' + rule['words'][:40] + '”'}…"
            add(name, on, lambda w=when: self.ask(moon, w))
        sub.addSeparator()
        add("Never", not moon["alert"], lambda: self.turn(moon, False))
        self.moons.numbers.fill_menu(menu, moon)

    # --- What counts ----------------------------------------------------------------------------------------------

    def ask(self, moon, when):
        window, words, rule = self.moons.window, self.words_of(moon), moon["rule"]
        about_number, was = when in ("below", "above"), ""
        if rule is not None and rule["when"] == when:
            was = moon_rules.limit(rule) if about_number else rule["words"]
        found = moon_rules.numbers(words) if about_number else []
        if about_number and not found:
            window.toast(f"There's no number in {called(moon)}" if words.strip() else
                         f"Eclipse hasn't read {called(moon)} yet: {'bring it out first' if moon['away'] else 'try again in a moment'}")
            return
        there = list(dict.fromkeys(n.text for n in found))
        label = "Its numbers now: " + ", ".join(there[:8]) + ("…" if len(there) > 8 else "") if about_number else \
            "Whole words, in capitals or not."

        def typed(text):
            if moon not in self.moons.kept:
                return
            if about_number:
                self._which(moon, when, text, words)
            elif (made := moon_rules.worded(when, text, words)) is not None:
                self.turn(moon, True, made)
        prompts.ask_text(window, RULES[when][1], label, typed, text=was,
                         placeholder=there[0] if about_number else "In Stock" if when == "says" else "Sold Out",
                         action="Tell Me")

    def _which(self, moon, when, text, words):
        """A number was typed. If the Moon has a few it could be about: which?"""
        window = self.moons.window
        wanted, ones = moon_rules.choices(when, text, words)
        if not ones:
            window.toast(f"There's no {wanted.unit} number in {called(moon)}" if wanted else "That isn't a number")
            return

        def chosen(index):
            if moon in self.moons.kept:
                self.turn(moon, True, moon_rules.numbered(when, wanted, ones[index], words))
        if len(ones) == 1:
            chosen(0)
            return
        name = lambda n: n.text if moon_rules.is_money(n.unit) else " ".join(filter(None, (n.near[0], n.text, n.near[1])))
        prompts.choose(window, "Which Number?", f"Which number should go {when} {text.strip()}?",
                       [name(n) for n in ones[:MOST_CHOICES]], chosen)
