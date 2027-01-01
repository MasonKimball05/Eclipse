"""A Constellation's star map: its stars, pointing at them and choosing one, the keyboard, and which page led to which."""
import json
import math
import os
import sys
from pathlib import Path

from PyQt6.QtCore import QEvent, Qt
from PyQt6.QtGui import QKeyEvent, QMouseEvent
from PyQt6.QtWidgets import QApplication, QLabel, QPushButton

from live_helpers import open_page, pause, run_js, wait_until
from test_constellation_live import added, feature, shot, shown  # noqa: F401  (feature: the fixture)
sys.path.insert(0, str(Path(__file__).parent.parent))
from test_star_map import TEXTS  # noqa: E402


def mouse(widget, kind, at, button=Qt.MouseButton.NoButton):
    QApplication.sendEvent(widget, QMouseEvent(kind, at, widget.mapToGlobal(at), button, button, Qt.KeyboardModifier.NoModifier))


def click(sky, i):
    mouse(sky, QEvent.Type.MouseButtonPress, sky.at[i], Qt.MouseButton.LeftButton)
    mouse(sky, QEvent.Type.MouseButtonRelease, sky.at[i], Qt.MouseButton.LeftButton)


def press(widget, key):
    QApplication.sendEvent(widget, QKeyEvent(QEvent.Type.KeyPress, key, Qt.KeyboardModifier.NoModifier))


def words(widget) -> str:
    return "\n".join(label.text() for label in widget.findChildren(QLabel) if not label.isHidden())


def paper(feature, texts=TEXTS, over=4):
    one = feature.store.new("Biology paper", "mla", {"sources": 8})
    for n, (title, text) in enumerate(texts.items()):
        feature.store.add(one, {"kind": "web", "title": title, "url": f"https://a.example/{n}", "container": "A Site"},
                          {"title": title, "site": "", "html": f"<p>{text * over}</p>", "words": 200, "text": 1500, "lang": "en"})
    return one


def mapped(window, feature, one):
    feature.open(one)
    page = window.current_tab.view
    page.views["map"].click()
    assert wait_until(lambda: page.map is not None and page.map.sky.here == 1 and page.map.sky.at, 5)
    return page


def test_pointing_choosing_and_back_to_the_list(window, feature):
    one = paper(feature)
    feature.store.quote(one, one["sources"][0], "The guide RNA matters.")
    page = mapped(window, feature, one)
    sky = page.map.sky
    assert len(sky.at) == 5 and not page.cards and sky.size_of(0) > sky.size_of(1)
    assert "Click a star" in words(page.map.about) and "A bigger one" in words(page.map.about)
    assert all(math.dist((a.x(), a.y()), (b.x(), b.y())) > 30 for a in sky.at for b in sky.at if a is not b)
    assert all(sky.rect().toRectF().contains(r) for r in sky.names.values())
    names = list(sky.names.values())
    assert len(names) == 5 and not any(a.intersects(b) for a in names for b in names if a is not b)
    # Pointed at: its lines light up; and go out again
    mouse(sky, QEvent.Type.MouseMove, sky.at[0])
    assert sky.shown == 0 and sky.chosen == -1 and wait_until(lambda: sky.lit == 1, 3)
    QApplication.sendEvent(sky, QEvent(QEvent.Type.Leave))
    assert sky.shown == -1
    # Clicked: what it's near, and why
    click(sky, 0)
    said = words(page.map.about)
    assert "Base editing" in said and "guide RNA" in said and set(page.map.beside) == {1, 2}
    page.map.beside[1].click()  # (on to that one)
    assert sky.chosen == 1 and wait_until(lambda: "Prime editing" in words(page.map.about), 2)
    # It stays chosen when something changes
    feature.store.quote(one, one["sources"][3], "Oil paint dries slowly.")
    was = page.map
    assert wait_until(lambda: page.map is not was, 3) and page.map.sky.chosen == 1
    # What's searched for is the words it's about, and only when asked
    asked = []
    page.browser.open_url, real = lambda url: asked.append(url), page.browser.open_url
    try:
        page.map.more.click()
    finally:
        page.browser.open_url = real
    assert len(asked) == 1 and "editing" in asked[0].lower()
    # In the list, scrolled to
    page.show_source(one["sources"][1]["id"])
    assert wait_until(lambda: len(page.cards) == 5 and page.map is None, 3)
    pause(0.3)
    card = next(c for c in page.cards if c.source is one["sources"][1])
    top = card.mapTo(page.scroll.viewport(), card.rect().topLeft()).y()
    bar = page.scroll.verticalScrollBar()
    assert 0 <= top < page.scroll.viewport().height() and (top < 40 or bar.value() == bar.maximum())


