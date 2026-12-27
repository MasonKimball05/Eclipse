# Web notifications and unread badges.
#
#   - Notifications from sites you've allowed (Gmail, Slack, Calendar…) appear as banners in the
#     top-right corner of the window; click one to go to its tab. In the background, the Dock icon
#     bounces. Do Not Disturb (Settings → Tabs, or the command bar) keeps the banners away.
#   - Pinned tabs and Favorites show the unread count a site puts in its title ("(3) Inbox"), Arc
#     style, even after Tidy Tab Titles renamed the tab; the Dock icon shows the total.

import re

from PyQt6 import sip
from PyQt6.QtCore import QObject, QPoint, Qt, QTimer, QUrl
from PyQt6.QtGui import QImage, QPixmap
from PyQt6.QtWidgets import QApplication, QFrame, QHBoxLayout, QLabel, QToolButton, QVBoxLayout

import qtawesome as qta

from . import macos, motion, prompt_fit
from .models import display_host, walk_tabs
from .theme import letter_icon

BANNER_MS = 6000
MAX_BANNERS = 3
_LEADING = re.compile(r"^\s*[(\[](\d{1,4}\+?)[)\]]\s")      # "(3) WhatsApp", "[12] Feed"
_INBOX = re.compile(r"\b(?:Inbox|Unread)\s*\((\d{1,4}\+?)\)")  # "Inbox (12) - you@gmail.com - Gmail"


def unread_count(title: str) -> str | None:
    """The unread count a site shows in its title, as text ("3", "99+", or "•" for Slack's
    "* " / "! " marks), or None."""
    if not title:
        return None
    m = _LEADING.match(title) or _INBOX.search(title)
    if m:
        n = int(m.group(1).rstrip("+"))
        if n == 0 or (m.re is _LEADING and 1900 <= n <= 2099 and not m.group(1).endswith("+")):
            return None  # nothing unread, or "(2026) the year in review"
        return m.group(1)
    if title.startswith(("* ", "! ")):  # Slack: unread messages / mentions
        return "•"
    return None


