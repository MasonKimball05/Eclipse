

def test_letter_tiles_stay_readable_on_pale_colors(qapp):
    from PyQt6.QtGui import QColor
    from browser.theme import _luminance, letter_icon
    for pale in ("#f4d4c4", "#fde68a", "#bbf7d0", "#ffffff"):
        tile = letter_icon("G", QColor(pale)).pixmap(32, 32).toImage().pixelColor(3, 16)  # (the tile, off the letter)
        white_contrast = 1.05 / (_luminance(tile) + 0.05)
        assert white_contrast >= 3, (pale, tile.name(), white_contrast)
    purple = letter_icon("G", QColor("#8b7cf6")).pixmap(32, 32).toImage().pixelColor(3, 16)
    assert purple.name() == "#8b7cf6"  # (already readable: left as it is)


def test_accent_text_reads_on_panels(qapp):
    from browser.theme import contrast, make_theme, stylesheet
    for color, mode in (("#f4d4c4", "light"), ("#fde68a", "light"), ("#1e1b4b", "dark"), ("#8b7cf6", "dark")):
        theme = make_theme(color, mode=mode)
        assert contrast(theme.accent_text, theme.panel) >= 4.5, (color, mode, theme.accent_text.name())
        css = stylesheet(theme)
        assert "selection-color" in css


def test_text_on_the_accent_reads(qapp):
    from browser.theme import contrast, make_theme, stylesheet
    for color in ("#f4d4c4", "#fde68a", "#bbf7d0", "#8b7cf6", "#1d4ed8"):
        theme = make_theme(color, mode="light")
        assert contrast(theme.on_accent, theme.accent) >= 2.6, (color, theme.on_accent.name())
        assert "color: white" not in "".join(l for l in stylesheet(theme).splitlines() if "rgba(" in l and "accent" in l)
    assert make_theme("#1d4ed8", mode="dark").on_accent.name() == "#ffffff"


def test_a_wrapped_note_in_a_form_is_as_tall_as_its_text(qapp):
    from PyQt6.QtWidgets import QFormLayout, QLineEdit, QVBoxLayout, QWidget
    from browser.theme import FittedLabel
    host = QWidget()
    outer = QVBoxLayout(host)
    form = QFormLayout()
    outer.addLayout(form)
    outer.addStretch(1)
    form.addRow("Model", QLineEdit())
    note = FittedLabel("For questions and Ask on Page. The other one is always a row below in the command bar. "
                       "Tidy, Translate and Browse for Me stay with Claude.")
    form.addRow("", note)
    host.resize(900, 600)
    host.show()
    for _ in range(5):
        qapp.processEvents()
    assert note.height() == note.heightForWidth(note.width())  # (no empty lines under it)
    host.close()


def test_a_dark_gray_icon_gets_a_tile_on_a_dark_space_but_a_colorful_one_doesnt(qapp):
    from PyQt6.QtGui import QColor, QIcon, QPixmap
    from browser.theme import legible, make_theme
    dark = make_theme("#7c5cff", dark=True)

    def solid(color):
        pixmap = QPixmap(32, 32)
        pixmap.fill(QColor(color))
        return QIcon(pixmap)
    octocat, youtube = solid("#24292e"), solid("#ff0000")
    assert legible(octocat, dark) is not octocat  # (GitHub's gray: tiled)
    assert legible(youtube, dark) is youtube


