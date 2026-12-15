# Everyday browsing timed at a well-used Eclipse's size (340 tabs in 6 Spaces, 5,000 pages of history, 300 archived):
# switching tabs, ⌘T and each letter typed in it, a page finishing, saves, waking a tab. How long each holds the app
# up (nothing drawn, no key heard), in ms. Only run when asked, on the native sidebar, behind your other windows:
#   ECLIPSE_BENCH_BROWSING=results.json pytest tests/live/test_browsing_benchmark.py --live -s
# (ECLIPSE_BENCH_PROFILE=1 also prints what the time went on)

import cProfile
import io
import json
import os
import pstats
import statistics
import time

import pytest

from live_helpers import loaded, pause, wait_until

WORDS = ("python widget garden recipe travel hockey printer garage compiler violin museum bicycle weather planet "
         "kitchen library camera ticket market syntax").split()


def fill(store):
    from browser.models import Folder, Space, Tab
    while len(store.spaces) < 6:
        store.add_space(f"Space {len(store.spaces) + 1}", "#3b82f6")
    n = 0

    def tab():
        nonlocal n
        n += 1
        word = WORDS[n % len(WORDS)]
        return Tab(f"https://{word}{n % 90}.example.com/{WORDS[n // 7 % len(WORDS)]}/{n}", f"{word.title()} page {n}")
    for s, space in enumerate(store.spaces):
        space.pinned = [Folder(f"Folder {f}", [tab() for _ in range(8)], expanded=f < 2) for f in range(5)]
        space.pinned += [tab() for _ in range(12)]
        space.today = [tab() for _ in range(6)]
    now = time.time()
    store.history = [{"url": f"https://{WORDS[i % 20]}{i % 400}.example.com/{WORDS[i // 20 % 20]}/{i}?" + "q" * (i % 180),
                      "title": f"{WORDS[i * 7 % 20].title()} {WORDS[i * 3 % 20]} number {i}", "ts": now - i * 1500,
                      "visits": 1 + (i * 13) % 9} for i in range(5000)]
    store.archive = [{"url": f"https://old{i}.example.com/{i}", "title": f"Archived {i}", "ts": now - i * 900,
                      "space_id": store.spaces[0].id} for i in range(300)]
    store._changed()


class Timed:
    def __init__(self):
        self.ms, self.profiles = {}, {}

    def run(self, name, what, settle=True):
        """`what`, and the event loop's passes right after it (what it put off a moment is still in the way)."""
        from PyQt6.QtWidgets import QApplication
        profile = cProfile.Profile() if os.environ.get("ECLIPSE_BENCH_PROFILE") else None
        if profile:
            profile = self.profiles.setdefault(name, profile)
            profile.enable()
        start = time.perf_counter()
        what()
        called = time.perf_counter()
        worst = 0.0
        if settle:
            end = called + 0.25
            while (at := time.perf_counter()) < end:
                QApplication.processEvents()
                worst = max(worst, time.perf_counter() - at)
                time.sleep(0.001)
        if profile:
            profile.disable()
        self.ms.setdefault(name, []).append((called - start) * 1000)
        if settle:
            self.ms.setdefault(name + " (after)", []).append(worst * 1000)

    def report(self):
        for name, profile in self.profiles.items():
            out = io.StringIO()
            pstats.Stats(profile, stream=out).sort_stats("cumulative").print_stats(28)
            print(f"\n===== {name}\n" + "\n".join(out.getvalue().splitlines()[6:]))
        found = {name: {"median": round(statistics.median(v), 1), "p90": round(sorted(v)[int(len(v) * 0.9)], 1),
                        "worst": round(max(v), 1), "runs": len(v)} for name, v in self.ms.items()}
        for name, v in found.items():
            print(f"{name:42} median {v['median']:7.1f}   p90 {v['p90']:7.1f}   worst {v['worst']:7.1f}   ({v['runs']})")
        return found


def test_reading_the_block_lists(busy, qapp):
    """A fresh list arriving: the longest the app's held up while it's read."""
    from PyQt6.QtNetwork import QNetworkReply
    blocker = busy.adblock
    lists = [blocker._list_dir() / name for name in __import__("browser.adblock", fromlist=["x"]).BLOCK_LISTS]
    text = "\n".join(f"0.0.0.0 ads{i}.{WORDS[i % 20]}{i % 977}.example.com" for i in range(45000)).encode()

    class Reply:
        deleteLater = staticmethod(lambda: None)
        error = staticmethod(lambda: QNetworkReply.NetworkError.NoError)
        readAll = staticmethod(lambda: text)
    timed = Timed()
    for _ in range(4):
        for path in lists:
            timed.run("block list arrives", lambda p=path: blocker._list_downloaded(Reply, p))
    wait_until(lambda: len(blocker.domains) > 40000, 5)
    assert len(blocker.domains) > 40000
    timed.report()


