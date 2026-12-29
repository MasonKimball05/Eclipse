# Umbra (github.com/MasonKimball05/umbra), a terminal app, and Eclipse: a terminal where you need one. Everything goes
# through umbra: links, which open things, or suggest a command: none runs one, and none may be added that does. All of it's
# only there on a Mac where an app opens those links (Umbra 0.6 and later).
#   - a repo you've cloned: Open Repo in Umbra (integrations_ui.py), and a code Constellation's own (code_page.py)
#   - a page of yours whose server isn't running: Open in Umbra, in the folder it last ran from. Which that was is asked of
#     macOS each time such a page loads, and is never synced (a backup has it, as it has your history), nor kept for a
#     private window's
#   - a Space's workspace: the tabs you saved together in Umbra, opened from the Space's own menu or ⌘T. Umbra keeps a
#     list of their names for other apps to show
#   - a command you've selected on a page: Send to Umbra, which shows it with where it came from. It's never typed or run
#     till you press Run there. Cloning a repo is one of those. Only where Umbra says it takes them (can, in its list)
#   - a web app on another of your devices, that Umbra brings to a port here: ⌘T opens those that are open (Umbra lists
#     them), and reopens one that was. Umbra asks you first, then opens its page itself: the port can be another by then
#
# A page can say one thing and have you select another, so a command with anything in it you couldn't see isn't sent.

import json
import os
import re
import subprocess
import sys
import unicodedata
from pathlib import Path

from PyQt6.QtCore import QUrl
from PyQt6.QtGui import QAction, QDesktopServices
from PyQt6.QtWidgets import QInputDialog

from . import forms, macos, webengine
from .errand import Errand
from .features import Feature
from .integrations import local_clone
from .live_folders import github_repo
from .models import walk_tabs
from .page_menu import menu_item

LINKS = Path.home() / "Library" / "Application Support" / "Umbra" / "links.json"
SERVERS = "dev_servers"        # {port: the folder its server last ran from}
WORKSPACES = "umbra_workspaces"  # {a Space's id: {"id", "name"} of its workspace}
WEB_APPS = "umbra_web_apps"    # [{"name", "device", "port", "link"}]: those that have been open, the latest last
MOST_SERVERS, MOST_WEB_APPS = 40, 12
MOST_WORDS, MOST_LINES = 1500, 20  # (of a command: Umbra takes a link of under 5,000 characters)
# Letters and marks, by their kind, that show nothing
LOOKS_EMPTY = re.compile("[\u034f\u115f\u1160\u17b4\u17b5\u180b-\u180f\u2800\u3164\ufe00-\ufe0f\uffa0\U000e0100-\U000e01ef]")
ICON = "ph.terminal-window"


def link(place: str, **values) -> QUrl:
    query = "&".join(f"{key}={QUrl.toPercentEncoding(value).data().decode()}" for key, value in values.items() if value)
    return QUrl(f"umbra://{place}?{query}")


def umbra_url(folder: str) -> QUrl:
    """A terminal tab in `folder`."""
    return link("open", folder=os.path.abspath(folder))


def umbra_opens() -> bool:
    """Whether an app here opens umbra: links. (Umbra itself being here isn't enough: 0.4.0 has none. Only a Mac says.)"""
    return macos.app_for_url("umbra://open") is not None


def open_folder(folder: str):
    QDesktopServices.openUrl(umbra_url(folder))


def workspaces(path: Path | None = None) -> list[dict]:
    """The workspaces you've saved in Umbra: [{"id", "name"}], by the list it keeps for other apps."""
    try:
        found = json.loads((path or LINKS).read_text(encoding="utf-8"))["workspaces"]
        out = []
        for one in found:
            query = QUrl(one["link"]).query(QUrl.ComponentFormattingOption.FullyDecoded)
            if isinstance(one["name"], str) and one["name"] and query.startswith("id="):
                out.append({"id": query.removeprefix("id="), "name": one["name"]})
        return out
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return []


def web_apps(path: Path | None = None) -> list[dict]:
    """The web apps on your other devices open in Umbra now: [{"name", "device", "port", "link", "page"}]."""
    try:
        found = json.loads((path or LINKS).read_text(encoding="utf-8")).get("webApps") or []
        return [app for one in found if (app := _web_app(one)) is not None]
    except (OSError, ValueError, TypeError, AttributeError):
        return []


