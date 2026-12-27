# The Moons you've hidden, on the start page (of its own Space, for one that belongs to a Space): a card for each. Click one and it's
# back out where it was; its ••• has the rest.
#
# One with a page in it is a picture of how it last looked, if there's one (moon_looks.py), or else its site's icon: its
# page is only loaded once it's out, or for a moment now and then if
# you want to know when it changes (moon_glances.py). The ones with no page cost next to nothing, so those go on, live,
# while the start page is up.

from PyQt6 import sip
from PyQt6.QtCore import QPoint, QRectF, QSize, Qt, QTimer
from PyQt6.QtGui import QColor, QPainter, QPainterPath, QPen, QPixmap
from PyQt6.QtWidgets import QGridLayout, QHBoxLayout, QLabel, QPushButton, QWidget

from . import storage
from .models import display_host
from .sidebar_common import IconButton
from .theme import letter_icon

PART = "moons"  # (its name among the start page's parts: start_view.PARTS)
SHOWN = 3       # in a row; the rest are in a menu
PICTURE = QSize(178, 96)
CAPTION, RADIUS = 28, 10
GAP = 12
ROOM_FOR_ALL = 330  # (narrower, Show All is under More)
SHORTEST = 34   # (a long thin one is shown at least this tall, and cut off at its end)
STOP_AFTER_MS = 800  # (the start page is made again each time it's shown: what's on it needn't start again)


def called(moon) -> str:
    """What you named it, or else the name it was given (moon_names.py)."""
    return moon["name"] or moon["given"] or about(moon) or "Moon"


def about(moon) -> str:
    """What it's of."""
    return " ".join(moon["title"].split())


class MoonCard(QWidget):
    def __init__(self, moons, moon, live):
        super().__init__()
        self.moons, self.moon, self.live = moons, moon, live
        self.setFixedSize(PICTURE.width(), PICTURE.height() + CAPTION)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)
        self.redraw()
        self.more = IconButton("ph.dots-three-outline-fill", "More", icon_size=16)
        self.more.setParent(self)
        self.more.set_color(moons.window.theme.text)
        self.more.setGeometry(PICTURE.width() - 26, PICTURE.height() + 2, 26, 26)
        self.more.clicked.connect(lambda: self.menu(self.more.mapToGlobal(QPoint(0, 28))))
        if live is not None:
            live.drawn.connect(self.update)

    def title(self) -> str:
        return called(self.moon)

    def news(self) -> str:
        return self.moons.alerts.news.get(self.moon["id"], "")

    def redraw(self):
        """(It's changed, or you've seen that it has.)"""
        what = self.news() or about(self.moon)
        self.setToolTip(f"{what or self.title()}\nClick to bring {'its group' if len(self.moons.mates(self.moon)) > 1 else 'it'} back out")
        self.setAccessibleName(f"Hidden Moon: {self.title()}, {what}")
        self.update()

    def caption(self) -> str:
        """Its name; and what it's of, if the picture mightn't say."""
        return " · ".join(filter(None, (self.title(), about(self.moon) if self.live is None else "")))

    def picture(self) -> QPixmap | None:
        if self.moons.window.store.settings.get("moon_unshared") is True:
            return None  # (it's in what you share of Eclipse's window: moon_settings.py)
        if self.live is None:
            return self.moons.look(self.moon)
        natural, widget = self.live.size(), self.live.widget
        widget.resize(PICTURE.width(), round(natural.height() * PICTURE.width() / natural.width()))
        return widget.grab()

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        box, path = QRectF(0, 0, PICTURE.width(), PICTURE.height()).adjusted(0.5, 0.5, -0.5, -0.5), QPainterPath()
        path.addRoundedRect(box, RADIUS, RADIUS)
        text, theme = QColor(self.moons.window.theme.text), self.moons.window.theme
        p.fillPath(path, QColor("#1c1c1f"))
        p.setClipPath(path)
        picture = self.picture()
        if picture is not None and not picture.isNull():
            wide, tall = (side / picture.devicePixelRatio() for side in (picture.width(), picture.height()))
            scale = max(box.width() / wide, min(SHORTEST / tall, 1.0))
            top = max((box.height() - tall * scale) / 2, 0)
            if top:  # (above and below it, its own color)
                p.fillRect(box, picture.copy(0, 0, 1, 1).toImage().pixelColor(0, 0))
            p.drawPixmap(QRectF(0, top, wide * scale, tall * scale), picture, QRectF(picture.rect()))
        else:
            url = self.moon["what"].get("url", "")
            icon = storage.favicon(url) or letter_icon(display_host(url) or self.title(), theme.accent, 64)
            icon.paint(p, round(box.center().x()) - 16, round(box.center().y()) - 16, 32, 32)
        p.setClipping(False)
        line = QColor(text)
        line.setAlphaF(0.55 if self.underMouse() or self.hasFocus() else 0.16)
        p.setPen(QPen(QColor(theme.accent), 3) if self.news() else line)  # (it's changed: moon_alerts.py)
        p.drawPath(path)
        font = self.font()
        font.setPixelSize(12)
        p.setFont(font)
        p.setPen(text)
        room = PICTURE.width() - 26 - 8
        p.drawText(QRectF(4, PICTURE.height() + 2, room, 26), Qt.AlignmentFlag.AlignVCenter,
                   p.fontMetrics().elidedText(self.caption(), Qt.TextElideMode.ElideRight, room))
        p.end()

    def bring_out(self):
        self.moons.alerts.looked(self.moon)
        self.moons.show_one(self.moon["id"])

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.position().toPoint()):
            self.bring_out()

    def pick_again(self):
        self.bring_out()  # (so you see it change)
        self.moons.window.feature("moons").pick_again(self.moon["what"])

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.bring_out()
        else:
            super().keyPressEvent(event)

    def contextMenuEvent(self, event):
        self.menu(event.globalPos())

    def fill_menu(self, menu):
        act = self.moons.window._act
        act(menu, "ph.eye", "Show Its Group" if len(self.moons.mates(self.moon)) > 1 else "Show Moon", self.bring_out)
        act(menu, "ph.eye", "Show All Moons", lambda: self.moons.set_hidden(False))
        if self.moon["kind"] == "page":
            act(menu, "ph.crosshair", "Pick It Again…", self.pick_again)
        menu.addSeparator()
        self.moons.alerts.fill_menu(menu, self.moon, self.moons.class_of(self.moon))
        self.moons.fill_spaces(menu, self.moon)
        act(menu, "ph.pencil-simple", "Rename…", lambda: self.moons.rename(self.moon))
        act(menu, "ph.trash", "Remove This Moon", lambda: self.moons.take_away(self.moon["id"]))
        return menu

    def menu(self, at):
        self.fill_menu(self.moons.window._menu(self)).popup(at)


