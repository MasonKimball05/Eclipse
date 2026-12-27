# Watch This Page: what counts as a change, when to look again, what's kept, and what you're told. (Loading pages
# in the background is the window's: the live tests drive it.)

import time

from browser import page_watch
from browser.page_watch import (INTERVALS, MAX_TEXT, Watcher, changed, clean_watch, diff_summary, next_delay,
                                normalize)


# --- What counts as a change -----------------------------------------------------------------------------

def test_noise_isnt_a_change():
    before = "Posted 3 minutes ago · 1,204 views · 12 comments\nUpdated Oct 27, 2026 at 10:42 AM\nPrice: $299"
    after = "Posted 4 minutes ago · 1,388 views · 15 comments\nUpdated Oct 28, 2026 at 9:05 AM\nPrice:   $299"
    assert normalize(before) == normalize(after)
    assert not changed(before, after)
    assert not changed("Last updated 2026-10-27T10:42:00Z", "Last updated 2026-10-28T09:01:13Z")
    assert not changed("just now", "an hour ago") and not changed("Seen 28/10/2026", "Seen 29/10/2026")


def test_a_real_change_is():
    assert changed("Price: $299", "Price: $249")
    assert changed("In stock: no", "In stock: yes")
    assert changed("Version 1.4.2", "Version 1.5.0")
    assert changed("3 seats left", "1 seat left")


def test_the_plain_summary_says_what_changed():
    assert diff_summary("Acme Phone\nPrice: $299\nShips soon", "Acme Phone\nPrice: $249\nShips soon") == "“$299” → “$249”"
    assert diff_summary("A\nB", "A\nB\nNew item: kites") == "Added: “New item: kites”"
    assert diff_summary("A\nGone line\nB", "A\nB") == "Removed: “Gone line”"
    many = diff_summary("a\nb\nc", "x\ny\nz\nw")
    assert many.startswith("4 lines added, 3 removed") and "“x”" in many
    assert len(diff_summary("x", "y" * 500)) < 140


# --- When to look again ------------------------------------------------------------------------------------

