# Moons of what's yours, with no page in them (drawn as moon_native.py's are):
#
#   Note        a few lines, written right in it: double-click it, type, and click elsewhere
#   Downloads   what's downloading now, or the last thing that did
#   NextEvent   your next event today, from Daybook, as Up Next has it (upnext.py)
#
# Only a note's own words are kept with its Moon. The other two keep nothing of what they show, not even as their title:
# a file's or an event's name isn't for the settings.

import datetime
import hashlib
import math
import os
import sys

from PyQt6 import sip
from PyQt6.QtCore import QRect, QSize, Qt, QTimer
from PyQt6.QtGui import QFont, QTextCursor
from PyQt6.QtWidgets import QApplication, QFrame, QTextEdit

from . import upnext
from .downloads import reveal_in_finder
from .moon_native import PAD, TEXT_SIZE, TONES, WIDE, Native
from .timefmt import portable

LONGEST_NOTE = 4000
SHOWN = 3        # downloads under the first, and events after the next
SETTLE_MS = 150  # (a download says how far it is many times a second)
BEFORE = 10      # minutes before an event, you're told


def put_on_clipboard(text):
    QApplication.clipboard().setText(text)


# --- A note ----------------------------------------------------------------------------------------------------------

class Pad(QTextEdit):
    """A note while it's written in: over its words, as big as they are."""

    def __init__(self, note):
        super().__init__(note.widget)
        self.note = note
        self.setAcceptRichText(False)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setAccessibleName("Note")
        self.document().setDocumentMargin(0)
        self.setStyleSheet("QTextEdit { background: #1c1c1f; color: #ececf0; border: none; padding: 0; }")

    def keyPressEvent(self, event):
        done = event.key() == Qt.Key.Key_Escape or event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and \
            event.modifiers() & Qt.KeyboardModifier.ControlModifier
        if done:
            self.note.finish()
        else:
            super().keyPressEvent(event)

    def focusOutEvent(self, event):
        super().focusOutEvent(event)
        if event.reason() != Qt.FocusReason.PopupFocusReason:  # (its own menu)
            QTimer.singleShot(0, self._left)  # (not in the middle of this: it goes)

    def _left(self):
        if not sip.isdeleted(self) and not self.hasFocus():
            self.note.finish()


class Note(Native):
    def __init__(self, browser, what, parent):
        self.pad = None
        self._more = 0  # (how much taller its words are as they're written than drawn: small letters are set wider)
        super().__init__(browser, what, parent)

    @staticmethod
    def clean(what):
        text = what.get("text", "") if isinstance(what, dict) else None
        return {"text": text.replace("\0", "")[:LONGEST_NOTE]} if isinstance(text, str) else None

    @staticmethod
    def title(what):
        return "Note"

    def face(self):
        text = self.what["text"]
        writing = self.pad is not None
        return {"icon": "ph.note-pencil", "title": "Note", "tone": "plain" if text.strip() or writing else "quiet",
                "text": text if text.strip() or writing else "Nothing in it yet" if self.on_card else "Double-click to write"}

    def lets_clicks_in(self):
        return self.pad is not None

    def size(self):
        return super().size() + QSize(0, self._more)

    def lay_out(self, size):
        super().lay_out(size)
        if self.pad is not None:
            scale = size.width() / WIDE
            font = QFont(QApplication.font())
            # (in points, which needn't be whole: rounded to a pixel, its lines broke elsewhere than they're drawn)
            font.setPointSizeF(max(TEXT_SIZE * scale * 72 / self.pad.logicalDpiY(), 1))
            self.pad.setFont(font)
            top = round((PAD + 22) * scale)
            self.pad.setGeometry(QRect(round(PAD * scale), top, round((WIDE - 2 * PAD) * scale),
                                       max(size.height() - top - round(4 * scale), 10)))
            more = max(math.ceil(self.pad.document().size().height() / scale - self.widget.lines_height()), 0)
            if more != self._more:
                self._more = more
                QTimer.singleShot(0, lambda: sip.isdeleted(self) or self.changed.emit())

    def open(self):
        """Double-clicked: write in it."""
        if self.pad is None and self.widget.isVisible():
            pad = self.pad = Pad(self)
            pad.setPlainText(self.what["text"])
            pad.moveCursor(QTextCursor.MoveOperation.End)
            pad.textChanged.connect(self._typed)
            pad.show()
            self.show_face()
            self.changed.emit()  # (clicks go in it now)
            self._to_the_front(pad)

    def _to_the_front(self, pad):
        pad.window().activateWindow()
        pad.setFocus()

    def _typed(self):
        text = self.pad.toPlainText()
        if len(text) > LONGEST_NOTE:
            at = self.pad.textCursor().position()
            self.pad.blockSignals(True)
            self.pad.setPlainText(text[:LONGEST_NOTE])
            cursor = self.pad.textCursor()
            cursor.setPosition(min(at, LONGEST_NOTE))
            self.pad.setTextCursor(cursor)
            self.pad.blockSignals(False)
            self.browser.toast(f"A note Moon holds {LONGEST_NOTE:,} characters: a New Note tab has no limit")
        self.what["text"] = self.pad.toPlainText()[:LONGEST_NOTE]
        self.kept.emit()  # (as you type: nothing's lost if Eclipse goes)
        self.show_face()
        self.changed.emit()  # (its lines can differ from the drawn ones)

    def finish(self):
        pad, self.pad = self.pad, None
        if pad is not None and not sip.isdeleted(pad):
            pad.hide()
            pad.deleteLater()
            self._more = 0
            self.show_face()
            self.changed.emit()

    def stop(self):
        self.finish()

    def main(self):
        return ("ph.pencil-line-bold", "Write in It", self.open) if self.pad is None else ("ph.check-bold", "Done Writing", self.finish)

    def fill_menu(self, menu, act):
        if self.pad is None:
            act(menu, "ph.pencil-line", "Write in It", self.open)
        else:
            act(menu, "ph.check", "Done Writing", self.finish)
        if self.what["text"].strip():
            act(menu, "ph.copy", "Copy All of It", lambda: put_on_clipboard(self.what["text"]))
            act(menu, "ph.note-pencil", "Open as a Note", self.in_a_tab)

    def in_a_tab(self):
        """A note of its own in a tab, with these words, to go on with. (The Moon stays as it is.)"""
        self.browser.feature("notes").new_note(self.what["text"])
        self.browser.bring_to_front()


