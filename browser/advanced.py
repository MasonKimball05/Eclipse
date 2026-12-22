# Settings → Advanced: things most people never need to change, and what they do. Taps on the trackpad, a question
# before the last tab closes or Eclipse quits, starting afresh each time, who answers a question typed in the address
# bar, a sound when an answer's in, and your tabs as a file any browser reads.

import sys
import time
from pathlib import Path

from PyQt6.QtCore import QEvent, QObject, QStandardPaths, QTimer
from PyQt6.QtWidgets import QApplication, QCheckBox, QFileDialog, QLabel, QPushButton

from . import brand, macos, prompts, quitting
from .features import Feature
from .models import TODAY, walk_tabs

HAPTICS, WARN_LAST, WARN_QUIT = "haptics", "warn_last_tab", "warn_quit"
QUIT_TABS = "quit_tabs"  # "keep", or "archive": Today's tabs go to the archive when you quit
QUESTIONS = "questions_go_to"  # "claude", or "search"
ANSWER_SOUND = "answer_sound"
AFRESH = "start_afresh"  # (set as Eclipse goes, done as it next opens: a quit that's called off loses nothing)


class _Quit(QObject):
    """You asked to quit (⌘Q, the menu, the Dock)."""

    def __init__(self, feature):
        super().__init__(feature.window)
        self.feature = feature
        self.asking = False

    def eventFilter(self, obj, event):
        if event.type() != QEvent.Type.Quit or obj is not QApplication.instance():
            return False
        if quitting.own():
            self.feature.yours = False  # (nor one of yours from before, that was called off)
            return False
        settings = self.feature.window.store.settings
        # (asked already, and ⌘Q again: you mean it. macOS shutting down or logging out is never held up)
        if settings.get(WARN_QUIT, False) and not self.asking and not macos.system_is_quitting():
            self.asking = True
            event.ignore()
            QTimer.singleShot(0, lambda: self.ask())
            return True
        self.feature.leaving()
        return False

    def ask(self):
        window = self.feature.window
        if window.isHidden() or window.isMinimized():
            window.bring_to_front()
        open_tabs = sum(1 for t in window.store.all_tabs() if t.view is not None)
        text = f"{open_tabs} tab{'s are' if open_tabs != 1 else ' is'} open. " if open_tabs else ""
        text += ("Today's tabs go to the archive." if window.store.settings.get(QUIT_TABS) == "archive"
                 else "They'll be here when you open it again." if open_tabs else "")
        prompts.choose(window, f"Quit {brand.NAME}", f"Quit {brand.NAME}?", ["Quit"], lambda _index: self.leave(),
                       detail=text.strip())
        QTimer.singleShot(8000, self._over)  # (not asked for good: a later ⌘Q asks again)

    def _over(self):
        self.asking = False

    def leave(self):
        self.feature.leaving()
        quitting.quit_now()


