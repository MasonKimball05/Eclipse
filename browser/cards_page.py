# Flashcards on a Constellation's page: going over the ones that are due, adding your own, and having Claude write some from the
# sources kept here (flashcards.py: each has to come with words that are really in one, or it's left out).

import datetime

from PyQt6 import sip
from PyQt6.QtCore import QObject, Qt, QTimer, pyqtSignal
from PyQt6.QtWidgets import QFrame, QHBoxLayout, QPlainTextEdit, QVBoxLayout, QWidget

from . import constellation_helper as helper
from . import constellations, flashcards
from .days import day_words
from .source_details import line

SHOWN = 40


class Maker(QObject):
    """Claude, writing cards: the feature's, so it goes on whatever its page is doing."""
    moved = pyqtSignal()

    def __init__(self, feature, its_id):
        super().__init__(feature.window)
        self.feature, self.store, self.id, self.request = feature, feature.store, its_id, None

    def can(self) -> bool:
        one = self.store.get(self.id)
        return self.feature.window.assistant() is not None and one is not None and any(s["offline"] for s in one["sources"])

    def make(self):
        one, asks = self.store.get(self.id), self.feature.helper(self.id)
        if self.request is not None or not self.can():
            return
        allowed = asks.sources()
        texts = {s["id"]: helper.words_of(article) for s in allowed if (article := self.store.article(one, s))}
        if not any(texts.values()):
            self.feature.window.toast("There's no text kept here to make cards from")
            return
        have = [c["front"] for c in one["cards"][-60:]]
        question = flashcards.ASK + ("\n\nThey have these already, so ask other things:\n" + "\n".join(f"- {line(f, 200)}" for f in have) if have else "")
        claude, ai = self.feature.window.feature("claude"), self.feature.window.assistant()
        text, tags = helper.prompt(one, allowed, texts, question, final=True, room=helper.ROOM if claude is None or ai is claude.claude else helper.SMALL_ROOM)
        request = self.request = ai.ask(text)
        found = {}

        def text_of(source):
            if source not in found:
                found[source] = helper.Text(texts[source]) if texts.get(source) else None
            return found[source]

        def finished(said):
            if self.request is not request:
                return
            self.request = None
            if self.store.get(self.id) is one:
                some, _left = flashcards.read(said, tags, text_of)
                here = {s["id"] for s in one["sources"]}
                added = self.store.add_cards(one, [c for c in some if c["source"] in here])
                undo = self.store.remove_cards
                if added:
                    self.feature.window.toast(f"{len(added)} card{'' if len(added) == 1 else 's'} made. Look them over: Claude can be wrong", lambda: undo(one, added), "Undo")
                else:
                    self.feature.window.toast("There weren't any new cards to make from what's kept here")
            self.moved.emit()

        def failed(why):
            if self.request is request:
                self.request = None
                self.feature.window.toast(why)
                self.moved.emit()
        request.finished.connect(finished)
        request.failed.connect(failed)
        self.moved.emit()

    def stop(self):
        request, self.request = self.request, None
        if request is not None:
            request.cancel()
            self.moved.emit()