def test_a_menu_opened_by_a_click_stays_open_when_the_click_lets_go(qapp, monkeypatch):
    """A page's right-click menu opens as the button goes down, its corner under the pointer. A click drifts a
    point or two as it goes, onto the first item: Qt ran that item on the release and closed the menu. The click's
    own release (within MENU_HOLD_S, or having moved no more than MENU_SLOP) is let go; held down and moved onto an
    item, letting go picks it."""
    from PyQt6.QtCore import QEvent, QPoint, QPointF, Qt
    from PyQt6.QtGui import QMouseEvent
    from PyQt6.QtWidgets import QMenu
    from browser import theme
    now = [100.0]
    monkeypatch.setattr(theme.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(theme.QCursor, "pos", staticmethod(lambda: QPoint(300, 200)))

    def menu():
        m = QMenu()
        theme.held_open(m)
        return m, next(c for c in m.children() if isinstance(c, theme._HeldOpen))

    def event(kind, at):
        held = Qt.MouseButton.RightButton if kind == QEvent.Type.MouseMove else Qt.MouseButton.NoButton
        return QMouseEvent(kind, QPointF(0, 0), QPointF(at), Qt.MouseButton.RightButton, held,
                           Qt.KeyboardModifier.NoModifier)
    # A click: drifts 3 points, lets go at once: not a pick
    m, guard = menu()
    for x in (301, 302, 303):
        assert guard.eventFilter(m, event(QEvent.Type.MouseMove, QPoint(x, 201))) is False
    assert guard.eventFilter(m, event(QEvent.Type.MouseButtonRelease, QPoint(303, 201))) is True
    # Only the click's own: the next release is the menu's
    assert guard.eventFilter(m, event(QEvent.Type.MouseButtonRelease, QPoint(303, 201))) is False
    # A slow click (past MENU_HOLD_S), still hardly moved: not a pick either
    m, guard = menu()
    now[0] += theme.MENU_HOLD_S + 0.3
    assert guard.eventFilter(m, event(QEvent.Type.MouseButtonRelease, QPoint(304, 203))) is True
    # Held down and moved onto an item (well past the slop and the hold): letting go picks it
    m, guard = menu()
    guard.eventFilter(m, event(QEvent.Type.MouseMove, QPoint(300, 240)))
    now[0] += theme.MENU_HOLD_S + 0.1
    assert guard.eventFilter(m, event(QEvent.Type.MouseButtonRelease, QPoint(300, 240))) is False


def test_a_pages_right_click_menu_opens_as_the_button_comes_up(qapp):
    """A Mac asks for a page's menu as the right button goes down. Shown then, the menu took the mouse and the page
    never saw the button come up: Qt Quick took the press as held and closed the menu at 800 ms (and telling the page
    the button came up closed it at once). It opens once the button comes up, or after WAIT_S if that's missed."""
    import time
    from PyQt6.QtCore import QEvent, QPoint, QPointF, Qt
    from PyQt6.QtGui import QMouseEvent
    from PyQt6.QtWidgets import QApplication, QMenu
    from browser import theme, webview

    def menu():
        m = QMenu()
        shown = []
        m.popup = lambda at, *a: shown.append(at)
        return m, shown

    def settle(seconds):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            qapp.processEvents()
    m, shown = menu()
    webview._OnRelease(m, QPoint(40, 50))  # (nothing keeps it: the menu has it)
    settle(0.1)
    assert shown == []  # (the button still down)
    QApplication.sendEvent(m, QMouseEvent(QEvent.Type.MouseButtonRelease, QPointF(0, 0), QPointF(40, 50),
                                          Qt.MouseButton.LeftButton, Qt.MouseButton.RightButton,
                                          Qt.KeyboardModifier.NoModifier))
    settle(0.1)
    assert shown == []  # (another button's release)
    QApplication.sendEvent(m, QMouseEvent(QEvent.Type.MouseButtonRelease, QPointF(0, 0), QPointF(40, 50),
                                          Qt.MouseButton.RightButton, Qt.MouseButton.NoButton,
                                          Qt.KeyboardModifier.NoModifier))
    settle(0.1)
    assert shown == [QPoint(40, 50)]
    assert not any(isinstance(c, theme._HeldOpen) for c in m.children())  # (let go already: the next click picks)
    # The release missed: it opens anyway, the click's own release still picking nothing
    m, shown = menu()
    on_release = webview._OnRelease(m, QPoint(1, 2))
    on_release.timer.setInterval(50)
    on_release.timer.start()
    settle(0.3)
    assert shown == [QPoint(1, 2)] and any(isinstance(c, theme._HeldOpen) for c in m.children())


def test_the_stylesheet_can_be_read_in_light_and_dark(qapp):
    """A color put in as the object, not its rgba(…), in light alone: Qt threw out the whole stylesheet there."""
    from types import SimpleNamespace
    from PyQt6.QtCore import qInstallMessageHandler
    from PyQt6.QtWidgets import QWidget
    from browser.theme import stylesheet, theme_for_space
    said = []
    before = qInstallMessageHandler(lambda _kind, _context, message: said.append(message))
    try:
        for mode in ("light", "dark"):
            sheet = stylesheet(theme_for_space(SimpleNamespace(color="#8b7cf6", theme={"mode": mode})))
            assert "object at 0x" not in sheet, mode
            widget = QWidget()
            widget.setStyleSheet(sheet)
            widget.ensurePolished()
            assert not [m for m in said if "parse" in m], mode
    finally:
        qInstallMessageHandler(before)


def test_a_dark_gradient_has_no_bands():
    """A dark Space's colors are a dozen shades apart: a window's worth of them showed where each one ended."""
    from PyQt6.QtCore import QRectF
    from PyQt6.QtGui import QImage, QPainter
    from browser import theme
    look = theme.make_theme("#3b82f6", dark=True)
    width, height = 1200, 700

    def painted(smooth):
        image = QImage(width, height, QImage.Format.Format_RGB32)
        p = QPainter(image)
        if smooth:
            look.paint(p, image.rect(), width, height)
        else:
            p.fillRect(image.rect(), look.gradient(width, height))
        p.end()
        return image

    def longest(image):
        reds, run, most = [image.pixelColor(x, 350).red() for x in range(width)], 1, 1
        for a, b in zip(reds, reds[1:]):
            run = run + 1 if a == b else 1
            most = max(most, run)
        return most
    smooth, plain = painted(True), painted(False)
    assert longest(smooth) < longest(plain) / 2
    for x, y in ((5, 5), (600, 350), (1190, 690)):  # (the same colors, but for the noise)
        a, b = smooth.pixelColor(x, y), plain.pixelColor(x, y)
        assert all(abs(p - q) <= 2 for p, q in zip(a.getRgb(), b.getRgb()))
    # A part of it painted on its own is that part of the whole: no seam where they meet
    part = QImage(100, 80, QImage.Format.Format_RGB32)
    p = QPainter(part)
    look.paint(p, QRectF(0, 0, 100, 80), width, height, 300, 200)
    p.end()
    assert all(part.pixel(x, y) == smooth.pixel(300 + x, 200 + y) for x in range(0, 100, 7) for y in range(0, 80, 7))
    theme._smooth.clear()
    for n in range(12):
        theme._smooth_gradient(look, 2000 + n, 1500)
    assert sum(i.sizeInBytes() for i in theme._smooth.values()) <= theme.SMOOTH_BYTES
    theme._smooth.clear()


def test_a_loading_pages_bar_is_the_spaces_colors_and_can_be_seen():
    from PyQt6.QtGui import QColor
    from browser.theme import contrast, make_theme, rgba, stylesheet
    assert make_theme("#3b82f6", dark=True).loading == rgba(QColor("#3b82f6"))  # (a clear color: itself)
    for color in ("#0b1020", "#fde68a", "#64748b", "#000000", "#ffffff"):
        for dark, page in ((True, "#1b1b1e"), (False, "#ffffff")):
            bar = make_theme(color, dark=dark).loading
            shown = QColor(*[int(float(n)) for n in bar[bar.index("(") + 1:-1].split(",")[:3]])
            assert contrast(shown, QColor(page)) >= 1.6, (color, dark, bar)
    both = make_theme("#f43f5e", dark=True, colors=["#f43f5e", "#3b82f6"])
    assert both.loading.startswith("qlineargradient") and both.loading.count("stop:") == 2
    assert both.loading in stylesheet(both)


def test_a_sliders_knob_and_a_button_thats_off_can_be_seen_on_a_light_space(qapp):
    from PyQt6.QtGui import QColor, QImage
    from browser import theme
    knob = QImage(theme.knob_image())
    assert not knob.isNull()
    seen = max(knob.pixelColor(x, knob.height() // 2).alpha() * (1 - knob.pixelColor(x, knob.height() // 2).lightnessF())
               for x in range(knob.width()))
    assert seen > 70  # (white on white: only its edge shows)
    light = theme.make_theme("#8b7cf6", mode="light")
    rule = next(l for l in theme.stylesheet(light).split("}") if "QPushButton#Primary:disabled" in l)
    assert theme.rgba(light.panel_text, 0.55) in rule


def test_more_contrast_makes_faint_words_and_lines_strong(qapp, monkeypatch):
    from PyQt6.QtGui import QColor
    from browser import theme
    for color in ("#8b7cf6", "#f4d4c4", "#1e1b4b", "#eab308"):
        for mode in ("light", "dark"):
            monkeypatch.setattr(theme, "_contrast", False)
            plain = theme.make_theme(color, mode=mode, intensity=1)
            assert theme.ink(plain.text, 0.55) == 0.55 and theme.line(0.1) == 0.1
            monkeypatch.setattr(theme, "_contrast", True)
            strong = theme.make_theme(color, mode=mode, intensity=1)
            assert min(theme.contrast(strong.text, s) for s in strong.stops) >= 7
            # A faint word, as it comes out on the window and on a panel: still 4.5:1 at least
            for ink, under in ((strong.text, strong.stops[0]), (strong.text, strong.stops[-1]), (strong.panel_text, strong.panel)):
                seen = theme.mix(under, ink, theme.ink(ink, 0.45))
                assert theme.contrast(seen, under) >= 4.5, (color, mode)
            assert theme.ink(strong.text, 0.1) == 0.1  # (a fill stays one)
            assert theme.ink(QColor("#8b7cf6"), 0.45) == 0.45  # (and what's chosen, in the Space's color)
