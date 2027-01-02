# What's New: a short tour of what's been added, shown once after an update brings something new
# (and any time from ⌘T → "What's New"). The whole list, by part of the app, is release_notes.py. Bump EDITION when there's a new section at the top.
# A bullet starting "[mine]", or a section whose heading does, is about the maker's own apps: only the maker's
# copy shows it (see integrations.py).

from PyQt6.QtCore import QObject, Qt
from PyQt6.QtWidgets import QDialogButtonBox, QTextBrowser, QVBoxLayout, QWidget

from . import brand, native
from .shortcuts import for_here
from .motion import FadesIn
from .theme import quiet_scrollbars, stylesheet

EDITION = 41
SETTING = "whats_new_seen"

NOTES = """
## This week

- **Claude can check your draft against the rubric**: in a Constellation, under *Ask Claude*, switch on your draft and any
  document you've attached, then press *Check my draft*. Each is off until you switch it on.

## Lately

- **Make a presentation in a Constellation**: paste an outline to get slides, show them with your notes on your own screen, and
  save them as PowerPoint. *New Constellation*, then *A Presentation*.
- **See what each site asked for**: the *Privacy Report* now goes site by site, with whether each got your location, camera
  or password, beside what Eclipse blocked there.
- **Sync without iCloud Drive**: through a folder you choose, or carried to another computer over SSH. Settings → General.
- **Asks sites not to sell your data**, with a signal some US states make them honor. Email links can open in Gmail, and a
  recipe can keep the screen on.
- [mine] **Eclipse and Umbra**: open a repo, a Space's workspace or a web app from another device, and send Umbra a command
  you've selected. Umbra runs nothing till you press Run.
- **Constellations**: a paper or a project kept whole. Its sources, quotations and tabs live in a place of their own inside
  a Space, with a star sign you pick. *New Constellation* in the sidebar starts one, and ⌥⌘K adds the page you're on.
- **Citations that write themselves**: copy one, a quotation with its page, or the whole Works Cited or References, in MLA,
  APA, ACS, AMA or CSE. Pages and PDFs fill in what they say about themselves, and what's missing is marked for you.
- **See how your sources fit together**: a Constellation's *Star Map* draws each one as a star, nearer to those it's most like.
  *Ask Claude* works from your sources alone, and checks its quotations against them.
- **Constellations for code**: find code on GitHub or your computer, keep the lines you need with where they came from, and put
  them in a Git repo of your own.
- **Constellations for biochemistry**: look up a molecule or draw it, turn it in 3D, build a peptide or DNA from its letters,
  write a reaction and see whether it balances, and see what a pH does to the charges.
- **Send a Constellation to someone**: *Share…* makes one file of it, and opening that in Eclipse adds the whole thing.
  It also saves the star map, the molecules or the sources as a PDF, for anyone else.
- **Rename any tab**: double-click it in the sidebar.
- **Texture for a Space's background**: right-click a Space → *Edit Theme…* for static, paper, linen and more, with a slider
  from barely there to a sheet of paper.
- **PDFs open in a tab**, with search, zoom and printing, instead of being downloaded.
- **Buttons where you'd look for them**: a house and your extensions at the top of the sidebar, and Downloads at the bottom,
  with a ring that fills as a file comes in.
- **More for Moons**: count down to a day, draw a price or score as a line, pick a piece again when its site changes, and
  have your Moons on your other computers.
- **History keeps more**: videos and pages a site shows without loading a new one, and what you read in a Little window or
  a Peek.
- **Low Memory Mode**: Settings → Tabs, for a computer that's short of it.
- **Moons**: pull a piece off any page (a score, a build's status, a price) and it floats over your other apps in a tiny
  window, still live. There are timers, clocks, weather, notes and the next eclipse too. View → *New Moon…* shows every
  kind, and Settings → Moons has all of yours.
- **Easier to find your way in the sidebar**: an open folder is one card around its tabs, and when the tab you're on
  has scrolled out of sight, a pill points to it. Click it to go there, and again to go back. The Favorite you're on
  has a ring around it, and something new shows as a dot.
- **Dia's top bar, if you'd like it**: Settings → General can put the window's buttons and the address in one bar across
  the top, with an Add button, the page's title after its site, and every extension's icon. Each is off until you
  turn it on.
- **The top bar's address, out of the way**: it's plain text until you point at it, then a box with the whole address and
  a button for Site Settings. Click it and it opens right there, with Go, the microphone and *Add tabs or files*.
- **A smaller sign-in card**: your saved accounts come up in the page's corner, only where there's something to sign in
  to. Drag the card wherever you like, and the next one comes up there.
- **Settings → Advanced**: ask before quitting or closing the last tab, archive Today's tabs when you quit, choose whether
  a question you type goes to Claude or a search, and export your tabs as a bookmarks file.
- **Pick a browser to import from**: Settings → General → Import… shows the browsers on your computer. Pick one, choose
  what comes with you, and watch it arrive. Firefox, Zen, Dia, Opera and more join Arc, Chrome and Safari, and any
  other browser can come from its exported bookmarks file. It finds the browsers on a Windows PC now, too.
- **Updates that get through**: a download that stalls reconnects and carries on from where it stopped. It says how
  fast it's going, how long is left, and why it's slow or stopped, and you can pause or cancel it.
- **Updates that wait for you**: *Install When I Quit* downloads an update while you browse and puts it in when you quit.
  Settings → Advanced can do that for every new version. (On a Mac.)
- **Fewer "ad blockers aren't allowed" messages on YouTube**: its checks for a blocker no longer find one.
- **Ask about more than one page**: in Ask About This Page (⇧⌘A), *+ Add tabs or files* brings other tabs and files
  into the conversation, Word, Excel and PowerPoint files too. Type a follow-up while it's still answering and it's
  asked next; ■ stops an answer you've seen enough of. Ask out loud with the microphone, keep questions you ask often in the ⚡ menu (or type
  /name), and schedule one to be asked about the page every day, with each answer sent to you.
- **Mute a whole site**: right-click a tab that's playing → *Mute This Site*, or turn off Sound in Site Settings. It
  stays quiet in every tab, whenever you open it, until you unmute it.
- **Play and pause from a tab's preview**: rest on a tab that's playing something, or has it paused, and its card has a
  button for it.
- **Search what you've had open**: the magnifying glass at the bottom of the sidebar (⇧⌘F) lists the tabs you used and
  closed last, and finds what you type in every Space's tabs and your history. Archived Tabs and Downloads moved in
  there from the sidebar, which now has room for three Spaces or more, beside Ask, History and the start page.
- **The start page, whenever you want it**: ⇧⌘H goes to it with your tabs left open, and again goes back. Right-click it
  (or Settings → Tabs) to hide its parts: the Space's name, the search box, most visited, recently closed.
- **A cleaner top of the sidebar**: your Space's name sits beside the window's buttons, and when it's narrow, what
  there's no room for is in a ⋯. Click the name for a list of your Spaces, or right-click it to edit this one.
- **A wider sidebar**: drag it out further than before. More Spaces, Favorites and buttons show as there's room.
- **A quickly flicked link no longer sticks to the pointer**: on a busy page, a drag could begin after you'd let go, and
  hold the window until you clicked.
- **The start page offers to make Eclipse your default browser**, until it is or you close the offer.
- **Release notes in full**: *All the Details…* below (or Help → Release Notes) lists everything by the part of Eclipse
  it's about: what's new, changed and fixed.
- **Settings looks tidier**: switches and menus sit in the middle of their rows, and rows no longer show through
  the page's title as you scroll.
- **A tab held over where it already is lights up there**, rather than the sidebar making room for it beside itself.
- **Tab size**: Settings → General → Tab size sets how big the sidebar's tabs are, by their titles' size in pixels:
  from 10 to 20, with 13 the default (15 is close to Arc's).
- **Passkeys on all your computers**: with Sync on and a recovery PIN set, turn on syncing passkeys in Settings →
  Passwords & Passkeys, on each computer. They're locked with your PIN before they leave.
- **Passkeys work in more places**: in sign-in forms embedded in a page, on a company's other domains, with sites
  that lock your data with a passkey, and on Windows with Windows Hello.
- **Focus sessions keep away tabs you already had open**: go to a distracting tab from before the session, or have one
  beside you in Split View, and it's kept away too. Starting a session over another no longer leaves pages stuck on
  "You're focusing".
- **Closing the window stops all its sound**: music some sites play without a player on the page went on after you
  closed it. So did a web panel's.
- **More for AppleScript and Shortcuts**: start and end a focus session, and see, play, pause and skip what's playing in
  your tabs. (On a Mac.)
- **Read Later**: ⇧⌘E keeps the page you're on, with its text, so you can read it without the internet. Or right-click
  a link or a tab. Your list is in the Library (⌘Y), and ⌘T finds what's in it.
- **Listen to This Page**: an article read aloud in one of your Mac's own voices (⌥⇧⌘L, or *Listen* in Reader View),
  the sentence it's on highlighted. It goes on while you use other tabs, with a card at the bottom of the sidebar to
  pause it, skip a paragraph or stop it; right-click that for the speed and voice.
- **Mark up PDFs**: highlight, write notes and text, draw, fill in a form and sign, then save a copy; the original is
  never changed. *File → Mark Up PDF…*, or right-click one in Downloads. (On a Mac.)
- **Tabs from your other computers**: see what's open in Today on your other Macs and PCs, in ⌘T and the Library, and
  open it here. It goes through Sync and is off until you turn it on on each one, in Settings → General.
- **Opened from the installer?** Eclipse offers to move itself to Applications, where it can update itself, and ejects
  the installer. (On a Mac.)
- **A nicer command bar**: ⌘T is rounder and softer, with a touch of your Space's color. The letters you typed stand
  out in each result, the chosen one shows ↩, and when Tab would search a site the box says so ("Tab to search
  YouTube").
- **Everything that floats matches it**: Find in Page, tab and link previews, permission questions, notifications and
  the messages at the bottom of a page.
- **More of each tab's title**: long titles fade out at the edge instead of ending in dots, and the tab you're on shows
  its × only while the pointer's in the sidebar. Highlighted tabs no longer touch, and a closed tab fades away as the
  others come up.
- **Move the window by a page's top bar**: drag an empty part of the top of a page (YouTube's bar, beside the search
  field, say), not only the thin strip above it. Links, buttons and text there work as ever. Settings → Tabs turns it
  off.
- **Quicker with lots of tabs**: ⌘T opens and keeps up with your typing sooner, and a tab in the background changing
  its title (an inbox counting messages) no longer redraws your whole sidebar. A fresh ad-block list is read without
  pausing Eclipse for a tenth of a second.
- **Downloads, organized**: what you download is remembered. Search it in the Downloads window or ⌘T, open the page
  a file came from, or download it again. Settings → Downloads → Organize puts files where you want them: from a
  site, of a type, or from a Space into their own folders, and the rest into Images, Documents and so on if you like
  (or right-click a download: *Always Save Files from This Site Here*). Downloading a file you already have offers
  the copy you have instead of making "invoice (1).pdf".
- **Eclipse opens faster**: its window is up about a third sooner, and it answers right away instead of pausing for a
  moment once or twice in the first few seconds.
- **A proper welcome**: see how the sidebar, Spaces and the command bar work, pick your color, and let macOS know that
  websites you say yes to can use the camera, microphone, location or your screen. Any time: **Help → Welcome Tour**.
- **Reader View is in ⌘T again**: typing its name there found nothing.
- **Swiping between Spaces keeps up with you**: swipe quickly through several and each swipe follows your fingers,
  the Spaces you only pass no longer holding up the next. The buttons at the bottom of the sidebar follow along, and
  clicking one lights it right away.
- **Shorter hitches**: a GitHub live folder refreshing, or the first site to ask which voices your Mac has, holds
  Eclipse up much less.
- **Site Settings**: click the shield in the address pill (or ⌘T → Site Settings, or right-click a tab) for
  everything about the site you're on in one place: what it may use (camera, microphone, location,
  notifications), its ads, zoom and dark page, the apps it may open without asking, and Clear Cookies & Site Data
  to sign out of just that site.
- **Highlights**: select text, right-click → Highlight, and it's marked there each time you come back. Each site's
  highlights are kept in a note of their own ("Highlights from example.com"), linked to their pages, and ⌘T finds
  them by what they say. Right-click highlighted text to remove it.
- **Payment cards**: save a card in Settings → Payment Cards, or when you pay with one, and a checkout fills it in
  after Touch ID, every time, even in Stripe's and other payment companies' card boxes. Security codes are never
  kept, and cards are encrypted like your passwords.
- **Focus sessions**: ⌘T → Start Focus Session… (or a Space's menu → Focus…) for 25 minutes to 2 hours. The sites
  you pick are kept away in every Space until the time's up, a card at the bottom of the sidebar counts down, and
  End stops early.
- **Linear and Jira Live Folders**: New Live Folder → Linear for the issues assigned to you, or Jira for a search's
  issues (yours, unresolved, unless you say otherwise), kept up to date in your sidebar. Their keys stay in the
  Keychain.
- **Smoother swipes between Spaces**: the slide after you let go, and the fade as a Space lands, are drawn by macOS
  itself (the native sidebar), so they keep moving even when a page or the window is busy.
- **Edit a Live Folder**: right-click one and choose Edit Live Folder… to change what it follows, its name, how
  often it refreshes (every 5 minutes to every 4 hours) and how many items it shows (10 to 100).
- **Pages get their own shortcuts**: a web app's keys work as it means them, as in Chrome: ⌘S saves in Google
  Docs, ⌘K searches in Slack or Notion. Keys like ⌘T, ⌘W, ⌘L and switching tabs are always Eclipse's.
- **More from the keyboard and VoiceOver**: ⌥⇧⌘A goes to a card a page put up (a permission, say) or a toast's
  Undo; the mini player has a View › Mini Player menu; Settings lists and theme colors work with the arrow keys;
  and VoiceOver reads out cards, toasts and the highlighted row in ⌘T and ⌃Tab. Private and Little windows keep
  their own menu shortcuts.
- **Better in full screen and on a second display**: the sidebar's buttons stay at the top in full screen; leaving
  a full-screen video puts the window back as it was; Settings and the Library open on the screen you're using; and
  the mini player follows you to every desktop.
- **Drag tabs in the sidebar**: the tabs part to make room where yours will go, a closed folder opens when you hold
  a tab over it, and you can drag out of Pinned into Today or past the end of an open folder.
- **Arc's live folders, live again**: a GitHub live folder brought over from Arc keeps itself up to date here.
- **Hard swipes, one Space at a time**: a hard swipe across the sidebar lands on the next Space, without flying
  past it or slipping back.
- **Private windows keep more to themselves**: extensions get nothing from them, zoom stays as you set it, and
  saving or filling a password there leaves nothing behind.
- **Safer passwords and extensions**: passwords and passkeys aren't offered on a page whose security warning you
  clicked past, hidden form fields can't collect your address, and extensions can't reach your files or see your
  tabs' addresses without permission.
- **Fixes all over**: sync keeps pinned notes and sketches; ⇧⌘T puts a tab back in its folder; a backup that
  fails never replaces the one before; a note or your tabs that can't be saved (a full disk) say so instead of
  losing your changes; and many smaller fixes.

## Spaces and the sidebar

- **Swipe between Spaces** on the sidebar: it follows your fingers at your display's full rate, the Spaces either
  side are ready before you get there, and the window takes the new Space's colors as you land. Two fingers on a
  page go back and forward.
- **A native sidebar**: your tabs are drawn by macOS itself (on macOS 14 or later). Settings → General → Native
  sidebar turns it off for the classic one.
- **Collapse the sidebar to icons** (⌥⌘S), like Zen's: rest on the strip and the whole sidebar spreads out over the
  page. The sidebar can go on the right too (Settings → General).
- **Pick a Space's colors on a field of color**: right-click the Space's name, then Edit Theme…, and drag each color's dot
  across hues; double-click the field for a gradient of two or three.
- **Drop a tab on a Space's button** to move it there, as in Arc. With more Spaces than fit, an arrow shows which
  side the hidden ones are on.
- **Space Rules**: right-click a Space → Space Rules… to bring it forward on a schedule or when a display's
  connected, and to block distracting sites while you're in it.
- **Folders in color**: right-click a folder → Color or Icon.
- **A start view** with no tab open: the sites you visit most and the tabs you closed last, on your Space's colors,
  or just the background (right-click the page area, per Space).
- **Now Playing** at the bottom of the sidebar for music in a tab you've left: right-click for play, next, mute or
  Dismiss.

## Tabs

- **Tab previews**: rest on a tab to see its page and how much memory it's using; a sleeping one starts waking.
- **Several tabs at once**: ⌘-click or ⇧-click tabs, then drag them together, or right-click to split, pin, file,
  move or close them. Undo after closing several puts them back inside their folders, and Clear has Undo too.
- **Web panels**: right-click a tab → Open in Web Panel keeps its site open beside whatever you're on, as in Zen
  (⌥⌘B shows or hides it).
- **The mini player**: a video keeps playing in a rounded floating window when you leave its tab, with controls
  when you point at it. Drag an edge to resize it; it glides to the nearest corner.
- **Peek** grows out of the link you clicked, and **Tab Recipes** reopen a routine's tabs from ⌘T (Save Tabs as
  Recipe…).
- **Memory Saver**: when your Mac runs short of memory, the tabs you've gone longest without using sleep, and wake
  where you left them. In Low Power Mode, background tabs pause too.
- **Keep Tab Awake**, **Mute Other Tabs** and a folder's **Reload Tabs** in the right-click menus; hold the back or
  forward button to jump several pages at once.

## ⌘T

- **Instant Links**: type and press ⇧↩ to go straight to the best page for it.
- **Ask about pages you've read**: ask a question and choose Ask Claude About Pages You've Read, for an answer
  linked to the pages it came from. Banks, health records and mail are never kept (Settings → Privacy → Excluded
  Sites…).
- **At a glance**: rest on Gmail for your newest unread mail, Google Calendar for what's next, GitHub
  notifications, Slack's unread channels or YouTube's Watch Later.

## Pages, notes and easels

- **Ask About This Page** (⇧⌘A): a conversation about the page beside it, or popped out into a small window.
- **Watch a page for changes**: right-click a tab → Watch for Changes…, or select part of a page and choose Watch
  This, and Eclipse tells you when it really changes ("Price dropped to $249").
- **Link previews**: tap ⇧ on a link for its summary and picture.
- **Notes** with checklists and headings, and **Easels** to sketch, resize, rotate and export as an image or PDF.
- **Screenshots** (⌥⇧⌘4, or ⌥⇧⌘3 for the whole page), **Share…** to AirDrop, Messages or Mail, and **Dark
  websites** for pages that only come in light.
- **Downloads fly home** to the Downloads button, pause and resume, count down in the Dock, and drag straight into
  other apps.

## Passwords and privacy

- **Passwords** saved and filled after Touch ID, encrypted with a key only Eclipse can read. Signing up, it offers a
  strong password, and Check looks yours up in known breaches without ever sending them.
- **Passkeys**, security keys and **verification codes**: sign in with Touch ID; a recovery PIN puts passkeys in your
  backups.
- **Addresses** (Settings → Addresses): saved once, offered on checkouts and sign-up forms.
- **Privacy Report**: which trackers each site tried to load over the last 30 days, from the shield in the address
  pill.
- **Safer browsing**: pages can't open pop-ups by themselves, full screen always says so, links that open apps ask
  first, downloads get macOS's quarantine check, and videos can wait for a click (Settings → Privacy).

## A Mac app all the way

- **Native windows**: Settings (like System Settings, with search), the Library, Downloads, What's New and the
  update window are drawn by macOS, and the editors open as sheets and popovers on the window.
- **Spotlight** finds your Spaces, pinned tabs and Favorites; **AppleScript and Shortcuts** can list tabs, open pages
  and switch Space (`tell application "Eclipse" to list tabs`).
- **Closing the window keeps Eclipse running**, like other Mac apps; a Window menu, and the Dock's menu for a new tab
  or switching Space.
- **Your own keyboard shortcuts** in Settings → Keyboard Shortcuts.
- **Updates** check every few hours and come in a window of their own; macOS checks each is signed by Eclipse's maker
  and notarized by Apple. It runs on macOS 14.4 and later.
- **App icon** (Settings → General): twelve looks of the eclipse.

## Your things, everywhere

- **Sync** through iCloud Drive (Settings → General): Spaces, pinned tabs and Favorites stay the same on each Mac and
  PC you use.
- **Handoff**: the page you're on shows on your iPhone and iPad to carry on there, and the other way round.
- **Share a Space**: right-click a Space → Share Space… to AirDrop, message or mail it.
- **Bring your things over** from Arc (Spaces, settings, archive, Air Traffic rules, your Arc card) or from Chrome,
  Brave, Edge or Safari (File → Import from Another Browser…). Backups (File menu) hold everything you've set up.
- **Live Folders** follow a feed, a GitHub repo's releases, a subreddit, a YouTube channel, a Bluesky or Mastodon
  account and more; Settings → Live Folders shows every kind. The **GitHub folder** (⌘T → Add GitHub Folder) keeps
  your reviews, PRs, issues and notifications, and a PR's checks show in the address bar.
- **On Windows** too: eclipse-browser:// links and Battery saver.
- [mine] **Homebase is a Live Folder now**: add the Homebase folder (⌘T → Add Live Folders for My Apps) for your
  apps and how each is doing; ⌘T → Homebase Apps restarts, stops and shows logs.

## [mine] Your apps, in the browser

- **Live Folders for your apps** (⌘T → *Add Live Folders for My Apps…*): Parliament notifications and chapter
  events, Job Radar and follow-ups, gradtrack deadlines, the Away queue, recently pushed repos, and **Repo Radar**
  (repos with uncommitted or unpushed work).
- **Send To** (⌘T, or right-click a page): Job Tracker, Daybook, a Sentinel security grade, Open in Loom, and **Give
  Issue to the Away Queue** on GitHub issues. A *Save Job* chip appears on job postings.
- **Ask Qwen**: questions in ⌘T can go to the model on homebase as well as Claude (Settings → My Apps).
- **Up Next** from Daybook at the bottom of the sidebar, with **Join** for meeting links.
- ⌘T knows your apps: "restart job tracker", "logs shelf". Search Parliament with `parl budget`.

## Browsing

- **Private windows** (⇧⌘P): nothing saved, everything forgotten when you close the last one.
- **Reader view** (⌥⌘R) and **Translate Page** (⌘T), **Developer Mode** for localhost (⌥⌘J).
- **Clean links**: tracking tags such as `utm_source`, `fbclid` and `gclid` come off links before they open and
  when you copy them. **Cookie banners** are answered "Reject" for you.
- **Certificate warnings** say *This connection isn't private*, with Go Back up front.
- **Right-click selected text** to ask about it, translate it, or look it up in Dictionary; **Spell check** in text
  fields puts corrections at the top of the right-click menu.
- ⌘T **finds pages by what they said**, does **sums, conversions, time zones and colors**, and remembers **search
  shortcuts** you add. **Recently Closed** and **Recently Visited** are in the History menu.

## How it feels

- The sidebar, command bar, Peek and toasts move instead of jumping, with a touch of spring (off with macOS's
  Reduce Motion), in SF Pro, as in Arc.
"""


