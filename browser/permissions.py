# Site permissions: what websites may use (camera, microphone, screen sharing, location,
# notifications, the clipboard, local fonts), asked the way Arc asks: a card at the top of the page,
# "meet.google.com wants to use your camera and microphone", with Don't Allow and Allow.
#
# Two kinds of answer, stored in two places:
#   - Camera and microphone: Qt never remembers these, so we do, per site, in the settings
#     (store.settings["site_permissions"]), which also puts them in backups. Screen sharing is asked
#     for every time, and then you pick which screen or window to share.
#   - Notifications, location, clipboard and fonts: Qt keeps these itself, per profile, on disk.
#
# A request from a tab you're not looking at waits until you switch to it. Everything you've
# allowed or blocked can be changed in Site Controls (the shield in the URL pill) or in
# Settings → Privacy.

from PyQt6 import sip
from PyQt6.QtCore import QEvent, QObject, QPoint, Qt, QTimer, QUrl
from PyQt6.QtWebEngineCore import QWebEnginePermission, QWebEngineProfile
from PyQt6.QtWidgets import (QDialog, QDialogButtonBox, QFrame, QHBoxLayout, QLabel, QListWidget, QPushButton,
                             QTabWidget, QVBoxLayout)

import qtawesome as qta

from . import motion, prompt_fit, prompt_keys, webengine
from .shortcuts import for_here
from .theme import stylesheet

T = QWebEnginePermission.PermissionType
# What each permission is called in a prompt, and its icon
KINDS = {
    T.MediaAudioCapture: ("use your microphone", "ph.microphone"),
    T.MediaVideoCapture: ("use your camera", "ph.video-camera"),
    T.MediaAudioVideoCapture: ("use your camera and microphone", "ph.video-camera"),
    T.DesktopVideoCapture: ("share your screen", "ph.monitor"),
    T.DesktopAudioVideoCapture: ("share your screen and its audio", "ph.monitor"),
    T.Geolocation: ("know your location", "ph.map-pin"),
    T.Notifications: ("show notifications", "ph.bell"),
    T.ClipboardReadWrite: ("see what you copy", "ph.clipboard-text"),
    T.LocalFontsAccess: (for_here("use the fonts installed on this Mac"), "ph.text-aa"),
}
# Answers we remember ourselves (Qt forgets them); screen sharing deliberately isn't one of them
REMEMBERED = {T.MediaAudioCapture, T.MediaVideoCapture, T.MediaAudioVideoCapture}
ARM_MS = 600  # a new question on the card: how long before Allow can be clicked
SCREEN = {T.DesktopVideoCapture, T.DesktopAudioVideoCapture}
SETTING = "site_permissions"


def origin_key(url: QUrl) -> str:
    """"https://meet.google.com" — the scheme, host and (non-default) port, which is what a rule is for.
    "" for anything that isn't a website (file:, data:…), which share no origin and get no rules."""
    if url.scheme() not in ("http", "https") or not url.host():
        return ""
    return url.adjusted(QUrl.UrlFormattingOption.RemovePath | QUrl.UrlFormattingOption.RemoveQuery |
                        QUrl.UrlFormattingOption.RemoveFragment | QUrl.UrlFormattingOption.RemoveUserInfo
                        ).toString(QUrl.ComponentFormattingOption.FullyEncoded).rstrip("/")


def capture_rule(settings: dict, origin: str, type_name: str) -> str | None:
    """"allow", "block" or None (ask) for a camera/microphone permission on a site."""
    return settings.get(SETTING, {}).get(origin, {}).get(type_name)


def set_capture_rule(settings: dict, origin: str, type_name: str, value: str | None):
    rules = settings.setdefault(SETTING, {})
    site = rules.setdefault(origin, {})
    if value is None:
        site.pop(type_name, None)
    else:
        site[type_name] = value
    if not site:
        rules.pop(origin, None)


def describe(types) -> str:
    """One phrase for several requests at once: "use your camera and microphone"."""
    types = set(types)
    if {T.MediaAudioCapture, T.MediaVideoCapture} <= types:
        types = (types - {T.MediaAudioCapture, T.MediaVideoCapture}) | {T.MediaAudioVideoCapture}
    phrases = [KINDS[t][0] for t in sorted(types, key=lambda t: t.value) if t in KINDS]
    return " and ".join(phrases) if len(phrases) < 3 else ", ".join(phrases[:-1]) + " and " + phrases[-1]


