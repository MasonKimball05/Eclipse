# Arc's Boosts: your own tweaks for a website, re-applied every time it loads.
#
# A Boost targets one site (and its subdomains) and can carry:
#   - CSS        restyle the site (fonts, colors, hide clutter)
#   - JavaScript run your own code on the page
#   - Zapped     elements you clicked away with the Zap tool, hidden for good
#
# Boosts are code you write for your own browser, so they run in the page itself
# (main world) where they can see and change everything, like Arc's.

import json
import re
import secrets
from dataclasses import asdict, dataclass, field, fields

from PyQt6.QtCore import QObject, Qt, QUrl
from PyQt6.QtGui import QFont
from PyQt6.QtWidgets import (QCheckBox, QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout, QLabel, QLineEdit,
                             QListWidget, QPlainTextEdit, QPushButton, QVBoxLayout)

from . import forms, webengine
from .features import Feature
from .models import new_id
from .sidebar_common import allow
from .theme import stylesheet

SCRIPT_PREFIX = "eclipse-boost-"
ZAP_MESSAGE = "ECLIPSE_ZAP:"
ZAP_DONE = "ECLIPSE_ZAP_DONE"


_SELECTOR = re.compile(r"[\w\s#.>:()\[\]=\"'^$*~+,\\-]{1,400}")


def safe_selector(selector: str) -> bool:
    """A selector Zap made, and nothing more: it goes into the site's stylesheet, so nothing that could
    end the rule and start another ({ } ; @), or load anything (url(), comments)."""
    return bool(_SELECTOR.fullmatch(selector)) and "url(" not in selector.lower() and "/*" not in selector


def zap_script(token: str) -> str:
    """The Zap tool, for one go: its messages carry `token`, which the page can't see (the script runs in an
    isolated world), so a page or an ad in it can't report "selectors" of its own."""
    return ZAP_SCRIPT.replace("__TOKEN__", token)


def site_of(url: str) -> str:
    """The site a Boost is for, as a page's location.hostname has it: ASCII (punycode for a name in another script,
    which never matched before) and an IPv6 address without its brackets."""
    host = QUrl(url).host().lower()
    if host and not host.isascii():
        host = bytes(QUrl.toAce(host)).decode("ascii", errors="ignore") or host
    return host.strip("[]").removeprefix("www.")


def site_typed(text: str) -> str:
    """What's typed in a Boost's Website field: "github.com", or a pasted address ("https://github.com/x": its site,
    never "https", as prefixing it again made it)."""
    text = text.strip()
    return site_of(text if "://" in text else "https://" + text)


@dataclass
class Boost:
    site: str
    name: str = ""
    css: str = ""
    js: str = ""
    zapped: list[str] = field(default_factory=list)
    enabled: bool = True
    id: str = field(default_factory=new_id)

    @property
    def label(self) -> str:
        return self.name or self.site