class Banner(QFrame):
    def __init__(self, center, notification, tab, parent):
        super().__init__(parent)
        self.center, self.notification, self.tab = center, notification, tab
        self.setObjectName("NotificationBanner")
        self.setFixedWidth(340)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        row = QHBoxLayout(self)
        row.setContentsMargins(12, 10, 6, 10)
        row.setSpacing(10)
        icon = self.icon = QLabel()
        image = notification.icon()
        theme = getattr(parent.window(), "notice_theme", None) or center.browser.theme  # (a private window's own)
        origin = getattr(notification, "where", "") or display_host(notification.origin().toString())
        pixmap = QPixmap.fromImage(image) if not image.isNull() else letter_icon(origin, theme.accent).pixmap(32, 32)
        icon.setPixmap(pixmap.scaled(28, 28, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
        icon.setAlignment(Qt.AlignmentFlag.AlignTop)
        text = QVBoxLayout()
        text.setSpacing(2)
        title = QLabel(notification.title() or origin)
        title.setObjectName("BannerTitle")
        title.setTextFormat(Qt.TextFormat.PlainText)  # sites write these: never rich text
        body = self.body = QLabel(notification.message())
        body.setObjectName("BannerBody")
        body.setTextFormat(Qt.TextFormat.PlainText)
        body.setWordWrap(True)
        site = QLabel(origin)
        site.setObjectName("BannerSite")
        text.addWidget(title)
        if notification.message():
            text.addWidget(body)
        text.addWidget(site)
        close = QToolButton()
        close.setObjectName("BannerClose")
        close.setIcon(qta.icon("ph.x", color=theme.panel_text))
        close.setToolTip("Dismiss")
        close.setAccessibleName("Dismiss")
        close.clicked.connect(lambda: center.dismiss(self, close_it=True))
        row.addWidget(icon)
        row.addLayout(text, 1)
        row.addWidget(close, 0, Qt.AlignmentFlag.AlignTop)
        # Owned by the banner, so it can't fire after the banner's gone (and a method, not a lambda holding the
        # banner: that made a cycle the garbage collector could take apart while the timer still ran)
        self._timer = QTimer(self, singleShot=True, interval=BANNER_MS, timeout=self._expire)
        self._timer.start()

    def _expire(self):
        self.center.dismiss(self)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.center.clicked(self)


class TabBanner(Banner):
    """A link opened in a new tab behind the page you're on: click it to go there. Its name and icon come as the page
    loads."""

    class About:
        """What Banner asks of a site's notification, about the tab."""

        def __init__(self, tab):
            self.tab = tab

        icon = staticmethod(QImage)
        origin = lambda self: QUrl(self.tab.url)
        title = staticmethod(lambda: "Opened in a New Tab")
        message = lambda self: self.tab.title or display_host(self.tab.url)
        click = close = staticmethod(lambda: None)

    def __init__(self, center, tab, parent, go=None):
        super().__init__(center, self.About(tab), tab, parent)
        self.go = go  # (to one that's in no Space: a private window's)
        self.setAccessibleName("Opened in a New Tab: go to it")
        tab.changed.connect(self._told_more)
        self._told_more()

    def _told_more(self):
        said = self.fontMetrics().elidedText(self.notification.message(), Qt.TextElideMode.ElideRight, 480)  # (two lines)
        if said != self.body.text():
            self.body.setText(said)
            self.center.relayout()
        if (icon := self.tab.icon) is not None and not icon.isNull():
            self.icon.setPixmap(icon.pixmap(28, 28))


LIVE_KEPT = 20  # (notifications held while they might still be clicked)


class NotificationCenter(QObject):
    def __init__(self, browser):
        super().__init__(browser)
        self.browser = browser
        self._live = []      # notifications kept alive while they're showing
        self._banners = []
        self._badge = None   # (what the Dock shows: set again only when it changes)
        # Counted again as tabs come and go: only on a title's change, an unpinned, closed or deleted tab's count
        # stayed on the Dock till another's title changed
        browser.store.structure_changed.connect(self.update_dock)
        browser.store.structure_changed.connect(self._drop_closed)

    @property
    def do_not_disturb(self) -> bool:
        return self.browser.store.settings.get("notifications_dnd", False)

    def attach_profile(self, profile):
        profile.setNotificationPresenter(lambda notification, p=profile: self.present(p, notification))

    def present(self, profile, notification):
        # (kept while its banner shows: most sites never close theirs, so held on to, every one stayed till quitting)
        self._live = [*self._live[-(LIVE_KEPT - 1):], notification]
        notification.closed.connect(self._closed)  # not a lambda holding it, which would keep it alive
        notification.show()
        tab = self._tab_for(profile, notification)
        if tab is not None:
            tab.notified = True
            tab.changed.emit()
        if self.do_not_disturb:
            return  # (no banner, nor the Dock bouncing on and on till you came back: it did, before)
        if not self.browser.isActiveWindow():
            QApplication.alert(self.browser, 0)  # bounce the Dock icon until you look
        banner = Banner(self, notification, tab, self.browser.content)
        self._add(banner)

    def _add(self, banner):
        self._banners.insert(0, banner)
        for old in self._banners[MAX_BANNERS:]:
            self.dismiss(old)
        self._place(glide=True)

    def tab_opened(self, tab, view=None, over=None, go=None):
        """A link in `view` opened in `tab`, behind: said where you clicked it (Do Not Disturb or not: you just did it).
        One at a time: the last."""
        for old in [b for b in self._banners if isinstance(b, TabBanner)]:
            self.dismiss(old)
        browser = self.browser
        window = view.window() if view is not None else browser
        if over is not None:
            pass
        elif window is not browser.window():
            over = getattr(window, "card", None)  # (a Little window's page)
        elif browser.peek.isVisible():
            over = browser.centralWidget()  # (Peek covers the page's part, with what's in it)
        self._add(TabBanner(self, tab, over or browser.content, go))

    def tab_seen(self, tab):
        """You've gone to it some other way."""
        for banner in [b for b in self._banners if isinstance(b, TabBanner) and not sip.isdeleted(b) and b.tab is tab]:
            self.dismiss(banner)

    def _drop_closed(self):
        for banner in [b for b in self._banners if isinstance(b, TabBanner) and b.go is None
                       and self.browser.store.locate(b.tab) is None]:
            self.dismiss(banner)

    def _closed(self):
        notification = self.sender()
        self._live = [n for n in self._live if n is not notification]
        for banner in [b for b in self._banners if getattr(b, "notification", None) is notification]:
            self.dismiss(banner)  # (the site took it back: a call answered elsewhere, say; its banner stayed up)

    def _tab_for(self, profile, notification):
        """The tab the notification came from, looked up now (the tab may have moved since)."""
        exact = notification.exact_url() if hasattr(notification, "exact_url") else None
        if exact is not None:
            # (a Watched Page's: that page. By site, the banner went to another of its pages, and click() opened the
            # watched one behind it)
            return next((t for t in self.browser.store.all_tabs() if t.url == exact), None)
        host = display_host(notification.origin().toString())
        tabs = [t for t in self.browser.store.all_tabs()
                if hasattr(t.view, "page") and t.view.page().profile() is profile and display_host(t.url) == host]
        current_space = set(map(id, self.browser.store.visible_tabs()))
        tabs.sort(key=lambda t: id(t) not in current_space)
        return tabs[0] if tabs else None

    def _place(self, glide=False):
        """`glide`: one came or went, so the others move to their new places (the window resized: they're put there)."""
        content = self.browser.content
        self._banners = [b for b in self._banners if not sip.isdeleted(b)]  # (a Little window went, and its with it)
        down = {}  # {what they're over: how far down the next goes}
        for banner in self._banners:
            over = banner.parentWidget()
            within = content.geometry() if over is content else over.rect()
            covered = content.covered()[1] if hasattr(content, "covered") else 0  # (a sidebar out on the right)
            corner = QPoint(within.width() - (covered if over is content else 0) - 12, 0)
            if over is self.browser.centralWidget():
                corner = content.mapTo(over, QPoint(content.width() - covered - 12, 0))
            y = down.get(over, 12)
            banner.adjustSize()
            left = corner.x() - banner.width()
            if y == 12:
                y = prompt_fit.below_find(over, left, banner.width())
            prompt_fit.put(banner, QPoint(left, corner.y() + y), glide)
            if not banner.isVisible():
                motion.fade(banner, True, motion.NORMAL)  # new ones fade in; the rest just move down
            banner.raise_()
            down[over] = y + banner.height() + 8

    def relayout(self, glide=False):
        if self._banners:
            self._place(glide)

    def clicked(self, banner):
        if (go := getattr(banner, "go", None)) is not None:
            self.dismiss(banner)
            go()
            return
        tab = banner.tab if banner.tab is not None and self.browser.store.locate(banner.tab) else None
        banner.notification.click()
        if tab is not None:
            self.browser.activate_tab(tab)
        self.browser.bring_to_front()
        self.dismiss(banner)

    def dismiss(self, banner, close_it=False):
        if banner not in self._banners:
            return
        self._banners.remove(banner)
        if sip.isdeleted(banner):
            return
        self._live = [n for n in self._live if n is not banner.notification]
        if close_it:
            banner.notification.close()
        motion.leave(banner)
        banner.deleteLater()
        self._place(glide=True)

    # --- Unread badges ---------------------------------------------------------------------------

    def title_changed(self, tab):
        tab.unread = unread_count(tab.title)
        self.update_dock()

    def update_dock(self):
        total, dot = 0, False
        store = self.browser.store
        for tab in list(store.favorites) + [t for s in store.everywhere for t in walk_tabs(s.pinned)]:
            count = getattr(tab, "unread", None) or getattr(tab, "app_unread", None)
            if count == "•":
                dot = True
            elif count:
                total += int(count.rstrip("+"))
        badge = str(total) if total else "•" if dot else ""
        if badge != self._badge:
            self._badge = badge
            macos.set_dock_badge(badge)