class PermissionPrompt(QFrame):
    """The card at the top of the page."""

    def __init__(self, manager, view, host, origin):
        super().__init__(host)
        self.manager, self.view, self.host_widget, self.origin = manager, view, host, origin
        self.setObjectName("PermissionPrompt")
        self.icon = QLabel()
        self.text = QLabel()
        self.text.setTextFormat(Qt.TextFormat.RichText)
        self.text.setWordWrap(True)
        deny = QPushButton("Don't Allow")
        allow = self.allow = QPushButton("Allow")
        allow.setObjectName("PermissionAllow")
        self.shown: set = set()  # what the card asks about now: only that is answered
        allow.setDefault(True)
        close = QPushButton()
        close.setObjectName("PermissionClose")
        close.setIcon(qta.icon("ph.x", color=manager.browser.theme.panel_text))
        close.setToolTip("Decide later")
        close.setAccessibleName("Decide later")
        deny.clicked.connect(lambda: manager.answer(self, False))
        allow.clicked.connect(lambda: manager.answer(self, True))
        close.clicked.connect(lambda: manager.dismiss(self))
        self.words, self.buttons = QHBoxLayout(), QHBoxLayout()
        for part, widgets in ((self.words, (self.icon, self.text)), (self.buttons, (deny, allow, close))):
            part.setSpacing(10)
            for widget in widgets:
                part.addWidget(widget, 1 if widget is self.text else 0)
        prompt_fit.rows(self, self.words, self.buttons)
        # One timer, started again by every new question, so an earlier one can't arm a later one
        # (a method, not a lambda holding self: that made a cycle the garbage collector could take apart while the
        # timer still ran, and its next tick then called into freed memory)
        self._arm = QTimer(self, singleShot=True, interval=ARM_MS, timeout=self._armed)
        host.installEventFilter(self)
        prompt_fit.make_way(self, host)

    def _armed(self):
        self.allow.setEnabled(True)

    def update_text(self, types):
        if set(types) != self.shown:
            # It's asking something new (or for the first time): a moment before Allow can be clicked, so
            # a page can't change the question under a click meant for the last one
            self.shown = set(types)
            self.allow.setEnabled(False)
            self._arm.start()
        host = QUrl(self.origin).host().removeprefix("www.") or "This page"
        self.text.setText(f"<b>{prompt_fit.breakable(host)}</b> wants to {describe(types)}")
        icon = KINDS.get(min(types, key=lambda t: t.value), ("", "ph.shield-check"))[1]
        self.icon.setPixmap(qta.icon(icon, color=self.manager.browser.theme.accent_text).pixmap(20, 20))
        self.place()

    def place(self):
        start, room = prompt_fit.clear(self.host_widget)
        prompt_fit.fit(self, self.words, self.buttons, self.icon, max(min(560, room - 40), 280))
        left = start + (room - self.width()) // 2
        prompt_fit.put(self, QPoint(left, prompt_fit.below_find(self.host_widget, left, self.width())))
        # The page area is shared by every tab: only show while the asking tab is the one on screen
        if webengine.in_sight(self.view) and not self.isVisible() and not getattr(self, "_shown_once", False):
            self._shown_once = True
            motion.fade(self, True, motion.NORMAL)
            prompt_keys.shown(self)  # (VoiceOver says it; ⌥⇧⌘A reaches it)  # the first time, it eases in
        else:
            self.setVisible(webengine.in_sight(self.view))
        self.raise_()

    def eventFilter(self, obj, event):
        if obj is self.host_widget and event.type() == QEvent.Type.Resize:
            self.place()
        return False


def screen_choices(request) -> list[tuple[str, str]]:
    """What a site can be shown: ("screen:0", "Screen: Built-in Display"), … then the windows."""
    found = []
    for kind, label, model in (("screen", "Screen", request.screensModel()), ("window", "Window", request.windowsModel())):
        for row in range(model.rowCount()):
            found.append((f"{kind}:{row}", f"{label}: {model.data(model.index(row, 0)) or f'{label} {row + 1}'}"))
    return found


