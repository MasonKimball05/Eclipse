# Eclipse from other apps: AppleScript (Script Editor, Shortcuts' "Run AppleScript", Raycast, Alfred, Keyboard
# Maestro), and links to Eclipse itself (eclipse-browser://…) for Shortcuts' "Open URLs" and anything else that
# can open a link.
#
# AppleScript, once the app's been built with its dictionary (Eclipse.sdef, written from COMMANDS below):
#
#     tell application "Eclipse"
#         list tabs                         -- {{id:"…", title:"…", URL:"…", space:"Work", section:"pinned"}, …}
#         list tabs in space "Work"
#         current tab                       -- the tab on screen, or missing value
#         list spaces                       -- {"Personal", "Work"}
#         open tab "https://example.com" in space "Work"
#         focus tab "<id>"                  -- switch to it (and its Space)
#         close tab "<id>"
#         switch to space "Work"
#         run recipe "Morning dashboards"   -- recipes.py
#         start focus "45" in space "Work"  -- a focus session, in minutes (focus.py), without coming to the front
#         end focus
#     end tell
#
#         now playing                       -- {{id:"…", title:"…", artist:"…", state:"playing", position:"83.2", …}, …}
#         play or pause media "<id>"        -- the tab's id; also next media, previous media, seek media "<id>" to "83",
#                                              set media speed "<id>" to "1.5", set media captions / like / mini player "<id>" to "on"
#
# macOS asks you the first time each app wants to control Eclipse. Private windows' tabs are never listed.
#
# Links: eclipse-browser://open?url=https://example.com&space=Work, eclipse-browser://space?name=Work,
# eclipse-browser://search?q=…, eclipse-browser://new-tab. They only open pages and move between Spaces (as a
# click on a link can), and pages can't use them (webview.py refuses them). On Windows (no AppleScript there),
# these links are the way in: Eclipse registers them on start (windows_system.py), for the Run box (Win+R),
# shortcuts, PowerToys or AutoHotkey.

from html import escape
from urllib.parse import parse_qs

from PyQt6.QtCore import QUrl

from . import macos, storage
from .command_bar import search_url
from .external_links import OWN_SCHEME
from .features import Feature
from .focus import SETTING as FOCUS
from .models import FAVORITES, Tab, TODAY
from .notes import NOTE_SCHEME, is_note

SUITE = "Eclp"
TAB_RECORD = {"id": "ID  ", "title": "Ettl", "URL": "pURL", "space": "Espn", "section": "Esec"}
# What's playing (media_control.py): times are seconds, as text; "" for what the page doesn't say. Hop reads these codes: keep them
MEDIA_RECORD = {"id": "ID  ", "title": "Ettl", "URL": "pURL", "artist": "Eart", "album": "Ealb", "artwork": "Eimg",
                "state": "Esta", "position": "Epos", "duration": "Edur", "speed": "Erat", "captions": "Ecap",
                "liked": "Elik", "chapters": "Echp", "mini player": "Emin", "can do": "Ecan"}
IN_SPACE = "Eisp"
TO_POSITION = "Eato"
# (AppleScript's words, code, what it does, its direct parameter (or None), whether it has "in space", result)
COMMANDS = [
    ("list tabs", "LsTb", "Your tabs: Favorites, then each Space's pinned and Today tabs.", None, True, "tab list"),
    ("current tab", "CrTb", "The tab on screen (missing value if there's none).", None, False, "tab"),
    ("list spaces", "LsSp", "The names of your Spaces, in order.", None, False, "text list"),
    ("open tab", "OpTb", "Open a web page in a new tab.", "the page's address", True, "tab"),
    ("focus tab", "FcTb", "Bring a tab on screen, switching to its Space.", "the tab's id", False, None),
    ("close tab", "ClTb", "Close a tab (a pinned one goes back to where it's pinned).", "the tab's id", False, None),
    ("switch to space", "SwSp", "Switch to a Space.", "the Space's name", False, None),
    ("run recipe", "RnRc", "Run one of your tab recipes (⌘T → Save Tabs as Recipe…).", "the recipe's name",
     False, None),
    # (Hop starts and ends these with its own focus timer, once it finds both codes in the dictionary: keep them)
    ("start focus", "StFc", "Start a focus session, keeping distracting sites away.", "how many minutes (1 to 720)",
     True, None),
    ("end focus", "EnFc", "End the focus session a script started, if it's still on.", "nothing: left out, or ignored", False, None),
    ("now playing", "NwPl", "The tabs playing music or a video, or paused, the latest first.", None, False, "media list"),
    ("play or pause media", "PlPs", "Play or pause a tab's music or video.", "the tab's id", False, None),
    ("next media", "NxMd", "Go to the next song or video, where the site has a button for it.", "the tab's id", False, None),
    ("previous media", "PvMd", "Go to the previous song or video, likewise.", "the tab's id", False, None),
    ("seek media", "SkMd", "Move a tab's music or video to a moment in it.", "the tab's id", False, None),
    ("set media speed", "SpMd", "Play a tab's music or video faster or slower.", "the tab's id", False, None),
    ("set media captions", "CpMd", "Turn a YouTube video's captions on or off.", "the tab's id", False, None),
    ("set media like", "LkMd", "Like a YouTube video, or take the like back, as you on YouTube.", "the tab's id", False, None),
    ("set media mini player", "MnMd", "Play a tab's video in the mini player, or back in its tab. Not for the tab on screen.",
     "the tab's id", False, None),
    ("update moon", "UpMn", "Say something in a Moon of the script's own, by a name you give it: made the first time. Its first line is "
     "large, and a percentage is a bar too.", "the Moon's name", False, None),
    ("list moons", "LsMn", "The names of the Moons scripts have made.", None, False, "text list"),
    ("remove moon", "RmMn", "Remove a Moon a script made.", "the Moon's name", False, None),
]
TO = {"SkMd": "Seconds from its start.", "SpMd": "From 0.25 to 2.", "CpMd": "on or off.", "LkMd": "on or off.", "MnMd": "on or off.", "UpMn": "What it says."}
OPTIONAL_DIRECT = {"EnFc"}  # (the commands whose direct parameter can be left out)
MAX_FOCUS = 12 * 60  # minutes


