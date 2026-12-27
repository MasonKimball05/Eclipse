"""Moons: a piece of a page picked off, live in a window of its own that's no tab; kept, hidden, removed."""
import json
import os
import time

import pytest
from PyQt6 import sip
from PyQt6.QtCore import QCoreApplication, QEvent, QPoint, QRect, Qt, QTimer
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QMenu

from browser import macos
from live_helpers import open_page, pause, run_js, wait_until


@pytest.fixture
def moons(window, site):
    feature = window.feature("moons")
    moons = feature.moons
    assert not moons.kept
    moons.removed.clear()
    moons._pointing.blockSignals(True)  # (where your own pointer is says nothing here)
    yield moons
    moons._pointing.blockSignals(False)
    for moon in list(moons.kept):
        moons.remove(moon["id"])
    moons.set_hidden(False)
    feature._picking = None
    for key in ("moon_pin", "moon_clear", "moon_rest"):
        window.store.settings.pop(key, None)


def pick(window, view, selector, key=""):
    """Point at `selector` and click it, as the mouse would, the picker being up."""
    window.feature("moons").pick()
    assert wait_until(lambda: run_js(view, "!!window.__eclipseMoon"), 5)
    run_js(view, f"""(() => {{
      const el = document.querySelector({json.dumps(selector)}), send = (kind) =>
        el.dispatchEvent(new MouseEvent(kind, {{bubbles: true, cancelable: true}}));
      send('mousemove');
      if ({json.dumps(key)}) dispatchEvent(new KeyboardEvent('keydown', {{key: {json.dumps(key)}}}));
      send('click'); window.__eclipseMoon && send('click'); return 1; }})()""")  # (held, then made)


@pytest.fixture
def match(window, site, moons):
    tab = open_page(window, f"{site}/moon.html")
    run_js(tab.view, "scrollTo(0, 700); 1")
    pick(window, tab.view, ".board")
    assert wait_until(lambda: moons.windows, 5)
    made = next(iter(moons.windows.values()))
    assert wait_until(lambda: made.kind.rect is not None and made.note.isHidden(), 10)
    yield made
    if window.store.locate(tab):
        window.close_tab(tab)


def shown(made, size=(20, 20)):
    """The color at a point of the Moon's piece."""
    image = made.body.grab().toImage()
    ratio = image.devicePixelRatio()
    return image.pixelColor(round(size[0] * ratio), round(size[1] * ratio)).name()


def test_a_piece_of_a_page_becomes_a_moon_thats_no_tab(window, site, match, moons):
    tabs, history = len(list(window.store.all_tabs())), len(window.store.history)
    assert (match.width(), match.height()) == (340, round(match.kind.rect[3] * 340 / match.kind.rect[2]))
    assert match.moon["title"] == "The Match" and match.kind.what["tag"] == "DIV"
    assert run_js(match.kind.view, "window.__eclipseMoon") is None and not run_js(window.current_tab.view,
                                                                                "!!window.__eclipseMoon")
    # Only the piece: the header that stays, and everything else, can't be seen
    look = "getComputedStyle(document.querySelector('%s')).visibility"
    assert [run_js(match.kind.view, look % s) for s in ("#top", "main p", ".board", ".score")] == \
        ["hidden", "hidden", "visible", "visible"]
    assert wait_until(lambda: shown(match, (170, 8)) == "#ffffff", 3)  # (the board's white: it's in its place)
    assert match.moon in window.store.settings["moons"] and len(moons.kept) == 1
    assert len(list(window.store.all_tabs())) == tabs and len(window.store.history) == history
    json.dumps(window.store.settings["moons"])
    if macos._cocoa():  # (rounded, and with you on every desktop)
        assert macos.window_rounding(match)[:2] == (12.0, True) and macos.collection_behavior(match) & 1
    if shots := os.environ.get("NATIVE_SHOTS"):
        pause(0.5)
        match.grab().save(f"{shots}/moon.png")


def test_its_live_and_follows_the_pieces_size(match):
    was = match.height()
    run_js(match.kind.view, "goal(); goal(); 1", 0)
    assert run_js(match.kind.view, "document.querySelector('.score').textContent") == "2"
    run_js(match.kind.view, "taller(); 1", 0)
    assert wait_until(lambda: match.height() > was + 90, 3) and match.width() == 340
    assert wait_until(lambda: match.moon["what"]["size"][1] == round(match.kind.rect[3]), 2)


def test_resized_it_zooms_and_moved_it_stays(window, match, moons):
    start, ratio = QRect(match.geometry()), match.height() / match.width()
    match.resize_from("r", start, QPoint(-140, 0))
    assert match.width() == 200 and abs(match.height() - 200 * ratio) <= 2
    assert abs(match.kind.view.zoomFactor() - 200 / 340) < 0.01
    match.resize_from("l", QRect(match.geometry()), QPoint(-50, 0))
    assert match.width() == 250
    match.move(-5000, 200)
    match.settle()  # (dragged off: back on the screen)
    assert match.screen().availableGeometry().contains(match.geometry())
    kept = window.store.settings["moons"][0]
    assert kept["width"] == 250 and kept["place"] == [match.x(), match.y()]
    # Eclipse opens again
    from browser.moons import Moons
    place = match.geometry()
    moons.close_all()
    again = Moons(window)
    try:
        again.show_all()
        back = again.windows[kept["id"]]
        assert back.pos() == place.topLeft() and back.width() == 250 and abs(back.height() - place.height()) <= 1
        assert wait_until(lambda: back.kind.rect is not None and back.note.isHidden(), 10)
    finally:
        again.close_all()


