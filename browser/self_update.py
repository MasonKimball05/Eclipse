# Keeping the browser itself up to date.
#
# The app runs straight from its git checkout (the .app is a launcher pointing at it), so an
# update is a fast-forward to the branch it tracks on GitHub: once a day it fetches, and if there are
# new commits it offers Update & Restart, which pulls them, installs any new requirements, and
# relaunches.
#
# It never touches your own work: a checkout with uncommitted changes, local commits that aren't
# pushed, or no upstream branch is left alone (a check from Settings says why).
#
# The release app (everything inside it, signed) has no checkout: it updates from GitHub's releases
# instead, through release_update.py, with the same offer. So does a copy on Linux with no checkout, through
# linux_update.py.

import hashlib
import os
import plistlib
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

from PyQt6 import sip
from PyQt6.QtCore import QObject, QProcess, QTimer, pyqtSignal
from PyQt6.QtWidgets import QApplication

from . import brand, crash, linux_update, prompts, quitting, release_update, storage, verified
from .errand import tell
from .features import Feature

REPO = Path(__file__).resolve().parents[1]
# The virtualenv run.sh (or run-linux.sh, or run.ps1 on Windows) makes
VENV = (Path(os.environ.get("LOCALAPPDATA", Path.home())) / "Eclipse Build" / "venv" if sys.platform == "win32"
        else REPO / ".venv" if sys.platform == "linux"
        else Path.home() / "Library" / "Application Support" / "Eclipse Build" / "venv")


def venv_python() -> Path:
    return VENV / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
CHECK_EVERY_SECONDS = 6 * 3600  # (and once soon after it opens, if the last look was longer ago than that)
FIRST_CHECK_MS = 20_000
ON_QUIT = "app_updates_on_quit"  # (new versions download by themselves, and go in as you quit)
GIT_TIMEOUT = 60


def _git(*args, timeout=GIT_TIMEOUT) -> tuple[int, str]:
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GIT_OPTIONAL_LOCKS": "0", "LC_ALL": "C"}
    try:
        done = subprocess.run(["git", "-C", str(REPO), *args], capture_output=True, text=True, timeout=timeout,
                              env=env, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired) as error:
        return 1, str(error)
    return done.returncode, (done.stdout or done.stderr).strip()


def release_bundle() -> Path | None:
    """The release app this runs from (no checkout around it), or None."""
    return None if (REPO / ".git").exists() else verified.app_bundle(REPO)


def from_releases():
    """What a copy that takes GitHub's releases does it with, and where it is: (release_update, the app), or on Linux
    (linux_update, its folder). None for a checkout, which pulls instead."""
    if (bundle := release_bundle()) is not None:
        return release_update, bundle
    if sys.platform == "linux" and not (REPO / ".git").exists():
        return linux_update, REPO
    return None


def inspect(fetch=True) -> dict:
    """Where this checkout stands: {"state": …, "behind": n, "subjects": […], "reason": …}.
    state: "current", "available", "blocked" (an update exists but can't be applied) or "unavailable"."""
    if (takes := from_releases()) is not None:
        how, where = takes
        return how.inspect(where) if fetch else {"state": "current", "behind": 0}
    if not (REPO / ".git").exists():
        return {"state": "unavailable", "reason": f"{brand.NAME} isn't running from a git checkout."}
    code, upstream = _git("rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{u}")
    if code != 0:
        code, branch = _git("rev-parse", "--abbrev-ref", "HEAD")
        return {"state": "unavailable", "reason": f"The branch “{branch}” doesn't track one on GitHub."}
    if fetch:
        code, out = _git("fetch", "--quiet", upstream.split("/", 1)[0])
        if code != 0:
            return {"state": "unavailable", "reason": "Couldn't reach GitHub" + (": " + out.splitlines()[-1] if out else "")}
    code, count = _git("rev-list", "--count", "HEAD..@{u}")
    behind = int(count) if code == 0 and count.isdigit() else 0
    if not behind:
        return {"state": "current", "behind": 0}
    _code, log = _git("log", "--format=%s", "-n", "8", "HEAD..@{u}")
    result = {"behind": behind, "subjects": log.splitlines(), "upstream": upstream}
    _code, dirty = _git("status", "--porcelain", "--untracked-files=no")
    ahead_code, _ = _git("merge-base", "--is-ancestor", "HEAD", "@{u}")
    if dirty:
        return {**result, "state": "blocked", "reason": "This checkout has changes that aren't committed."}
    if ahead_code != 0:
        return {**result, "state": "blocked", "reason": "This checkout has commits that aren't on GitHub."}
    return {**result, "state": "available"}


