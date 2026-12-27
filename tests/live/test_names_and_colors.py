"""Parts that didn't follow the window: names cut off mid-letter, a Reader left at its old size, icons in the old colors."""

import pytest
from PyQt6.QtCore import QPoint
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import QLabel, QPushButton, QToolButton

from live_helpers import open_page, pause, wait_until

LONG = "Organic Chemistry Laboratory and Lecture Notes for the Whole of the Spring Semester"


def inside(root, widgets):
    """Each of `widgets` in `root`, whole, with the room its words need."""
    for widget in widgets:
        left = widget.mapTo(root, QPoint(0, 0)).x()
        assert left >= 0 and left + widget.width() <= root.width(), widget.toolTip() or widget.objectName()
        if isinstance(widget, (QLabel, QPushButton)) and widget.text():
            assert widget.fontMetrics().horizontalAdvance(widget.text().replace("&&", "&")) <= widget.width(), widget.text()


def shade(button):
    """How light a button's icon is, 0 to 255."""
    image = button.icon().pixmap(32, 32).toImage()
    seen = [image.pixelColor(x, y) for x in range(image.width()) for y in range(image.height())]
    seen = [c.lightness() for c in seen if c.alpha() > 200]
    return sum(seen) / len(seen)


@pytest.fixture
def mode(window):
    """Light or dark, for the Space that's on."""
    space = window.store.active_space
    old = space.theme

    def turn(to):
        space.theme = {**(old or {}), "mode": to}
        window.apply_theme()
    yield turn
    space.theme = old
    window.apply_theme()


@pytest.fixture
def reader(window, site):
    tab = open_page(window, f"{site}/article.html")
    window.reader.open_for(tab, tab.view)
    assert wait_until(window.reader.isVisible, 5)
    yield window.reader
    window.reader.close_reader()


def test_reader_goes_with_the_window(window, reader):
    reader.label.set_full_text(LONG)
    for size in ((640, 440), (1100, 760), (700, 500)):
        window.resize(*size)
        assert wait_until(lambda: reader.geometry() == window.content.stack.geometry(), 3), reader.geometry()
        pause(0.1)
        inside(reader, [reader.label, reader.smaller, reader.theme_btn, reader.listen_btn, reader.close_btn])
    corners = window.content.corners
    order = window.content.children()
    assert all(order.index(c) > order.index(reader) for c in corners)  # (the page's rounded corners, still over it)


def test_reader_over_a_split_view_is_one_card(window, site):
    tabs = [open_page(window, f"{site}/{page}.html") for page in ("links", "article")]
    window.split_tabs(tabs)
    assert wait_until(lambda: window.content.splitting, 3)
    corners = window.content.corners
    assert not any(c.isVisible() for c in corners)  # (each pane has its own)
    window.activate_tab(tabs[1])
    window.reader.open_for(tabs[1], tabs[1].view)
    assert wait_until(window.reader.isVisible, 5) and all(c.isVisible() for c in corners)
    window.reader.close_reader()
    assert not any(c.isVisible() for c in corners)


def test_the_mini_players_title_shortens(window):
    from browser.mini_player import MiniPlayerWindow
    mini = MiniPlayerWindow(next(v for v in vars(window).values() if type(v).__name__ == "MiniPlayer"))
    mini.title.set_full_text(LONG)
    mini.controls.resize(240, 40)
    mini.controls.grab()  # (laid out)
    assert mini.title.text().endswith("…") and len(mini.title.text()) > 8
    inside(mini.controls, [mini.title, *mini.controls.findChildren(QToolButton)])
    mini.deleteLater()


def test_icons_take_the_new_colors(window, reader, mode):
    window.devmode.toggle_drawer()
    assert wait_until(lambda: window.devmode.drawer is not None, 3)
    buttons = [reader.smaller, reader.bigger, reader.close_btn, window.devmode.drawer.close_btn]
    for to, light in (("dark", True), ("light", False), ("dark", True)):
        mode(to)
        assert QColor(window.theme.panel_text).lightness() > 128 if light else True
        assert [shade(b) > 128 for b in buttons] == [light] * 4, to
    window.devmode.toggle_drawer()