@pytest.mark.parametrize("edges, across", [("br", 6), ("bl", -6)])
def test_resized_a_step_at_a_time_it_never_jumps(window, match, edges, across):
    """Its picture stretches with it, and its page is zoomed once, at the end."""
    run_js(match.kind.view, """(() => { const s = document.createElement('style');  // (as tall as its page is zoomed)
      s.textContent = '@media (min-resolution: 1.2dppx) { .score { padding-bottom: 40px } }'; document.head.append(s); })(); 1""", 0)
    pause(0.6)
    grip = next(g for g in match.grips if g.edges == edges)
    match.move(500, 300)
    began, zoom = QRect(match.geometry()), match.kind.view.zoomFactor()
    assert QTest.mouseMove.__name__ == "_mouse_moved"  # (yours isn't moved: conftest.py)
    corner, sizes, zooms = grip.mapToGlobal(QPoint(5, 5)), [], set()
    QTest.mousePress(grip, Qt.MouseButton.LeftButton, pos=QPoint(5, 5))
    for step in range(1, 21):
        QTest.mouseMove(grip, grip.mapFromGlobal(corner + QPoint(across * step, 0)))
        for _ in range(3):  # (what's said late is heard between the steps)
            pause(0.02)
            sizes.append(QRect(match.geometry()))
            zooms.add(match.kind.view.zoomFactor())
    shape = began.height() / began.width()
    assert all(abs(at.height() - at.width() * shape) <= 1.5 for at in sizes), sizes
    assert [at.width() for at in sizes] == sorted(at.width() for at in sizes) and sizes[-1].width() == began.width() + 120
    assert {at.right() if edges == "bl" else at.x() for at in sizes} == {began.right() if edges == "bl" else began.x()}
    assert not match.kind.cover.isHidden() and zooms == {zoom}
    QTest.mouseRelease(grip, Qt.MouseButton.LeftButton, pos=QPoint(5, 5))
    assert wait_until(match.kind.cover.isHidden, 4) and match.kind.there()
    assert abs(match.kind.view.zoomFactor() - match.width() / match.kind.wide) < 0.01


def test_a_resize_nobody_ends_ends_itself(match):
    match.kind.hold()
    match.scale_by(1.2)
    assert match.kind._held is not None
    assert wait_until(lambda: match.kind._held is None and match.kind.cover.isHidden(), 4)
    assert abs(match.kind.view.zoomFactor() - match.width() / match.kind.wide) < 0.01


def test_dragged_by_its_edge_and_by_its_middle(window, match):
    grip = next(g for g in match.grips if g.edges == "br")
    where = lambda x, y: grip.mapFromGlobal(QPoint(x, y))  # (the grip moves along as it's dragged)
    match.move(300, 300)
    corner = grip.mapToGlobal(QPoint(5, 5))
    QTest.mousePress(grip, Qt.MouseButton.LeftButton, pos=QPoint(5, 5))
    QTest.mouseMove(grip, where(corner.x() - 100, corner.y()))
    QTest.mouseRelease(grip, Qt.MouseButton.LeftButton, pos=where(corner.x() - 100, corner.y()))
    assert match.width() == 240 and window.store.settings["moons"][0]["width"] == 240
    assert match.height() == round(match.kind.rect[3] * 240 / match.kind.rect[2])  # (its own shape, not a video's)
    at = match.pos()
    start = match.glass.mapToGlobal(QPoint(60, 50))
    QTest.mousePress(match.glass, Qt.MouseButton.LeftButton, pos=QPoint(60, 50))
    QTest.mouseMove(match.glass, match.glass.mapFromGlobal(start + QPoint(40, 30)))
    QTest.mouseRelease(match.glass, Qt.MouseButton.LeftButton, pos=match.glass.mapFromGlobal(start + QPoint(40, 30)))
    assert match.pos() == at + QPoint(40, 30) and window.store.settings["moons"][0]["place"] == [match.x(), match.y()]


def test_never_smaller_than_its_page_can_zoom(match):
    match.kind.rect, match.kind.wide = [0, 0, 800, 200], 800
    match.moon["width"] = 90
    match.fit()
    assert match.width() == 200


@pytest.mark.skipif(not macos._cocoa(), reason="macOS's window levels")
def test_it_stays_over_other_apps(window, match, moons):
    """(Asked of macOS: the tests keep every window behind yours, so it can't be seen there.)"""
    from browser.mini_player import MiniPlayerWindow
    from browser.moons import MoonWindow
    unseen = MoonWindow(moons, match.moon)  # (never shown)
    player = MiniPlayerWindow(window.mini_player)
    for floating in (unseen, player, match):
        assert not macos.hides_with_app(floating)
    assert macos.window_level(unseen) >= 3 and macos.window_level(player) >= 3
    unseen.deleteLater()
    player.deleteLater()


def test_its_zoom_doesnt_chase_its_width(match):
    """A piece whose width goes by the zoom: each zoom changed the width, and each width the zoom, without end."""
    zooms, view = [], match.kind.view
    match.kind.changed.connect(lambda: zooms.append(round(view.zoomFactor(), 3)))
    run_js(view, """const b = document.querySelector('.board');
        addEventListener('resize', () => { b.style.width = 300 + Math.random() * 5 + 'px'; }); 1""", 0)
    match.moon["width"] = 300
    match.fit()
    pause(1.5)
    assert len(set(zooms)) == 1 and len(zooms) < 6
    run_js(view, "document.querySelector('.board').style.width = '160px'; 1", 0)  # really another width: once
    assert wait_until(lambda: match.kind.wide == 200, 4)
    assert len(set(zooms)) == 2 and match.width() == 300


