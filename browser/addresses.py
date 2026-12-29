# Addresses: your name, email, phone and address, filled into forms (a checkout, a sign-up) from a card, the way
# Safari's and Chrome's AutoFill do. Kept in Settings → Addresses.
#
# A small script in each page, in a world of its own the page can't see into, recognizes a form's contact and
# address fields (by the autocomplete="…" names sites are meant to use, or else by their names), and when you
# click into one of a form that asks for at least three such things, it tells Eclipse. A card then offers your
# saved addresses; picking one fills the form's empty fields. Nothing is filled by itself, a page never learns
# what's saved until you pick one, and its messages go straight to the browser (never the console) with a token
# made fresh each launch, so a page can't pretend to be the script.
#
# Kept in addresses.json in the data folder, readable only by your account.

import json
import os
import secrets
import time

from PyQt6.QtCore import QObject, QTimer
from PyQt6.QtWidgets import QPushButton

from . import prompts, storage, webengine
from .features import Feature
from .passkeys import PickCard, _escape, _gone
from .webview import ADDRESS_CALL

SCRIPT_NAME = "eclipse-addresses"
SETTING = "fill_addresses"
WORLD = 1  # (webengine.OURS)
FIELDS = [  # (what's kept, its label in Settings)
    ("label", "Label"), ("name", "Full name"), ("org", "Company"), ("email", "Email"), ("tel", "Phone"),
    ("street", "Street address"), ("city", "City"), ("region", "State or region"), ("postal", "ZIP or postcode"),
    ("country", "Country"),
]

