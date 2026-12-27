# What Eclipse says and does on Linux where a Mac's words, or a Mac's way, would be wrong. (These run anywhere: the
# system's name is set; what needs a real Linux desktop is in tests/live/test_linux_words.py.)

import subprocess
import sys

import pytest

from browser import downloads, feedback, linux_system, memory, motion, power_saver, shortcuts


@pytest.fixture
def linux(monkeypatch):
    monkeypatch.setattr(sys, "platform", "linux")


def test_words(linux):
    t = shortcuts.for_here
    assert t("Show in Finder") == "Show in Files"
    assert t("get them back on another Mac") == "get them back on another computer"
    assert t("the PIN you set on your other Mac.") == "the PIN you set on your other computer."
    assert t("kept in the Keychain on this Mac") == "kept in the keyring on this computer"


@pytest.mark.parametrize("has, says", [("apt", "sudo apt install yt-dlp gh"), ("dnf", "sudo dnf install yt-dlp gh"),
                                       ("pacman", "sudo pacman -S yt-dlp github-cli")])
def test_installing_is_said_for_the_installer_there(linux, monkeypatch, has, says):
    monkeypatch.setattr(downloads.shutil, "which", lambda name: f"/usr/bin/{name}" if name == has else None)
    assert downloads.install_hint("yt-dlp", "gh") == says


def test_installing_with_no_installer_known(linux, monkeypatch):
    monkeypatch.setattr(downloads.shutil, "which", lambda name: None)
    assert "brew" not in downloads.install_hint("gh") and "gh" in downloads.install_hint("gh")


def test_installing_on_the_others_is_as_it_was(monkeypatch):
    monkeypatch.setattr(sys, "platform", "darwin")
    assert downloads.install_hint("yt-dlp", "ffmpeg") == "brew install yt-dlp ffmpeg"
    monkeypatch.setattr(sys, "platform", "win32")
    assert downloads.install_hint("gh") == "winget install GitHub.cli"


def test_a_report_names_the_system(linux, monkeypatch):
    monkeypatch.setattr(feedback.platform, "freedesktop_os_release", lambda: {"PRETTY_NAME": "Ubuntu 26.04.1 LTS"},
                        raising=False)
    monkeypatch.setenv("XDG_CURRENT_DESKTOP", "ubuntu:GNOME")
    assert feedback.system().startswith("Ubuntu 26.04.1 LTS (GNOME") and "macOS" not in feedback.system()


def _meminfo(tmp_path, available):
    path = tmp_path / "meminfo"
    path.write_text(f"MemTotal:       1000 kB\nMemFree:          20 kB\nMemAvailable:    {available} kB\nHugePages_Total:   0\n")
    return path


def test_memory_in_use_doesnt_count_caches(tmp_path):
    assert memory._linux_used(_meminfo(tmp_path, 600)) == pytest.approx(40)
    assert memory._linux_used(tmp_path / "missing") == 0


@pytest.mark.parametrize("used, level", [(40, memory.NORMAL), (86, memory.LOW), (95, memory.CRITICAL)])
def test_memory_running_short(linux, monkeypatch, used, level):
    monkeypatch.setattr(memory, "_linux_used", lambda: used)
    assert memory.pressure() == level


@pytest.mark.parametrize("said, off", [("false\n", True), ("true\n", False), ("", False)])
def test_reduce_animation(linux, monkeypatch, said, off):
    monkeypatch.setattr(motion.subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, 0, said, ""))
    assert motion._reduce_motion() is off


def test_reduce_animation_without_gnome(linux, monkeypatch):
    def missing(*a, **k):
        raise FileNotFoundError
    monkeypatch.setattr(motion.subprocess, "run", missing)
    assert motion._reduce_motion() is False


def test_power_saver(linux, monkeypatch):
    monkeypatch.setattr(linux_system, "power_mode", lambda: "power-saver")
    assert power_saver.known() and power_saver.system_saving()
    monkeypatch.setattr(linux_system, "power_mode", lambda: "balanced")
    assert power_saver.known() and not power_saver.system_saving()
    monkeypatch.setattr(linux_system, "power_mode", lambda: None)
    assert not power_saver.known()


def test_a_file_shows_in_its_folder_even_with_no_files_app_answering(linux, monkeypatch, tmp_path):
    ran = []
    monkeypatch.setattr(downloads.QProcess, "startDetached", lambda *a: ran.append(a))
    monkeypatch.setattr(linux_system, "show_file", lambda path, otherwise: otherwise())
    downloads.reveal_in_finder(str(tmp_path / "a.txt"))
    monkeypatch.setattr(linux_system, "show_file", lambda path, otherwise: None)
    downloads.reveal_in_finder(str(tmp_path / "a.txt"))
    assert ran == [("xdg-open", [str(tmp_path)])]


