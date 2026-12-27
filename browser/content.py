# The right-hand side of the window: the rounded "card" that holds the web
# pages, plus the small floating overlays Arc draws on top of it.

import re

import qtawesome as qta
from PyQt6 import sip
from PyQt6.QtCore import QEasingCurve, QEvent, QPoint, QPointF, QRectF, Qt, QTimer, QUrl, QVariantAnimation, pyqtSignal
from PyQt6.QtGui import QColor, QImage, QPainter, QPainterPath, QPixmap, QTextDocument
from PyQt6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest
from PyQt6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QLineEdit, QPushButton, QStackedWidget, QTextBrowser,
                             QToolButton, QVBoxLayout, QWidget)

from . import macos, motion, prompt_fit, shortcuts
from .floating_sidebar import MARGIN, cut_out
from .models import display_host
from .theme import LOADING_HEIGHT

RADIUS = 10
ANSWER_MAX_HEIGHT = 340


class Corner(QWidget):
    """Paints the window background over one corner of the page so it looks rounded.

    Web content can't be clipped with a stylesheet border-radius, so instead each
    corner gets a tiny overlay painted with the same gradient as the window.
    """

    def __init__(self, browser, which, parent):
        super().__init__(parent)
        self.browser = browser
        self.which = which  # "tl", "tr", "bl", "br"
        self.setFixedSize(RADIUS, RADIUS)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

    def paintEvent(self, event):
        window = self.window()
        offset = self.mapTo(window, QPointF(0, 0))
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        path = QPainterPath()
        path.addRect(QRectF(0, 0, RADIUS, RADIUS))
        cx = 0 if self.which[1] == "r" else RADIUS
        cy = 0 if self.which[0] == "b" else RADIUS
        circle = QPainterPath()
        circle.addEllipse(QPointF(cx, cy), RADIUS, RADIUS)
        corner = path.subtracted(circle)
        # (the Spaces' scroll's colors, while it shows them: the window's own otherwise)
        backdrop = getattr(getattr(getattr(self.browser, "sidebar", None), "native", None), "_space_backdrop", None)
        if backdrop is not None and backdrop.isVisible() and backdrop.themes is not None:
            before, after = backdrop.themes
            before.paint(p, corner, window.width(), window.height(), offset.x(), offset.y())
            if backdrop.mix > 0:
                p.setOpacity(backdrop.mix)
                after.paint(p, corner, window.width(), window.height(), offset.x(), offset.y())
            p.setOpacity(1)
            self._joined(p, after if backdrop.mix > 0.5 else before, corner, offset)
            return
        self.browser.theme.paint(p, corner, window.width(), window.height(), offset.x(), offset.y())
        self._joined(p, self.browser.theme, corner, offset)

    def _joined(self, p, theme, corner, offset):
        """The top bar's part over the page goes on behind its top corners."""
        if self.which[0] == "t" and self.window() is self.browser and \
                (top_bar := self.browser.feature("top_bar")) is not None:
            top_bar.paint_panel(p, theme, offset.x(), offset.y(), corner)


def _open_answer_link(browser, view, url):
    """A link in an answer: a web page only (the answer can be shaped by page text: a file:// link to your files,
    say), opened as a tab you can see, the command bar it's in closed."""
    if url.scheme() not in ("http", "https"):
        return
    bar = view.parentWidget()
    while bar is not None and not hasattr(bar, "close_bar"):
        bar = bar.parentWidget()
    if bar is not None:
        bar.close_bar()
    browser.open_url(url.toString())


def answer_browser(browser, margin=12) -> QTextBrowser:
    # Markdown view for Claude's answers; links open as new tabs
    view = QTextBrowser()
    view.document().setDocumentMargin(margin)
    view.setObjectName("Answer")
    view.setOpenLinks(False)
    view.setFrameShape(QFrame.Shape.NoFrame)
    view.anchorClicked.connect(lambda url: _open_answer_link(browser, view, url))
    view.hide()
    return view


def draw_answer(view, text: str):
    """An answer (Markdown) in a text view. Its tags are words, never HTML: "use the <section> tag" lost the tag and
    all of the answer after it."""
    # (but for a line break in a table's cell, which Markdown has no other way to write)
    text = "\n".join(re.sub(r"\s*<br\s*/?>\s*", " ", line, flags=re.I) if line.lstrip().startswith("|") else line
                     for line in text.split("\n"))
    how = QTextDocument.MarkdownFeature
    view.document().setMarkdown(text, how.MarkdownDialectGitHub | how.MarkdownNoHTML)


def fit_answer(view, width, text, max_height=ANSWER_MAX_HEIGHT):
    # `width` is the view's full width: it has no frame or padding, only the document margin
    draw_answer(view, text)
    view.document().setTextWidth(width)
    view.setFixedHeight(min(int(view.document().size().height()) + 4, max_height))
    view.show()
    if view.viewport().width() < width:  # (a little narrower inside what holds it: a scroll bar came along the foot)
        view.document().setTextWidth(view.viewport().width())


