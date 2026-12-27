# Userscripts: what they keep (GM_*), and installing and removing them. (A part of ExtensionHost, kept in a file of its
# own: host.py's ExtensionHost takes it in. Its methods use ExtensionHost's own attributes as if they were written
# there.)

import base64
from pathlib import Path

from PyQt6.QtCore import QUrl
from PyQt6.QtNetwork import QNetworkReply, QNetworkRequest
from PyQt6.QtWidgets import QApplication

from .. import storage
from . import userscripts


class UserscriptCalls:
    @staticmethod
    def _userscripts_dir() -> Path:
        folder = storage.data_dir() / "userscripts"
        folder.mkdir(exist_ok=True)
        return folder

    def _values(self, script_id) -> dict:
        if script_id not in self._gm_values:
            self._gm_values[script_id] = storage.read_json(self._userscripts_dir() / f"{script_id}.values.json") or {}
        return self._gm_values[script_id]

    def _save_values(self, script_id):
        storage.write_json(self._userscripts_dir() / f"{script_id}.values.json", self._values(script_id))
        self.reinstall()  # pages loaded from now on start with the new values

    def _required_code(self, script) -> str:
        file = self._userscripts_dir() / f"{script.id}.require.js"
        return file.read_text(encoding="utf-8", errors="replace") if file.exists() else ""

    def _m_gm_setValue(self, bridge, script_id, key, value):
        self._values(script_id)[key] = value
        self._save_values(script_id)
        self._tell_values(bridge, script_id, {"key": key, "value": value})

    def _m_gm_deleteValue(self, bridge, script_id, key):
        if self._values(script_id).pop(key, None) is not None:
            self._save_values(script_id)
            self._tell_values(bridge, script_id, {"key": key, "deleted": True})

    def _tell_values(self, changed_by, script_id, change):
        """The script's other open pages told of a value it saved: each kept the values its page started with, so
        two tabs of one script saved over each other's (one appending to a list the other had already added to).
        Not the page that saved it: told after a quicker second save, it'd go back to the first."""
        for bridge in list(self.bridges):
            if bridge is not changed_by:
                bridge.send("gm.value:" + script_id, change)

    def _m_gm_openInTab(self, bridge, script_id, url, background):
        # Web pages only: another extension's pages (none of them its to open, nor exposed to sites), your files and
        # javascript: were opened too
        target = bridge.page.url().resolved(QUrl(str(url or "")))
        if target.scheme() not in ("http", "https"):
            raise PermissionError("GM_openInTab opens web pages only")
        self.browser.open_url(target.toString(), background=bool(background))

    def _m_gm_setClipboard(self, bridge, script_id, text):
        QApplication.clipboard().setText(text)

    def _m_gm_notification(self, bridge, script_id, title, text):
        self.browser.toast(f"{title} — {text}" if text else title)

    def _m_gm_xhr(self, bridge, script_id, details, allowed=None):
        # GM_xmlhttpRequest exists to get around the same-origin rule, so it's made from Python. Only to the web:
        # Python could read file:// too, and a script that builds its address from the page would hand your files
        # to whatever page tricked it
        url = QUrl(details["url"])
        if url.scheme() not in ("http", "https"):
            raise PermissionError("only http and https addresses can be fetched")
        request = QNetworkRequest(url)
        request.setAttribute(QNetworkRequest.Attribute.RedirectPolicyAttribute,
                             QNetworkRequest.RedirectPolicy.UserVerifiedRedirectPolicy if allowed is not None
                             else QNetworkRequest.RedirectPolicy.NoLessSafeRedirectPolicy)
        for name, value in (details.get("headers") or {}).items():
            request.setRawHeader(name.encode(), str(value).encode())
        if details.get("timeout"):
            request.setTransferTimeout(int(details["timeout"]))
        data = details.get("data")
        reply = self.network.sendCustomRequest(request, details.get("method", "GET").upper().encode(),
                                               data.encode() if data is not None else b"")
        request_id = next(self._ids)
        self._xhrs[request_id] = reply
        reply.finished.connect(lambda: self._xhr_done(bridge, request_id, reply))
        if allowed is not None:  # (each redirect checked too: a site it may reach sending it on to one it may not)
            reply.redirected.connect(lambda to: reply.redirectAllowed.emit() if to.scheme() in ("http", "https")
                                     and allowed(bytes(to.toEncoded()).decode()) else reply.abort())
        return request_id

    def _m_net_fetch(self, bridge, ext_id, details):
        # Extension pages may skip CORS for the sites they have host access to, as in Chrome. (Any site before: one
        # with no permissions at all could read your router's pages, or a server on this Mac, across origins)
        if bridge.extension_id is None:
            raise PermissionError("only extension pages can fetch across sites")
        ext = self.extensions.get(ext_id)
        url = bytes(QUrl(str(details.get("url", ""))).toEncoded()).decode()  # (checked as it will be sent)
        if ext is None or not ext.has_host_access(url):
            raise PermissionError(f"no host permission for {QUrl(url).host() or url}")
        return self._m_gm_xhr(bridge, ext_id, {**details, "url": url}, allowed=ext.has_host_access)

    def _xhr_done(self, bridge, request_id, reply):
        self._xhrs.pop(request_id, None)
        status = reply.attribute(QNetworkRequest.Attribute.HttpStatusCodeAttribute) or 0
        failed = reply.error() != QNetworkReply.NetworkError.NoError and not status
        headers = "\r\n".join(f"{bytes(k).decode('latin-1')}: {bytes(v).decode('latin-1')}"  # (as fetch() has them: any byte)
                              for k, v in reply.rawHeaderPairs())
        if bridge in self.bridges:
            bridge.send("xhr", {
                "id": request_id, "type": "error" if failed else "load", "status": status,
                "statusText": reply.attribute(QNetworkRequest.Attribute.HttpReasonPhraseAttribute) or "",
                "finalUrl": reply.url().toString(), "headers": headers,
                "body": base64.b64encode(bytes(reply.readAll())).decode(),
            })
        reply.deleteLater()

    def install_userscript(self, script: userscripts.Userscript, required_code=""):
        folder = self._userscripts_dir()
        (folder / f"{script.id}.user.js").write_text(script.source, encoding="utf-8")
        (folder / f"{script.id}.require.js").write_text(required_code, encoding="utf-8")
        self.scripts[script.id] = script
        self._save_records()

    def set_userscript_enabled(self, script_id, enabled):
        self.scripts[script_id].enabled = enabled
        self._save_records()

    def remove_userscript(self, script_id):
        self.scripts.pop(script_id, None)
        for suffix in (".user.js", ".require.js", ".values.json"):
            (self._userscripts_dir() / f"{script_id}{suffix}").unlink(missing_ok=True)
        self._gm_values.pop(script_id, None)
        self._save_records()
