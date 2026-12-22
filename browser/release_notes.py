# Release notes in full, by the part of the app each is about: What's New (whats_new.py) is the glance after an update,
# this is where its All the Details… button goes (and Help → Release Notes, and ⌘T). On the left the parts that
# changed, with a dot till you've looked at each; on the right what's new, changed and fixed in the one you pick.
#
# Adding a note is one line in NOTES, under the version and the part it's about:
#
#     # 26.1.9.0                    the version, newest first
#     ## Sidebar                    a part, one of AREAS (tests/test_release_notes.py says if it isn't)
#     + Something new.              + new, ~ changed, ! fixed
#     ! Something fixed. A long one
#       carries on, indented.
#     + [mine] About the maker's own apps: only on the maker's copy.
#
# `**bold**`, `*italics*` and `code` work in them. The order they're written in is the order they show in.

from PyQt6.QtCore import QObject, Qt
from PyQt6.QtWidgets import (QDialogButtonBox, QHBoxLayout, QListWidget, QListWidgetItem, QTextBrowser, QVBoxLayout,
                             QWidget)

from . import brand, native
from .feedback import version as app_version
from .motion import FadesIn
from .shortcuts import for_here
from .theme import quiet_scrollbars, stylesheet

MINE = "[mine]"
SEEN = "release_notes_seen"  # {"version": the notes', "areas": the parts looked at}
RUNNING, BEFORE = "version_running", "version_before"  # (which version this is, and the one it was updated from)

# The parts: (name, its icon as SF Symbols has it, the page of Settings that's about it, if one is)
AREAS = [
    ("Sidebar", "sidebar.left", "general"),
    ("Tabs", "square.on.square", "tabs"),
    ("Start Page", "house", "tabs"),
    ("Search", "magnifyingglass", ""),
    ("Ask About This Page", "sparkles", ""),
    ("Passkeys", "person.badge.key", "passwords"),
    ("Ad Blocking", "shield", "privacy"),
    ("Downloads", "arrow.down.circle", "downloads"),
    ("Importing", "square.and.arrow.down", "general"),
    ("Updates", "arrow.triangle.2.circlepath", "general"),
    ("Windows", "pc", ""),
    ("General", "gearshape", "general"),
]
KINDS = {"+": ("new", "New"), "~": ("changed", "Changed"), "!": ("fixed", "Fixed")}

