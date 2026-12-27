# chrome.tabs, webRequest, menus, scripting and the rest of what an extension asks about pages. (A part of
# ExtensionHost, kept in a file of its own: host.py's ExtensionHost takes it in. Its methods use ExtensionHost's own
# attributes as if they were written there.)

import json
import time
from pathlib import Path

from PyQt6.QtCore import QUrl

from .. import storage, webengine
from . import chrome
from .host_bridges import _site_origin, EXT
from .netrules import TYPES
from .patterns import match_pattern, matches
from .ui import add_extension_menu_items


class TabCalls:
    def _number(self, tab) -> int:
        if tab.id not in self._tab_ids:
            self._tab_ids[tab.id] = next(self._tab_numbers)
        return self._tab_ids[tab.id]

    def _tab_by_number(self, number):
        if number is None:
            return self.browser.current_tab
        tab_id = next((k for k, v in self._tab_ids.items() if v == number), None)
        return self.store.find_tab(tab_id) if tab_id else None

    def _tab_of(self, page):
        return next((t for t in self.store.all_tabs()
                     if t.view is not None and getattr(t.view, "page", None) and t.view.page() is page), None)

    def grant_active_tab(self, ext_id, tab):
        """You invoked the extension (its toolbar button, a menu item of its, its shortcut) on `tab`: with activeTab,
        it may see and script that tab, until the tab goes to another site (as in Chrome). Not before: activeTab
        on whatever tab was current let an extension read every page you looked at."""
        if tab is not None:
            self._active_grants[ext_id] = (tab, _site_origin(tab.url or ""))

    def _active_tab(self, ext, tab) -> bool:
        grant = self._active_grants.get(ext.id) if ext.has_permission("activeTab") else None
        if grant is None or tab is None or grant[0] is not tab:
            return False
        origin = _site_origin(tab.url or "")
        return bool(origin) and origin == grant[1]

    def _sees_tab(self, ext_id, tab) -> bool:
        """Whether this extension may know where a tab is and what it's called: as in Chrome, with the tabs
        permission, host access to its page, or activeTab on the tab you're on. Without, every extension had every
        tab's address and title, and each page you went to, as you went."""
        ext = self.extensions.get(ext_id)
        if ext is None:
            return False
        if ext.has_permission("tabs") or self._active_tab(ext, tab):
            return True
        return (tab.url or "").startswith(("http://", "https://")) and ext.has_host_access(tab.url)

    def tab_info(self, tab, ext_id=None) -> dict:
        """A tab as chrome.tabs has it; for `ext_id`, without where it is unless it may know (_sees_tab)."""
        info = self._tab_info(tab)
        if ext_id is not None and not self._sees_tab(ext_id, tab):
            for key in self.PRIVATE_TAB_FIELDS:
                info.pop(key, None)
        return info

    def _tab_info(self, tab) -> dict:
        page = tab.view.page() if tab.view is not None and hasattr(tab.view, "page") else None
        discarded = page is not None and webengine.is_asleep(page)
        return {"id": self._number(tab), "index": 0, "windowId": 1, "active": tab is self.browser.current_tab,
                "highlighted": tab is self.browser.current_tab, "pinned": False, "url": tab.url,
                "title": tab.title or tab.url, "favIconUrl": "", "status": "complete", "incognito": False,
                "audible": False, "discarded": discarded or page is None, "autoDiscardable": True,
                "mutedInfo": {"muted": False}, "groupId": -1}

    def _m_tabs_query(self, bridge, ext_id, info):
        tabs = [t for t in self.store.all_tabs() if not t.url.startswith("note:")]
        if info.get("active") or info.get("highlighted"):
            tabs = [t for t in tabs if t is self.browser.current_tab]
        if "url" in info or info.get("title"):
            tabs = [t for t in tabs if self._sees_tab(ext_id, t)]  # (a search by where they are: only those it may know)
        if "url" in info:
            includes = [match_pattern(p) for p in ([info["url"]] if isinstance(info["url"], str) else info["url"])]
            tabs = [t for t in tabs if matches(t.url, [r for r in includes if r])]
        if info.get("title"):
            needle = info["title"].replace("*", "").lower()
            tabs = [t for t in tabs if needle in (t.title or "").lower()]
        return [dict(self.tab_info(t, ext_id), index=i) for i, t in enumerate(tabs)]

    def _m_tabs_get(self, bridge, ext_id, number):
        tab = self._tab_by_number(number)
        if tab is None:
            raise LookupError(f"No tab with id: {number}")
        return self.tab_info(tab, ext_id)

    def _m_tabs_current(self, bridge, ext_id):
        tab = self._tab_of(bridge.page)
        return self.tab_info(tab, ext_id) if tab else None

    def _not_another_extension(self, url: QUrl, ext_id):
        if url.scheme() == "pbext" and url.host() != ext_id:
            raise PermissionError("can't open another extension's pages")
        if url.scheme() == "javascript":  # would run in that page without its host permission
            raise PermissionError("can't open javascript: URLs")
        if url.scheme() == "file":  # (then read it with its content script: a file of yours, ~/.ssh say)
            raise PermissionError("can't open files on this Mac")

    def _m_tabs_create(self, bridge, ext_id, props):
        url = bridge.page.url().resolved(QUrl(props.get("url") or "")) if props.get("url") else QUrl()
        self._not_another_extension(url, ext_id)
        tab = self.browser.open_url(url.toString() or "about:blank", background=props.get("active") is False)
        return self.tab_info(tab, ext_id)

    def _m_tabs_update(self, bridge, ext_id, number, props):
        tab = self._tab_by_number(number)
        if tab is None:
            raise LookupError(f"No tab with id: {number}")
        if props.get("url"):
            target = bridge.page.url().resolved(QUrl(props["url"]))
            self._not_another_extension(target, ext_id)
            view = self.browser._ensure_view(tab, load=False)
            view.load(target)
        if props.get("reload") and tab.view is not None:
            tab.view.reload()
        if props.get("active") or props.get("highlighted"):
            self.browser.activate_tab(tab)
        return self.tab_info(tab, ext_id)

    def _m_tabs_remove(self, bridge, ext_id, numbers):
        for number in numbers:
            tab = self._tab_by_number(number)
            if tab is not None:
                self.browser.close_tab(tab)

    # Called by the window as tabs change
    def tab_updated(self, tab, **changes):
        # Each extension told only what it may know of the tab (_sees_tab)
        for ext_id in {b.extension_id for b in self.bridges if b.extension_id}:
            told = changes if self._sees_tab(ext_id, tab) else \
                {k: v for k, v in changes.items() if k not in self.PRIVATE_TAB_FIELDS}
            if told:
                self.broadcast("tabs.updated", [self._number(tab), told, self.tab_info(tab, ext_id)],
                               only_extension=ext_id)

    def tab_activated(self, tab):
        if self._has_extension_pages():
            self.broadcast("tabs.activated", [{"tabId": self._number(tab), "windowId": 1}])

    def tab_removed(self, tab):
        # Closed, archived or deleted: said once, and its number is never handed out again (as in Chrome)
        number = self._tab_ids.pop(tab.id, None)
        if number is not None and self._has_extension_pages():
            self.broadcast("tabs.removed", [number, {"windowId": 1, "isWindowClosing": False}])

    def _has_extension_pages(self) -> bool:
        return any(b.extension_id for b in self.bridges)

    def _m_webRequest_listen(self, bridge, ext_id, event, rule_filter, extra):
        ext = self.extensions.get(ext_id)
        if ext is None or not ext.has_permission("webRequest"):
            raise PermissionError("needs the webRequest permission")
        if event not in self.WEB_REQUEST_EVENTS and not (event == "onAuthRequired" and ext.has_permission("proxy")):
            return None  # the response-side events never fire here
        listener_id = next(self._ids)
        urls = [r for r in map(match_pattern, rule_filter.get("urls") or ["<all_urls>"]) if r]
        self.web_request_listeners[listener_id] = {
            "ext": ext_id, "event": event, "urls": urls, "types": set(rule_filter.get("types") or []),
            "tab": rule_filter.get("tabId"), "headers": "requestHeaders" in (extra or []),
            "body": "requestBody" in (extra or []), "bridge": bridge, "access": ext.host_patterns}
        return listener_id

    def _m_webRequest_unlisten(self, bridge, ext_id, listener_id):
        listener = self.web_request_listeners.get(listener_id)
        if listener and listener["ext"] == ext_id:
            del self.web_request_listeners[listener_id]

    def observe_request(self, info):
        """Called by the request interceptor for every request that wasn't blocked."""
        url = bytes(info.requestUrl().toEncoded()).decode()
        rtype = TYPES.get(info.resourceType(), "other")
        page = info.firstPartyUrl().toString()
        tab = self.browser.current_tab
        if tab is None or tab.url != page:
            tab = next((t for t in self.store.all_tabs() if t.url == page), None)
        tab_number = self._number(tab) if tab is not None else -1
        initiator = info.initiator()
        details = {"requestId": str(next(self._request_ids)), "url": url,
                   "method": bytes(info.requestMethod()).decode(), "type": rtype, "tabId": tab_number,
                   "frameId": 0 if rtype == "main_frame" else -1 if rtype == "sub_frame" else 0, "parentFrameId": -1,
                   "timeStamp": time.time() * 1000,
                   "initiator": initiator.toString() if initiator.isValid() and initiator.host() else None,
                   "documentUrl": page}
        for listener_id, listener in list(self.web_request_listeners.items()):
            ext = self.extensions.get(listener["ext"])
            if listener["bridge"] not in self.bridges or ext is None or not getattr(ext, "enabled", True) \
                    or listener["ext"] in self._removed:
                # its page has gone (or its extension, turned off or removed with a page of it still open, which went
                # on being told every request)
                del self.web_request_listeners[listener_id]
                continue
            if listener["event"] == "onAuthRequired":
                continue
            if listener["types"] and rtype not in listener["types"]:
                continue
            if listener["tab"] is not None and listener["tab"] != tab_number:
                continue
            if not matches(url, listener["urls"]) or not matches(url, listener["access"]):
                continue  # only sites the extension asked for, and has host access to
            event = dict(details)
            if not page or not matches(page, listener["access"]):
                # (the page it's for, and where it came from, only for a site it has access to: an analytics host's
                # requests told it every page you went to that loaded it)
                event["documentUrl"] = None
                if event["initiator"] and not matches(event["initiator"] + "/", listener["access"]):
                    event["initiator"] = None
            if listener["headers"] and listener["event"] != "onBeforeRequest":
                event["requestHeaders"] = [{"name": bytes(k).decode(), "value": bytes(v).decode()}
                                           for k, v in info.httpHeaders().items()]
            listener["bridge"].send(f"webRequest:{listener['ext']}", [listener_id, event])

    def _m_webRequest_answer(self, bridge, ext_id, number, said):
        self.vpn.password(ext_id, number, said)

    def _m_proxy_get(self, bridge, ext_id):
        return self.vpn.get(ext_id)

    def _m_proxy_set(self, bridge, ext_id, value):
        return self.vpn.set(ext_id, value)

    def _m_proxy_clear(self, bridge, ext_id):
        self.vpn.clear(ext_id)

    def _m_privacy_webrtc(self, bridge, ext_id):
        return self.vpn.webrtc(ext_id)

    def _m_action_setBadge(self, bridge, ext_id, details):
        ext = self.extensions.get(ext_id)
        text = str(details.get("text") or "")[:4]
        if ext is not None and ext.badge != text:
            ext.badge = text
            self.badges_changed.emit()

    def _m_action_setBadgeColor(self, bridge, ext_id, details):
        pass  # the badge always uses the theme's accent color

    def _menu_file(self, ext_id) -> Path:
        return self._storage_file(ext_id).with_suffix(".menus.json")

    def menu_items(self, ext_id) -> list[dict]:
        if ext_id not in self.menus:
            self.menus[ext_id] = (storage.read_json(self._menu_file(ext_id)) or {}).get("items", [])
        return self.menus[ext_id]

    def _save_menus(self, ext_id):
        storage.write_json(self._menu_file(ext_id), {"items": self.menu_items(ext_id)})

    def _m_menus_create(self, bridge, ext_id, props):
        items = [i for i in self.menu_items(ext_id) if i["id"] != props["id"]]  # re-creating replaces
        items.append(props)
        self.menus[ext_id] = items
        self._save_menus(ext_id)

    def _m_menus_update(self, bridge, ext_id, item_id, props):
        for item in self.menu_items(ext_id):
            if item["id"] == item_id:
                item.update(props)
        self._save_menus(ext_id)

    def _m_menus_remove(self, bridge, ext_id, item_id):
        doomed = {item_id}
        items = self.menu_items(ext_id)
        changed = True
        while changed:  # children go with their parent
            changed = False
            for item in items:
                if item.get("parentId") in doomed and item["id"] not in doomed:
                    doomed.add(item["id"])
                    changed = True
        self.menus[ext_id] = [i for i in items if i["id"] not in doomed]
        self._save_menus(ext_id)

    def _m_menus_removeAll(self, bridge, ext_id):
        self.menus[ext_id] = []
        self._save_menus(ext_id)

    def extend_context_menu(self, view, menu, request):
        """Add extensions' items to a page's right-click menu."""
        add_extension_menu_items(self, view, menu, request)

    def menu_clicked(self, ext_id, item, request, page, checked=None):
        url = page.url().toString()
        info = {"menuItemId": item["id"], "pageUrl": url, "frameUrl": url, "editable": request.isContentEditable()}
        if item.get("parentId") is not None:
            info["parentMenuItemId"] = item["parentId"]
        if request.selectedText():
            info["selectionText"] = request.selectedText()
        if request.linkUrl().isValid():
            info["linkUrl"] = request.linkUrl().toString()
        if request.mediaUrl().isValid():
            info["srcUrl"] = request.mediaUrl().toString()
            info["mediaType"] = {1: "image", 2: "video", 3: "audio"}.get(int(request.mediaType().value), "")
        if checked is not None:
            info["wasChecked"], info["checked"] = not checked, checked
            item["checked"] = checked
            self._save_menus(ext_id)
        tab = self._tab_of(page)
        self.grant_active_tab(ext_id, tab)  # (you chose its item on this page)
        self.broadcast("menus.clicked:" + ext_id, [info, self.tab_info(tab, ext_id) if tab else None],
                       only_extension=ext_id)

    def badge_text(self, ext, url="") -> str:
        """What the toolbar shows: the extension's own badge, or its block count if it asked for that."""
        if ext.badge or not self.net.state(ext.id)["badge_counts"]:
            return ext.badge
        count = self.net.count_for(ext.id, url)
        return str(count) if count else ""

    def _m_action_getBadge(self, bridge, ext_id):
        ext = self.extensions.get(ext_id)
        return ext.badge if ext else ""

    def _tab_page(self, number):
        tab = self._tab_by_number(number)
        if tab is None:
            raise LookupError(f"No tab with id: {number}")
        if not hasattr(tab.view, "page"):
            raise LookupError(f"Tab {number} isn't loaded (it's asleep, or hasn't been opened yet)")
        return tab.view.page()

    def _scriptable_page(self, ext_id, number):
        """A tab's page, if this extension may run code in it: a site it has host access to (or, with
        activeTab, the tab you're on), never another extension's page."""
        page = self._tab_page(number)
        ext = self.extensions.get(ext_id)
        url = page.url()
        if ext is None or url.scheme() == "pbext" and url.host() != ext_id:
            raise PermissionError("can't run code in another extension's pages")
        if url.scheme() in ("http", "https"):
            spec = bytes(url.toEncoded()).decode()
            if not (ext.has_host_access(spec) or self._active_tab(ext, self._tab_of(page))):
                raise PermissionError(f"no host permission for {url.host()}")
        elif url.scheme() == "file":
            raise PermissionError("can't run code in your files")  # (no host pattern matches them; nor activeTab)
        elif url.scheme() != "pbext":
            raise PermissionError(f"can't run code in {url.scheme()}: pages")
        return page

    def _m_scripting_execute(self, bridge, ext_id, number, code, main_world=False, all_frames=False):
        # Runs where the extension's content scripts do (its world, given the runtime first if it
        # has no content scripts of its own), or in the page's own world if asked; the main frame's
        # result comes back as a reply
        page = self._scriptable_page(ext_id, number)
        reply_id = next(self._ids)
        self._pending[reply_id] = {"origin": bridge, "waiting": 1}
        world = 0 if main_world else self.world(EXT, ext_id)[0]
        if not main_world:
            code = f"{self.world_runtime(EXT, ext_id)}\n{code}"
        page.runJavaScript(code, world, lambda result: self._finish(reply_id, result))
        if all_frames:
            ext = self.extensions[ext_id]
            stack = list(page.mainFrame().children())
            while stack:
                frame = stack.pop()
                stack.extend(frame.children())
                spec = bytes(frame.url().toEncoded()).decode()
                if frame.url().scheme() in ("http", "https", "file") and ext.has_host_access(spec):
                    frame.runJavaScript(code, world)
        return reply_id

    def _m_scripting_css(self, bridge, ext_id, number, css, remove):
        source = f"""(() => {{
  const css = {json.dumps(css)}, id = {json.dumps("pbx-css-" + ext_id)};
  const old = [...document.querySelectorAll('style[data-pbx]')].find((s) => s.dataset.pbx === id && s.textContent === css);
  if ({json.dumps(bool(remove))}) {{ if (old) old.remove(); return; }}
  if (old) return;
  const style = document.createElement('style');
  style.dataset.pbx = id;
  style.textContent = css;
  (document.head || document.documentElement).appendChild(style);
}})();"""
        self._scriptable_page(ext_id, number).runJavaScript(source, self.world(EXT, ext_id)[0])

    def _m_offscreen_create(self, bridge, ext_id, url):
        key = f"{ext_id}#offscreen"
        if key in self.backgrounds:
            raise RuntimeError("Only a single offscreen document may be created.")
        target = QUrl(f"{chrome.SCHEME.decode()}://{ext_id}/").resolved(QUrl(url))
        if target.scheme() != chrome.SCHEME.decode() or target.host() != ext_id:
            raise PermissionError("an offscreen document must be one of the extension's own pages")
        page = webengine.new_page(self.profiles[0], self)
        self.attach_page(page, extension_page=True)
        page.load(target)
        self.backgrounds[key] = page

    def _m_offscreen_close(self, bridge, ext_id):
        self.stop_background(f"{ext_id}#offscreen")

    def _m_offscreen_has(self, bridge, ext_id):
        return f"{ext_id}#offscreen" in self.backgrounds

    def _m_downloads_download(self, bridge, ext_id, options):
        # Goes through the browser's normal download handling (and its Downloads window). Only with the downloads
        # permission, and only from the web: your files, or another extension's, aren't its to copy
        ext = self.extensions.get(ext_id)
        if ext is None or not ext.has_permission("downloads"):
            raise PermissionError("downloads needs the \"downloads\" permission")
        url = bridge.page.url().resolved(QUrl(options.get("url", "")))
        text = url.toString()
        own_blob = text.startswith((f"blob:pbext://{ext_id}/", "blob:http://", "blob:https://"))
        if not (url.scheme() in ("http", "https", "data") or url.scheme() == "blob" and own_blob):
            raise PermissionError(f"can't download {url.scheme()}: addresses")
        bridge.page.download(url, Path(options.get("filename") or "").name)
        return next(self._ids)

    def _m_notify(self, bridge, ext_id, title, message):
        self.browser.toast(f"{title} — {message}" if title and message else title or message)