def test_backoff_doubles_on_errors_and_stops_at_a_day():
    assert next_delay(30, 0) == 30 * 60
    assert [next_delay(30, n) // 60 for n in range(1, 7)] == [60, 120, 240, 480, 960, 1440]
    assert next_delay(1440, 3) == 24 * 3600 and next_delay(15, 0) == 15 * 60


def test_intervals_are_kept_between_a_quarter_hour_and_a_day():
    assert INTERVALS[0] == 15 and INTERVALS[-1] == 1440
    assert clean_watch({"url": "https://a.example/", "interval": 1})["interval"] == 15
    assert clean_watch({"url": "https://a.example/", "interval": 99999})["interval"] == 1440


# --- What's kept -------------------------------------------------------------------------------------------

def test_watches_round_trip_and_odd_ones_are_dropped():
    watch = clean_watch({"id": "w1", "url": "https://shop.example/phone", "title": "Phone", "selector": "#price",
                         "text": "$299", "interval": 60, "paused": True, "failures": 2, "due": 5.0,
                         "before": "a", "after": "b", "summary": "Price dropped", "changed": 4.0})
    assert clean_watch(dict(watch)) == watch
    assert clean_watch({"url": "javascript:alert(1)"}) is None and clean_watch({"url": "file:///etc/hosts"}) is None
    assert clean_watch("nonsense") is None
    assert len(clean_watch({"url": "https://a.example/", "text": "x" * (MAX_TEXT * 2)})["text"]) == MAX_TEXT
    fresh = clean_watch({"url": "https://a.example/"})
    assert fresh["id"] and fresh["interval"] == 30 and fresh["text"] is None and not fresh["paused"]


class _Store:
    def __init__(self):
        self.settings, self.saved = {}, 0

    def schedule_save(self):
        self.saved += 1


class _Notifications:
    def __init__(self):
        self.shown = []

    def present(self, profile, notice):
        self.shown.append(notice)


def _looked(watcher, watch_id, data):
    """What check() ends with: the page's answer, for the watch being looked at."""
    watcher.busy = watch_id
    watcher._result(watch_id, data)


class _Window:
    def __init__(self):
        self.store, self.notifications, self.profile = _Store(), _Notifications(), None

    def assistant(self):
        return None

    def feature(self, name):
        return None  # (no Claude: the plain summary)


def test_first_look_is_the_baseline_then_changes_are_kept_and_told(qapp):
    window = _Window()
    watcher = Watcher(window, start=False)
    watch = watcher.add("https://shop.example/phone", "Acme Phone")
    assert window.store.settings["page_watches"][0]["url"] == "https://shop.example/phone"
    assert watcher.add("https://shop.example/phone", "Again") is None  # (already watched)
    _looked(watcher, watch["id"], {"text": "Acme Phone\nPrice: $299\n3 minutes ago"})
    assert watcher.get(watch["id"])["text"].endswith("3 minutes ago") and window.notifications.shown == []
    _looked(watcher, watch["id"], {"text": "Acme Phone\nPrice: $299\n9 minutes ago"})
    assert window.notifications.shown == []  # (only noise moved)
    _looked(watcher, watch["id"], {"text": "Acme Phone\nPrice: $249\n1 minute ago"})
    kept = watcher.get(watch["id"])
    assert "$299" in kept["before"] and "$249" in kept["after"] and kept["summary"] == "“$299” → “$249”"
    notice = window.notifications.shown[0]
    assert "Acme Phone" in notice.title() and notice.message() == "“$299” → “$249”"
    assert notice.origin().host() == "shop.example"


def test_errors_back_off_and_a_success_resets(qapp):
    import time
    window = _Window()
    watcher = Watcher(window, start=False)
    watch = watcher.add("https://shop.example/", "Shop", interval=30)
    for n in range(1, 4):
        before = time.time()
        _looked(watcher, watch["id"], {"error": "Couldn't load it"})
        kept = watcher.get(watch["id"])
        assert kept["failures"] == n and kept["error"] == "Couldn't load it"
        assert abs(kept["due"] - (before + next_delay(30, n))) < 5
    _looked(watcher, watch["id"], {"text": "fine"})
    assert watcher.get(watch["id"])["failures"] == 0 and watcher.get(watch["id"])["error"] == ""


def test_due_watches_go_one_at_a_time_and_paused_ones_wait(qapp):
    window = _Window()
    watcher = Watcher(window, start=False)
    checked = []
    watcher.check = lambda watch: (checked.append(watch["id"]), setattr(watcher, "busy", watch["id"]))
    a = watcher.add("https://a.example/", "A")
    b = watcher.add("https://b.example/", "B")
    watcher.set_paused(a["id"], True)
    watcher.tick()
    watcher.tick()  # (still busy with the first)
    assert checked == [b["id"]]
    watcher.remove(b["id"])
    assert [w["id"] for w in window.store.settings["page_watches"]] == [a["id"]]


def test_the_check_script_follows_a_selection_or_reads_the_page():
    script = page_watch.read_script("#price > span:nth-of-type(2)", "$299")
    assert '"#price > span:nth-of-type(2)"' in script and '"$299"' in script
    assert "null" in page_watch.read_script(None, None)


def test_a_late_answer_from_a_look_thats_over_is_ignored(qapp):
    window = _Window()
    watcher = Watcher(window, start=False)
    watch = watcher.add("https://shop.example/", "Shop")
    _looked(watcher, watch["id"], {"error": "It took too long to load"})  # (timed out)
    watcher._result(watch["id"], {"text": "the page answering after all"})
    assert watcher.get(watch["id"])["text"] is None and watcher.get(watch["id"])["failures"] == 1


class _FakePage:
    """A QWebEnginePage stand-in: which profile it was made with, and loads the test drives."""
    made = []

    def __init__(self, profile, parent):
        from PyQt6.QtCore import QObject, pyqtSignal

        class Signals(QObject):
            loadStarted = pyqtSignal()
            loadFinished = pyqtSignal(bool)
        self.signals = Signals()
        self.loadStarted, self.loadFinished = self.signals.loadStarted, self.signals.loadFinished
        self.profile = profile
        self.loading = False
        _FakePage.made.append(self)

    def isLoading(self):
        return self.loading

    def url(self):
        from PyQt6.QtCore import QUrl
        return QUrl("https://www.shop.example/there")

    def setAudioMuted(self, muted):
        pass

    def load(self, url):
        pass

    def runJavaScript(self, script, world, callback):
        callback({"text": "the page"})

    def deleteLater(self):
        pass


def test_a_watch_loads_with_its_spaces_profile_and_a_first_load_given_up_isnt_a_failure(qapp, monkeypatch):
    """Loaded in the default profile, a page you're only signed in to in another Space was read signed out. And a
    first load given up for another (a sign-in's redirect) counted as a failure, backing off further each look."""
    from PyQt6.QtCore import QTimer
    from tests.live.live_helpers import wait_until
    monkeypatch.setattr(page_watch.webengine, "new_page", _FakePage)
    monkeypatch.setattr(page_watch, "SETTLE_MS", 300)  # (longer than the wait after a failed load)
    monkeypatch.setattr(page_watch, "ABANDONED_MS", 100)
    window = _Window()
    window.profile = "default-profile"
    window.profile_named = lambda name: f"profile:{name}"
    watcher = Watcher(window, start=False)
    watch = watcher.add("https://mail.example/inbox", "Inbox", profile="work")
    watcher.check(watch)
    page = _FakePage.made[-1]
    assert page.profile == "profile:work"
    page.loadFinished.emit(False)  # (given up for the redirect's load)
    page.loadStarted.emit()
    page.loadFinished.emit(True)  # (and the page settling longer than the wait after the failed one)
    assert wait_until(lambda: watcher.busy is None, 2)
    kept = watcher.get(watch["id"])
    assert kept["failures"] == 0 and kept["text"] == "the page"
    # The redirect's load started before the first said it failed, and is still going at the end of the wait
    watcher.check(kept)
    page = _FakePage.made[-1]
    page.loading = True
    page.loadFinished.emit(False)
    from tests.live.live_helpers import pause
    pause(0.3)
    assert watcher.busy is not None  # (not given up)
    page.loading = False
    page.loadFinished.emit(True)
    assert wait_until(lambda: watcher.busy is None, 2) and watcher.get(watch["id"])["failures"] == 0
    # A load that fails with nothing after it still counts
    kept["due"] = 0
    watcher.check(kept)
    _FakePage.made[-1].loadFinished.emit(False)
    assert wait_until(lambda: watcher.busy is None, 2) and watcher.get(watch["id"])["failures"] == 1
    # Each look's timer goes with it
    qapp.sendPostedEvents(None, 52)  # (QEvent.DeferredDelete)
    assert len(watcher.findChildren(QTimer)) <= 1


def test_a_watched_pages_notice_goes_to_that_page_not_another_on_its_site(qapp):
    """Matched by site, the banner's tab was the shop's home page, and clicking it went there, with the watched page
    opened behind it."""
    from types import SimpleNamespace
    from browser import notify
    home = SimpleNamespace(url="https://shop.example/", view=None)
    item = SimpleNamespace(url="https://shop.example/item/123", view=None)
    store = SimpleNamespace(all_tabs=lambda: [home, item], visible_tabs=lambda: [home, item])
    center = SimpleNamespace(browser=SimpleNamespace(store=store))
    notice = page_watch._Notice(None, {"url": "https://shop.example/item/123", "title": "Item", "summary": ""})
    assert notify.NotificationCenter._tab_for(center, None, notice) is item
    store.all_tabs = lambda: [home]
    assert notify.NotificationCenter._tab_for(center, None, notice) is None  # (click() opens it)


class _Asked:
    def __init__(self):
        from PyQt6.QtCore import QObject, pyqtSignal

        class Request(QObject):
            finished = pyqtSignal(str)
            failed = pyqtSignal(str)
        self.prompts, self.requests, self.Request = [], [], Request

    def ask(self, prompt):
        self.prompts.append(prompt)
        request = self.Request()
        self.requests.append(request)
        return request


def test_a_scheduled_question_is_asked_every_look_and_its_answer_told(qapp):
    window = _Window()
    claude = _Asked()
    window.assistant = lambda: claude
    watcher = Watcher(window, start=False)
    watch = watcher.add("https://news.example/", "News", interval=1440, question="What's the top story?")
    assert watch is not None and watch["question"] == "What's the top story?"
    assert watcher.find("https://news.example/") is None  # (a question isn't a watch for changes: both can be)
    assert watcher.add("https://news.example/", "News") is not None
    _looked(watcher, watch["id"], {"text": "Top story: a comet."})
    assert "Top story: a comet." in claude.prompts[0] and claude.prompts[0].rstrip().endswith("What's the top story?")
    claude.requests[0].finished.emit("**A comet** is coming.")
    kept = watcher.get(watch["id"])
    assert kept["answer"] == "**A comet** is coming." and kept["answered"]
    notice = window.notifications.shown[-1]
    assert notice.title().startswith("News: What's the top story") and notice.message() == "A comet is coming."
    _looked(watcher, watch["id"], {"text": "Top story: a comet."})  # (the same page: asked again all the same)
    assert len(claude.prompts) == 2


def test_a_scheduled_question_without_claude_says_why(qapp):
    window = _Window()
    watcher = Watcher(window, start=False)
    watch = watcher.add("https://news.example/", "News", question="Anything new?")
    _looked(watcher, watch["id"], {"text": "page"})
    assert "Claude" in watcher.get(watch["id"])["error"] and window.notifications.shown == []


def test_a_scheduled_question_that_couldnt_be_asked_is_tried_again_soon(qapp):
    """One slow answer, or Wi-Fi not up yet as the Mac woke, and a daily question waited until tomorrow."""
    window = _Window()
    ai = _Asked()
    window.assistant = lambda: ai
    watcher = Watcher(window, start=False)
    watch = watcher.get(watcher.add("https://bank.example/", "Bank", interval=1440, question="What did I spend?")["id"])
    wait = lambda: watch["due"] - time.time()
    _looked(watcher, watch["id"], {"error": "Couldn't load it"})
    assert wait() < 700
    _looked(watcher, watch["id"], {"text": "Balance: $12"})
    ai.requests[-1].failed.emit("Claude took too long")
    assert wait() < 700 and watch["failures"] == 2
    for _ in range(4):
        _looked(watcher, watch["id"], {"text": "Balance: $12"})
        ai.requests[-1].finished.emit("  ")  # (nothing at all, said as a failure too)
    assert wait() > 80_000  # (not for ever)
    _looked(watcher, watch["id"], {"text": "Balance: $12"})
    ai.requests[-1].finished.emit("Twelve dollars")
    assert watch["failures"] == 0 and watch["error"] == ""
    assert watch["text"] is None and "Balance" not in str(window.store.settings)  # (the page itself isn't kept)


def test_a_long_question_is_scheduled_once(qapp):
    watcher = Watcher(_Window(), start=False)
    long = "Tell me about this. " * 400
    assert watcher.add("https://news.example/", "News", question=long) is not None
    assert watcher.add("https://news.example/", "News", question=long) is None


def test_versions_and_words_like_months_are_changes():
    for before, after in (("Version 3.12.10", "Version 3.12.11"), ("26.1.10", "26.1.12"), ("Market 45", "Market 99"),
                          ("Only 3 marked down", "Only 9 marked down"), ("12 decks left", "2 decks left")):
        assert changed(before, after), before
    for before, after in (("5 March 2026", "6 March 2026"), ("Updated Sept. 3, 2026", "Updated Oct. 4, 2026"),
                          ("05.03.2026", "06.03.2026"), ("3/4/26", "3/5/26"), ("May 3rd", "May 4th")):
        assert not changed(before, after), before


def test_an_empty_page_or_a_sign_in_isnt_the_page_changing(qapp):
    window = _Window()
    watcher = Watcher(window, start=False)
    watch = watcher.add("https://shop.example/", "Shop")["id"]
    look = lambda text, landed="shop.example": _looked(watcher, watch, {"text": text, "landed": landed})  # noqa: E731
    look("Openings: 3")
    look("  ")
    assert watcher.get(watch)["text"] == "Openings: 3" and "empty" in watcher.get(watch)["error"]
    look("Please sign in", "login.example")
    kept = clean_watch(watcher.get(watch))
    assert kept["text"] == "Openings: 3" and "login.example" in kept["error"] and kept["landed"] == "shop.example"
    assert window.notifications.shown == []
    look("Openings: 4")
    assert len(window.notifications.shown) == 1 and watcher.get(watch)["summary"] == "“3” → “4”"
