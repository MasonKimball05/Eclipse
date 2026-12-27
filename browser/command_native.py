# ⌘T drawn by SwiftUI (native/Sources/CommandBar.swift), in a panel over the browser window. The CommandBar here is
# still what does everything (command_bar.py): what's typed there goes into its own box, unseen, its results are worked
# out as ever, and what it then holds is shown there. Nothing about searching, completing or running a row is twice.
#
# All of it happens within one key press: Swift's text box tells Python, Python answers with the new rows before that
# returns, and both are drawn in the same frame. So a row on screen is never one for what was typed before.

import hashlib

from PyQt6.QtCore import QEvent, QObject, Qt, QTimer
from PyQt6.QtGui import QKeyEvent

from . import command_bar, native
from .theme import control_color, on_control

KEYS = {"down": Qt.Key.Key_Down, "up": Qt.Key.Key_Up, "return": Qt.Key.Key_Return, "escape": Qt.Key.Key_Escape,
        "tab": Qt.Key.Key_Tab, "backtab": Qt.Key.Key_Backtab, "right": Qt.Key.Key_Right, "end": Qt.Key.Key_End,
        "backspace": Qt.Key.Key_Backspace}
MODIFIERS = {"command": Qt.KeyboardModifier.ControlModifier, "shift": Qt.KeyboardModifier.ShiftModifier}
ICON = 36  # (a row's icon, at a Retina screen's density)
ICONS_KEPT = 500


class NativeBar(QObject):
    def __init__(self, bar):
        super().__init__(bar)
        self.bar = bar
        self.shown = False
        self._busy = False  # (something's being done that ends by showing it all: not a piece at a time)
        self._keys = {}  # (an icon's own number: its picture's name)
        self._sent = []  # (the pictures Swift has, oldest first)
        self._soon = QTimer(self, singleShot=True, interval=0, timeout=self.push)
        browser = bar.browser
        self.page = native.NativePage({"page": "command_bar", "over_view": int(browser.winId()), "takes_keys": True,
                                       "shown": False, **native.theme_state(browser.theme)}, self, embed=True)
        self.page.action.connect(self._act)

    @property
    def ok(self) -> bool:
        return bool(self.page.id)

    # --- What it shows ---------------------------------------------------------------------------------------------

    def changed(self):
        """The bar's changed by itself (an answer coming in, text put in it): shown in a moment."""
        if self.shown and not self._busy:
            self._soon.start()

    def show(self):
        self.shown = True
        self.push(opened=True)

    def hide(self):
        if self.shown:
            self.shown = False
            self._soon.stop()
            self.page.update({"shown": False})

    def _icon(self, icon, fresh) -> str:
        number = icon.cacheKey()
        name = self._keys.get(number)
        if name is None:
            picture = native.png(icon.pixmap(ICON, ICON))
            name = "row:" + hashlib.md5(picture.encode()).hexdigest()
            if len(self._keys) > 4 * ICONS_KEPT:
                self._keys.clear()
            self._keys[number] = name
            if name not in self._sent:
                fresh[name] = picture
        elif name not in self._sent and name not in fresh:
            fresh[name] = native.png(icon.pixmap(ICON, ICON))
        return name

    def push(self, opened=False):
        if not self.shown or not self.page.id:
            return
        self._soon.stop()
        bar, fresh, rows = self.bar, {}, []
        for i in range(bar.list.count()):
            result = bar.list.item(i).data(Qt.ItemDataRole.UserRole)
            whole = result.title.lower() == " ".join(bar.words)  # (a search for what you typed: all of it is)
            rows.append({"icon": self._icon(result.icon, fresh), "subtitle": result.subtitle, "badge": result.badge, "tip": command_bar.long_ones(result),
                         "title": [[result.title, False]] if whole else command_bar.runs(result.title, bar.words)})
        self._sent += fresh
        state = {
            "shown": True, "rows": rows, "current": bar.list.currentRow(), **self._place(),
            "text": bar.input.text(), "selection": [bar.input.selectionStart(), len(bar.input.selectedText())]
            if bar.input.hasSelectedText() else [bar.input.cursorPosition(), 0],
            "completing": bar.completing(), "placeholder": bar.input.placeholderText(),
            "site": "" if bar.site is None else command_bar.SITE_SEARCHES[bar.site][0],
            "tab_hint": "" if bar.tab_hint.isHidden() else bar.tab_hint.text(),
            "answer": bar.answer_text, "in_place": bar.in_place, "add_shown": not bar.add_btn.isHidden(),
            "sections": native.note_sections(bar.answer_text) if bar.answer_text else [],
            **native.theme_state(bar.browser.theme), "on_accent": bar.browser.theme.on_accent.name(),
            "control": control_color(bar.browser.theme).name(), "on_control": on_control(bar.browser.theme).name()}
        if opened:
            state["opened"] = True
        if fresh:
            state["icons_add"] = fresh
        if len(self._sent) > ICONS_KEPT:
            shown = {row["icon"] for row in rows}
            old = [name for name in self._sent[:-ICONS_KEPT // 2] if name not in shown]
            self._sent = [name for name in self._sent if name not in set(old)]
            state["icons_forget"] = old
        self.page.update(state)

    def _place(self) -> dict:
        """Where the panel is, as the bar has worked it out for its own."""
        bar = self.bar
        at, panel = bar.parentWidget().mapTo(bar.browser, bar.parentWidget().rect().topLeft()), bar.panel.geometry()
        return {"at": [at.x(), at.y(), bar.width(), bar.height()], "panel": [panel.x(), bar.panel_top, panel.width()],
                "list_rows": 0 if bar.list.isHidden() else bar.list.height() // command_bar.ROW_HEIGHT,
                "box": bar.input.sizeHint().height(), "text_left": bar.text_left,
                "answer_most": round(bar.height() * 0.6)}

    # --- What's done in it -----------------------------------------------------------------------------------------

    def _act(self, name, event):
        if not self.shown:
            return
        bar = self.bar
        if name in ("focus", "opened"):
            return
        self._busy = True
        try:
            if name == "typed":
                self._take(event)
                bar.update_results()
            elif name == "key" and event.get("key") in KEYS:
                self._take(event)
                held = Qt.KeyboardModifier.NoModifier
                for each in event.get("held", []):
                    held |= MODIFIERS.get(each, held)
                bar.eventFilter(bar.input, QKeyEvent(QEvent.Type.KeyPress, KEYS[event["key"]], held))
            elif name == "run" and 0 <= (index := event.get("index", -1)) < bar.list.count():
                bar.list.setCurrentRow(index)
                bar._run_item(bar.list.item(index))
            elif name == "close":
                bar.close_bar()
            elif name == "link":
                from PyQt6.QtCore import QUrl
                bar.answer.anchorClicked.emit(QUrl(str(event.get("url", ""))))
            elif name == "add" and not bar.add_btn.isHidden():
                bar._add_to_question()
            elif name == "mic":
                bar._dictate()
            elif name == "go":
                bar._go()
        finally:
            self._busy = False
        self.push()

    def _take(self, event):
        """Swift's box has this in it, with this selected: so does the bar's own."""
        box, text = self.bar.input, str(event.get("text", ""))
        start, length = (event.get("selection") or [len(text), 0])[:2]
        box.blockSignals(True)
        if box.text() != text:
            box.setText(text)
        if length > 0:
            box.setSelection(int(start), int(length))
        else:
            box.deselect()
            box.setCursorPosition(int(start))
        box.blockSignals(False)
