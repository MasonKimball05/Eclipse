# URL matching for userscripts and extensions, turned into regular expressions that work
# the same in Python (tests, tab queries) and JavaScript (the injected scripts check
# location.href themselves).
#
#   Chrome match patterns   <all_urls>, *://*.example.com/*, https://example.com/path*
#   Greasemonkey globs      http*://example.com/*   (and /regex/ form)

import re

_MATCH = re.compile(r"^(\*|https?|file|ftp|wss?)://([^/]*)(/.*)$")


def _escape(text: str) -> str:
    # Escaping that means the same thing in Python and JavaScript regexes
    return re.sub(r"([.^$+?()\[\]{}|\\/])", r"\\\1", text)


def match_pattern(pattern: str) -> str | None:
    """Chrome match pattern → regex source, or None if it isn't a valid pattern."""
    if pattern == "<all_urls>":
        return r"^(https?|ftp)://.*$"  # (not your files: in Chrome, a switch of their own, off unless you turn it on)
    m = _MATCH.match(pattern)
    if not m:
        return None
    scheme, host, path = m.groups()
    if scheme == "file":
        return None  # (as for <all_urls>: an extension never reaches the files on your Mac)
    scheme_re = "https?" if scheme == "*" else _escape(scheme)
    # (a host stops at "/", "?", "#" or "@": "[^/]*" ran on through them, so https://192.168.1.1?.example.com/ matched
    # *.example.com, and went to 192.168.1.1)
    if host == "*":
        host_re = r"[^/?#@]*"
    elif host.startswith("*."):
        host_re = r"([^/?#@]*\.)?" + _escape(host[2:])
    else:
        host_re = _escape(host)
    path_re = ".*".join(_escape(part) for part in path.split("*"))
    # (a page's "#part" isn't what a pattern is about: https://example.com/page is that page at any of its parts)
    return f"^{scheme_re}://{host_re}(:\\d+)?{path_re}(#.*)?$"


def host_permission(pattern: str) -> str | None:
    """A host permission → regex source. Only its scheme and host count, as in Chrome: "https://*/" is every page of
    every site (read as their front pages only, Proton VPN couldn't reach Proton to sign in)."""
    m = _MATCH.match(pattern)
    return match_pattern(f"{m.group(1)}://{m.group(2)}/*" if m else pattern)


def glob_pattern(glob: str) -> str:
    """Greasemonkey @include/@exclude → regex source. "/.../" is already a regex."""
    if len(glob) > 2 and glob.startswith("/") and glob.endswith("/"):
        return glob[1:-1]
    # Greasemonkey's "any top-level domain": one (or a country's two, co.uk), then the end of the host. Taken for
    # ".*", www.paypal.tld matched www.paypal.attacker.net, and the script (with its GM_* grants) ran there
    tld = r"(\.(co|com|net|org|ac|edu|gov|or|ne|go))?\.[a-z0-9-]{2,63}(?=[:/?#]|$)"
    return "^" + tld.join(".*".join(_escape(part) for part in piece.split("*")) for piece in glob.split(".tld")) + "$"


def matches(url: str, includes: list[str], excludes: list[str] = ()) -> bool:
    """Python-side check, using the same regex sources the injected JS uses."""
    def hit(sources):
        for source in sources:
            try:
                if re.search(source, url):
                    return True
            except re.error:
                continue
        return False
    return hit(includes) and not hit(excludes)


NOWHERE = "https://eclipse.invalid/*"  # (a header with no patterns means every page: this, for none at all)


def qt_header(match_patterns=(), globs=()) -> str:
    """A metadata block for the start of an injected script, so Qt (Chromium) itself only puts it in pages that
    match: the check inside the script is the extension's own text, which can close it early and run on every page.
    Wider than the script's own check where it must be (a ".tld" glob as "*"); the check inside still decides.
    "" if it can't be said that way (a /regex/ @include): left to the check inside, as before."""
    lines = []
    for pattern in match_patterns:
        if match_pattern(pattern):
            lines.append(f"// @match {pattern}")
    for glob in globs:
        if match_pattern(glob):
            lines.append(f"// @match {glob}")
        elif len(glob) > 2 and glob.startswith("/") and glob.endswith("/"):
            return ""
        elif glob.lower().startswith("file:"):
            continue  # (never your files: the check inside says so too)
        elif glob and "\n" not in glob:
            lines.append(f"// @include {glob.replace('.tld', '.*')}")
    if not lines:
        lines.append(f"// @match {NOWHERE}")
    return "// ==UserScript==\n" + "\n".join(lines) + "\n// ==/UserScript==\n"