NOTES = """
# 26.1.9.2

## Sidebar
~ The hidden sidebar sits closer to the window's edge when it's out, with the same space on both sides inside it.
+ *New Space* has everything a Space can: up to three colors, light or dark, an icon, a profile and its start page. The
  window shows the colors as you pick them.
~ The *Toggle Sidebar* button has a rounder icon, like the ones beside it.

## Start Page
~ The start page is on in every Space unless you turn it off there: right-click the Space's name. The switch in Settings
  now sets every Space at once. If you'd turned it off for all of them, it's back: turn it off again there.
! With the sidebar hidden, the start page is in the middle of the room beside it. It was up against it.

## Importing
! Importing from Arc again no longer adds a second copy of a Favorite you'd gone on to another page in. Neither does
  *Keep Both* when you turn on sync.

## Windows
+ Little windows show the page's title beside the site. Point at the address for the whole of it, *Site Settings* and
  *Copy Link*.
+ Choose where a Little window's page goes: the arrow beside *Open* lists your Spaces and Split View.
+ Find (⌘F) works in Little windows.
+ The pin in a Little window keeps it on top of your other apps.
+ Reader View, *Listen to This Page* and *Ask About This Page* work in Little windows, from the three dots or their keys.
+ Links from other apps can open in the Little window you already have, instead of one each: *Settings → General*.
+ A site's links can always open as a tab: the three dots in its Little window. *Site Settings* turns it off again.
~ Little windows open wider, where you last left one, and at the size you gave that site's. A sign-in popup gets the size it asked for.
~ Little windows have a Forward button, a loading bar in your Space's color, and slimmer edges.
! A download started in a Little window is mentioned there. It was said in the main window, behind it.
! A Little window's words follow when your Space changes color, or between light and dark.

## General
~ With the top bar on, the hidden sidebar comes out as one card, up to the top of the window: behind the window's
  buttons and your Space's name, with the page's shade going on behind it.
! The top bar's shade stays off the page when no tab is open.
! The window's buttons are level with the rest of the top bar.
! The plain address in the top bar shows its icon again, with the red warning for a site whose certificate isn't right.
! The app icon you picked stays in the Dock while Eclipse is closed or updating. It went back to the gold one.

# 26.1.9.1

## General
~ The top bar shows where the sidebar ends: the part over the page is a shade of its own, joined to the page, with Back,
  Forward, Reload and the address in it. It stays put while the hidden sidebar slides in and out.
~ Buttons and menus in Settings are easier to see in dark mode.
! *Classic Settings…* has a bar of its own at the bottom of Settings. It was drawn over the last page's name.
! The top bar's Add button can be read in light mode when your Mac is in dark mode.
! Payment Cards has its icon in Settings.

# 26.1.9.0

## Sidebar
+ Your Space's name sits at the top, beside the window's buttons. Click it to edit the Space or, with more than one
  profile, to go to another. Settings → General can put it back over the tabs.
+ Drag the sidebar out to 500 points, from 420. More Spaces, Favorites and buttons show as there's room.
+ The hidden sidebar can be resized while it's out over the page: drag its edge, or double-click it to reset.
+ When it's narrow, what there's no room for at the top is in a ⋯: Forward, Reload and Hide Sidebar.
+ A pill points to the tab you're on when it has scrolled out of sight. Click it to go there, and again to go back.
+ *Tab size* in Settings sets the size of tab titles in pixels, from 10 to 20. Rows and icons follow. 13 is the
  default, and 15 is close to Arc's.
~ Archived Tabs and Downloads moved from the bottom of the sidebar into the search button there, so at least three
  Spaces show. Right-click the button for the archive's menu.
~ Favorites are rounder and bigger, three to a line, and the one you're on has a ring in its site's own colors.
~ An open folder is one card around its tabs.
! A tab held over where it already is lights up there. The sidebar used to make room for it beside itself, as if it
  would move.
! The top row lines up with the window's buttons every time. It could sit a few points above them.

## Tabs
+ *Mute This Site*: right-click a tab that's playing, or turn off Sound in Site Settings. The site stays quiet in every
  tab until you unmute it.
+ A tab's preview has a play or pause button when the tab has something playing or paused.
! A link flicked quickly on a busy page no longer sticks to the pointer and holds the window until you click.

## Start Page
+ ⇧⌘H goes to the start page with your tabs left open, and again goes back.
+ Right-click it, or go to Settings → Tabs, to hide its parts: the Space's name, the search box, most visited, recently
  closed.
+ It offers to make Eclipse your default browser, until it is or you close the offer.

## Search
+ The magnifying glass at the bottom of the sidebar (⇧⌘F) lists the tabs you used and closed last. Type to look through
  every Space's tabs and your history.

## Ask About This Page
+ *+ Add tabs or files* brings other tabs and files into the conversation, Word, Excel and PowerPoint files too.
+ Type a follow-up while it's still answering and it's asked next. ■ stops an answer.
+ Ask out loud with the microphone.
+ Keep questions you ask often in the ⚡ menu, or type / and the question's name.
+ Schedule a question to be asked about a page every day, with each answer sent to you.

## Passkeys
~ The card offering your saved accounts is small, in the page's corner, and shows the one you used last first. Saved
  cards and addresses are offered the same way. Drag it wherever you like, and the next one comes up there.
! It no longer comes up for sign-up and newsletter boxes. Its × keeps it away in that tab until you click the field.
+ Sync your passkeys between your computers: with Sync on and a recovery PIN set, turn it on in Settings → Passwords &
  Passkeys on each one. They're locked with your PIN before they leave.
+ They work in sign-in forms embedded in a page, on a company's other domains, and with sites that lock your data with
  a passkey.

## Ad Blocking
! YouTube's checks for an ad blocker no longer find one, so its "ad blockers aren't allowed" message shows less often.

## Importing
+ Settings → General → Import… shows the browsers on your computer. Pick one, then choose what comes with you.
+ Firefox, Zen, Dia, Opera and more join Arc, Chrome and Safari. Any other browser can come from its exported bookmarks
  file.

## Updates
+ *Install When I Quit* downloads an update while you browse, and installs it when you quit. Settings → Advanced can
  do that for every new version. (On a Mac.)
+ Pause or cancel an update's download, and see its speed, how long is left, and why it's slow or stopped.
+ These release notes, by the part of Eclipse each is about.
! A download that stalls reconnects and carries on from where it stopped.

## Windows
+ Passkeys work with Windows Hello.
+ Import finds the browsers on a Windows PC.

## General
+ A bar across the top, as Dia has: the window's buttons and the address in one row, with an Add button, the page's
  title after its site, and every extension's icon. Each is off until you turn it on in Settings → General.
~ Switches and menus in Settings sit in the middle of their rows.
+ Settings → Advanced: ask before quitting or closing the last tab, archive Today's tabs when you quit, choose whether a
  typed question goes to Claude or a search, a sound when an answer is ready, and your tabs as a bookmarks file.
+ A light tap from the trackpad as a tab drops into place, you reach another Space, or a swipe has gone far enough to go
  back. Settings → Advanced turns it off.
~ The top bar's address is plain text, and becomes a box with the whole address when you point at it, with a button for
  Site Settings.
~ Click the top bar's address and it opens right there, with Go, the microphone and *Add tabs or files* under it.
~ A page's loading bar is in your Space's colors. With the top bar on, it runs along the address.
! Your Space's colors fade smoothly. Dark ones showed faint diagonal lines where one shade met the next.
! Rows in Settings no longer show through the page's title as you scroll.
"""


