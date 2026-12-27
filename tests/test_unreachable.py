"""What's said when a page can't be loaded (unreachable.py)."""
from browser import unreachable as u


def test_each_problem_says_what_to_do():
    said = lambda code, url, **k: u.words_for(code, url, **k)[1:]  # noqa: E731
    assert said(u.OFFLINE, "https://example.com/") == ("You're offline", "Check your connection, then try again.")
    assert "by itself" in said(u.OFFLINE, "https://example.com/", waiting=True)[1]
    assert said(u.NO_NAME, "https://www.exmaple.com/a")[0] == "Can't find exmaple.com"
    assert said(u.REFUSED, "http://localhost:3000/")[0] == "Nothing's running at localhost:3000"
    assert said(u.REFUSED, "https://example.com/")[0] == "example.com didn't answer"
    assert "too long" in said(-118, "https://example.com/")[0]
    assert "VPN" in said(-130, "https://example.com/")[0]
    assert said(-312, "https://example.com/")[0] == "Can't open example.com"
    assert said(401, "https://example.com/")[0] == "example.com needs a name and password"  # (the site's own answers)
    assert said(404, "https://example.com/")[0] == "That page isn't there"
    assert said(503, "https://www.example.com/")[0] == "example.com is having trouble"
    assert said(u.NO_FILE, "file:///nowhere.html")[0] == "That file isn't there"


def test_every_icon_is_there():
    import json
    from pathlib import Path

    import qtawesome
    names = json.loads(next((Path(qtawesome.__file__).parent / "fonts").glob("phosphor-charmap*.json")).read_text())
    for code in (u.OFFLINE, u.NO_NAME, u.REFUSED, u.NO_FILE, u.BLOCKED, -118, -100, -111, -312, 401, 403, 404, 429, 500):
        for url in ("http://localhost:3000/", "https://example.com/"):
            assert u.words_for(code, url)[0].removeprefix("ph.") in names