class ScreenPicker(QDialog):
    """Which screen or window to share (after the site was allowed to ask)."""

    def __init__(self, request, origin, theme, parent):
        super().__init__(parent)
        self.request = request
        self.setWindowTitle("Share Your Screen")
        self.setStyleSheet(stylesheet(theme))
        self.setProperty("panel", True)
        self.resize(420, 360)
        layout = QVBoxLayout(self)
        intro = QLabel(f"Choose what <b>{QUrl(origin).host()}</b> can see:")
        intro.setTextFormat(Qt.TextFormat.RichText)
        layout.addWidget(intro)
        self.tabs = QTabWidget()
        self.lists = []
        for label, model in (("Screens", request.screensModel()), ("Windows", request.windowsModel())):
            listing = QListWidget()
            for row in range(model.rowCount()):
                listing.addItem(str(model.data(model.index(row, 0)) or f"{label[:-1]} {row + 1}"))
            if listing.count():
                listing.setCurrentRow(0)
            listing.itemDoubleClicked.connect(lambda _item: self.accept())
            self.tabs.addTab(listing, label)
            self.lists.append((listing, model))
        layout.addWidget(self.tabs)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        share = buttons.addButton("Share", QDialogButtonBox.ButtonRole.AcceptRole)
        share.setDefault(True)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def choice(self):
        listing, model = self.lists[self.tabs.currentIndex()]
        row = listing.currentRow()
        return (self.tabs.currentIndex(), model.index(row, 0)) if row >= 0 else None