SOURCE = r"""
(() => {
  if (window.__eclipseAddress) return;
  const TOKEN = %(token)s, MARK = %(mark)s, say = console.debug.bind(console);
  const tell = data => say(MARK + JSON.stringify({token: TOKEN, ...data}));
  // Only a field you can actually see is filled: a page can't hide others (off the side, see-through, a pixel
  // wide, invisible) beside the one you click and collect your address through them
  const shown = el => {
    const box = el.getBoundingClientRect();
    if (box.width < 4 || box.height < 4) return false;
    if (box.right + scrollX <= 0 || box.bottom + scrollY <= 0) return false;
    // (nor off to the right: a form doesn't scroll sideways, so a field out past the page's edge is put there)
    if (box.left >= document.documentElement.clientWidth) return false;
    for (let node = el; node && node.nodeType === 1; node = node.parentElement) {
      const style = getComputedStyle(node);
      if (style.visibility === 'hidden' || style.display === 'none' || parseFloat(style.opacity) < 0.1) return false;
      if (style.clipPath && style.clipPath !== 'none' && node === el) return false;
      // (nor cut off by what it's in: a box that clips what overflows it, no taller than nothing, say)
      if (node !== el && /(hidden|clip|scroll|auto)/.test(style.overflow + style.overflowX + style.overflowY)) {
        const around = node.getBoundingClientRect();
        const across = Math.min(box.right, around.right) - Math.max(box.left, around.left);
        const down = Math.min(box.bottom, around.bottom) - Math.max(box.top, around.top);
        if (across < 4 || down < 4) return false;
      }
    }
    return true;
  };
  // What a field asks for: the autocomplete name sites are meant to use, or else what it's called
  const BY_AUTOCOMPLETE = {name: 'name', 'given-name': 'given', 'family-name': 'family', email: 'email',
    tel: 'tel', 'tel-national': 'tel', organization: 'org', 'street-address': 'street', 'address-line1': 'line1',
    'address-line2': 'line2', 'address-level2': 'city', 'address-level1': 'region', 'postal-code': 'postal',
    country: 'country', 'country-name': 'country'};
  const BY_NAME = [['given', /first.?name|fname|given/i], ['family', /last.?name|lname|surname|family/i],
    ['name', /full.?name|^name$|your.?name/i], ['email', /e-?mail/i], ['tel', /phone|mobile|^tel/i],
    ['org', /company|organi[sz]ation/i], ['line2', /address.?(line)?.?2|apartment|suite|addr2|unit/i],
    ['line1', /address.?(line)?.?1|street|addr1|^address$/i], ['city', /city|town|locality/i],
    ['region', /state|province|region|county/i], ['postal', /zip|postal|postcode/i], ['country', /country/i]];
  const CARDS = /card.?(number|num|no)\b|cc.?(number|num)|cardnumber|ccnumber|^(cc|card)$|cvc|cvv|csc|security.?code|card.?code|exp(iry|iration)?.?(date|month|year)|expir|mm\s*\/?\s*yy|valid.?thru|name.?on.?card|card.?holder|card.?name|cc.?(exp|name)/i;
  const kindOf = el => {
    if (el.disabled || el.readOnly || !shown(el)) return null;
    const type = (el.getAttribute('type') || '').toLowerCase();
    if (['password', 'hidden', 'search', 'checkbox', 'radio', 'submit', 'button', 'file'].includes(type)) return null;
    const auto = (el.getAttribute('autocomplete') || '').toLowerCase().split(/\s+/).filter(Boolean);
    for (const word of auto) if (BY_AUTOCOMPLETE[word]) return BY_AUTOCOMPLETE[word];
    // (a card's fields, a texted code's: often type=tel, for its number pad, and your phone number went in all of them)
    if (auto.some(word => /^(cc-|one-time-code$|tel-country-code$|tel-extension$)/.test(word))) return null;
    const names = [el.name, el.id, el.getAttribute('aria-label'), el.placeholder].filter(Boolean);
    if (names.some(name => CARDS.test(name))) return null;
    if (type === 'email') return 'email';
    if (type === 'tel') return 'tel';
    // (each on its own: "name" twice over, its name and its id, wasn't a "^name$")
    for (const [kind, pattern] of BY_NAME) if (names.some(name => pattern.test(name)) || pattern.test(names.join(' '))) return kind;
    return null;
  };
  const fieldsOf = scope => [...scope.querySelectorAll('input, select, textarea')]
    .map(el => [el, kindOf(el)]).filter(([, kind]) => kind);
  // Its form, or with no form, the smallest part of the page around it that asks for three things (never
  // the whole page, so fields elsewhere on it aren't filled too)
  const scopeOf = el => {
    if (el.form) return el.form;
    for (let node = el.parentElement; node && node !== document.documentElement; node = node.parentElement)
      if (new Set(fieldsOf(node).map(([, kind]) => kind)).size >= 3) return node;
    return el.parentElement || document;
  };
  // A form that asks for at least three such things (not a newsletter's lone email), and isn't a sign-in
  const worth = scope => !scope.querySelector('input[type=password]') &&
    new Set(fieldsOf(scope).map(([, kind]) => kind)).size >= 3;
  let scope = null;
  const offered = new WeakSet();
  const pressed = event => {
    const el = event.target;
    if (!el || !el.matches || !el.matches('input, select, textarea') || !kindOf(el)) return;
    const here = scopeOf(el);
    if (!worth(here)) return;
    scope = here;
    if (!offered.has(here)) { offered.add(here); tell({kind: 'form'}); }
  };
  document.addEventListener('focusin', pressed, true);
  document.addEventListener('pointerdown', pressed, true);  // (focus doesn't come while the window's in the back)
  // `others`: what else it goes by ("TX", "Texas"), for a menu, or a field too short for it
  const set = (el, value, others) => {
    const names = [value, ...others];
    if (el.tagName === 'SELECT') {
      const plain = t => t.trim().toLowerCase().replace(/^the /, ''), wanted = names.map(plain);
      const options = [...el.options].filter(o => !o.disabled);
      let option = options.find(o => wanted.includes(plain(o.value)) || wanted.includes(plain(o.text)));
      if (!option) {  // ("TX - Texas", "Texas (TX)", "US-TX": if just one of them could be it)
        const parts = o => [...o.text.split(/\s[-–|:]\s|[()]/), (o.value.match(/^[A-Z]{2}[-_]([A-Z]{2,3})$/) || [])[1] || ''];
        const could = options.filter(o => parts(o).some(p => p.trim() && wanted.includes(plain(p))));
        if (could.length === 1) option = could[0];
      }
      if (!option) return false;
      el.selectedIndex = option.index;
    } else {
      if (el.maxLength > 0 && value.length > el.maxLength) value = names.find(n => n.length <= el.maxLength) || value;
      const proto = el.tagName === 'TEXTAREA' ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
      Object.getOwnPropertyDescriptor(proto, 'value').set.call(el, value);
    }
    el.dispatchEvent(new Event('input', {bubbles: true}));
    el.dispatchEvent(new Event('change', {bubbles: true}));
    return true;
  };
  // Nothing chosen yet: also a menu still on its first line, "Select a state" (its value's those words, often)
  const empty = el => !el.value || (el.tagName === 'SELECT' && el.selectedIndex === 0 &&
    (el.options[0].disabled || /^\W*(select|choose|please|pick|state|country|province|region)?\W*$|^\W*(select|choose|please|pick)\b/i.test(el.options[0].text)));
  Object.defineProperty(window, '__eclipseAddress', {value: (token, address) => {
    if (token !== TOKEN || !scope) return 0;
    let filled = 0;
    for (const [el, kind] of fieldsOf(scope)) {
      const value = address[kind];
      if (value && empty(el) && set(el, value, (address.others || {})[kind] || [])) filled++;  // (never over something already typed)
    }
    return filled;
  }});
})();
"""