def sdef() -> str:
    """The scripting dictionary: what Script Editor shows, and what lets a script use these words."""
    def result(kind):
        if kind is None:
            return ""
        many = ' list="yes"' if kind.endswith(" list") else ""
        name = {"tab": "tab info", "media": "media info", "text": "text"}[kind.removesuffix(" list")]
        return f'      <result><type type="{name}"{many}/></result>\n'
    commands = []
    for words, code, says, direct, in_space, kind in COMMANDS:
        optional = ' optional="yes"' if code in OPTIONAL_DIRECT else ""
        commands.append(
            f'    <command name="{words}" code="{SUITE}{code}" description="{escape(says)}">\n'
            + (f'      <direct-parameter type="text"{optional} description="{escape(direct)}"/>\n' if direct else "")
            + (f'      <parameter name="in space" code="{IN_SPACE}" type="text" optional="yes" '
               f'description="A Space, by name."/>\n' if in_space else "")
            + (f'      <parameter name="to" code="{TO_POSITION}" type="text" '
               f'description="{TO[code]}"/>\n' if code in TO else "")
            + result(kind) + "    </command>\n")
    properties, media = ("".join(f'      <property name="{name}" code="{code}" type="text"/>\n' for name, code in r.items())
                         for r in (TAB_RECORD, MEDIA_RECORD))
    return ('<?xml version="1.0" encoding="UTF-8"?>\n'
            '<!DOCTYPE dictionary SYSTEM "file://localhost/System/Library/DTDs/sdef.dtd">\n'
            '<dictionary title="Eclipse Terminology">\n'
            f'  <suite name="Eclipse Suite" code="{SUITE}" description="Your tabs and Spaces.">\n'
            f'    <record-type name="tab info" code="Etab" description="A tab: section is favorites, pinned or today.">\n'
            f'{properties}    </record-type>\n'
            f'    <record-type name="media info" code="Emed" description="What a tab plays: state is playing or paused; '
            f'can do names what its page lets you do: toggle, next, previous, seek, speed, captions, like, chapters, mini. chapters has a line for each: its second, a tab, its title.">\n'
            f'{media}    </record-type>\n'
            + "".join(commands) + "  </suite>\n</dictionary>\n")