class FindBar(QFrame):
    """⌘F. Plain text finds on the page; a question + Return asks Claude about the page (Arc's "Ask on Page")."""
    room_changed = pyqtSignal()  # (it came, went or grew: what else is at the top of the page goes under it, or back)

    def __init__(self, browser, parent):
        super().__init__(parent)
        self.browser = browser
        self.request = None
        self._ask_id = 0
        self.asking = False  # (opened to ask: whatever's typed is a question, not something to find)
        self._missed = False  # (what's typed wasn't on the page: looked for again once it's all there)
        self.turns: list[list[str]] = []  # (asking: the conversation about this page, [question, answer] each)
        self.setObjectName("FindBar")
        self.setFixedWidth(340)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        row = QHBoxLayout()
        row.setContentsMargins(12, 6, 8, 6)
        row.setSpacing(2)
        self.input = QLineEdit()
        self.input.setPlaceholderText("Find, or ask a question…")
        self.input.textChanged.connect(self._on_text)
        self.input.returnPressed.connect(self._on_return)
        self.input.installEventFilter(self)
        self.count = QLabel("")
        self.ask_hint = QLabel("↩ Ask Claude")
        self.ask_hint.hide()
        self.prev_btn = self._button("ph.caret-up", lambda: self.find(backward=True), "Previous Match")
        self.next_btn = self._button("ph.caret-down", lambda: self.find(), "Next Match")
        self.close_btn = self._button("ph.x", self.close_bar, "Close Find")
        row.addWidget(self.input, 1)
        row.addWidget(self.ask_hint)
        row.addWidget(self.count)
        for btn in (self.prev_btn, self.next_btn, self.close_btn):
            row.addWidget(btn)
        outer.addLayout(row)
        self.answer = answer_browser(browser)
        outer.addWidget(self.answer)
        self.hide()

    def _button(self, icon, slot, name=""):
        btn = QToolButton()
        # (an icon alone says nothing to VoiceOver: "button, button, button")
        btn.setAccessibleName(name)
        btn.setToolTip(name)
        btn.setObjectName("IconButton")
        btn.setFixedSize(24, 24)
        btn.setProperty("icon_name", icon)
        btn.clicked.connect(slot)
        return btn

    TOP = 12  # where it sits, below the page's top edge

    FIND_HINT, ASK_HINT = "Find, or ask a question…", "Ask about this page…"
    MORE_HINT = "Ask a follow-up…"

    def forget(self):
        """Another page: the conversation was about the last one, and so was the count."""
        self.turns = []
        self.count.setText("")
        if self.asking:
            self._cancel()
            self.answer.hide()
            self.adjustSize()
            self.input.setPlaceholderText(self.ASK_HINT)

    def open(self, asking=False):
        if asking != self.asking:
            self.asking = asking
            self._cancel()
            self.answer.hide()
            self.adjustSize()
        if asking and self.turns and self.answer.isHidden():  # (back to it: where it was)
            self.input.clear()
            self._show_answer("")
        self.input.setPlaceholderText((self.MORE_HINT if self.turns else self.ASK_HINT) if asking else
                                      self.FIND_HINT)
        for btn in (self.prev_btn, self.next_btn):
            btn.setVisible(not asking)
        for btn in (self.prev_btn, self.next_btn, self.close_btn):
            btn.setIcon(qta.icon(btn.property("icon_name"), color=self.browser.theme.panel_text))
        if not self.isVisible() or getattr(self, "_closing", False):
            # It slides down into place from just above the page
            self._closing = False
            if not self.isVisible():
                self.adjustSize()
                self.move(self.x(), -self.height())
            motion.animate(self, self.y(), self.TOP, lambda y: self.move(self.x(), round(y)), motion.NORMAL + 40,
                           easing=motion.spring())
        self.show()
        self.raise_()
        self.room_changed.emit()
        self.input.setFocus()
        self.input.selectAll()
        self._on_text()

    def close_bar(self):
        self._cancel()
        self.browser.find_in_page("")
        self._closing = True
        # (the page has the keys again: left in the bar sliding away, Space or the arrows searched again, and after,
        # wherever Qt put the focus)
        self.input.clearFocus()
        self.browser.focus_current()

        def gone():
            if self._closing:
                self._closing = False
                self.answer.hide()
                self.hide()
        motion.animate(self, self.y(), -self.height() - 4, lambda y: self.move(self.x(), round(y)), motion.FAST, gone)
        self.count.setText("")
        self.room_changed.emit()

    def dismiss(self):
        """Gone at once, for the page you're leaving: its highlights cleared, and Ask on Page's answer (and the
        request still writing it) with it. Only hidden, the answer came back on the next page's find bar, still
        being written."""
        if not self.isVisible():
            return
        self._cancel()
        self.browser.find_in_page("")
        self._closing = False
        self.answer.hide()
        self.count.setText("")
        self.hide()
        self.room_changed.emit()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self.isVisible() and event.size().height() != event.oldSize().height():
            self.room_changed.emit()

    def find(self, backward=False):
        self.browser.find_in_page("" if self.asking else self.input.text(), backward)

    def show_result(self, active, total):
        """(None says so in words: "0/0" was all there was to say a word isn't on the page.)"""
        looking = self.input.text() and not self.asking and not self.ask_hint.isVisible()
        self._missed = bool(looking) and not total
        self.count.setText("" if not looking else f"{active}/{total}" if total else "No matches")

    def page_loaded(self):
        """The page is all there: a word typed before it was gets looked for again ("No matches" stayed up, over a page
        with the word on it). One that was found isn't: that would go on to the next."""
        if self._missed and self.isVisible() and not getattr(self, "_closing", False):
            self._missed = False
            self.find()

    def _is_question(self):
        claude = self.browser.feature("claude")  # (Ask on Page: a question asks Claude about the page)
        if claude is None:
            return False
        return bool(self.input.text().strip()) if self.asking else claude.is_question(self.input.text())

    def _on_text(self):
        self.ask_hint.setVisible(self._is_question())
        if self.ask_hint.isVisible():
            self.count.setText("")
        self.find()

    def eventFilter(self, watched, event):
        if watched is self.input and event.type() == QEvent.Type.KeyPress \
                and event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) \
                and event.modifiers() & Qt.KeyboardModifier.ShiftModifier:
            # (⇧↩: the previous match, before the field's own Return, which went forward first: the two cancelled
            # out, and a question was sent to Claude)
            self.find(backward=True)
            return True
        return super().eventFilter(watched, event)

    def _on_return(self):
        if self._is_question():
            self.ask()
        else:
            self.find()

    # --- Ask on Page ---------------------------------------------------------------

    def ask(self):
        self._cancel()
        self._ask_id += 1
        ask_id = self._ask_id
        question, claude = self.input.text().strip(), self.browser.feature("claude")
        if self.asking:
            earlier = [list(turn) for turn in self.turns]
            self.turns.append([question, ""])
            self.input.clear()
            self.input.setPlaceholderText(self.MORE_HINT)
            self._show_answer("")
            claude.ask_page(question, lambda req: self._attach(req, ask_id), turns=earlier)
            return
        self._show_answer("*Reading the page…*")
        claude.ask_page(question, lambda req: self._attach(req, ask_id))

    def _attach(self, request, ask_id):
        if ask_id != self._ask_id or not self.isVisible():
            request.cancel()
            return
        self.request = request
        # (only while it's the one asked last: a stopped one's last words aren't the next question's answer)
        request.partial.connect(lambda text: self.request is request and self._show_answer(text))
        request.finished.connect(lambda text: self.request is request and self._show_answer(text))
        request.failed.connect(lambda msg: self.request is request and self._failed(msg))

    def _failed(self, msg):
        self._show_answer(f"**Couldn't ask Claude:** {msg}")
        if self.asking and self.turns:
            self.turns[-1].append("failed")  # (shown, but no part of the conversation: _cancel)

    def _cancel(self):
        self._ask_id += 1
        if self.request is not None:
            self.request.cancel()
            self.request = None
        self.turns = [turn for turn in self.turns if turn[1] and len(turn) == 2]  # (never answered: it goes)

    def _show_answer(self, text):
        if self.asking:
            if text and self.turns:
                self.turns[-1][1] = text
            text = self.browser.feature("claude").conversation(self.turns)
        room = self.parentWidget().height() - self.TOP * 2 - 44  # (a small Little window: its foot stays in sight)
        fit_answer(self.answer, self.width(), text, max(min(ANSWER_MAX_HEIGHT, room), 80))
        if self.asking:  # (the newest at the foot)
            self.answer.verticalScrollBar().setValue(self.answer.verticalScrollBar().maximum())
        self.adjustSize()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:
            self.close_bar()
        elif event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and event.modifiers() & Qt.KeyboardModifier.ShiftModifier:
            self.find(backward=True)
        else:
            super().keyPressEvent(event)


