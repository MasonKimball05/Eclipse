# New Space: a sheet with everything a Space can have (its name, colors, icon, profile and start page), the window in its
# colors as you pick them. There's no Space till Create: Cancel leaves nothing behind. It was a box asking for a name, and
# all the rest was to be found afterwards, by right-clicking the Space.
#
# Off macOS, or where the native pages aren't built: the name, then the Space editor (space_editor.py) on the new Space.

import re

from PyQt6.QtCore import QTimer

from . import forms, prompts
from .models import Space
from .space_editor import (NEW_PROFILE, icon_choices, icon_pictures, picked_icon, profile_choices)
from .theme import DEFAULT_SPACE_THEME, PALETTE
from .theme_editor import theme_sections, theme_values
from .webview import DEFAULT_PROFILE


TALLEST = 860  # (a longer one scrolls)


def next_color(store) -> str:
    """The first of the palette no Space has, or the next one round."""
    used = {s.color for s in store.spaces}
    return next((c for _, c in PALETTE if c not in used), PALETTE[len(store.spaces) % len(PALETTE)][1])


def cleaned_profile(name) -> str:
    return re.sub(r"[^a-z0-9_-]+", "-", str(name).strip().lower()).strip("-")


def new_space(browser):
    """The sheet (returned, for the tests), or None where it's the name and the editor instead."""
    draft = Space("", next_color(browser.store))
    profiles = browser.profile_names()
    icon = {"icon": "", "emoji": "", "grid": ""}

    refused = []  # (the names, as they were when Create said what's wrong with them)

    def names(values):
        return [str(values.get(key) or "") for key in ("name", "profile", "new_profile")]

    def changed(values):
        if form is not None and form.page.state().get("error") and names(values) != refused:
            form.page.update({"error": ""})  # (being put right. Not by a change from before Create was pressed)
        draft.icon = picked_icon(values, icon)
        looks = theme_values(values)
        if looks is not None and looks != (draft.color, draft.theme):
            draft.color, draft.theme = looks
            preview()

    def preview():
        browser.theme_preview = draft
        browser.apply_theme()

    def done(button, values):
        refused[:] = names(values)
        name = str(values.get("name", "")).strip()
        if not name:
            return "Give the Space a name."
        profile = values.get("profile")
        if profile == NEW_PROFILE:
            profile = cleaned_profile(values.get("new_profile", ""))
            if not profile:
                return "Name the new profile, or pick one you have."
        changed(values)
        draft.name, draft.profile = name, profile or DEFAULT_PROFILE
        draft.start_view = None if values.get("start", True) else False
        browser.theme_preview = None
        browser.store.spaces.append(draft)
        browser.store._changed()
        browser.switch_space(draft)
        return None

    def closed():
        if browser.theme_preview is draft:  # (Cancel: the window as it was)
            browser.theme_preview = None
            browser.apply_theme()

    form = None
    height = max(520, min(TALLEST, browser.height() - 80))  # (as much of it as its window has room for)
    form = forms.open_form(
        browser, "New Space",
        [forms.section({"id": "name", "kind": "text", "label": "Name", "placeholder": "Work, School, Trips…", "value": ""}),
         *theme_sections([draft.color], DEFAULT_SPACE_THEME, "Drag the dot for any color. + blends in another, up to three."),
         forms.section({"id": "icon", "kind": "choice", "columns": 12, "value": "", "options": icon_choices()},
                       {"id": "emoji", "kind": "text", "label": "Other emoji", "placeholder": "⌃⌘Space", "value": ""},
                       header="Icon"),
         forms.section(*profile_choices(profiles, DEFAULT_PROFILE),
                       footer="A profile has its own logins and cookies: a second account on the same site, say."),
         forms.section({"id": "start", "kind": "toggle", "label": "Start page with no tab open", "value": True},
                       footer="All of this can be changed later: right-click the Space.")],
        [{"id": "cancel", "label": "Cancel", "role": "cancel"}, {"id": "create", "label": "Create", "role": "default"}],
        done, width=460, height=height, on_change=changed, on_closed=closed, images=icon_pictures(browser.theme.panel_text))
    if form is not None:
        QTimer.singleShot(0, lambda: form.is_open() and browser.theme_preview is None and
                          not form.saved and preview())  # (the color it starts with)
        return form

    def named(name):
        if name.strip():
            browser._new_space_named(name)
            QTimer.singleShot(0, browser.edit_space)
    prompts.ask_text(browser, "New Space", "Space name:", named, action="Create")
    return None
