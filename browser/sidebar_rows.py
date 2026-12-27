# The sidebar's rows: a tab, a folder, a Favorite's tile, a Space's dot, New Tab, and dragging them.
# (sidebar.py re-exports all of it, for whatever imports it from there.)

import qtawesome as qta
from PyQt6 import sip
from PyQt6.QtCore import QEvent, QMimeData, QObject, QPoint, QPointF, QRect, QRectF, QSize, QTimer, Qt
from PyQt6.QtGui import (QBrush, QColor, QConicalGradient, QDrag, QFont, QFontMetrics, QIcon, QPainter, QPen,
                         QPixmap)
from PyQt6.QtWidgets import QApplication, QFrame, QHBoxLayout, QLabel, QSizePolicy, QToolButton, QToolTip

from .models import PINNED, TODAY, display_host, walk_tabs
from .sidebar_common import (GITHUB_SECTION_ICONS, HoverFade, INDENT, ROW_BUTTON, ROW_BUTTON_ICON,
                             row_font_size, row_height, row_icon_size,
                             ROW_SPACING, TABS_MIME, TAB_MIME, Tipped, WAKE_AHEAD_MS, _row_icon, _with_alpha, compact, folder_tip,
                             home_icon, is_away, left_its_site, repolish, tab_icon)
from .shortcuts import for_here, with_yours
from .tab_titles import shown_title
from .theme import faded_title, rgba, set_plain_tip


def dragged_together(widget) -> list:
    """The picked tabs, in sidebar order, when the drag starts on one of them (else [])."""
    sidebar = widget.browser.sidebar
    tab = getattr(widget, "tab", None)
    if not isinstance(widget, TabRow) or len(sidebar.marked) < 2 or not any(t is tab for t in sidebar.marked):
        return []
    marked = {id(t) for t in sidebar.marked}
    return [r for r in sidebar.qt_rows()
            if id(r.tab) in marked and not getattr(r, "_pb_gone", False)]


def stack_picture(row, count):
    """What several dragged tabs look like: the row you grabbed on two cards behind it, and a count."""
    face = row.grab()
    ratio = face.devicePixelRatio()
    w, h = face.width() / ratio, face.height() / ratio
    pixmap = QPixmap(int((w + 8) * ratio), int((h + 8) * ratio))
    pixmap.setDevicePixelRatio(ratio)
    pixmap.fill(Qt.GlobalColor.transparent)
    p = QPainter(pixmap)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    theme = row.browser.theme
    p.setPen(Qt.PenStyle.NoPen)
    for offset, alpha in ((8, 0.10), (4, 0.18)):
        card = QColor(theme.text)
        card.setAlphaF(alpha)
        p.setBrush(card)
        p.drawRoundedRect(QRectF(offset, offset, w, h), 9, 9)
    p.drawPixmap(QPointF(0, 0), face)
    badge = QRectF(w - 30, 7, 24, 20)
    p.setBrush(QColor(theme.accent))
    p.drawRoundedRect(badge, 10, 10)
    p.setPen(QColor(theme.on_accent))
    font = p.font()
    font.setPixelSize(12)
    font.setBold(True)
    p.setFont(font)
    p.drawText(badge, Qt.AlignmentFlag.AlignCenter, str(count))
    p.end()
    return pixmap


def start_drag(widget, node_id, press_pos):
    from .sidebar_sections import TabSection  # (imports this one: so not at the top)
    together = dragged_together(widget)
    widget.browser.tab_preview.dismiss()
    mime = QMimeData()
    mime.setData(TAB_MIME, node_id.encode())
    if together:
        mime.setData(TABS_MIME, ",".join(r.tab.id for r in together).encode())
    drag = QDrag(widget)
    drag.setMimeData(mime)
    drag.setPixmap(stack_picture(widget, len(together)) if together else widget.grab())
    drag.setHotSpot(press_pos)
    split_drop = widget.browser.content.split_drop
    sidebar = widget.browser.sidebar
    lifted = []
    # Whatever happens, the drag's clean-up happens: left up, the page area's drop zone would take every click
    # meant for the page, and the sidebar would wait for ever to rebuild (folders wouldn't open), until a restart
    try:
        split_drop.activate(True)  # the page area accepts tabs too: drop one there to split
        lifted = [(r, r.parentWidget()) for r in together or [widget] if not sip.isdeleted(r)]
        for row, section in lifted:
            if isinstance(section, TabSection):
                # (once the drag has its picture of the row)
                QTimer.singleShot(0, lambda s=section, r=row: not sip.isdeleted(r) and s.lift(r))
        sidebar.drag_active = True  # rebuilds wait till it's over (they'd delete the row being dragged)
        drag.exec(Qt.DropAction.MoveAction)
    finally:
        sidebar.drag_active = False
        split_drop.activate(False)
    if getattr(sidebar, "_rebuild_after_drag", False):
        sidebar._rebuild_after_drag = False
        QTimer.singleShot(0, sidebar.rebuild)
    if isinstance(widget, FavoriteTile) and not sip.isdeleted(widget) and widget.press != 1.0:
        from PyQt6.QtCore import QEasingCurve
        widget._squeeze(1.0, 220, QEasingCurve.Type.OutBack)  # (the release went to the drag, not the tile)
    for row, section in lifted:
        if isinstance(section, TabSection):
            # After the drop has had its chance to rebuild the list (it moves the tab a pass later)
            QTimer.singleShot(120, lambda s=section, r=row: not sip.isdeleted(s) and s.drag_ended(r))


