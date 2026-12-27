import json

from PyQt6.QtCore import QObject, QUrl

from browser.webview import EXTENSION_CALL
from browser.ext.chrome import ChromeExtension
from browser.ext.host import EXT, USERSCRIPT, ExtensionHost, PageBridge, WorldBridge


class FakeFrame:
    """One of a page's frames, with the runtime (answering to `name`) in each world it lists."""

    def __init__(self, url, name=None, children=(), main=False):
        self._url, self.name, self._children, self.main = QUrl(url), name, list(children), main
        self.ran = []

    def url(self):
        return self._url

    def isValid(self):
        return True

    def isMainFrame(self):
        return self.main

    def children(self):
        return self._children

    def runJavaScript(self, code, world=0, callback=None):
        self.ran.append((world, code))
        if callback is not None:  # the host asking "is this you?"
            callback(self.name is not None and f"__pbFrameIs({json.dumps(self.name)})" in code)


class FakePage(QObject):
    def __init__(self, url, frames=()):
        super().__init__()
        self._url = QUrl(url)
        self.ran = []
        self._main = FakeFrame(url, children=frames, main=True)

    def url(self):
        return self._url

    def mainFrame(self):
        return self._main

    def lifecycleState(self):
        from PyQt6.QtWebEngineCore import QWebEnginePage
        return QWebEnginePage.LifecycleState.Active

    def runJavaScript(self, code, world=0, callback=None):
        self.ran.append((world, code))


class FakeBlocker:
    extension_rules = None


class FakeBrowser(QObject):
    def __init__(self, store):
        super().__init__()
        self.store = store
        self.adblock = FakeBlocker()
        self.current_tab = None


def _host(store, extensions=()):
    host = ExtensionHost(FakeBrowser(store))
    for ext_id, manifest in extensions:
        host.extensions[ext_id] = ChromeExtension(ext_id, None, {"name": ext_id, "version": "1", **manifest})
    return host


def _message(token, method, args, call_id=1, frame="top", href="https://site.com/"):
    return EXTENSION_CALL + json.dumps([token, frame, call_id, method, json.dumps(args), href])


def _answer(page):
    """The last answer the host ran in a world, as {"value": …} or {"error": …}."""
    code = page.ran[-1][1]
    return json.loads(json.loads(code[code.rindex(", ") + 2:-1]))


def test_world_call_needs_the_right_token(store):
    host = _host(store)
    world, token = host.world(EXT, "demo")
    page = FakePage("https://site.com/")
    host.world_call(page, _message("not-the-token", "storage.set", ["demo", "local", {"a": 1}]))
    assert not page.ran and not [b for b in host.bridges if isinstance(b, WorldBridge)]
    host.world_call(page, _message(token, "storage.set", ["demo", "local", {"a": 1}]))
    assert host._area("demo", "local") == {"a": 1}
    assert page.ran[-1][0] == world  # the answer goes back into that world only


def test_forged_messages_never_raise(store):
    host = _host(store)
    page = FakePage("https://evil.example/")
    for body in ("[[],0,0,0,0]", '["external","top","x","external.sendMessage","[\\"a\\",1]"]',
                 '["external","top",1,"external.sendMessage","[[],1]"]', "[1,2,3]", "{}", "null", "not json",
                 '["tok","top",true,"m","[]"]'):
        host.world_call(page, EXTENSION_CALL + body)  # must simply be ignored
    assert not page.ran


def test_world_cannot_act_for_another_extension(store):
    host = _host(store)
    _, token = host.world(EXT, "demo")
    page = FakePage("https://site.com/")
    host.world_call(page, _message(token, "storage.get", ["other-extension", "local", None]))
    assert "PermissionError" in _answer(page)["error"] and host._ext_storage.get("other-extension") is None


def test_userscripts_and_extensions_never_share_a_world(store):
    host = _host(store)
    assert host.world(EXT, "same-id") != host.world(USERSCRIPT, "same-id")
    page = FakePage("https://site.com/")
    _, us_token = host.world(USERSCRIPT, "same-id")
    host.world_call(page, _message(us_token, "storage.get", ["same-id", "local", None]))
    assert "userscripts can only use GM_*" in _answer(page)["error"]
    _, ext_token = host.world(EXT, "same-id")
    host.world_call(page, _message(ext_token, "gm.setValue", ["same-id", "k", 1], call_id=2))
    assert "GM_* functions are for userscripts" in _answer(page)["error"]