# --- Kept ---------------------------------------------------------------------------------------------------

def _path():
    return storage.data_dir() / "addresses.json"


def all_addresses() -> list[dict]:
    return (storage.read_json(_path()) or {}).get("addresses", [])


def _save(addresses):
    storage.write_json(_path(), {"addresses": addresses}, private=True)


def save(fields: dict, address_id: str | None = None) -> dict:
    """Add an address, or change the one with that id."""
    addresses = all_addresses()
    kept = {key: str(fields.get(key, "")).strip()[:500] for key, _ in FIELDS}
    found = next((a for a in addresses if a["id"] == address_id), None)
    if found is None:
        found = {"id": os.urandom(6).hex(), "created": time.time()}
        addresses.append(found)
    found.update(kept, changed=time.time())
    _save(addresses)
    return found


def delete(address_id: str):
    _save([a for a in all_addresses() if a["id"] != address_id])


# States and provinces by their letters: a menu has one or the other
REGIONS = {
    "US": "AL Alabama,AK Alaska,AZ Arizona,AR Arkansas,CA California,CO Colorado,CT Connecticut,DE Delaware,"
          "DC District of Columbia,FL Florida,GA Georgia,HI Hawaii,ID Idaho,IL Illinois,IN Indiana,IA Iowa,KS Kansas,"
          "KY Kentucky,LA Louisiana,ME Maine,MD Maryland,MA Massachusetts,MI Michigan,MN Minnesota,MS Mississippi,"
          "MO Missouri,MT Montana,NE Nebraska,NV Nevada,NH New Hampshire,NJ New Jersey,NM New Mexico,NY New York,"
          "NC North Carolina,ND North Dakota,OH Ohio,OK Oklahoma,OR Oregon,PA Pennsylvania,RI Rhode Island,"
          "SC South Carolina,SD South Dakota,TN Tennessee,TX Texas,UT Utah,VT Vermont,VA Virginia,WA Washington,"
          "WV West Virginia,WI Wisconsin,WY Wyoming,PR Puerto Rico",
    "CA": "AB Alberta,BC British Columbia,MB Manitoba,NB New Brunswick,NL Newfoundland and Labrador,NS Nova Scotia,"
          "NT Northwest Territories,NU Nunavut,ON Ontario,PE Prince Edward Island,QC Quebec,SK Saskatchewan,YT Yukon",
    "AU": "ACT Australian Capital Territory,NSW New South Wales,NT Northern Territory,QLD Queensland,"
          "SA South Australia,TAS Tasmania,VIC Victoria,WA Western Australia",
}
COUNTRIES = {"US": ["United States", "United States of America", "USA", "U.S.", "U.S.A.", "America"],
             "GB": ["United Kingdom", "UK", "GBR", "U.K.", "Great Britain",
                    "United Kingdom of Great Britain and Northern Ireland"],
             "CA": ["Canada", "CAN"], "AU": ["Australia", "AUS"]}


