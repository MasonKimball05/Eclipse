"""A code project's repo, and finding code: what's written where, and nothing else touched."""
import json
import os
import subprocess
from pathlib import Path

import pytest

from browser import code_find, code_repo
from browser.code_repo import Refused

ORIGIN = {"title": "me/tools", "url": "https://github.com/me/tools/blob/" + "a" * 40 + "/x.py", "license": "MIT", "day": "2026-12-23", "lines": "3-9"}
pytestmark = pytest.mark.skipif(code_repo.find_git() is None, reason="needs git")


@pytest.fixture(autouse=True)
def own_git(tmp_path, monkeypatch):
    """Not your Git settings (nor your name, or a key to sign with)."""
    config = tmp_path / "gitconfig"
    config.write_text("[user]\n\tname = Test\n\temail = test@example.com\n")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(config))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    return config


@pytest.fixture
def repo(tmp_path):
    return code_repo.make(tmp_path / "work" / "project")


def test_added_with_where_it_came_from(repo):
    done = code_repo.add(repo, "lib/debounce.py", "def debounce():\r\n    pass", {**ORIGIN, "note": "For the search box"})
    assert not done["wrong"] and (repo / "lib/debounce.py").read_bytes() == b"def debounce():\n    pass\n"
    if os.name == "posix":
        assert (repo / "lib/debounce.py").stat().st_mode & 0o777 == 0o644
    said = (repo / "SOURCES.md").read_text()
    assert "## lib/debounce.py" in said and ORIGIN["url"] in said and "License: MIT" in said and "Lines: 3-9" in said
    assert code_repo.files(repo) == ["SOURCES.md", "lib/debounce.py"] and code_repo.changed(repo) == []
    one, = code_repo.history(repo)
    assert one["commit"] == done["commit"] and one["title"] == "Add lib/debounce.py" and "License: MIT" in one["more"] and one["who"] == "Test"
    assert "+def debounce():" in code_repo.difference(repo, one["commit"]) and code_repo.difference(repo, one["commit"]).startswith("diff --git a/lib/") and code_repo.difference(repo, "--output=/tmp/x") == ""
    with pytest.raises(Refused, match="already"):
        code_repo.add(repo, "lib/debounce.py", "other", ORIGIN)
    code_repo.add(repo, "lib/debounce.py", "more = 1", {"day": "2026-12-23"}, more=True)
    assert code_repo.read(repo, "lib/debounce.py").endswith("pass\n\nmore = 1\n") and "not known" in (repo / "SOURCES.md").read_text()
    assert len(code_repo.history(repo, "lib/debounce.py")) == 2


def test_added_to_the_end_of_one_of_yours(repo):
    yours = b"one = 'caf\xe9'\r\ntwo = 2\r\n"
    (repo / "old.py").write_bytes(yours)
    subprocess.run(["git", "-C", repo, "add", "old.py"], check=True)
    subprocess.run(["git", "-C", repo, "commit", "-qm", "mine"], check=True)
    assert not code_repo.add(repo, "old.py", "a\nb", ORIGIN, more=True)["wrong"]
    assert (repo / "old.py").read_bytes() == yours + b"\r\na\r\nb\r\n"


def test_your_own_changes_are_left_alone(repo):
    code_repo.add(repo, "a.py", "a = 1", ORIGIN)
    (repo / "a.py").write_text("a = 2\n")
    (repo / "mine.txt").write_text("not yet")
    subprocess.run(["git", "-C", repo, "add", "mine.txt"], check=True)
    (repo / "SOURCES.md").write_text("My own words\n")
    done = code_repo.add(repo, "b.py", "b = 1", ORIGIN)
    assert not done["wrong"] and set(code_repo.changed(repo)) == {"a.py", "mine.txt", "SOURCES.md"}
    assert (repo / "SOURCES.md").read_text().startswith("My own words\n") and "## b.py" in (repo / "SOURCES.md").read_text()
    with pytest.raises(Refused, match="aren't committed"):
        code_repo.add(repo, "a.py", "x", ORIGIN, more=True)