def test_content_scripts_only_get_content_script_apis(store):
    host = _host(store)
    _, token = host.world(EXT, "demo")
    page = FakePage("https://site.com/")
    host.world_call(page, _message(token, "tabs.query", ["demo", {}]))
    assert "content scripts can't use tabs.query" in _answer(page)["error"]


def test_websites_get_nothing_from_the_page_bridge(store):
    host = _host(store)
    bridge = PageBridge(host, FakePage("https://evil.example/"))
    assert "PermissionError" in bridge.call("storage.get", json.dumps(["demo", "local", None]))
    ext_page = PageBridge(host, FakePage("pbext://demo/popup.html"))
    assert json.loads(ext_page.call("storage.get", json.dumps(["demo", "local", None]))) == {"value": {}}
    assert "PermissionError" in ext_page.call("storage.get", json.dumps(["other", "local", None]))


def test_extension_pages_only_hear_their_own_events(store):
    host = _host(store)
    mine, theirs = PageBridge(host, FakePage("pbext://demo/bg.html")), PageBridge(host, FakePage("pbext://spy/bg.html"))
    heard = {"demo": [], "spy": []}
    mine.event.connect(lambda kind, _p: heard["demo"].append(kind))
    theirs.event.connect(lambda kind, _p: heard["spy"].append(kind))
    host.bridges += [mine, theirs]
    host._storage_changed("demo", "local", {"secret": {"newValue": 1}})
    assert heard["demo"] == ["storage:demo", "storage.local:demo"] and heard["spy"] == []


def test_only_recipients_can_answer_a_message(store):
    host = _host(store)
    sender, receiver, outsider = (PageBridge(host, FakePage(f"pbext://{e}/p.html")) for e in ("demo", "demo", "spy"))
    host.bridges += [sender, receiver, outsider]
    reply_id = host._m_runtime_sendMessage(sender, "demo", "hi")
    host._m_runtime_reply(outsider, "spy", reply_id, "forged")
    host._m_runtime_noReply(outsider, "spy", reply_id)
    assert reply_id in host._pending  # still waiting for the real recipient
    host._m_runtime_reply(receiver, "demo", reply_id, "real")
    assert reply_id not in host._pending


def test_ports_only_admit_who_they_were_offered_to(store):
    host = _host(store)
    opener, receiver, outsider = (PageBridge(host, FakePage(f"pbext://{e}/p.html")) for e in ("demo", "demo", "spy"))
    host.bridges += [opener, receiver, outsider]
    got = []
    outsider.event.connect(lambda kind, payload: got.append(kind))
    port_id = host._m_port_open(opener, "demo", "chat", None)
    host._m_port_accept(outsider, "spy", port_id)        # wrong extension
    host._m_port_accept(outsider, "demo", port_id)       # never offered (and not its id anyway)
    host._m_port_post(opener, "demo", port_id, "secret")
    assert got == [] and host._ports[port_id]["others"] == []
    host._m_port_accept(receiver, "demo", port_id)
    assert host._ports[port_id]["others"] == [receiver]


def test_scripting_needs_host_access_and_never_targets_other_extensions(store):
    from browser.models import Tab
    host = _host(store, [("demo", {"host_permissions": ["https://allowed.example/*"]})])

    class View:
        def __init__(self, url):
            self._page = FakePage(url)

        def page(self):
            return self._page

    for url, ok in (("https://allowed.example/x", True), ("https://other.example/", False),
                    ("pbext://another-extension/popup.html", False)):
        tab = Tab(url)
        tab.view = View(url)
        store.add_tab(tab)
        number = host._number(tab)
        caller = PageBridge(host, FakePage("pbext://demo/bg.html"))
        try:
            host._m_scripting_execute(caller, "demo", number, "1")
            allowed = True
        except PermissionError:
            allowed = False
        assert allowed == ok, url


