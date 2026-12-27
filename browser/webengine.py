# What Eclipse asks of its web engine (Chromium, through Qt WebEngine), in Eclipse's own words: run a script in a page,
# put one into every page, put a page to sleep, wake it, make a page nobody sees. The rest of Eclipse asks here, so an
# engine that changes how it's asked (Qt's updates, or another engine one day) is learned in this one file.
#
# A few files are part of the engine's own workings (a page's class, the request filter, permissions, passkeys) and
# still use Qt's directly: tests/test_engine_layer.py has the list, which only gets shorter.
#
# A page (`page`) is what a view (`view`) shows. A tab's view may not be a web page at all (Settings, a note, an easel):
# is_page says.

from PyQt6.QtWebEngineCore import (QWebEngineDownloadRequest, QWebEngineFileSystemAccessRequest, QWebEngineNewWindowRequest, QWebEnginePage,
                                   QWebEnginePermission, QWebEngineProfile, QWebEngineScript, QWebEngineSettings)
from PyQt6.QtWebEngineWidgets import QWebEngineView

_State = QWebEnginePage.LifecycleState
_Action = QWebEnginePage.WebAction
_Setting = QWebEngineSettings.WebAttribute
_Opened = QWebEngineNewWindowRequest.DestinationType
_Clicked = QWebEnginePage.NavigationType

Page, Script, View = QWebEnginePage, QWebEngineScript, QWebEngineView  # (for saying what a function takes or gives)

# Where a script runs: beside the page's own scripts, seen by them (THEIRS), or in a world of its own (OURS), which has
# the same page but none of its variables, and which the page can't see or change
OURS, THEIRS = QWebEngineScript.ScriptWorldId.ApplicationWorld, QWebEngineScript.ScriptWorldId.MainWorld
# When: before the page's first script, once its document's there, or once it's settled
AT_START, WHEN_READY, WHEN_IDLE = (QWebEngineScript.InjectionPoint.DocumentCreation, QWebEngineScript.InjectionPoint.DocumentReady,
                                   QWebEngineScript.InjectionPoint.Deferred)


# --- Scripts ----------------------------------------------------------------------------------------------------

def script(name: str, source: str, when=AT_START, world=OURS, frames=False) -> QWebEngineScript:
    """A script for every page a profile (or one page) opens: `profile.scripts().insert(it)`. frames: in the frames
    inside a page too, not only the page itself."""
    made = QWebEngineScript()
    made.setName(name)
    made.setSourceCode(source)
    made.setInjectionPoint(when)
    made.setWorldId(world)
    made.setRunsOnSubFrames(frames)
    return made


def add_once(profile, made: QWebEngineScript):
    """`made` into every page of the profile, unless one of its name is there."""
    if not profile.scripts().find(made.name()):
        profile.scripts().insert(made)


# --- Views and pages --------------------------------------------------------------------------------------------------

def is_page(view) -> bool:
    """Whether a tab's view is a web page (not Settings, a note, nothing yet…)."""
    return isinstance(view, QWebEngineView)


def view_of(page):
    """The view showing a page, or None."""
    return QWebEngineView.forPage(page) if page is not None else None


def new_view(parent=None) -> QWebEngineView:
    from . import last_picture
    view = QWebEngineView(parent)
    last_picture.watch(view)
    return view


def new_page(profile, parent=None) -> QWebEnginePage:
    """A page of its own, in no view until it's given one (Page Watch reads pages so)."""
    from .site_asks import refuse
    page = QWebEnginePage(profile, parent)
    refuse(page)
    return page


def private_profile(parent=None) -> QWebEngineProfile:
    """A profile that's off the record: its cookies and cache are never on the disk, and go with it."""
    return QWebEngineProfile(parent)


# --- Awake, frozen, asleep -----------------------------------------------------------------------------------------

def is_awake(page) -> bool:
    return page.lifecycleState() == _State.Active


def is_frozen(page) -> bool:
    """Kept as it is, its scripts stopped (Low Power): waking it carries on."""
    return page.lifecycleState() == _State.Frozen


def is_asleep(page) -> bool:
    """Let go of, to give its memory back: waking it loads it again."""
    return page.lifecycleState() == _State.Discarded


def wake(page):
    page.setLifecycleState(_State.Active)


def freeze(page):
    page.setLifecycleState(_State.Frozen)


def put_to_sleep(page):
    page.setLifecycleState(_State.Discarded)


# --- Things a page is told ---------------------------------------------------------------------------------------------

def stop(page):
    page.triggerAction(_Action.Stop)


def reload_fresh(page):
    """Load it again, nothing from the cache."""
    page.triggerAction(_Action.ReloadAndBypassCache)


def leave_full_screen(page):
    page.triggerAction(_Action.ExitFullScreen)


def set_dark(page, on: bool):
    """A page darkened by the engine (a site with no dark look of its own)."""
    page.settings().setAttribute(_Setting.ForceDarkMode, on)


def find(page, text: str, backward=False):
    page.findText(text, QWebEnginePage.FindFlag.FindBackward if backward else QWebEnginePage.FindFlag(0))


def save_whole(page, path: str):
    """The page with its pictures and styles, in one file (.mhtml)."""
    page.save(path, QWebEngineDownloadRequest.SavePageFormat.MimeHtmlSaveFormat)


def copy_link_action(page):
    """The right-click menu's own Copy Link."""
    return page.action(_Action.CopyLinkToClipboard)


# --- Asked of a page, or by one -------------------------------------------------------------------------------------------

def may_notify(profile, origin) -> bool:
    """Whether a site has been allowed to send notifications."""
    asked = profile.queryPermission(origin, QWebEnginePermission.PermissionType.Notifications)
    return asked.state() == QWebEnginePermission.State.Granted


def show_pdfs(profile, on):
    """The engine's own viewer for them (or they're downloaded)."""
    profile.settings().setAttribute(_Setting.PluginsEnabled, on)


def file_asked(request):
    """What a page asks to do with files of yours: (the request, kept past Qt's own signal; a folder; to write to it)."""
    folder = request.handleType() == QWebEngineFileSystemAccessRequest.HandleType.Directory
    return QWebEngineFileSystemAccessRequest(request), folder, bool(request.accessFlags() & QWebEngineFileSystemAccessRequest.AccessFlag.Write)


def is_saved(download) -> bool:
    return download.state() == QWebEngineDownloadRequest.DownloadState.DownloadCompleted


def opens_dialog(request) -> bool:
    """A page's new window is a small one of its own (a sign-in's pop-up)."""
    return request.destination() == _Opened.InNewDialog


def opens_behind(request) -> bool:
    """⌘-click: a tab in the background."""
    return request.destination() == _Opened.InNewBackgroundTab


def opens_in_front(request) -> bool:
    return request.destination() in (_Opened.InNewTab, _Opened.InNewWindow)


def was_meant(kind) -> bool:
    """You went there yourself, by a click or the address, not sent by a page or a redirect."""
    return kind in (_Clicked.NavigationTypeLinkClicked, _Clicked.NavigationTypeTyped)


def wait_for_a_click(profile, wait: bool):
    """Whether videos wait to be started, in every page of the profile."""
    profile.settings().setAttribute(_Setting.PlaybackRequiresUserGesture, wait)


def in_sight(view) -> bool:
    """Whether you can see this page. isVisible() is so too of one that's closing or going to sleep, drawn out of sight for a
    moment (letting_go.py): what it had asked came back over the next page, its buttons working."""
    return view.isVisible() and not getattr(view.parentWidget(), "out_of_sight", False)