def _draw_title(p, area, text, font, color, ratio, kept):
    """A row's title, fading out at its end if it's too long. Returns what it made, to hand back next time (`kept`):
    the picture's only made again when something about it changes."""
    key = (text, area.width(), area.height(), font.key(), color.rgba(), ratio)
    if kept is None or kept[0] != key:
        fits = QFontMetrics(font).horizontalAdvance(text) <= area.width()
        kept = (key, None if fits else faded_title(text, font, color, area.width(), area.height(), ratio))
    if kept[1] is None:
        p.setFont(font)
        p.setPen(color)
        p.drawText(area, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, text)
    else:
        p.drawPixmap(area.topLeft(), kept[1])
    return kept


class DraggableTab:
    # Mixin: a press activates the tab, dragging past the threshold starts a drag
    def _init_drag(self, browser, tab):
        self.browser = browser
        self.tab = tab
        self._press_pos = None

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            command, shift = (event.modifiers() & m for m in (Qt.KeyboardModifier.ControlModifier,
                                                               Qt.KeyboardModifier.ShiftModifier))
            if isinstance(self, TabRow) and (command or shift):
                self.browser.sidebar.mark(self.tab, extend=bool(shift))  # ⌘-click / ⇧-click: several tabs
                return
            self._press_pos = event.position().toPoint()
            self.browser.tab_preview.dismiss()
            if dragged_together(self):
                self._pick_on_release = True  # it may be the start of dragging them all
                return
            self.browser.sidebar.clear_marks()
            self.browser.activate_tab(self.tab)
        elif event.button() == Qt.MouseButton.MiddleButton:
            self.browser.ask_close_tab(self.tab)

    def mouseMoveEvent(self, event):
        if self._press_pos is None or not (event.buttons() & Qt.MouseButton.LeftButton):
            return
        if (event.position().toPoint() - self._press_pos).manhattanLength() < QApplication.startDragDistance():
            return
        press_pos, self._press_pos = self._press_pos, None
        self._pick_on_release = False
        start_drag(self, self.tab.id, press_pos)

    def mouseReleaseEvent(self, event):
        clicked = self._press_pos is not None  # (a drag sets it to None when it starts)
        self._press_pos = None
        if getattr(self, "_pick_on_release", False):
            self._pick_on_release = False
            if clicked:  # just a click on one of the picked tabs: go to it, and stop picking
                self.browser.sidebar.clear_marks()
                self.browser.activate_tab(self.tab)

    def contextMenuEvent(self, event):
        marked = self.browser.sidebar.marked
        if len(marked) > 1 and any(t is self.tab for t in marked):
            self.browser.show_tabs_menu(list(marked), event.globalPos())
        else:
            self.browser.show_tab_menu(self.tab, event.globalPos())