def test_each_owner_gets_its_own_world(store):
    host = _host(store)
    worlds = {host.world(EXT, name)[0] for name in ("a", "b", "c")}
    assert len(worlds) == 3 and min(worlds) >= 10
    assert host.world(EXT, "a") == host.world(EXT, "a")


# --- Frames: a content script in a subframe speaks for that frame, never for the page --------------

def _bank(store):
    """bank.com with a cross-origin ad and a same-site login frame, the demo extension's runtime in
    all three, and its background page listening."""
    from browser.models import Tab
    host = _host(store, [("demo", {})])
    ad = FakeFrame("https://ads.evil.example/slot?x=1", name="adname")
    login = FakeFrame("https://bank.com/login", name="loginname")
    page = FakePage("https://bank.com/account", frames=[ad, login])
    background = PageBridge(host, FakePage("pbext://demo/bg.html"))
    heard = []
    background.event.connect(lambda kind, payload: heard.append((kind, json.loads(payload))))
    host.bridges.append(background)

    class View:
        def page(self):
            return page

    tab = Tab("https://bank.com/account")
    tab.view = View()
    store.add_tab(tab)
    return host, page, ad, login, heard, host._number(tab)


def _say(host, page, frame, href, method, args, call_id=1):
    host.world_call(page, _message(host.world(EXT, "demo")[1], method, args, call_id, frame, href))


def _senders(heard):
    return [payload[1] for kind, payload in heard if kind == "message:demo"]


def test_a_subframe_reports_its_own_address_and_frame(store):
    host, page, ad, login, heard, _ = _bank(store)
    _say(host, page, "adname", "https://ads.evil.example/slot?x=1", "runtime.sendMessage", ["demo", "creds?"])
    _say(host, page, "top", "https://bank.com/account", "runtime.sendMessage", ["demo", "hi"])
    ad_sender, top_sender = _senders(heard)
    assert ad_sender["url"] == "https://ads.evil.example/slot?x=1"
    assert ad_sender["origin"] == "https://ads.evil.example" and ad_sender["frameId"] > 0
    assert top_sender["url"] == "https://bank.com/account" and top_sender["frameId"] == 0
    assert top_sender["origin"] == "https://bank.com"
    # Each frame keeps its number, and another extension's world in the same frame gets the same one
    _say(host, page, "loginname", "https://bank.com/login", "runtime.sendMessage", ["demo", "x"], call_id=2)
    login_sender = _senders(heard)[-1]
    assert login_sender["frameId"] not in (0, ad_sender["frameId"])
    assert host._frame_number(page, ad) == ad_sender["frameId"]


def test_a_subframe_cant_claim_the_pages_address(store):
    host, page, ad, login, heard, _ = _bank(store)
    _say(host, page, "adname", "https://bank.com/account", "runtime.sendMessage", ["demo", "creds?"])
    assert _senders(heard) == []
    assert "isn't at that address" in ad.ran[-1][1]  # refused, and only told in its own frame
    # Nor can it say it's the top frame: that's decided by window.top in the runtime, and Python
    # only ever answers "top" in the page's main frame
    assert not any("creds" in code for _, code in page.ran)


def test_a_subframe_nobody_answers_for_is_never_served(store):
    host, page, ad, login, heard, _ = _bank(store)
    _say(host, page, "made-up-name", "https://ads.evil.example/", "storage.set", ["demo", "local", {"a": 1}])
    assert host._ext_storage.get("demo") is None and _senders(heard) == []


def test_two_frames_with_one_name_are_both_refused(store):
    host, page, ad, login, heard, _ = _bank(store)
    login.name = "adname"
    _say(host, page, "adname", "https://bank.com/login", "runtime.sendMessage", ["demo", "creds?"])
    assert not [b for b in host.bridges if isinstance(b, WorldBridge)]


