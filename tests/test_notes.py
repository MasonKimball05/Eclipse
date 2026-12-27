

def test_only_real_ids_are_notes_or_easels(data_dir):
    import pytest
    from browser.easel import easel_folder, is_easel, new_easel_url
    from browser.notes import _path, is_note, new_note_url
    assert is_note(new_note_url()) and is_easel(new_easel_url())
    for bad in ("note:../../../../tmp/x", "note:/Users/x/.ssh/id", "note:", "note:a/b"):
        assert not is_note(bad), bad
        with pytest.raises(ValueError):
            _path(bad)
    for bad in ("easel:../x", "easel:/etc"):
        assert not is_easel(bad)
        with pytest.raises(ValueError):
            easel_folder(bad)


def _typed(editor, text):
    from PyQt6.QtCore import Qt
    from PyQt6.QtTest import QTest
    for ch in text:
        if ch == "\n":
            QTest.keyClick(editor, Qt.Key.Key_Return)
        else:
            QTest.keyClicks(editor, ch)


def test_typed_shorthand_makes_checklists_and_headings_that_save_as_markdown(qapp, data_dir):
    from browser.notes import NoteEditor, new_note_url
    url = new_note_url()
    editor = NoteEditor(url)
    _typed(editor, "# Trip\nPack:\n[] passport\nsocks\n\nDone")
    editor.save()
    text = (data_dir / "notes" / (url[5:] + ".md")).read_text()
    assert text.startswith("# Trip\n") and "- [ ] passport" in text and "- [ ] socks" in text
    assert "Pack:" in text and "# Pack" not in text  # (the line after a heading is ordinary)
    assert "- [ ] Done" not in text and "\nDone" in text  # (Return on an empty item ended the checklist)
    last = editor.document().lastBlock()
    assert last.textList() is None and last.blockFormat().indent() == 0


def test_a_box_is_ticked_by_clicking_it_or_with_the_shortcut(qapp, data_dir):
    from PyQt6.QtCore import QPoint, Qt
    from PyQt6.QtGui import QTextCursor
    from PyQt6.QtTest import QTest
    from browser.notes import Marker, NoteEditor, new_note_url
    editor = NoteEditor(new_note_url())
    editor.resize(600, 400)
    editor.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)  # (laid out for real, but never on your screen)
    editor.show()
    _typed(editor, "[] milk")
    block = editor.document().firstBlock()
    assert block.blockFormat().marker() == Marker.Unchecked
    editor.toggle_checklist()  # ⇧⌘L on it
    assert editor.document().firstBlock().blockFormat().marker() == Marker.Checked
    start = editor.cursorRect(QTextCursor(editor.document().firstBlock()))
    box = QPoint(start.left() - 10, start.center().y())
    assert editor.box_at(box) is not None and editor.box_at(start.center() + QPoint(40, 0)) is None
    QTest.mouseClick(editor.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, box)
    assert editor.document().firstBlock().blockFormat().marker() == Marker.Unchecked
    assert "- [ ] milk" in editor.toMarkdown()
    editor.close()


def test_a_typed_bullet_starts_a_list_without_a_stray_space(qapp, data_dir):
    from browser.notes import NoteEditor, new_note_url
    editor = NoteEditor(new_note_url())
    _typed(editor, "* one\ntwo\n\nafter")
    first = editor.document().firstBlock()
    assert first.text() == "one" and first.textList() is not None
    assert first.next().text() == "two" and first.next().textList() is first.textList()
    assert editor.document().lastBlock().textList() is None  # (an empty item ends it)


def _kept(typed):
    """What's typed in a note, as its lines are after it's saved and opened again."""
    from PyQt6.QtGui import QTextDocument
    from browser.notes import load, to_markdown
    first, again = QTextDocument(typed), QTextDocument()
    saved = to_markdown(first)
    load(again, saved)
    assert to_markdown(again) == saved  # (and saving it once more changes nothing)
    return again.toPlainText()


def test_a_note_comes_back_as_it_was_typed(qapp):
    from PyQt6.QtGui import QTextDocument
    from browser.notes import load, to_markdown
    for typed in ("Use <b>bold</b> here\nand this line", "<!-- a\nb -->\nc", "a &amp; b\n&nbsp;\n<http://x.y> & <a@b.c>",
                  "one\n\n\ntwo", "def f():\n    return 1\nx", "~~x~~ *y* `z` _q_ snake_case __init__",
                  "> q\n+ x\n1) y\n12. z\n- w\n# v\n>>> u\n+1", "a | b\n--|--\n1 | 2", "---\n===\n***", "C:\\dir\\_x_ \\~",
                  "word " * 40 + "~~a~~ _b_ <i> end\nnext"):
        assert _kept(typed) == typed, typed
    first, again = QTextDocument("one\u2028two"), QTextDocument()
    load(again, to_markdown(first))
    assert again.toPlainText() == "one\ntwo"  # (⇧Return's line stays a line)
    assert _kept("said\n\n\n") == "said"


def test_a_notes_styles_lists_and_code_are_still_markdown(qapp):
    from PyQt6.QtGui import QTextDocument
    from browser.notes import load, to_markdown
    text = "# H\n\n- a\n- [x] b\n\n```\ncode_x ~~ y\n   z\n```\n**b** ~~s~~ _u_ *i* `c_d_`\n\n[t_x](http://a_b/_c_)\n\n"
    document = QTextDocument()
    load(document, text)
    assert to_markdown(document) == text


def test_a_note_opened_and_closed_untouched_isnt_written(qapp, data_dir):
    from browser.notes import NoteEditor, _path, new_note_url
    url = new_note_url()
    text = "a <b>c</b>\n\n\u00a0\n\nd_\n"
    _path(url).write_text(text, encoding="utf-8")
    editor = NoteEditor(url)
    assert editor.toPlainText() == "a <b>c</b>\n\nd_" and editor.document().documentMargin() == 48
    assert not editor.document().isUndoAvailable()
    editor.save()
    assert _path(url).read_text(encoding="utf-8") == text
