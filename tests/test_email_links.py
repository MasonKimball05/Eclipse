"""Email links in Gmail (email_links.py), the privacy signal's setting (gpc.py) and the screen kept on (stay_awake.py)."""
import os
import subprocess
import sys
from urllib.parse import parse_qs, urlparse

import pytest
from PyQt6.QtCore import QUrl

from browser import email_links, gpc


def test_a_message_in_gmail_as_the_link_has_it():
    said = lambda link: {k: v[0] for k, v in parse_qs(urlparse(email_links.gmail(QUrl(link))).query).items() if k not in ("view", "fs")}  # noqa: E731
    assert said("mailto:me+tag@example.com?subject=A%20%26%20B+C&body=one%0D%0Atwo") == {"to": "me+tag@example.com", "su": "A & B+C", "body": "one\r\ntwo"}
    assert said("MAILTO:a@example.com?To=b@example.com&cc=c@example.com&attach=/etc/passwd&view=x") == {"to": "a@example.com, b@example.com", "cc": "c@example.com"}
    assert said("mailto:") == {} and email_links.gmail(QUrl("mailto:")).startswith("https://mail.google.com/mail/?")
    assert email_links.gmail(QUrl("tel:5551234")) == "" == email_links.gmail(QUrl("https://example.com/"))


def test_what_each_is_from_the_start():
    assert email_links.where({}) == "app" == email_links.where({"email_links": 3}) and email_links.where({"email_links": "gmail"}) == "gmail"
    assert gpc.on({}) and not gpc.on({gpc.SETTING: False})


@pytest.mark.skipif(sys.platform != "darwin", reason="asks macOS what's keeping the screen on")
def test_the_screen_is_kept_on_and_let_go():
    from browser.stay_awake import Screen
    held = lambda: any(f"pid {os.getpid()}(" in line and "A page in Eclipse" in line for line in  # noqa: E731
                       subprocess.run(["pmset", "-g", "assertions"], capture_output=True, text=True, timeout=20).stdout.splitlines())
    screen = Screen()
    try:
        screen.keep(True)
        screen.keep(True)  # (once is enough)
        assert held()
    finally:
        screen.keep(False)
    assert not held()