def test_what_you_add_to_a_question_keeps_its_x(window, site, monkeypatch):
    monkeypatch.setattr(window, "assistant", lambda other=False: object())
    monkeypatch.setattr(window, "assistant_name", lambda ai: "Claude")
    tab = open_page(window, f"{site}/article.html")
    window.feature("page_chat").toggle()
    chat = window.feature("page_chat").chat
    name = "Research & development budget, the final version of all (copy 3).pdf"
    chat.added[tab.id] = [{"kind": "file", "name": name, "text": "x"}]
    chat.refresh()
    chip = chat.added_row.itemAt(0).widget()
    shown = []
    for width in (420, 300):  # (and as the panel's dragged narrower)
        chat.set_width(width, save=False)
        pause(0.2)
        inside(chat, [chip])
        assert chip.text().endswith("✕") and "…" in chip.text() and "&&" in chip.text()
        shown.append(len(chip.text()))
    assert shown[0] > shown[1] and name in chip.accessibleName()
    chat.clear()
    window.feature("page_chat").toggle()


def test_long_names_shorten(window, site, mode):
    space = window.store.active_space
    old, space.name = space.name, LONG
    feature = window.feature("focus")
    feature.start(25, ["elsewhere.example"], space)
    pause(0.4)
    assert feature.card.title.text().endswith("…") and LONG in feature.card.toolTip().replace("\n", " ") and not feature.card.title.toolTip()
    inside(feature.card, [feature.card.title, feature.card.end])
    feature.end(early=True)
    space.name = old
    # Peek: whose site it is, its end, always shows
    peek = window.peek
    peek.open(window.profile, url=f"{site}/index.html")
    assert wait_until(lambda: "127.0.0.1" in peek.host.text(), 5)
    peek.host.set_full_text("Peek  ·  " + "a-long-name." * 12 + "example.com")
    window.resize(640, 440)
    pause(0.4)
    assert "…" in peek.host.text() and peek.host.text().endswith("example.com")
    inside(peek.card, [peek.host, peek.close_btn])
    peek.close_peek(animate=False)
    # The console's button, for a long folder's name
    open_page(window, f"{site}/index.html")
    window.devmode.toggle_drawer()
    drawer = window.devmode.drawer
    drawer.set_watching("/somewhere/a-project-folder-with-a-remarkably-long-name-for-a-website")
    pause(0.2)
    assert "…" in drawer.watch_btn.text()
    inside(drawer, [drawer.watch_btn, drawer.close_btn])
    window.devmode.toggle_drawer()


def test_an_easels_toolbar_fits_its_page(window):
    easel = window.feature("easels").new_easel().view
    rows = []
    for width in (1100, 800, 640):
        window.resize(width, 600)
        pause(0.2)
        bar = easel.toolbar
        assert bar.x() >= 0 and bar.x() + bar.width() <= easel.width(), (width, bar.geometry(), easel.width())
        inside(bar, [b for b in bar.findChildren(QToolButton)])
        rows.append(bar.height())
    assert rows[0] < rows[-1]
    window.resize(1100, 600)
    pause(0.2)
    assert easel.toolbar.height() == rows[0]  # (one row again, with the room for it)


def test_a_new_note_says_how_to_write_in_one(window):
    from browser.notes import HINT
    assert "[] for a checklist" in HINT
    note = window.feature("notes").new_note() or window.current_tab
    editor = note.view
    pause(0.2)

    def lines():
        image = editor.viewport().grab().toImage()
        back = image.pixelColor(2, 2).lightness()
        inked = [any(abs(image.pixelColor(x, y).lightness() - back) > 40 for x in range(0, image.width(), 2))
                 for y in range(image.height())]
        return sum(1 for above, here in zip(inked, inked[1:]) if here and not above)
    assert lines() >= 4
    editor.setPlainText("Milk")
    pause(0.1)
    assert lines() == 1


def test_a_commands_own_name_comes_first(window):
    bar = window.command_bar
    bar.open("new")
    bar.input.setText("settings")
    pause(0.2)
    from PyQt6.QtCore import Qt
    found = [bar.list.item(i).data(Qt.ItemDataRole.UserRole) for i in range(bar.list.count())]
    commands = [r.title for r in found if r.badge == "Command"]
    assert commands[0] == "Settings" and "Site Settings" in commands
    assert found[0].badge != "Command"  # (Return still searches)
    bar.close_bar()