def processes_mb(qapp):
    """What the page processes hold between them (each tab's own): not the app itself."""
    import subprocess
    rows = [r.split(None, 3) for r in subprocess.run(["ps", "-axo", "pid=,ppid=,rss=,command="], capture_output=True,
                                                     text=True).stdout.splitlines()]
    mine = {str(os.getpid())}
    for _ in range(3):
        mine |= {r[0] for r in rows if r[1] in mine}
    pages = [int(r[2]) for r in rows if r[0] in mine and "--type=renderer" in r[3]]
    app = next(int(r[2]) for r in rows if r[0] == str(os.getpid()))
    return len(pages), round(sum(pages) / 1024), round(app / 1024)


def test_memory_with_many_tabs(busy, site, qapp):
    window = busy
    print("\nat the start (page processes, their MB, the app's MB):", processes_mb(qapp))
    tabs = []
    for i in range(30):
        tabs.append(window.open_url(f"{site}/topbar.html?m{i}"))
        loaded(tabs[-1].view)
    pause(2)
    print("30 tabs open:", processes_mb(qapp))
    window.sleep_other_tabs()
    pause(3)
    print("all but one asleep:", processes_mb(qapp))
    for tab in tabs:
        window.close_tab(tab)
    pause(3)
    print("all closed:", processes_mb(qapp))


@pytest.fixture
def busy(monkeypatch, request):
    if not os.environ.get("ECLIPSE_BENCH_BROWSING"):
        pytest.skip("a benchmark: ECLIPSE_BENCH_BROWSING=results.json to run it")
    from tests.live.test_spaces_benchmark import _no_app_nap
    monkeypatch.setenv("ECLIPSE_NATIVE", os.environ.get("ECLIPSE_BENCH_NATIVE", "1"))
    _no_app_nap()
    from browser import adblock
    # (its lists, downloaded five seconds in, would land in the middle of whatever's being timed then)
    monkeypatch.setattr(adblock.AdBlocker, "update_lists", lambda self, force=False: None)
    window = request.getfixturevalue("window")
    fill(window.store)
    pause(1.5)
    return window


def test_browsing(busy, site):
    window, timed = busy, Timed()
    print("\nnative sidebar:", window.sidebar.native is not None)
    tabs = []
    for i in range(8):
        tab = window.open_url(f"{site}/topbar.html?{i}")
        loaded(tab.view)
        tabs.append(tab)
    pause(1.5)

    for i in range(24):
        timed.run("switch tab", lambda: window.activate_tab(tabs[i * 3 % 8]))

    bar = window.command_bar
    for word in ("github", "python", "museum", "what is a", "zzqx"):
        timed.run("command bar: open", lambda: window.open_command_bar("new"))
        for n in range(1, len(word) + 1):
            timed.run("command bar: a letter", lambda: bar.input.insert(word[n - 1]))
        bar.close_bar()
        pause(0.1)

    for i in range(10):
        timed.run("page finished", lambda: window._on_load_finished(tabs[0], True))
        timed.run("title changed", lambda: window._on_title(tabs[1], f"({i}) Inbox"))
    for _ in range(8):
        timed.run("save session", window.store.save)
        window.store._history_dirty = True
        timed.run("save history", lambda: window.store.save_history(background=True))
    for _ in range(5):
        timed.run("sidebar rebuild", window._rebuild_now)
    for i in range(8):
        def open_and_close():
            window.open_url("about:blank")
        timed.run("new tab", open_and_close)
        timed.run("close tab", window.close_tab)

    for i in range(5):
        window.activate_tab(tabs[0])
        pause(0.3)
        window.put_to_sleep(tabs[3])
        wait_until(lambda: window.is_sleeping(tabs[3]))
        start = time.perf_counter()
        timed.run("wake tab", lambda: window.activate_tab(tabs[3]), settle=False)
        loaded(tabs[3].view)
        timed.ms.setdefault("wake tab: till loaded", []).append((time.perf_counter() - start) * 1000)

    with open(os.environ["ECLIPSE_BENCH_BROWSING"], "w") as f:
        json.dump(timed.report(), f, indent=1)
