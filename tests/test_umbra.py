"""Umbra, a terminal app, where Eclipse needs a terminal (umbra.py)."""
import json
import os
import socket
import subprocess
import sys

import pytest

from browser import umbra


def test_which_pages_are_a_server_of_yours():
    said = umbra.local_port
    assert [said(u) for u in ("http://localhost:3000/a", "http://127.0.0.1:8090/", "http://[::1]:5173/", "http://app.localhost:80/", "https://localhost/")] == \
        ["3000", "8090", "5173", "80", "443"]
    assert not any(said(u) for u in ("https://example.com:3000/", "http://127.example.com/", "file:///Users/me/a.html", "http://site.test:3000/", ""))


def test_the_list_umbra_keeps(tmp_path):
    path = tmp_path / "links.json"
    assert umbra.workspaces(path) == []  # (no Umbra)
    path.write_text(json.dumps({"version": 1, "devices": [], "workspaces": [
        {"name": "School & work", "detail": "3 tabs", "link": "umbra://workspace?id=AB-12"}, {"name": "", "link": "umbra://workspace?id=x"},
        {"name": "Odd", "link": "umbra://workspace?name=Odd"}]}))
    assert umbra.workspaces(path) == [{"id": "AB-12", "name": "School & work"}]
    for damaged in ("", "[]", '{"workspaces": 3}', '{"workspaces": [{"name": "a"}]}', '{"workspaces": ["a"]}'):
        path.write_text(damaged)
        assert umbra.workspaces(path) == []


def test_only_a_projects_folder_counts(tmp_path, monkeypatch):
    monkeypatch.setattr(umbra, "home", tmp_path.resolve)
    for name in ("code/site", "Library/Containers/x", ".config/y"):
        (tmp_path / name).mkdir(parents=True)
    assert umbra.a_projects(str(tmp_path / "code/site"))
    assert not any(umbra.a_projects(str(p)) for p in (tmp_path, tmp_path / "Library/Containers/x", tmp_path / ".config/y", tmp_path / "gone", "/", "/usr"))


# (not http.server: it looks its computer's name up before it listens, which took longer than the test on GitHub's Macs)
LISTENS = "import socket, sys, time; s = socket.create_server(('127.0.0.1', int(sys.argv[1]))); print('listening', flush=True); time.sleep(60)"


@pytest.mark.skipif(sys.platform != "darwin", reason="asks macOS's lsof")
def test_the_folder_a_server_was_started_in(tmp_path, monkeypatch):
    monkeypatch.setattr(umbra, "home", tmp_path.resolve)
    site = tmp_path / "my site"
    site.mkdir()
    with socket.socket() as free:
        free.bind(("127.0.0.1", 0))
        port = str(free.getsockname()[1])
    assert umbra.running_from(port) == ""
    server = subprocess.Popen([sys.executable, "-c", LISTENS, port], cwd=site, stdout=subprocess.PIPE)
    try:
        assert server.stdout.readline().strip() == b"listening"
        found = umbra.running_from(port)
        assert found and os.path.samefile(found, site)
    finally:
        server.kill()
        server.wait()
    assert umbra.running_from("no port") == ""


def test_a_command_as_its_selected():
    assert umbra.command_in("\n  $ npm install\u2029$ npm\xa0start  \n") == "npm install\nnpm start"
    assert umbra.command_in("echo $HOME\n$ ls") == "echo $HOME\n$ ls"  # (not every line: left as it is)
    assert umbra.command_in("  \n ") == ""


@pytest.mark.parametrize("command, sent", [
    ("npm install", True), ("printf 'é — ✓ 日本'\nls", True), ("", False), ("a" * 1501, False), ("a\n" * 20 + "a", False),
    ("ls \u202egnp.x", False), ("ls\u200b", False), ("ls \x1b[2J", False), ("ls\rrm", False), ("ls\u3000-a", False), ("ls\u3164", False),
    ("ls\ue000", False), ("ls\U000e0041", False), ("ls\ufe0f", False), ("ls\u034f", False), ("ls\u180b", False), ("ls\U000e0101", False)])
def test_nothing_you_couldnt_see_is_sent(command, sent):
    assert bool(umbra.wont_send(command)) is not sent


