import os
import sys
import threading
import time

import pytest


@pytest.mark.skipif(sys.platform != "darwin", reason="macOS's voices")
def test_a_page_asking_for_voices_doesnt_hold_the_app_up(window, site):
    """The first page of a launch to ask which voices there are (speechSynthesis.getVoices) held the whole app up for
    about 270 ms, as macOS loaded them. They're loaded on a thread of their own, soon after launch."""
    from PyQt6.QtCore import QCoreApplication
    from browser import app, macos
    from tests.live.live_helpers import open_page, wait_until
    window.resize(1000, 700)
    window.show()
    open_page(window, f"{site}/article.html")
    page = window.current_tab.view.page()

    def longest(work, seconds=1.5):
        worst, last = 0.0, time.perf_counter()
        work()
        end = last + seconds
        while time.perf_counter() < end:
            QCoreApplication.processEvents()
            now = time.perf_counter()
            worst, last = max(worst, now - last), now
        return worst * 1000
    # (as the app does at launch, or the first download, the block lists' here, holds it up in the voices' place)
    app._ready_network()
    wait_until(lambda: False, 1.0)
    began = time.perf_counter()
    loading = longest(macos.warm_up_voices)
    # (loaded, however long a busy Mac takes over it: asked before then, the page waits for the rest of it)
    assert wait_until(lambda: not any(t.name == "voices" for t in threading.enumerate()), 20)
    took = time.perf_counter() - began
    asked = longest(lambda: page.runJavaScript("speechSynthesis.getVoices().length"))
    print(f"loading {loading:.0f} ms, asked {asked:.0f} ms, loaded within {took:.1f} s")
    slow = os.environ.get("GITHUB_ACTIONS") == "true"  # (its Macs are, several times over: 170 ms, seen there)
    assert loading < (240 if slow else 120) and asked < (260 if slow else 150), (loading, asked)