MINE = "[mine] "


def notes(maker: bool) -> str:
    """NOTES as this copy shows them: the maker's own parts only on the maker's copy."""
    out, section_hidden, bullet_hidden = [], False, False
    for line in NOTES.splitlines():
        if line.startswith("## "):
            section_hidden, bullet_hidden = line.startswith("## " + MINE) and not maker, False
        elif line.startswith("- "):
            bullet_hidden = line.startswith("- " + MINE) and not maker
        elif not line.startswith("  "):  # (a bullet's own lines carry on indented)
            bullet_hidden = False
        if not (section_hidden or bullet_hidden):
            out.append(line.replace(MINE, ""))
    return "\n".join(out)


class WhatsNew(FadesIn, QWidget):
    def __init__(self, browser):
        super().__init__(None, Qt.WindowType.Window)
        self.setWindowTitle(f"What's New in {brand.NAME}")
        self.setProperty("panel", True)
        self.setStyleSheet(stylesheet(browser.theme))
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.resize(620, 640)
        self.setMinimumSize(420, 360)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 18, 22, 14)
        text = QTextBrowser()
        text.setObjectName("Answer")
        text.setOpenLinks(False)
        from .member_card import is_maker
        text.setMarkdown(for_here(notes(is_maker())))  # (the maker's own parts only on theirs; Windows' keys, off a Mac)
        quiet_scrollbars(text)  # (like every other list here: out of sight until you scroll)
        layout.addWidget(text, 1)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.close)
        details = buttons.addButton("All the Details…", QDialogButtonBox.ButtonRole.ActionRole)
        details.clicked.connect(lambda: (self.close(), browser.show_release_notes()))
        layout.addWidget(buttons)


