"""Boosts and Notes."""

from browser.boosts import Boost, BoostManager, site_of


def test_boosts_match_sites_and_collect_zaps(store):
    manager = BoostManager(store, None)
    manager.save(Boost("example.com", css="h1 { color: red }"))
    assert manager.for_site("docs.example.com") and not manager.for_site("notexample.com")
    boost = manager.add_zapped("news.com", "div.ad")
    manager.add_zapped("news.com", "div.ad")
    assert boost.zapped == ["div.ad"]
    assert len(store.settings["boosts"]) == 2
    source = BoostManager._script(boost).sourceCode()
    assert '"news.com"' in source and "div.ad" in source and "new Function" not in source
    assert site_of("https://www.Example.com/page") == "example.com"


def test_note_saves_markdown_and_titles_itself(data_dir):
    from browser.notes import NoteEditor, new_note_url
    url = new_note_url()
    editor = NoteEditor(url)
    assert editor.title == "Untitled Note"
    editor.insertPlainText("# Trip plan\n\nPack bags")  # like typing
    assert editor.title == "Trip plan"
    editor.save()
    reopened = NoteEditor(url)
    assert "Pack bags" in reopened.toPlainText()


def test_stale_note_editor_does_not_overwrite_newer_text(data_dir):
    from browser.notes import NoteEditor, new_note_url
    url = new_note_url()
    stale, fresh = NoteEditor(url), NoteEditor(url)  # e.g. the same note opened twice
    fresh.insertPlainText("Newer text")
    fresh.save()
    stale.save()  # never edited, so it must not write its empty copy over the file
    assert "Newer text" in NoteEditor(url).toPlainText()


def test_a_note_that_cant_be_saved_says_so_and_keeps_your_text(data_dir, qapp, monkeypatch):
    """A full disk: the save failed in a timer, only logged, a .saving file left behind and the note marked saved."""
    import os
    from browser import storage
    from browser.notes import NoteEditor, new_note_url
    editor = NoteEditor(new_note_url())
    editor.insertPlainText("Something important")  # (like typing)
    said = []
    editor.save_failed.connect(said.append)
    real = os.fsync
    monkeypatch.setattr(os, "fsync", lambda fd: (_ for _ in ()).throw(OSError("No space left on device")))
    editor.save()
    assert said and editor.document().isModified()  # (told, and kept to try again)
    assert list(editor.path.parent.glob("*.saving")) == []
    monkeypatch.setattr(os, "fsync", real)
    editor.save()
    assert editor.path.read_text().strip() == "Something important" and not editor.document().isModified()


def test_tabs_that_cant_be_saved_say_so_and_try_again(store, qapp, monkeypatch):
    """A full disk: everything since the last save was lost, without a word, and a session.tmp left behind."""
    import os
    from browser import models
    said = []
    store.save_failed.connect(said.append)
    monkeypatch.setattr(os, "fsync", lambda fd: (_ for _ in ()).throw(OSError("No space left on device")))
    retried = []
    monkeypatch.setattr(models.QTimer, "singleShot", lambda ms, slot: retried.append(ms))
    store.save()
    assert said and retried == [models.SAVE_RETRY_MS]
    assert not store.path.with_suffix(".tmp").exists()


def test_turning_dark_pages_back_on_for_a_subdomain_of_a_light_site_works():
    """docs.example.com was light because example.com was left light: turned on there, only its own entry was taken
    out (there wasn't one), and it stayed light."""
    from browser import dark_pages
    settings = {dark_pages.SETTING: True}
    dark_pages.set_skipped(settings, "example.com", True)
    assert not dark_pages.wanted(settings, "https://docs.example.com/")
    dark_pages.set_skipped(settings, "docs.example.com", False)
    assert dark_pages.wanted(settings, "https://docs.example.com/")


def test_zapping_with_that_sites_boost_off_still_hides_it(store):
    from browser.boosts import Boost, BoostManager
    manager = BoostManager(store, None)
    off = Boost("a.example", css="x{}", enabled=False)
    manager.save(off)
    made = manager.add_zapped("a.example", "#ad")
    assert made is not off and made.enabled and made.zapped == ["#ad"] and not off.zapped
    assert manager.add_zapped("a.example", "#ad2") is made


