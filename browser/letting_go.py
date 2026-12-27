# Letting a page go without leaving its picture behind. Qt WebEngine on a Mac (6.11, and its newest code) frees each
# picture of a page as the next comes, but never the last: a page closed, or put to sleep, left one of its whole
# window in memory for good (12 to 30 MB; issue 343). A page that's tiny by then leaves next to nothing, so one that's
# going is first shown at 40 by 40 in a spot a single pixel big, under everything, for a little over a second: Chromium
# only gives up the big pictures once the size has stayed the same about that long and the page has drawn again.
#   - close(view): instead of view.deleteLater(). Everything the page could still tell Eclipse is cut off first, and
#     it's quiet: to you, and to the rest of Eclipse, it's closed at once.
#   - sleep(view, done): before it's discarded. Back in sight meanwhile (you clicked its tab), it carries on.
# The page is told it's still hidden, so a site doesn't take it that you're looking (and mark your messages read).
# (last_picture.py empties whatever's left once a page's surface is gone, a move to another site included. This stays
# for where that can't: an Eclipse without its native library, or with one older than it.)
# Anything out of the ordinary (no window to do it in, a page never drawn, one with your camera on, memory all but
# gone, a private window's, whose session ends with it) goes as it always did.

import secrets
import sys

from PyQt6 import sip
from PyQt6.QtCore import QEvent, QTimer
from PyQt6.QtWidgets import QWidget

from . import memory, webengine

SIZE = 40          # (points square: small enough to leave nothing worth counting)
HIDDEN_MS = 60     # for the page to hear it's still hidden, before it's shown
SETTLE_MS = 1300   # at one size this long, and Chromium gives up its big pictures (1100 did, 700 didn't)
REPAINTS, REPAINT_MS = 3, 50
AT_ONCE = 4        # (closing a lot of tabs doesn't draw them all at once: the rest wait their turn)
MOST_CLOSING = 20  # (…and past this many, they go as they always did: closed pages mustn't linger)

_KEY = "__e" + secrets.token_hex(6)
STAY_HIDDEN = f"""(() => {{
  if (window.{_KEY}) return;
  const names = ['visibilitychange', 'webkitvisibilitychange', 'focus', 'blur', 'resize'], stop = e => e.stopImmediatePropagation();
  for (const n of names) window.addEventListener(n, stop, true);
  const at = [];  // (everything scrolled: laid out again at another width, it'd be somewhere else)
  for (const e of document.querySelectorAll('*')) if (e.scrollTop || e.scrollLeft) at.push([e, e.scrollLeft, e.scrollTop]);
  Object.defineProperty(document, 'hidden', {{configurable: true, get: () => true}});
  Object.defineProperty(document, 'visibilityState', {{configurable: true, get: () => 'hidden'}});
  Object.defineProperty(window, '{_KEY}', {{configurable: true, value: resized => {{
    for (const n of names) window.removeEventListener(n, stop, true);
    delete document.hidden; delete document.visibilityState; delete window.{_KEY};
    if (!document.hidden) document.dispatchEvent(new Event('visibilitychange', {{bubbles: true}}));
    window.dispatchEvent(new Event('resize'));
    const back = () => {{ for (const [e, left, top] of at) e.scrollTo({{left, top, behavior: 'instant'}}); }};
    if (resized) back(), requestAnimationFrame(() => requestAnimationFrame(back));
  }}}});
}})()"""
AS_IT_WAS = f"window.{_KEY} && window.{_KEY}(RESIZED)"  # (not made tiny yet, it's where it was: you may be scrolling it)
QUIET = "document.querySelectorAll('video, audio').forEach(m => m.pause())"
# (a sheet of its own over the page, so nothing of the page's is changed: it may be wanted back)
REPAINT = """(n => {
  let sheet = window.__eclipseSheet;
  if (!sheet) {
    sheet = window.__eclipseSheet = document.createElement('div');
    sheet.style.cssText = 'all:initial;position:fixed;top:0;left:0;right:0;bottom:0;z-index:2147483647;pointer-events:none';
    document.documentElement.appendChild(sheet);
  }
  sheet.style.background = n % 2 ? '#123456' : '#654321';
})(FRAME)"""
NO_SHEET = "window.__eclipseSheet && (window.__eclipseSheet.remove(), delete window.__eclipseSheet)"
MAIN, OURS = webengine.THEIRS, webengine.OURS