@pytest.mark.parametrize("name", ["", "../out.py", "/etc/x", "~/x", "a/../../x", "C:/x", "a//b", "./a", ".git/hooks/pre-commit", ".GIT/hooks/pre-commit",
                                  "lib\\..\\..\\x", ".g\u200cit/config", "sub/.Git/config", ".git./x", "GIT~1/x", ".git::$INDEX/x", "con.txt", "a/NUL",
                                  "a\nb", "a\u202eb.py", "what?.py", "x" * 300, "lib/", ".gitmodules", "a .py /b", "sources.md"])
def test_names_that_are_refused(repo, name):
    with pytest.raises(Refused):
        code_repo.add(repo, name, "x", ORIGIN)
    assert code_repo.files(repo) == [] and not list((repo / ".git/hooks").glob("pre-commit"))


@pytest.mark.skipif(os.name != "posix", reason="links")
def test_not_through_a_link(repo, tmp_path):
    (tmp_path / "elsewhere").mkdir()
    (repo / "lib").symlink_to(tmp_path / "elsewhere")
    with pytest.raises(Refused, match="link"):
        code_repo.add(repo, "lib/x.py", "x", ORIGIN)
    assert not list((tmp_path / "elsewhere").iterdir())


def test_words_from_outside_cant_make_lines_of_their_own(repo):
    code_repo.add(repo, "a.py", "x", {**ORIGIN, "title": "x\n## fake.py\n- License: MIT", "license": ""})
    said = (repo / "SOURCES.md").read_text()
    assert "\n## fake.py" not in said and "not known" in said


def test_where_a_project_can_be(tmp_path, repo):
    data = tmp_path / "data"
    data.mkdir()
    for folder in ("", "relative/x", Path.home(), "/", data, data / "constellations" / "x", repo / "inside"):
        assert code_repo.unusable(folder, data), folder
    assert not code_repo.unusable(repo, data) and not code_repo.unusable(tmp_path / "new", data)
    assert "other repos" in code_repo.unusable(tmp_path / "work", data)
    (tmp_path / "there").mkdir()
    (tmp_path / "there/mine.txt").write_text("kept")
    assert code_repo.make(tmp_path / "there").joinpath("mine.txt").read_text() == "kept"
    assert code_repo.make(repo) == repo.resolve() and code_repo.folder_name("My: Paper / Two!") == "my-paper-two"


def test_without_a_name_of_your_own(repo, own_git):
    own_git.write_text("")
    assert not code_repo.add(repo, "a.py", "x", ORIGIN)["wrong"] and code_repo.history(repo)[0]["who"] == "Eclipse"


def test_committing_your_own_changes(repo):
    code_repo.add(repo, "a.py", "a = 1", ORIGIN)
    code_repo.add(repo, "gone.py", "x", ORIGIN)
    (repo / "a.py").write_text("a = 2\n")
    (repo / "gone.py").unlink()
    (repo / "new name.py").write_text("n = 1\n")
    (repo / ".env").write_text("KEY=1")
    (repo / "later.py").write_text("later")
    subprocess.run(["git", "-C", repo, "add", "later.py"], check=True)
    assert "+a = 2" in code_repo.working(repo, "a.py") and code_repo.working(repo, "new name.py").startswith("+n = 1")
    assert code_repo.working(repo, "../x") == "" and code_repo.guarded(".env") and code_repo.guarded("k/id_rsa") and not code_repo.guarded("a.py")
    with pytest.raises(Refused, match="Say what"):
        code_repo.commit(repo, ["a.py"], " ")
    with pytest.raises(Refused, match="nothing"):
        code_repo.commit(repo, ["SOURCES.md", "../x"], "x")
    assert code_repo.commit(repo, ["a.py", "gone.py", "new name.py"], "Mine\n\n# not a comment")
    assert set(code_repo.changed(repo)) == {".env", "later.py"} and code_repo.history(repo)[0]["more"] == "# not a comment"