# Runs inside the page while zapping: highlights what's under the mouse, and a click
# hides that element and reports a CSS selector for it back to the browser.
ZAP_SCRIPT = r"""
(() => {
  window.__pbZapToken = '__TOKEN__';  // (started again while running: the new go's token, the same picker)
  if (window.__pbZap) return;
  window.__pbZap = true;
  const box = document.createElement('div');
  box.style.cssText = 'position:fixed;pointer-events:none;z-index:2147483647;border:2px solid #f43f5e;' +
                      'background:rgba(244,63,94,.15);border-radius:4px;transition:all .05s';
  const banner = document.createElement('div');
  banner.textContent = '⚡ Zap: click anything to hide it · Esc when done';
  banner.style.cssText = 'position:fixed;top:12px;left:50%;transform:translateX(-50%);z-index:2147483647;' +
                         'background:#18181b;color:#fff;font:600 13px -apple-system,sans-serif;padding:8px 14px;' +
                         'border-radius:999px;box-shadow:0 6px 24px rgba(0,0,0,.3);pointer-events:none';
  document.documentElement.append(box, banner);
  const selector = (el) => {
    // (ids and classes of plain letters only: one like "w-1/2" made a selector safe_selector() turns down, and what
    // you zapped was back the next time)
    const plain = (id) => /^[\w:-]+$/.test(id) && !/\d{3,}/.test(id);
    if (plain(el.id)) return '#' + CSS.escape(el.id);
    const parts = [];
    for (let node = el; node && node.nodeType === 1 && node !== document.body && parts.length < 5; node = node.parentElement) {
      let part = node.tagName.toLowerCase();
      const classes = [...node.classList].filter(c => /^[\w:-]+$/.test(c) && !/\d{3,}|^(is|has)-/.test(c)).slice(0, 2);
      if (classes.length) part += '.' + classes.map(c => CSS.escape(c)).join('.');
      const siblings = node.parentElement ? [...node.parentElement.children].filter(s => s.tagName === node.tagName) : [];
      if (siblings.length > 1) part += `:nth-of-type(${siblings.indexOf(node) + 1})`;
      parts.unshift(part);
      if (plain(node.id)) { parts[0] = '#' + CSS.escape(node.id); break; }
    }
    return parts.join(' > ');
  };
  // (the page itself isn't something on it: a click on an empty part made everything vanish)
  const page = (el) => el === document.body || el === document.documentElement;
  const move = (e) => {
    box.style.display = page(e.target) ? 'none' : '';
    const r = e.target.getBoundingClientRect();
    Object.assign(box.style, {left: r.left + 'px', top: r.top + 'px', width: r.width + 'px', height: r.height + 'px'});
  };
  const click = (e) => {
    e.preventDefault(); e.stopPropagation();
    if (page(e.target)) return;
    const sel = selector(e.target);
    e.target.style.setProperty('display', 'none', 'important');
    console.log('ECLIPSE_ZAP:' + window.__pbZapToken + sel);
  };
  const stop = (e) => {
    if (e.key !== 'Escape') return;
    document.removeEventListener('mousemove', move, true);
    document.removeEventListener('click', click, true);
    document.removeEventListener('keydown', stop, true);
    box.remove(); banner.remove(); window.__pbZap = false;
    console.log('ECLIPSE_ZAP_DONE' + window.__pbZapToken);
  };
  document.addEventListener('mousemove', move, true);
  document.addEventListener('click', click, true);
  document.addEventListener('keydown', stop, true);
})();
"""


