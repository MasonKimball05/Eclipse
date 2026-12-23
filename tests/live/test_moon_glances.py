"""Hidden Moons of a page still tell you: its page is loaded for a moment, out of sight, when it's due. And rules of yours."""
import os

import pytest
from PyQt6 import sip
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QApplication, QMenu

from browser import prompts
from browser.moon_cards import MoonCard
from live_helpers import open_page, pause, run_js, wait_until
from test_moon_alerts import told  # noqa: F401 (a fixture)
from test_moons import moons, pick  # noqa: F401 (moons: a fixture)


@pytest.fixture
def lamp(window, site, moons, told):  # noqa: F811
    """(its Moon's window, set(price="$199"): what the shop says from now on)"""
    tab = open_page(window, f"{site}/price.html")
    view = tab.view
    put = lambda **what: run_js(view, "".join(f"localStorage.{k} = {v!r};" for k, v in what.items()) + "1")
    pick(window, view, "#buy")
    assert wait_until(lambda: moons.windows, 5)
    made = next(iter(moons.windows.values()))
    assert wait_until(lambda: made.kind.rect is not None and "$250" in made.kind.words, 10)
    yield made, put
    run_js(view, "localStorage.clear(); 1")
    window.close_tab(tab)


def look(moons, moon):
    """The next look at a hidden one, and what came of it."""
    glances = moons.glances
    glances.at.pop(moon["id"], None)
    glances.tick()
    assert glances.moon is moon
    assert wait_until(lambda: glances.moon is None, 12)


def items(menu):
    sub = next(a for a in menu.actions() if a.text() == "Tell Me When").menu()
    return {a.text(): a for a in sub.actions() if a.text()}


def ticked(menu):
    return [name for name, act in items(menu).items() if act.isChecked()]


def test_hidden_it_looks_now_and_then(window, moons, lamp, told, monkeypatch):  # noqa: F811
    made, put = lamp
    moon, glances = made.moon, moons.glances
    toasts = []
    monkeypatch.setattr(window, "toast", lambda text, *rest: toasts.append(text))
    items(made.fill_menu(QMenu(window)))["It Changes"].trigger()
    assert toasts[-1].endswith("changes · it looks every 5 minutes")
    assert wait_until(lambda: moon["id"] in moons.alerts.said, 6)
    moons.put_away(moon["id"])
    assert "won’t" not in toasts[-1] and glances._timer.isActive()
    glances.tick()
    assert glances.moon is None  # (just seen: not due)
    before, focus = moons.looks.held[moon["id"]], (QApplication.activeWindow(), QApplication.focusWidget())
    put(price="$199")
    glances.at[moon["id"]] -= 5 * 60
    glances.tick()
    holder = glances.holder
    assert glances.moon is moon and holder.testAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    assert not (holder.windowHandle() and holder.windowHandle().isVisible()) and (QApplication.activeWindow(), QApplication.focusWidget()) == focus  # (none, in tests)
    assert glances.kind.view.page().isAudioMuted()
    glances.tick()
    assert glances.holder is holder  # (one at a time)
    assert wait_until(lambda: told, 12) and told == [(f"{moon['given']} changed", "“$250” → “$199”")]
    assert wait_until(lambda: glances.moon is None and sip.isdeleted(holder), 3)
    look_ = moons.looks.held[moon["id"]]
    assert look_ is not before and look_.size() == before.size() and look_.toImage() != before.toImage()
    card = MoonCard(moons, moon, None)
    if shots := os.environ.get("NATIVE_SHOTS"):
        card.grab().save(f"{shots}/card_glance.png")
    assert "$199" in card.toolTip() and ticked(card.fill_menu(QMenu(window))) == ["It Changes"]
    card.deleteLater()
    look(moons, moon)
    assert len(told) == 1  # (the same)
    # Brought out while it's being looked at: one page of it, not two
    glances.at.clear()
    glances.tick()
    moons.show_one(moon["id"])
    assert glances.moon is None and not glances._timer.isActive() and moon["id"] in moons.windows
    # Never reloaded, it isn't: it says so
    moon["what"]["reload"] = 0
    moons.put_away(moon["id"])
    assert "won’t tell you" in toasts[-1] and not glances.wanted(moon) and not glances._timer.isActive()