def test_from_star_to_star_with_the_keyboard(window, feature):
    one = paper(feature)
    page = mapped(window, feature, one)
    sky = page.map.sky
    seen = set()
    press(sky, Qt.Key.Key_Right)
    assert sky.chosen >= 0
    for key in (Qt.Key.Key_Right, Qt.Key.Key_Down, Qt.Key.Key_Left, Qt.Key.Key_Up) * 4:
        here = sky.chosen
        press(sky, key)
        if sky.chosen != here and key == Qt.Key.Key_Right:
            assert sky.at[sky.chosen].x() > sky.at[here].x()
        seen.add(sky.chosen)
    assert len(seen) >= 3 and sky.accessibleDescription() == one["sources"][sky.chosen]["title"]
    press(sky, Qt.Key.Key_Escape)
    assert sky.chosen == -1 and "5 sources" in sky.accessibleDescription()
    press(sky, Qt.Key.Key_Down)
    press(sky, Qt.Key.Key_Return)
    assert wait_until(lambda: page.map is None and len(page.cards) == 5, 3)


def test_one_two_and_none(window, feature):
    one = feature.store.new("Paper")
    one["view"] = "map"
    feature.store.save(one)
    feature.open(one)
    page = window.current_tab.view
    assert page.views["map"].isVisible() and page.map is not None and "Each source you add is a star here" in words(page)
    press(page.map.sky, Qt.Key.Key_Down)  # (nowhere to go)
    page.map.sky.setFocus()
    shot(window, "map_empty")
    next(b for b in page.map.findChildren(QPushButton) if b.text() == "Add a Source").click()
    assert wait_until(lambda: page.map is None and "How it works" in words(page), 3)
    page.set_view("map")
    assert wait_until(lambda: page.map is not None, 3)
    feature.store.add(one, {"kind": "book", "title": "<b>Wolf</b> Hall"})
    assert wait_until(lambda: page.map is not None, 3)
    click(page.map.sky, 0)
    said = words(page.map.about)
    assert "<b>Wolf</b> Hall" in said and "only its title" in said and "the only one here" in said
    feature.store.add(one, {"kind": "book", "title": "Oil Paint"})
    assert wait_until(lambda: len(page.map.sky.at) == 2 and page.map.sky.here == 1, 3)
    # A narrow half of a Split View: still all there
    page.map.setFixedWidth(300)
    pause(0.1)
    assert all(0 < p.x() < 300 for p in page.map.sky.at)


def test_a_page_opened_from_another(window, site, feature):
    one = feature.store.new("Paper")
    _, first, _ = added(window, feature, site + "/journal.html", one)
    view = window.current_tab.view
    run_js(view, "(() => { const a = document.createElement('a'); a.href = '/article.html'; document.body.append(a); a.click(); })()")
    assert wait_until(lambda: view.url().path() == "/article.html" and not window.current_tab.loading, 10)
    pause(0.3)
    got = []
    feature.add_view(view, one, lambda *all_: got.append(all_))
    assert wait_until(lambda: got, 10)
    second = got[0][1]
    assert second["led"] == first["id"]
    # Typed in, from that same tab: nothing led to it
    open_page(window, site + "/journal.html")
    open_page(window, site + "/index.html")
    _, third, _ = added(window, feature, site + "/long.html", one)
    assert third["led"] == ""
    page = mapped(window, feature, one)
    click(page.map.sky, 0)
    assert page.map.led == [(0, 1)] and "Led to" in words(page.map.about)
    click(page.map.sky, 1)
    assert "Opened from" in words(page.map.about)


def test_how_it_looks(window, feature):
    """For looking at: NATIVE_SHOTS (and MAP_PAGES, real pages' texts)."""
    folder = os.environ.get("NATIVE_SHOTS")
    pages = os.environ.get("MAP_PAGES")
    texts = {p["title"]: p["html"] for p in json.loads(Path(pages).read_text()) if p["html"]} if folder and pages else TEXTS
    one = paper(feature, texts, 1)
    for i, many in ((0, 3), (2, 1), (4, 6)):
        for n in range(many if len(texts) > 4 else 0):
            feature.store.quote(one, one["sources"][i], f"{one['sources'][i]['title']} number {n}")
    one["sources"][3]["led"] = one["sources"][0]["id"]
    feature.store.add(one, {"kind": "book", "title": "Editing Humanity: The CRISPR Revolution and the Guide RNA"})
    space = window.store.active_space.home if hasattr(window.store.active_space, "home") else window.store.active_space
    was = dict(space.theme)
    page = mapped(window, feature, one)
    try:
        for mode in ("light", "dark"):
            space.theme = {**was, "mode": mode}
            window.apply_theme()
            pause(0.8)
            assert page.map is not None
            shot(window, f"map_{mode}")
        sky = page.map.sky
        click(sky, 0)
        pause(0.5)
        shot(window, "map_chosen")
        mouse(sky, QEvent.Type.MouseMove, sky.at[len(sky.at) // 2])
        pause(0.5)
        shot(sky, "map_pointed")
    finally:
        space.theme = was
        window.apply_theme()