def test_a_saved_article_goes_with_the_window_too(window, site, mode):
    """(Read Later's Reader is a tab of its own, not something over a page.)"""
    feature = window.feature("read_later")
    item = feature.list.add(f"{site}/article.html", LONG, {"title": LONG, "site": LONG, "html": "<p>Words.</p>", "text": 900})
    feature.open(item)
    assert wait_until(lambda: type(window.current_tab.view).__name__ == "SavedArticle", 5)
    reader = window.current_tab.view
    for size in ((640, 440), (1100, 760)):
        window.resize(*size)
        assert wait_until(lambda: reader.size() == window.content.stack.size(), 3), reader.geometry()
        pause(0.1)
        inside(reader, [reader.label, reader.smaller, reader.bigger, reader.theme_btn, reader.listen_btn])
    for to, light in (("dark", True), ("light", False), ("dark", True)):
        mode(to)
        assert [shade(b) > 128 for b in (reader.smaller, reader.bigger)] == [light] * 2, to
    reader.close_reader()  # (Esc: it's the tab, so it stays)
    assert reader.isVisible()
    feature.remove(item)


def test_the_keyboard_can_be_seen_going_from_one_control_to_the_next(window):
    from PyQt6.QtCore import QEvent, Qt
    from PyQt6.QtGui import QFocusEvent
    from PyQt6.QtTest import QTest
    from PyQt6.QtWidgets import QApplication, QCheckBox, QDialog, QHBoxLayout, QLineEdit, QScrollArea, QVBoxLayout, QWidget
    from browser.theme import DropdownLists, stylesheet
    app = QApplication.instance()
    watch = DropdownLists(app)
    app.installEventFilter(watch)
    form = QDialog(window)
    form.setProperty("panel", True)
    form.setStyleSheet(stylesheet(window.theme))
    inside, scroll = QWidget(), QScrollArea()
    row, whole = QVBoxLayout(inside), QHBoxLayout(form)
    button, box, switch = QPushButton("One"), QLineEdit(), QCheckBox()
    for one in (button, box, switch):
        one.setFocusPolicy(Qt.FocusPolicy.StrongFocus)  # (whatever the Mac's keyboard setting is)
        row.addWidget(one)
    scroll.setWidget(inside)
    whole.addWidget(scroll)
    on = [None]

    def focus(one, reason):  # (a window in the background, as a test's is, gets no focus of its own)
        if on[0] is not None:
            QApplication.sendEvent(on[0], QFocusEvent(QEvent.Type.FocusOut, reason))
        on[0] = one
        QApplication.sendEvent(one, QFocusEvent(QEvent.Type.FocusIn, reason))
    try:
        form.show()
        focus(button, Qt.FocusReason.OtherFocusReason)
        assert watch.ring.ring is None  # (nobody pressed Tab)
        ring = watch.ring
        for one, reason in ((switch, Qt.FocusReason.TabFocusReason), (button, Qt.FocusReason.BacktabFocusReason)):
            focus(one, reason)
            assert ring.on is one and ring.ring.isVisible() and ring.ring.parentWidget() is inside
            assert ring.ring.geometry().contains(one.geometry().adjusted(-1, -1, 1, 1) & inside.rect())
            before = ring.ring.pos()
            one.move(one.x() + 5, one.y())
            assert ring.ring.pos().x() == before.x() + 5
        focus(box, Qt.FocusReason.TabFocusReason)
        assert ring.ring is None  # (a box you type in has an edge of its own)
        focus(switch, Qt.FocusReason.TabFocusReason)
        QTest.mouseClick(switch, Qt.MouseButton.LeftButton)
        assert ring.ring is None
        focus(switch, Qt.FocusReason.TabFocusReason)
        switch.deleteLater()  # (gone with the keyboard on it)
        pause(0.1)
        on[0] = None
        focus(button, Qt.FocusReason.TabFocusReason)
        assert ring.on is button
    finally:
        app.removeEventFilter(watch)
        form.close()
        form.deleteLater()


def test_settings_switches_and_menus_have_names(window):
    from PyQt6.QtWidgets import QCheckBox, QComboBox
    from browser.settings import PAGES, SettingsWindow
    settings = SettingsWindow(window)
    try:
        for page, *_ in PAGES:
            settings.open(page) if hasattr(settings, "open") else settings.show_page(page)
            pause(0.05)
        for control in settings.findChildren((QCheckBox, QComboBox)):
            words = control.text() if isinstance(control, QCheckBox) else ""
            assert control.accessibleName() or words, (
                control.toolTip(), type(control.parentWidget()).__name__, [x.text() for x in control.parentWidget().parentWidget().findChildren(QLabel)][:4])
    finally:
        settings.close()
        settings.deleteLater()