TOAST_ACTION_MS = 8000  # (a toast with a button, Undo say: time to read it and decide; held while you're on it)
SLOW_LOAD_MS = 2500  # (a page still loading after this long gets the sweeping highlight)
LOADING_INSET = 10  # the loading bar in the top bar's address: in from each end
SWEEP_MS = 1300
PREVIEW_IMAGE_BYTES = 3_000_000  # (a page's preview picture: anything bigger isn't one)
PREVIEW_IMAGE_HEIGHT = 170


class PreviewCard(QFrame):
    """Hover a link and tap Shift: a floating summary of the linked page (Arc's "5-second previews"), with the
    picture the page offers for link previews at the top, if it has one (as Arc's hover cards show)."""

    def __init__(self, browser, parent):
        super().__init__(parent)
        self.browser = browser
        self.url = ""
        self.setObjectName("PreviewCard")
        self.setFixedWidth(380)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip("Click to open in a new tab")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(4)
        self.host = QLabel()
        self.host.setObjectName("PreviewHost")
        self.title = QLabel()
        self.title.setObjectName("PreviewTitle")
        self.summary = QLabel()
        self.summary.setObjectName("PreviewSummary")
        for label in (self.title, self.summary):
            label.setWordWrap(True)
            label.setTextFormat(Qt.TextFormat.PlainText)
        self.image = QLabel()
        self.image.setObjectName("PreviewImage")
        self.image.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.image.hide()
        layout.addWidget(self.image)
        layout.addWidget(self.host)
        layout.addWidget(self.title)
        layout.addWidget(self.summary)
        self._network = None
        self._image_reply = None
        self._hide_timer = QTimer(self, singleShot=True, interval=400, timeout=self._maybe_hide)
        self.hide()

    def show_for(self, url):
        self.url = url
        self._hide_timer.stop()
        self.host.setText(f"✦  Preview · {display_host(url)}")
        self.set_image("")
        self.set_content("Loading…", "")
        self.show()
        self.raise_()

    def set_content(self, title=None, summary=None):
        if title is not None:
            self.title.setText(title)
        if summary is not None:
            self.summary.setText(summary)
            self.summary.setVisible(bool(summary))
        self.reposition()

    def set_image(self, src: str):
        """The page's preview picture (an http(s) address), fetched and shown at the top; "" for none."""
        if self._image_reply is not None:
            self._image_reply.abort()
            self._image_reply = None
        self.image.clear()
        self.image.hide()
        self.reposition() if self.isVisible() else None
        if not src.startswith(("https://", "http://")):
            return
        if self._network is None:
            self._network = QNetworkAccessManager(self)
        reply = self._image_reply = self._network.get(QNetworkRequest(QUrl(src)))
        url = self.url
        reply.downloadProgress.connect(lambda got, _total: got > PREVIEW_IMAGE_BYTES and reply.abort())
        reply.finished.connect(lambda: self._got_image(reply, url))

    def _got_image(self, reply, url):
        reply.deleteLater()
        if reply is self._image_reply:
            self._image_reply = None
        if reply.error() != QNetworkReply.NetworkError.NoError or url != self.url:
            return
        image = QImage.fromData(bytes(reply.readAll()))
        if image.isNull() or image.width() < 64 or image.height() < 32:
            return  # (not a picture, or a tiny icon: the card's fine without it)
        width = self.width() - self.layout().contentsMargins().left() - self.layout().contentsMargins().right()
        pixmap = QPixmap.fromImage(image).scaledToWidth(width, Qt.TransformationMode.SmoothTransformation)
        if pixmap.height() > PREVIEW_IMAGE_HEIGHT:
            pixmap = pixmap.copy(0, (pixmap.height() - PREVIEW_IMAGE_HEIGHT) // 2, width, PREVIEW_IMAGE_HEIGHT)
        self.image.setPixmap(pixmap)
        self.image.show()
        self.reposition()

    def reposition(self):
        # Word-wrapped labels need heightForWidth; adjustSize() alone under-measures them
        margins = self.layout().contentsMargins()
        inner = self.width() - margins.left() - margins.right()
        labels = [l for l in (self.image, self.host, self.title, self.summary) if not l.isHidden()]
        height = (margins.top() + margins.bottom() + self.layout().spacing() * (len(labels) - 1)
                  + sum(l.heightForWidth(inner) if l.wordWrap() else l.sizeHint().height() for l in labels))
        self.setFixedHeight(height)
        content = self.browser.content
        left = content.covered()[0] if self.parentWidget() is content else 0
        self.move(left + 12, self.parentWidget().height() - self.height() - 44)

    def keep(self):
        self._hide_timer.stop()

    def schedule_hide(self):
        if self.isVisible():
            self._hide_timer.start()

    def _maybe_hide(self):
        if not self.underMouse():
            self.dismiss()

    def dismiss(self):
        self.hide()
        self.url = ""
        self.set_image("")

    def leaveEvent(self, event):
        self.schedule_hide()

    def mousePressEvent(self, event):
        url = self.url
        self.dismiss()
        if url:
            self.browser.open_url(url)


class PageVeil(QWidget):
    """The page you've just left, held over the page area while the one you've gone to draws its first frame, then
    faded away: a page that's been out of sight takes a moment to draw again, and until it had, the page area showed
    black (or nothing), then the new page cut in. Gone after VEIL_MAX_MS whatever happens. Going to no tab (the start
    view, which draws at once), it simply fades into it."""

    def __init__(self, content, picture, view):
        super().__init__(content)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.picture, self.opacity = picture, 1.0
        self.setGeometry(content.stack.geometry())
        self._fading = False
        # Drawn by Core Animation where it can be (motion.hold_picture): painted by Qt, each frame of the fade repainted
        # the page area on the main thread as a swipe glided on and the next began. This widget's then never shown,
        # just its timing
        window = content.window()
        area = self.geometry().translated(content.mapTo(window, QPoint(0, 0)))
        self.held = motion.hold_picture(window, area, self._clear(content, cut_out(window, picture, area)), RADIUS,
                                        VEIL_MAX_MS + VEIL_FADE_MS + 500)
        if not self.held:
            self.show()
            content._raise_overlays()  # (the rounded corners stay over it)
            self.stackUnder(content.corners[0])
        drawn = view.focusProxy() if view is not None else None
        self._watched = drawn
        if drawn is not None:
            drawn.installEventFilter(self)
            QTimer.singleShot(VEIL_MAX_MS, self.fade)  # (whatever happens, never stuck over the page)
        else:
            QTimer.singleShot(VEIL_SETTLE_MS, self.fade)  # (no page to wait for: the start view's there at once)

    def _clear(self, content, picture):
        """`picture` with a hole where the toast is: held over all Qt draws, it hid "Moved to…" as you went on to that
        Space."""
        toast = content.toast
        if not toast.isVisible() or toast.parentWidget() is not content:
            return picture
        cut = QPixmap(picture.size())  # (one that can be see-through: see cut_out)
        cut.setDevicePixelRatio(picture.devicePixelRatio())
        cut.fill(Qt.GlobalColor.transparent)
        p, path = QPainter(cut), QPainterPath()
        p.drawPixmap(0, 0, picture)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        path.addRoundedRect(QRectF(toast.geometry().translated(-self.pos())), TOAST_RADIUS, TOAST_RADIUS)
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Clear)
        p.fillPath(path, Qt.GlobalColor.black)
        p.end()
        return cut

    def eventFilter(self, obj, event):
        if obj is self._watched and event.type() in (QEvent.Type.Paint, QEvent.Type.UpdateRequest):
            QTimer.singleShot(VEIL_SETTLE_MS, self.fade)  # (its first frame's on its way: a moment, then fade)
            obj.removeEventFilter(self)
            self._watched = None
        return False

    def fade(self):
        if self._fading or sip.isdeleted(self):
            return
        self._fading = True
        if self._watched is not None and not sip.isdeleted(self._watched):
            self._watched.removeEventFilter(self)
        if self.held:
            motion.fade_held(self.held, VEIL_FADE_MS)
            self.held = 0
            self.deleteLater()
            return

        def step(value):
            self.opacity = value
            self.update()
        motion.animate(self, 1.0, 0.0, step, VEIL_FADE_MS, lambda: (self.hide(), self.deleteLater()))

    def paintEvent(self, event):
        p = QPainter(self)
        p.setOpacity(self.opacity)
        p.drawPixmap(self.rect(), self.picture)
        p.end()


