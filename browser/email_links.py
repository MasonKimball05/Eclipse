# Email links (mailto:): a new message in the computer's email app, or in Gmail, in a tab (Settings → General).

from urllib.parse import unquote, urlencode

from PyQt6.QtCore import QUrl

SETTING = "email_links"
GMAIL = "https://mail.google.com/mail/"
PARTS = {"to": "to", "cc": "cc", "bcc": "bcc", "subject": "su", "body": "body"}  # (a link's name for each, and Gmail's)
MOST = 6000  # (characters of a message: a longer address is refused)


def where(settings) -> str:
    return "gmail" if settings.get(SETTING) == "gmail" else "app"


def gmail(url: QUrl) -> str:
    """Gmail's page for a new message as `url` has it, "" if it isn't an email link. Only who it's to, its subject and its
    words: a link can ask for more (a file attached, say)."""
    if url.scheme().lower() != "mailto":
        return ""
    address, _, query = url.toString(QUrl.ComponentFormattingOption.FullyEncoded)[len("mailto:"):].partition("?")
    found = {"to": [unquote(address)]} if address else {}
    for part in query.partition("#")[0].split("&"):
        name, _, value = part.partition("=")
        if (name := unquote(name).lower()) in PARTS and value:
            found.setdefault(name, []).append(unquote(value))  # (a "+" in one is a plus: this isn't a form)
    values = {PARTS[name]: (", " if name in ("to", "cc", "bcc") else "\n").join(said)[:MOST] for name, said in found.items()}
    return f"{GMAIL}?{urlencode({'view': 'cm', 'fs': '1', **values})}"
