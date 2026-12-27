"""Pick It Again: a Moon whose site was made over is shown where its piece is now, and is the same Moon after."""
import json
import pytest
from PyQt6.QtCore import Qt
from PyQt6.QtTest import QTest

from browser import moon_kinds, moon_rules
from live_helpers import open_page, pause, run_js, wait_until
from test_moons import match, moons, pick  # noqa: F401  (match and moons are fixtures)


def point(window, view, selector):
    """The picker being up: `selector` clicked, and clicked again."""
    assert wait_until(lambda: run_js(view, "!!window.__eclipseMoon"), 8)
    run_js(view, f"""(() => {{ const el = document.querySelector('{selector}');
      const send = (kind) => el.dispatchEvent(new MouseEvent(kind, {{bubbles: true, cancelable: true}}));
      send('mousemove'); send('click'); window.__eclipseMoon && send('click'); return 1; }})()""")


def test_a_lost_piece_is_picked_again(window, site, moons, match, monkeypatch):  # noqa: F811
    monkeypatch.setattr(moon_kinds, "GIVE_UP_MS", 600)
    what = {**match.kind.what, "url": f"{site}/moon.html#gone", "frames": True}
    made = moons.add("page", "The Match", what, 300)
    made.kind._lost.setInterval(600)
    moon = made.moon
    moon.update(name="Reds", rule=None, clear=False)
    moons.put_together(match.moon, moon)
    place, given, group = list(moon["place"]), moon["given"], moon["group"]
    assert wait_until(lambda: made.kind.missing and "isn't on the page" in made.note.text(), 10)
    assert not made.again.isHidden() and made.note.geometry().bottom() < made.again.y()
    # Its button opens its page, and asks where it is now
    QTest.mouseClick(made.again, Qt.MouseButton.LeftButton)
    tab = window.current_tab
    assert tab.url.endswith("moon.html#gone")
    assert wait_until(lambda: window.feature("moons")._picking is not None, 8)
    point(window, tab.view, "main p")
    assert wait_until(lambda: made.kind.rect is not None and made.note.isHidden(), 10)
    assert len(moons.kept) == 2 and moons.windows[moon["id"]] is made and made.again.isHidden()
    assert (moon["name"], moon["given"], moon["group"], moon["place"], moon["width"]) == ("Reds", given, group, place, 300)
    assert moon["what"]["tag"] == "P" and moon["what"]["text"] == "Before it" and made.kind.what is moon["what"]
    assert wait_until(lambda: run_js(made.kind.view, "getComputedStyle(document.querySelector('main p')).visibility") == "visible", 5)
    window.close_tab(tab)


def test_the_twelfth_moon_can_be_picked_again_and_esc_leaves_it(window, site, moons, match, monkeypatch):  # noqa: F811
    from browser import moons as module
    monkeypatch.setattr(module, "MOST", 1)
    before = dict(match.kind.what)
    window.feature("moons").pick_again(match.kind.what)
    view = window.current_tab.view
    assert wait_until(lambda: run_js(view, "!!window.__eclipseMoon"), 8)
    run_js(view, "dispatchEvent(new KeyboardEvent('keydown', {key: 'Escape'})); 1")
    assert wait_until(lambda: window.feature("moons")._picking is None, 3)
    assert match.kind.what == before and window.feature("moons")._again is None
    window.feature("moons").pick_again(match.kind.what)
    point(window, window.current_tab.view, ".score")
    assert wait_until(lambda: match.kind.what["text"] == "0" and match.kind.rect is not None, 10) and len(moons.kept) == 1


def test_what_its_new_piece_says_isnt_a_change(window, site, moons, match, monkeypatch):  # noqa: F811
    """…and a rule that can't be told by it is said so, not left to never go off."""
    told, said = [], []
    monkeypatch.setattr(window.notifications, "present", lambda *a: told.append(a))
    monkeypatch.setattr(window, "toast", lambda text, *a: said.append(text))
    monkeypatch.setattr(moon_kinds, "SETTLED_MS", 300)
    monkeypatch.setattr(moon_kinds, "SAID_MS", 200)
    rule = moon_rules.clean({"when": "above", "than": 5, "unit": "$", "near": ["", ""], "met": False})
    moons.alerts.turn(match.moon, True, rule)
    window.feature("moons").pick_again(match.kind.what)
    point(window, window.current_tab.view, "main p")
    assert wait_until(lambda: any("can’t find the number" in line for line in said), 12)
    assert not told and match.moon["id"] not in moons.alerts.news and match.moon["alert"]
    # Any change: started over too
    moons.alerts.turn(match.moon, True)
    window.feature("moons").pick_again(match.kind.what)
    point(window, window.current_tab.view, ".board")
    assert wait_until(lambda: "Reds" in moons.alerts.said.get(match.moon["id"], ""), 12)
    assert not told and match.moon["id"] not in moons.alerts.news


def test_the_old_pages_last_words_arent_the_new_pieces(match, moons):  # noqa: F811
    """A slow page: the one that's going says something after another piece is picked."""
    kind = match.kind
    assert wait_until(lambda: kind._word, 5)
    was = kind._word
    moons.alerts.turn(match.moon, True)
    kind.move_to(dict(kind.what))
    kind._heard(was + json.dumps({"words": "The old piece"}))
    assert not kind._said.isActive() and kind.words == ""
    assert wait_until(lambda: kind._word and kind._word != was and "Reds" in kind.words, 12)  # (the new one's heard)


def test_a_hidden_one_comes_out_to_be_picked_again(window, site, moons, match):  # noqa: F811
    from browser.moon_cards import MoonCard
    moon = match.moon
    moons.put_away(moon["id"])
    card = MoonCard(moons, moon, None)
    menu = window._menu(window)
    card.fill_menu(menu)
    next(a for a in menu.actions() if a.text() == "Pick It Again…").trigger()
    assert not moon["away"] and moons.windows[moon["id"]]
    point(window, window.current_tab.view, ".score")
    assert wait_until(lambda: moon["what"]["text"] == "0", 8)
    card.deleteLater()
    menu.deleteLater()


def test_one_whose_address_has_a_part_reloads(window, site, moons, match):  # noqa: F811
    """(An address with a # in it, loaded again, only went to that part of the page it was on.)"""
    made = moons.add("page", "Part", {**match.kind.what, "url": f"{site}/moon.html#second"})
    assert wait_until(lambda: made.kind.rect is not None and made.kind.there(), 10)
    for gone_to in ("", "location.hash = '#third';"):
        run_js(made.kind.view, f"window.goal(); window.goal(); {gone_to} 1", 0)
        assert run_js(made.kind.view, "document.querySelector('.score').textContent", 0) == "2"
        made.kind.reload()
        assert wait_until(lambda: run_js(made.kind.view, "document.querySelector('.score')?.textContent", 0) == "0", 5)
        assert wait_until(made.kind.there, 8) and made.kind.view.url().fragment() == "second"