def test_one_that_isnt_changing_rests(window, match):
    """Its page is let go, its picture stays, and it's loaded again when it's due."""
    kind, view = match.kind, match.kind.view
    size, looked = match.size(), shown(match, (170, 8))
    QTimer.singleShot(0, kind.rest)  # (by its timer, as it is: what's deleted later is only gone from inside a loop)
    assert wait_until(lambda: kind.resting, 2) and kind.view is None
    assert wait_until(lambda: sip.isdeleted(view), 4)  # (a second or so on: letting_go.py)
    assert match.size() == size and shown(match, (170, 8)) == looked == "#ffffff"
    kind._maybe_reload()
    assert kind.resting  # (not due)
    kind._loaded -= 3600
    kind._maybe_reload()
    assert not kind.resting and not kind.cover.isHidden() and match.note.isHidden()
    assert wait_until(kind.cover.isHidden, 10) and shown(match, (170, 8)) == "#ffffff" and kind._rest.isActive()
    kind.rest()
    match.resize_from("r", QRect(match.geometry()), QPoint(-100, 0))
    assert kind.resting
    match.settle()  # (another size: drawn again, sharp)
    assert not kind.resting and wait_until(kind.cover.isHidden, 10)
    kind.rest()
    kind._set("live", True)
    assert not kind.resting and wait_until(kind.cover.isHidden, 10)
    kind.rest()
    assert not kind.resting  # (asked to be kept live)


def test_one_that_changes_by_itself_never_rests(match, monkeypatch):
    from browser import moon_kinds
    kind = match.kind
    assert not kind.lively
    monkeypatch.setattr(moon_kinds, "SETTLED_MS", 0)
    kind.reload()
    assert wait_until(kind.cover.isHidden, 10)
    pause(0.3)
    run_js(kind.view, "goal(); 1", 0)
    assert wait_until(lambda: kind.lively, 3)
    assert match.moon["what"]["moves"]  # (remembered: the next time Eclipse opens, too)
    kind.lively = False
    kind.rest()
    assert not kind.resting
    kind.what["moves"] = False
    kind.what["reload"] = 0  # (never loaded again: its picture would be all there ever was)
    kind.rest()
    assert not kind.resting


def test_frames_are_left_out_unless_its_in_them(window, site, match, moons):
    framed = "document.body.insertAdjacentHTML('beforeend', '<iframe src=\"frame.html\"></iframe>'); 1"
    inside = "(() => { try { return document.querySelector('iframe').contentDocument.body.children.length } " \
             "catch (e) { return -1 } })()"
    run_js(match.kind.view, framed, 0)
    pause(0.5)
    assert run_js(match.kind.view, inside) < 1 and match.kind.what["frames"] is False
    run_js(match.kind.view, framed.replace("document.body", "document.querySelector('.board')"), 0)
    run_js(match.kind.view, "1")
    match.kind._heard(match.kind._word + '{"needs": "frames"}')  # (the piece has one: loaded again with them)
    assert match.kind.what["frames"] is True and match.kind._lighter is None
    assert wait_until(match.kind.cover.isHidden, 10)
    run_js(match.kind.view, framed, 0)
    assert wait_until(lambda: run_js(match.kind.view, inside) >= 1, 5)


def test_video_only_if_the_piece_has_it(match):
    from PyQt6.QtWebEngineCore import QWebEngineUrlRequestInfo as Info
    kind, media = match.kind, Info.ResourceType.ResourceTypeMedia
    assert media in kind._lighter.heavy
    run_js(kind.view, "document.querySelector('.board').append(document.createElement('video')); 1", 0)
    assert wait_until(lambda: kind.what["media"], 4) and media not in kind._lighter.heavy
    kind.what["media"] = False
    kind._lighten()
    assert media in kind._lighter.heavy
    kind._set("sound", True)
    assert media not in kind._lighter.heavy


def test_a_wide_row_is_big_enough_to_read(window, moons, match):
    from browser.moons import first_width
    assert [first_width(n, 1500) for n in (60, 300, 400, 1000, 4000)] == [90, 300, 360, 700, 900]
    # A short one: its controls are at its end, not over all of it
    match.kind.wide, match.kind.rect = 1000, [0, 0, 1000, 40]
    match.moon["width"] = 700
    match.fit()
    assert match.height() == 40 and match.bar.width() < 140 and match.bar.x() + match.bar.width() <= 700 - 26
    assert match.title.isHidden() and match.rect().contains(match.bar.geometry())
    assert match.more_btn.iconSize().width() >= 18 and match.more_btn.width() >= 24


def test_resized_by_its_corner_and_its_menu(window, match):
    match.move(300, 300)
    size = next(a.menu() for a in match.fill_menu(QMenu(window)).actions() if a.text() == "Size")
    acts, width, middle = {a.text(): a for a in size.actions()}, match.width(), match.geometry().center()
    acts["Bigger"].trigger()
    assert match.width() == round(width * 1.25) and (match.geometry().center() - middle).manhattanLength() <= 2
    acts["Smaller"].trigger()
    assert abs(match.width() - width) <= 1 and match.moon["width"] == match.width()
    acts["Full Size"].trigger()
    assert match.width() == match.kind.size().width() and match.moon["place"] == [match.x(), match.y()]


def move_over(made, x, y):
    """The pointer over that point of it, as the system tells Qt (never the real one)."""
    from PyQt6.QtCore import QPointF
    from PyQt6.QtGui import QMouseEvent
    at = QPointF(x, y)
    QCoreApplication.sendEvent(made.windowHandle(), QMouseEvent(
        QEvent.Type.MouseMove, at, QPointF(made.pos()) + at, Qt.MouseButton.NoButton, Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier))