class BoostManager(QObject):
    def __init__(self, store, parent):
        super().__init__(parent)
        self.store = store
        self.profiles = []
        # (only what this version knows of one: a newer one's, synced here, stopped Eclipse from opening)
        known = {f.name for f in fields(Boost)}
        self.boosts = [Boost(**{k: v for k, v in b.items() if k in known}) for b in store.settings.get("boosts", [])
                       if isinstance(b, dict) and b.get("site")]

    def attach(self, profile):
        self.profiles.append(profile)
        self._install(profile)

    def for_site(self, site) -> list[Boost]:
        return [b for b in self.boosts if site == b.site or site.endswith("." + b.site)]

    def save(self, boost: Boost):
        if boost not in self.boosts:
            self.boosts.append(boost)
        self._changed()

    def delete(self, boost: Boost):
        self.boosts.remove(boost)
        self._changed()

    def add_zapped(self, site, selector) -> Boost | None:
        if not safe_selector(selector):
            return None
        boost = next((b for b in self.boosts if b.site == site and b.enabled), None)  # (one that's off would hide nothing)
        if boost is None:
            boost = Boost(site, name=f"{site} (Zapped)")
            self.boosts.append(boost)
        if selector not in boost.zapped:
            boost.zapped.append(selector)
        self._changed()
        return boost

    def unzap(self, boost: Boost, selector: str):
        """Not hidden after all. (A Boost made only for it goes too.)"""
        if boost not in self.boosts:
            return
        boost.zapped = [z for z in boost.zapped if z != selector]
        if not (boost.zapped or boost.css.strip() or boost.js.strip()):
            self.boosts.remove(boost)
        self._changed()

    def _changed(self):
        self.store.settings["boosts"] = [asdict(b) for b in self.boosts]
        self.store.schedule_save()
        for profile in self.profiles:
            self._install(profile)

    def _install(self, profile):
        scripts = profile.scripts()
        for script in scripts.toList():
            if script.name().startswith(SCRIPT_PREFIX):
                scripts.remove(script)
        for boost in self.boosts:
            if boost.enabled:
                scripts.insert(self._script(boost))
                if boost.js.strip():
                    scripts.insert(self._js_script(boost))

    @staticmethod
    def _script(boost: Boost) -> webengine.Script:
        css = boost.css
        if boost.zapped:
            css += "\n" + ",\n".join(boost.zapped) + " { display: none !important; }"
        source = f"""
        (() => {{
          const site = location.hostname.replace(/^\\[|\\]$/g, '').replace(/^www\\./, '');
          const target = {json.dumps(boost.site)};
          if (site !== target && !site.endsWith('.' + target)) return;
          const style = document.createElement('style');
          style.dataset.boost = {json.dumps(boost.id)};
          style.textContent = {json.dumps(css)};
          const add = () => {{
            (document.head || document.documentElement).appendChild(style);
            // A site that allows no inline styles (its Content Security Policy) leaves that empty: a constructed
            // style sheet, which it can't refuse, instead
            if (style.textContent.trim() && !(style.sheet && style.sheet.cssRules.length)) {{
              try {{
                const sheet = new CSSStyleSheet();
                sheet.replaceSync(style.textContent);
                document.adoptedStyleSheets = [...document.adoptedStyleSheets, sheet];
              }} catch (e) {{ console.error('Boost error:', e); }}
            }}
          }};
          document.documentElement ? add() : document.addEventListener('DOMContentLoaded', add);
        }})();
        """
        script = webengine.script(SCRIPT_PREFIX + boost.id, source, world=webengine.THEIRS)
        return script


    @staticmethod
    def _js_script(boost: Boost) -> webengine.Script:
        """The Boost's JavaScript, a script of its own: a syntax error in it doesn't stop the CSS. Put into the page as
        it is, not run with eval (new Function), which a site's Content Security Policy can forbid: GitHub's does."""
        source = f"""
        (() => {{
          const site = location.hostname.replace(/^\\[|\\]$/g, '').replace(/^www\\./, '');
          const target = {json.dumps(boost.site)};
          if (site !== target && !site.endsWith('.' + target)) return;
          const run = () => {{
            try {{
{boost.js}
            }} catch (e) {{ console.error('Boost error:', e); }}
          }};
          document.readyState === 'loading' ? document.addEventListener('DOMContentLoaded', run) : run();
        }})();
        """
        script = webengine.script(SCRIPT_PREFIX + boost.id + "-js", source, world=webengine.THEIRS)
        return script


def _code_editor(text, placeholder):
    editor = QPlainTextEdit(text)
    editor.setPlaceholderText(placeholder)
    font = QFont("Menlo")
    font.setStyleHint(QFont.StyleHint.Monospace)
    font.setPointSize(12)
    editor.setFont(font)
    editor.setTabStopDistance(editor.fontMetrics().horizontalAdvance(" ") * 2)
    editor.setMinimumHeight(140)
    return editor