def test_scroll_bars_leave_a_choice_already_made(linux, monkeypatch):
    monkeypatch.setenv("QTWEBENGINE_CHROMIUM_FLAGS", "--no-sandbox")
    linux_system.slim_scroll_bars()
    linux_system.slim_scroll_bars()
    import os
    assert os.environ["QTWEBENGINE_CHROMIUM_FLAGS"] == "--no-sandbox --enable-features=FluentOverlayScrollbar"


# --- Its own questions (linux_box.py) ---------------------------------------------------------------------

@pytest.fixture
def pressing(monkeypatch):
    """Press a button (or Esc, None) of the next question; what it showed is kept."""
    from browser import linux_box
    monkeypatch.setattr(linux_box, "ours", True)
    seen = {}

    def press(label, typed=None):
        def answered(box):
            seen["buttons"] = [b.text() for b in box.buttons]
            seen["return"] = next(b.text() for b in box.buttons if b.isDefault())
            if typed is not None:
                box.field.setText(typed)
            if label is None:
                box.reject()
            else:
                next(b for b in box.buttons if b.text() == label).click()
            return 0
        monkeypatch.setattr(linux_box.Box, "exec", answered)
        return seen
    return press


def test_a_question_has_its_own_words_for_yes(pressing, qapp):
    from browser import prompts
    said = []
    seen = pressing("Delete")
    prompts.confirm(None, "Delete Folder", "Delete it?", lambda: said.append(1), action="Delete", destructive=True)
    assert said == [1] and seen["buttons"] == ["Delete", "Cancel"]
    assert seen["return"] == "Cancel"  # (nothing's deleted by a Return meant for the page)
    for label in ("Cancel", None):
        pressing(label)
        prompts.confirm(None, "Delete Folder", "Delete it?", lambda: said.append(2), action="Delete")
    assert said == [1]


def test_text_typed(pressing, qapp):
    from browser import prompts
    said = []
    pressing("Save", "Recipes")
    prompts.ask_text(None, "Rename", "Name:", said.append, text="Old", action="Save")
    pressing(None, "Never")
    prompts.ask_text(None, "Rename", "Name:", said.append, action="Save")
    assert said == ["Recipes"]


def test_a_choice(pressing, qapp):
    from browser import prompts
    said = []
    for label in ("Add It", "Replace Mine", "Cancel"):
        pressing(label)
        prompts.choose(None, "Open", "Open it?", ["Add It", "Replace Mine"], said.append,
                       on_cancel=lambda: said.append("no"))
    assert said == [0, 1, "no"]


def test_a_question_that_cant_wait(pressing, qapp):
    from browser import prompts
    seen = pressing("Allow")
    assert prompts.confirm_now(None, "Downloads", "Let it?", action="Allow") is True and seen["return"] == "Cancel"
    pressing(None)
    assert prompts.confirm_now(None, "Downloads", "Let it?", action="Allow") is False


def test_a_note(pressing, qapp):
    from browser import prompts
    said = []
    seen = pressing("OK")
    prompts.tell(None, "Recover", "That isn't it.", on_done=lambda: said.append(1))
    assert said == [1] and seen["buttons"] == ["OK"]


def test_a_forms_buttons_have_no_icons_and_its_main_one_stands_out(qapp):
    from PyQt6.QtWidgets import QDialog, QDialogButtonBox
    from browser import linux_box
    dialog = QDialog()
    box = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel, dialog)
    save = box.button(QDialogButtonBox.StandardButton.Save)
    save.setIcon(dialog.style().standardIcon(dialog.style().StandardPixmap.SP_DialogSaveButton))
    linux_box.dress(dialog)
    assert save.icon().isNull() and save.objectName() == "Primary" and dialog.property("panel")
    assert box.button(QDialogButtonBox.StandardButton.Cancel).objectName() == ""
    copy = box.addButton("&Copy && Close", QDialogButtonBox.ButtonRole.ActionRole)
    linux_box.dress_buttons(box)
    assert copy.text() == "Copy && Close"  # (no letter underlined; a real "&" stays)


def test_a_copy_there_takes_githubs_releases_and_a_checkout_pulls(monkeypatch, tmp_path):
    from browser import linux_update, self_update
    monkeypatch.setattr(self_update, "REPO", tmp_path)
    monkeypatch.setattr(self_update, "release_bundle", lambda: None)
    monkeypatch.setattr(self_update.sys, "platform", "linux")
    monkeypatch.setattr(linux_update, "inspect", lambda home: {"state": "current", "asked": home})
    assert self_update.from_releases() == (linux_update, tmp_path) and self_update.inspect()["asked"] == tmp_path
    (tmp_path / "run-linux.sh").write_text("")
    assert self_update.relaunch_command() == [str(tmp_path / "run-linux.sh")]
    (tmp_path / ".git").mkdir()
    assert self_update.from_releases() is None