class HiddenMoons(QWidget):
    """The start page's part with them in it."""

    def __init__(self, moons, away):
        super().__init__()
        self.moons = moons
        grid = QGridLayout(self)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(GAP)
        grid.setVerticalSpacing(6)
        head = QHBoxLayout()
        title = QLabel("HIDDEN MOONS")
        title.setObjectName("StartHeading")
        head.addWidget(title, 1)
        self.away = away
        self.rest = self._link("", self._show_rest)
        head.addWidget(self.rest)
        self.all = self._link("Show All", lambda: moons.set_hidden(False))
        head.addWidget(self.all)
        self.new = self._link("New…", lambda: moons.window.feature("moons").open_panel())
        self.new.setAccessibleName("New Moon")
        head.addWidget(self.new)
        grid.addLayout(head, 0, 0, 1, SHOWN + 1)
        self.cards = [MoonCard(moons, moon, moons.live_one(moon)) for moon in away[:SHOWN]]
        for i, card in enumerate(self.cards):
            grid.addWidget(card, 1, i)
        grid.setColumnStretch(SHOWN, 1)
        self._show(SHOWN)

    def _show(self, most):
        """As many cards as there's room for: the others are under More."""
        for i, card in enumerate(self.cards):
            card.setVisible(i < most)
        self.away_rest = self.away[min(most, SHOWN):]
        self.rest.setText(f"{len(self.away_rest)} More")
        self.rest.setVisible(bool(self.away_rest))
        self.all.setVisible(len(self.away) > 1 and not (self.away_rest and self.width() < ROOM_FOR_ALL))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._show(max((self.width() + GAP) // (PICTURE.width() + GAP), 1))

    # (its size doesn't go by the cards that are out: it'd never be given the room for more)

    def sizeHint(self):
        wide = len(self.cards) * (PICTURE.width() + GAP) - GAP
        return QSize(max(wide, super().sizeHint().width()), super().sizeHint().height())

    def minimumSizeHint(self):
        return QSize(PICTURE.width(), super().minimumSizeHint().height())

    @staticmethod
    def _link(text, slot):
        button = QPushButton(text)
        button.setObjectName("StartLink")
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.clicked.connect(slot)
        return button

    def _show_rest(self):
        menu = self.moons.window._menu(self)
        if self.all.isHidden():
            menu.addAction("Show All Moons", lambda: self.moons.set_hidden(False))
            menu.addSeparator()
        for moon in self.away_rest:
            menu.addAction(" · ".join(filter(None, (called(moon), about(moon))))[:60].replace("&", "&&"),
                           lambda key=moon["id"]: self.moons.show_one(key))
        menu.popup(self.rest.mapToGlobal(QPoint(0, self.rest.height() + 2)))

    def showEvent(self, event):
        super().showEvent(event)
        self.moons.start_live([card.moon["id"] for card in self.cards])

    def hideEvent(self, event):
        super().hideEvent(event)
        moons = self.moons
        QTimer.singleShot(STOP_AFTER_MS, lambda: sip.isdeleted(moons) or moons.stop_live())