def test_a_zap_can_be_taken_back_and_a_newer_boost_still_loads(store):
    manager = BoostManager(store, None)
    mine = Boost("a.example", css="h1 { color: red }")
    manager.save(mine)
    manager.add_zapped("a.example", "#ad")
    manager.unzap(mine, "#ad")
    assert mine.zapped == [] and manager.boosts == [mine]  # (your own Boost stays)
    made = manager.add_zapped("b.example", "#ad")
    manager.unzap(made, "#ad")
    assert manager.boosts == [mine]  # (one made only for that zap goes)
    store.settings["boosts"] = [{"site": "c.example", "css": "", "from_a_newer_version": 1}, "junk", {"name": "no site"}]
    assert [b.site for b in BoostManager(store, None).boosts] == ["c.example"]


def test_whats_pasted_from_a_page_looks_like_the_note(data_dir):
    from PyQt6.QtCore import QMimeData
    from PyQt6.QtGui import QFont, QFontInfo
    from browser.notes import NoteEditor, new_note_url, pasted, to_markdown
    editor = NoteEditor(new_note_url())
    editor.insertPlainText("Mine: ")
    copied = QMimeData()
    copied.setHtml('<p style="color:#000;background:#fff;font:22px Times">Black <a href="https://example.com/a">link</a> '
                   '<b>bold</b></p><img src="https://example.com/x.png"><ul><li>one<li>two</ul>')
    editor.insertFromMimeData(copied)
    block, words = editor.document().firstBlock(), ""
    while block.isValid():
        pieces = block.begin()
        while not pieces.atEnd():
            piece = pieces.fragment()
            fmt = piece.charFormat()
            words += piece.text()
            P = fmt.Property
            assert not fmt.hasProperty(P.BackgroundBrush) and not fmt.hasProperty(P.FontPixelSize)
            assert fmt.isAnchor() or not fmt.hasProperty(P.ForegroundBrush), piece.text()
            pieces += 1
        block = block.next()
    assert words == "Mine: Black link boldonetwo"
    said = to_markdown(editor.document())
    assert "[link](https://example.com/a)" in said and "- one" in said and "x.png" not in said
    # (Qt writes bold as the font can draw it, and GitHub's Windows has none that can, with no screen: only its words then)
    bold = QFont(editor.document().defaultFont())
    bold.setBold(True)
    b = "**" if QFontInfo(bold).bold() else ""
    assert f"{b}bold{b}" in said
    # (from a font with no bold or upright letters of its own, it was lost, or all of it slanted)
    assert to_markdown(pasted("<p style=\"font-family:'Apple Chancery'\">so <b>bold</b></p>")).strip() == f"so {b}bold{b}"


def test_links_in_a_note_open(data_dir):
    from PyQt6.QtCore import QEvent, QPointF, Qt
    from PyQt6.QtGui import QMouseEvent, QTextCursor
    from browser.notes import NoteEditor, load, new_note_url
    editor = NoteEditor(new_note_url())
    editor.resize(700, 400)
    load(editor.document(), "See www.example.com/a. And [this](https://example.org/b)\n\nplain")
    editor.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    editor.show()  # (laid out)
    opened = []
    editor.link_opened.connect(opened.append)

    def over(word):
        cursor = QTextCursor(editor.document())
        cursor.setPosition(editor.toPlainText().index(word) + len(word) // 2)
        return editor.cursorRect(cursor).center()
    assert editor.link_at(over("example.com")) == "https://www.example.com/a"  # (without the sentence's full stop)
    assert editor.link_at(over("this")) == "https://example.org/b" and editor.link_at(over("plain")) == ""
    for keys in (Qt.KeyboardModifier.NoModifier, Qt.KeyboardModifier.ControlModifier):
        editor.mousePressEvent(QMouseEvent(QEvent.Type.MouseButtonPress, QPointF(over("this")), QPointF(over("this")),
                                           Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton, keys))
    assert opened == ["https://example.org/b"]  # (only with ⌘: a click alone puts the cursor there)