class BoostEditor(QDialog):
    def __init__(self, manager: BoostManager, boost: Boost, theme, parent):
        super().__init__(parent)
        self.manager = manager
        self.boost = boost
        self.setObjectName("BoostEditor")
        self.setProperty("panel", True)  # the shared panel styling (theme.py)
        self.setWindowTitle(f"Boost · {boost.site}")
        self.setStyleSheet(stylesheet(theme))
        self.resize(640, 680)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(8)
        form = QFormLayout()
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignRight)
        self.name = QLineEdit(boost.name)
        self.name.setPlaceholderText(boost.site)
        self.site = QLineEdit(boost.site)
        self.enabled = QCheckBox("Boost is on")
        self.enabled.setChecked(boost.enabled)
        form.addRow("Name", self.name)
        form.addRow("Website", self.site)
        form.addRow("", self.enabled)
        layout.addLayout(form)
        layout.addSpacing(6)

        layout.addWidget(QLabel("CSS"))
        self.css = _code_editor(boost.css, "body { font-family: Georgia, serif; }\n.sidebar { display: none; }")
        layout.addWidget(self.css)
        layout.addWidget(QLabel("JavaScript (runs once the page is ready)"))
        self.js = _code_editor(boost.js, "document.querySelectorAll('video').forEach(v => v.playbackRate = 1.5);")
        layout.addWidget(self.js)

        layout.addWidget(QLabel("Zapped elements (hidden)"))
        self.zapped = QListWidget()
        self.zapped.setObjectName("SettingsList")  # (as Settings' lists: it was the system's black box)
        self.zapped.addItems(boost.zapped)
        self.zapped.setMaximumHeight(110)
        layout.addWidget(self.zapped)
        self.none = QLabel("None: Zap Elements on This Page hides things you click")
        self.none.setObjectName("Hint")
        layout.addWidget(self.none)
        self.unzap = QPushButton("Un-zap Selected")
        self.unzap.clicked.connect(self._unzap)
        self.zapped.itemSelectionChanged.connect(self._show_zapped)
        self._show_zapped()

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Save).setObjectName("Primary")
        delete = buttons.addButton("Delete Boost", QDialogButtonBox.ButtonRole.DestructiveRole)
        delete.setVisible(boost in manager.boosts)
        delete.clicked.connect(self._delete)
        buttons.accepted.connect(self._save)
        buttons.rejected.connect(self.reject)
        row = QHBoxLayout()
        row.addWidget(self.unzap)
        row.addStretch(1)
        row.addWidget(buttons)
        layout.addLayout(row)

    def _unzap(self):
        for item in self.zapped.selectedItems():
            self.zapped.takeItem(self.zapped.row(item))
        self._show_zapped()

    def _show_zapped(self):
        some = self.zapped.count() > 0
        self.zapped.setVisible(some)
        self.unzap.setVisible(some)
        self.none.setVisible(not some)
        allow(self.unzap, self.zapped.selectedItems(), "Pick one in the list first")

    def _save(self):
        b = self.boost
        b.name = self.name.text().strip()
        b.site = site_typed(self.site.text()) or b.site
        b.enabled = self.enabled.isChecked()
        b.css = self.css.toPlainText()
        b.js = self.js.toPlainText()
        b.zapped = [self.zapped.item(i).text() for i in range(self.zapped.count())]
        self.manager.save(b)
        self.accept()

    def _delete(self):
        self.manager.delete(self.boost)
        self.accept()


def boost_sections(boost: Boost) -> list[dict]:
    """The Boost form (forms.py): as BoostEditor has it, natively."""
    return [
        forms.section({"id": "name", "kind": "text", "label": "Name", "placeholder": boost.site, "value": boost.name},
                      {"id": "site", "kind": "text", "label": "Website", "value": boost.site},
                      {"id": "enabled", "kind": "toggle", "label": "Boost is on", "value": boost.enabled}),
        forms.section({"id": "css", "kind": "code", "label": "CSS", "height": 140, "value": boost.css,
                       "placeholder": "body { font-family: Georgia, serif; }\n.sidebar { display: none; }"},
                      {"id": "js", "kind": "code", "label": "JavaScript (runs once the page is ready)", "height": 140,
                       "value": boost.js,
                       "placeholder": "document.querySelectorAll('video').forEach(v => v.playbackRate = 1.5);"}),
        forms.section({"id": "zapped", "kind": "list", "label": "Zapped elements (hidden)", "value": list(boost.zapped),
                       "placeholder": "None: Zap Elements on This Page hides things you click",
                       "remove_help": "Un-zap"}),
    ]


def apply_values(boost: Boost, values: dict):
    """The form's values into the Boost (as BoostEditor._save does)."""
    boost.name = str(values.get("name", "")).strip()
    boost.site = site_typed(str(values.get("site", ""))) or boost.site
    boost.enabled = bool(values.get("enabled"))
    boost.css = str(values.get("css", ""))
    boost.js = str(values.get("js", ""))
    boost.zapped = [z for z in values.get("zapped", []) if isinstance(z, str)]


