# EclipseKit (native/EclipseKit, Swift) tells an address from a search as the command bar does. This makes the fixture
# its tests check that against from command_bar.py itself, and fails when its answers change:
# ECLIPSE_WRITE_FIXTURES=1 makes it again.

import json
import os
from pathlib import Path

from browser.command_bar import go_to, to_url

FIXTURE = Path(__file__).resolve().parent.parent / "native" / "EclipseKit" / "Tests" / "EclipseKitTests" / "Fixtures" / "addresses.json"
TYPED = [  # (not a bare "http://": the phone searches for it, as there is nothing there to open)
         "example.com", " example.com ", "www.example.com/a?b=c#d", "EXAMPLE.com", "sub.example.co.uk", "example.com:8443/x", "x.dev",
         "http:/example.com", "https:example.com", "HTTPS://Example.com/A", "https://example.com/a b",
         "weather today", "weather", "node.js", "index.html", "config.yaml", "example.zip", "what is a.b", "3.14", "1.2.3", "a.b", "example.",
         ".com", "-.com", "localhost", "localhost:3000/a", "app.localhost:5173", "myapp.test", "myserver:8080", "16:9", "myserver:99999",
         "127.0.0.1", "[::1]:3000", "192.168.1.1", "10.0.0.5:8080/admin", "256.1.1.1", "printer.local", "nas.home.arpa/x", "box.lan:80",
         "10.1038/s41586-020-2649-2", "doi:10.1000/182", "doi: 10.1000/a(b)c", "<https://example.com/x>", "“https://example.com”",
         "tel:5551234", "sms:5551234", "me@example.com", "пример.рф", "你好.世界", "例子.中国", "münchen.de", "100% cotton", "c++ & c#",
         "café near me", "a/b", "?", "", "😀", "example.com?q=ü"]


def test_the_fixture_is_what_the_command_bar_answers():
    now = json.dumps([{"typed": t, "url": to_url(t), "go": go_to(t, "duckduckgo")} for t in TYPED], ensure_ascii=False, indent=1) + "\n"
    if os.environ.get("ECLIPSE_WRITE_FIXTURES"):
        FIXTURE.write_text(now, encoding="utf-8")
    assert FIXTURE.read_text(encoding="utf-8") == now, "command_bar.py's answers changed: make EclipseKit's match, then ECLIPSE_WRITE_FIXTURES=1"