class NativeWhatsNew(QObject):
    """The same page drawn natively (SwiftUI, native/Sources/Pages.swift), where it's available."""

    def __init__(self, browser):
        super().__init__(browser)
        self.browser = browser
        self.page = None

    def show(self):
        from .member_card import is_maker
        self.page = native.NativePage({
            "page": "whats_new", "title": f"What's New in {brand.NAME}", "heading": f"What's New in {brand.NAME}",
            "sections": native.note_sections(for_here(notes(is_maker()))), "width": 620, "height": 640,
            **native.theme_state(self.browser.theme)}, self)
        self.page.action.connect(self._act)

    def _act(self, name, _event):
        if name in ("close", "details"):
            self.close()
        if name == "details":  # (by the part of the app each is about: release_notes.py)
            self.browser.show_release_notes()

    def raise_(self):
        if self.page is not None:
            self.page.front()

    def close(self):
        if self.page is not None:
            self.page.close()

    def isVisible(self) -> bool:
        return self.page is not None and self.page.is_open()


def window_for(browser):
    """What's New, natively where that's built, else Qt's window."""
    return NativeWhatsNew(browser) if native.available() else WhatsNew(browser)


def show_if_new(browser):
    """After an update with something new: once."""
    from .release_notes import note_version
    note_version(browser.store)
    settings = browser.store.settings
    if settings.get(SETTING, 0) >= EDITION:
        return None
    settings[SETTING] = EDITION
    browser.store.schedule_save()
    if browser.store.is_new:
        return None  # a first launch has the Arc import to deal with; this can wait for ⌘T
    window = window_for(browser)
    window.show()
    return window