class TabRow(HoverFade, DraggableTab, QFrame):
    """A tab in the sidebar. One widget that draws its own icon, title, unread badge and buttons: a row made
    of seven widgets (labels, buttons) made every restyle and every Space switch slower with each tab."""

    def __init__(self, browser, tab, kind, depth=0, parent=None):
        super().__init__(parent)
        self._init_drag(browser, tab)
        self.kind = kind
        self.depth = depth
        self.setObjectName("TabRow")
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)
        self.setMouseTracking(True)  # (which of its buttons the pointer is over)
        self.setFixedHeight(row_height())
        self.shows_away = False
        self.icon_picture = QPixmap()
        self._title = self._badge = self._title_tip = ""
        self._unloaded = self._fresh = self._audible = self._muted = False
        self._show_close = False
        self._part = None      # the button (or away icon) under the pointer: "close", "audio" or "home"
        self._pressed = None   # the one pressed, till the release
        self._part_hover = 0.0
        self._part_fader = QObject(self)  # (its own animation, apart from the row's hover fade)
        self._elided = None
        self.parts = {}
        tab.changed.connect(self.refresh)
        self.refresh()

    @property
    def selected(self):
        return self.property("selected") is True

    @property
    def away(self) -> bool:
        return self.kind != TODAY and is_away(self.tab)

    def refresh(self):
        self.shows_away = self.away
        self._paint_icon()
        shown = shown_title(self.tab, self.browser.store.settings)
        sleeping = self.browser.is_sleeping(self.tab)
        # The preview says it all, except on the tab you're on, which has none
        previews = (self.browser.store.settings.get("tab_previews", True)
                    and self.tab is not getattr(self.browser, "current_tab", None))
        whole = self.tab.label + "\n" if shown != self.tab.label else ""  # (the title, if it's been tidied)
        self._title_tip = "" if previews else (whole + self.tab.url + ("\nSleeping — click to wake" if sleeping else "")
                                               + ("\nKept awake" if self.tab.awake else ""))
        self._title = shown
        self._unloaded = (self.kind == PINNED and self.tab.view is None) or sleeping
        self._fresh = bool(self.tab.fresh)
        self._badge = self.tab.unread or self.tab.app_unread or ("•" if self.tab.notified else "")
        self._audible, self._muted = self.browser.tab_audio(self.tab)
        # What VoiceOver says for the row: its title, and anything its badges show
        badge = self._badge
        extras = [f"{badge} unread" if badge and badge != "•" else "new notification" if badge else "",
                  "muted" if self._muted else "playing sound" if self._audible else "", "sleeping" if sleeping else ""]
        self.setAccessibleName(", ".join([self.tab.label] + [e for e in extras if e]))
        # Its × and speaker are drawn, not buttons VoiceOver can reach on their own: their actions are in the row's
        # menu (VoiceOver's VO-Shift-M opens it, as a right-click does), which this says
        can = ["unload it" if self.kind == PINNED else "close it"]
        if self._audible or self._muted:
            can.append("unmute it" if self._muted else "mute it")
        if self.shows_away:
            can.append("take it back to its pinned page")
        self.setAccessibleDescription("Its menu can " + ", ".join(can[:-1]) + (" or " if len(can) > 1 else "") + can[-1])
        self._update_close()

    def _paint_icon(self):
        theme = self.browser.theme
        if self._part == "home" and self.shows_away:  # (pointing at it: back to the pinned page)
            icon = _row_icon("ph.arrow-u-up-left", theme.text)
        else:
            icon = tab_icon(self.tab, theme)
        size = row_icon_size()
        self.icon_picture = icon.pixmap(QSize(size, size), self.devicePixelRatioF())
        self.update()

    def _fonts(self):
        title = QFont(self.font())
        title.setPixelSize(row_font_size(13))
        title.setWeight(QFont.Weight.Bold if self._fresh else QFont.Weight.Medium)
        small = QFont(self.font())
        small.setPixelSize(row_font_size(11))
        badge = QFont(self.font())
        badge.setPixelSize(10)
        badge.setWeight(QFont.Weight.Bold)
        return title, small, badge

    def _lay_out(self):
        """Where everything goes, as the old row's layout put it: icon, "/", title, then the badge and buttons
        on the right (a hidden one takes no room)."""
        _, small, badge_font = self._fonts()
        height, icon = row_height(), row_icon_size()
        mid = height // 2
        if compact(self.browser):  # (the collapsed sidebar: the icon alone, in the middle; its preview says the rest)
            self.parts = {"icon": QRect(self.width() // 2 - icon // 2, mid - icon // 2, icon, icon)}
            return
        x = 10 + self.depth * INDENT
        parts = {"icon": QRect(x, mid - icon // 2, icon, icon)}
        x += icon + ROW_SPACING
        if self.shows_away:
            width = QFontMetrics(small).horizontalAdvance("/")
            parts["slash"] = QRect(x, 0, width, height)
            x += width + ROW_SPACING
        right = self.width() - 5
        for name, shown in (("close", self._show_close), ("audio", self._audible or self._muted)):
            if shown:
                parts[name] = QRect(right - ROW_BUTTON, mid - ROW_BUTTON // 2, ROW_BUTTON, ROW_BUTTON)
                right -= ROW_BUTTON + ROW_SPACING
        if self._badge:
            width = max(16, QFontMetrics(badge_font).horizontalAdvance(self._badge) + 10)
            parts["badge"] = QRect(right - width, mid - 8, width, 16)
            right -= width + ROW_SPACING
        parts["title"] = QRect(x, 0, max(10, right - x), height)
        self.parts = parts

    def _part_at(self, pos):
        for name in ("close", "audio"):
            if name in self.parts and self.parts[name].contains(pos):
                return name
        if self.shows_away and self.parts.get("icon", QRect()).contains(pos):
            return "home"
        return None

    def _set_part(self, part):
        if part == self._part:
            return
        self._part = part
        self.setCursor(Qt.CursorShape.PointingHandCursor if part else Qt.CursorShape.ArrowCursor)
        if self.shows_away:
            self._paint_icon()
        from . import motion

        def step(value):
            self._part_hover = value
            self.update()
        self._part_hover = 0.0 if part else self._part_hover
        motion.animate(self._part_fader, self._part_hover, 1.0 if part in ("close", "audio") else 0.0, step, 90)

    def paintEvent(self, event):
        super().paintEvent(event)  # (its stylesheet's highlight, and the hover fading over it)
        theme = self.browser.theme
        title_font, small, badge_font = self._fonts()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        parts = self.parts
        p.drawPixmap(parts["icon"], self.icon_picture)
        if "title" not in parts:  # (collapsed: an unread badge is a dot on the icon's corner)
            if self._badge:
                corner = parts["icon"].topRight()
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor(theme.accent))
                p.drawEllipse(QRectF(corner.x() - 3, corner.y() - 3, 7, 7))
            p.end()
            return
        if "slash" in parts:
            p.setFont(small)
            p.setPen(_with_alpha(QColor(theme.text), 0.55))
            p.drawText(parts["slash"], Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, "/")
        title = parts["title"]
        color = _with_alpha(QColor(theme.text), 0.72) if self._unloaded else QColor(theme.text)
        self._elided = _draw_title(p, title, self._title, title_font, color, self.devicePixelRatioF(), self._elided)
        if "badge" in parts:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(theme.accent))
            p.drawRoundedRect(QRectF(parts["badge"]), 8, 8)
            p.setFont(badge_font)
            p.setPen(QColor(theme.on_accent))
            p.drawText(parts["badge"], Qt.AlignmentFlag.AlignCenter, self._badge)
        for name in ("audio", "close"):
            if name not in parts:
                continue
            area = QRectF(parts[name])
            if self._pressed == name and self._part == name:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(_with_alpha(QColor(theme.text), 0.10))
                p.drawRoundedRect(area, 6, 6)
            elif self._part == name and self._part_hover > 0.001:
                from .theme import hover_color
                color = hover_color(theme)
                color.setAlphaF(color.alphaF() * self._part_hover)
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(color)
                p.drawRoundedRect(area, 6, 6)
            if name == "close":
                icon = "ph.minus" if self.kind == PINNED else "ph.x"
            else:
                icon = "ph.speaker-slash" if self._muted else "ph.speaker-high"
            inset = (ROW_BUTTON - ROW_BUTTON_ICON) / 2
            _row_icon(icon, theme.text).paint(p, area.adjusted(inset, inset, -inset, -inset).toRect())
        p.end()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._lay_out()

    def event(self, event):
        if event.type() == QEvent.Type.ToolTip:
            pos = event.pos()
            part = self._part_at(pos)
            tip = {"close": "Unload Tab" if self.kind == PINNED else with_yours(for_here("Close Tab (⌘W)"))
                   if self.tab is self.browser.current_tab else "Close Tab",
                   "audio": "Unmute Tab" if self._muted else "Mute Tab",
                   "home": "Back to the pinned page"}.get(part)
            if tip is None and (self.parts.get("title", QRect()).contains(pos) or "title" not in self.parts):
                tip = self._title_tip or ("" if "title" in self.parts or self.browser.store.settings.get(
                    "tab_previews", True) else self.tab.label)  # (collapsed, with no previews: its title)
            if tip:
                QToolTip.showText(event.globalPos(), tip, self, self.parts.get(part or "title", QRect()))
            else:
                QToolTip.hideText()
                event.ignore()
            return True
        return super().event(event)

    def mousePressEvent(self, event):
        part = self._part_at(event.position().toPoint())
        if part and event.button() == Qt.MouseButton.LeftButton:
            self._pressed = part  # (a button's click, not the start of a drag or a click on the row)
            self.update()
            return
        super().mousePressEvent(event)

    def mouseDoubleClickEvent(self, event):
        """On its name or icon: renamed, right there. (On a button, it's two clicks of that.)"""
        plain = not event.modifiers() & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier)
        if event.button() != Qt.MouseButton.LeftButton or not plain or self._part_at(event.position().toPoint()):
            self.mousePressEvent(event)
        elif "title" not in self.parts:
            self.browser.rename_tab(self.tab)
        else:
            from .tab_rename import rename_at
            rename_at(self.browser, self.tab, QRect(self.mapToGlobal(QPoint(0, 0)), self.size()), self.depth, self.shows_away)

    def mouseMoveEvent(self, event):
        self._set_part(self._part_at(event.position().toPoint()))
        if self._pressed:
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        pressed, self._pressed = self._pressed, None
        if pressed:
            self.update()
            if event.button() == Qt.MouseButton.LeftButton and self._part_at(event.position().toPoint()) == pressed:
                {"close": lambda: self.browser.ask_close_tab(self.tab),
                 "audio": lambda: self.browser.toggle_mute(self.tab),
                 "home": lambda: self.browser.go_home(self.tab)}[pressed]()
            return
        super().mouseReleaseEvent(event)

    def set_selected(self, selected):
        if self.selected != selected:
            repolish(self, selected=selected)
        self._update_close()

    def _update_close(self):
        # (the tab you're on shows it while the pointer's anywhere in the sidebar: closing several in a row, each next
        # one's is already there. Away from it, its title has the room)
        visible = self.underMouse() or (self.selected and getattr(getattr(self.browser, "sidebar", None),
                                                                    "pointer_inside", False))
        if self.kind == PINNED:
            visible = visible and self.tab.view is not None
        self._show_close = visible
        self._lay_out()
        self.update()

    def enterEvent(self, event):
        self._update_close()
        self.browser.tab_preview.hover(self)
        if self.browser.is_sleeping(self.tab):
            # Resting on a sleeping tab: it starts waking now, so it's there (or nearly) by the click
            self._waking = QTimer(self, singleShot=True, interval=WAKE_AHEAD_MS,
                                  timeout=lambda: self.browser.wake_ahead(self.tab))
            self._waking.start()
        super().enterEvent(event)  # (HoverFade)

    def leaveEvent(self, event):
        self._set_part(None)
        self._update_close()
        self.browser.tab_preview.leave(self)
        waking = getattr(self, "_waking", None)
        if waking is not None:
            waking.stop()  # (only passing over it)
        super().leaveEvent(event)


class FolderRow(HoverFade, QFrame):
    """A pinned folder: click to open/close, drag to move, right-click for options. Like a TabRow, it draws its
    own icon, name and count (one widget, not four)."""

    def __init__(self, browser, folder, depth=0, parent=None):
        super().__init__(parent)
        self.browser = browser
        self.folder = folder
        self.depth = depth
        self._press_pos = None
        self.setObjectName("TabRow")
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)
        self.setFixedHeight(row_height())
        self.icon_picture = QPixmap()
        self.count_text = ""
        self._elided = None
        self.refresh()

    def refresh(self):
        theme = self.browser.theme
        color = _with_alpha(theme.text, 0.75)
        live = self.folder.live or {}
        if live:  # a Live Folder: what it follows, and how many items are new
            icon = _row_icon("ph.github-logo" if live.get("kind") == "github" else "ph.rss", theme.accent_text)
        elif self._github_section():  # a section of the GitHub folder, or one of your repos
            icon = _row_icon(GITHUB_SECTION_ICONS.get(self.folder.name, "ph.book-bookmark"), color)
        else:  # (its own color and symbol, if you've picked them in its menu)
            tint = QColor(self.folder.color) if self.folder.color else color
            name = self.folder.icon or ("ph.folder-open" if self.folder.expanded else "ph.folder")
            icon = _row_icon(name, tint)
        size = row_icon_size()
        self.icon_picture = icon.pixmap(QSize(size, size), self.devicePixelRatioF())
        self.setAccessibleName(f"{self.folder.name}, folder, {'open' if self.folder.expanded else 'closed'}")
        fresh = sum(1 for t in walk_tabs(self.folder.children) if t.fresh)
        # Only a Live Folder's new items get a count, like Arc; how many tabs a folder holds is in its tooltip
        self.count_text = f"{fresh} new" if fresh else ""
        tip = folder_tip(self.folder)
        said = f"{self.folder.name}\n{tip}".strip() if compact(self.browser) else tip
        if said:
            set_plain_tip(self, said)  # (pages' titles are in it)
        else:
            self.setToolTip("")
            self.setAccessibleDescription("")
        self.update()

    def paintEvent(self, event):
        super().paintEvent(event)  # (its stylesheet's highlight, and the hover fading over it)
        text = QColor(self.browser.theme.text)
        name_font = QFont(self.font())
        name_font.setPixelSize(row_font_size(13))
        name_font.setWeight(QFont.Weight.Medium)
        small = QFont(self.font())
        small.setPixelSize(row_font_size(11))
        height, size = row_height(), row_icon_size()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        if compact(self.browser):  # (collapsed: its icon alone, and a dot if it has something new)
            icon = QRect(self.width() // 2 - size // 2, height // 2 - size // 2, size, size)
            p.drawPixmap(icon, self.icon_picture)
            if self.count_text:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor(self.browser.theme.accent))
                p.drawEllipse(QRectF(icon.right() - 3, icon.top() - 3, 7, 7))
            p.end()
            return
        x = 10 + self.depth * INDENT
        p.drawPixmap(QRect(x, height // 2 - size // 2, size, size), self.icon_picture)
        x += size + ROW_SPACING
        right = self.width() - 10
        if self.count_text:
            width = QFontMetrics(small).horizontalAdvance(self.count_text)
            p.setFont(small)
            p.setPen(_with_alpha(text, 0.55))
            p.drawText(QRect(right - width, 0, width, height), Qt.AlignmentFlag.AlignVCenter, self.count_text)
            right -= width + ROW_SPACING
        width = max(10, right - x)
        self._elided = _draw_title(p, QRect(x, 0, width, height), self.folder.name, name_font, QColor(text),
                                   self.devicePixelRatioF(), self._elided)
        p.end()

    def _github_section(self) -> bool:
        parent = self.browser.store.live_folder_of(self.folder)
        return parent is not None and parent.live.get("kind") == "github"

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._press_pos = event.position().toPoint()

    def mouseMoveEvent(self, event):
        if self._press_pos is None or not (event.buttons() & Qt.MouseButton.LeftButton):
            return
        if (event.position().toPoint() - self._press_pos).manhattanLength() < QApplication.startDragDistance():
            return
        press_pos, self._press_pos = self._press_pos, None
        if self.browser.store.live_folder_of(self.folder):
            return  # (a Live Folder's sub-folder stays where its feed puts it)
        start_drag(self, self.folder.id, press_pos)

    def mouseReleaseEvent(self, event):
        # A click (press + release without dragging) opens or closes the folder
        if event.button() == Qt.MouseButton.LeftButton and self._press_pos is not None:
            self._press_pos = None
            self.browser.toggle_folder(self.folder)

    def contextMenuEvent(self, event):
        self.browser.show_folder_menu(self.folder, event.globalPos())


SWEEP = 24  # (the ring's colors, one for each slice of the way around)


def site_sweep(icon: QIcon, fallback: QColor) -> list[QColor]:
    """The ring around a Favorite, as Dia draws it: each part of the way around takes the color of the part of the
    icon that's that way from its middle (LeetCode's orange at the bottom, its black on the left, its gray line on
    the right; X's red dot at the top right of its black). SWEEP colors, counterclockwise from three o'clock as
    QConicalGradient goes. The icon's outer pixels count for more than its middle; a slice with nothing in it
    takes its neighbors'. An icon with no color in it at all (GitHub's black and white) has `fallback` all round."""
    import math
    image = icon.pixmap(QSize(24, 24)).toImage()
    size = image.width()
    if size < 2:  # (a site's icon of a single dot has no sides)
        return [QColor(fallback)] * SWEEP
    middle = (size - 1) / 2
    sums = [[0.0, 0.0, 0.0, 0.0] for _ in range(SWEEP)]  # weight, red, green, blue
    colorful = 0
    for y in range(image.height()):
        for x in range(size):
            pixel = image.pixelColor(x, y)
            if pixel.alpha() < 128:
                continue
            dx, dy = x - middle, middle - y  # (y up, as the gradient's angles go)
            reach = math.hypot(dx, dy) / middle
            if reach < 0.2:
                continue  # (the very middle is no way round)
            saturation, value = pixel.hsvSaturationF(), pixel.valueF()
            if value < 0.3:
                kind = 0.3  # (black, dark: the icon's own, often, but less than a color)
            elif saturation >= 0.35:
                kind = 1 + 3 * saturation  # (a color: what the ring is for)
                colorful += 1
            elif value > 0.8:
                kind = 0.04  # (white, near white: an icon's background or padding, mostly, which washed rings out)
            else:
                kind = 0.15  # (gray)
            # (outer pixels, and colorful ones, say more about that side)
            weight = reach * reach * kind * pixel.alphaF()
            i = int((math.degrees(math.atan2(dy, dx)) % 360) / 360 * SWEEP) % SWEEP
            total = sums[i]
            total[0] += weight
            total[1] += pixel.red() * weight
            total[2] += pixel.green() * weight
            total[3] += pixel.blue() * weight
    if colorful < 4:
        return [QColor(fallback)] * SWEEP
    colors = [QColor(round(r / w), round(g / w), round(b / w)) if w > 0 else None for w, r, g, b in sums]
    for _ in range(SWEEP):  # (an empty slice: its nearest neighbor's)
        if all(c is not None for c in colors):
            break
        colors = [c or colors[i - 1] or colors[(i + 1) % SWEEP] for i, c in enumerate(colors)]
    if any(c is None for c in colors):
        return [QColor(fallback)] * SWEEP
    # (softened with its neighbors, so it flows round rather than jumping slice to slice)
    soft = []
    for i in range(SWEEP):
        a, b, c = colors[i - 1], colors[i], colors[(i + 1) % SWEEP]
        soft.append(QColor(*(round((getattr(a, part)() + 2 * getattr(b, part)() + getattr(c, part)()) / 4)
                             for part in ("red", "green", "blue"))))
    return soft


def site_color(icon: QIcon, fallback: QColor) -> QColor:
    """A site's main color, from its icon: the average of its colorful pixels, weighted by how colorful (YouTube's
    red, LeetCode's orange). An icon with none (GitHub's black and white) has `fallback`."""
    image = icon.pixmap(QSize(24, 24)).toImage()
    red = green = blue = weight = 0.0
    for y in range(image.height()):
        for x in range(image.width()):
            pixel = image.pixelColor(x, y)
            if pixel.alpha() < 200:
                continue
            saturation, value = pixel.hsvSaturationF(), pixel.valueF()
            if saturation < 0.35 or value < 0.3:
                continue
            w = saturation * value
            red, green, blue, weight = red + pixel.red() * w, green + pixel.green() * w, blue + pixel.blue() * w, weight + w
    if weight < 3:  # (a few stray pixels aren't the site's color)
        return QColor(fallback)
    return QColor(round(red / weight), round(green / weight), round(blue / weight))


class FavoriteTile(HoverFade, DraggableTab, QToolButton):
    _hover_radius = 14

    def __init__(self, browser, tab, parent=None):
        super().__init__(parent)
        self._init_drag(browser, tab)
        self.setObjectName("FavoriteTile")
        self.setFixedHeight(48)
        self._color_key = self._color = None  # (the site's color, worked out once per icon)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setIconSize(QSize(20, 20))
        self.press = 1.0  # the icon's size while pressed: a little smaller, springing back on release
        tab.changed.connect(self.refresh)
        self.refresh()

    def refresh(self):
        self.setIcon(home_icon(self.tab, self.browser.theme))
        tip = (f"{display_host(self.tab.home_url)}\nNow: {self.tab.label}" if left_its_site(self.tab)
               else self.tab.label)
        unread = self.tab.unread or self.tab.app_unread
        if unread:
            tip += f"\n{unread} unread"  # (the dot shows no number)
        set_plain_tip(self, tip)
        self.setAccessibleName(self.tab.label)
        self.update()  # the unread badge

    def enterEvent(self, event):
        super().enterEvent(event)
        self.browser.tab_preview.hover(self)

    def event(self, event):
        # (its preview says it all, except on the tab you're on, which has none)
        if (event.type() == QEvent.Type.ToolTip and self.browser.tab_preview.enabled
                and self.tab is not self.browser.current_tab):
            QToolTip.hideText()
            event.ignore()
            return True
        return super().event(event)

    def _squeeze(self, size, ms, easing):
        from . import motion

        def step(v):
            self.press = v
            self.update()
        motion.animate(self, self.press, size, step, ms, easing=easing)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            from PyQt6.QtCore import QEasingCurve
            self._squeeze(0.84, 90, QEasingCurve.Type.OutQuad)
        self.browser.tab_preview.dismiss()
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):
        from PyQt6.QtCore import QEasingCurve
        self._squeeze(1.0, 260, QEasingCurve.Type.OutBack)  # (a small overshoot: it springs)
        super().mouseReleaseEvent(event)

    def leaveEvent(self, event):
        self.browser.tab_preview.leave(self)
        if self.press != 1.0:  # (dragged away instead of clicked)
            from PyQt6.QtCore import QEasingCurve
            self._squeeze(1.0, 200, QEasingCurve.Type.OutCubic)
        super().leaveEvent(event)

    def set_selected(self, selected):
        if (self.property("selected") is True) != selected:
            repolish(self, selected=selected)

    def paintEvent(self, event):
        # The tile as styled, then its icon drawn by hand: scaled smoothly while pressed (Qt's own
        # icon sizes are whole points, too coarse for a 3-point squeeze)
        from PyQt6.QtWidgets import QStyle, QStyleOptionToolButton
        option = QStyleOptionToolButton()
        self.initStyleOption(option)
        icon = self.icon()
        option.icon = QIcon()
        painter = QPainter(self)
        self.style().drawComplexControl(QStyle.ComplexControl.CC_ToolButton, option, painter, self)
        self.paint_hover(painter)  # (over the tile, under the icon, fading in and out)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        size = 20 * self.press
        center = QRectF(self.rect()).center()
        target = QRectF(center.x() - size / 2, center.y() - size / 2, size, size)
        ratio = self.devicePixelRatioF()
        picture = icon.pixmap(QSize(20, 20), ratio)
        painter.drawPixmap(target, picture, QRectF(picture.rect()))  # (source: the picture's own pixels)
        painter.end()
        if self.property("selected") is True:
            self._ring(icon)
        badge = self.tab.unread or self.tab.app_unread or ("" if not self.tab.notified else "•")
        if not badge:
            return
        # Something new: a dot on the icon's lower right, ringed in the sidebar's own color (its gradient's middle)
        # so it stands off the icon, as Dia does. The count is in the tooltip, not on a tile this small.
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        center = QRectF(self.rect()).center()
        dot = QRectF(center.x() + 4.5, center.y() + 3.5, 8, 8)
        stops = [QColor(c) for c in self.browser.theme.stops] or [QColor("#000")]
        ring = QColor(*(round(sum(getattr(c, part)() for c in stops) / len(stops)) for part in ("red", "green", "blue")))
        p.setPen(QPen(ring, 2))
        p.setBrush(QColor(self.browser.theme.accent))
        p.drawEllipse(dot)
        p.end()


    def _ring(self, icon):
        """The Favorite you're on, as Dia shows it: a ring in its icon's own colors, each where it is on the icon,
        glowing a little inside, the tile tinted with the site's main color."""
        key = (icon.cacheKey(), QColor(self.browser.theme.text).rgba())
        if key != self._color_key:
            self._color_key = key
            fallback = _with_alpha(self.browser.theme.text, 0.85)
            self._color = (site_sweep(icon, fallback), site_color(icon, fallback))
        sweep_colors, main = self._color
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        tile = QRectF(self.rect())

        def paint(alpha):
            # (around the tile, each part in the color of the icon's part that way, back to the first: no seam)
            sweep = QConicalGradient(tile.center(), 0)
            for i, color in enumerate([*sweep_colors, sweep_colors[0]]):
                color = QColor(color)
                color.setAlphaF(alpha)
                sweep.setColorAt(i / len(sweep_colors), color)
            return QBrush(sweep)

        def ring(inset, width, alpha, fill=None):
            p.setPen(QPen(paint(alpha), width))
            p.setBrush(fill if fill is not None else Qt.BrushStyle.NoBrush)
            radius = 14 - inset
            p.drawRoundedRect(tile.adjusted(inset, inset, -inset, -inset), radius, radius)
        tint = QColor(main)
        tint.setAlphaF(0.14)
        ring(4.5, 3, 0.25, tint)  # (the glow, inside the ring, and the tint)
        ring(1.75, 3.5, 0.95)  # (the ring)
        p.end()


class SpaceDot(Tipped, QToolButton):
    """A Space's button at the bottom of the sidebar. Drop a tab (or several picked tabs) on it to move them to
    that Space, as in Arc; it lights up while one's held over it."""

    def __init__(self, browser, space):
        super().__init__()
        self.browser, self.space = browser, space
        self.setObjectName("SpaceDot")
        self.setAcceptDrops(True)

    def _tabs(self, event) -> list:
        """The tabs being dragged, if they can go to this Space (not Favorites: they're in every Space)."""
        if self.space.id == self.browser.store.active_space_id or not event.mimeData().hasFormat(TAB_MIME):
            return []
        tabs = dragged_tabs(self.browser, event) or [
            self.browser.store.find_tab(bytes(event.mimeData().data(TAB_MIME)).decode())]
        return [t for t in tabs if t is not None and (self.browser.store.locate(t) or (None,))[0] in (TODAY, PINNED)]

    def dragEnterEvent(self, event):
        if self._tabs(event):
            event.acceptProposedAction()
            repolish(self, drop=True)
        else:
            event.ignore()

    def dragMoveEvent(self, event):
        event.acceptProposedAction() if self.property("drop") else event.ignore()

    def dragLeaveEvent(self, event):
        repolish(self, drop=False)

    def dropEvent(self, event):
        repolish(self, drop=False)
        tabs = self._tabs(event)
        if not tabs:
            event.ignore()
            return
        event.acceptProposedAction()
        space = self.space
        # (once the drag's over: moving a tab mid-drag rebuilt the list under it)
        QTimer.singleShot(0, lambda: self.browser.move_tabs_to_space(tabs, space))
        count = len(tabs)
        self.browser.toast(f"Moved {'a tab' if count == 1 else f'{count} tabs'} to {space.name}")


def dragged_tabs(browser, event) -> list:
    """The tabs in a drag of several picked tabs (else [])."""
    data = event.mimeData()
    if not data.hasFormat(TABS_MIME):
        return []
    found = (browser.store.find_tab(i) for i in bytes(data.data(TABS_MIME)).decode().split(","))
    return [t for t in found if t is not None]


class NewTabRow(HoverFade, QFrame):
    def __init__(self, browser, parent=None):
        super().__init__(parent)
        self.browser = browser
        self.setObjectName("TabRow")
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)
        self.setFixedHeight(row_height())
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAccessibleName("New Tab")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 0, 5, 0)
        layout.setSpacing(9)
        self.icon_label = QLabel()
        self.icon_label.setFixedSize(row_icon_size(), row_icon_size())
        self.text_label = QLabel("New Tab")
        layout.addWidget(self.icon_label)
        layout.addWidget(self.text_label, 1)
        self._color = None

    def set_color(self, color):
        self._color = QColor(color)
        size = row_icon_size()
        self.setFixedHeight(row_height())  # (and the tab size, which may have changed)
        self.icon_label.setFixedSize(size, size)
        self.icon_label.setPixmap(qta.icon("ph.plus", color=_with_alpha(color, 0.6)).pixmap(size, size))
        self.text_label.setStyleSheet(f"color: {rgba(color, 150 / 255)}; "
                                      f"font-size: {row_font_size(13)}px;")

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.browser.open_command_bar("new")
