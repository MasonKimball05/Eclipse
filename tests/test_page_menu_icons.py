# A page's right-click menu (page_menu.py), without a page: every icon it names is one there is.

import re
from pathlib import Path

import qtawesome as qta

from browser import page_menu

BROWSER = Path(page_menu.__file__).parent


def test_every_icon_and_part_is_a_real_one(qapp):
    named = [(part, icon) for part, _words, icon in page_menu.STANDARD.values()]
    for path in BROWSER.glob("*.py"):
        named += re.findall(r'menu_item\(.*"([a-z ]+)", "(ph\.[a-z-]+)"\)', path.read_text(encoding="utf-8"))
    assert len(named) > len(page_menu.STANDARD) + 6  # (the features' were found)
    for part, icon in named:
        assert part in page_menu.ORDER, part
        assert not qta.icon(icon).isNull()
