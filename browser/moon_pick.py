# Picking the piece of a page to make a Moon of (moons.py's "Make a Moon").
#
# Pointing at the page outlines what a click would take, with its size. A click holds that piece: the rest of the page
# goes dim, and a card beside it (PickCard) shows the Moon it'd make, with Smaller, Bigger and Make Moon. Clicking
# somewhere else holds that instead; clicking the piece again (so, a double-click), Return or Make Moon makes it.
# ↑ and ↓ are Bigger and Smaller, Esc lets go of the piece and then stops.
#
# The outline is the page's own (PICK, in a world of its own, answering with a word the page can't know). The card isn't:
# it's Eclipse's, over the page's view, so no page can restyle it or press its buttons, and it isn't in the picture.

import json

import qtawesome as qta
from PyQt6 import sip
from PyQt6.QtCore import QPoint, QRect, QRectF, QSize, Qt, QTimer
from PyQt6.QtGui import QColor, QPainter, QPainterPath, QPixmap
from PyQt6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout

from .moon_kinds import PagePiece

PICKED, PICK_OVER, PICK_HELD = "ECLIPSE_MOON:", "ECLIPSE_MOON_OVER", "ECLIPSE_MOON_HELD:"
PREVIEW = QSize(440, 210)  # (at most: a bigger Moon is shown smaller)
DRAWN_MS = 140  # (till the page has drawn itself dimmed)
GAP = 14

DESCRIBE = r"""
  const unique = (s) => { try { return document.querySelectorAll(s).length === 1; } catch (e) { return false; } };
  const steady = (id) => id && !/\d{3,}/.test(id) && unique('#' + CSS.escape(id));
  const path = (el, classes) => {
    const parts = [];
    for (let node = el; node && node !== document.body && node.parentElement; node = node.parentElement) {
      if (steady(node.id)) { parts.unshift('#' + CSS.escape(node.id)); break; }
      let part = node.tagName.toLowerCase();
      const same = [...node.parentElement.children].filter((c) => c.tagName === node.tagName);
      const named = classes ? [...node.classList].filter((c) => !/\d{3,}|^(is|has)-/.test(c)).slice(0, 2) : [];
      if (named.length) part += named.map((c) => '.' + CSS.escape(c)).join('');
      else if (same.length > 1) part += `:nth-of-type(${same.indexOf(node) + 1})`;
      parts.unshift(part);
      if (classes && unique(parts.join(' > '))) break;
    }
    return parts.join(' > ');
  };
  const label = (el) => {
    for (const name of ['data-testid', 'aria-label', 'name', 'itemprop'])
      if (el.getAttribute(name)) return [name, el.getAttribute(name).slice(0, 200)];
    return null;
  };
"""