def test_a_look_that_finds_nothing_ends(window, moons, lamp, told, monkeypatch):  # noqa: F811
    made, put = lamp
    moon, glances = made.moon, moons.glances
    moons.alerts.turn(moon, True)
    assert wait_until(lambda: moon["id"] in moons.alerts.said, 6)
    moons.put_away(moon["id"])
    put(gone="1")
    glances._late.setInterval(2500)
    look(moons, moon)
    assert not told and moon["id"] in glances.at  # (and it's tried again when it's next due)
    glances.at.clear()
    glances.tick()
    moons.alerts.turn(moon, False)
    assert glances.moon is None and not glances._timer.isActive()
    moons.alerts.turn(moon, True)
    glances.tick()
    holder = glances.holder
    moons.close_all(now=True)  # (Eclipse quits)
    assert sip.isdeleted(holder) and not glances._soon.isActive() and not glances._timer.isActive()


def test_a_price_below(window, moons, lamp, told, monkeypatch):  # noqa: F811
    made, put = lamp
    moon, toasts, asked = made.moon, [], []
    monkeypatch.setattr(window, "toast", lambda text, *rest: toasts.append(text))
    monkeypatch.setattr(prompts, "ask_text", lambda _w, title, label, done, **k: (asked.append((title, label, k["text"])), done("200")))
    monkeypatch.setattr(prompts, "choose", lambda _w, _t, text, buttons, done, **_k: (asked.append((text, buttons)), done(0)))
    items(made.fill_menu(QMenu(window)))["A Number Goes Below…"].trigger()
    assert asked == [("Below what?", "Its numbers now: $250, 4.5, 5, 1,234, $5", ""),
                     ("Which number should go below 200?", ["$250", "1,234 ratings", "of 5", "4.5 out"])]
    assert toasts[-1] == f"You'll be told when {moon['given']} goes below $200 · it looks every 5 minutes"
    assert ticked(made.fill_menu(QMenu(window))) == ["A Number Goes Below $200…"]
    assert wait_until(lambda: moon["id"] in moons.alerts.said, 6)
    moons.put_away(moon["id"])
    put(price="$240")
    look(moons, moon)
    assert not told  # (a change, and not the one)
    put(price="Was $250 Now $189 Save $61")
    # Eclipse was closed meanwhile, and what it said is forgotten; the rule isn't
    moons.alerts.said.clear()
    look(moons, moon)
    assert [line for _t, line in told] == ["Now $189, below $200"] and moon["rule"]["met"]
    moons.alerts.looked(moon)
    look(moons, moon)
    assert len(told) == 1  # (told once)
    put(price="$250")
    look(moons, moon)
    put(price="$150")
    look(moons, moon)
    assert len(told) == 2


def test_words_it_stops_saying(window, moons, lamp, told, monkeypatch):  # noqa: F811
    made, put = lamp
    moon = made.moon
    monkeypatch.setattr(prompts, "ask_text", lambda _w, _t, _l, done, **k: done("sold out"))
    items(made.fill_menu(QMenu(window)))["It Stops Saying…"].trigger()
    assert moon["rule"] == {"when": "stops", "words": "sold out", "met": False}
    again = moons.add("page", "Lamp", dict(moon["what"]), named=moon)
    assert again.moon["rule"] == moon["rule"]
    moons.remove(again.moon["id"])
    pause(0.3)
    put(stock="In Stock")
    made.kind.reload()
    assert wait_until(lambda: told, 10) and told[0][1] == "It no longer says “sold out”"
    items(made.fill_menu(QMenu(window)))["Never"].trigger()
    assert not moon["alert"] and moon["rule"] is None and not made.mark.isVisible()
    assert ticked(made.fill_menu(QMenu(window))) == ["Never"]