def country_code(text: str) -> str:
    """"US" for "USA", "united states" or "us"; "" for no country."""
    from PyQt6.QtCore import QLocale
    text = text.strip().casefold()
    if not text:
        return ""
    for code, names in COUNTRIES.items():
        if text in (code.casefold(), *(n.casefold() for n in names)):
            return code
    for land in QLocale.Country:
        code = QLocale.territoryToCode(land)
        if len(code) == 2 and code.isalpha() and text in (code.casefold(), QLocale.territoryToString(land).casefold()):
            return code
    return ""


def other_names(address: dict) -> dict:
    """What else its country, state and phone number go by, for a menu or a short field."""
    from PyQt6.QtCore import QLocale
    found = {}
    code = country_code(address.get("country", ""))
    if code:
        found["country"] = [code, *COUNTRIES.get(code, [QLocale.territoryToString(QLocale.codeToTerritory(code))])]
    region = address.get("region", "").strip().casefold()
    # (no country given: letters mean a state's, the United States first)
    for land in [code] if code else REGIONS:
        for line in REGIONS.get(land, "").split(","):
            letters, _, name = line.partition(" ")
            if region and region in (letters.casefold(), name.casefold()):
                found.setdefault("region", [letters, name])
    digits = "".join(c for c in address.get("tel", "") if c in "0123456789")
    if digits:
        ten = len(digits) == 11 and digits[0] == "1"  # (a US or Canadian number, its 1 left off)
        found["tel"] = [digits, *([digits[1:]] if ten else [])]
    return found


def for_page(address: dict) -> dict:
    """An address as the page script fills it: the name split for first and last name fields, and the street
    for one field or two lines."""
    name = address.get("name", "").split()
    street = [line.strip() for line in address.get("street", "").splitlines() if line.strip()]
    return {"name": address.get("name", ""), "given": name[0] if name else "",
            "family": " ".join(name[1:]), "email": address.get("email", ""), "tel": address.get("tel", ""),
            "org": address.get("org", ""), "street": ", ".join(street), "line1": street[0] if street else "",
            "line2": ", ".join(street[1:]), "city": address.get("city", ""), "region": address.get("region", ""),
            "postal": address.get("postal", ""), "country": address.get("country", ""),
            "others": other_names(address)}


def summary(address: dict) -> str:
    """One line for a button: "Home · Mason, 1 Infinite Loop"."""
    first_line = (address.get("street", "").splitlines() or [""])[0]
    parts = [p for p in (address.get("name", ""), first_line or address.get("city", "") or address.get("email", ""))
             if p]
    text = ", ".join(parts) or "Address"
    return f"{address['label']} · {text}" if address.get("label") else text


# --- On pages -----------------------------------------------------------------------------------------------

def script(token: str) -> webengine.Script:
    s = webengine.script(SCRIPT_NAME, SOURCE % {"token": json.dumps(token), "mark": json.dumps(ADDRESS_CALL)},
                         when=webengine.WHEN_READY)
    return s


def _fillable(url) -> bool:
    host = url.host().lower()
    return url.scheme() == "https" or (url.scheme() == "http" and (host == "localhost" or host.endswith(".localhost")))


