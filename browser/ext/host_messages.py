# What an extension's scripts say to each other and keep: chrome.storage, runtime messages, ports, and apps outside the
# browser. (A part of ExtensionHost, kept in a file of its own: host.py's ExtensionHost takes it in. Its methods use
# ExtensionHost's own attributes as if they were written there.)

from pathlib import Path

from PyQt6.QtCore import QTimer, QUrl

from .. import storage
from . import native
from .host_bridges import _origin, EXT, ExternalBridge, REPLY_TIMEOUT_MS, WorldBridge


class Messages:
    def _storage_file(self, ext_id) -> Path:
        folder = storage.data_dir() / "extension_storage"
        folder.mkdir(exist_ok=True)
        return folder / f"{ext_id}.json"

    def _area(self, ext_id, area) -> dict:
        if ext_id not in self._ext_storage:
            data = storage.read_json(self._storage_file(ext_id)) or {}
            self._ext_storage[ext_id] = {"local": data.get("local", {}), "sync": data.get("sync", {}),
                                         "session": {}, "managed": {}}
        return self._ext_storage[ext_id][area if area in ("local", "sync", "session", "managed") else "local"]

    def _flush_storage(self):
        for ext_id in self._dirty_storage:
            data = self._ext_storage.get(ext_id, {})
            storage.write_json(self._storage_file(ext_id), {"local": data.get("local", {}),
                                                             "sync": data.get("sync", {})})
        self._dirty_storage.clear()

    def _storage_changed(self, ext_id, area, changes):
        if not changes:
            return
        if area in ("local", "sync"):
            self._dirty_storage.add(ext_id)
            self._save_timer.start()
        self.broadcast(f"storage:{ext_id}", [changes, area], owner=ext_id)
        self.broadcast(f"storage.{area}:{ext_id}", [changes], owner=ext_id)

    def _m_storage_get(self, bridge, ext_id, area, keys):
        data = self._area(ext_id, area)
        if keys is None:
            return dict(data)
        if isinstance(keys, str):
            keys = [keys]
        if isinstance(keys, dict):
            return {k: data.get(k, default) for k, default in keys.items()}
        return {k: data[k] for k in keys if k in data}

    def _m_storage_set(self, bridge, ext_id, area, items):
        if area == "managed":
            raise PermissionError("managed storage is read-only")
        data = self._area(ext_id, area)
        changes = {}
        for key, value in (items or {}).items():
            change = {"newValue": value}
            if key in data:
                change["oldValue"] = data[key]
            data[key] = value
            changes[key] = change
        self._storage_changed(ext_id, area, changes)

    def _m_storage_remove(self, bridge, ext_id, area, keys):
        data = self._area(ext_id, area)
        changes = {k: {"oldValue": data.pop(k)} for k in ([keys] if isinstance(keys, str) else keys) if k in data}
        self._storage_changed(ext_id, area, changes)

    def _m_storage_clear(self, bridge, ext_id, area):
        data = self._area(ext_id, area)
        changes = {k: {"oldValue": v} for k, v in data.items()}
        data.clear()
        self._storage_changed(ext_id, area, changes)

    def broadcast(self, kind, payload, only_extension=None, owner=None):
        """Send an event to pages. only_extension: just that extension's own pages (not its content
        scripts). owner: everything of that extension's, content scripts included."""
        for bridge in list(self.bridges):
            if only_extension is not None and bridge.extension_id != only_extension:
                continue
            if owner is not None and (bridge.kind != EXT or bridge.owner != owner):
                continue
            bridge.send(kind, payload)

    def _sender(self, bridge, ext_id) -> dict:
        # A content script's own frame (never the top page's address for a subframe); extension
        # pages and websites speak from their top frame
        if isinstance(bridge, WorldBridge):
            url, origin = self._where(bridge) or (QUrl(), "null")
        else:
            url, origin = bridge.page.url(), _origin(bridge.page.url())
        frame_id = bridge.frame_id if isinstance(bridge, WorldBridge) else 0
        sender = {"url": url.toString(), "origin": origin, "frameId": frame_id}
        if not isinstance(bridge, ExternalBridge):
            sender["id"] = ext_id  # websites have no extension id
        tab = self._tab_of(bridge.page)
        if tab is not None:
            # (without where the tab is, unless the extension may know: a content script in an ad's frame told its
            # extension the address and title of the bank's page around it)
            sender["tab"] = self.tab_info(tab, ext_id if not isinstance(bridge, ExternalBridge) else None)
            if isinstance(bridge, ExternalBridge):
                for key in self.PRIVATE_TAB_FIELDS:
                    sender["tab"].pop(key, None)
        return sender

    def _deliver(self, origin, recipients, ext_id, message, kind="message:") -> int:
        reply_id = next(self._ids)
        if not recipients:
            QTimer.singleShot(0, lambda: self._finish(reply_id, None, origin))
            return reply_id
        self._pending[reply_id] = {"origin": origin, "waiting": len(recipients), "recipients": set(recipients)}
        sender = self._sender(origin, ext_id)
        for bridge in recipients:
            bridge.send(kind + ext_id, [message, sender, reply_id])
        # Nobody's said it's coming: no answer. One that has (a password manager waiting for you to unlock it) may take as
        # long as it likes, as in Chrome, while its page is there
        QTimer.singleShot(REPLY_TIMEOUT_MS, lambda: self._pending.get(reply_id, {}).get("coming") or self._finish(reply_id, None))
        return reply_id

    def _no_answer_from(self, bridge):
        """Its page has gone: nothing waits for its answer any more, nor gets one."""
        for reply_id, pending in list(self._pending.items()):
            if pending["origin"] is bridge:
                del self._pending[reply_id]
            elif bridge in pending.get("recipients", ()):
                self._m_runtime_noReply(bridge, None, reply_id)

    def _finish(self, reply_id, value, origin=None):
        pending = self._pending.pop(reply_id, None)
        origin = origin or (pending and pending["origin"])
        if origin is not None and origin in self.bridges:
            origin.send("reply", {"id": reply_id, "value": value})

    def _m_runtime_sendMessage(self, bridge, ext_id, message):
        # To the extension's own pages (background, popup, options), never back to the sender
        recipients = [b for b in self.bridges if b.extension_id == ext_id and b is not bridge]
        return self._deliver(bridge, recipients, ext_id, message)

    def _m_tabs_sendMessage(self, bridge, ext_id, tab_id, message, options=None):
        # Every frame's content script, as in Chrome, unless options.frameId picks one
        frame_id = (options or {}).get("frameId") if isinstance(options, dict) else None
        tab = self._tab_by_number(tab_id)
        targets = self._content_bridges(tab.view.page(), ext_id, frame_id) if tab and hasattr(tab.view, "page") else []
        return self._deliver(bridge, targets, ext_id, message)

    def _m_runtime_reply(self, bridge, ext_id, reply_id, value):
        # Only a page the message was delivered to may answer it
        pending = self._pending.get(reply_id)
        if pending is not None and bridge in pending.get("recipients", ()):
            self._finish(reply_id, value)

    def _m_runtime_willReply(self, bridge, ext_id, reply_id):
        pending = self._pending.get(reply_id)
        if pending is not None and bridge in pending.get("recipients", ()):
            pending["coming"] = True

    def _m_runtime_noReply(self, bridge, ext_id, reply_id):
        pending = self._pending.get(reply_id)
        if pending is not None and bridge in pending.get("recipients", ()):
            pending["recipients"].discard(bridge)
            pending["waiting"] -= 1
            if pending["waiting"] <= 0:
                self._finish(reply_id, None)

    def _m_port_open(self, bridge, ext_id, name, tab_number, frame_id=None):
        if tab_number is None:
            recipients = [b for b in self.bridges if b.extension_id == ext_id and b is not bridge]
        else:  # tabs.connect: every frame's content script, or just frameId's
            tab = self._tab_by_number(tab_number)
            recipients = (self._content_bridges(tab.view.page(), ext_id, frame_id)
                          if tab and hasattr(tab.view, "page") else [])
        port_id = next(self._ids)
        self._ports[port_id] = {"ext": ext_id, "opener": bridge, "others": [], "waiting": len(recipients),
                                "queue": [], "offered": set(recipients)}
        sender = self._sender(bridge, ext_id)
        for recipient in recipients:
            recipient.send("connect:" + ext_id, [port_id, name, sender])
        if not recipients:
            QTimer.singleShot(0, lambda: self._close_port(port_id, [bridge]))
        return port_id

    def _port(self, port_id, ext_id):
        port = self._ports.get(port_id)
        return port if port is not None and port["ext"] == ext_id else None

    def _m_port_accept(self, bridge, ext_id, port_id):
        port = self._port(port_id, ext_id)
        if port is not None and bridge in port.get("offered", ()):  # only a page it was offered to
            port["offered"].discard(bridge)
            port["others"].append(bridge)
            for message in port["queue"]:  # sent by the opener before anyone had answered
                bridge.send(f"port:{port_id}", [message])
            port["queue"] = []

    def _m_port_reject(self, bridge, ext_id, port_id):
        port = self._port(port_id, ext_id)
        if port is not None and bridge in port.get("offered", ()):
            port["offered"].discard(bridge)
            port["waiting"] -= 1
            if port["waiting"] <= 0 and not port["others"]:
                self._close_port(port_id, [port["opener"]])

    def _m_port_post(self, bridge, ext_id, port_id, message):
        port = self._port(port_id, ext_id)
        if port is None or not (bridge is port["opener"] or bridge in port["others"]):
            return
        if port.get("native") is not None:
            if bridge is port["opener"]:
                port["native"].send(message)
            return
        if bridge is port["opener"]:
            if not port["others"]:
                port["queue"].append(message)
            for other in port["others"]:
                other.send(f"port:{port_id}", [message])
        else:
            port["opener"].send(f"port:{port_id}", [message])

    def _m_port_close(self, bridge, ext_id, port_id):
        port = self._port(port_id, ext_id)
        if port is None:
            return
        if bridge is port["opener"]:
            self._close_port(port_id, port["others"])
        elif bridge in port["others"]:
            port["others"].remove(bridge)
            if not port["others"]:
                self._close_port(port_id, [port["opener"]])

    def _close_port(self, port_id, notify, error=None):
        port = self._ports.pop(port_id, None)
        if port is None:
            return
        if port.get("native") is not None:
            port["native"].stop()
            port["native"].deleteLater()
        for bridge in notify:
            if bridge in self.bridges:
                bridge.send(f"port.disconnect:{port_id}", [error])  # error: becomes runtime.lastError

    def _native_allowed(self, ext_id, name) -> tuple[dict | None, str | None]:
        ext = self.extensions.get(ext_id)
        if ext is None or "nativeMessaging" not in ext.manifest.get("permissions", []):
            return None, native.FORBIDDEN
        return native.check_access(name, ext_id)

    def _m_native_connect(self, bridge, ext_id, name):
        port_id = next(self._ids)
        self._ports[port_id] = {"ext": ext_id, "opener": bridge, "others": [], "waiting": 0, "queue": [],
                                "native": None}
        manifest, error = self._native_allowed(ext_id, name)
        if error:
            QTimer.singleShot(0, lambda: self._close_port(port_id, [bridge], error))
            return port_id
        helper = native.NativePort(manifest, ext_id, self)
        self._ports[port_id]["native"] = helper
        helper.message.connect(lambda message: bridge.send(f"port:{port_id}", [message]))
        helper.closed.connect(lambda reason: self._native_closed(port_id, bridge, ext_id, reason))
        return port_id

    def _native_closed(self, port_id, bridge, ext_id, reason):
        if reason == native.REFUSED_BY_MACOS and ext_id not in self._refused_helpers:
            self._refused_helpers.add(ext_id)  # say it once; extensions often retry
            ext = self.extensions.get(ext_id)
            self.browser.toast(f"macOS won't start the helper app “{ext.name if ext else ext_id}” needs: "
                               "Apple only allows it for browsers that pass its signing rules")
        self._close_port(port_id, [bridge], reason or None)

    def _m_native_send(self, bridge, ext_id, name, message):
        """runtime.sendNativeMessage: start the helper, send one message, take its first answer."""
        reply_id = next(self._ids)
        self._pending[reply_id] = {"origin": bridge, "waiting": 1}
        manifest, error = self._native_allowed(ext_id, name)
        if error:
            QTimer.singleShot(0, lambda: self._finish(reply_id, {"__pbNativeError": error}))
            return reply_id
        helper = native.NativePort(manifest, ext_id, self)

        def answered(value):
            self._finish(reply_id, value)
            helper.stop()
            helper.deleteLater()
        helper.message.connect(answered)
        helper.closed.connect(lambda reason: self._finish(reply_id, {"__pbNativeError": reason or native.EXITED}))
        helper.send(message)
        return reply_id