def test_tabs_send_message_with_a_frame_id_reaches_only_that_frame(store):
    host, page, ad, login, heard, tab_number = _bank(store)
    for frame, href in (("top", "https://bank.com/account"), ("adname", "https://ads.evil.example/slot?x=1"),
                        ("loginname", "https://bank.com/login")):
        _say(host, page, frame, href, "hello", ["demo"])
    login_id = host._frame_number(page, login)
    background = next(b for b in host.bridges if b.extension_id == "demo")

    def reached(secret):
        return {name for name, frame in (("top", page), ("ad", ad), ("login", login))
                if any(secret in code for _, code in frame.ran)}

    host._m_tabs_sendMessage(background, "demo", tab_number, "password-1", {"frameId": login_id})
    assert reached("password-1") == {"login"}
    host._m_tabs_sendMessage(background, "demo", tab_number, "password-2", {"frameId": 0})
    assert reached("password-2") == {"top"}
    host._m_tabs_sendMessage(background, "demo", tab_number, "everyone", {})  # Chrome: every frame
    assert reached("everyone") == {"top", "ad", "login"}
    host._m_port_open(background, "demo", "port-to-login", tab_number, login_id)
    assert reached("port-to-login") == {"login"}


def test_origins_are_what_the_page_sees():
    from browser.ext.host import _origin
    assert _origin(QUrl("https://bank.com:443/a?b#c")) == "https://bank.com"
    assert _origin(QUrl("http://127.0.0.1:8000/x")) == "http://127.0.0.1:8000"
    assert _origin(QUrl("blob:https://bank.com/1234")) == "https://bank.com"
    assert _origin(QUrl("https://user:pw@bücher.example/")) == "https://xn--bcher-kva.example"
    assert _origin(QUrl("data:text/html,hi")) == _origin(QUrl("about:blank")) == "null"


def test_tabs_on_removed_fires_once_per_tab(store):
    from browser.models import Tab
    host = _host(store)
    background = PageBridge(host, FakePage("pbext://demo/bg.html"))
    removed = []
    background.event.connect(lambda kind, payload: kind == "tabs.removed" and removed.append(json.loads(payload)[0]))
    host.bridges.append(background)
    tab = Tab("https://site.com/")
    store.add_tab(tab)
    number = host._number(tab)
    host.tab_removed(tab)
    host.tab_removed(tab)  # (closed, then its folder deleted, say)
    assert removed == [number] and host._number(tab) != number


def test_an_extension_only_knows_where_the_tabs_it_may_see_are(store):
    """As in Chrome, a tab's address and title are only an extension's with the tabs permission or host access to
    its page: every extension had every tab's, across all Spaces, and each page as you went."""
    from browser.models import Tab
    host = _host(store, [("plain", {}), ("site", {"host_permissions": ["https://allowed.example/*"]}),
                         ("tabs", {"permissions": ["tabs"]})])
    for url in ("https://allowed.example/a", "https://bank.example/statement"):
        store.add_tab(Tab(url, "Title of " + url))
    caller = PageBridge(host, FakePage("pbext://plain/bg.html"))

    def seen(ext_id, query=None):
        return sorted(t.get("url", "-") for t in host._m_tabs_query(caller, ext_id, query or {})
                      if t["id"] in {host._number(x) for x in store.all_tabs() if x.url.endswith(("/a", "/statement"))})
    assert seen("plain") == ["-", "-"]  # (the tabs are there; where they are isn't its to know)
    assert seen("site") == ["-", "https://allowed.example/a"]
    assert seen("tabs") == ["https://allowed.example/a", "https://bank.example/statement"]
    assert seen("plain", {"url": "https://bank.example/*"}) == []  # (nor found by searching for it)
    assert all("title" not in t or "allowed" in t["title"] for t in host._m_tabs_query(caller, "site", {})
               if t.get("title", "").startswith("Title of"))


def test_an_extension_only_fetches_across_sites_it_has_access_to(store):
    """Chrome lets an extension skip CORS for its hosts only: here any extension page could read any site through
    Python (your router's admin page, a server on this Mac)."""
    import pytest
    host = _host(store, [("site", {"host_permissions": ["https://api.allowed.example/*"]}), ("plain", {})])
    fetched = []
    host._m_gm_xhr = lambda bridge, ext_id, details, allowed=None: fetched.append(details["url"]) or 1
    for ext_id in ("site", "plain"):
        caller = PageBridge(host, FakePage(f"pbext://{ext_id}/bg.html"))
        # (and an address that only looks like the host it may reach: "?" and "@" end a host)
        for url in ("https://api.allowed.example/v1", "http://192.168.1.1/admin",
                    "https://192.168.1.1?.api.allowed.example/", "https://192.168.1.1#.api.allowed.example/"):
            try:
                host._m_net_fetch(caller, ext_id, {"url": url})
            except PermissionError:
                pass
    assert fetched == ["https://api.allowed.example/v1"]