def _web_app(one) -> dict | None:
    if not isinstance(one, dict) or not all(isinstance(one.get(k), str) and one[k].strip() for k in ("name", "device", "link")):
        return None
    url, port = QUrl(one["link"]), one.get("port")
    if (url.scheme(), url.host()) != ("umbra", "web") or type(port) is not int or not 0 < port < 65536:
        return None
    name, device = ("".join(c for c in one[k] if unicodedata.category(c)[0] != "C").strip()[:60] for k in ("name", "device"))
    if not name or not device:
        return None
    # (its address, as some speak only https: taken only if it's that port, on this computer)
    page = QUrl(one["page"]) if isinstance(one.get("page"), str) and len(one["page"]) <= 500 else QUrl()
    ours = page.scheme() in ("http", "https") and page.host() == "localhost" and page.port() == port and not page.userInfo()
    return {"name": name, "device": device, "port": port, "link": one["link"][:500],
            "page": page.toString() if ours else f"http://localhost:{port}/"}


# --- A command to suggest ---------------------------------------------------------------------------------------

def suggests(path: Path | None = None) -> bool:
    """Whether the Umbra here takes a suggested command (it says so in its list)."""
    try:
        return "suggest" in json.loads((path or LINKS).read_text(encoding="utf-8"))["can"] and umbra_opens()
    except (OSError, ValueError, KeyError, TypeError):
        return False


def command_in(text: str) -> str:
    """The command in what's selected: a "$ " before every line of it isn't part of it."""
    text = text.replace("\r\n", "\n").replace("\u2029", "\n").replace("\u2028", "\n").replace("\xa0", " ").replace("\t", "    ")
    lines = [line.rstrip() for line in text.strip().split("\n")]
    if all(line.startswith("$ ") for line in lines if line):
        lines = [line.removeprefix("$ ") for line in lines]
    return "\n".join(lines)


OPENS = re.compile(r"(?:^|[;&|({]|\b(?:then|do|else)\b)\s*(if|for|while|until|case|select)\b")
CLOSES = re.compile(r"(?:^|[;&|)}])\s*(fi|done|esac)\b")


def _bare(line: str) -> str | None:
    """A line of a command without what's quoted or a comment in it; None if a quote's still open at its end."""
    out, quote, at = "", "", 0
    while at < len(line):
        c = line[at]
        if c == "\\" and quote != "'":
            if at + 1 == len(line):
                return None  # (it goes on, on the next line)
            at += 1
            out += "" if quote else "_"
        elif quote:
            quote = "" if c == quote else quote
        elif c in "'\"`":
            quote = c
            out += "_"
        elif c == "#" and (at == 0 or line[at - 1].isspace()):
            break
        else:
            out += c
        at += 1
    return None if quote else out.strip()


def needs_all(command: str) -> bool:
    """Whether any of its lines means nothing without the next: each is a step of its own in Umbra, run by itself."""
    for line in command.split("\n"):
        bare = _bare(line)
        if bare is None or bare.endswith(("|", "&&")) or re.search(r"(?<!<)<<(?!<)", bare) or \
                any(bare.count(a) != bare.count(b) for a, b in ("()", "{}")) and not re.search(r"\bcase\b.*\besac\b", bare) or \
                len(OPENS.findall(bare)) != len(CLOSES.findall(bare)):
            return True
    return False


def wont_send(command: str) -> str:
    """Why a command isn't sent, "" if it can be."""
    if not command:
        return "There's no command in that"
    if len(command) > MOST_WORDS or command.count("\n") >= MOST_LINES:
        return f"That's too long to send to Umbra: {MOST_LINES} lines at most"
    if LOOKS_EMPTY.search(command) or any(c not in "\n " and unicodedata.category(c)[0] in "CZ" for c in command):
        return "That has hidden characters in it, so it wasn't sent to Umbra"
    if needs_all(command):
        return "Its lines only work together, and Umbra runs them one at a time, so it wasn't sent"
    return ""


def suggest_url(command: str, page: str = "", folder: str = "") -> QUrl:
    """`page`: where it's from, without what's after ? or # (a sign-in's token, what you searched for)."""
    kept = QUrl.UrlFormattingOption
    source = QUrl(page).adjusted(kept.RemoveQuery | kept.RemoveFragment | kept.RemoveUserInfo).toString()[:500] if page.startswith(("http://", "https://")) else ""
    return link("suggest", text=command, **{"from": source}, folder=folder)


def clone_command(url: str) -> str:
    """What clones the GitHub repo a page is of, "" if it's of none."""
    found = github_repo(url)
    if not found or not all(re.fullmatch(r"[A-Za-z0-9_.][A-Za-z0-9_.-]*", part) and part.strip(".") for part in found):
        return ""
    return f"git clone https://github.com/{found[0]}/{found[1].removesuffix('.git')}.git"


# --- Where a server runs from -----------------------------------------------------------------------------------

