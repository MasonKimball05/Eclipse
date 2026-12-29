"""Umbra (umbra.py): a cloned repo, a server that isn't running and a Space's workspace open there, only where an app opens
umbra: links. Nothing's really opened."""
import json
import os
import socket
import sys
from pathlib import Path

import pytest
from PyQt6.QtCore import QUrl
from PyQt6.QtWidgets import QMenu

from browser import integrations_ui, macos, umbra
from browser.models import Tab
from live_helpers import open_page, pause, wait_until

ROW = "Open Repo in Umbra"


def _rows(window, tab):
    feature, menu = window.feature("integrations"), QMenu(window)
    feature.tab_menu(menu, tab, "today")
    return ({a.text(): a.trigger for a in menu.actions()},
            {label: run for label, _icon, run in feature.apps.send_to_actions(tab)})


def test_a_cloned_repo_opens_in_umbra_where_its_links_work(window, tmp_path, monkeypatch):
    clone = tmp_path / "my repo"
    (clone / ".git").mkdir(parents=True)
    window.store.settings["my_apps"] = {"repos_root": str(tmp_path)}
    cloned, other = Tab("https://github.com/me/my%20repo/pulls"), Tab("https://github.com/me/not-here")
    here, opened = [None], []
    monkeypatch.setattr(macos, "app_for_url", lambda url: here[0] if url.startswith("umbra:") else None)
    monkeypatch.setattr(integrations_ui, "open_external", lambda url: opened.append(url.toString(url.ComponentFormattingOption.FullyEncoded)))
    assert not any(ROW in rows for rows in _rows(window, cloned))  # (no Umbra, or one from before it had links)
    here[0] = "Umbra"
    for rows in _rows(window, cloned):
        rows[ROW]()
    assert opened == [f"umbra://open?folder={str(clone).replace('/', '%2F').replace(' ', '%20')}"] * 2
    assert not any(ROW in rows for rows in _rows(window, other))


@pytest.fixture
def sent(monkeypatch, tmp_path):
    """What Umbra's sent, with two workspaces saved in it."""
    out = []
    monkeypatch.setattr(macos, "app_for_url", lambda url: "Umbra")
    monkeypatch.setattr(umbra.QDesktopServices, "openUrl", lambda url: out.append(url.toString(QUrl.ComponentFormattingOption.FullyEncoded)))
    monkeypatch.setattr(umbra, "LINKS", tmp_path / "links.json")
    umbra.LINKS.write_text(json.dumps({"workspaces": [{"name": name, "link": f"umbra://workspace?id={n}"} for n, name in enumerate(("Work", "R&D"))]}))
    return out


def _nothing_at() -> str:
    """A port nothing's waiting at."""
    with socket.socket() as free:
        free.bind(("127.0.0.1", 0))
        return str(free.getsockname()[1])


@pytest.mark.skipif(sys.platform != "darwin", reason="asks macOS's lsof")
def test_a_server_that_isnt_running_opens_a_terminal_where_it_ran(window, site, sent, monkeypatch):
    monkeypatch.setattr(umbra, "home", lambda: Path.cwd().resolve().parent)  # (wherever the tests are run from)
    tab = open_page(window, f"{site}/index.html")
    port = site.rsplit(":", 1)[1]
    servers = lambda: window.store.settings.get("dev_servers", {})  # noqa: E731
    assert wait_until(lambda: port in servers(), 10) and os.path.samefile(servers()[port], os.getcwd())  # (the tests' own server)
    # One that's gone: the same card as ever, with where it ran from
    gone, never = _nothing_at(), _nothing_at()
    servers()[gone] = os.path.join(os.getcwd(), "browser")
    tab.view.load(QUrl(f"http://127.0.0.1:{gone}/"))
    cards = window.unreachable
    assert wait_until(lambda: cards.card(tab.view) is not None, 8)
    card = cards.card(tab.view)
    assert card.start.isVisible() and card.start.text() == "Open in Umbra" and "It last ran from ~/" in card.detail.text()
    if os.environ.get("ECLIPSE_SHOTS"):
        tab.view.window().grab().save(os.path.join(os.environ["ECLIPSE_SHOTS"], "umbra_card.png"))
    card.start.click()
    assert sent == [umbra.umbra_url(servers()[gone]).toString(QUrl.ComponentFormattingOption.FullyEncoded)]
    # One never seen running has none
    tab.view.load(QUrl(f"http://127.0.0.1:{never}/"))
    assert wait_until(lambda: (now := cards.card(tab.view)) is not None and never in now.title.text(), 8)
    assert not cards.card(tab.view).start.isVisible() and "last ran" not in cards.card(tab.view).detail.text()
    window.emit("history_cleared")
    assert not servers()


