# The window moves by a page's own top bar, as Arc's does: press on an empty part of the top of a page (YouTube's bar,
# beside the search field) and drag. The strip of window above a page is only a few points tall.
#
# Each page says, as the mouse goes down in it, whether that spot is free: not a link, a button, a field, text you
# could select, or anything with a cursor of its own; nor one the page itself has taken the press for. The page has
# the press either way. Moved a few points from a free spot, the window goes with the pointer, and the page is told
# the button came up somewhere else (so it isn't a click).

import sys
import time

from PyQt6 import sip
from PyQt6.QtCore import QEvent, QObject, QPoint, QPointF, Qt
from PyQt6.QtGui import QMouseEvent
from PyQt6.QtWebEngineCore import QWebEngineScript
from PyQt6.QtWidgets import QApplication

from .features import Feature
from .webview import DRAG_CALL

MAC = sys.platform == "darwin"
SETTING = "page_drag"
ZONE = 64  # points of a page's top that can move the window (YouTube's bar is 56, GitHub's 64)
TOP = 60  # how far down the window the page can start (under a Little window's header, say; not a pane lower down)
ANSWER_S = 0.15  # how long a page has to say: after that the drag is its own

SCRIPT = """
(() => {
  const CALL = %r, SMALL = 120;
  const CONTROLS = "a[href],button,input,textarea,select,option,label,summary,img,svg,video,audio,canvas,iframe," +
    "embed,object,[contenteditable]:not([contenteditable=false]),[draggable=true],[role=button],[role=link]," +
    "[role=tab],[role=slider],[role=separator],[role=scrollbar],[role=switch],[role=checkbox],[role=option]," +
    "[role=combobox],[role=textbox],[role=searchbox],[role^=menuitem],[role=application]";
  const onText = (el, x, y) => {
    if (getComputedStyle(el).userSelect === "none") return false;
    for (const node of el.childNodes) {
      if (node.nodeType !== 3 || !node.data.trim()) continue;
      const range = document.createRange();
      range.selectNodeContents(node);
      for (const r of range.getClientRects())
        if (x >= r.left - 3 && x <= r.right + 3 && y >= r.top && y <= r.bottom) return true;
    }
    return false;
  };
  const free = e => {
    const path = e.composedPath().filter(n => n instanceof Element), at = path[0];
    if (!at || document.fullscreenElement) return false;
    if (!["auto", "default"].includes(getComputedStyle(at).cursor)) return false;
    if (e.clientX >= innerWidth - 16 && document.documentElement.scrollHeight > innerHeight) return false;
    for (const el of path) {
      if (el.matches(CONTROLS)) return false;
      // (something small you can focus or click is a control; a whole page's region with a tabindex isn't)
      if ((el.hasAttribute("onclick") || el.tabIndex >= 0 && el.hasAttribute("tabindex")) &&
          el !== document.body && el.getBoundingClientRect().height <= SMALL) return false;
    }
    return !onText(at, e.clientX, e.clientY);
  };
  let came = null;  // (the press that got all the way up, no one having stopped it)
  addEventListener("mousedown", e => {
    if (e.button !== 0 || e.clientY > 300) return;
    let ok = false;
    try { ok = free(e); } catch (_) {}
    if (!ok) return console.debug(CALL + "taken");
    setTimeout(() => console.debug(CALL + (came === e && !e.defaultPrevented ? "free" : "taken")));
  }, true);
  addEventListener("mousedown", e => { came = e; });
  // (the window was moved: the button "came up" outside the page, which makes a click of it all the same)
  addEventListener("click", e => {
    if (e.isTrusted && e.clientX < 0 && e.clientY < 0) { e.stopImmediatePropagation(); e.preventDefault(); }
  }, true);
})();
""" % DRAG_CALL