def local_port(url: str) -> str:
    """The port of a page from a server on this computer, "" for any other page."""
    from .devmode import _loopback
    q = QUrl(url)
    host = q.host().lower()
    if q.scheme() not in ("http", "https") or not (host in ("localhost", "0.0.0.0") or host.endswith(".localhost") or _loopback(host)):
        return ""
    return str(q.port(443 if q.scheme() == "https" else 80))


def home() -> Path:
    return Path.home().resolve()


def a_projects(folder: str) -> bool:
    """Whether it's a folder you'd start something from: in your home folder, and not one that apps keep to themselves."""
    try:
        inside = Path(folder).resolve().relative_to(home()).parts
    except (OSError, ValueError):
        return False
    return bool(inside) and inside[0] != "Library" and not inside[0].startswith(".") and os.path.isdir(folder)


def running_from(port: str) -> str:
    """The folder the program waiting at `port` was started in, "" if macOS won't say or it isn't a project's. (It takes a
    moment: not on the main thread.)"""
    def ask(*what):
        done = subprocess.run(["/usr/sbin/lsof", "-nP", "-a", *what], capture_output=True, text=True, timeout=10)
        return done.stdout.splitlines()
    try:
        for pid in [line[1:] for line in ask(f"-iTCP:{int(port)}", "-sTCP:LISTEN", "-Fp") if line.startswith("p")]:
            folder = next((line[1:] for line in ask("-p", pid, "-d", "cwd", "-Fn") if line.startswith("n")), "")
            if a_projects(folder):
                return folder
    except (OSError, ValueError, subprocess.TimeoutExpired):
        pass
    return ""