def test_a_space_has_a_workspace_of_its_own(window, sent, monkeypatch):
    feature, space = window.feature("umbra"), window.store.active_space
    titles = lambda: [text for _icon, text, _act in feature.space_actions(space)]  # noqa: E731
    assert titles() == ["Umbra Workspace…"]
    feature.set_workspace(space, umbra.workspaces()[1])
    assert titles() == ["Open “R&D” in Umbra", "Umbra Workspace…"]
    next(run for text, _icon, run in feature.commands() if text.startswith("Open"))()
    assert sent == ["umbra://workspace?id=1&name=R%26D"]
    # Renamed there: by its name now. Deleted there, or no Umbra: not offered
    umbra.LINKS.write_text(json.dumps({"workspaces": [{"name": "Lab", "link": "umbra://workspace?id=1"}]}))
    assert titles()[0] == "Open “Lab” in Umbra"
    umbra.LINKS.write_text(json.dumps({"workspaces": [{"name": "Work", "link": "umbra://workspace?id=0"}]}))
    assert titles() == ["Umbra Workspace…"]
    monkeypatch.setattr(macos, "app_for_url", lambda url: None)
    assert titles() == [] and feature.commands() == []
    feature.space_deleted(space)
    assert space.id not in window.store.settings["umbra_workspaces"]


def test_choosing_it(window, sent, monkeypatch):
    feature, space, asked = window.feature("umbra"), window.store.active_space, []
    monkeypatch.setattr(umbra.forms, "open_form", lambda *a, **k: asked.append(a) or object())
    feature.choose(space)
    _browser, _title, sections, _buttons, answered = asked[0]
    assert [o["label"] for o in sections[0]["fields"][0]["options"]] == ["None", "Work", "R&D"]
    answered("save", {"workspace": "0"})
    assert feature.workspace(space)["name"] == "Work"
    answered("save", {"workspace": ""})
    assert feature.workspace(space) is None


def test_a_selected_command_and_a_clone_are_only_suggested(window, site, sent, tmp_path, monkeypatch):
    feature, menu = window.feature("umbra"), QMenu(window)
    tab = open_page(window, f"{site}/index.html?q=private")
    repo = Tab("https://github.com/someone/tool/issues")
    window.store.settings["my_apps"] = {"repos_root": str(tmp_path)}

    def cloning():
        rows = QMenu(window)
        feature.tab_menu(rows, repo, "today")
        return [a for a in rows.actions() if a.text() == "Clone in Umbra"]
    assert feature.selection_menu(menu, tab.view, "ls -a") == [] and not cloning()  # (an Umbra that doesn't take them)
    umbra.LINKS.write_text(json.dumps({"can": ["suggest"], "workspaces": []}))
    assert feature.selection_menu(menu, tab.view, "  \n") == []
    feature.selection_menu(menu, tab.view, "$ ls -a")[0].trigger()
    page = QUrl.toPercentEncoding(f"{site}/index.html").data().decode()
    assert sent.pop() == f"umbra://suggest?text=ls%20-a&from={page}"
    # What you couldn't see isn't sent, and it says so
    told = []
    monkeypatch.setattr(window, "toast", lambda text, *a, **k: told.append(text))
    feature.selection_menu(menu, tab.view, "ls \u202e a")[0].trigger()
    assert not sent and "hidden characters" in told[0]
    cloning()[0].trigger()
    folder = QUrl.toPercentEncoding(str(tmp_path)).data().decode()
    link = sent.pop()
    assert link.startswith("umbra://suggest?text=git%20clone%20https%3A%2F%2Fgithub.com%2Fsomeone%2Ftool.git&from=") and link.endswith(f"&folder={folder}")
    (tmp_path / "tool" / ".git").mkdir(parents=True)
    assert not cloning()  # (you have it: Open Repo in Umbra instead)


