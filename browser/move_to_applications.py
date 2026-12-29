# Opened straight from the installer (Eclipse.dmg's window, without dragging it to Applications first), Eclipse
# works, but it can't update itself there, the disk can't be ejected while it's open, and it's gone from the Dock
# once the disk is. So it offers to move: it copies itself into Applications, opens that copy and ejects the disk.
#
# - Only a release (a signed app with everything inside), and only from a disk that can't be written to: one kept on
#   an external drive on purpose is left alone.
# - The copy is checked the way an update is (signed by the maker, notarized) before it's opened.
# - An older Eclipse in Applications is replaced the way an update replaces it (release_update.SWAP: put back if the
#   new one doesn't start); one that's as new, or newer, is just opened.

import os
import plistlib
import shutil
import subprocess
import threading
from pathlib import Path

from PyQt6.QtCore import QObject, QProcess, QTimer, pyqtSignal
from PyQt6.QtWidgets import QApplication

from . import brand, crash, macos, prompts, quitting, release_update, self_update, storage
from .errand import tell
from .features import Feature

OWED = "welcome_owed"  # (moved on a first launch, before its welcome: the copy in Applications shows it)
TITLE = f"Move {brand.NAME} to Applications"


def folders() -> list[Path]:
    """Where apps go: everyone's Applications, else (an account that can't change that) your own."""
    return [Path("/Applications"), Path.home() / "Applications"]


def is_ours(app: Path) -> bool:
    try:
        info = plistlib.loads((app / "Contents" / "Info.plist").read_bytes())
    except (OSError, plistlib.InvalidFileException):
        return False
    return info.get("CFBundleIdentifier") == macos.APP_BUNDLE_ID


def plan(bundle: Path, places: list[Path] | None = None) -> tuple[str, Path | None]:
    """What to do: ("open", the copy that's there already, as new as this one), ("replace", an older one),
    ("copy", where it goes), or ("none", None) with nowhere to put it."""
    places = folders() if places is None else places
    spots = [place / f"{brand.NAME}.app" for place in places]
    mine = release_update.build_of(bundle)
    for spot in spots:
        if is_ours(spot) and release_update.build_of(spot) >= mine:
            return "open", spot
    for spot in spots:
        if spot.exists():
            # (something else by that name is left alone)
            if is_ours(spot) and os.access(spot, os.W_OK) and os.access(spot.parent, os.W_OK):
                return "replace", spot
        elif os.access(spot.parent, os.W_OK) or (not spot.parent.exists() and os.access(spot.parent.parent, os.W_OK)):
            return "copy", spot
    return "none", None


def staging() -> Path:
    """Where the copy's made and checked (beside the updater's folder, which clears itself while this goes on)."""
    return release_update.work_dir().parent / "move"


def make_copy(bundle: Path, check=release_update.problem) -> tuple[Path | None, str]:
    """A checked copy of this app, ready to go in place: (it, "") or (None, why not)."""
    folder = staging()
    shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir(parents=True)
    copy = folder / f"{brand.NAME}.app"
    code, said = release_update._run("/usr/bin/ditto", str(bundle), str(copy))
    if not code:
        # Without the "downloaded" mark, which macOS would run it from a hidden read-only place for (and it'd ask this
        # again). You've said yes to opening this app already, and its signature and notarization are checked below.
        # (ditto's own --noqtn leaves the mark on)
        code, said = release_update._run("/usr/bin/xattr", "-dr", "com.apple.quarantine", str(copy))
    why = f"The copy didn't finish ({said.splitlines()[-1] if said else 'no detail'})." if code else check(copy, -1)
    if why:
        shutil.rmtree(folder, ignore_errors=True)
        return None, why
    return copy, ""


def installer_disk(bundle: Path) -> Path | None:
    """The mounted disk image this runs from, or None (a real disk is never ejected)."""
    try:
        done = subprocess.run(["/usr/bin/hdiutil", "info", "-plist"], capture_output=True, timeout=20)
        images = plistlib.loads(done.stdout).get("images", [])
    except (OSError, subprocess.TimeoutExpired, plistlib.InvalidFileException, ValueError):
        return None
    for image in images:
        for entity in image.get("system-entities", []):
            mount = entity.get("mount-point")
            if mount and mount != "/" and Path(mount) in bundle.parents:
                return Path(mount)
    return None


# Run by /bin/sh: $0 this process, $1 the disk. Ejected once Eclipse (and its page processes) have let go of it; never
# forced, so it stays if anything else is using it.
EJECT = ('while kill -0 "$0" 2>/dev/null; do sleep 0.2; done; i=0; '
         'while [ $i -lt 20 ] && [ -e "$1" ]; do /usr/bin/hdiutil detach "$1" -quiet && exit 0; sleep 1; i=$((i+1)); done')