def test_a_removed_or_turned_off_extensions_open_pages_can_do_nothing(store):
    """Its options tab, or a page its content scripts were in, kept every API after it was removed, and a removed
    one's storage came back from its next save."""
    import pytest
    host = _host(store, [("demo", {})])
    caller = PageBridge(host, FakePage("pbext://demo/options.html"))
    host.dispatch(caller, "storage.set", ["demo", "local", {"a": 1}])
    host.extensions["demo"].enabled = False
    with pytest.raises(PermissionError):
        host.dispatch(caller, "storage.set", ["demo", "local", {"b": 2}])
    host.extensions["demo"].enabled = True
    import tempfile
    from pathlib import Path
    host.extensions["demo"].path = Path(tempfile.mkdtemp())
    host.remove_extension("demo")
    with pytest.raises(PermissionError):
        host.dispatch(caller, "storage.get", ["demo", "local", None])


def test_a_wildcard_host_pattern_stops_at_the_end_of_the_host():
    import re
    from browser.ext.patterns import match_pattern
    source = match_pattern("https://*.example.com/*")
    assert re.search(source, "https://api.example.com/x") and re.search(source, "https://example.com/")
    for url in ("https://192.168.1.1?.example.com/", "https://192.168.1.1#.example.com/",
                "https://evil.test@x.example.com/", "https://evil.test/?.example.com/"):
        assert not re.search(source, url), url
    anything = match_pattern("*://*/*")
    assert re.search(anything, "https://a.test/b")


def test_active_tab_is_only_for_the_tab_you_invoked_it_on_and_never_your_files(store):
    """activeTab was treated as standing access to whatever tab was current (an extension's timer could script every
    page you looked at), and it reached file:// pages too."""
    import pytest
    from browser.models import Tab, TODAY

    class View:
        def __init__(self, page):
            self._page = page

        def page(self):
            return self._page
    host = _host(store, [("act", {"permissions": ["activeTab"]})])
    space = store.active_space
    bank = Tab("https://bank.example/")
    bank.view = View(FakePage("https://bank.example/"))
    notes = Tab("file:///Users/me/notes.txt")
    notes.view = View(FakePage("file:///Users/me/notes.txt"))
    store.add_tab(bank, TODAY, space)
    store.add_tab(notes, TODAY, space)
    host.browser.current_tab = bank
    ext = host.extensions["act"]
    assert not host._sees_tab("act", bank)
    with pytest.raises(PermissionError):
        host._scriptable_page("act", host._number(bank))  # (current, but never invoked)
    host.grant_active_tab("act", bank)  # (you clicked its button on the bank's page)
    assert host._sees_tab("act", bank) and host._scriptable_page("act", host._number(bank))
    bank.url = "https://elsewhere.example/"  # (the tab went to another site: the grant's over)
    assert not host._active_tab(ext, bank)
    host.browser.current_tab = notes
    host.grant_active_tab("act", notes)
    with pytest.raises(PermissionError):
        host._scriptable_page("act", host._number(notes))