def test_tab_scrolls_to_where_it_went(window):
    from PyQt6.QtCore import Qt
    from PyQt6.QtWidgets import QScrollArea, QVBoxLayout, QWidget
    from browser.focus_ring import FocusRing
    scroll, inside, ring = QScrollArea(window), QWidget(), FocusRing()
    column = QVBoxLayout(inside)
    buttons = [QPushButton(str(n)) for n in range(60)]
    for button in buttons:
        column.addWidget(button)
    scroll.setWidget(inside)
    scroll.resize(300, 200)
    scroll.show()
    try:
        assert buttons[-1].visibleRegion().isEmpty()
        ring.focused(buttons[-1], Qt.FocusReason.TabFocusReason)  # (from outside it)
        assert not buttons[-1].visibleRegion().isEmpty()
    finally:
        ring.clear()
        scroll.deleteLater()


def test_esc_and_close_shut_eclipses_other_windows(window):
    from PyQt6.QtCore import Qt
    from PyQt6.QtTest import QTest
    from browser.feedback import FeedbackWindow
    from browser.library import LibraryWindow
    from browser.privacy_report import ReportWindow
    from browser.settings import SettingsWindow
    from browser.whats_new import WhatsNew
    close = Qt.KeyboardModifier.ControlModifier  # (⌘ on a Mac)
    for make in (LibraryWindow, SettingsWindow, WhatsNew, lambda w: ReportWindow(w, None)):
        for key, held in ((Qt.Key.Key_Escape, Qt.KeyboardModifier.NoModifier), (Qt.Key.Key_W, close)):
            one = make(window)
            one.show()
            least = one.minimumSize()
            assert least.width() >= 400 and least.height() >= 300
            QTest.keyClick(one, key, held)
            assert not one.isVisible(), (type(one).__name__, key)
    settings = SettingsWindow(window)
    settings.show()
    settings.search.setText("tabs")
    QTest.keyClick(settings.search, Qt.Key.Key_Escape)
    assert settings.isVisible() and not settings.search.text()  # (the search first)
    settings.close()
    form = FeedbackWindow(window)
    form.show()
    QTest.keyClick(form, Qt.Key.Key_Escape)
    assert form.isVisible()  # (what's written isn't lost)
    form.close()


def test_theres_one_privacy_report(window, monkeypatch):
    from PyQt6.QtWidgets import QApplication
    from browser import native
    from browser.privacy_report import ReportWindow
    monkeypatch.setattr(native, "available", lambda: False)
    report = window.feature("privacy_report")
    for site in (None, "example.com", None):
        report.show(site)
    pause(0.1)
    assert sum(isinstance(w, ReportWindow) and w.isVisible() for w in QApplication.topLevelWidgets()) == 1
    report.shown.close()
    pause(0.1)
    report.show().close()  # (the last one's gone)


def test_settings_at_its_smallest_and_a_narrowed_library_show_all_of_each_row(window):
    from PyQt6.QtWidgets import QScrollArea
    from browser.library import LibraryWindow
    from browser.settings import SettingsWindow
    settings = SettingsWindow(window)
    settings.resize(settings.minimumSize())
    settings.show()
    for key, index in settings.page_index.items():
        settings.nav.setCurrentRow(index)
        pause(0.03)
        page = settings.pages.widget(index)
        page = page if isinstance(page, QScrollArea) else page.findChild(QScrollArea)
        assert page.widget().minimumSizeHint().width() <= page.viewport().width(), key
    settings.close()
    window.feature("constellations").store.new("Biology paper", "mla", {"sources": 4})
    library = LibraryWindow(window)
    library.resize(1000, 600)
    library.show()
    library.open("constellations")
    pause(0.1)
    library.resize(640, 600)
    pause(0.3)
    row = library.list.visualItemRect(library.list.item(library.list.count() - 1))
    assert row.width() > 100 and row.right() <= library.list.viewport().width()
    library.close()
    for one in list(window.feature("constellations").store.all()):
        window.feature("constellations").delete(one)


def test_theres_one_send_feedback_and_it_keeps_whats_typed(window, monkeypatch):
    from browser import native
    monkeypatch.setattr(native, "available", lambda: False)
    window.send_feedback()
    first = window._feedback
    first.said.setPlainText("It would be nice if")
    window.send_feedback()
    assert window._feedback is first and first.said.toPlainText() == "It would be nice if"
    first.close()
    pause(0.1)
    window.send_feedback()  # (the last one's gone)
    assert window._feedback is not first
    window._feedback.close()
