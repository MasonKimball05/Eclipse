# Settings → Advanced: what its settings do (browser/advanced.py).
import pytest
from PyQt6.QtCore import QEvent
from PyQt6.QtWidgets import QApplication

from browser import advanced, macos, prompts, quitting
from browser.models import Folder, Tab, walk_tabs

KEYS = (advanced.HAPTICS, advanced.WARN_LAST, advanced.WARN_QUIT, advanced.QUIT_TABS, advanced.QUESTIONS,
        advanced.ANSWER_SOUND, advanced.AFRESH)


@pytest.fixture
def asked(window, monkeypatch):
    """The questions asked, each with its answer to give."""
    found = []
    monkeypatch.setattr(prompts, "choose", lambda _w, _t, text, _b, on, detail="", **_k: found.append((text, detail, on)))
    kept = {k: window.store.settings.pop(k, None) for k in KEYS}
    yield found
    quitting.given_up()
    for key, value in kept.items():
        window.store.settings.pop(key, None)
        if value is not None:
            window.store.settings[key] = value


def test_closing_the_last_tab_asks_first_only_if_you_want(window, asked):
    space, feature = window.store.active_space, window.feature("advanced")
    before = list(space.today)
    space.today[:] = []
    try:
        tab = Tab("about:blank", "One")
        space.today.append(tab)
        assert not feature.hold_close(tab, lambda: None)  # (off, to begin with)
        window.store.settings[advanced.WARN_LAST] = True
        window.ask_close_tab(tab)
        assert len(asked) == 1 and tab in list(walk_tabs(space.today))
        other = Tab("about:blank", "Two")
        space.today.append(other)
        assert not feature.hold_close(tab, lambda: None)  # (not the last any more)
        space.today.remove(other)
        asked[0][2](0)
        assert tab not in list(walk_tabs(space.today))
    finally:
        space.today[:] = before
        window.store._changed()


def test_quitting_asks_and_a_second_time_means_it(window, asked, monkeypatch):
    quit_ = window.feature("advanced").quit
    app, event = QApplication.instance(), lambda: QEvent(QEvent.Type.Quit)
    monkeypatch.setattr(macos, "system_is_quitting", lambda: False)
    monkeypatch.setattr(window.store, "save", lambda *a: None)
    left = []
    monkeypatch.setattr(quitting, "quit_now", lambda: left.append(1))
    really = quit_.ask
    monkeypatch.setattr(quit_, "ask", lambda: None)  # (asked below, not whenever its timer comes round)
    assert not quit_.eventFilter(app, event())  # (off: it just quits)
    window.store.settings[advanced.WARN_QUIT] = True
    try:
        assert quit_.eventFilter(app, event())
        really()
        assert len(asked) >= 1 and "Quit" in asked[-1][0] and not left
        assert not quit_.eventFilter(app, event())  # (⌘Q again)
        quit_._over()
        monkeypatch.setattr(macos, "system_is_quitting", lambda: True)
        assert not quit_.eventFilter(app, event())  # (shutting down's never held up)
        monkeypatch.setattr(macos, "system_is_quitting", lambda: False)
        quitting.expected()
        assert not quit_.eventFilter(app, event())  # (an update restarting it)
        quitting.given_up()
        asked[-1][2](0)
        assert left == [1]
    finally:
        quit_._over()
        QApplication.processEvents()  # (its timers, while there's nothing for them to ask)