class BoostsFeature(Feature):
    """Boosts: your own CSS and JavaScript for a site, and Zap (click things to hide them for good)."""
    name = "boosts"

    def __init__(self, window):
        super().__init__(window)
        self.boosts = BoostManager(window.store, window)
        self.zap_tab = None
        self._zap_token = None

    def profile_ready(self, profile):
        self.boosts.attach(profile)

    def url_changed(self, tab, url):
        if tab is self.zap_tab and not self._same_page(tab):
            self.zap_tab = None  # navigating away ends Zap (the new page has no picker)

    @staticmethod
    def _same_page(tab) -> bool:
        """The address changed without leaving the page (a #section, or the page setting it as you scroll): the
        picker's still there."""
        view = tab.view
        return view is not None and not view.page().isLoading()

    def view_destroyed(self, tab):
        if tab is self.zap_tab:
            self.zap_tab = None

    def boost_site(self, boost=None):
        window = self.window
        if boost is None:
            site = site_of(window.current_tab.url) if window.current_tab else ""
            if not site:
                window.toast("Open a website first, then boost it")
                return
            boost = next(iter(self.boosts.for_site(site)), None) or Boost(site)
        known = boost in self.boosts.boosts
        form = forms.open_form(window, f"Boost · {boost.site}", boost_sections(boost),
                               forms.save_buttons("Delete Boost" if known else "", f"Delete the Boost for {boost.site}?"),
                               lambda button, values: self._edited(boost, button, values), width=640, height=720)
        if form is not None:
            return form
        if BoostEditor(self.boosts, boost, window.theme, window).exec():
            window.reload()

    def _edited(self, boost, button, values):
        if button == "delete":
            self.boosts.delete(boost)
        else:
            apply_values(boost, values)
            self.boosts.save(boost)
        self.window.reload()

    def start_zap(self):
        import secrets
        window = self.window
        view = window._current_view()
        if view is None or not site_of(window.current_tab.url):
            window.toast("Open a website first, then zap it")
            return
        self.zap_tab = window.current_tab
        self._zap_token = secrets.token_hex(8)
        view.setFocus()
        # (an isolated world: the page can't see the script's token, so it can't speak for it)
        view.page().runJavaScript(zap_script(self._zap_token), webengine.OURS)

    def console_message(self, tab, message):
        if tab is not self.zap_tab:
            return False  # only listen while the Zap tool is running on that tab
        token = self._zap_token
        if token and message.startswith(ZAP_MESSAGE + token):
            selector = message[len(ZAP_MESSAGE + token):]
            boost = self.boosts.add_zapped(site_of(tab.url), selector)
            if boost is not None:
                self.window.toast(f"Zapped · {len(boost.zapped)} hidden on {boost.site}",
                                  lambda: self._undo_zap(tab, boost, selector), "Undo")
            return True
        if token and message == ZAP_DONE + token:
            self.zap_tab = self._zap_token = None
            return True
        return False

    def _undo_zap(self, tab, boost, selector):
        self.boosts.unzap(boost, selector)
        view = tab.view
        if view is not None and site_of(view.url().toString()) == boost.site:
            view.page().runJavaScript("""(() => {
              for (const el of document.querySelectorAll(%s)) el.style.removeProperty('display');
              for (const style of document.querySelectorAll('style[data-boost=%s]'))
                style.textContent = style.textContent.replace(%s, 'eclipse-unzapped');
            })()""" % (json.dumps(selector), json.dumps(boost.id), json.dumps(selector)), webengine.OURS)

    def _fill_menu(self, menu):
        menu.clear()
        menu.addAction("Boost This Site…", self.boost_site)
        menu.addAction("Zap Elements on This Page", self.start_zap)
        if self.boosts.boosts:
            menu.addSeparator()
            for boost in self.boosts.boosts:
                action = menu.addAction(boost.label + ("" if boost.enabled else "  (off)"),
                                        lambda b=boost: self.boost_site(b))
                action.setToolTip(boost.site)

    def menus(self, add, menus, bar):
        from PyQt6.QtWidgets import QMenu
        menu = QMenu("Boosts", bar)
        bar.insertMenu(menus["Spaces"].menuAction(), menu)  # (where it's always been: before Spaces)
        menu.aboutToShow.connect(lambda: self._fill_menu(menu))
        self._fill_menu(menu)

    def commands(self):
        return [("Boost This Site", "ph.rocket-launch", self.boost_site),
                ("Zap Elements on This Page", "ph.lightning", self.start_zap)]


FEATURE = BoostsFeature