PICK = r"""
(() => {
  window.__eclipseMoon?.();
  const TOKEN = '__TOKEN__', FONT = '600 12px -apple-system,system-ui,sans-serif';
""" + DESCRIBE + r"""
  const made = (css) => {
    const el = document.createElement('div');
    el.style.cssText = 'all:initial;position:fixed;pointer-events:none;z-index:2147483647;box-sizing:content-box;' + css;
    return el;
  };
  const box = made('border:2px solid #8b7cf6;display:none'), size = made('display:none;background:#8b7cf6;color:#fff;' +
    'padding:2px 7px;border-radius:6px;font:' + FONT), banner = made('top:12px;left:50%;transform:translateX(-50%);' +
    'background:#18181b;color:#fff;font:' + FONT + ';font-size:13px;padding:8px 14px;border-radius:999px;' +
    'box-shadow:0 6px 24px rgba(0,0,0,.3);white-space:nowrap');
  banner.textContent = __ASKS__;
  // (what's in a frame can't be heard from out here: the frame itself is what's pointed at)
  const style = document.createElement('style');
  style.textContent = '* { cursor: crosshair !important } iframe { pointer-events: none !important }';
  document.documentElement.append(style, box, size, banner);
  let at = null, held = false, leaf = null, later = 0, last = [-1e9, 0, 0], where = '';
  // (at: the piece, and where it is among the page's; leaf: what was pointed at, in it)
  const can = (el) => !!el && el.nodeType === 1 && el !== document.documentElement && el !== document.body;
  const wider = (a, b) => {  // (a is the bigger, and by enough to tell)
    const p = a.getBoundingClientRect(), q = b.getBoundingClientRect();
    if (p.width < q.width - 6 || p.height < q.height - 6) return false;  // (what's in it sticks out of it)
    const differ = (one, other) => Math.abs(one - other) > Math.max(6, 0.05 * Math.max(one, other));
    return differ(p.width, q.width) || differ(p.height, q.height);
  };
  const fair = (el) => { const r = el.getBoundingClientRect(); return r.width >= 24 && r.height >= 12; };
  // The next one out, and in, that would look any different (a page is full of boxes the same size in each other)
  const bigger = () => {
    for (let el = at.parentElement; can(el); el = el.parentElement) if (fair(el) && wider(el, at)) return el;
    return null;
  };
  const smaller = () => {
    let found = null;
    if (leaf && at.contains(leaf))
      for (let el = leaf; el !== at; el = el.parentElement) if (fair(el) && wider(at, el)) found = el;
    return found;
  };
  const rect = () => { const r = at.getBoundingClientRect(); return [r.left, r.top, r.width, r.height]; };
  // (a page that draws itself again takes the piece away from under this: what's in its place now, if there's one)
  const gone = () => {
    if (!at || at.isConnected) return false;
    let now = null;
    try { now = where && document.querySelector(where); } catch (e) {}
    leaf = null;
    if (now && now.tagName === at.tagName && fair(now)) at = now;
    else { at = null; held = false; }
    return true;
  };
  const show = () => {
    if (gone()) tell();
    for (const el of [box, size]) el.style.display = at ? 'block' : 'none';
    banner.style.display = held ? 'none' : 'block';
    if (!at) return;
    const [left, top, width, height] = rect();
    // (held, it's clear inside, as that's pictured, and dark outside)
    Object.assign(box.style, {left: left - 3 + 'px', top: top - 3 + 'px', width: width + 2 + 'px', height: height + 2 + 'px',
      borderRadius: held ? '3px' : '8px', background: held ? 'transparent' : 'rgba(139,124,246,.16)',
      boxShadow: held ? '0 0 0 200vmax rgba(0,0,0,.5)' : '0 0 0 1px rgba(255,255,255,.5)'});
    size.textContent = `${Math.round(width)} × ${Math.round(height)}`;
    const above = top > 26;
    Object.assign(size.style, {display: held ? 'none' : 'block', left: Math.max(left - 3, 4) + 'px',
      top: (above ? top - 25 : Math.min(top + height + 6, innerHeight - 24)) + 'px'});
  };
  const tell = () => console.log('__HELD__' + TOKEN + JSON.stringify(
    held ? {rect: rect(), view: [innerWidth, innerHeight], bigger: !!bigger(), smaller: !!smaller()} : {}));
  const hold = (el) => {
    at = el; held = !!el; where = el ? path(el, false) : '';
    if (el) {  // (all of it in sight, if it fits, to be pictured)
      const [, top, , height] = rect();
      if ((top < 0 || top + height > innerHeight) && height < innerHeight)
        el.scrollIntoView({block: 'center', inline: 'nearest', behavior: 'instant'});
    }
    show(); tell();
  };
  const pointed = (e) => {
    let el = e.target;
    if (el?.nodeType !== 1) return null;
    leaf = el;
    for (const frame of el.querySelectorAll('iframe')) {
      const r = frame.getBoundingClientRect();
      if (e.clientX >= r.left && e.clientX < r.right && e.clientY >= r.top && e.clientY < r.bottom && fair(frame))
        return leaf = frame;
    }
    // (a word or an icon by itself is too small to be worth much: what it's in)
    while (can(el) && can(el.parentElement)) {
      const r = el.getBoundingClientRect();
      if (r.width >= 40 && r.height >= 16 &&
          (el.matches('img, video, canvas, svg, button') || getComputedStyle(el).display !== 'inline')) break;
      el = el.parentElement;
    }
    return can(el) ? el : null;
  };
  const over = (e) => {
    if (held) return;
    const el = pointed(e);
    if (el && el !== at) { at = el; show(); }
  };
  const moved = () => {  // (scrolled, or another size)
    show();
    if (held) { clearTimeout(later); later = setTimeout(() => held && tell(), 120); }
  };
  const look = setInterval(() => at && !at.isConnected && show(), 300);
  const stop = () => {
    clearTimeout(later); clearInterval(look);
    removeEventListener('mousemove', over, true); removeEventListener('scroll', moved, true);
    removeEventListener('resize', moved, true); removeEventListener('keydown', key, true);
    for (const kind of KINDS) removeEventListener(kind, swallow, true);
    removeEventListener('click', click, true);
    for (const el of [box, size, banner, style]) el.remove();
    delete window.__eclipseMoon;
  };
  const KINDS = ['mousedown', 'mouseup', 'pointerdown', 'pointerup', 'dblclick'];
  const swallow = (e) => { e.preventDefault(); e.stopImmediatePropagation(); };
  const make = () => {
    if (gone()) { show(); tell(); }
    if (!at) return;
    const el = at, found = {
      selector: path(el, false), classes: path(el, true), tag: el.tagName, label: label(el),
      media: el.matches('video, audio') || !!el.querySelector('video, audio'),
      frames: el.matches('iframe') || !!el.querySelector('iframe'),
      text: (el.innerText || '').trim().slice(0, 40), view: [innerWidth, innerHeight], rect: rect()};
    stop();
    console.log('__PICKED__' + TOKEN + JSON.stringify(found));
  };
  const over_and_out = () => { stop(); console.log('__OVER__' + TOKEN); };
  const step = (next) => { if (gone()) show(); if (at) { const el = next(); hold(el || at); } };
  const click = (e) => {
    swallow(e);
    // (the second of a double-click is for the same piece, which may have been scrolled from under it)
    const again = held && e.timeStamp - last[0] < 500 && Math.hypot(e.clientX - last[1], e.clientY - last[2]) < 6;
    const el = pointed(e);
    if (again || held && el && at.contains(leaf)) return make();
    last = [e.timeStamp, e.clientX, e.clientY];
    if (el) hold(el);
  };
  const key = (e) => {
    if (e.key === 'Escape') { swallow(e); held ? hold(null) : over_and_out(); }
    if (e.key === 'Enter' && at) { swallow(e); make(); }
    if (e.key === 'ArrowUp' && at) { swallow(e); step(bigger); }
    if (e.key === 'ArrowDown' && at) { swallow(e); step(smaller); }
  };
  addEventListener('mousemove', over, true); addEventListener('scroll', moved, true); addEventListener('resize', moved, true);
  addEventListener('keydown', key, true); addEventListener('click', click, true);
  for (const kind of KINDS) addEventListener(kind, swallow, true);
  window.__eclipseMoon = Object.assign(stop, {make, bigger: () => step(bigger), smaller: () => step(smaller),
                                              cancel: over_and_out});
})();
"""