def parse(text: str) -> list[dict]:
    """[{"version", "areas": [{"name", "notes": {"new": […], "changed": […], "fixed": […]}}]}], as they're written."""
    releases, notes = [], None
    for number, raw in enumerate(text.splitlines(), 1):
        line = raw.rstrip()
        if not line:
            notes = None
        elif line.startswith("# "):
            releases.append({"version": line[2:].strip(), "areas": []})
            notes = None
        elif line.startswith("## ") and releases:
            releases[-1]["areas"].append({"name": line[3:].strip(), "notes": {k: [] for k, _ in KINDS.values()}})
            notes = None
        elif line[:2] in ("+ ", "~ ", "! ") and releases and releases[-1]["areas"]:
            notes = releases[-1]["areas"][-1]["notes"][KINDS[line[0]][0]]
            notes.append(line[2:].strip())
        elif line.startswith("  ") and notes:
            notes[-1] += " " + line.strip()
        else:
            raise ValueError(f"release_notes.NOTES, line {number}: {line!r} isn't a version, a part or a note")
    return releases


def releases(maker: bool) -> list[dict]:
    """NOTES as this copy shows them: the maker's own only on the maker's copy, and no part with nothing in it."""
    out = []
    for release in parse(for_here(NOTES)):
        areas = []
        for area in release["areas"]:
            notes = {kind: [n.replace(MINE, "").strip() for n in lines if maker or not n.startswith(MINE)]
                     for kind, lines in area["notes"].items()}
            if any(notes.values()):
                areas.append({"name": area["name"], "notes": notes})
        if areas:
            out.append({"version": release["version"], "areas": areas})
    return out


def note_version(store, now: str | None = None):
    """Which version is running, kept as Eclipse opens, so the notes can say which one it was updated from."""
    settings, now = store.settings, now or app_version().split(" ")[0]
    if not now[:1].isdigit() or settings.get(RUNNING) == now:  # (run from its source: no version)
        return
    if settings.get(RUNNING):
        settings[BEFORE] = settings[RUNNING]
    settings[RUNNING] = now
    store.schedule_save()


def seen(settings, version: str) -> set[str]:
    kept = settings.get(SEEN) or {}
    return set(kept.get("areas", ())) if kept.get("version") == version else set()


def mark_seen(store, version: str, area: str):
    areas = seen(store.settings, version)
    if area not in areas:
        store.settings[SEEN] = {"version": version, "areas": sorted(areas | {area})}
        store.schedule_save()


def _maker() -> bool:
    from .member_card import is_maker
    return is_maker()