# What a view and its page tell the rest of Eclipse: cut off as it closes, so it can't open a tab, ask you anything or
# rename a tab after it's gone. (Not `destroyed`: what's kept for the page is let go on it)
VIEW_SIGNALS = ("urlChanged", "titleChanged", "iconChanged", "loadStarted", "loadProgress", "loadFinished",
                "renderProcessTerminated", "selectionChanged", "printRequested", "printFinished", "pdfPrintingFinished")
PAGE_SIGNALS = (*VIEW_SIGNALS[:7], "linkHovered", "newWindowRequested", "windowCloseRequested", "fullScreenRequested",
                "console_message", "console_entry", "lifecycleStateChanged", "recentlyAudibleChanged", "audioMutedChanged",
                "findTextFinished", "permissionRequested", "desktopMediaRequested", "authenticationRequired",
                "proxyAuthenticationRequired", "certificateError", "geometryChangeRequested", "scrollPositionChanged",
                "contentsSizeChanged", "renderProcessPidChanged", "webAuthUxRequested", "fileSystemAccessRequested",
                "registerProtocolHandlerRequested", "selectClientCertificate", "navigationRequested")


def _cut_off(view):
    page = view.page()
    page.leaving = True  # (webview.py: it goes nowhere else, and says nothing more)
    for thing, names in ((view, VIEW_SIGNALS), (page, PAGE_SIGNALS)):
        for name in names:
            signal = getattr(thing, name, None)
            if signal is not None:
                try:
                    signal.disconnect()
                except (TypeError, RuntimeError):  # (nothing was listening)
                    pass