class Study(QFrame):
    """One card at a time: what it asks, then its answer, then whether you knew it."""

    def __init__(self, view, card):
        super().__init__()
        from .constellation_page import _button, _label
        self.view, self.card, self.page = view, card, view.page
        self.setObjectName("OptionsCard")
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAccessibleName(f"Card: {card['front']}")
        v = QVBoxLayout(self)
        v.setContentsMargins(28, 20, 28, 20)
        v.setSpacing(12)
        going = self.page.going
        top = QHBoxLayout()
        left = len(going["left"])
        top.addWidget(_label(f"{left} left" if left > 1 else "The last one", "Hint"), 1)
        self.back = _button("Last Card Again", self.view.go_back, "Link", "Go back to the last card, as it was")
        self.back.setToolTip("Takes back what you pressed for it (←)")
        self.back.setVisible(going.get("last") is not None)
        top.addWidget(self.back)
        top.addWidget(_button("Stop", self.view.stop, "Link", "Stop going over cards"))
        v.addLayout(top)
        v.addSpacing(18)
        asks = _label(card["front"])
        asks.setStyleSheet("font-size: 21px; font-weight: 600;")
        asks.setAlignment(Qt.AlignmentFlag.AlignCenter)
        v.addWidget(asks)
        v.addSpacing(6)
        row = QHBoxLayout()
        row.setSpacing(8)
        row.addStretch(1)
        if going["shown"]:
            answer = _label(card["back"])
            answer.setStyleSheet("font-size: 17px;")
            answer.setAlignment(Qt.AlignmentFlag.AlignCenter)
            v.addWidget(answer)
            if card["words"]:
                said = _label(f"“{card['words']}”", "Hint")
                said.setAlignment(Qt.AlignmentFlag.AlignCenter)
                v.addWidget(said)
            self.no = _button("Not Yet", lambda: self.view.knew(False), says="Not yet: it comes round again today")
            self.yes = _button("Got It", lambda: self.view.knew(True), "Primary", "Got it: it waits longer each time")
            self.no.setToolTip("1")
            self.yes.setToolTip("2, or Return")
            row.addWidget(self.no)
            row.addWidget(self.yes)
        else:
            self.show_it = _button("Show Answer", self.view.show_answer, "Primary")
            self.show_it.setToolTip("Space")
            row.addWidget(self.show_it)
        row.addStretch(1)
        v.addSpacing(6)
        v.addLayout(row)

    def keyPressEvent(self, event):
        key, shown = event.key(), self.page.going["shown"]
        if not shown and key in (Qt.Key.Key_Space, Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.view.show_answer()
        elif shown and key == Qt.Key.Key_1:
            self.view.knew(False)
        elif shown and key in (Qt.Key.Key_2, Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.view.knew(True)
        elif key == Qt.Key.Key_Left:
            self.view.go_back()
        elif key == Qt.Key.Key_Escape:
            self.view.stop()
        else:
            super().keyPressEvent(event)


class CardRow(QFrame):
    def __init__(self, view, card):
        super().__init__()
        from .constellation_page import _button, _label
        self.view, self.page, self.card = view, view.page, card
        self.setObjectName("OptionsCard")
        across = QHBoxLayout(self)
        across.setContentsMargins(18, 12, 12, 12)
        words = QVBoxLayout()
        words.setSpacing(3)
        words.addWidget(_label(card["front"], "InfoTitle"))
        words.addWidget(_label(card["back"]))
        source = self.page.store.source(self.page.one, card["source"]) if card["source"] else None
        due = "To go over now" if flashcards.due(card) else f"Again {day_words(card['due'], datetime.date.today())}"
        words.addWidget(_label(" · ".join(filter(None, [due, f"from “{line(source['title'] or source['url'], 60)}”" if source else ""])), "Hint"))
        across.addLayout(words, 1)
        self.more = _button("•••", lambda: self.page.pop(self.more, self.fill_more), says="More for this card")
        across.addWidget(self.more, 0, Qt.AlignmentFlag.AlignTop)

    def fill_more(self, menu):
        act, page = self.page.browser._act, self.page
        act(menu, "ph.pencil-simple", "Edit…", lambda: page.feature._show(CardForm(page.feature, page.one, self.card)))
        if self.card["source"] and page.store.source(page.one, self.card["source"]) is not None:
            act(menu, "ph.article", "Show Its Source", lambda: page.show_source(self.card["source"]))
        menu.addSeparator()
        act(menu, "ph.trash", "Remove", lambda: page.browser.toast("Card removed", page.store.remove_cards(page.one, [self.card])))


class CardsView(QWidget):
    def __init__(self, page, one, maker):
        super().__init__()
        from .constellation_page import _button, _label, _row
        self.page, self.one, self.store, self.maker = page, one, page.store, maker
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(12)
        now, self.study, self.cards = flashcards.to_study(one["cards"]), None, []
        if page.going is not None:
            by_id = {c["id"]: c for c in one["cards"]}
            page.going["left"] = [i for i in page.going["left"] if i in by_id]
            if page.going["left"]:
                self.study = Study(self, by_id[page.going["left"][0]])
                v.addWidget(self.study)
                QTimer.singleShot(0, lambda: sip.isdeleted(self) or self.study.setFocus())
                return
            page.going = None
        self.go = _button(f"Go Over {len(now)} Card{'' if len(now) == 1 else 's'}", self.start, "Primary")
        self.go.setVisible(bool(now))
        self.add = _button("Add a Card…", lambda: page.feature._show(CardForm(page.feature, one)))
        busy = maker.request is not None
        name = page.feature.helper(one["id"]).name()
        self.make = _button("Stop" if busy else f"Have {name} Make Some", maker.stop if busy else maker.make, says="Stop making cards" if busy else f"Have {name} make cards from your sources")
        self.make.setVisible(busy or maker.can())
        v.addLayout(_row(self.go, self.add, self.make))
        if busy:
            v.addWidget(_label("Writing cards from your sources…", "Hint"))
        elif maker.can():
            v.addWidget(_label(f"{name} is sent parts of the text you've kept here. Each card it makes has to come with the words it's from.", "Hint"))
        if one["cards"] and not now:
            v.addWidget(_label(f"That's all for today. The next is due {day_words(flashcards.next_day(one['cards']), datetime.date.today())}.", "InfoTitle"))
        elif not one["cards"]:
            v.addWidget(_label("No cards yet. A card asks one thing on the front, with its answer on the back. The better you know one, the longer till you see it again.", "Hint"))
        page._finder(v, one, "Find a card", len(one["cards"]))
        listed = one["cards"]
        if page.looking.strip():
            fits = constellations.matching(one, page.looking)["cards"]
            listed = [c for c in listed if c["id"] in fits]
        for card in list(reversed(listed))[:page.cards_shown]:
            row = CardRow(self, card)
            self.cards.append(row)
            v.addWidget(row)
        if (more := len(listed) - page.cards_shown) > 0:
            v.addLayout(_row(_button(f"Show {min(more, SHOWN)} More", self._more)))
        maker.moved.connect(page._soon.start)

    def _more(self):
        self.page.cards_shown += SHOWN
        self.page.refresh()

    def start(self):
        self.page.going = {"left": [c["id"] for c in flashcards.to_study(self.one["cards"])], "shown": False}
        self.page.refresh()

    def stop(self):
        self.page.going = None
        self.page._soon.start()

    def show_answer(self):
        self.page.going["shown"] = True
        self.page._soon.start()

    def knew(self, yes):
        going, card = self.page.going, self.study.card
        if going is None or not going["left"] or going["left"][0] != card["id"]:
            return
        going["last"] = last = {"card": card["id"], "box": card["box"], "due": card["due"], "left": list(going["left"])}
        going["left"].pop(0)
        if not yes:
            going["left"].append(card["id"])  # (round again, at the end)
        going["shown"] = False
        flashcards.gone_over(card, yes)
        if not going["left"]:
            page, one, store = self.page, self.one, self.store
            page.browser.toast("That's all of them", lambda: sip.isdeleted(page) or _again(page, one, store, last), "Last Card Again")
        self.store.save(self.one)

    def go_back(self):
        last = (self.page.going or {}).get("last")
        if last is not None:
            _again(self.page, self.one, self.store, last)


def _again(page, one, store, last):
    """The last card, with its answer up, as it was before you said whether you knew it."""
    card = next((c for c in one["cards"] if c["id"] == last["card"]), None)
    if card is None or store.get(one["id"]) is not one:
        return
    card["box"], card["due"] = last["box"], last["due"]
    page.going = {"left": last["left"], "shown": True}
    one["view"] = "cards"
    store.save(one)


def CardForm(feature, one, card=None):
    from .constellation_page import _Form

    class Card(_Form):
        def __init__(self):
            super().__init__(feature, "Card" if card else "Add a Card")
            self.boxes = []
            for label, text, hint in (("Front", card["front"] if card else "", "What does an enzyme lower?"), ("Back", card["back"] if card else "", "The activation energy")):
                box = QPlainTextEdit(text)
                box.setPlaceholderText(hint)
                box.setAccessibleName(label)
                box.setTabChangesFocus(True)
                box.setFixedHeight(76)
                self.form.addRow(label, box)
                self.boxes.append(box)
            self.finish("Save" if card else "Add")
            self.resize(480, 0)
            self.boxes[0].setFocus()

        def save(self):
            front, back = (box.toPlainText().strip() for box in self.boxes)
            if not front or not back:
                self.say("Fill in both sides")
            elif max(len(front), len(back)) > flashcards.LONGEST:
                self.say(f"That's too long: {flashcards.LONGEST:,} letters at most on a side")
            elif feature.store.get(one["id"]) is not one:
                self.close()
            elif card is not None:
                feature.store.change_card(one, card, front, back)
                self.close()
            elif feature.store.add_cards(one, [{"front": front, "back": back}]):
                for box in self.boxes:  # (on to the next: they're made a few at a time)
                    box.clear()
                self.boxes[0].setFocus()
                self.say("Added. Type another, or press Cancel when you're done")
            else:
                self.say("There's a card that asks that already")
    return Card()