def test_an_extension_learns_no_page_addresses_it_has_no_access_to(store):
    """sender.tab carried the top page's address and title to a content script's extension (in an ad's frame on a
    bank's page), and a webRequest listener on an analytics host got every page you went to that loaded it. And any
    extension could download any address, your files included, with no downloads permission."""
    import pytest
    host = _host(store, [("ads", {"host_permissions": ["*://*.analytics.example/*"],
                                  "permissions": ["webRequest"]}), ("dl", {"permissions": ["downloads"]})])
    sent = []

    class Bridge:
        def send(self, name, args):
            sent.append(args[1])
    bridge = Bridge()
    host.bridges.add(bridge) if isinstance(host.bridges, set) else host.bridges.append(bridge)
    host.web_request_listeners[1] = {"ext": "ads", "event": "onBeforeRequest", "urls": [r".*"], "types": None,
                                     "tab": None, "headers": False, "body": False, "bridge": bridge,
                                     "access": host.extensions["ads"].host_patterns}

    class Info:
        def requestUrl(self): return QUrl("https://t.analytics.example/collect")
        def resourceType(self): return 0
        def firstPartyUrl(self): return QUrl("https://bank.example/account")
        def initiator(self): return QUrl("https://bank.example")
        def requestMethod(self): return b"GET"
    host.observe_request(Info())
    assert sent and sent[0]["documentUrl"] is None and sent[0]["initiator"] is None
    caller = PageBridge(host, FakePage("pbext://ads/bg.html"))
    with pytest.raises(PermissionError):
        host._m_downloads_download(caller, "ads", {"url": "https://a.example/f.zip"})  # (no downloads permission)
    dl = PageBridge(host, FakePage("pbext://dl/bg.html"))
    with pytest.raises(PermissionError):
        host._m_downloads_download(dl, "dl", {"url": "file:///Users/me/secret.txt"})


def test_a_page_cant_put_up_install_box_after_install_box_and_a_removed_userscript_can_do_nothing(store, monkeypatch):
    """Any page sending you to a .user.js (again and again, or by a redirect) put up an install box each time. And a
    userscript removed while its page was open kept its GM_ calls, writing its values back after they'd gone."""
    from PyQt6.QtWebEngineCore import QWebEnginePage
    from browser.ext import host as host_module
    host = _host(store)
    offered = []
    monkeypatch.setattr(host_module.QTimer, "singleShot", lambda ms, fn: offered.append(fn))
    url = QUrl("https://evil.example/x.user.js")
    kinds = QWebEnginePage.NavigationType
    assert not host._offer_install(url, kinds.NavigationTypeRedirect)  # (not chosen: it opens as text)
    assert not host._offer_install(url, kinds.NavigationTypeOther)
    assert host._offer_install(url, kinds.NavigationTypeLinkClicked)
    assert not host._offer_install(url, kinds.NavigationTypeLinkClicked)  # (again straight away: not again)
    assert len(offered) == 1
    page = FakePage("https://site.com/")
    _, token = host.world(USERSCRIPT, "gone-script")
    host.world_call(page, _message(token, "gm.setValue", ["gone-script", "k", 1]))
    assert "turned off or removed" in _answer(page)["error"]


def test_a_port_offered_to_a_page_that_moved_on_closes(store):
    """A port opened to a page that navigated before answering stayed open for good, waiting for it."""
    host = _host(store)
    opener, receiver = (PageBridge(host, FakePage("pbext://demo/p.html")) for _ in range(2))
    host.bridges += [opener, receiver]
    told = []
    opener.event.connect(lambda kind, payload: told.append(kind))
    port_id = host._m_port_open(opener, "demo", "chat", None)
    assert port_id in host._ports
    host._forget_bridge(receiver)  # (its page went somewhere else before it accepted)
    assert port_id not in host._ports and f"port.disconnect:{port_id}" in told