@pytest.fixture
def pointer(monkeypatch):
    """Where the pointer is, as far as Moons know."""
    from browser import moons
    at = [QPoint(-9999, -9999)]
    monkeypatch.setattr(moons, "QCursor", type("Cursor", (), {"pos": staticmethod(lambda: at[0])}))
    return at


def grip(made, edges):
    return next(g for g in made.grips if g.edges == edges)


def shot(made, name):
    if shots := os.environ.get("NATIVE_SHOTS"):
        pause(0.3)
        made.grab().save(f"{shots}/{name}.png")


def test_its_controls_come_wherever_you_point(match, pointer):
    match.move(300, 300)
    assert not match.over and match.bar.isHidden()
    for x, y in ((3, 60), (170, match.height() - 3), (337, 60), (170, 10), (170, 70)):  # (its edges, its top, its middle)
        move_over(match, x, y)
        assert match.over and not match.bar.isHidden(), (x, y)
        match._controls(False)
    move_over(match, 170, 70)
    shot(match, "moon_over")
    # Just past its edge, on the way to its corner, they stay; further off, they go
    pointer[0] = match.geometry().bottomRight() + QPoint(9, 9)
    match.leaveEvent(QEvent(QEvent.Type.Leave))
    pause(0.9)
    assert match.over
    pointer[0] = match.geometry().bottomRight() + QPoint(90, 90)
    assert wait_until(lambda: not match.over and match.bar.isHidden(), 3)