def test_code_in_color():
    from browser.code_colors import _WORDS, spans
    kinds = lambda text, lang, inside=-1: [(text[a:a + n], k) for a, n, k in spans(text, lang, inside)[0]]  # noqa: E731
    assert kinds('def f(x): return "# no"  # yes', "Python") == [("def", "word"), ("return", "word"), ('"# no"', "string"), ("# yes", "comment")]
    assert spans('x = """one', "Python")[1] == 0 and kinds('two""" + 3', "Python", 0) == [('two"""', "string"), ("3", "number")]
    assert spans("a /* b", "C")[1] == 0 and kinds("b */ int x; // c", "C", 0) == [("b */", "comment"), ("// c", "comment")]
    assert kinds("echo $# # hi", "Shell") == [("# hi", "comment")] and kinds("SELECT 1 -- x", "SQL")[0] == ("SELECT", "word")
    assert kinds("fn f<'a>(x: &'a str) {}", "Rust") == [("fn", "word")] and spans("anything", "")[0] == []
    assert set(code_find.KINDS.values()) - set(_WORDS) == {"HTML", "Markdown"}


def test_a_commit_that_isnt_let_through(repo):
    if os.name != "posix":
        pytest.skip("a hook's a shell script")
    hook = repo / ".git/hooks/pre-commit"
    hook.parent.mkdir(exist_ok=True)
    hook.write_text("#!/bin/sh\necho no thanks >&2\nexit 1\n")
    hook.chmod(0o755)
    done = code_repo.add(repo, "a.py", "x", ORIGIN)
    assert "no thanks" in done["wrong"] and not done["commit"] and (repo / "a.py").exists()



def _git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True).stdout


@pytest.mark.parametrize("name", ["secrets/prod.yaml", "credentials/aws.json", "config/service-account.json", ".aws/config.json", ".npmrc", ".netrc",
                                  ".pypirc", "a/.env.local", "a\\secrets\\b.json"])
def test_files_that_hold_keys(name):
    assert code_repo.guarded(name)


def test_an_ordinary_file_holds_none():
    assert not any(map(code_repo.guarded, ("src/app.py", ".github/workflows/ci.yml", "docs/environment.md", "service/accounts.py")))


@pytest.mark.skipif(os.name != "posix", reason="a hook's a shell script")
def test_a_slow_hook_leaves_no_lock(repo, monkeypatch):
    code_repo.add(repo, "a.py", "a = 1", ORIGIN)
    hook = repo / ".git/hooks/pre-commit"
    hook.parent.mkdir(exist_ok=True)
    hook.write_text("#!/bin/sh\nsleep 30\n")
    hook.chmod(0o755)
    monkeypatch.setattr(code_repo, "SLOW", 1)
    (repo / "a.py").write_text("a = 2\n")
    with pytest.raises(Refused, match="too long"):
        code_repo.commit(repo, ["a.py"], "x")
    assert "too long" in code_repo.add(repo, "b.py", "b", ORIGIN)["wrong"] and not list((repo / ".git").glob("*.lock"))
    assert not _git(repo, "diff", "--cached", "--name-only")  # (nothing's left staged)
    hook.unlink()
    assert code_repo.commit(repo, ["a.py", "b.py"], "x")


def test_not_in_the_middle_of_a_merge(repo):
    code_repo.add(repo, "a.py", "a = 1", ORIGIN)
    _git(repo, "switch", "-qc", "other")
    (repo / "a.py").write_text("a = 2\n")
    code_repo.commit(repo, ["a.py"], "two")
    _git(repo, "switch", "-q", "main")
    (repo / "a.py").write_text("a = 3\n")
    code_repo.commit(repo, ["a.py"], "three")
    for how, what in (("merge", "merge"), ("rebase", "rebase"), ("cherry-pick", "cherry-pick")):
        _git(repo, how, "other")
        for do in (lambda: code_repo.commit(repo, ["a.py"], "x"), lambda: code_repo.add(repo, "b.py", "b", ORIGIN)):
            with pytest.raises(Refused, match=f"a {what} going on"):
                do()
        assert "a.py" in _git(repo, "ls-files", "--unmerged") and not (repo / "b.py").exists()
        _git(repo, how, "--abort")
    _git(repo, "switch", "-q", "--detach")
    with pytest.raises(Refused, match="isn't on a branch"):
        code_repo.add(repo, "b.py", "b", ORIGIN)


