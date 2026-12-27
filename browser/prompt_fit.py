# The cards at the top of a page that ask something (a permission, opening another app), in whatever room the page has:
# what's asked and its buttons side by side, or the buttons under it where the page is narrow (Split View, a Little
# window, a small window), so neither is ever cut off.

import re

from PyQt6.QtCore import QObject, QPoint, Qt
from PyQt6.QtWidgets import QBoxLayout, QFrame, QLabel

from . import motion

LEAST_WORDS = 220  # (the words get at least this beside the buttons: with less, the buttons go under them)
LONG_PART = 24
BREAK = "\u200b"  # (takes no room, and a line can break there)


def breakable(host: str) -> str:
    """A site's name that can go onto a second line, all of it seen: after a dot, or within a very long part (a label
    only breaks a line at a space, and the end of the name, what says whose it is, was cut off)."""
    if len(host) <= LONG_PART:
        return host
    parts = [BREAK.join(p[i:i + LONG_PART] for i in range(0, len(p), LONG_PART)) for p in host.split(".")]
    return ("." + BREAK).join(parts)


def foldable(text: str) -> str:
    """Words for a label, where a very long one (a file's name, an address) can go onto another line: a label only breaks
    at a space, so it was cut off, or made the page wider than its window. (Not for a label whose text can be selected: what's
    copied would have these in it.)"""
    return re.sub(r"[!-~]{21,}", lambda word: BREAK.join(re.findall(".{1,6}", word[0])), text)


def selectable(label: QLabel):
    """Its text can be selected, and copied as it is; a very long word in it doesn't widen the page."""
    label.setText(label.text().replace(BREAK, ""))
    label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    label.setMinimumWidth(1)


def rows(card: QFrame, words, buttons) -> QBoxLayout:
    """The card's layout: `words` (a layout) and `buttons` (another)."""
    both = QBoxLayout(QBoxLayout.Direction.LeftToRight, card)
    both.setContentsMargins(12, 8, 8, 8)
    both.setSpacing(10)
    both.addLayout(words, 1)
    both.addLayout(buttons)
    both.setAlignment(buttons, Qt.AlignmentFlag.AlignRight)
    return both


def fit(card: QFrame, words, buttons, icon, width: int):
    """`card`, this wide, and as tall as that makes it."""
    both = card.layout()
    beside = width - buttons.sizeHint().width() - icon.sizeHint().width() - words.spacing() - both.spacing() - 20
    both.setDirection(QBoxLayout.Direction.LeftToRight if beside >= LEAST_WORDS else QBoxLayout.Direction.TopToBottom)
    card.setFixedWidth(width)
    # (adjustSize() guesses a wrapped label's height wrong: the layout knows, at this width)
    card.ensurePolished()  # (its border, which its look gives it, is counted: totalHeightForWidth)
    both.invalidate()
    card.setFixedHeight(max(both.totalHeightForWidth(width), both.totalMinimumSize().height()) if both.hasHeightForWidth()
                        else both.totalSizeHint().height())


TOP, GAP = 12, 8


def clear(host, left: int = 0, width: int | None = None) -> tuple[int, int]:
    """The part of `host` (or of `width` of it from `left`: a Split View pane) that the sidebar out over the page
    doesn't cover: where it starts, and how wide it is. macOS draws the sidebar over any card."""
    width = host.width() if width is None else width
    covered = getattr(host, "covered", None)
    if covered is None:
        return left, width  # (a Little window: no sidebar there)
    on_left, on_right = covered()
    start, end = max(left, on_left), min(left + width, host.width() - on_right)
    return (start, end - start) if end > start else (left, width)  # (a pane wholly under it)


def beside_sidebar(host):
    """The sidebar came out over `host`, or went: its cards move with it."""
    for card in host.findChildren(QFrame, "PermissionPrompt", Qt.FindChildOption.FindDirectChildrenOnly):
        if not card.isHidden():
            card.place()


def _bar(host):
    """The find bar over `host`: the main window's page area has one, a Little window's card its own."""
    for owner in (host, host.window()):
        bar = getattr(owner, "find_bar", None)
        if bar is not None and bar.parentWidget() is host:
            return bar
    return None


def below_find(host, left: int, width: int, top: int = TOP) -> int:
    """How far down `host` (the page area) a card `width` wide goes: under the find bar while that's open and in its
    way (it covered Allow and Don't Allow)."""
    bar = _bar(host)
    if bar is None or bar.isHidden() or getattr(bar, "_closing", False):
        return top
    if left >= bar.x() + bar.width() + GAP or left + width + GAP <= bar.x():
        return top
    return max(top, bar.TOP + bar.height() + GAP)


def put(card, to: QPoint, glide=True):
    """`card` moved to `to`: gliding when it's only further up or down (the find bar came or went, or a card above
    it), at once when the window's another size."""
    mover = getattr(card, "mover", None)  # (an owner of its own: the card's is fading it in, maybe still)
    if mover is None:
        mover = card.mover = QObject(card)
    start = card.pos()
    if getattr(mover, "to", None) == to and start.x() == to.x() and glide:
        return  # (there, or on its way)
    motion.stop(mover)
    mover.to = QPoint(to)
    if not glide or not card.isVisible() or start.x() != to.x() or start == to:
        card.move(to)
        return
    motion.animate(mover, start.y(), to.y(), lambda y: card.move(to.x(), round(y)), motion.NORMAL)


def make_way(card, host):
    """Placed again as `host`'s find bar comes, goes or grows."""
    bar = _bar(host)
    if bar is not None:
        bar.room_changed.connect(card.place)