VEIL_SETTLE_MS = 40   # after the new page first draws, before the old one fades off it
VEIL_FADE_MS = 160
TOAST_RADIUS = 14     # (theme.py's #Toast)
VEIL_MAX_MS = 450     # the longest the old page is held there (a page still loading shows its progress then)


class ContentFrame(QFrame):
    def __init__(self, browser, parent=None):
        super().__init__(parent)
        self.browser = browser
        self.setObjectName("ContentFrame")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)

        self.stack = QStackedWidget(self)
        from .start_view import StartView
        self.empty = StartView(browser)  # (with no tab open: start_view.py)
        self.stack.addWidget(self.empty)

        # Where a page's loading shows: along the top of the page, or the foot of the address in the top bar, while
        # that's on (_place_loading)
        self.loading = QWidget(self)
        self.loading.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.loading.hide()
        self.progress = QFrame(self.loading)
        self.progress.setObjectName("ProgressBar")
        self.progress.hide()
        # A page still loading after a while: a highlight sweeps along the bar, so it's plainly still working
        # (Zen's idea), until it's done
        self.shimmer = QFrame(self.loading)
        self.shimmer.setObjectName("ProgressShimmer")
        self.shimmer.hide()
        self._slow = QTimer(self, singleShot=True, interval=SLOW_LOAD_MS, timeout=self._start_shimmer)
        self._sweep = None

        self.link_label = QLabel(self)
        self.link_label.setObjectName("LinkLabel")
        self.link_label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.link_label.hide()

        self.toast = QFrame(self)
        self.toast.setObjectName("Toast")
        toast_layout = QHBoxLayout(self.toast)
        toast_layout.setContentsMargins(16, 8, 8, 8)
        toast_layout.setSpacing(12)
        self.toast_text = QLabel()
        self.toast_text.setObjectName("ToastText")
        self.toast_text.setTextFormat(Qt.TextFormat.PlainText)  # (it often says a page's title: never as HTML)
        self.toast_button = QPushButton()  # an action to go with it, like Undo
        self.toast_button.setObjectName("ToastAction")
        self.toast_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.toast_button.clicked.connect(self._toast_action)
        toast_layout.addWidget(self.toast_text)
        toast_layout.addWidget(self.toast_button)
        self._toast_do, self._toast_says = None, ""
        self.toast.hide()
        self._toast_timer = QTimer(self, singleShot=True, interval=1800, timeout=self._hide_toast)
        # Its button waits while the pointer or the keyboard is on it (⌥⇧⌘A reaches it: prompt_keys)
        self.toast.installEventFilter(self)
        self.toast_button.installEventFilter(self)

        self.find_bar = FindBar(browser, self)
        self.preview_card = PreviewCard(browser, self)
        self.split_drop = SplitDropZone(browser, self)
        self.corners = [Corner(browser, w, self) for w in ("tl", "tr", "bl", "br")]
        self._rounded = True
        self.drawer = None  # Developer Mode's console, under the page when open

        from .split import SplitView  # split.py builds on this module's Corner
        self.split_view = SplitView(browser)
        self.stack.addWidget(self.split_view)
        self._update_chrome()  # (it starts empty: no card)

    @property
    def splitting(self) -> bool:
        return self.stack.currentWidget() is self.split_view

    def set_rounded(self, rounded):
        # Fullscreen video is edge-to-edge
        self._rounded = rounded
        self._update_chrome()

    @property
    def blank(self) -> bool:
        """Nothing open: like Arc, just the Space's background, no page card."""
        return self.stack.currentWidget() is self.empty

    def _update_chrome(self):
        # In Split View each pane is its own rounded card, so the frame itself disappears; with nothing
        # open it's a faint, rounded shade of the Space's colors
        reader = getattr(self.browser, "reader", None)  # (over all the panes, it's one card again)
        whole = not self.splitting or (reader is not None and not reader.isHidden())
        for c in self.corners:
            c.setVisible(self._rounded and whole)
        if (self.property("split") is True) != self.splitting or (self.property("blank") is True) != self.blank:
            self.setProperty("split", self.splitting)
            self.setProperty("blank", self.blank)
            self.style().unpolish(self)
            self.style().polish(self)
            if getattr(self.browser, "features", None) and (top_bar := self.browser.feature("top_bar")) is not None:
                top_bar.place_panel()  # (its part of the bar is the empty page's shade, or a page's)

    def show_view(self, view):
        if self.splitting:
            self.split_view.release(self.stack)
        if view is None:
            self.empty.refresh()
            self.stack.setCurrentWidget(self.empty)
        else:
            if self.stack.indexOf(view) < 0:
                self.stack.addWidget(view)
            self.stack.setCurrentWidget(view)
        self._after_switch()

    def show_split(self, tabs, focused):
        self.split_view.show_tabs(tabs, focused, self.stack)
        self.stack.setCurrentWidget(self.split_view)
        self._after_switch()

    def _after_switch(self):
        self.set_progress(100)
        self.link_label.hide()
        self.preview_card.dismiss()
        self._update_chrome()
        self._raise_overlays()

    def put_away(self):
        """Closing: no page on screen."""
        if self.splitting:
            self.split_view.release(self.stack)
        self.stack.setCurrentWidget(self.empty)

    def remove_view(self, view):
        self.split_view.forget(view)
        self.stack.removeWidget(view)

    def _place_loading(self):
        """In the top bar's address while there is one on screen; over the page otherwise."""
        pill = self.browser.sidebar.url_pill
        inside = getattr(self.browser, "top_bar_on", False) and pill.isVisible()
        host = pill if inside else self
        if self.loading.parentWidget() is not host:
            self.loading.setParent(host)
        if inside:  # (in from its rounded corners)
            self.loading.setGeometry(LOADING_INSET, pill.height() - LOADING_HEIGHT,
                                     max(pill.width() - 2 * LOADING_INSET, 1), LOADING_HEIGHT)
        else:
            self.loading.setGeometry(0, 0, self.width(), LOADING_HEIGHT)
        self.loading.show()
        self.loading.raise_()

    def set_progress(self, value):
        if value >= 100:
            self.progress.hide()
            self.loading.hide()
            self._stop_shimmer()
            return
        if self.progress.isHidden():  # (a load just started)
            self._slow.start()
        self._place_loading()
        self.progress.setGeometry(0, 0, max(int(self.loading.width() * value / 100), 8), LOADING_HEIGHT)
        self.progress.show()
        self.progress.raise_()
        if self.shimmer.isVisible():
            self.shimmer.raise_()

    def _start_shimmer(self):
        if self.progress.isHidden() or motion.reduced():
            return
        width = max(self.loading.width() // 4, 60)
        self.shimmer.setGeometry(-width, 0, width, LOADING_HEIGHT)
        self.shimmer.show()
        self.shimmer.raise_()
        self._sweep = QVariantAnimation(self, startValue=-width, endValue=self.loading.width(), duration=SWEEP_MS,
                                        loopCount=-1)
        self._sweep.setEasingCurve(QEasingCurve.Type.InOutSine)
        self._sweep.valueChanged.connect(lambda x: self.shimmer.move(int(x), 0))
        self._sweep.start()

    def _stop_shimmer(self):
        self._slow.stop()
        if self._sweep is not None:
            self._sweep.stop()
            self._sweep.deleteLater()
            self._sweep = None
        self.shimmer.hide()

    def covered(self) -> tuple[int, int]:
        """How much of the page the sidebar out over it covers, on its left and its right: what's said over the page (a
        link's address, a notice, a link's preview) goes beside it, not under it."""
        w = self.browser
        out = next((s for s in (getattr(w, "floating_sidebar", None), getattr(w, "spread_sidebar", None))
                    if s is not None and s.active and getattr(s, "state", "in") != "out"), None)
        if out is None or not w.sidebar.isVisible():
            return 0, 0
        wide, root = w.sidebar.width() + MARGIN, w.centralWidget()
        at = self.mapTo(root, QPoint(0, 0)).x()
        if w.sidebar_on_right:
            return 0, max(at + self.width() - (root.width() - wide), 0)
        return max(wide - at, 0), 0

    def keep_beside_sidebar(self):
        """The sidebar's come out over the page, or gone: what's up moves with it."""
        if self.toast.isVisible() and self.toast.parentWidget() is self:
            self._place_toast()
        if self.link_label.isVisible():
            self.show_link(self._link)
        if self.preview_card.isVisible():
            self.preview_card.reposition()
        self._place_find_bar()
        prompt_fit.beside_sidebar(self)
        if (notices := getattr(self.browser, "notifications", None)) is not None:
            notices.relayout()

    def _place_find_bar(self):
        self.find_bar.move(self.width() - self.covered()[1] - self.find_bar.width() - 12,
                           self.find_bar.y() if self.find_bar.isVisible() else FindBar.TOP)

    def show_link(self, url):
        self._link = url
        if not url:
            self.link_label.hide()
            return
        left, right = self.covered()
        text = self.link_label.fontMetrics().elidedText(url, Qt.TextElideMode.ElideMiddle,
                                                        (self.width() - left - right) // 2)
        self.link_label.setText(text)
        self.link_label.adjustSize()
        self.link_label.move(left + 8, self.height() - self.link_label.height() - 8)
        self.link_label.show()
        self.link_label.raise_()

    def show_toast(self, text, action=None, label="Undo"):
        """A short message at the bottom of the page. With `action`, it has a button (Undo, say) and
        stays a little longer to give you time for it."""
        if action is None and self.toast_button.hasFocus():
            self.browser.focus_current()  # (the keyboard was on the last one's button, which goes now: the page)
        self._toast_says = shortcuts.for_here(text)  # (Windows' keys and names, off a Mac)
        self._toast_do = action
        self.toast_button.setText(label)
        self.toast_button.setVisible(action is not None)
        # (clicks go through a plain message, to whatever's under it)
        self.toast.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, action is None)
        self._toast_timer.setInterval(TOAST_ACTION_MS if action is not None else 1800)
        self.toast.layout().setContentsMargins(16, 8, 8 if action is not None else 16, 8)
        peek = getattr(self.browser, "peek", None)
        self._toast_in(peek if peek is not None and peek.isVisible() else self)
        self._place_toast()
        self.toast.raise_()
        motion.fade(self.toast, True)
        self._toast_timer.start()
        macos.announce(f"{self._toast_says}. {label}: {shortcuts.for_here('⌥⇧⌘A')}" if action is not None
                       else self._toast_says)  # (VoiceOver says it, all of it)

    def _toast_in(self, host):
        """The toast in `host`: this, or a Peek, whose card was over most of it ("Copied link", from the Peek's page)."""
        if self.toast.parentWidget() is not host:
            shown = self.toast.isVisible()
            self.toast.setParent(host)
            if shown:
                self._place_toast()
                self.toast.show()
                self.toast.raise_()

    def peek_shown(self, peek, shown):
        """A Peek opened or closed: what was up goes over it, or comes back."""
        self._toast_in(peek if shown else self)

    TOAST_LINES = 3

    def _place_toast(self):
        """In the middle of the page's foot, never wider than the page: longer words go onto another line, so its
        button's always there to press."""
        words, layout = self.toast_text, self.toast.layout()
        edges = layout.contentsMargins()
        left, right = self.covered()
        room = self.width() - left - right - 24 - edges.left() - edges.right() - 2
        if self._toast_do is not None:
            room -= self.toast_button.sizeHint().width() + layout.spacing()
        room = max(room, 80)
        metrics, says = words.fontMetrics(), self._toast_says
        lines = lambda text: -(-metrics.boundingRect(0, 0, room, 10_000, int(Qt.TextFlag.TextWordWrap), text).height()
                               // metrics.lineSpacing())  # noqa: E731
        fits = "\n" not in says and metrics.horizontalAdvance(says) + 4 <= room
        if not fits:  # (a very long title: its middle goes)
            wide = room * self.TOAST_LINES
            while lines(says) > self.TOAST_LINES and wide > room // 2:
                says = metrics.elidedText(self._toast_says, Qt.TextElideMode.ElideMiddle, wide)
                wide -= room // 6
        words.setMinimumSize(0, 0)
        words.setMaximumSize(16777215, 16777215)
        words.setWordWrap(not fits)
        words.setText(says)
        if not fits:
            words.setFixedSize(room, words.heightForWidth(room))
        layout.activate()
        self.toast.adjustSize()
        at = QPoint(left + (self.width() - left - right - self.toast.width()) // 2,
                    self.height() - self.toast.height() - 20)
        if (host := self.toast.parentWidget()) is not self:
            root = self.browser.centralWidget()
            at = host.mapFrom(root, self.mapTo(root, at))
        self.toast.move(at)

    def eventFilter(self, obj, event):
        if obj is self.toast or obj is self.toast_button:
            return self._toast_event(obj, event)
        return super().eventFilter(obj, event)

    def toast_waiting(self) -> bool:
        """A toast with a button is up, for ⌥⇧⌘A to reach."""
        return self._toast_do is not None and self.toast.isVisible() and self.toast_button.isVisible()

    def focus_toast(self) -> bool:
        if not self.toast_waiting():
            return False
        self.toast_button.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.toast_button.setFocus(Qt.FocusReason.ShortcutFocusReason)
        self._toast_timer.stop()  # (it waits while the keyboard's on it)
        return True

    def _toast_held(self) -> bool:
        return self.toast.underMouse() or self.toast_button.hasFocus()

    def _toast_event(self, obj, event):
        t = event.type()
        if t in (QEvent.Type.Enter, QEvent.Type.FocusIn):
            self._toast_timer.stop()  # (held while you're on it)
        elif t in (QEvent.Type.Leave, QEvent.Type.FocusOut):
            if self._toast_do is not None and self.toast.isVisible() and not self._toast_held():
                self._toast_timer.start()
        elif t == QEvent.Type.KeyPress and obj is self.toast_button:
            if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                self.toast_button.click()
                return True
            if event.key() == Qt.Key.Key_Escape:
                self._hide_toast()
                self.browser.focus_current()
                return True
        return False

    def _toast_action(self):
        action, self._toast_do = self._toast_do, None
        self._hide_toast()
        if action is not None:
            action()

    def _hide_toast(self):
        if self.toast_button.hasFocus():
            self.browser.focus_current()  # (the keyboard was on it: back to the page)
        self._toast_do = None
        self._toast_timer.stop()
        motion.fade(self.toast, False, motion.NORMAL)

    def set_drawer(self, drawer):
        if drawer is self.drawer:
            return
        if self.drawer is not None:
            self.drawer.hide()
        self.drawer = drawer
        if drawer is not None:
            drawer.show()
            drawer.raise_()
        self.resizeEvent(None)

    def resizeEvent(self, event):
        drawer_h = self.drawer.height() if self.drawer is not None else 0
        self.stack.setGeometry(0, 0, self.width(), self.height() - drawer_h)
        if self.drawer is not None:
            self.drawer.setGeometry(0, self.height() - drawer_h, self.width(), drawer_h)
        w, h = self.width(), self.height()
        self._place_find_bar()
        if self.preview_card.isVisible():
            self.preview_card.reposition()
        if self.toast.isVisible():
            self._place_toast()
        positions = {"tl": (0, 0), "tr": (w - RADIUS, 0), "bl": (0, h - RADIUS), "br": (w - RADIUS, h - RADIUS)}
        for c in self.corners:
            c.move(*positions[c.which])
        self._raise_overlays()

    def _raise_overlays(self):
        for widget in (self.loading, self.link_label, self.find_bar, self.preview_card, self.toast, *self.corners):
            widget.raise_()

    def unveil(self):
        """The page held there, if one still is, starts fading now."""
        for veil in self.findChildren(PageVeil):
            veil.fade()

    def veil(self, picture, view):
        """Hold `picture` (the page just left) over the page area till `view` has drawn, then fade it (PageVeil)."""
        if picture is None or picture.isNull() or motion.reduced():
            return
        for old in self.findChildren(PageVeil):
            motion.fade_held(old.held, 0)
            old.held = 0
            old.hide()
            old.deleteLater()
        PageVeil(self, picture, view)


class SplitDropZone(QWidget):
    """While a tab is being dragged from the sidebar, the page area accepts it: drop to split."""

    def __init__(self, browser, parent):
        super().__init__(parent)
        self.browser = browser
        self.setAcceptDrops(True)
        self._hot = False
        self.hide()

    def mousePressEvent(self, event):
        # A click can't come while a tab's being dragged (the button's held for the drag), so one here means the
        # zone was left up: out of the way at once, never between you and the page
        self.activate(False)
        self.browser.focus_current()
        event.ignore()

    def activate(self, on):
        if on and self.browser.current_tab is not None:
            self.setGeometry(self.parentWidget().rect())
            self.show()
            self.raise_()
        else:
            self._hot = False
            self.hide()

    def _tab(self, event):
        from .sidebar import TAB_MIME
        if not event.mimeData().hasFormat(TAB_MIME):
            return None
        tab = self.browser.store.find_tab(bytes(event.mimeData().data(TAB_MIME)).decode())
        return tab if tab is not None and tab is not self.browser.current_tab else None

    def dragEnterEvent(self, event):
        if self._tab(event):
            self._hot = True
            self.update()
            event.acceptProposedAction()

    def dragLeaveEvent(self, event):
        self._hot = False
        self.update()

    def dropEvent(self, event):
        from .sidebar import dragged_tabs
        from .split import MAX_PANES  # (split.py imports this module)
        tab = self._tab(event)
        self.activate(False)
        if tab is None:
            return
        event.acceptProposedAction()
        current = self.browser.current_tab
        together = [t for t in dragged_tabs(self.browser, event) if t is not current]
        if together and current is not None:  # several picked tabs: beside the one you're on
            QTimer.singleShot(0, lambda: self.browser.split_tabs([current, *together][:MAX_PANES]))
        else:
            QTimer.singleShot(0, lambda: self.browser.add_to_split(tab))

    def paintEvent(self, event):
        if not self._hot:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        accent = QColor(self.browser.theme.accent)
        accent.setAlphaF(0.22)
        half = QRectF(self.width() / 2 + 4, 8, self.width() / 2 - 12, self.height() - 16)
        path = QPainterPath()
        path.addRoundedRect(half, RADIUS, RADIUS)
        p.fillPath(path, accent)
        p.setPen(self.browser.theme.panel_text)
        p.drawText(half, Qt.AlignmentFlag.AlignCenter, "Drop to open in Split View")