def apply_update() -> tuple[bool, str]:
    """Fast-forward to the upstream branch; reinstall requirements if they changed."""
    _code, before = _git("rev-parse", "HEAD")
    code, out = _git("merge", "--ff-only", "@{u}")
    if code != 0:
        return False, out
    code, changed = _git("diff", "--name-only", before, "HEAD")
    if "requirements.txt" in changed.splitlines():
        python = venv_python()
        if not python.exists():
            return True, "Updated. New requirements: run ./run.sh once to install them."
        try:
            done = subprocess.run([str(python), "-m", "pip", "install", "--quiet", "--disable-pip-version-check",
                                   "-r", str(REPO / "requirements.txt")], capture_output=True, text=True)
            failed = done.returncode != 0
        except OSError:
            failed = True
        if failed:
            # Without what the new code needs, it doesn't open (restarted into, from the Dock, nothing put it right):
            # back to where it was, and said
            _git("reset", "--keep", before)
            return False, "Installing the update's new requirements failed (are you online?): try again in a while."
        # The hash run.sh compares, so it doesn't install them all over again
        (VENV / ".requirements-hash").write_text(
            hashlib.sha1((REPO / "requirements.txt").read_bytes()).hexdigest() + "\n")
    precompile()
    return True, "Updated"


def precompile():
    """Compile any changed code now, so the next launch doesn't spend a couple of seconds doing it
    (Python compiles what's changed the first time it runs it). Quick when nothing has changed."""
    import compileall
    if not (REPO / ".git").exists():
        return  # (a release app: compiled ahead, and sealed by its signature, so nothing's written into it)
    try:
        compileall.compile_dir(str(REPO / "browser"), quiet=2)
    except Exception:  # (never worth failing an update or a quit over)
        pass


def this_version() -> str:
    """What's running, for Settings: a release's version and build, or the commit a checkout is on."""
    if (bundle := release_bundle()) is not None:
        try:
            info = plistlib.loads((bundle / "Contents" / "Info.plist").read_bytes())
        except (OSError, plistlib.InvalidFileException):
            info = {}
        return f"{brand.NAME} {info.get('CFBundleShortVersionString', '?')} (build {info.get('CFBundleVersion', '?')})"
    if (installed := installed_build()) is not None:
        return installed
    code, out = _git("log", "-1", "--format=%h (%cd)", "--date=format:%b %-d", timeout=5)
    return f"From source, commit {out}" if code == 0 and out else "From source"


def installed_build() -> str | None:
    """Which build a copy from the Windows installer is ("Eclipse for Windows, build 412 (1a2b3c4)"); None
    otherwise. (tools/release_windows.py writes it.)"""
    try:
        return (REPO / "BUILD").read_text(encoding="utf-8").strip() or None
    except OSError:
        return None


def relaunch_command() -> list[str]:
    """How to start this app again: the .app bundle if we're in one, else main.py."""
    exe = Path(sys.executable).resolve()
    bundle = next((p for p in exe.parents if p.suffix == ".app"), None)
    if bundle is not None:
        return ["/usr/bin/open", "-n", str(bundle)]
    from .windows_system import installed_exe
    if (installed := installed_exe()) is not None:
        return [str(installed)]  # (it runs main.py itself)
    if sys.platform == "linux" and (REPO / "run-linux.sh").is_file():
        return [str(REPO / "run-linux.sh")]  # (which sees to what it needs first)
    return [sys.executable, str(REPO / "main.py")]


