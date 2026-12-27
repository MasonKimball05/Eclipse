# Eclipse

An Arc-style web browser for the Mac: tabs down the side, Spaces for different parts of your life, a command bar
instead of a new-tab page, and tabs that tidy themselves away. Arc is winding down, so Eclipse carries its ideas
forward. It's a personal project, open source, and free.

**[Download Eclipse for Mac](https://github.com/MasonKimball05/Eclipse/releases/latest/download/Eclipse.dmg)** · Macs with Apple silicon, macOS 14.4 or later

Eclipse renders pages with Chromium (through Qt WebEngine), so sites work as they do in Chrome. It's signed with a
Developer ID and notarized by Apple, and **Settings → General** shows whether your copy is verified: exactly as
it was signed.

## Getting started

1. Download **Eclipse.dmg** from the [latest release](https://github.com/MasonKimball05/Eclipse/releases/latest),
   open it, and drag **Eclipse** onto the **Applications** folder beside it.
2. Open it. The welcome offers to bring over your bookmarks, history and passwords from Chrome, Brave, Edge,
   Safari or Arc, and to make Eclipse your default browser, then shows you around. (Again any time: **Help →
   Welcome Tour**.)
3. Press **⌘T** for anything: a site, a search, an open tab, something from your history, or a command.

Eclipse updates itself: once a day it checks for a new release and offers it, after macOS has confirmed the
download is signed by Eclipse's maker and notarized.

## What's in it

- **The sidebar:** Favorites at the top, pinned tabs that remember their home page, and Today's tabs, which are
  archived after 12 hours unused (you can bring them back).
- **Spaces:** separate sets of tabs, each with its own name, color and icon, and its own sign-ins if you like.
  Swipe with two fingers to switch.
- **Command bar (⌘T):** sites, searches, tabs, history, sums and conversions, and every command.
- **Little windows:** links from other apps open in a small window you can glance at, or keep with ⌘O.
- **Split View, Peek, Reader view, Notes and Easels** (a whiteboard you can drop pages onto).
- **Read Later, and listen**: keep articles to read offline, or have them read aloud.
- **Constellations**: a paper's tabs, sources and quotations kept together in a place of its own inside a Space, with citations to paste in MLA, APA, ACS, AMA or CSE, and a star map of the sources where nearer means more alike. PDFs can be sources too. Or one for code: find it on GitHub, on your computer or on the web, put it in a repo of your own with where it came from, and commit your own changes. Or one for biochemistry: molecules looked up, drawn with every type of bond, or built from a peptide, DNA or RNA sequence, and turned in 3D, with reactions checked for balance, charges at any pH, R/S and E/Z labels, and curved arrows that draw the next step. Ask Claude about any of them, sync them between your computers, send one to someone as a file that opens whole in their Eclipse, or save its star map, molecules or sources as a PDF.
- **Mark up PDFs**: highlight, fill in, sign, and save a copy (on a Mac).
- **Built-in ad and tracker blocking**, cookie banners answered "Reject", and tracking tags taken off links.
- **Passwords and passkeys**, kept by Eclipse (more below), with two-factor codes and a breached-password check.
- **Address AutoFill:** your name, email, phone and address, filled into checkouts from a card.
- **Extensions and userscripts:** a lightweight runtime that runs many Chrome extensions.
- **Live Folders:** a folder that fills itself from a feed, a GitHub repo, a subreddit, a YouTube channel and more.

## Your data

Everything is kept on your Mac, in `~/Library/Application Support/MasonKimball05/Eclipse`. There are no accounts,
no sync servers and no analytics. Besides the sites you visit, Eclipse only goes online to check for updates and
to refresh its ad-blocking lists (and, if you use them, for the Claude features, through the `claude` tool you've
signed in to yourself).

- **Passwords** are encrypted (AES-256-GCM) with a key kept in the macOS Keychain, which only Eclipse can read
  without macOS asking you first. Filling one asks for Touch ID or your Mac's password.
- **Passkeys** are kept the same way, and signing in with one asks for Touch ID.
- **A recovery PIN** (Settings → Passwords & Passkeys) puts a locked copy of both into your backups, so you can get
  them back on another Mac.
- **The breached-password check** runs only when you click it, and sends only the first 5 characters of each
  password's SHA-1 hash to [Have I Been Pwned](https://haveibeenpwned.com/Passwords), never a password.
- **Feedback and crash reports** are only sent when you send them (Help → Send Feedback), and you see everything
  in them first.

## Feedback

Something broken, or something you'd like? Use **Help → Send Feedback…** in Eclipse, or
[open an issue](https://github.com/MasonKimball05/Eclipse/issues/new).

## Building it yourself

You need a Mac with Apple silicon and Python 3.14 (from [python.org](https://www.python.org/downloads/macos/) or
Homebrew).

```bash
git clone https://github.com/MasonKimball05/Eclipse.git
cd Eclipse
./run.sh               # sets up a virtualenv the first time, then opens Eclipse
./run.sh --build-app   # an Eclipse.app in /Applications that runs this checkout
./run.sh --tests       # the unit tests
```

A copy built from source works fully; Settings just says "Built from source" instead of "Verified". How it all
fits together is in [claude_docs.md](claude_docs.md).

## On Windows (early)

Eclipse runs on Windows 10 and 11 from source, with the basics working: tabs, Spaces, the command bar, ad blocking,
passwords and passkeys (their keys kept in Windows Credential Manager), Notes, Easels and the rest. There's no
installer yet, and the Mac-only touches aren't there: Touch ID before filling a password, reading other
browsers' saved passwords (bookmarks and history do come over, and passwords from a file they export), and updating itself.

1. Install [Python 3.14](https://www.python.org/downloads/windows/) (tick **Add python.exe to PATH**).
2. Download this repository (Code → Download ZIP, or `git clone`), and double-click **run.bat** in it. The first
   time it sets itself up, which takes a few minutes.

Every push is checked on a Windows machine on GitHub (the **Windows** workflow): Eclipse starts, opens its window,
loads a page and keeps a secret in Credential Manager.

## On Linux (first steps)

Eclipse opens and browses on Ubuntu 26.04, from source. It has its own window top there, as on a Mac, with the menus behind
the ☰ at the bottom of the sidebar (or F10). Passwords and cards are kept in your keyring.
Set a recovery PIN (Settings → Passwords & Passkeys) and Eclipse asks for it before it shows or fills them; with none set,
anyone at your unlocked desktop can see them. Passkeys work too, but a site that insists the browser check it's you needs
that PIN, or a security key. There's no installer yet. In a copy of this repository:

1. `./run-linux.sh --sandbox`, once. It installs what Eclipse needs in `.venv`, and adds the rule Ubuntu wants before an
   app can keep web pages in Chromium's sandbox (it asks for your password; `--rule` prints the rule). Eclipse doesn't
   open without it.
2. `./run-linux.sh`.
3. `./run-linux.sh --app` puts it among your desktop's apps (`--no-app` takes it out again). To have it open your links:
   Settings → General → Default browser.

A copy that isn't a Git checkout updates itself from this page's releases, as on a Mac (Settings → General → Updates). A
checkout pulls instead.

**Your other apps** can list your open tabs, bring one up, open links, close tabs and switch Spaces, over D-Bus
(`io.github.masonkimball05.Eclipse`; what it answers is at the top of `browser/linux_bus.py`). Private windows are never
listed. Settings → General → "Let your other apps list and open tabs" turns it off.

**Moons and the mini player** need X11, which Eclipse uses by itself where it can: Wayland doesn't let an app place its own
windows. If they can't be moved, `sudo apt install libxcb-cursor0 libxkbcommon-x11-0 libxcb-icccm4 libxcb-keysyms1`.

**To bring your Eclipse over** from a Mac you can `ssh` to it from: `./run.sh --send-to <that computer>`, on the Mac. Your Spaces,
tabs, settings and passwords are there the next time Eclipse opens (what it had is kept in a folder beside them). The
passwords open with your recovery PIN: Settings → Passwords → Recover…. You sign in to sites again: sign-ins don't go.

## License

[MIT](LICENSE)