class PermissionManager(QObject):
    def __init__(self, browser):
        super().__init__(browser)
        self.browser = browser
        self._waiting: dict[int, list] = {}      # id(view) → [(view, permission), …] not answered yet
        self._prompts: dict[int, PermissionPrompt] = {}
        self._asked_on: dict[int, str] = {}      # id(view) → the site its page was on when it asked
        self._capturing: set[int] = set()       # id(view) of pages given the camera, microphone or screen

    @property
    def settings(self):
        return self.browser.store.settings

    def attach_profile(self, profile):
        # Notifications, location and the like: Qt remembers the answers, on disk, per profile
        profile.setPersistentPermissionsPolicy(QWebEngineProfile.PersistentPermissionsPolicy.StoreOnDisk)

    def attach(self, view):
        page = view.page()
        page.permissionRequested.connect(lambda permission, v=view: self._requested(v, permission))
        page.desktopMediaRequested.connect(lambda request, v=view: self._pick_screen(v, request))
        view.destroyed.connect(lambda _=None, key=id(view): self._forget(key))
        page.urlChanged.connect(lambda url, v=view: self._moved(v, url))

    def _moved(self, view, url):
        """Another site's page now: what the last one asked for goes with it. (Its question stayed up over the next site,
        and Allow there was for the one you'd left.)"""
        asked = self._asked_on.get(id(view))
        if asked is None or asked == origin_key(url):
            return  # (the same site: an app moving about in itself, still asking)
        self._waiting.pop(id(view), None)
        self._asked_on.pop(id(view), None)
        self._close_prompt(id(view))

    def is_capturing(self, view) -> bool:
        """Whether the page was given the camera, microphone or a screen (so it shouldn't be put to sleep)."""
        return id(view) in self._capturing

    def _grant(self, view, permission):
        if permission.permissionType() in REMEMBERED:
            self._capturing.add(id(view))
        permission.grant()

    def _told(self, view, permission, answer):
        """For the privacy report."""
        self.browser.site_asked(view.page(), permission.permissionType().name, answer, permission.origin())

    # --- Requests --------------------------------------------------------------------------------

    def _requested(self, view, permission):
        # Qt passes a temporary that's gone once this returns; keep our own copy to answer later
        permission = QWebEnginePermission(permission)
        kind = permission.permissionType()
        if kind == T.MouseLock:
            permission.grant()  # games and 3D viewers; Esc always gets out
            return
        if kind not in KINDS:
            permission.deny()
            self._told(view, permission, "refused")
            return
        origin = origin_key(permission.origin())
        private = view.page().profile().isOffTheRecord()
        if private and kind == T.Notifications:
            # (shown, a private site's notifications went to macOS' Notification Center, kept on disk, with its name
            # and what it said, past Do Not Disturb: there's nowhere private for them to go)
            permission.deny()
            return
        if kind in REMEMBERED and origin and not private:  # (a private window asks afresh: as in Chrome's Incognito)
            rule = capture_rule(self.settings, origin, kind.name)
            if rule == "allow":
                self._grant(view, permission)
                self._told(view, permission, "given")
                return
            if rule == "block":
                permission.deny()
                self._told(view, permission, "refused")
                return
        # (asked again after a reload: the old request's dead, and this one's the one to answer)
        waiting = self._waiting[id(view)] = [(v, p) for v, p in self._waiting.get(id(view), []) if p.isValid()]
        if any(origin_key(p.origin()) == origin and p.permissionType() == kind for _v, p in waiting):
            return  # already asking
        waiting.append((view, permission))
        self._asked_on[id(view)] = origin_key(view.page().url())
        if webengine.in_sight(view):
            self._show(view)
        else:
            tab = next((t for t in self.browser.store.all_tabs() if t.view is view), None)
            if tab is not None:
                self.browser.toast(f"{tab.label} wants to {describe([kind])} — switch to it to answer")

    def flush(self, view):
        """A view just came on screen: ask about anything it requested while hidden, and hide the
        prompts of the tabs that went off screen."""
        for prompt in list(self._prompts.values()):
            if not sip.isdeleted(prompt) and not sip.isdeleted(prompt.view):
                prompt.setVisible(webengine.in_sight(prompt.view))
        if view is not None and self._waiting.get(id(view)):
            self._show(view)

    def _show(self, view):
        waiting = [(v, p) for v, p in self._waiting.get(id(view), []) if p.isValid()]
        self._waiting[id(view)] = waiting
        if not waiting:
            self._close_prompt(id(view))
            return
        origin = origin_key(waiting[0][1].origin())
        same_site = [p.permissionType() for _v, p in waiting if origin_key(p.origin()) == origin]
        prompt = self._prompts.get(id(view))
        if prompt is None or prompt.origin != origin:
            self._close_prompt(id(view))
            prompt = self._prompts[id(view)] = PermissionPrompt(self, view, self._host_for(view), origin)
        prompt.update_text(same_site)

    def _host_for(self, view):
        """Where the prompt goes: over the main window's page area, or a Little window's or Peek's card."""
        widget = view
        while widget is not None:
            if widget is self.browser.content:
                return widget
            widget = widget.parentWidget()
        return view.parentWidget() or view

    def answer(self, prompt, allow):
        key = id(prompt.view)
        # Only what the card was showing: something asked since waits for a card of its own
        answered = [(v, p) for v, p in self._waiting.get(key, [])
                    if origin_key(p.origin()) == prompt.origin and p.permissionType() in prompt.shown]
        for view, permission in answered:
            kind = permission.permissionType()
            if permission.isValid():
                self._told(view, permission, "given" if allow else "refused")
                self._grant(view, permission) if allow else permission.deny()
            # A private window's answers last as long as its page: remembering them would be a record
            if kind in REMEMBERED and prompt.origin and not view.page().profile().isOffTheRecord():
                set_capture_rule(self.settings, prompt.origin, kind.name, "allow" if allow else "block")
        if any(p.permissionType() in REMEMBERED for _v, p in answered):
            self.browser.store.schedule_save()
        self._waiting[key] = [w for w in self._waiting.get(key, []) if w not in answered]
        self._close_prompt(key)
        self._show(prompt.view)  # another site's request may be waiting behind it

    def dismiss(self, prompt):
        """× : decide later. The page hears "no" for now (it would otherwise wait forever, and can't ask
        again), but nothing is remembered, so it can ask next time."""
        key = id(prompt.view)
        dismissed = [(v, p) for v, p in self._waiting.get(key, []) if origin_key(p.origin()) == prompt.origin]
        for view, permission in dismissed:
            if not permission.isValid():
                continue
            self._told(view, permission, "refused")
            permission.deny()
            if QWebEnginePermission.isPersistent(permission.permissionType()):
                view.page().profile().queryPermission(permission.origin(), permission.permissionType()).reset()
        self._waiting[key] = [w for w in self._waiting.get(key, []) if w not in dismissed]
        self._close_prompt(key)
        self._show(prompt.view)

    def _close_prompt(self, key):
        prompt = self._prompts.pop(key, None)
        if prompt is not None:
            prompt.host_widget.removeEventFilter(prompt)
            motion.leave(prompt)  # (gone now, not when Qt next gets round to deleting it)
            prompt.deleteLater()

    def _forget(self, key):
        self._waiting.pop(key, None)
        self._asked_on.pop(key, None)
        self._capturing.discard(key)
        self._close_prompt(key)

    def _pick_screen(self, view, request):
        origin = origin_key(view.page().url())
        from . import forms
        choices = screen_choices(request)
        if choices:
            self._picking = request  # (kept till it's answered: Qt cancels a request nothing holds)

            def share(_, values):
                kind, _sep, row = str(values.get("what", "")).partition(":")
                model = request.screensModel() if kind == "screen" else request.windowsModel()
                if row.isdigit() and int(row) < model.rowCount():
                    (request.selectScreen if kind == "screen" else request.selectWindow)(model.index(int(row), 0))
                    self._capturing.add(id(view))
                    self._answered = True

            def closed():
                if not getattr(self, "_answered", False):
                    request.cancel()
                self._picking, self._answered = None, False
            self._answered = False
            form = forms.open_form(
                self.browser, "Share Your Screen",
                [forms.section({"id": "what", "kind": "menu", "label": "Share", "value": choices[0][0],
                                "options": [{"value": v, "label": label} for v, label in choices]},
                               footer=f"{QUrl(origin).host()} will see it until you stop sharing.")],
                [{"id": "cancel", "label": "Cancel", "role": "cancel"}, {"id": "share", "label": "Share", "role": "default"}],
                share, width=440, height=230, on_closed=closed)
            if form is not None:
                return
            self._picking = None
        picker = ScreenPicker(request, origin, self.browser.theme, self.browser)
        if picker.exec() == QDialog.DialogCode.Accepted and picker.choice() is not None:
            which, index = picker.choice()
            (request.selectScreen if which == 0 else request.selectWindow)(index)
            self._capturing.add(id(view))
        else:
            request.cancel()

    # --- Site Controls / Settings ------------------------------------------------------------------

    def rules_for(self, profile, origin) -> list[tuple[str, object, str]]:
        """(label, permission type, "allow"/"block") for everything decided about a site."""
        out = []
        for type_name, value in self.settings.get(SETTING, {}).get(origin, {}).items():
            kind = getattr(T, type_name, None)
            if kind in KINDS:
                out.append((KINDS[kind][0], kind, value))
        for permission in profile.listPermissionsForOrigin(QUrl(origin)):
            kind = permission.permissionType()
            state = permission.state()
            if kind in KINDS and state != QWebEnginePermission.State.Ask:
                out.append((KINDS[kind][0], kind, "allow" if state == QWebEnginePermission.State.Granted else "block"))
        return out

    def set_rule(self, profile, origin, kind, value):
        """value: "allow", "block" or None (ask next time)."""
        if kind in REMEMBERED:
            if profile.isOffTheRecord():
                return  # (a private window's Site Controls remember nothing, nor change what other windows do)
            set_capture_rule(self.settings, origin, kind.name, value)
            self.browser.store.schedule_save()
            return
        permission = profile.queryPermission(QUrl(origin), kind)
        if value is None:
            permission.reset()
        elif value == "allow":
            permission.grant()
        else:
            permission.deny()

    def reset_site(self, profile, origin):
        if not profile.isOffTheRecord():
            self.settings.get(SETTING, {}).pop(origin, None)
        for permission in profile.listPermissionsForOrigin(QUrl(origin)):
            permission.reset()
        self.browser.store.schedule_save()

    def all_rules(self) -> list[tuple[str, str, object, str, object]]:
        """(origin, label, type, value, profile or None) across settings and every profile, for Settings."""
        out = []
        for origin, rules in self.settings.get(SETTING, {}).items():
            for type_name, value in rules.items():
                kind = getattr(T, type_name, None)
                if kind in KINDS:
                    out.append((origin, KINDS[kind][0], kind, value, None))
        for name in self.browser.profile_names():
            profile = self.browser._profiles.get(name)
            if profile is None:
                continue
            for permission in profile.listAllPermissions():
                kind, state = permission.permissionType(), permission.state()
                if kind in KINDS and state != QWebEnginePermission.State.Ask:
                    out.append((origin_key(permission.origin()), KINDS[kind][0], kind,
                                "allow" if state == QWebEnginePermission.State.Granted else "block", profile))
        return sorted(out, key=lambda r: (r[0], r[1]))