def relaunch_after(pid: int, command: list[str]) -> list[str]:
    """What starts `command` once process `pid` (this one: it holds the single-instance socket, so a copy started
    sooner would hand its links over and quit) has gone. A shell's loop on a Mac; PowerShell on Windows, which has no
    /bin/sh: Wait-Process, then Start-Process with the arguments quoted as Windows reads a command line."""
    if sys.platform != "win32":
        script = 'while kill -0 "$0" 2>/dev/null; do sleep 0.2; done; exec "$@"'
        return ["/bin/sh", "-c", script, str(pid), *command]
    quote = lambda text: "'" + text.replace("'", "''") + "'"  # (PowerShell's literal string: '' is a quote)
    script = (f"Wait-Process -Id {int(pid)} -ErrorAction SilentlyContinue; "
              f"Start-Process -FilePath {quote(command[0])} -WorkingDirectory {quote(str(REPO))}"
              + (f" -ArgumentList {quote(subprocess.list2cmdline(command[1:]))}" if command[1:] else ""))
    shell = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"
    return [str(shell), "-NoProfile", "-NonInteractive", "-WindowStyle", "Hidden", "-Command", script]


class SelfUpdater(QObject):
    checked = pyqtSignal(dict)
    applied = pyqtSignal(bool, str)
    prepared = pyqtSignal(object, object, str)  # (a release's download, then the checked app or None, and why)
    status_changed = pyqtSignal()  # (status: for Settings' Updates row)

    def __init__(self, browser):
        super().__init__(browser)
        self.browser = browser
        self._busy = False
        self._manual = False
        self._found = {}
        self._staged = None  # (a release: the checked new copy, swapped in after quitting)
        self.window = None  # (the update window, while it's open)
        self.checked.connect(self._checked)
        self.applied.connect(self._applied)
        self.status = {"state": "idle"}  # (idle, checking, then what inspect found; downloading; failed)
        self.prepared.connect(self._prepared)
        self.download = None  # (a release coming down: release_update.Download)
        self._stopped = None  # (one that failed: the next carries on from what it got)
        self._staged_for = {}  # (the version that's downloaded, checked, and waiting to go in)
        self.on_quit = False  # (what's downloading goes in as you quit, rather than restarting into it)
        self._quiet = False  # (nobody asked for this one just now: a problem's only said in Settings)
        self._watch = QTimer(self, interval=1000, timeout=self._show_download)
        self._timer = QTimer(self, interval=3600 * 1000, timeout=self._maybe_check)
        self._timer.start()
        QTimer.singleShot(FIRST_CHECK_MS, self._maybe_check)

    @property
    def settings(self):
        return self.browser.store.settings

    def _maybe_check(self):
        if not self.settings.get("app_updates", True) or storage.throwaway():
            return  # a throwaway profile (tests, --fresh) never updates the checkout
        if time.time() - self.settings.get("app_update_checked_at", 0) >= CHECK_EVERY_SECONDS:
            self.check()

    def _set_status(self, status):
        self.status = status
        self.status_changed.emit()

    def check(self, manual=False):
        if self._busy or getattr(self, "_preparing", False):
            return  # (nor while an update's coming down: its status would be lost, and a second could start)
        self._busy, self._manual = True, manual
        self._set_status({"state": "checking"})
        self.settings["app_update_checked_at"] = time.time()
        self.browser.store.schedule_save()
        if manual:
            self.browser.toast("Checking for updates…")
        threading.Thread(target=self._inspect, daemon=True).start()

    def _inspect(self):
        try:
            result = inspect()
        except Exception as error:  # (whatever went wrong, the check ends: otherwise no check ever ran again)
            crash.log_exception(type(error), error, error.__traceback__)
            result = {"state": "failed", "reason": "Couldn't check for updates"}
        tell(self, lambda: self.checked.emit(result))

    def _checked(self, result):
        self._busy = False
        if getattr(self, "_preparing", False):
            return  # (an update started coming down while this looked: what it is isn't changed under it)
        state = result.get("state")
        if self._staged is not None and not (state == "available" and
                                             result.get("build", 0) > self._staged_for.get("build", 0)):
            self._show_ready(toast=self._manual)  # (offline, or nothing newer than what's waiting to go in)
            return
        self._found = result if state in ("available", "blocked") else {}
        self._set_status(result)
        if state == "available" and "build" in result and not self._manual and self.settings.get(ON_QUIT):
            from .update_window import SKIP_SETTING
            if result["build"] != self.settings.get(SKIP_SETTING):
                self.fetch_for_quit(result, quiet=True)
        elif state == "available":
            self._offer(result)
        elif self._manual:
            if state == "current":
                self.browser.toast(f"{brand.NAME} is up to date")
            elif state == "blocked" and "build" in result:  # (a release this account can't replace)
                prompts.tell(self.browser, "Update Available",
                             f"{result.get('version', 'A new version')} is ready, but it can't be "
                             f"installed: {result['reason']}")
            elif state == "blocked":
                prompts.tell(self.browser, "Update Available",
                             f"There {'is' if result['behind'] == 1 else 'are'} {result['behind']} new "
                             f"commit{'s' if result['behind'] != 1 else ''} on {result['upstream']}, "
                             f"but it can't update itself: {result['reason']}\n\nPull it yourself "
                             f"(git pull) when you're ready.")
            else:
                self.browser.toast(result.get("reason") or "Couldn't check for updates")

    def _offer(self, result):
        """The update window (one at a time). A version you skipped isn't offered again by itself."""
        from .update_window import SKIP_SETTING, window_for
        self._found = result
        if not self._manual and result.get("build") and result.get("build") == self.settings.get(SKIP_SETTING):
            return
        if self.window is not None and not sip.isdeleted(self.window):
            self.window.raise_()
            self.window.activateWindow()
            return
        self.window = window_for(self, result, this_version())
        self.window.show()
        self.window.raise_()

    def update_and_restart(self, found=None):
        """Install `found`, the update the window shows (or the last one found). Read from the last check instead,
        a check since (hourly, or one that failed offline) changed what was installed, or found nothing to."""
        found = found or self._found or self._staged_for
        if self.status.get("state") == "failed" and self.status.get("on_quit"):
            self.fetch_for_quit(found)  # (Try Again, of one that was to wait until you quit)
            return
        if self._staged is not None and found.get("build") == self._staged_for.get("build"):
            self._restart()  # (downloaded already, waiting for a quit)
            return
        self.browser.toast(f"Updating {brand.NAME}…")
        self._start(found)

    def fetch_for_quit(self, found=None, quiet=False):
        """Download a release and go on as you are: it's put in place when you quit."""
        self._start(found or self._found, on_quit=True, quiet=quiet)

    def _start(self, found, on_quit=False, quiet=False):
        if getattr(self, "_preparing", False):
            return  # (already on its way: a second click, or Settings' button as well as the window's)
        self.on_quit, self._quiet = on_quit, quiet
        self._preparing = True
        if (takes := from_releases()) is not None and "build" in found:
            how, where = takes
            self._found = found
            self.download = download = (release_update.start(found, self._stopped) if how is release_update else
                                        linux_update.start(found, self._stopped, where))
            self._stopped = None
            self._show_download()
            self._watch.start()
            threading.Thread(target=lambda: self._prepare(how, where, download), daemon=True).start()  # (a few hundred MB)
            return
        threading.Thread(target=self._apply_checkout, daemon=True).start()  # pip can be slow

    def _show_download(self):
        """How the download's going, once a second: its speed, what's left, and why when it's slow or stopped."""
        if self.download is None:
            self._watch.stop()
            return
        status = {**self.download.found, "state": "downloading", "on_quit": self.on_quit, "paused": self.download.paused,
                  "can_pause": self.download.can_pause, **self.download.view()}
        if status != self.status:
            self._set_status(status)

    def pause(self, on=None):
        """Pause the download, or carry on with it (None: whichever it isn't)."""
        if self.download is not None and self.download.can_pause:
            self.download.pause(not self.download.paused if on is None else on)
            self._show_download()

    def _show_ready(self, toast=False):
        self._set_status({**self._staged_for, "state": "ready"})
        if toast:
            self.browser.toast(f"{self._staged_for.get('version', 'The new version')} is ready: it goes in when you "
                               "quit", self._restart, "Restart Now")

    def install_on_quit(self):
        """Quitting: what's waiting goes in once this process has gone, and nothing's opened."""
        takes, app = from_releases(), self._staged
        if takes is None or app is None:
            return
        self._staged = None
        how, where = takes
        swap = how.swap_command(where, app, os.getpid(), opening=False)
        QProcess.startDetached(swap[0], swap[1:])

    def cancel(self):
        """Stop a release's download: at once here, whatever its thread's waiting for (it deletes what it got)."""
        if self.download is None:
            return
        found = self.download.found
        self.download.cancel()
        self._download_over()
        self._set_status({**found, "state": "available", "canceled": True})

    def discard(self):
        """An update that's downloaded and waiting isn't wanted after all."""
        app, self._staged = self._staged, None
        if app is not None:
            threading.Thread(target=lambda: shutil.rmtree(app.parent, ignore_errors=True), daemon=True).start()
            self._set_status({**self._staged_for, "state": "available"})

    def _download_over(self):
        self.download, self._preparing = None, False
        self._watch.stop()

    def _apply_checkout(self):
        try:
            how = apply_update()
        except Exception as error:
            crash.log_exception(type(error), error, error.__traceback__)
            how = False, "The update didn't finish: try again, or pull it yourself (git pull)"
        tell(self, lambda: self.applied.emit(*how))

    def _prepare(self, how, where, download):
        try:
            app, why = how.prepare(download, where)
        except Exception as error:  # (an unpacking problem, say: otherwise "downloading" for good, and no check)
            crash.log_exception(type(error), error, error.__traceback__)
            app, why = None, "The update couldn't be unpacked: try again in a while"
        tell(self, lambda: self.prepared.emit(download, app, why))

    def _prepared(self, download, app, why):
        if download is not self.download:  # (canceled just as it finished: never swapped in)
            if app is not None:
                threading.Thread(target=lambda: shutil.rmtree(app.parent, ignore_errors=True), daemon=True).start()
            return
        self._download_over()
        if app is None:  # (one that was waiting already still is)
            self._stopped = download
        else:
            before, self._staged, self._staged_for = self._staged, app, download.found
            if before is not None:
                threading.Thread(target=lambda: shutil.rmtree(before.parent, ignore_errors=True), daemon=True).start()
            if self.on_quit:
                self._show_ready(toast=True)
                return
        self._applied(app is not None, why or "Updated")

    def _applied(self, ok, message):
        self._preparing = False
        if not ok:
            self._set_status({**self._found, "state": "failed", "reason": message, "on_quit": self.on_quit})
            if not self._quiet and (self.window is None or sip.isdeleted(self.window)):  # (the window says so itself)
                prompts.tell(self.browser, "Couldn't Update", message, warning=True)
            return
        if message != "Updated":  # (something to read first: Eclipse restarts once it's put away)
            prompts.tell(self.browser, "Updated", message, on_done=self._restart)
            return
        self._restart()

    def _restart(self):
        self.browser.store.save()
        if (takes := from_releases()) is not None and self._staged is not None:
            how, where = takes
            swap = how.swap_command(where, self._staged, os.getpid())
            self._staged = None  # (this is what puts it in, not install_on_quit as well)
            QProcess.startDetached(swap[0], swap[1:])
            quitting.expected()
            QApplication.instance().quit()
            return
        relaunch = relaunch_after(os.getpid(), relaunch_command())
        QProcess.startDetached(relaunch[0], relaunch[1:])
        quitting.expected()
        QApplication.instance().quit()


