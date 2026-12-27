# Tabs from your other computers (browser/other_tabs.py): what's sent, and what's read back, as plain data.

import json
import time

from browser import other_tabs
from browser.models import Space, Tab


class Store:
    def __init__(self, *spaces):
        self.spaces = self.everywhere = spaces


def _space(name, *urls):
    space = Space(name, "#3366ff", "")
    space.today = [Tab(u, f"Page {i}", last_active=100 + i) for i, u in enumerate(urls)]
    return space


def _list(device="mac2", **more):
    return {"format": "eclipse-today", "device": device, "name": "Studio", "written": time.time(),
            "tabs": [{"url": "https://example.com/a", "title": "A", "space": "Work", "active": 5}], **more}


def test_only_pages_the_others_could_open_are_sent():
    store = Store(_space("Work", "https://example.com/a", "http://localhost:5173/", "https://me:secret@example.com/",
                         "note:abc", "file:///etc/hosts", "http://192.168.0.1/admin"),
                  _space("Home", "https://example.org/b"))
    store.spaces[0].pinned = [Tab("https://pinned.example/", "Pinned")]
    assert sorted((t["url"], t["space"]) for t in other_tabs.today(store)) == \
        [("https://example.com/a", "Work"), ("https://example.org/b", "Home")]


def test_the_others_are_read_and_this_one_isnt(tmp_path):
    now = time.time()
    for name, data in {"mac1": _list("mac1"), "mac2": _list(), "old": _list("old", written=now - 40 * 86400),
                       "odd": ["no"], "nested": {"format": "eclipse-today", "device": 7}}.items():
        (tmp_path / f"{name}.json").write_text(json.dumps(data))
    (tmp_path / "broken.json").write_text("{")
    assert [d["device"] for d in other_tabs.read(tmp_path, "mac1", now)] == ["mac2"]
    assert other_tabs.read(tmp_path / "missing", "mac1", now) == []


def test_a_list_from_the_cloud_is_made_safe():
    tabs = [{"url": "javascript:alert(1)", "title": "x"}, {"url": "file:///etc/hosts"}, "no", None,
            {"url": "https://ok.example/", "title": "A\u202e\nB", "active": "soon"}] + \
        [{"url": f"https://example.com/{i}"} for i in range(500)]
    found = other_tabs.clean(_list(tabs=tabs, name=None))
    assert found["name"] == "Another computer" and len(found["tabs"]) <= other_tabs.MOST_TABS
    assert found["tabs"][0] == {"url": "https://ok.example/", "title": "AB", "space": "", "active": 0}
    assert all(t["url"].startswith("https://") for t in found["tabs"])
    assert other_tabs.clean(_list(tabs="no"))["tabs"] == [] and other_tabs.clean(_list(written="now")) is None