# --- Downloads -------------------------------------------------------------------------------------------------------

class Downloads(Native):
    """what: nothing. It follows the Downloads list, all but what a private window downloads."""

    def __init__(self, browser, what, parent):
        self._followed, self._on = [], False
        super().__init__(browser, what, parent)
        self._soon = QTimer(self, singleShot=True, interval=SETTLE_MS, timeout=self.show_face)

    @staticmethod
    def clean(what):
        return {} if isinstance(what, dict) else None

    @staticmethod
    def title(what):
        return "Downloads"

    def items(self) -> list:
        """The list's, newest first. (Asked for by its private name: the property would make the window.)"""
        listed = self.browser._downloads
        return [item for item in listed.items if not getattr(item, "private", False)] if listed is not None else []

    def first(self):
        """(the one it's about, or None; the others still coming)"""
        items = self.items()
        going = [item for item in items if item.state == "running"]
        if going:
            return going[0], going[1:]
        return next((item for item in items if item.state in ("done", "failed")), None), []

    def face(self):
        item, others = self.first()
        icon = "ph.download-simple"
        if item is None:
            return {"icon": icon, "title": "Downloads", "big": "None Right Now", "tone": "quiet",
                    "small": "What you download shows here"}
        if item.state == "done":
            where = "Finder" if sys.platform == "darwin" else "its folder"
            return {"icon": icon, "title": "Downloaded", "big": item.title, "tone": "good",
                    "small": "" if self.on_card else f"Double-click to show it in {where}"}
        if item.state == "failed":
            return {"icon": icon, "title": "Didn't Download", "big": item.title, "tone": "bad", "small": item.status}
        rows = [("quiet" if other.paused else "busy", other.title,
                 "Paused" if other.paused else "…" if other.fraction is None else f"{round(other.fraction * 100)}%")
                for other in others[:SHOWN]]
        return {"icon": icon, "title": f"Downloading {len(others) + 1}" if others else "Downloading", "big": item.title,
                "tone": "quiet" if item.paused else "plain", "small": item.status, "rows": rows,
                "done": item.fraction or 0}

    def start(self):
        self._on = True
        self.follow()

    def stop(self):
        self._on = False
        self._soon.stop()
        self._unfollow()

    def _unfollow(self):
        for item in self._followed:  # (they outlive this)
            if not sip.isdeleted(item):
                item.changed.disconnect(self._changed)
        self._followed = []

    def follow(self):
        """The list has one more, or one less."""
        if self._on:
            self._unfollow()
            self._followed = [item for item in self.items() if item.state == "running"]
            for item in self._followed:
                item.changed.connect(self._changed)
            self.show_face()

    def _changed(self):
        if not self._soon.isActive():
            self._soon.start()

    def open(self):
        item, _others = self.first()
        if item is not None and item.state == "done" and item.path and os.path.exists(item.path):
            reveal_in_finder(item.path)
        else:
            self._list()

    def _list(self):
        self.browser.show_downloads()
        self.browser.bring_to_front()

    def fill_menu(self, menu, act):
        item, _others = self.first()
        if item is not None and item.state == "running":
            if item.can_pause:
                act(menu, "ph.play" if item.paused else "ph.pause", "Go On" if item.paused else "Pause", item.toggle_pause)
            act(menu, "ph.x-circle", "Cancel This Download", item.cancel)
        elif item is not None and item.state == "done" and item.path and os.path.exists(item.path):
            act(menu, "ph.magnifying-glass", "Show in Finder" if sys.platform == "darwin" else "Show in Folder", self.open)
        act(menu, "ph.list", "Show Downloads", self._list)