class UpdatesFeature(Feature):
    """Updates from GitHub: the daily look, Check Now in Settings, and the ⌘T command."""
    name = "self_update"

    def __init__(self, window):
        super().__init__(window)
        self.updater = SelfUpdater(window)
        takes = from_releases()
        self.release = takes is not None  # (a checkout's updates are pulled, not downloaded)
        if takes is not None and not storage.throwaway():
            started = release_update.mark_started if takes[0] is release_update else lambda: linux_update.mark_started(takes[1])
            # Started: said so after a few seconds (an update's swap is waiting to hear it, or puts the old copy
            # back), and what the last update left (the old copy) cleared a while after that, not at once
            QTimer.singleShot(5_000, started)
            QTimer.singleShot(120_000, self._tidy)

    def _tidy(self):
        """What the last update left, cleared: not while an update's coming down into the same folder (clicked
        within two minutes of opening, it was deleted under the download), then once it's done."""
        if getattr(self.updater, "_preparing", False):
            QTimer.singleShot(120_000, self._tidy)
            return
        if getattr(self.updater, "_staged", None) is not None:
            return  # (an update's ready in it, waiting for the restart)
        takes = from_releases()
        clear = (lambda: linux_update.tidy(takes[1])) if takes and takes[0] is linux_update else release_update.tidy
        threading.Thread(target=clear, daemon=True).start()

    def shutdown(self):
        self.updater.install_on_quit()

    def check(self):
        self.updater.check(manual=True)

    def commands(self):
        return [(f"Check for {brand.NAME} Updates", "ph.arrows-clockwise", self.check)]


FEATURE = UpdatesFeature