class AdvancedFeature(Feature):
    name = "advanced"
    yours = False  # (you're quitting it, not an update restarting it)

    def __init__(self, window):
        super().__init__(window)
        if window.store.settings.pop(AFRESH, False) and window.store.settings.get(QUIT_TABS) == "archive":
            self.archive_today()  # (before anything's opened: none of them loads first)
        self.quit = _Quit(self)
        QApplication.instance().installEventFilter(self.quit)

    def shutdown(self):
        store, app = self.window.store, QApplication.instance()
        if self.yours and store.settings.get(QUIT_TABS) == "archive":
            store.settings[AFRESH] = True
            store.save()
        if app is not None:
            app.removeEventFilter(self.quit)

    # --- What they do -------------------------------------------------------------------------------------

    def archive_today(self):
        store = self.window.store
        for space in store.spaces:
            for tab in list(walk_tabs(space.today)):
                store.remove_from_split(tab)
                store.archive_tab(tab, space)

    def leaving(self):
        """You're quitting (a window can still refuse: nothing's kept about it till Eclipse goes, in shutdown)."""
        self.yours = True

    def tap(self):
        """A tap under your fingers, on a trackpad that has them."""
        if self.window.store.settings.get(HAPTICS, True):
            macos.haptic()

    def hold_close(self, tab, sure):
        """You're closing `tab`: True if it's asked about first (sure() closes it)."""
        store = self.window.store
        if not store.settings.get(WARN_LAST, False):
            return None
        kind, space = store.locate(tab) or (None, None)
        if kind != TODAY or sum(1 for _ in walk_tabs(space.today)) != 1:
            return None
        prompts.choose(self.window, "Close Tab", "Close the last tab?", ["Close Tab"], lambda _index: sure(),
                       detail=f"It's the only one open today in {space.name}.")
        return True

    def answered(self):
        if self.window.store.settings.get(ANSWER_SOUND, False):
            macos.play_sound("Pop")

    def export(self):
        folder = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DocumentsLocation)
        path, _ = QFileDialog.getSaveFileName(self.window, "Export Spaces and Tabs",
                                              f"{folder}/{time.strftime(f'{brand.NAME} Tabs %Y-%m-%d.html')}",
                                              "Bookmarks (*.html)")
        if path:
            self.export_to(Path(path))

    def export_to(self, path: Path):
        from .tab_export import bookmarks_html
        text, count = bookmarks_html(self.window.store)
        try:
            path.write_text(text, encoding="utf-8")
        except OSError as error:
            prompts.tell(self.window, "Couldn't Export", str(error), warning=True)
            return
        self.window.toast(f"Exported {count} tab{'' if count == 1 else 's'} to {path.name}")

    # --- Its page ------------------------------------------------------------------------------------------

    def settings_pages(self):
        return [("advanced", "ph.sliders-horizontal", "Advanced", self.page, None)]

    def page(self, settings):
        from .settings import _combo
        kept = self.window.store.settings

        def switch(key, title, hint, usual=False, mac=False):
            box = QCheckBox()
            box.setChecked(bool(kept.get(key, usual)))
            box.toggled.connect(lambda on: settings._setting(key, on))
            settings._mirror(box, lambda: bool(kept.get(key, usual)))
            row = settings._row(title, hint, box)
            if mac and sys.platform != "darwin":
                row.hide()
            return row

        def menu(key, title, hint, options):
            box = _combo(options, kept.get(key, options[0][0]))
            box.currentIndexChanged.connect(lambda _i: settings._setting(key, box.currentData()))
            settings._mirror(box, lambda: kept.get(key, options[0][0]))
            return settings._row(title, hint, box)

        def heading(text):
            label = QLabel(text)
            label.setObjectName("EditorSection")
            return label
        export = QPushButton("Export…")
        export.clicked.connect(self.export)
        updates = self.window.feature("self_update")
        parts = []
        if updates is not None and updates.release:  # (a checkout's updates are pulled, not downloaded)
            parts.append(settings._card([settings._updates_on_quit_row()]))
        parts += [
            heading("Tabs"),
            settings._card([
                switch(HAPTICS, "Haptic feedback", "A light tap from the trackpad as a tab drops into place, you reach "
                       "another Space, or a swipe has gone far enough to go back.", usual=True, mac=True),
                switch(WARN_LAST, "Ask before closing the last tab", "When it's the only one open today in its Space."),
                settings._row("Export Spaces, folders and tabs", "A bookmarks file any browser can import. For "
                              "everything else, use Backup in General.", export)])]
        if self.window.feature("claude") is not None:
            parts += [
                heading("Asking"),
                settings._card([
                    menu(QUESTIONS, "Questions in the address bar", "What Return does when you type one. The other is a "
                         "row below.", [("claude", "Ask Claude"), ("search", "Search")]),
                    switch(ANSWER_SOUND, "Sound when an answer is ready", "In Ask About This Page.", mac=True)])]
        parts += [
            heading(f"Quitting {brand.NAME}"),
            settings._card([
                switch(WARN_QUIT, "Ask before quitting", "For a ⌘Q you didn't mean. Press it twice to quit anyway."),
                menu(QUIT_TABS, "When you quit", "Pinned tabs and Favorites always stay.",
                     [("keep", "Keep Today's Tabs"), ("archive", "Archive Today's Tabs")])])]
        return settings._stack(*parts)


FEATURE = AdvancedFeature