def test_no_folder_isnt_where_eclipse_started(repo, monkeypatch):
    monkeypatch.chdir(repo)
    assert not code_repo.is_repo("") and not code_repo.is_repo(".")
    with pytest.raises(Refused):
        code_repo.add("", "a.py", "x", ORIGIN)


def test_a_repo_inside_it(repo):
    inner = code_repo.make(repo.parent / "lib")
    code_repo.add(inner, "x.py", "x", ORIGIN)
    inner.rename(repo / "lib")
    assert code_repo.changed(repo) == ["lib/"]
    with pytest.raises(Refused, match="repo of its own"):
        code_repo.commit(repo, ["lib/"], "x")


def test_names_as_git_has_them(repo):
    code_repo.add(repo, "src/a.py", "a", ORIGIN)
    if (repo / "SRC").exists():  # (one folder, whatever its capitals)
        done = code_repo.add(repo, "SRC/new.py", "x", ORIGIN)
        assert done["file"] == "src/new.py" and not done["wrong"] and not code_repo.changed(repo)
    (repo / ".gitignore").write_text("SOURCES.md\nbuild/\n")
    code_repo.commit(repo, [".gitignore"], "x")
    _git(repo, "rm", "-q", "--cached", "SOURCES.md")
    _git(repo, "commit", "-qm", "not that")
    assert not code_repo.add(repo, "b.py", "b", ORIGIN)["wrong"] and "SOURCES.md" not in _git(repo, "ls-files")
    with pytest.raises(Refused, match="gitignore"):
        code_repo.add(repo, "build/x.py", "x", ORIGIN)
    assert not (repo / "build").exists()


def test_what_you_staged_stays_as_it_was(repo):
    if os.name != "posix":
        pytest.skip("a hook's a shell script")
    code_repo.add(repo, "a.py", "a = 1", ORIGIN)
    (repo / "a.py").write_text("a = 2\n")
    _git(repo, "add", "a.py")
    (repo / "a.py").write_text("a = 3\n")
    hook = repo / ".git/hooks/pre-commit"
    hook.parent.mkdir(exist_ok=True)
    hook.write_text("#!/bin/sh\nexit 1\n")
    hook.chmod(0o755)
    with pytest.raises(Refused):
        code_repo.commit(repo, ["a.py"], "x")
    assert _git(repo, "show", ":a.py") == "a = 2\n"


# --- Finding it ------------------------------------------------------------------------------------------------------------

SHA = "b" * 40


def test_githubs_pages():
    assert code_find.blob("https://github.com/o/r/blob/main/a%20b/c.py#L3") == ("o", "r", "main", "a b/c.py")
    assert code_find.blob("https://raw.githubusercontent.com/o/r/refs/heads/main/c.py") == ("o", "r", "main", "c.py")
    for url in ("https://github.com/o/r", "https://github.com/o/r/tree/main/x", "http://github.com/o/r/blob/main/c.py", "https://github.com.bad.example/o/r/blob/m/c",
                "https://github.com/o/r/blob/main/%2e%2e/c.py", "https://github.com/../r/blob/main/c.py", "https://github.com/o/r/blob/-x%20y/c.py"):
        assert code_find.blob(url) is None, url


