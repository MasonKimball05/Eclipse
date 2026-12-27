# Settings → Moons: what a new Moon is like, whether they rest, and every Moon there is, in whichever Space, to hide,
# show, rename or remove. (Drawn natively from this page's own rows: settings_native.py.)

import sys

from PyQt6.QtCore import QTimer
from PyQt6.QtWidgets import QCheckBox, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from .moon_cards import about, called
from .moon_kinds import REST_SETTING


class MoonsPage(QWidget):
    def __init__(self, moons, settings):
        super().__init__()
        from .moons import CLEAR_SETTING, PIN_SETTING, PINS, UNSHARED_SETTING
        from .settings import _combo
        self.moons, self.settings = moons, settings
        kept = moons.window.store.settings
        self._listed = None  # (what the list was made from: made again only if that's changed)
        self._soon = QTimer(self, singleShot=True, interval=0, timeout=self.fill)
        moons.changed.connect(self._soon.start)

        def pin():
            return kept[PIN_SETTING] if kept.get(PIN_SETTING) in list(PINS) else "all"
        self.pin = _combo(list(PINS.items()), pin())
        self.pin.currentIndexChanged.connect(lambda _: settings._setting(PIN_SETTING, self.pin.currentData()))
        self.clear = QCheckBox()
        self.clear.setChecked(kept.get(CLEAR_SETTING) is True)
        self.clear.toggled.connect(lambda on: settings._setting(CLEAR_SETTING, on))
        self.rest = QCheckBox()
        self.rest.setChecked(kept.get(REST_SETTING, True) is not False)
        self.rest.toggled.connect(self._rest_changed)
        settings._mirror(self.pin, pin)
        settings._mirror(self.clear, lambda: kept.get(CLEAR_SETTING) is True)
        settings._mirror(self.rest, lambda: kept.get(REST_SETTING, True) is not False)
        self.unshared = QCheckBox()
        self.unshared.setChecked(kept.get(UNSHARED_SETTING) is True)
        self.unshared.toggled.connect(moons.set_unshared)
        settings._mirror(self.unshared, lambda: kept.get(UNSHARED_SETTING) is True)
        self.every = QPushButton("Change Them All")
        self.every.clicked.connect(self._use_for_all)
        self.every_row = settings._row("The Moons you have", "Give every one of them these two choices as well.", self.every)
        new = QPushButton("New Moon…")
        new.clicked.connect(lambda: moons.window.feature("moons").open_panel())

        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(14)
        v.addWidget(self._heading("New Moons"))
        v.addWidget(settings._card([
            settings._row("Make a Moon", "A small live window made from a piece of a page, a timer, the weather, a "
                                         "note and more. ⇧⌘M hides them all and brings them back.", new),
            settings._row("Keep on top", "What a new Moon stays in front of.", self.pin),
            settings._row("See-through", "A new Moon is faded until you point at it, so you can see what's behind it. "
                                         "It's solid while it has something to tell you.", self.clear),
            self.every_row]))
        v.addWidget(self._heading("Memory"))
        v.addWidget(settings._card([
            settings._row("Let Moons rest", "A piece of a page that isn't changing keeps only its picture until it's "
                                            "time to look again. Turned off, every Moon's page stays loaded, which "
                                            "takes about as much memory as a tab each.", self.rest)]))
        if sys.platform == "darwin":
            v.addWidget(self._heading("Sharing Your Screen"))
            v.addWidget(settings._card([
                settings._row("Leave Moons out", "You see them, and the people you share your screen with don't. They're "
                                                 "left out of recordings and screenshots too, your own as well. Hidden "
                                                 "ones show no picture on the start page. A Moon's menu still shows while "
                                                 "it's open, and so do the banners that tell you it changed.", self.unshared)]))
        v.addWidget(self._heading("Your Moons"))
        self.list = QVBoxLayout()
        self.list.setContentsMargins(0, 0, 0, 0)
        v.addLayout(self.list)
        self.fill()

    @staticmethod
    def _heading(text):
        label = QLabel(text)
        label.setObjectName("EditorSection")
        return label

    def _rest_changed(self, on):
        self.settings._setting(REST_SETTING, on)
        for made in self.moons.windows.values():
            if made.kind.PAGE:
                made.kind.rest_changed(on)

    def _use_for_all(self):
        self.moons.pin_all(self.pin.currentData())
        self.moons.clear_all(self.clear.isChecked())

    # --- The ones there are ---------------------------------------------------------------------------------------

    def _said(self, moon) -> str:
        """What it's of, where it is and what it's grouped with."""
        moons, name = self.moons, called(moon)
        space = moons.window.store.space(moon["space"]) if moon["space"] is not None else None
        mates = [called(m) for m in moons.mates(moon) if m is not moon]
        return " · ".join(filter(None, (
            about(moon) if about(moon) != name else "", f"Only in {space.name}" if space is not None else "Every Space",
            "Hidden" if moon["away"] else "", f"Grouped with {', '.join(mates)}" if mates else "")))

    def fill(self):
        moons = self.moons
        self.every_row.setVisible(bool(moons.kept))
        self.every_row.separator.setVisible(bool(moons.kept))
        gone = moons.removed[-1][1] if moons.removed else None
        listed = [(m["id"], called(m), self._said(m), m["away"]) for m in moons.kept], gone and gone["id"]
        if listed == self._listed:
            return
        self._listed = listed
        while self.list.count():
            old = self.list.takeAt(0).widget()
            old.hide()
            old.deleteLater()
        rows = [self._moon_row(moon) for moon in moons.kept]
        if not rows:
            rows.append(self.settings._row("No Moons yet", "The ones you make are listed here, whichever Space they're in."))
        if gone is not None:
            back = QPushButton("Bring Back")
            back.clicked.connect(lambda: moons.bring_back())
            rows.append(self.settings._row(f"{called(gone)} was removed", "It can come back until Eclipse quits.", back,
                                           plain=True))
        self.list.addWidget(self.settings._card(rows))

    def _moon_row(self, moon):
        moons, buttons = self.moons, QWidget()
        h = QHBoxLayout(buttons)
        h.setContentsMargins(0, 0, 0, 0)
        for text, slot in (
                ("Show" if moon["away"] else "Hide",
                 lambda: moons.show_one(moon["id"]) if moon["away"] else moons.put_away(moon["id"])),
                ("Rename…", lambda: moons.rename(moon, over=self.settings)),
                ("Remove", lambda: moons.take_away(moon["id"]))):
            button = QPushButton(text)
            button.setAccessibleName(f"{text.rstrip('…')} {called(moon)}")
            button.clicked.connect(slot)
            h.addWidget(button)
        return self.settings._row(called(moon), self._said(moon), buttons, plain=True)