class _Work(QObject):
    """The copying, done in the background, heard about on the main thread."""
    done = pyqtSignal(object, str, object)  # (the copy, why there's none, the disk to eject)


class MoveFeature(Feature):
    """The offer to move to Applications, when Eclipse was opened from its installer."""
    name = "move_to_applications"

    def __init__(self, window):
        super().__init__(window)
        self.bundle = None if storage.throwaway() else self_update.release_bundle()
        self.needed = self.bundle is not None and release_update.on_installer(self.bundle)
        self.asking = self.moving = False
        self._first_launch = False
        self._then = []
        self.work = _Work(window)
        self.work.done.connect(self._copied)
        if window.store.settings.pop(OWED, False) and not self.needed:
            window.store.is_new = True  # (the first launch goes on here)
            window.store.schedule_save()

    def ready(self):
        if self.needed:
            self.asking, self._first_launch = True, self.window.store.is_new
            QTimer.singleShot(400, self.ask)

    def after(self, then):
        """then() once the question's answered "not now"; at once if it isn't being asked; never if it's moving."""
        if self.asking or self.moving:
            self._then.append(then)
        else:
            then()

    def ask(self):
        if self.moving:
            return
        self.asking = True
        self.step, self.to = plan(self.bundle)
        why = f"{brand.NAME} is running from its installer. It can't update itself there, and the installer can't be ejected"
        if self.step == "none":
            page = prompts.tell(self.window, TITLE, f"{why}. Quit {brand.NAME}, then drag it onto the Applications folder.")
        else:
            text, action = {
                "open": (f"{why}. {brand.NAME} is already in Applications: open that one instead?", "Open It"),
                "replace": (f"{why}. Move it to Applications and reopen it from there? It replaces the older "
                            f"{brand.NAME} there; your tabs and settings stay as they are.", "Move and Reopen"),
                "copy": (f"{why}. Move it to Applications and reopen it from there?", "Move and Reopen"),
            }[self.step]
            page = prompts.confirm(self.window, TITLE, text, self.move, action=action)
        if page is None:
            self._answered()
        else:
            page.closed.connect(lambda *_: QTimer.singleShot(0, self._answered))  # (after its answer, if it was yes)

    def _answered(self):
        self.asking = False
        if not self.moving:
            self._first_launch = False  # (its welcome's shown here, then: not again in the copy moved later)
            waiting, self._then = self._then, []
            for then in waiting:
                then()

    def move(self):
        self.moving = True
        if self.step != "open":
            self.window.toast(f"Moving {brand.NAME} to Applications…")
        threading.Thread(target=self._work, daemon=True).start()

    def _work(self):
        try:
            copy, why = (None, "") if self.step == "open" else make_copy(self.bundle)
            disk = None if why else installer_disk(self.bundle)
        except Exception as error:  # (the disk filling up, say: otherwise "Moving…" for good)
            crash.log_exception(type(error), error, error.__traceback__)
            copy, why, disk = None, "The copy didn't finish.", None
        tell(self.work, lambda: self.work.done.emit(copy, why, disk))

    def _copied(self, copy, why, disk):
        if not why and self.step == "copy":
            try:
                self.to.parent.mkdir(exist_ok=True)
                os.rename(copy, self.to)
            except OSError as error:
                try:
                    if self.to.exists():
                        raise error
                    shutil.move(copy, self.to)  # (your Library on another disk)
                except OSError as still:
                    why = f"It couldn't be put in {self.to.parent} ({still.strerror or still})."
        if why:
            shutil.rmtree(staging(), ignore_errors=True)
            self.moving = False
            prompts.tell(self.window, f"Couldn't Move {brand.NAME}",
                         f"{why} You can quit {brand.NAME} and drag it onto the Applications folder.", warning=True)
            self._answered()
            return
        if self._first_launch:
            self.window.store.settings[OWED] = True
        self.window.store.save()
        pid = os.getpid()
        if self.step == "replace":
            release_update.work_dir().mkdir(parents=True, exist_ok=True)  # (where the older one's set aside)
            command = release_update.swap_command(self.to, copy, pid)
        else:
            command = self_update.relaunch_after(pid, ["/usr/bin/open", "-n", str(self.to)])
        self._start(command)
        if disk is not None:
            self._start(["/bin/sh", "-c", EJECT, str(pid), str(disk)])
        self._quit()

    def _start(self, command):
        QProcess.startDetached(command[0], command[1:], "/")  # (from "/": a shell in the disk would keep it busy)

    def _quit(self):
        quitting.expected()
        QApplication.instance().quit()

    def commands(self):
        return [(f"{TITLE}…", "ph.folder-open", self.ask)] if self.needed else []


FEATURE = MoveFeature
