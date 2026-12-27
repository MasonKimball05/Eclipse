# Userscripts (the Greasemonkey / Tampermonkey format): a single .user.js file with a
# metadata block describing which sites it runs on and which GM_* APIs it needs.
#
# Each script is turned into one the engine runs (webengine.script). Scripts that use GM_* APIs run in an
# isolated world of their own (see host.py), so pages and other scripts can't reach them. Scripts with "@grant none" run in the page itself, like
# Tampermonkey does, so they can see the page's own JavaScript objects.

import hashlib
import json
import re
from dataclasses import asdict, dataclass, field


from .. import webengine
from .patterns import glob_pattern, match_pattern, qt_header

RUN_AT = {
    "document-start": webengine.AT_START,
    "document-body": webengine.WHEN_READY,
    "document-end": webengine.WHEN_READY,
    "document-idle": webengine.WHEN_IDLE,
}
# Grants we provide. Anything else is listed as unsupported in the install dialog.
PAGE_GRANTS = {"none", "", "unsafeWindow", "GM_info", "GM.info", "window.close", "window.focus", "window.onurlchange"}
SUPPORTED_GRANTS = {
    "none", "GM_info", "GM.info", "GM_getValue", "GM.getValue", "GM_setValue", "GM.setValue",
    "GM_deleteValue", "GM.deleteValue", "GM_listValues", "GM.listValues", "GM_addStyle", "GM.addStyle",
    "GM_xmlhttpRequest", "GM.xmlHttpRequest", "GM_openInTab", "GM.openInTab", "GM_setClipboard",
    "GM.setClipboard", "GM_notification", "GM.notification", "unsafeWindow", "window.close", "window.focus",
}

_BLOCK = re.compile(r"//\s*==UserScript==(.*?)//\s*==/UserScript==", re.S)
_LINE = re.compile(r"^\s*//\s*@([\w:.-]+)(?:\s+(.*?))?\s*$")


def parse_metadata(source: str) -> dict[str, list[str]]:
    block = _BLOCK.search(source)
    meta: dict[str, list[str]] = {}
    for line in (block.group(1).splitlines() if block else []):
        m = _LINE.match(line)
        if m:
            meta.setdefault(m.group(1), []).append((m.group(2) or "").strip())
    return meta


@dataclass
class Userscript:
    id: str
    name: str
    source: str                                   # the whole .user.js file
    namespace: str = ""
    version: str = ""
    description: str = ""
    matches: list[str] = field(default_factory=list)   # @match + @include
    excludes: list[str] = field(default_factory=list)  # @exclude + @exclude-match
    run_at: str = "document-end"
    grants: list[str] = field(default_factory=list)
    requires: list[str] = field(default_factory=list)
    noframes: bool = False
    origin: str = ""                              # where it was installed from (for updates)
    enabled: bool = True

    @property
    def uses_gm(self) -> bool:
        """Whether it needs the GM_* functions that do what a page can't (read other sites, keep values): those run
        it in its own isolated world, out of the page's reach. Asking only for what a page has anyway
        (unsafeWindow, GM_info…), it runs in the page itself, where unsafeWindow is the page's own window."""
        return any(g not in PAGE_GRANTS for g in self.grants)

    @property
    def unsupported_grants(self) -> list[str]:
        return [g for g in self.grants if g not in SUPPORTED_GRANTS]

    @property
    def include_regexes(self) -> list[str]:
        out = []
        for pattern in self.matches:
            out.append(match_pattern(pattern) or glob_pattern(pattern))
        return out or [r"^https?://.*$"]  # no @match/@include: every page (but your files: see build_script)

    @property
    def exclude_regexes(self) -> list[str]:
        return [match_pattern(p) or glob_pattern(p) for p in self.excludes]

    def to_record(self) -> dict:
        record = asdict(self)
        del record["source"]  # the source lives in its own .user.js file
        return record


def script_id(name: str, namespace: str) -> str:
    said = f"{namespace} {name}"
    slug = re.sub(r"[^a-z0-9]+", "-", said.lower()).strip("-")
    if said.isascii() and 0 < len(slug) <= 80:
        return slug
    # (letters it can't have in it, or cut short: two scripts named in Japanese had the same ID, and the second one
    # installed took the first one's place)
    return f"{slug[:71] or 'userscript'}-{hashlib.sha256(said.encode()).hexdigest()[:8]}"