def pick_script(token: str, name="") -> str:
    """`name`: the Moon it's for, if there's one already."""
    asks = f"Click where {name[:40]} should be now · Esc to stop" if name else \
        "Click a piece of the page to see it as a Moon · Esc to stop"
    return PICK.replace("__ASKS__", json.dumps(asks)).replace("__TOKEN__", token).replace("__PICKED__", PICKED).replace("__OVER__", PICK_OVER) \
        .replace("__HELD__", PICK_HELD)


def picked_piece(message: str, url: str, profile: str, zoom: float) -> tuple[dict | None, QRect]:
    """What the page said was clicked: (a PagePiece's `what`, where it is in the view), or (None, …)."""
    try:
        found = json.loads(message)
        left, top, width, height = (float(n) for n in found["rect"])
    except (ValueError, TypeError, KeyError):
        return None, QRect()
    what = PagePiece.clean({**found, "url": url, "profile": profile, "size": [width, height]})
    return what, QRect(round(left * zoom), round(top * zoom), round(width * zoom), round(height * zoom))


def held_piece(message: str, zoom: float) -> tuple[QRect, bool, bool] | None:
    """What the page said is held: (where it is in the view, whether there's a bigger one, and a smaller), or None."""
    try:
        said = json.loads(message)
        left, top, width, height = (min(max(float(n), -1e6), 1e6) * zoom for n in said["rect"])
        return QRect(round(left), round(top), max(round(width), 1), max(round(height), 1)), \
            said.get("bigger") is True, said.get("smaller") is True
    except (ValueError, TypeError, KeyError, AttributeError):
        return None


STYLE = """
#PickCard { background: #1c1c1f; border: 1px solid rgba(255, 255, 255, 40); border-radius: 14px; }
#PickCard QLabel { color: #c9c9d1; font-size: 12px; background: transparent; border: none; }
#PickCard #PickName { color: white; font-size: 13px; font-weight: 600; }
#PickCard QPushButton { background: rgba(255, 255, 255, 26); color: white; border: none; border-radius: 8px;
                        padding: 6px 11px; font-size: 12px; font-weight: 600; }
#PickCard QPushButton:hover { background: rgba(255, 255, 255, 46); }
#PickCard QPushButton:disabled { color: rgba(255, 255, 255, 80); background: rgba(255, 255, 255, 12); }
#PickCard QPushButton#PickMake { background: #7c6cf0; }
#PickCard QPushButton#PickMake:hover { background: #8b7cf6; }
"""