def test_a_removed_extensions_open_page_stops_hearing_requests_and_gm_open_in_tab_opens_web_pages_only(store):
    """Removed (or turned off) with its options page still open, an extension's webRequest listener went on being told
    every request it matched. And GM_openInTab opened anything: another extension's own pages, your files."""
    import pytest
    host = _host(store, [("ads", {"host_permissions": ["*://*.example/*"], "permissions": ["webRequest"]})])
    sent = []

    class Bridge:
        def send(self, name, args):
            sent.append(args[1])
    bridge = Bridge()
    host.bridges.add(bridge) if isinstance(host.bridges, set) else host.bridges.append(bridge)
    host.web_request_listeners[1] = {"ext": "ads", "event": "onBeforeRequest", "urls": [r".*"], "types": None,
                                     "tab": None, "headers": False, "body": False, "bridge": bridge,
                                     "access": host.extensions["ads"].host_patterns}

    class Info:
        def requestUrl(self): return QUrl("https://t.example/collect")
        def resourceType(self): return 0
        def firstPartyUrl(self): return QUrl("https://a.example/")
        def initiator(self): return QUrl("https://a.example")
        def requestMethod(self): return b"GET"
    host._removed.add("ads")
    host.observe_request(Info())
    assert sent == [] and 1 not in host.web_request_listeners
    opened = []
    host.browser.open_url = lambda url, background=False: opened.append(url)
    page = PageBridge(host, FakePage("https://site.example/a"))
    for bad in ("pbext://other/options.html", "file:///Users/me/.ssh/id_rsa", "javascript:alert(1)"):
        with pytest.raises(PermissionError):
            host._m_gm_openInTab(page, "s", bad, True)
    host._m_gm_openInTab(page, "s", "/b", True)
    assert opened == ["https://site.example/b"]


def test_a_tabs_extension_page_gets_a_fresh_connection_when_it_loads_again(store):
    """One connection for the tab's page through every load: an options page's ports stayed open when it reloaded
    (its background never told, a native helper left running for each), and when the tab went from one extension's
    page to another's, the first one's port messages and replies went on to the second."""
    from PyQt6.QtWebChannel import QWebChannel
    host = _host(store)
    tab_page = FakePage("pbext://demo/options.html")
    background = PageBridge(host, FakePage("pbext://demo/bg.html"))
    first = PageBridge(host, tab_page)
    channel = QWebChannel()
    channel.registerObject("pbHost", first)
    host.bridges += [background, first]
    told = []
    background.event.connect(lambda kind, payload: told.append(kind))
    port_id = host._m_port_open(first, "demo", "chat", None)
    host._m_port_accept(background, "demo", port_id)
    host._new_document(tab_page, channel)  # (it loaded again)
    assert port_id not in host._ports and f"port.disconnect:{port_id}" in told
    fresh = [b for b in host.bridges if b.page is tab_page]
    assert len(fresh) == 1 and fresh[0] is not first and channel.registeredObjects()["pbHost"] is fresh[0]


def test_an_answer_may_take_as_long_as_it_likes_once_its_coming(store, qapp, monkeypatch):
    from PyQt6.QtTest import QTest
    from browser.ext import host_messages
    monkeypatch.setattr(host_messages, "REPLY_TIMEOUT_MS", 20)
    host = _host(store)
    sender, receiver = (PageBridge(host, FakePage("pbext://demo/p.html")) for _ in range(2))
    host.bridges += [sender, receiver]
    silent = host._m_runtime_sendMessage(sender, "demo", "hi")
    slow = host._m_runtime_sendMessage(sender, "demo", "unlock")
    host._m_runtime_willReply(receiver, "demo", slow)
    QTest.qWait(80)
    assert silent not in host._pending and slow in host._pending
    host._no_answer_from(receiver)  # (its page went)
    assert not host._pending


def test_an_extension_updated_while_its_off_still_starts_when_turned_on(store):
    host = _host(store, [("demo", {"background": {"service_worker": "b.js"}})])
    started = []
    ext = host.extensions["demo"]
    ext.enabled = False
    host.profiles = [None]
    host.attach_page = lambda *a, **k: started.append(1)
    host.start_background(ext)
    assert not started and not host.backgrounds


def test_scripts_named_in_other_alphabets_have_ids_of_their_own():
    from browser.ext.userscripts import script_id
    assert script_id("My Script", "https://me.example") == "https-me-example-my-script"  # (as they were)
    assert len({script_id("翻訳", ""), script_id("検索", ""), script_id("", "")}) == 3
    long = "a" * 90
    assert script_id(long + "1", "") != script_id(long + "2", "") and len(script_id(long, "")) <= 80


def test_a_page_matches_at_any_of_its_parts():
    from browser.ext.patterns import match_pattern, matches
    exact = [match_pattern("https://a.example/page")]
    assert matches("https://a.example/page", exact) and matches("https://a.example/page#top", exact)
    assert not matches("https://a.example/page2", exact) and not matches("https://a.example/page?x#top", exact)