class LettingGo(QWidget):
    """The spot: one pixel, under everything in the main window."""
    out_of_sight = True  # (webengine.in_sight)

    def __init__(self, window):
        super().__init__(window)
        self.window_ = window
        self.setGeometry(0, 0, 1, 1)
        self.lower()
        self.going = []    # [(view, done)], being let go now: done None for one that's closing
        self.waiting = []

    # --- Asked for ---------------------------------------------------------------------------------------------

    def close(self, view):
        """`view` (a page's), done with: gone from sight now, and deleted once its pictures are."""
        if view is None or sip.isdeleted(view) or self.holds(view, closing=True):
            return
        if self.holds(view):
            self._drop(view)
        if not self._worth_it(view) or sum(done is None for _v, done in self.going + self.waiting) >= MOST_CLOSING:
            view.hide()
            view.deleteLater()
            return
        view.hide()
        _cut_off(view)
        view.page().runJavaScript(QUIET, OURS.value)
        view.page().setAudioMuted(True)
        self._take(view, None)

    def sleep(self, view, done):
        """`view`'s page is to be discarded: done() once it can be, or now if there's nothing to be gained. False if
        it's now."""
        if self.holds(view):
            return True
        if not self._worth_it(view):
            done()
            return False
        self._take(view, done)
        return True

    def holds(self, view, closing=False) -> bool:
        """Whether `view` is on its way (to sleep, or closed)."""
        return any(v is view and (done is None or not closing) for v, done in self.going + self.waiting)

    # --- Doing it ----------------------------------------------------------------------------------------------

    def _worth_it(self, view) -> bool:
        if sys.platform != "darwin" or not webengine.is_page(view) or not getattr(view, "drawn", False):
            return False  # (Qt draws with something else on Windows; one never shown has no picture to leave)
        page = view.page()
        return (self.isVisible() and not webengine.is_asleep(page) and page.renderProcessPid() > 0
                and not page.profile().isOffTheRecord()
                and page.url().scheme() in ("http", "https", "file", "data")  # (an extension's own page: gone at once)
                and not self.window_.permissions.is_capturing(view)  # (nor is your camera left on a moment longer)
                and memory.pressure() != memory.CRITICAL)

    def _take(self, view, done):
        if self.isHidden():
            self.show()
        view.setParent(self)  # (hidden by that)
        view.move(0, 0)
        webengine.wake(view.page())  # (Low Power Mode may have frozen it: it'd never draw)
        view.installEventFilter(self)
        self.waiting.append((view, done))
        self._next()

    def _next(self):
        while self.waiting and len(self.going) < AT_ONCE:
            one = self.waiting.pop(0)
            if sip.isdeleted(one[0]):
                continue
            self.going.append(one)
            one[0].page().runJavaScript(STAY_HIDDEN, MAIN.value)
            QTimer.singleShot(HIDDEN_MS, lambda one=one: self._show(one))

    def _still(self, one) -> bool:
        if one not in self.going:
            return False
        if sip.isdeleted(one[0]):
            self.going.remove(one)
            self._next()
            return False
        return True

    def _show(self, one):
        if self._still(one):
            one[0].resize(SIZE, SIZE)  # (by now the page has noted where it was scrolled to)
            one[0].show()
            QTimer.singleShot(SETTLE_MS, lambda: self._repaint(one, 0))

    def _repaint(self, one, n):
        if not self._still(one):
            return
        if n < REPAINTS:
            one[0].page().runJavaScript(REPAINT.replace("FRAME", str(n)), OURS.value)
        QTimer.singleShot(REPAINT_MS, lambda: self._repaint(one, n + 1) if n < REPAINTS else self._finish(one))

    def _finish(self, one):
        if not self._still(one):
            return
        view, done = one
        self._drop(view)
        view.hide()
        if done is None:
            view.deleteLater()
        else:
            done()
        self._next()

    def _drop(self, view):
        self.going = [one for one in self.going if one[0] is not view]
        self.waiting = [one for one in self.waiting if one[0] is not view]
        if not sip.isdeleted(view):
            view.removeEventFilter(self)

    # --- Wanted back -------------------------------------------------------------------------------------------

    def back(self, view) -> bool:
        """A page on its way to sleep, wanted after all: it carries on as it was."""
        if not self.holds(view) or self.holds(view, closing=True):
            return False
        self._drop(view)
        resized = "true" if view.width() == SIZE else "false"
        view.page().runJavaScript(NO_SHEET, OURS.value)

        def as_it_was():  # (once it's where it's going: it hears it's in sight once, not in, out and in again)
            if not sip.isdeleted(view) and not self.holds(view):
                view.page().runJavaScript(AS_IT_WAS.replace("RESIZED", resized), MAIN.value)
        QTimer.singleShot(0, as_it_was)
        tab = next((t for t in self.window_.store.all_tabs() if t.view is view), None)
        if tab is not None:
            tab.changed.emit()  # (its row: no longer dimmed as asleep)
        if view.parentWidget() is self:
            view.hide()
            self.put_back(view)
        self._next()
        return True

    def put_back(self, view):
        """Behind the page you're on, where it was, and its size (it's laid out at that, in the background too)."""
        stack = self.window_.content.stack
        stack.addWidget(view)
        view.resize(stack.size())

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Type.ParentChange and obj.parentWidget() is not self:
            self.back(obj)  # (taken to be shown: a tab clicked, a pane, the mini player)
        return False

    def shutdown(self):
        """Quitting: pages go before their profile does. (One on its way to sleep is still its tab's, and goes with it.)"""
        for view, done in self.going + self.waiting:
            if done is None and not sip.isdeleted(view):
                sip.delete(view)
        self.going, self.waiting = [], []