@pytest.mark.parametrize("command, together", [
    ("cd app\nnpm install && npm start", False), ("# don't skip this\nls", False), ("echo 'a | b' \"c && d\"", False), ("grep x <<< \"$a\"", False),
    ("for f in *; do echo $f; done\nls", False), ("if [ -f a ]; then rm a; fi", False), ("git commit -m \"if it's done\"", False),
    ("f() { ls; }", False), ("echo a#b (c)", False), ("echo it\\'s", False), ("make for-me\nnpm run done", False), ("ls # what's here", False),
    ("docker run \\\n  -p 80:80 x", True), ("ls |\ngrep a", True), ("a &&\nb", True), ("a ||\nb", True), ("cat <<EOF\nhi\nEOF", True), ("echo 'a\nb'", True),
    ("if true\nthen ls\nfi", True), ("for f in *; do\n  ls\ndone", True), ("f() {\n  ls\n}", True), ("(cd a\nls)", True), ("ls \\", True)])
def test_lines_that_only_work_together_arent_sent(command, together):
    assert umbra.needs_all(command) is together and bool(umbra.wont_send(command)) is together


def test_the_link_says_where_its_from_and_no_more():
    from urllib.parse import parse_qsl
    url = umbra.suggest_url("a && b #1+2\nc", "https://me:secret@docs.example/x?token=1#y", "/tmp/my code")
    values = dict(parse_qsl(url.query(url.ComponentFormattingOption.FullyEncoded), separator="&"))
    assert (url.scheme(), url.host()) == ("umbra", "suggest")
    assert values == {"text": "a && b #1+2\nc", "from": "https://docs.example/x", "folder": "/tmp/my code"}
    assert "from" not in umbra.suggest_url("ls", "file:///Users/me/x.html").query()
    longest = umbra.suggest_url("a b\n" * 19 + "~" * 1400, "https://docs.example/" + "x" * 900, "/" + "y" * 200)
    assert len(longest.toString(url.ComponentFormattingOption.FullyEncoded)) < 5000


def test_a_page_of_a_repo_can_be_cloned():
    assert umbra.clone_command("https://github.com/me/my.repo-1/pull/3") == "git clone https://github.com/me/my.repo-1.git"
    for url in ("https://github.com/me", "https://github.com/settings/profile", "https://example.com/me/repo", "https://github.com/me/a;b", "https://github.com/me/--upload", "https://github.com/me/.."):
        assert umbra.clone_command(url) == "", url


def test_only_where_umbra_takes_them(tmp_path, monkeypatch):
    monkeypatch.setattr(umbra, "umbra_opens", lambda: True)
    path = tmp_path / "links.json"
    assert not umbra.suggests(path)
    for text, can in (('{"version": 1}', False), ('{"can": []}', False), ('{"can": 3}', False), ('{"can": ["suggest"]}', True)):
        path.write_text(text)
        assert umbra.suggests(path) is can


def test_where_your_servers_run_from_isnt_synced(tmp_path, monkeypatch):
    from types import SimpleNamespace

    from browser import sync
    here = SimpleNamespace(spaces=[], favorites=[], settings={umbra.SERVERS: {"3000": "/Users/me/secret"}, umbra.WORKSPACES: {"a": {"id": "1", "name": "secret"}}})
    assert "secret" not in str(sync.snapshot(here))


def test_a_web_apps_page_is_only_ever_its_port_on_this_computer(tmp_path):
    def page(given):
        path = tmp_path / "links.json"
        path.write_text(json.dumps({"webApps": [{"name": "A", "device": "mini", "port": 52001, "link": "umbra://web?device=mini&port=8090",
                                                 **({"page": given} if given is not None else {})}]}))
        (one,) = umbra.web_apps(path)
        return one["page"]
    assert page("https://localhost:52001") == "https://localhost:52001"
    assert page("https://localhost:52001/app") == "https://localhost:52001/app"
    for other in (None, 5, "", "https://localhost:52002", "https://localhost", "https://example.com:52001", "file://localhost:52001/x",
                  "javascript:alert(1)", "https://me:pw@localhost:52001", "https://localhost.example.com:52001"):
        assert page(other) == "http://localhost:52001/", other
