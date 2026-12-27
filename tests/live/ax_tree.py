"""What VoiceOver is given for a native window: asked of it in here, as macOS would."""

import ctypes

from browser import macos


def _text(obj):
    if not obj:
        return ""
    # (a value may be a number, or an attributed string)
    said = macos._send(ctypes.c_void_p(obj), "description")
    raw = macos._send(ctypes.c_void_p(said), "UTF8String", restype=ctypes.c_char_p)
    return (raw or b"").decode("utf-8", "replace")


def _answers(obj, selector):
    return macos._send(ctypes.c_void_p(obj), "respondsToSelector:", macos._objc.sel_registerName(selector.encode()),
                       restype=ctypes.c_bool, argtypes=(ctypes.c_void_p,))


def _string(text):
    return macos._send(macos._objc.objc_getClass(b"NSString"), "stringWithUTF8String:", text.encode(),
                       argtypes=(ctypes.c_char_p,))


def _ask(obj, selector):
    if _answers(obj, selector):
        return macos._send(ctypes.c_void_p(obj), selector)
    if _answers(obj, "accessibilityAttributeValue:"):  # (the older way of asking: a list's rows know only that)
        what = {"Label": "Description"}.get(name := selector.removeprefix("accessibility"), name)
        if macos._send(ctypes.c_void_p(macos._send(ctypes.c_void_p(obj), "accessibilityAttributeNames") or 0),
                       "containsObject:", _string(f"AX{what}"), restype=ctypes.c_bool, argtypes=(ctypes.c_void_p,)):
            return macos._send(ctypes.c_void_p(obj), "accessibilityAttributeValue:", _string(f"AX{what}"),
                               argtypes=(ctypes.c_void_p,))
    return None


def tree(root, depth=0):
    """(depth, role, label, title, help, value, subrole) of everything in it."""
    found = []
    role = _text(_ask(root, "accessibilityRole"))
    if depth:
        found.append((depth, role, *(_text(_ask(root, f"accessibility{what}")) for what in
                                     ("Label", "Title", "Help", "Value", "Subrole"))))
    children = _ask(root, "accessibilityChildren")
    if children and depth < 60:
        count = macos._send(ctypes.c_void_p(children), "count", restype=ctypes.c_ulong)
        for n in range(count):
            child = macos._send(ctypes.c_void_p(children), "objectAtIndex:", n, argtypes=(ctypes.c_ulong,))
            found += tree(child, depth + 1)
    return found


def window_of(page):
    app = macos._send(macos._objc.objc_getClass(b"NSApplication"), "sharedApplication")
    return macos._send(app, "windowWithWindowNumber:", page.window_number(), argtypes=(ctypes.c_long,))


def of_page(page):
    return tree(window_of(page))


def wake():
    """macOS makes the tree of what SwiftUI draws only for something like VoiceOver: said to this app alone."""
    yes = macos._send(macos._objc.objc_getClass(b"NSNumber"), "numberWithBool:", True, argtypes=(ctypes.c_bool,))
    app = macos._send(macos._objc.objc_getClass(b"NSApplication"), "sharedApplication")
    macos._send(app, "accessibilitySetValue:forAttribute:", yes, _string("AXEnhancedUserInterface"), restype=None,
                argtypes=(ctypes.c_void_p, ctypes.c_void_p))


CONTROLS = {f"AX{kind}" for kind in ("Button", "CheckBox", "PopUpButton", "MenuButton", "TextField", "TextArea", "Slider",
                                     "RadioButton", "Incrementor", "ColorWell", "Link")}


def unnamed(rows):
    """The controls VoiceOver would only say the kind of ("text field"). (Not macOS's own: a window's lights, a stepper's
    or a search field's or a scroll bar's parts.)"""
    own = ("AXCloseButton", "AXMinimizeButton", "AXFullScreenButton", "AXZoomButton", "AXIncrementArrow",
           "AXDecrementArrow", "AXIncrementPage", "AXDecrementPage", "AXSearchField")
    return [row for row in rows if row[1] in CONTROLS and not (row[2] or row[3]) and row[6] not in own]


def find(root, name, depth=0):
    """What's called `name` in `root`, to press."""
    if depth and _text(_ask(root, "accessibilityLabel")) == name:
        return root
    children = _ask(root, "accessibilityChildren")
    for n in range(macos._send(ctypes.c_void_p(children), "count", restype=ctypes.c_ulong) if children else 0):
        child = macos._send(ctypes.c_void_p(children), "objectAtIndex:", n, argtypes=(ctypes.c_ulong,))
        if found := find(child, name, depth + 1):
            return found
    return None


def press(root, name) -> bool:
    """As VoiceOver's own press (⌃⌥Space)."""
    there = find(root, name)
    return bool(there) and macos._send(ctypes.c_void_p(there), "accessibilityPerformPress", restype=ctypes.c_bool)