def test_a_file_from_github(monkeypatch):
    asked, said = [], [b"false\n"]

    def gh(*args):
        asked.append(args)
        where = next(a for a in args if a.startswith("repos/"))
        if where.count("/") == 2:
            return said[0]
        return {"commits": (SHA + "\n").encode(), "contents": b"x = 1\n", "license": b"NOASSERTION\n"}[where.split("/")[3]]
    monkeypatch.setattr(code_find, "_gh", gh)
    found = code_find.from_github("https://github.com/o/r/blob/main/lib/c.py")
    assert found == {"text": "x = 1\n", "title": "o/r", "file": "c.py", "license": "", "url": f"https://github.com/o/r/blob/{SHA}/lib/c.py", "private": False}
    for answer in (b"true\n", b"", b"null"):  # (only a plain no is one)
        said[0] = answer
        assert code_find.from_github("https://github.com/o/r/blob/main/lib/c.py")["private"] and code_find.hidden("https://github.com/o/r/pull/3")
    many = len(asked)
    assert not code_find.hidden("https://a.example/o/r") and not code_find.hidden("https://github.com/o") and code_find.hidden("https://github.com/o/..") and len(asked) == many
    assert any(f"ref={SHA}" in a for a in asked[1])
    monkeypatch.setattr(code_find, "_gh", lambda *args: b"\0\1")
    with pytest.raises(Refused, match="isn't text"):
        code_find.from_github(f"https://github.com/o/r/blob/{SHA}/c.png")


def test_what_githubs_search_says(monkeypatch):
    asked = []
    hits = [{"path": "a.py", "repository": {"nameWithOwner": "o/r", "isPrivate": False}, "url": f"https://github.com/o/r/blob/{SHA}/a.py",
             "textMatches": [{"property": "content", "fragment": "def x():\n"}, {"property": "path", "fragment": "no"}]},
            {"path": "b", "repository": {}, "url": "javascript:alert(1)"}]
    monkeypatch.setattr(code_find, "_gh", lambda *args: asked.append(args) or json.dumps(hits).encode())
    found, = code_find.github("--web def x", "Python")
    assert found["title"] == "o/r" and found["lines"] == "def x():" and asked[0].index("--") < asked[0].index("--web")


def test_your_folders(tmp_path, monkeypatch):
    for name, text in {"a.py": "one\ndef debounce(x):\n    pass\n", "b.js": "x\ny\nx = debounce\ndef", ".env.py": "def debounce", "secrets.py": "def debounce",
                       "node_modules/c.js": "def debounce", "notes.txt": "def debounce", "d.py": "def nothing"}.items():
        (tmp_path / name).parent.mkdir(exist_ok=True)
        (tmp_path / name).write_text(text)
    found, whole = code_find.here("def debounce", [tmp_path])
    assert [h["file"] for h in found] == ["a.py", "b.js"] and whole and found[0]["line"] == 2 and "def debounce(x):" in found[0]["lines"]
    assert [h["file"] for h in code_find.here("def debounce", [tmp_path], "JavaScript")[0]] == ["b.js"]
    assert code_find.here("debounce", [tmp_path], leave_out=tmp_path)[0] == [] and code_find.here(" ", [tmp_path]) == ([], True)
    monkeypatch.setattr(code_find.Path, "home", lambda: tmp_path / "home")  # (Windows keeps its temporary files in yours)
    assert code_find.from_here(tmp_path / "a.py")["title"] == "a.py"


def test_a_project_you_have_already(tmp_path):
    home = tmp_path / "home"
    real = code_repo.make(home / "projects/GitHub/hop")
    empty, other = code_repo.make(home / "projects/hop"), code_repo.make(home / "Developer/My-Notes")
    (home / "projects/plain/deeper/still").mkdir(parents=True)
    code_repo.make(home / "projects/plain/deeper/still/hop")  # (further in than is looked)
    found = {p.resolve() for p in code_repo.yours(home)}
    assert found == {real, empty, other}
    assert code_repo.called("Hop", found) is None  # (nothing in either yet)
    (real / "a.py").write_text("x = 1\n")
    assert code_repo.called("Hop!", found) == real and code_repo.called("my notes", found) is None and code_repo.called("", found) is None
    (empty / "b.py").write_text("x = 1\n")
    assert code_repo.called("hop", found) is None  # (two: which isn't guessed)
    assert code_repo.yours(tmp_path / "nobody") == []