def add_script(profile):
    """Have this profile's pages say what's under a press (added once; a private window's profile too)."""
    if profile.scripts().find("eclipse-page-drag"):
        return
    script = QWebEngineScript()
    script.setName("eclipse-page-drag")
    script.setSourceCode(SCRIPT)
    script.setInjectionPoint(QWebEngineScript.InjectionPoint.DocumentCreation)
    script.setWorldId(QWebEngineScript.ScriptWorldId.ApplicationWorld)
    script.setRunsOnSubFrames(False)
    profile.scripts().insert(script)


class _Press:
    def __init__(self, view, at):
        self.view, self.at = view, at
        self.when = time.monotonic()
        self.free = None  # (till the page says)


class PageDrag(QObject):
    def __init__(self, browser):
        super().__init__(browser)
        self.browser = browser
        self.press = None
        self._watched = {}  # the widget a page is drawn in (its address): its view

    def attach(self, view):
        add_script(view.page().profile())
        view.installEventFilter(self)
        view.page().drag_answer = lambda answer, v=view: self._answered(v, answer)
        self._watch(view, view.focusProxy())
        view.loadStarted.connect(lambda v=view: self._watch(v, v.focusProxy()))

    def _watch(self, view, widget):
        key = sip.unwrapinstance(widget) if widget is not None else None
        if key is not None and key not in self._watched:
            self._watched[key] = view
            widget.installEventFilter(self)
            widget.destroyed.connect(lambda _=None, k=key: self._watched.pop(k, None))

    def _answered(self, view, answer):
        if self.press is not None and self.press.view is view:
            self.press.free = answer == "free"

    def _can(self, view, event) -> bool:
        window = view.window()
        return (self.browser.store.settings.get(SETTING, True) and event.button() == Qt.MouseButton.LeftButton
                and event.modifiers() == Qt.KeyboardModifier.NoModifier and event.position().y() < ZONE
                and view.mapTo(window, QPoint(0, 0)).y() <= TOP and not window.isFullScreen())

    def eventFilter(self, obj, event):
        kind = event.type()
        if kind == QEvent.Type.ChildAdded and hasattr(obj, "focusProxy"):
            child = event.child()  # (Chromium's widget comes after the view, and is replaced as pages change)
            if child is not None and child.isWidgetType():
                self._watch(obj, child)
        elif kind == QEvent.Type.MouseButtonPress:
            view = self._watched.get(sip.unwrapinstance(obj))
            self.press = None
            if view is not None and not sip.isdeleted(view) and self._can(view, event):
                self.press = _Press(view, event.globalPosition())
        elif kind == QEvent.Type.MouseMove and self.press is not None:
            return self._moved(obj, event)
        elif kind in (QEvent.Type.MouseButtonRelease, QEvent.Type.MouseButtonDblClick):
            self.press = None
        return False

    def _moved(self, obj, event) -> bool:
        """The pointer moved with the button down: True if the page shouldn't hear of it (it would select)."""
        press = self.press
        if sip.isdeleted(press.view) or not event.buttons() & Qt.MouseButton.LeftButton:
            self.press = None
            return False
        if press.free is None and time.monotonic() - press.when < ANSWER_S:
            return True
        if not press.free:
            self.press = None
            return False
        if (event.globalPosition() - press.at).manhattanLength() < QApplication.startDragDistance():
            return True
        self.press = None
        away = QPointF(-1, -1)
        QApplication.sendEvent(obj, QMouseEvent(QEvent.Type.MouseButtonRelease, away, obj.mapToGlobal(away),
                                                Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton,
                                                Qt.KeyboardModifier.NoModifier))
        move_window(press.view.window())
        return True


def move_window(window):
    if window.windowHandle() is not None:
        window.windowHandle().startSystemMove()


class PageDragFeature(Feature):
    """The window moves by the empty parts of a page's own top bar (on a Mac, where it has no title bar)."""
    name = "page_drag"

    def __init__(self, window):
        super().__init__(window)
        self.drag = PageDrag(window) if MAC else None

    def view_created(self, view, tab):
        if self.drag is not None:
            self.drag.attach(view)


FEATURE = PageDragFeature