class AddressCard(PickCard):
    """A form asking for your details: your saved addresses, to fill it with one."""

    def __init__(self, manager, view, host, addresses):
        site = view.url().host().removeprefix("www.")
        super().__init__(manager, view, host, "ph.address-book", f"Your details for <b>{_escape(site)}</b>",
                         [(summary(address), lambda chosen=address: manager.fill(self, chosen))
                          for address in addresses[:8]])


class Addresses(QObject):
    def __init__(self, browser):
        super().__init__(browser)
        self.browser = browser
        self.token = secrets.token_hex(16)  # (new each launch: a page can't know it)
        self._cards = {}

    def attach_profile(self, profile):
        scripts = profile.scripts()
        for old in scripts.find(SCRIPT_NAME):
            scripts.remove(old)
        scripts.insert(script(self.token))

    def attach(self, view):
        view.page().address_messages = lambda message, v=view: self._said(v, message)
        view.page().loadStarted.connect(lambda v=view: self._left(v))
        view.destroyed.connect(lambda _=None, key=id(view): self._cards.pop(key, None))

    def _said(self, view, message, tries=0):
        try:
            said = json.loads(message[len(ADDRESS_CALL):])
        except ValueError:
            return
        if not isinstance(said, dict) or not secrets.compare_digest(str(said.get("token", "")), self.token):
            return  # (not our script: a page making it up)
        if view.url().isEmpty() and tries < 20:  # (too soon: see Passwords._said)
            QTimer.singleShot(50, lambda: not _gone(view) and self._said(view, message, tries + 1))
            return
        if (said.get("kind") != "form" or not self.browser.store.settings.get(SETTING, True)
                or not _fillable(view.url()) or id(view) in self._cards):
            return
        saved = all_addresses()
        if saved:
            self._cards[id(view)] = AddressCard(self, view, self.browser.permissions._host_for(view), saved)

    def fill(self, card, address):
        if _gone(card):
            return
        call = (f"window.__eclipseAddress && window.__eclipseAddress({json.dumps(self.token)}, "
                f"{json.dumps(for_page(address))})")
        card.view.page().runJavaScript(call, WORLD)
        self.browser.site_asked(card.view.page(), "address", "given")
        self.close(card)

    def _left(self, view):
        card = self._cards.get(id(view))
        if card is not None:
            self.close(card)

    def close(self, card):
        if self._cards.get(id(card.view)) is card:
            del self._cards[id(card.view)]
        if not _gone(card):
            card.host_widget.removeEventFilter(card)
            card.deleteLater()

    def card_for(self, view):
        return self._cards.get(id(view))


# --- Settings → Addresses -------------------------------------------------------------------------------------

def _address_form(parent, browser, on_done, address=None):
    """Add an address, or change one: on_done(its fields) once saved. A native sheet where it can be (forms.py),
    else Qt's dialog."""
    from . import forms
    fields = [{"id": key, "kind": "lines" if key == "street" else "text", "label": label,
               "value": (address or {}).get(key, ""), "height": 56,
               "placeholder": {"label": "Home, Work…", "street": "Street, then apartment or suite on a second line"}
               .get(key, "")} for key, label in FIELDS]
    form = forms.open_form(browser, "Edit Address" if address else "Add Address", [forms.section(*fields)],
                           forms.save_buttons(), lambda _, values: on_done({k: str(values.get(k, "")) for k, _l in FIELDS}),
                           width=480, height=560, on_page=forms.native_page_of(parent))
    if form is not None:
        return form
    made = _address_dialog(parent, address)
    if made is not None:
        on_done(made)
    return None