class UmbraFeature(Feature):
    name = "umbra"

    def __init__(self, window):
        super().__init__(window)
        self._asking = set()
        self._errand = Errand(window)

    # --- A server that isn't running ----------------------------------------------------------------------------

    def load_finished(self, tab, ok):
        view = tab.view
        port = local_port(tab.url) if ok and sys.platform == "darwin" and webengine.is_page(view) else ""
        if port and not (view.page().profile().isOffTheRecord()):
            self._web_apps()  # (one of theirs, maybe: remembered while Umbra lists it)
        if not port or port in self._asking or view.page().profile().isOffTheRecord():
            return
        self._asking.add(port)
        self._errand.run(lambda: running_from(port), lambda folder: self._remember(port, folder), lambda _why: self._remember(port, ""))

    def _remember(self, port, folder):
        self._asking.discard(port)
        servers = self.window.store.settings.setdefault(SERVERS, {})
        if folder and servers.get(port) != folder:
            servers.pop(port, None)
            servers[port] = folder
            for old in list(servers)[:-MOST_SERVERS]:
                del servers[old]
            self.window.store.schedule_save()

    def history_cleared(self):
        kept = [self.window.store.settings.pop(key, None) for key in (SERVERS, WEB_APPS)]
        if any(kept):
            self.window.store.schedule_save()

    def server_down(self, url) -> list:
        folder = self.window.store.settings.get(SERVERS, {}).get(local_port(url), "")
        if not umbra_opens():
            return []
        if not folder or not a_projects(folder):
            _open, closed = self._web_apps()
            return [("Open in Umbra", f"{app['device']}, through Umbra", lambda app=app: self.reopen(app))
                    for app in closed if str(app["port"]) == local_port(url)][:1]
        return [("Open in Umbra", "~/" + str(Path(folder).resolve().relative_to(home())), lambda: open_folder(folder))]

    # --- Web apps on your other devices ---------------------------------------------------------------------------

    def _web_apps(self) -> tuple[list, list]:
        """(those open now, those that were, the latest first). Umbra lists only the first: the rest are remembered here."""
        now, settings = web_apps(), self.window.store.settings
        kept = [app for one in settings.get(WEB_APPS) or [] if (app := _web_app(one)) is not None]
        links = {app["link"] for app in now}
        closed = [app for app in kept if app["link"] not in links]
        if now and (every := (closed + now)[-MOST_WEB_APPS:]) != kept:
            settings[WEB_APPS] = every
            self.window.store.schedule_save()
        return now, closed[::-1]

    def reopen(self, app):
        QDesktopServices.openUrl(QUrl(app["link"]))

    def show_web_app(self, app):
        """Its page: the tab that's on it, or a new one."""
        store, port = self.window.store, str(app["port"])
        here = [*walk_tabs(store.active_space.pinned), *walk_tabs(store.active_space.today)]
        tab = next((t for t in [*here, *store.all_tabs()] if local_port(t.url or "") == port), None)
        if tab is not None:
            self.window.activate_tab(tab)
        else:
            self.window.open_url(app["page"])

    def _web_app_rows(self) -> list[tuple]:
        if not umbra_opens():
            return []
        now, closed = self._web_apps()
        return [(f"Open {app['name']} on {app['device']}", "ph.globe", lambda app=app: self.show_web_app(app)) for app in now] + \
               [(f"Reopen {app['name']} on {app['device']} in Umbra", ICON, lambda app=app: self.reopen(app)) for app in closed]

    # --- A command to suggest -------------------------------------------------------------------------------------

    def selection_menu(self, menu, view, text) -> list:
        if not command_in(text) or len(text) > 4 * MOST_WORDS or not suggests():
            return []
        action = menu_item(QAction("Send to Umbra", menu), "selection", ICON)
        page = self._from(view, view.url().toString())
        action.triggered.connect(lambda: self.suggest(command_in(text), page))
        return [action]

    def suggest(self, command, page="", folder=""):
        if why := wont_send(command):
            self.window.toast(why)
        else:
            QDesktopServices.openUrl(suggest_url(command, page, folder))

    @staticmethod
    def _from(view, url) -> str:
        """Where a command's from, for Umbra to say; not for a private window's."""
        return "" if webengine.is_page(view) and view.page().profile().isOffTheRecord() else url

    def _clone(self, tab, url) -> list[tuple]:
        """Clone in Umbra, for the page of a repo you haven't got here."""
        command = clone_command(url)
        apps = self.window.feature("integrations")
        if not command or apps is None or local_clone(url, root := apps.config()["repos_root"]) or not suggests():
            return []
        folder = os.path.expanduser(root or "~/projects/GitHub")
        return [("Clone in Umbra", ICON, lambda: self.suggest(command, self._from(tab.view, url), folder if os.path.isdir(folder) else ""))]

    def tab_menu(self, menu, tab, kind):
        for text, icon, run in self._clone(tab, tab.url or tab.home_url or ""):
            self.window._act(menu, icon, text, run)

    # --- A Space's workspace --------------------------------------------------------------------------------------

    def workspace(self, space) -> dict | None:
        """The Space's workspace, by its name now; None if it has none, or it's gone from Umbra."""
        kept = self.window.store.settings.get(WORKSPACES, {}).get(space.id)
        return next((one for one in workspaces() if kept and one["id"] == kept.get("id")), None)

    def set_workspace(self, space, one: dict | None):
        kept = self.window.store.settings.setdefault(WORKSPACES, {})
        if one:
            kept[space.id] = {"id": one["id"], "name": one["name"]}
        else:
            kept.pop(space.id, None)
        self.window.store.schedule_save()

    def space_deleted(self, space):
        self.window.store.settings.get(WORKSPACES, {}).pop(space.id, None)

    def open_workspace(self, one):
        QDesktopServices.openUrl(link("workspace", id=one["id"], name=one["name"]))

    def _rows(self, space) -> list[tuple]:
        if not umbra_opens() or not workspaces():
            return []
        one = self.workspace(space)
        choose = ("Umbra Workspace…", ICON, lambda: self.choose(space))
        return [(f"Open “{one['name']}” in Umbra", ICON, lambda: self.open_workspace(one)), choose] if one else [choose]

    def space_actions(self, space) -> list:
        return [(icon, text, action) for text, icon, action in self._rows(space)]

    def commands(self) -> list:
        tab = self.window.current_tab
        return self._rows(self.window.store.outer_space) + self._web_app_rows() + (self._clone(tab, tab.url) if tab is not None else [])

    def choose(self, space):
        """Which of Umbra's workspaces goes with this Space."""
        found, now = workspaces(), self.workspace(space)
        title, by_id = f"Umbra Workspace · {space.name}", {one["id"]: one for one in found}
        form = forms.open_form(
            self.window, title,
            [forms.section({"id": "workspace", "kind": "menu", "label": "Workspace", "value": now["id"] if now else "",
                            "options": [{"value": "", "label": "None"}] + [{"value": one["id"], "label": one["name"]} for one in found]},
                           footer=f"Open it from {space.name}'s menu or ⌘T. Save workspaces in Umbra: Save Tabs, beside Workspaces.")],
            forms.save_buttons(), lambda _button, values: self.set_workspace(space, by_id.get(values.get("workspace"))), width=460, height=230)
        if form is not None:
            return form
        names = ["None"] + [one["name"] for one in found]
        at = next((n for n, one in enumerate(found, 1) if now and one["id"] == now["id"]), 0)
        picked, ok = QInputDialog.getItem(self.window, title, "Workspace", names, at, False)
        if ok:
            at = names.index(picked)
            self.set_workspace(space, found[at - 1] if at else None)
        return None


FEATURE = UmbraFeature