class NativeReleaseNotes(QObject):
    """Drawn by SwiftUI (native/Sources/ReleaseNotes.swift)."""

    def __init__(self, browser):
        super().__init__(browser)
        self.browser, self.page = browser, None

    def state(self) -> dict:
        settings, found = self.browser.store.settings, releases(_maker())
        known = {name: (symbol, page) for name, symbol, page in AREAS}
        before, out = settings.get(BEFORE, ""), []
        for i, release in enumerate(found):
            looked = seen(settings, release["version"])
            out.append({"version": release["version"], "areas": [
                {"name": area["name"], "symbol": known.get(area["name"], ("circle", ""))[0],
                 "settings": known.get(area["name"], ("", ""))[1],
                 "unseen": i == 0 and area["name"] not in looked,  # (dots for the newest only)
                 "groups": [{"kind": kind, "title": title, "notes": area["notes"][kind]}
                            for kind, title in KINDS.values() if area["notes"][kind]]}
                for area in release["areas"]]})
        version = app_version().split(" ")[0]
        if not version[:1].isdigit() and found:  # (run from its source: what it'll be)
            version = found[0]["version"]
        return {"app": f"{brand.NAME} {version}", "updated": f"Updated from {before}" if before else "",
                "releases": out}

    def show(self):
        self.page = native.NativePage({
            "page": "release_notes", "title": "Release Notes", **self.state(), "width": 800, "height": 600,
            "min_width": 640, "min_height": 420, **native.theme_state(self.browser.theme)}, self)
        self.page.action.connect(self._act)

    def _act(self, name, event):
        if name == "close":
            self.close()
        elif name == "seen":
            mark_seen(self.browser.store, str(event.get("version", "")), str(event.get("area", "")))
        elif name == "settings":
            self.browser.open_settings(str(event.get("page") or "general"))

    def raise_(self):
        if self.page is not None:
            self.page.front()

    def close(self):
        if self.page is not None:
            self.page.close()

    def isVisible(self) -> bool:
        return self.page is not None and self.page.is_open()


class ReleaseNotes(FadesIn, QWidget):
    """The same in Qt, where there are no native pages."""

    def __init__(self, browser):
        super().__init__(None, Qt.WindowType.Window)
        self.browser = browser
        self.setWindowTitle("Release Notes")
        self.setProperty("panel", True)
        self.setStyleSheet(stylesheet(browser.theme))
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.resize(800, 600)
        layout, row = QVBoxLayout(self), QHBoxLayout()
        layout.setContentsMargins(18, 18, 18, 14)
        self.list, self.text = QListWidget(), QTextBrowser()
        self.list.setFixedWidth(210)
        self.text.setObjectName("Answer")
        self.text.setOpenLinks(False)
        quiet_scrollbars(self.text)
        row.addWidget(self.list)
        row.addWidget(self.text, 1)
        layout.addLayout(row, 1)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.close)
        layout.addWidget(buttons)
        newest = None
        for release in releases(_maker()):
            newest = newest or release["version"]
            for area in release["areas"]:
                name = area["name"] + ("" if release["version"] == newest else f"  ·  {release['version']}")
                item = QListWidgetItem(name)
                item.setData(Qt.ItemDataRole.UserRole, (release["version"], area))
                font = item.font()
                font.setBold(release["version"] == newest
                             and area["name"] not in seen(browser.store.settings, newest))  # (not looked at yet)
                item.setFont(font)
                self.list.addItem(item)
        self.list.currentItemChanged.connect(self._picked)
        self.list.setCurrentRow(0)
        self._newest = newest

    def _picked(self, item, _before=None):
        if item is None:
            return
        version, area = item.data(Qt.ItemDataRole.UserRole)
        parts = [f"## {area['name']}"]
        for kind, title in KINDS.values():
            if area["notes"][kind]:
                parts += [f"### {title}", "\n".join(f"- {note}" for note in area["notes"][kind])]
        self.text.setMarkdown("\n\n".join(parts))
        font = item.font()
        font.setBold(False)
        item.setFont(font)
        if version == self.list.item(0).data(Qt.ItemDataRole.UserRole)[0]:  # (the newest's: the ones with a mark)
            mark_seen(self.browser.store, version, area["name"])


def window_for(browser):
    return NativeReleaseNotes(browser) if native.available() else ReleaseNotes(browser)