def _address_dialog(parent, address=None):
    """Add an address, or change one (Qt's dialog): its fields, or None if cancelled."""
    from PyQt6.QtWidgets import QDialog, QDialogButtonBox, QFormLayout, QLayout, QLineEdit, QPlainTextEdit, QVBoxLayout
    dialog = QDialog(parent)
    dialog.setWindowTitle("Edit Address" if address else "Add Address")
    v = QVBoxLayout(dialog)
    v.setSizeConstraint(QLayout.SizeConstraint.SetFixedSize)
    v.setContentsMargins(20, 18, 20, 16)
    form = QFormLayout()
    edits = {}
    for key, label in FIELDS:
        if key == "street":
            edit = QPlainTextEdit((address or {}).get(key, ""))
            edit.setFixedHeight(56)
            edit.setPlaceholderText("Street, then apartment or suite on a second line")
        else:
            edit = QLineEdit((address or {}).get(key, ""))
            edit.setPlaceholderText({"label": "Home, Work…"}.get(key, ""))
        edit.setMinimumWidth(320)
        edits[key] = edit
        form.addRow(label, edit)
    v.addLayout(form)
    buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
    buttons.accepted.connect(dialog.accept)
    buttons.rejected.connect(dialog.reject)
    v.addWidget(buttons)
    if not dialog.exec():
        return None
    return {key: (edit.toPlainText() if key == "street" else edit.text()) for key, edit in edits.items()}


def settings_page(settings):
    from PyQt6.QtWidgets import QCheckBox, QHBoxLayout, QLabel, QVBoxLayout, QWidget
    browser = settings.browser
    page = QWidget()
    outer = QVBoxLayout(page)
    outer.setContentsMargins(0, 0, 0, 0)

    def add():
        def made(fields):
            if any(fields.values()):
                save(fields)
                fill()
        _address_form(settings, browser, made)

    def edit(address):
        def changed(fields):
            save(fields, address["id"])
            fill()
        _address_form(settings, browser, changed, address)

    def remove(address):
        def gone():
            delete(address["id"])
            fill()
        prompts.confirm(settings, "Remove Address", f"Remove {summary(address)}?", gone, action="Remove",
                        destructive=True)

    def fill():
        while outer.count():
            item = outer.takeAt(0)
            if item.widget() is not None:
                item.widget().hide()
                item.widget().deleteLater()
        switch = QCheckBox()
        switch.setChecked(browser.store.settings.get(SETTING, True))
        switch.toggled.connect(lambda on: (browser.store.settings.__setitem__(SETTING, on),
                                           browser.store.schedule_save()))
        add_button = QPushButton("Add…")
        add_button.clicked.connect(add)
        rows = [settings._row("Offer to fill in your details", "On a form asking for your name, address, email or "
                              "phone, a card offers your saved addresses. Only empty fields are filled.", switch),
                settings._row("Your addresses", "Kept on this Mac, readable only by your account.", add_button)]
        for address in all_addresses():
            actions = QWidget()
            a = QHBoxLayout(actions)
            a.setContentsMargins(0, 0, 0, 0)
            for label, act in (("Edit", lambda _=False, x=address: edit(x)),
                               ("Remove", lambda _=False, x=address: remove(x))):
                button = QPushButton(label)
                button.clicked.connect(act)
                a.addWidget(button)
            details = ", ".join(p for p in (address.get("email", ""), address.get("tel", ""),
                                            address.get("city", "")) if p)
            rows.append(settings._row(summary(address), details or None, actions))
        if not all_addresses():
            empty = QLabel("None yet. Add one, and checkout and sign-up forms can be filled in a click.")
            empty.setObjectName("Hint")
            empty.setContentsMargins(0, 8, 0, 8)
            rows.append(empty)
        outer.addWidget(settings._card(rows))
        outer.addStretch(1)
    fill()
    return page


class AddressesFeature(Feature):
    name = "addresses"

    def __init__(self, window):
        super().__init__(window)
        self.addresses = Addresses(window)

    def profile_ready(self, profile):
        self.addresses.attach_profile(profile)

    def view_created(self, view, tab):
        self.addresses.attach(view)

    def settings_pages(self):
        return [("addresses", "ph.address-book", "Addresses", settings_page, "downloads")]


FEATURE = AddressesFeature