def test_starting_afresh_archives_today_and_nothing_else(window, asked, monkeypatch):
    store, feature = window.store, window.feature("advanced")
    monkeypatch.setattr(store, "save", lambda *a: None)
    monkeypatch.setattr(QApplication.instance(), "removeEventFilter", lambda _f: None)  # (it's going on running)
    feature.leaving()
    feature.shutdown()
    assert advanced.AFRESH not in store.settings  # (kept, usually)
    store.settings[advanced.QUIT_TABS] = "archive"
    feature.leaving()
    assert advanced.AFRESH not in store.settings  # (called off, it's as if you hadn't)
    quitting.expected()
    feature.quit.eventFilter(QApplication.instance(), QEvent(QEvent.Type.Quit))  # (then an update restarts it)
    feature.shutdown()
    assert advanced.AFRESH not in store.settings
    quitting.given_up()
    feature.leaving()
    feature.shutdown()
    assert store.settings[advanced.AFRESH]
    feature.yours = False
    space, before, archive = store.active_space, [list(s.today) for s in store.spaces], list(store.archive)
    pinned = list(space.pinned)
    try:
        for s in store.spaces:
            s.today[:] = []
        space.today[:] = [Tab("https://a.example/", "A"), Folder("F", [Tab("https://b.example/", "B")])]
        feature.archive_today()
        assert not list(walk_tabs(space.today)) and space.pinned == pinned
        assert {e["url"] for e in store.archive[:2]} == {"https://a.example/", "https://b.example/"}
    finally:
        for s, tabs in zip(store.spaces, before):
            s.today[:] = tabs
        store.archive[:] = archive
        store._changed()


def test_questions_can_search_first(window, asked, monkeypatch):
    claude = window.feature("claude")
    monkeypatch.setattr(claude, "assistant", lambda other=False: None if other else claude.claude)
    monkeypatch.setattr(claude, "assistant_name", lambda _ai: "Claude")

    def place():
        rows = ["search"]
        claude.query_rows(window.command_bar, "why is the sky blue?", rows, None)
        return rows.index("search")
    monkeypatch.setattr(type(claude.claude), "available", property(lambda _s: True))
    assert place() > 0 and claude.is_question("why is the sky blue?")
    window.store.settings[advanced.QUESTIONS] = "search"
    assert place() == 0 and not claude.is_question("why is the sky blue?")  # (the start page's box too)


def test_the_page_is_in_settings_and_switches_things(window, asked):
    from browser.settings import SettingsWindow
    settings = SettingsWindow(window)
    try:
        assert "advanced" in settings.page_index
        from PyQt6.QtWidgets import QCheckBox
        page = settings.pages.widget(settings.page_index["advanced"])
        boxes = page.findChildren(QCheckBox)
        assert len(boxes) == 4
        for box in boxes:
            box.toggle()
        kept = window.store.settings
        assert kept[advanced.HAPTICS] is False
        assert kept[advanced.WARN_LAST] and kept[advanced.WARN_QUIT] and kept[advanced.ANSWER_SOUND]
    finally:
        settings.close()
        settings.deleteLater()


def test_the_page_comes_through_in_native_settings(window, asked):
    from browser.settings_native import NativeSettings
    settings = NativeSettings(window)  # (never opened)
    try:
        page = next(p for p in settings.describe() if p["key"] == "advanced")
        assert page["symbol"] == "gearshape.2"
        assert [i["text"] for i in page["items"] if i["kind"] == "heading"][0] == "Tabs"
        rows = {r["title"]: r["control"] for c in page["items"] if c["kind"] == "card" for r in c["items"]}
        assert rows["Ask before quitting"]["type"] == "toggle" and rows["When you quit"]["type"] == "menu"
        assert rows["Export Spaces, folders and tabs"]["text"] == "Export…"
    finally:
        settings.qt.deleteLater()
        settings.deleteLater()


def test_the_macs_own_calls_are_made_right(window):
    macos.haptic()  # (silent, and a wrong signature would crash)
    assert macos.system_is_quitting() is False
    if macos._cocoa():  # (the sound's there: not played)
        import ctypes
        text = macos._send(macos._objc.objc_getClass(b"NSString"), "stringWithUTF8String:", b"Pop",
                           argtypes=(ctypes.c_char_p,))
        assert macos._send(macos._objc.objc_getClass(b"NSSound"), "soundNamed:", text, argtypes=(ctypes.c_void_p,))


def test_taps_and_sounds_follow_their_settings(window, asked, monkeypatch):
    felt = []
    monkeypatch.setattr(macos, "haptic", lambda: felt.append("tap"))
    monkeypatch.setattr(macos, "play_sound", lambda name: felt.append(name))
    window.emit("tap")
    window.emit("answered")
    assert felt == ["tap"]
    window.store.settings.update({advanced.HAPTICS: False, advanced.ANSWER_SOUND: True})
    window.emit("tap")
    window.emit("answered")
    assert felt == ["tap", "Pop"]