def test_what_you_resize_it_by_is_easy_to_get(match):
    width, height = match.width(), match.height()
    for x, y, edges in ((width - 28, height - 28, "br"), (28, height - 28, "bl"), (10, 60, "l"), (width - 10, 60, "r"),
                        (width // 2, height - 10, "b")):
        assert getattr(match.childAt(x, y), "edges", None) == edges
    assert all(match.childAt(x, 12) in (match.bar, match.glass) for x in (2, width // 2))  # (its top moves it)
    start = match.geometry()
    match.resize_from("b", start, QPoint(0, start.height() // 2))
    assert abs(match.width() - width * 1.5) <= 2


def test_a_strip_has_an_end_to_take_hold_of(match, pointer):
    match.kind.wide, match.kind.rect = 1000, [0, 0, 1000, 40]
    match.moon["width"] = 604
    match.fit()
    assert match.short and match.height() == 40
    for x, edges in ((0, "l"), (24, "l"), (580, "r"), (603, "r")):
        assert {getattr(match.childAt(x, y), "edges", None) for y in (0, 20, 39)} == {edges}
    # Its controls are at the end you're near, and come with you
    move_over(match, 100, 20)
    assert match.over and match.bar.x() < 40 and match.rect().contains(match.bar.geometry())
    shot(match, "moon_strip_left")
    move_over(match, 300, 20)
    assert match.bar.x() < 40
    move_over(match, 560, 20)
    assert match.bar.geometry().right() > 604 - 40
    shot(match, "moon_strip_right")
    # As small as it goes, every button can still be got at
    match.moon["width"] = 90
    match.fit()
    for button in (match.more_btn, match.close_btn):
        assert match.childAt(button.mapTo(match, button.rect().center())) is button


def test_what_it_stays_on_top_of(window, match, moons):
    from browser import moons as module
    key = match.moon["id"]

    def pins(made):
        sub = next(a.menu() for a in made.fill_menu(QMenu(window)).actions() if a.text() == "Keep on Top")
        return {a.text(): a for a in sub.actions() if a.text()}

    def commands():
        return [row[0] for row in window.feature("moons").commands()]

    def level(pin):  # (one that's never shown: the tests put those that are behind everything)
        unseen = module.MoonWindow(moons, {**match.moon, "pin": pin})
        found = macos.window_level(unseen), macos.hides_with_app(unseen)
        sip.delete(unseen)
        return found
    def changed(pin, to):  # (and one that's changed, by what Qt's told; never shown either)
        unseen = module.MoonWindow(moons, {**match.moon, "pin": pin})
        unseen.winId()
        unseen._be(to)
        found = macos.window_level(unseen)
        sip.delete(unseen)
        return found
    if macos._cocoa():  # (what Qt gives them, and gives them again as you switch apps)
        assert [changed(*p) for p in (("all", "app"), ("app", "off"), ("off", "all"), ("all", "off"))] == [3, 0, 8, 0]
        assert [level(pin) for pin in ("all", "app", "off")] == [(8, False), (3, True), (0, False)]
    assert match.moon["pin"] == "all" and pins(match)["Over Every App"].isChecked()
    at = match.geometry()
    pins(match)["Just in Eclipse"].trigger()
    assert match.moon["pin"] == "app" and pins(match)["Just in Eclipse"].isChecked() and match.geometry() == at
    if macos._cocoa():
        assert macos.hides_with_app(match) and macos.collection_behavior(match) & 1
        assert macos.window_rounding(match)[:2] == (12.0, True)
    assert "Bring Moons to the Front" not in commands()
    pins(match)["Not on Top"].trigger()
    assert "Bring Moons to the Front" in commands() and match.isVisible() and match.geometry() == at
    assert wait_until(lambda: shown(match, (170, 8)) == "#ffffff", 3)  # (its page is in it still)
    if macos._cocoa():
        assert not macos.hides_with_app(match) and not macos.collection_behavior(match) & 1
    # Kept: hidden and back, it's an ordinary window still
    moons.put_away(key)
    moons.show_one(key)
    made = moons.windows[key]
    assert made.windowType() == Qt.WindowType.Window and not made.windowFlags() & Qt.WindowType.WindowStaysOnTopHint
    # …and for every one, a new one too
    pins(made)["Do This for Every Moon"].trigger()
    window.feature("moons").make_eclipse()
    assert [m["pin"] for m in moons.kept] == ["off", "off"]
    moons.pin_all("all")
    assert [m["pin"] for m in moons.kept] == ["all", "all"] and not any(map(macos.hides_with_app, moons.windows.values()))
    window.store.settings.pop(module.PIN_SETTING)


def test_quitting_its_page_goes_at_once(window, match, moons):
    """(Before its profile does, or Qt can crash.)"""
    view, page = match.kind.view, match.kind.view.page()
    window.feature("moons").shutdown()
    assert sip.isdeleted(view) and sip.isdeleted(page) and sip.isdeleted(match) and not moons.windows
    assert len(moons.kept) == 1


def test_double_clicked_its_page_opens(window, site, match):
    page = window.current_tab
    other = open_page(window, f"{site}/index.html")
    QTest.mouseDClick(match.glass, Qt.MouseButton.LeftButton, pos=QPoint(50, 40))
    assert window.current_tab is page  # (the tab that's on it)
    window.close_tab(page)
    match.kind.open()
    assert window.current_tab is not page and window.current_tab.url == f"{site}/moon.html"
    window.close_tab(window.current_tab)
    window.close_tab(other)


def test_clicks_go_through_only_when_asked(window, site, match):
    menu = match.fill_menu(QMenu())
    names = [a.text() for a in menu.actions() if a.text()]
    assert names == ["Open Page", "Reload", "Pick It Again…", "Reload by Itself", "Always Keep It Live", "Let Me Click in It",
                     "Play Its Sound", "Tell Me When", "Remember Its Number…", "Size", "Keep on Top",
                     "See-Through Until You Point at It", "Show In", "Rename…", "Hide This Moon", "Remove This Moon"]
    assert not match.glass.isHidden() and match.kind.view.page().isAudioMuted()
    next(a for a in menu.actions() if a.text() == "Let Me Click in It").trigger()
    assert next(g for g in match.grips if g.edges == "br").width() == 20  # (less in the way of what's there to click)
    assert match.glass.isHidden() and match.moon["what"]["clicks"] and match.moon["what"]["reload"] == 0
    next(a for a in menu.actions() if a.text() == "Play Its Sound").trigger()
    assert not match.kind.view.page().isAudioMuted()
    # A link in it opens in the browser, the Moon staying where it is
    run_js(match.kind.view, "document.querySelector('.board a').click(); 1", 0)
    assert wait_until(lambda: window.current_tab.url == f"{site}/article.html", 5)
    assert match.kind.view.url().path() == "/moon.html"
    window.close_tab(window.current_tab)


def test_loaded_again_it_keeps_its_picture_meanwhile(match):
    run_js(match.kind.view, "goal(); 1", 0)
    match.kind.what["reload"] = 1
    match.kind._maybe_reload()
    assert match.kind.cover.isHidden()  # (not yet)
    match.kind._loaded -= 100
    match.kind._maybe_reload()
    assert not match.kind.cover.isHidden() and not match.kind.cover.pixmap().isNull()
    assert wait_until(match.kind.cover.isHidden, 10)
    assert run_js(match.kind.view, "document.querySelector('.score').textContent") == "0"  # (it did load again)


def test_a_piece_thats_gone_says_so(window, site, moons, match):
    what = {**match.kind.what, "url": f"{site}/moon.html#gone"}
    made = moons.add("page", "Gone", what)
    assert wait_until(lambda: made.kind._word and not made.kind.view.page().isLoading(), 5)
    pause(0.3)
    assert made.kind.rect is None and made.note.text() == "Loading…"
    made.kind._not_there()  # (tried again with the page's frames, first: it could be waiting for one)
    assert made.kind.what["frames"] and "isn't on the page" not in made.note.text()
    made.kind._not_there()
    assert "isn't on the page now" in made.note.text() and not made.note.isHidden()


def test_found_again_after_the_page_moves_things_about(window, site, moons, match):
    what = {**match.kind.what, "selector": "main > div:nth-of-type(7)", "classes": "#nothing"}
    made = moons.add("page", "Moved", what)  # (by its first words)
    assert wait_until(lambda: made.kind.rect is not None, 10)
    assert run_js(made.kind.view, "document.querySelector('[data-eclipse-piece]').className") == "board"


def test_hidden_they_let_their_pages_go_and_come_back(window, match, moons):
    feature = window.feature("moons")
    titles = lambda: [row[0] for row in feature.commands()]
    assert "Hide Moons" in titles()
    feature.toggle_hidden()
    assert not moons.windows and match.kind.view is None and len(moons.kept) == 1 and "Show Moons" in titles()
    moons.show_all()
    assert not moons.windows  # (Eclipse opened again: still hidden)
    feature.toggle_hidden()
    assert wait_until(lambda: moons.windows and next(iter(moons.windows.values())).kind.rect is not None, 10)
    moons.remove(moons.kept[0]["id"])
    assert not moons.windows and "moons" not in window.store.settings


def test_picking_bigger_stopping_and_where_it_cant(window, site, moons, monkeypatch):
    feature = window.feature("moons")
    tab = open_page(window, f"{site}/moon.html")
    pick(window, tab.view, ".score", key="ArrowUp")  # (the score, then what it's in)
    assert wait_until(lambda: moons.kept, 5) and moons.kept[0]["what"]["classes"] == "div.board"
    feature.pick()
    assert wait_until(lambda: run_js(tab.view, "!!window.__eclipseMoon"), 5)
    run_js(tab.view, "dispatchEvent(new KeyboardEvent('keydown', {key: 'Escape'})); 1")
    assert wait_until(lambda: feature._picking is None, 3) and len(moons.kept) == 1
    # The page can't make one itself
    feature._picking = (tab, "a-word-it-never-hears")
    tab.view.page().runJavaScript("console.log('ECLIPSE_MOON:{\"selector\":\"body\"}')")
    pause(0.3)
    assert len(moons.kept) == 1
    feature._picking = None
    from browser import moons as module
    monkeypatch.setattr(module, "MOST", 1)
    feature.pick()
    assert feature._picking is None and window.toasts
    window.close_tab(tab)


def cards(window):
    from browser.moon_cards import HiddenMoons
    pause(0.05)  # (what's put on the page is shown a moment later)
    parts = [p for p in window.content.empty.findChildren(HiddenMoons) if not p.isHidden()]
    return parts[0].cards if parts else []


def test_hidden_ones_are_on_the_start_page(window, site, match, moons, monkeypatch):
    toasts = []
    monkeypatch.setattr(window, "toast", lambda text, action=None, label="Undo": toasts.append((text, action, label)))
    moons.make_native("clock", {"zone": "Asia/Tokyo"})
    clock = next(m for m in moons.kept if m["kind"] == "clock")
    page = match.moon
    window.show_start_page()
    assert wait_until(lambda: window.content.blank, 3) and not cards(window)
    match.hide_btn.click()  # (only this one)
    assert page["away"] and list(moons.windows) == [clock["id"]] and toasts[-1][2] == "Show"
    assert [c.moon for c in cards(window)] == [page] and cards(window)[0].picture() is moons.looks.held[page["id"]]
    moons.set_hidden(True)
    assert [c.moon for c in cards(window)] == [page, clock] and moons.hidden
    assert wait_until(lambda: moons._live[clock["id"]].going and moons._live[clock["id"]]._timer.isActive(), 3)
    if shots := os.environ.get("NATIVE_SHOTS"):
        pause(0.3)
        window.centralWidget().grab().save(f"{shots}/moon_cards.png")
    live = moons._live[clock["id"]]
    window.content.empty.refresh()
    pause(1.0)
    assert moons._live[clock["id"]] is live and live.going  # (the page made again: it goes on)
    # Clicked, just that one's back, where it was
    place = list(clock["place"])
    QTest.mouseClick(cards(window)[1], Qt.MouseButton.LeftButton, pos=QPoint(30, 30))
    assert list(moons.windows) == [clock["id"]] and [c.moon for c in cards(window)] == [page]
    assert [moons.windows[clock["id"]].x(), moons.windows[clock["id"]].y()] == place
    assert wait_until(lambda: not moons._live, 3)  # (and what drew its card is gone)
    # Turned off among the start page's parts, they aren't there
    window.content.empty.set_part("moons", False)
    assert not cards(window)
    window.content.empty.set_part("moons", True)
    moons.set_hidden(False)
    assert not cards(window) and page["id"] in moons.windows


def test_a_card_shown_again_goes_on(window, moons):
    moons.make_native("clock", {"zone": "Asia/Tokyo"})
    window.show_start_page()
    moons.set_hidden(True)
    card, empty = cards(window)[0], window.content.empty
    assert wait_until(lambda: card.live.going, 2)
    empty.hide()  # (the window closed, say, and nothing made again when it's back)
    assert wait_until(lambda: not card.live.going, 3) and not card.live._timer.isActive()
    empty.show()
    assert wait_until(lambda: card.live.going, 2) and card.live._timer.isActive()
    assert not card.grab().isNull() and moons._live[card.moon["id"]] is card.live
    moons.set_hidden(False)
    assert wait_until(lambda: not moons._live, 3)


def test_pinched(window, match):
    from PyQt6.QtCore import QPointF
    from PyQt6.QtGui import QNativeGestureEvent, QPointingDevice
    width, at, kinds = match.width(), QPointF(20, 20), Qt.NativeGestureType
    for kind, value in ((kinds.ZoomNativeGesture, 0.1), (kinds.ZoomNativeGesture, 0.1), (kinds.EndNativeGesture, 0.0)):
        QCoreApplication.sendEvent(match.glass, QNativeGestureEvent(
            kind, QPointingDevice.primaryPointingDevice(), 2, at, at, at, value, QPointF()))
    assert abs(match.width() - width * 1.21) <= 2 and match.moon["place"] == [match.x(), match.y()]


def test_more_than_fit_are_in_a_menu(window, moons):
    for zone in ("Asia/Tokyo", "Europe/Paris", "Asia/Tokyo", "Europe/Paris", "Asia/Tokyo"):
        moons.make_native("clock", {"zone": zone})
    window.show_start_page()
    moons.set_hidden(True)
    assert len(cards(window)) == 3 and cards(window)[0].parentWidget().rest.text() == "2 More"
    assert window.content.empty.column.width() >= 3 * 178 + 24


def test_removed_by_mistake_it_can_come_back(window, match, moons, monkeypatch):
    toasts = []
    monkeypatch.setattr(window, "toast", lambda text, action=None, label="Undo": toasts.append((text, action, label)))
    moon, place, feature = match.moon, match.pos(), window.feature("moons")
    match.settle()
    place = match.pos()
    match.close_btn.click()
    assert not moons.kept and not moons.windows and toasts[-1][0] == f"{moon['given']} is removed"
    assert "Bring Back the Last Moon You Removed" in [row[0] for row in feature.commands()]
    toasts[-1][1]()
    assert moons.kept == [moon] and moons.windows[moon["id"]].pos() == place and not moons.removed
    toasts[-1][1]()  # (clicked again: only once)
    assert moons.kept == [moon]


def test_dragged_near_a_line_its_on_it(window, match, moons):
    from browser import screens
    area = screens.area_at(match.geometry().center(), match)
    wide, tall = match.width(), match.height()
    assert moons.lined_up(match, QPoint(area.left() + 25, area.top() + 14)) == QPoint(area.left() + 20, area.top() + 20)
    middle = QPoint(area.center().x() - 40, area.center().y() - 40)
    assert moons.lined_up(match, middle) == middle
    moons.make_native("clock", {"zone": "Asia/Tokyo"})
    clock = next(w for w in moons.windows.values() if w is not match)
    clock.move(middle)
    under = QPoint(middle.x() + 5, clock.geometry().bottom() + 1 + 14)
    assert moons.lined_up(match, under) == QPoint(middle.x(), clock.geometry().bottom() + 1 + 10)
    beside = QPoint(middle.x() - wide - 6, middle.y() - 7)
    assert moons.lined_up(match, beside) == QPoint(middle.x() - wide - 10, middle.y())


def test_renamed(window, match, moons, monkeypatch):
    from browser import moons as module
    said, toasts = ["  Our   game "], []
    monkeypatch.setattr(module.prompts, "ask_text", lambda parent, title, label, on_done, **more: on_done(said[0]))
    moons.rename(match.moon)
    assert match.moon["name"] == "Our game" == match.windowTitle() and match.moon["title"] == "The Match"
    assert match.moon["given"] in module.moon_names.NAMES
    assert module.clean_moon(match.moon)["name"] == "Our game"  # (kept)
    said[0] = " "  # (nothing: its own name again)
    moons.rename(match.moon)
    assert match.windowTitle() == match.moon["given"]
    # One with no page says it itself, hidden and as it rings too
    moons.make_native("timer", {"seconds": 1, "until": None, "left": 1})
    timer = next(m for m in moons.kept if m["kind"] == "timer")
    said[0] = "Pasta"
    moons.rename(timer)
    made = moons.windows[timer["id"]]
    assert made.body.face["title"] == "Pasta" and "Rename…" in [a.text() for a in made.fill_menu(QMenu(window)).actions()]
    monkeypatch.setattr(window, "toast", lambda text, action=None, label="Undo": (toasts.append(text), again.append(action)))
    again = []
    made.kind.open()
    moons.set_hidden(True)
    assert wait_until(lambda: "Pasta: time's up" in toasts, 4) and toasts.count("Pasta: time's up") == 1
    assert moons.live_one(timer).widget.face["title"] == "Pasta"
    again[-1]()  # (5 More Minutes, on what it said)
    assert 295 < timer["what"]["until"] - time.time() <= 300


def test_each_has_a_moons_name_of_its_own(window, moons):
    from browser.moon_cards import called
    settings = window.store.settings
    for _ in range(4):
        moons.make_native("clock", {"zone": "Asia/Tokyo"})
    names = [called(m) for m in moons.kept]
    assert len(set(names)) == 4 and set(names) <= set(settings["moon_names_given"])
    clock = next(iter(moons.windows.values()))
    assert clock.windowTitle() == names[0] and clock.body.face["title"] != names[0]  # (it still says where it is)
    gone = moons.kept[0]["given"]
    moons.remove(moons.kept[0]["id"])
    assert gone in settings["moon_names_given"]  # (not given out again yet)


def point(view, selector, kinds=("mousemove", "click")):
    run_js(view, f"""(() => {{ const el = document.querySelector({json.dumps(selector)}), r = el.getBoundingClientRect();
      for (const kind of {json.dumps(list(kinds))}) el.dispatchEvent(new MouseEvent(kind, {{bubbles: true, cancelable: true,
        clientX: r.left + 5, clientY: r.top + 5}})); return 1; }})()""")


def test_a_piece_is_shown_as_a_moon_before_its_made(window, site, moons):
    feature = window.feature("moons")
    tab = open_page(window, f"{site}/moon.html")
    run_js(tab.view, "scrollTo(0, 700); 1")
    feature.pick()
    assert wait_until(lambda: run_js(tab.view, "!!window.__eclipseMoon"), 5) and feature.card is None
    point(tab.view, ".score", ["mousemove"])
    pause(0.2)
    assert feature.card is None  # (only pointed at)
    point(tab.view, ".score")
    assert wait_until(lambda: feature.card is not None and feature.card.isVisible(), 3) and not moons.kept
    card = feature.card
    assert card.words.text() == "As a Moon: 300 × 45" or card.words.text().startswith("As a Moon: 300 ×")
    assert card.bigger.isEnabled() and not card.piece.intersects(card.geometry())
    small = QRect(card.piece)
    card.bigger.click()
    assert wait_until(lambda: card.piece.width() == 340 and card.smaller.isEnabled(), 3)
    assert wait_until(lambda: not card.picture.pixmap().isNull(), 3)
    face = card.picture.pixmap().toImage()
    assert face.pixelColor(face.width() // 2, face.height() - 20).name() == "#ffffff"  # (the board, not dimmed)
    if shots := os.environ.get("NATIVE_SHOTS"):
        window.centralWidget().grab().save(f"{shots}/moon_pick.png")
    card.smaller.click()
    assert wait_until(lambda: card.piece == small, 3)
    # Partly out of sight, it's brought in, to be seen whole
    escape = "dispatchEvent(new KeyboardEvent('keydown', {key: 'Escape'})); 1"
    run_js(tab.view, escape)
    assert wait_until(lambda: card.isHidden(), 3)
    run_js(tab.view, "scrollTo(0, document.querySelector('.board').offsetTop + 60); 1")
    point(tab.view, ".score")
    assert wait_until(lambda: card.piece.top() > 60 and card.piece.height() == small.height(), 3) and not moons.kept
    # Somewhere else instead; then Esc lets go of it, and again stops
    point(tab.view, "main p")
    assert wait_until(lambda: card.piece.size() != small.size(), 3) and not moons.kept
    run_js(tab.view, escape)
    assert wait_until(lambda: card.isHidden(), 3) and feature._picking is not None
    run_js(tab.view, escape)
    assert wait_until(lambda: feature._picking is None and feature.card is None, 3)
    # Made from the card
    feature.pick()
    assert wait_until(lambda: run_js(tab.view, "!!window.__eclipseMoon"), 5)
    point(tab.view, ".board")
    assert wait_until(lambda: feature.card is not None and feature.card.isVisible(), 3)
    size = feature.card.size_of(feature.card.piece.size())
    feature.card.make.click()
    assert wait_until(lambda: moons.kept, 3) and feature.card is None and run_js(tab.view, "!window.__eclipseMoon")
    assert next(iter(moons.windows.values())).size() == size  # (as it said)
    assert run_js(tab.view, "document.querySelectorAll('html > div, html > style').length") == 0
    # Cancel, and going to another page, put it all away
    feature.pick()
    assert wait_until(lambda: run_js(tab.view, "!!window.__eclipseMoon"), 5)
    point(tab.view, ".board")
    assert wait_until(lambda: feature.card is not None, 3)
    feature.card.cancel.click()
    assert wait_until(lambda: feature._picking is None and feature.card is None, 3)
    window.close_tab(tab)


def test_the_page_changing_under_a_held_piece(window, site, moons):
    feature = window.feature("moons")
    tab = open_page(window, f"{site}/moon.html")
    run_js(tab.view, "scrollTo(0, 700); 1")
    feature.pick()
    assert wait_until(lambda: run_js(tab.view, "!!window.__eclipseMoon"), 5)
    point(tab.view, ".board")
    assert wait_until(lambda: feature.card is not None and feature.card.isVisible(), 3)
    run_js(tab.view, "(() => { const b = document.querySelector('.board'); b.outerHTML = b.outerHTML; return 1; })()")
    pause(0.6)
    assert feature.card.isVisible()  # (drawn again: the new one, in its place)
    feature.card.bigger.click()
    feature.card.smaller.click()
    pause(0.3)
    run_js(tab.view, "document.querySelector('main').remove(); 1")
    assert wait_until(lambda: feature.card.isHidden(), 3) and feature._picking is not None  # (nothing there: let go of)
    # Picking on another tab stops it on this one
    other = open_page(window, f"{site}/moon.html")
    feature.pick()
    assert wait_until(lambda: run_js(tab.view, "!window.__eclipseMoon") and run_js(other.view, "!!window.__eclipseMoon"), 3)
    for each in (tab, other):
        window.close_tab(each)
    assert feature._picking is None


def test_picked_with_the_mouse_and_keys(window, site, moons):
    feature = window.feature("moons")
    tab = open_page(window, f"{site}/moon.html")
    run_js(tab.view, "scrollTo(0, 700); 1")
    feature.pick()
    assert wait_until(lambda: run_js(tab.view, "!!window.__eclipseMoon"), 5)
    spot = QPoint(*run_js(tab.view, "(() => { const r = document.querySelector('.score').getBoundingClientRect(); "
                                    "return [Math.round(r.left + 9), Math.round(r.top + 9)]; })()"))
    press = lambda: QTest.mouseClick(tab.view.focusProxy(), Qt.MouseButton.LeftButton, pos=spot)
    pause(0.3)
    press()
    assert wait_until(lambda: feature.card is not None and feature.card.isVisible(), 3)
    width = feature.card.piece.width()
    QTest.keyClick(tab.view.focusProxy(), Qt.Key.Key_Up)
    assert wait_until(lambda: feature.card.piece.width() > width, 3)
    QTest.keyClick(tab.view.focusProxy(), Qt.Key.Key_Escape)
    assert wait_until(lambda: feature.card.isHidden(), 3)
    pause(0.6)
    press()
    assert wait_until(lambda: feature.card.isVisible(), 3) and not moons.kept
    pause(0.6)
    press()
    assert wait_until(lambda: moons.kept, 3)
    window.close_tab(tab)


def test_a_frame_can_be_picked(window, site, moons):
    feature = window.feature("moons")
    tab = open_page(window, f"{site}/moon.html")
    run_js(tab.view, f"""document.querySelector('.board').insertAdjacentHTML('afterend',
      '<section style="width:500px;padding:30px"><iframe src="{site}/index.html" width="300" height="120"></iframe></section>');
      document.querySelector('iframe').scrollIntoView({{block: 'center', behavior: 'instant'}}); 1""")
    pause(0.2)
    feature.pick()
    assert wait_until(lambda: run_js(tab.view, "!!window.__eclipseMoon"), 5)
    run_js(tab.view, """(() => { const r = document.querySelector('iframe').getBoundingClientRect(), send = (kind) =>
      document.elementFromPoint(r.left + 50, r.top + 50).dispatchEvent(new MouseEvent(kind, {bubbles: true, cancelable: true,
        clientX: r.left + 50, clientY: r.top + 50})); send('mousemove'); send('click'); send('click'); return 1; })()""")
    assert wait_until(lambda: moons.kept, 3)
    made = moons.kept[0]["what"]
    assert made["tag"] == "IFRAME" and made["frames"]
    window.close_tab(tab)


def test_all_hidden_before_each_could_be(window, moons, monkeypatch):
    from browser.moons import Moons
    settings = window.store.settings
    settings["moons"], settings["moons_hidden"] = [{"kind": "clock", "what": {"zone": "Asia/Tokyo"}}], True
    other = Moons(window)
    assert other.hidden and other.kept[0]["away"] and "moons_hidden" not in settings
    assert settings["moons"][0]["away"]  # (written so, whatever's saved next)
    settings.pop("moons")
    other.deleteLater()