class ScriptingFeature(Feature):
    name = "scripting"

    def __init__(self, window):
        super().__init__(window)
        self.handlers = {"LsTb": self.list_tabs, "CrTb": self.current_tab, "LsSp": self.list_spaces,
                         "OpTb": self.open_tab, "FcTb": self.focus_tab, "ClTb": self.close_tab,
                         "SwSp": self.switch_space, "RnRc": self.run_recipe,
                         "StFc": self.start_focus, "EnFc": self.end_focus,
                         "NwPl": self.now_playing, "PlPs": self.control_media("toggle"),
                         "NxMd": self.control_media("next"), "PvMd": self.control_media("previous"),
                         "SkMd": self.control_media("seek"), "SpMd": self.control_media("speed"),
                         "CpMd": self.control_media("captions"), "LkMd": self.control_media("like"),
                         "MnMd": self.control_media("mini"),
                         "UpMn": self.update_moon, "LsMn": self.list_moons, "RmMn": self.remove_moon}
        macos.listen_for_commands(SUITE, list(self.handlers), self.answer)

    def answer(self, command, param):
        return self.handlers[command](param)

    # --- AppleScript ---------------------------------------------------------------------------------

    def _space(self, name):
        if name is None:
            return None
        found = next((s for s in self.window.store.spaces if s.name == name), None) or \
            next((s for s in self.window.store.spaces if s.name.casefold() == name.casefold()), None)
        if found is None:
            raise macos.ScriptError(f'There\'s no Space called "{name}".')
        return found

    def _tab(self, tab_id):
        tab = self.window.store.find_tab(tab_id or "")
        if tab is None:
            raise macos.ScriptError(f'There\'s no tab with the id "{tab_id}".')
        return tab

    def record(self, tab) -> dict:
        section, space = self.window.store.locate(tab) or (TODAY, None)
        return {TAB_RECORD["id"]: tab.id, TAB_RECORD["title"]: tab.label, TAB_RECORD["URL"]: tab.url,
                TAB_RECORD["space"]: space.name if space else "", TAB_RECORD["section"]: section}

    def list_tabs(self, param):
        space = self._space(param(IN_SPACE))
        store = self.window.store
        tabs = [t for t in store.all_tabs() if space is None or (store.locate(t) or (None, None))[1] is space]
        return [self.record(t) for t in tabs]

    def current_tab(self, _param):
        tab = self.window.current_tab
        return self.record(tab) if tab is not None and self.window.store.locate(tab) else None

    def list_spaces(self, _param):
        return [s.name for s in self.window.store.spaces]

    def open_tab(self, param):
        url = param("----") or ""
        if QUrl(url).scheme() not in ("http", "https"):
            raise macos.ScriptError("open tab takes a web page's address (https://…).")
        return self.record(self._open(url, self._space(param(IN_SPACE))))

    def focus_tab(self, param):
        self._show(self._tab(param("----")))

    def close_tab(self, param):
        self.window.close_tab(self._tab(param("----")))

    def switch_space(self, param):
        self.window.switch_space(self._space(param("----")))
        self.window.bring_to_front()

    def run_recipe(self, param):
        recipes = self.window.feature("recipes")
        if recipes is None or recipes.run_named(param("----") or "") is None:
            raise macos.ScriptError(f'There\'s no recipe called "{param("----")}".')
        self.window.bring_to_front()

    def start_focus(self, param):
        """In the background: another app's timer started it, so Eclipse doesn't come to the front."""
        minutes = (param("----") or "").strip()
        # (plain digits only, and few of them: int() also takes "4_5" and "+45", and fails on thousands of digits)
        if not (minutes.isascii() and minutes.isdigit() and len(minutes) <= 3 and 1 <= int(minutes) <= MAX_FOCUS):
            raise macos.ScriptError(f"start focus takes a whole number of minutes, from 1 to {MAX_FOCUS}.")
        store = self.window.store
        space = self._space(param(IN_SPACE)) or store.active_space
        focus = self.window.feature("focus")
        if focus is None:
            raise macos.ScriptError("Focus sessions aren't available in this Eclipse.")
        if focus.session is not None and not self._script_started(focus.session):
            # Yours, started here: it goes on as it is, and sites are kept away already
            if space is not None and space is not store.active_space:
                self.window.switch_space(space)
            return
        if focus.session is not None:
            focus.session.pop("by", None)  # (replaced by a script, not by you: nothing to tell it, as in end_focus)
        focus.start(int(minutes), focus.default_sites(space), space, remember=False)
        store.settings[FOCUS]["by"] = "script"  # (stored with it, so it's still known after a restart)
        store.schedule_save()

    def end_focus(self, _param):
        """Only one a script started: yours is yours to end."""
        focus = self.window.feature("focus")
        if focus is not None and self._script_started(focus.session):
            focus.session.pop("by", None)  # (it's the script's doing, so there's no need to tell it: focus.py)
            focus.end(early=True)

    @staticmethod
    def _script_started(session) -> bool:
        return session is not None and session.get("by") == "script"

    def now_playing(self, _param):
        media = self.window.feature("media_control")
        return [self.media_record(media, tab, info) for tab, info in media.playing()] if media is not None else []

    @staticmethod
    def media_record(media, tab, info) -> dict:
        from .media_control import CAN
        from .now_playing import describe
        title, artist = describe(info, info["label"], info["url"])
        position, duration = media.position(info), info.get("duration")
        can = [] if info.get("fixed") else ["toggle", *(k for k in ("next", "previous") if info.get(k)), *(["seek"] if duration else []),
                                                  *(["speed"] if info.get("fast") else []),
                                                  *(k for k, on in CAN.items() if info.get(on) is not None),
                                                  *(["chapters"] if info.get("chapters") else []),
                                                  *(["mini"] if media.mini(tab) is not None else [])]
        words = {True: "on", False: "off"}
        said = {"id": tab.id, "title": title, "URL": info["url"], "artist": artist, "album": info.get("album") or "",
                "artwork": info.get("artwork") or "", "state": "paused" if info["paused"] else "playing",
                "position": "" if position is None else f"{position:.2f}", "duration": f"{duration:.2f}" if duration else "",
                "speed": f"{info.get('rate') or 1:g}",
                **{k: words.get(info.get(k), "") for k in ("captions", "liked")},
                "chapters": "\n".join(f"{at:.10g}\t{' '.join(name.split())}" for at, name in info.get("chapters") or []),
                "mini player": words.get(media.mini(tab), ""),
                "can do": " ".join(can)}
        return {MEDIA_RECORD[name]: value for name, value in said.items()}

    def control_media(self, command):
        def act(param):
            """In the background: the buttons are another app's, so Eclipse doesn't come to the front."""
            media, to = self.window.feature("media_control"), 0.0
            tab = self._tab(param("----"))
            if media is None:
                raise macos.ScriptError("Eclipse can't control media here.")
            if command in ("seek", "speed"):
                try:
                    to = float(param(TO_POSITION) or "")
                except ValueError:
                    to = -1.0
                if command == "seek" and not 0 <= to < 1e7:  # (nan and inf aren't either)
                    raise macos.ScriptError("seek media takes a number of seconds.")
                if command == "speed" and not 0.25 <= to <= 2:
                    raise macos.ScriptError("set media speed takes a number from 0.25 to 2.")
            elif command in ("captions", "like", "mini"):
                to = {"on": True, "off": False}.get((param(TO_POSITION) or "").strip().lower())
                if to is None:
                    raise macos.ScriptError(f"set media {'mini player' if command == 'mini' else command} takes on or off.")
            media.control(tab, command, to)
        return act

    # (in the background too: a Moon's there to be seen from another app)

    def _written(self):
        moons = self.window.feature("moons")
        if moons is None:
            raise macos.ScriptError("There are no Moons in this Eclipse.")
        return moons.moons.written

    def update_moon(self, param):
        if wrong := self._written().update(param("----") or "", param(TO_POSITION) or ""):
            raise macos.ScriptError(wrong)

    def list_moons(self, _param):
        return self._written().names()

    def remove_moon(self, param):
        self._written().remove(param("----") or "")

    def _open(self, url, space=None):
        tab = Tab(url)
        self.window.store.add_tab(tab, TODAY, space or self.window.store.active_space, 0)
        self._show(tab)
        return tab

    def _show(self, tab):
        window = self.window
        _section, space = window.store.locate(tab) or (FAVORITES, None)
        if space is not None and space is not window.store.active_space:
            window.switch_space(space)
        window.activate_tab(tab)
        window.bring_to_front()

    # --- Links to Eclipse ----------------------------------------------------------------------------

    def app_link(self, url: QUrl) -> bool:
        if url.scheme().lower() != OWN_SCHEME:
            return False
        action = (url.host() or url.path().strip("/")).lower()
        if action not in ("open", "search", "space", "new-tab", "note"):
            return False  # (another feature's, perhaps: a recipe. app.py says if it's nobody's)
        query = {k: v[-1] for k, v in parse_qs(url.query(QUrl.ComponentFormattingOption.FullyEncoded)).items()}
        try:
            space = self._space(query.get("space") or query.get("name"))
            if action == "open" and QUrl(query.get("url", "")).scheme() in ("http", "https"):
                self._open(query["url"], space)
            elif action == "search" and query.get("q", "").strip():
                engine = self.window.store.settings.get("search_engine", "google")
                self._open(search_url(query["q"], engine), space)
            elif action == "space" and space is not None:
                self.window.switch_space(space)
                self.window.bring_to_front()
            elif action == "note" and is_note(NOTE_SCHEME + query.get("id", "")):
                # One of your notes (Hop finds them by their text): its tab if it's open, else a new one.
                # Only a note that exists: a link mustn't leave empty notes behind.
                url = NOTE_SCHEME + query["id"]
                if not (storage.data_dir() / "notes" / (query["id"] + ".md")).exists():
                    raise macos.ScriptError("That note isn't here any more.")
                tab = next((t for t in self.window.store.all_tabs() if t.url == url), None)
                self._show(tab) if tab is not None else self._open(url)
            elif action == "new-tab":
                if space is not None:
                    self.window.switch_space(space)
                self.window.bring_to_front()
                self.window.open_command_bar()
            else:  # (open with no web page, search with nothing to search for…)
                self.window.bring_to_front()
                self.window.toast(f"Eclipse can't open the link {url.toString()[:80]}")
        except macos.ScriptError as problem:
            self.window.bring_to_front()
            self.window.toast(str(problem))
        return True


FEATURE = ScriptingFeature