class PickCard(QFrame):
    """Beside the piece that's held: the Moon it'd make, and what to do about it. `size_of(QSize) -> QSize`: how big a
    Moon that size of piece makes."""

    def __init__(self, view, size_of, call, again=False):
        super().__init__(view)
        self.view, self.size_of = view, size_of
        self.setObjectName("PickCard")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.setStyleSheet(STYLE)
        self.setCursor(Qt.CursorShape.ArrowCursor)
        self.piece = QRect()
        column = QVBoxLayout(self)
        column.setContentsMargins(12, 12, 12, 12)
        column.setSpacing(9)
        self.picture = QLabel()
        self.picture.setAccessibleName("How the Moon will look")
        column.addWidget(self.picture, 0, Qt.AlignmentFlag.AlignHCenter)
        self.words = QLabel()
        column.addWidget(self.words, 0, Qt.AlignmentFlag.AlignHCenter)
        row = QHBoxLayout()
        row.setSpacing(6)
        self.smaller = self._button("Smaller", "ph.minus-bold", "A smaller piece (↓)", lambda: call("smaller"))
        self.bigger = self._button("Bigger", "ph.plus-bold", "A bigger piece (↑)", lambda: call("bigger"))
        self.cancel = self._button("Cancel", None, "Leave the Moon as it is (Esc)" if again else "Don't make a Moon (Esc)", lambda: call("cancel"))
        self.make = self._button("Use This Piece" if again else "Make Moon", "ph.moon-fill",
                                 "Make it (Return, or click the piece again)" if not again else
                                 "The Moon shows this from now on (Return, or click the piece again)",
                                 lambda: call("make"))
        self.make.setObjectName("PickMake")
        for button in (self.smaller, self.bigger):
            row.addWidget(button)
        row.addStretch(1)
        row.addSpacing(10)
        for button in (self.cancel, self.make):
            row.addWidget(button)
        column.addLayout(row)
        self._draw = QTimer(self, singleShot=True, interval=DRAWN_MS, timeout=self._take)
        self.hide()

    def _button(self, text, icon, tip, slot):
        button = QPushButton(text)
        if icon:
            button.setIcon(qta.icon(icon, color="white", color_disabled=QColor(255, 255, 255, 80)))
        button.setToolTip(tip)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.setFocusPolicy(Qt.FocusPolicy.NoFocus)  # (the keys go on to the page: ↑, ↓, Return, Esc)
        button.clicked.connect(slot)
        return button

    def hold(self, piece: QRect, bigger: bool, smaller: bool):
        self.piece = piece
        self.bigger.setEnabled(bigger)
        self.smaller.setEnabled(smaller)
        moon = self.size_of(piece.size())
        self.words.setText(f"As a Moon: {moon.width()} × {moon.height()}")
        shown = moon.scaled(QSize(min(PREVIEW.width(), max(self.view.width() - 60, 120)), PREVIEW.height()),
                            Qt.AspectRatioMode.KeepAspectRatio) \
            if moon.width() > PREVIEW.width() or moon.height() > PREVIEW.height() else moon
        self.picture.setFixedSize(shown.expandedTo(QSize(1, 1)))
        self.picture.setPixmap(QPixmap())
        self.layout().activate()
        self.adjustSize()
        self.move(self.spot())
        self.show()
        self.raise_()
        self._draw.start()

    def spot(self) -> QPoint:
        """Under the piece, over it, or beside it, wherever there's room; or else in the corner, over it."""
        room, it, wide, tall = self.view.rect().adjusted(8, 8, -8, -8), self.piece, self.width(), self.height()
        x = max(min(it.center().x() - wide // 2, room.right() + 1 - wide), room.left())
        y = max(min(it.center().y() - tall // 2, room.bottom() + 1 - tall), room.top())
        for at in (QPoint(x, it.bottom() + 1 + GAP), QPoint(x, it.top() - GAP - tall),
                   QPoint(it.right() + 1 + GAP, y), QPoint(it.left() - GAP - wide, y)):
            if room.contains(QRect(at, QSize(wide, tall))):
                return at
        return QPoint(max(room.right() + 1 - wide, room.left()), max(room.bottom() + 1 - tall, room.top()))

    def _take(self):
        """The piece as it is on the page (what of it is in sight), as big as the Moon."""
        drawn = self.view.focusProxy()
        if drawn is None or sip.isdeleted(drawn):
            return
        seen = self.piece.intersected(self.view.rect())
        if seen.isEmpty():
            return
        size, ratio = self.picture.size(), self.devicePixelRatioF()
        scale = size.width() / self.piece.width()
        face = QPixmap(size * ratio)
        face.setDevicePixelRatio(ratio)
        face.fill(Qt.GlobalColor.transparent)
        p = QPainter(face)
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        round_ = QPainterPath()
        round_.addRoundedRect(QRectF(0, 0, size.width(), size.height()), 9, 9)
        p.setClipPath(round_)
        at = seen.topLeft() - self.piece.topLeft()
        picture = drawn.grab(seen)
        image, rest = picture.toImage(), QColor(255, 255, 255, 18)
        if seen == self.piece:  # (a Moon's taller than a very short piece: the rest is the page's color, near enough)
            rest = image.pixelColor(image.width() // 2, image.height() - 1)
        p.fillRect(QRect(QPoint(0, 0), size), rest)
        p.drawPixmap(QRectF(at.x() * scale, at.y() * scale, seen.width() * scale, seen.height() * scale), picture,
                     QRectF(picture.rect()))
        p.end()
        self.picture.setPixmap(face)