def test_the_real_form_and_the_one_without_it(window, sent, monkeypatch):
    feature, space = window.feature("umbra"), window.store.active_space
    chosen = lambda: (feature.workspace(space) or {}).get("name")  # noqa: E731
    if umbra.forms.native.available():
        for fields, press, then in (({"workspace": "1"}, "save", "R&D"), ({"workspace": "0"}, "cancel", "R&D"), ({"workspace": ""}, "save", None)):
            form = feature.choose(space)
            assert form is not None and wait_until(form.is_open, 5)
            pause(0.3)
            form.fill(fields, press=press)
            assert wait_until(lambda: not form.is_open(), 5), press  # noqa: B023
            assert wait_until(lambda: chosen() == then, 3), (press, chosen())  # noqa: B023
    monkeypatch.setattr(umbra.forms, "open_form", lambda *a, **k: None)
    asked = []
    monkeypatch.setattr(umbra.QInputDialog, "getItem", lambda *a: asked.append(a[3:5]) or ("Work", True))
    feature.choose(space)
    assert chosen() == "Work" and asked == [(["None", "Work", "R&D"], 0)]
    monkeypatch.setattr(umbra.QInputDialog, "getItem", lambda *a: asked.append(a[3:5]) or ("None", False))
    feature.choose(space)
    assert chosen() == "Work" and asked[1][1] == 1  # (Cancel changes nothing)


def test_theyre_in_the_menus_themselves(window, site, sent, monkeypatch):
    umbra.LINKS.write_text(json.dumps({"can": ["suggest"], "workspaces": []}))
    tab = open_page(window, f"{site}/index.html")
    menu = QMenu(window)
    menu.addAction("Copy")
    window._selection_actions(tab.view, menu, "npm install")
    assert "Send to Umbra" in [a.text() for a in menu.actions()]
    monkeypatch.setattr(tab, "url", "https://github.com/someone/tool")
    rows = QMenu(window)
    monkeypatch.setattr(rows, "exec", lambda *a: None, raising=False)
    monkeypatch.setattr(rows, "popup", lambda *a: None, raising=False)
    monkeypatch.setattr(window, "_menu", lambda *a, **k: rows)
    window.show_tab_menu(tab, window.mapToGlobal(window.rect().center()))
    assert "Clone in Umbra" in [a.text() for a in rows.actions()]
    # From a private window: not where it's from
    monkeypatch.setattr(type(tab.view.page().profile()), "isOffTheRecord", lambda _self: True)
    assert feature_from(window, tab) == ""


def feature_from(window, tab):
    return window.feature("umbra")._from(tab.view, tab.url)


@pytest.fixture
def server_page():
    import http.server
    import threading

    class Page(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(b"<title>Homebase</title>")

        def log_message(self, *_a):
            pass
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Page)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server.server_address[1]
    server.shutdown()


def test_web_apps_open_in_umbra_are_in_the_command_bar(window, server_page, sent):
    feature, port = window.feature("umbra"), server_page
    app = {"name": "Homebase", "device": "mini", "port": port, "link": "umbra://web?device=mini&port=8090"}
    titles = lambda: [text for text, _icon, _run in feature.commands() if "Homebase" in text]  # noqa: E731
    run = lambda: next(run for text, _icon, run in feature.commands() if "Homebase" in text)()  # noqa: E731
    window.store.settings.pop("umbra_web_apps", None)
    assert titles() == []
    umbra.LINKS.write_text(json.dumps({"can": ["suggest"], "workspaces": [], "webApps": [app, {"name": "Odd", "device": "x", "port": port, "link": "https://x.example"}]}))
    assert titles() == ["Open Homebase on mini"] and not any("Odd" in text for text, *_ in feature.commands())
    run()
    tab = window.current_tab
    assert tab.url.startswith(f"http://localhost:{port}") and not sent
    other = window.open_url("about:blank")
    run()
    assert window.current_tab is tab  # (the tab that's on it, not another)
    # Closed in Umbra: it's opened by its link, by Umbra, and so is its page that isn't there any more
    umbra.LINKS.write_text(json.dumps({"can": ["suggest"], "workspaces": [], "webApps": []}))
    assert titles() == ["Reopen Homebase on mini in Umbra"]
    run()
    assert sent.pop() == app["link"]
    window.store.settings.get("dev_servers", {}).pop(str(port), None)
    (text, where, open_it), = feature.server_down(f"http://localhost:{port}/")
    assert (text, where) == ("Open in Umbra", "mini, through Umbra") and feature.server_down("http://localhost:1/") == []
    open_it()
    assert sent.pop() == app["link"]
    window.emit("history_cleared")
    assert titles() == []
    for one in (tab, other):
        window.close_tab(one)