# --- Your next event -------------------------------------------------------------------------------------------------

class NextEvent(Native):
    """what: {"told": the last event you were told of (not its name: a hash of it)}"""

    TELLS = EVERY_TIME = True
    TELL = (f"Tell Me {BEFORE} Minutes Before", f"an event is {BEFORE} minutes away")

    def __init__(self, browser, what, parent):
        self.telling = False
        super().__init__(browser, what, parent)
        self._timer = QTimer(self, singleShot=True, timeout=self.start)

    @staticmethod
    def clean(what):
        if not isinstance(what, dict):
            return None
        return {"told": what["told"][:16] if isinstance(what.get("told"), str) else ""}

    @staticmethod
    def title(what):
        return "Up next"

    @staticmethod
    def up_next(browser):
        feature = browser.feature("up_next")
        return feature.up_next if feature is not None else None

    @classmethod
    def can_be(cls, browser) -> bool:
        """Daybook's here to ask."""
        source = cls.up_next(browser)
        return source is not None and os.path.exists(source.path)

    def ahead(self, now) -> tuple[list, bool]:
        """(today's events from now on, without the ones you've said are done; whether that's known to be today's)"""
        source = self.up_next(self.browser)
        feed = upnext.read_feed(source.path) if source is not None else None
        if not isinstance(feed, dict):
            return [], False
        skipped, events = set(self.browser.store.settings.get(upnext.HIDDEN, [])), []
        while len(events) <= SHOWN and (event := upnext.next_event(feed, now, skipped)) is not None:
            events.append(event)
            skipped.add(event["key"])
        updated = upnext._time(feed.get("updated", ""))
        return events, updated is not None and updated.date() == now.date()

    def face(self, now=None):
        now = now or datetime.datetime.now().astimezone()
        events, fresh = self.ahead(now)
        face = {"icon": "ph.calendar-blank", "title": "Up Next"}
        if not events:
            return {**face, "big": "Nothing Else Today" if fresh else "Not Known Yet", "tone": "quiet",
                    "small": "From Daybook" if fresh else "Open Daybook to bring today's events up to date"}
        event, rest = events[0], events[1:]
        near = self._near(event, now)
        face = {**face, "title": "On Now" if event["live"] else "Up Next", "big": event["title"],
                "tone": "busy" if near else "plain", "small": upnext.when_text(event, now),
                "rows": [("quiet", e["title"], e["start"].strftime(portable("%-I:%M %p"))) for e in rest[:SHOWN]]}
        place = "Double-click to join" if near and event["link"] and not self.on_card else "" if event["link"] else event["place"]
        return {**face, "where": " ".join(place.split())} if place else face

    @staticmethod
    def _near(event, now) -> bool:
        return event["live"] or event["start"] - now < datetime.timedelta(minutes=upnext.SOON_MINUTES)

    def start(self):
        now = datetime.datetime.now().astimezone()
        self.show_face()
        self._say(now)
        self._timer.start(round((60 - now.timestamp() % 60) * 1000) + 30)  # (as the minute changes)

    def stop(self):
        self._timer.stop()

    def tell(self, on):
        self.telling = on
        self._say()

    def _say(self, now=None):
        """(Also of one that starts while another's on.)"""
        now = now or datetime.datetime.now().astimezone()
        if not self.telling:
            return
        soon = [e for e in self.ahead(now)[0]
                if not e["live"] and e["start"] - now <= datetime.timedelta(minutes=BEFORE)]
        if not soon:
            return
        told = hashlib.sha256(soon[-1]["key"].encode()).hexdigest()[:16]
        if told == self.what["told"]:
            return
        self.what["told"] = told
        self.kept.emit()
        self.says.emit("ahead", None)
        self.says.emit("soon", " · ".join(f"{e['title']} at {e['start'].strftime(portable('%-I:%M %p'))}" for e in soon))

    def _event(self):
        now = datetime.datetime.now().astimezone()
        events = self.ahead(now)[0]
        return (events[0], self._near(events[0], now)) if events else (None, False)

    def open(self):
        """Double-clicked: join it, once it's near; Daybook, till then."""
        event, near = self._event()
        if near and event["link"]:
            self._join(event)
        elif (source := self.up_next(self.browser)) is not None:
            source.open_daybook()

    def _join(self, event):
        self.browser.open_url(event["link"])
        self.browser.bring_to_front()

    def _done(self, event):
        upnext.skip(self.browser.store, event)
        self.up_next(self.browser).refresh()
        self.show_face()

    def fill_menu(self, menu, act):
        event, _near = self._event()
        if event is not None and event["link"]:
            act(menu, "ph.video-camera", "Join Meeting", lambda: self._join(event))
        if (source := self.up_next(self.browser)) is not None:
            act(menu, "ph.calendar-blank", "Open in Daybook", source.open_daybook)
        if event is not None:
            act(menu, "ph.check-circle", "Done, Show the Next One", lambda: self._done(event))


YOURS = {"note": Note, "downloads": Downloads, "event": NextEvent}