def from_source(source: str, origin: str = "") -> Userscript:
    meta = parse_metadata(source)
    first = lambda key, default="": (meta.get(key) or [default])[0]
    name = first("name") or "Untitled script"
    return Userscript(
        id=script_id(name, first("namespace")),
        name=name, source=source, namespace=first("namespace"), version=first("version"),
        description=first("description"),
        matches=meta.get("match", []) + meta.get("include", []),
        excludes=meta.get("exclude", []) + meta.get("exclude-match", []),
        run_at=first("run-at", "document-end") if first("run-at", "document-end") in RUN_AT else "document-end",
        grants=meta.get("grant", []) or ["none"],
        requires=meta.get("require", []),
        noframes="noframes" in meta,
        origin=origin or first("downloadURL") or first("updateURL"),
    )


def build_script(script: Userscript, required_code: str, values: dict, world: int | None = None) -> webengine.Script:
    """The script that runs `script` on matching pages. Scripts using GM_* APIs run in
    `world`, their own isolated world (where the host installed the runtime)."""
    # The metadata block is removed: Qt would otherwise apply its own reading of @match/@run-at
    body = _BLOCK.sub("", script.source)
    info = {"script": {"name": script.name, "namespace": script.namespace, "version": script.version,
                       "description": script.description, "matches": script.matches},
            "scriptHandler": "Eclipse", "version": "1.0"}
    if script.uses_gm:
        given = ("GM, GM_info, GM_getValue, GM_setValue, GM_deleteValue, GM_listValues, GM_addStyle, "
                 "GM_xmlhttpRequest, GM_openInTab, GM_setClipboard, GM_notification, unsafeWindow")
        setup = f"const __pbGiven = window.__pbGM({json.dumps(script.id)}, {json.dumps(info)}, {json.dumps(values)});"
        if "unsafeWindow" in script.grants:
            # (here it can't be the page's: in the page, the GM_* functions that read other sites would be the
            # page's to call too)
            setup += (f" console.warn({json.dumps('[' + script.name + '] unsafeWindow is this script’s own window, ')}"
                      " + 'not the page’s: a script with @grant GM_* functions runs apart from the page in Eclipse');")
    else:
        given = "GM, GM_info, unsafeWindow"
        setup = (f"const __pbInfo = {json.dumps(info)}; "
                 "const __pbGiven = {GM: {info: __pbInfo}, GM_info: __pbInfo, unsafeWindow: window};")
    source = f"""(() => {{
  const href = location.href;
  if (location.protocol === 'file:') return;  // (your own files: Chrome's off-by-default "Allow access to file URLs", which there's no switch for here)
  const includes = {json.dumps(script.include_regexes)}, excludes = {json.dumps(script.exclude_regexes)};
  const test = (r) => {{ try {{ return new RegExp(r).test(href); }} catch (e) {{ return false; }} }};
  if (!includes.some(test) || excludes.some(test)) return;
  {"if (window.top !== window) return;" if script.noframes else ""}
  {setup}
  // (handed to it, rather than declared around it: many scripts have a "var unsafeWindow = …" of their own, which was
  // a syntax error, and none of the script ran)
  // (in a block of its own, where "const GM = …" may stand too)
  try {{ (function ({{{given}}}) {{ {{
{required_code}
{body}
  }} }}).call(window, __pbGiven); }} catch (e) {{ console.error({json.dumps("[" + script.name + "]")}, e); }}
}})();"""
    # Where it may run, said to Qt too (its own block is taken out: this one, made here, has only that): the check
    # above is in the same text as the script's own, which can close it early and run on every page
    source = qt_header(globs=script.matches or ["*://*/*"]) + source
    if not script.uses_gm:
        world = webengine.THEIRS
    elif world is None:
        world = webengine.OURS
    return webengine.script("pbx-userscript-" + script.id, source, when=RUN_AT[script.run_at], world=world,
                            frames=not script.noframes)
