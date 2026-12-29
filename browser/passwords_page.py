# Settings' Passwords & Passkeys page (passwords.py saves and fills them).

import sqlite3
import sys
import threading
import time
from pathlib import Path

from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtWidgets import QPushButton

from . import net, owner, passkey_store, password_store, prompts, recovery
from .errand import tell
from .page_menu import rounded
from .passkeys import _Answer
from .shortcuts import for_here
from .sidebar_common import allow
from .timefmt import portable
from .passwords import (FILL_SETTING, NEVER_SETTING, SAVE_SETTING, UNLOCK_SETTING, _Done, _login_dialog, _pin_dialog,
                        copy_secret)

MAC = sys.platform == "darwin"
LINUX = sys.platform == "linux"  # (where it's the recovery PIN that says it's you: owner.py)


def settings_page(settings):
    """Passwords & Passkeys: the recovery PIN, importing, your passwords (after Touch ID), and your passkeys."""
    from PyQt6.QtCore import QFile
    from PyQt6.QtWidgets import (QApplication, QCheckBox, QFileDialog, QHBoxLayout, QLineEdit, QMenu,
                                 QVBoxLayout, QWidget)
    from .settings import _combo
    browser = settings.browser
    page = QWidget()
    outer = QVBoxLayout(page)
    outer.setContentsMargins(0, 0, 0, 0)
    state = {"shown": False, "search": "", "breaches": None}  # (breaches: login id → times seen, once checked)

    def busy(work):
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            return work()
        finally:
            QApplication.restoreOverrideCursor()

    def set_pin():
        def chosen(pin):
            had_one = recovery.is_set()
            browser.toast("Recovery PIN set" if busy(lambda: recovery.set_pin(pin))
                          else "Enter your current PIN with Recover… first" if recovery.needs_entering()
                          else "Couldn't keep the recovery PIN in the Keychain")
            if not had_one:
                browser.passkeys.checks_changed()  # (sites are told this computer can check it's you, from now on)
            fill()

        def choose():
            asks = (" Eclipse also asks for it before it shows or fills in what you've saved. Forget it, and Eclipse "
                    "won't show them here again." if LINUX else "")
            _pin_dialog(settings, browser, "Change Recovery PIN" if recovery.is_set() else "Set a Recovery PIN",
                        for_here("With a recovery PIN, a locked copy of your passwords and passkeys goes into your "
                                 "backups, so you can get them back on another Mac or after reinstalling.") + asks,
                        True, chosen,
                        note=f"At least {recovery.MIN_PIN} characters. Keep it somewhere safe: nobody, not even "
                             f"Eclipse's maker, can open that copy without it.")
        if not owner.by_pin():
            choose()
            return
        # (it's what says it's you: changed without the old one, anybody here could make it theirs)
        answer = page._checking = _Answer(page)
        answer.answered.connect(lambda ok: ok and choose())
        owner.ask(settings, "change it", answer.answered.emit)

    def recover():
        def given(pin):
            brought = busy(lambda: recovery.unlock(pin))
            if brought is None:
                prompts.tell(settings, "Recover", "That isn't the recovery PIN these were saved with.", warning=True)
            else:
                browser.toast(f"Brought back {brought} password{'' if brought == 1 else 's'} and passkey"
                              f"{'' if brought == 1 else 's'}" if brought else "Everything's already here")
            fill()
        _pin_dialog(settings, browser, "Recover Passwords and Passkeys",
                    for_here("Enter the recovery PIN you set on your other Mac."), False, given)

    def imported(rows, source):
        try:
            brought = password_store.import_rows(rows, source)
            added, changed, same = brought
        except password_store.Locked:
            prompts.tell(settings, "Import", "Your saved passwords need your recovery PIN first.", warning=True)
            return False
        kept, left_out = getattr(brought, "kept", 0), getattr(rows, "left_out", 0)
        prompts.tell(settings, "Import", f"From {source}: {added} new, {changed} updated"
                                         f"{f', {same} you had already' if same else ''}."
                                         + (f" {kept} you've changed since {'is' if kept == 1 else 'are'} as "
                                            f"{'it was' if kept == 1 else 'they were'}." if kept else "")
                                         + (f" {left_out} without a website {'was' if left_out == 1 else 'were'} left out."
                                            if left_out else ""))
        fill()
        return True

    def from_browser(name):
        title = f"Import from {name}"

        def go():
            finished = _Done(page)

            def got(secret):
                if secret is None:
                    prompts.tell(settings, title, f"{name}'s passwords couldn't be opened (macOS wasn't allowed "
                                                  f"to share {name}'s key).", warning=True)
                    return
                try:
                    rows = busy(lambda: password_store.read_browser(name, secret))
                except (OSError, sqlite3.Error) as error:
                    prompts.tell(settings, title, f"Couldn't read {name}'s passwords: {error}", warning=True)
                    return
                imported(rows, name)
            finished.done.connect(got)

            def work():
                secret = password_store.browser_secret(name)
                tell(finished, lambda: finished.done.emit(secret))
            threading.Thread(target=work, daemon=True).start()
        prompts.confirm(settings, title, f"macOS will ask whether Eclipse may use {name}'s key for its saved "
                        f"passwords. Click Allow (not Always Allow) to bring them over.", go, action="Continue")

    def from_file():
        path, _ = QFileDialog.getOpenFileName(settings, "Import Passwords", "", "Passwords export (*.csv)")
        if not path:
            return
        try:
            with open(path, encoding="utf-8-sig") as f:
                rows = password_store.parse_csv(f.read())
        except (OSError, ValueError, UnicodeDecodeError) as error:
            prompts.tell(settings, "Import Passwords", str(error), warning=True)
            return
        if imported(rows, "a file"):
            prompts.confirm(settings, "Import Passwords", "That file holds every password in it as plain text. Move "
                            "it to the Trash?", lambda: QFile.moveToTrash(path), action="Move to Trash")

    def export():
        def chosen():
            prompts.confirm(settings, "Export Passwords", "The file will hold every saved password as plain text: "
                            "anyone who gets it can read them. Delete it once you've imported it where you're taking "
                            "them.", save, action="Export…")

        def save():
            path, _ = QFileDialog.getSaveFileName(settings, "Export Passwords",
                                                  # (not Documents: often synced to iCloud, in plain text)
                                                  str(Path.home() / "Downloads" / "Eclipse Passwords.csv"),
                                                  "Passwords export (*.csv)")
            if not path:
                return
            try:
                entries = password_store.logins()
                password_store.write_export(path, entries)
            except (password_store.Locked, OSError) as error:
                prompts.tell(settings, "Export Passwords", str(error) or "Your saved passwords are locked.",
                             warning=True)
                return
            browser.toast(f"Exported {len(entries)} password{'' if len(entries) == 1 else 's'}")
        answer = page._checking = _Answer(page)
        answer.answered.connect(lambda ok: ok and chosen())
        if not owner.can():
            chosen()
        elif not owner.ask(settings, "export your saved passwords", answer.answered.emit):
            browser.toast("This Mac couldn't check it's you")

    def check_breaches():
        def checked(found):
            if isinstance(found, Exception):
                prompts.tell(settings, "Breached Passwords", f"Couldn't reach Have I Been Pwned: "
                             f"{net.describe(found)}.", warning=True)
                return
            entries = password_store.logins()
            state["breaches"] = {password_store.breach_key(p): n for p, n in found.items()}
            count = sum(1 for e in entries if e["password"] in found)
            browser.toast(f"{count} of your passwords {'has' if count == 1 else 'have'} turned up in data breaches: "
                          "worth changing" if count else "None of your passwords have turned up in a known breach")
            state["shown"] = True
            fill()

        def check():
            passwords = [e["password"] for e in password_store.logins()]
            finished = _Done(page)
            finished.done.connect(checked)

            def work():
                try:
                    found = password_store.breached(passwords)
                except Exception as error:  # noqa: BLE001 (offline, the service down: say so)
                    found = error
                tell(finished, lambda: finished.done.emit(found))
            threading.Thread(target=work, daemon=True).start()
            browser.toast("Checking your passwords against known breaches…")
        answer = page._checking = _Answer(page)
        answer.answered.connect(lambda ok: ok and check())
        if not owner.can():
            check()
        elif not owner.ask(settings, "check your passwords against known breaches", answer.answered.emit):
            browser.toast("This Mac couldn't check it's you")

    def show_passwords():
        if state["shown"]:
            state["shown"] = False
            fill()
            return
        answer = page._checking = _Answer(page)

        def answered(ok):
            if ok:
                state["shown"] = True
                fill()
        answer.answered.connect(answered)
        if not owner.can():
            answered(True)
        elif not owner.ask(settings, "show your saved passwords", answer.answered.emit):
            browser.toast("This Mac couldn't check it's you")

    def copy(login):
        clipboard = QApplication.clipboard()
        copy_secret(login["password"])
        browser.toast(f"Copied the password for {password_store.site_of(login['origin'])}: it's cleared in a minute")
        QTimer.singleShot(60_000, lambda: clipboard.text() == login["password"] and clipboard.clear())

    def copy_code(login):
        code, left = password_store.otp_code(login["otp"])
        clipboard = QApplication.clipboard()
        copy_secret(code)
        browser.toast(f"Copied the code for {password_store.site_of(login['origin'])}: good for {left} more seconds")
        QTimer.singleShot(60_000, lambda: clipboard.text() == code and clipboard.clear())

    def add_login():
        def made(login):
            try:
                saved = password_store.add(login["url"], login["username"], login["password"], source="Eclipse")
                if login["otp"]:
                    password_store.update(saved["id"], otp=login["otp"])
            except (password_store.Locked, OSError) as error:
                prompts.tell(settings, "Add Password", "Your saved passwords need your recovery PIN first."
                             if isinstance(error, password_store.Locked) else str(error), warning=True)
            fill()
        _login_dialog(settings, browser, made)

    def edit_login(login):
        def changed(new):
            password_store.update(login["id"], **new)
            fill()
        _login_dialog(settings, browser, changed, login)

    def remove_login(login):
        def gone():
            password_store.delete(login["id"])
            fill()
        prompts.confirm(settings, "Remove Password", f"Remove your saved password for "
                        f"{password_store.site_of(login['origin'])} ({login['username'] or 'no username'})?", gone,
                        action="Remove", destructive=True)

    def remove_passkey(passkey):
        site = passkey["rp_id"]

        def gone():
            passkey_store.delete(passkey["id"])
            fill()
        syncing = browser.feature("passkey_sync")
        elsewhere = " It goes from your other computers too." if syncing is not None and syncing.on() else ""
        prompts.confirm(settings, "Remove Passkey", f"Remove your passkey for {site} "
                        f"({passkey.get('user_name') or 'your account'})? You'll need another way to sign in to "
                        f"{site}.{elsewhere}", gone, action="Remove", destructive=True)

    def setting(key, value):
        browser.store.settings[key] = value
        browser.store.schedule_save()

    def sync_passkeys(on):
        feature = browser.feature("passkey_sync")
        setting(feature.setting, on)
        feature.setting_changed()
        refill_later.start()  # (not in the middle of the switch's own click)

    def unlock_theirs():
        def given(pin):
            came = busy(lambda: browser.feature("passkey_sync").unlock(pin))
            if came is None:
                prompts.tell(settings, "Sync Passkeys", "That isn't that computer's recovery PIN.", warning=True)
            else:
                browser.toast(f"{came} passkey{'' if came == 1 else 's'} came from your other computers" if came
                              else "Everything's already here")
            fill()
        _pin_dialog(settings, browser, "Passkeys from Your Other Computer",
                    "Enter the recovery PIN you set there. It's needed once, till it's changed.", False, given)

    def sync_rows():
        """Passkeys on your other computers: the switch, and any whose PIN hasn't been entered here."""
        feature = browser.feature("passkey_sync")
        if feature is None or (LINUX and feature.folder() is None):
            return []
        box = QCheckBox()
        box.setChecked(bool(browser.store.settings.get(feature.setting)) and feature.possible())
        box.setEnabled(feature.possible())
        box.toggled.connect(sync_passkeys)
        engine = feature._engine()
        needs = ("Turn on Sync in General first." if engine is None or not engine.on() else
                 "Set a recovery PIN first: they're locked with it." if not recovery.is_set() else
                 "Enter your recovery PIN with Recover… first." if recovery.needs_entering() else
                 "Turn it on on each one. A copy locked with your recovery PIN goes where Sync does: anyone who got "
                 "hold of it could keep guessing at the PIN, so use a long one.")
        rows = [settings._row("Sync passkeys with your other computers", needs, box)]
        if feature.on() and feature.locked:
            names = ", ".join(sorted({f["name"] for f in feature.locked}))
            button = QPushButton("Unlock…")
            button.clicked.connect(unlock_theirs)
            rows.append(settings._row(f"Passkeys from {names}", "Locked with the recovery PIN you set there.", button))
        return rows

    def fill():
        while outer.count():
            item = outer.takeAt(0)
            if item.widget() is not None:
                item.widget().hide()
                item.widget().deleteLater()
        store_settings = browser.store.settings
        # The recovery PIN
        pin_button = QPushButton("Change PIN…" if recovery.is_set() else "Set PIN…")
        pin_button.clicked.connect(set_pin)
        if recovery.needs_entering():  # (Recover… with the PIN first: changing it now would lose what's waiting)
            pin_button.setEnabled(False)
            pin_button.setToolTip("Bring your passwords and passkeys back with your current PIN first")
        rows = [settings._row("Recovery PIN", "Set: your passwords and passkeys are in your backups, locked with it."
                              if recovery.is_set() else "Not set: your passwords and passkeys are only on this Mac.",
                              pin_button)]
        waiting = len(passkey_store.missing()) + (1 if password_store.needs_recovery() else 0)
        if waiting and recovery.is_set():
            back = QPushButton("Recover…")
            back.clicked.connect(recover)
            rows.append(settings._row("Bring back your passwords and passkeys",
                                      "They came from a backup or another Mac: your recovery PIN brings them back.",
                                      back))
        cards = [settings._card(rows)]
        # Passwords
        locked = password_store.needs_recovery()
        try:
            logins = [] if locked else password_store.logins()
        except password_store.Locked:
            logins, locked = [], True
        import_button = QPushButton("Import ▾")
        menu = QMenu(import_button)
        rounded(menu)
        for name in password_store.browsers_installed():
            menu.addAction(f"From {name}…", lambda _=False, n=name: from_browser(n))
        menu.addAction("From a File (Passwords, Chrome, Firefox…)…", from_file)
        import_button.setMenu(menu)
        none = "Your passwords need your recovery PIN first" if locked else "No passwords are saved yet"
        export_button = QPushButton("Export…")
        export_button.clicked.connect(export)
        allow(export_button, logins, none)
        show_button = QPushButton("Hide" if state["shown"] else "Show…")
        show_button.clicked.connect(show_passwords)
        allow(show_button, logins, none)
        buttons = QWidget()
        h = QHBoxLayout(buttons)
        h.setContentsMargins(0, 0, 0, 0)
        add_button = QPushButton("Add…")
        add_button.clicked.connect(add_login)
        allow(add_button, not locked, "Bring your passwords back with your recovery PIN first")
        h.addWidget(import_button)
        h.addWidget(export_button)
        h.addWidget(add_button)
        h.addWidget(show_button)
        count = len(logins)
        about = ("Locked: they came from a backup and need your recovery PIN." if locked else
                 f"{count} saved, encrypted on this computer. " + (
                     "Showing them asks for your recovery PIN." if owner.can() else
                     "Anyone using it can see them" + (": set a recovery PIN, and Eclipse asks for it first." if LINUX
                                                       else "."))
                 if count and not MAC else
                 f"{count} saved, encrypted on this Mac. Showing them asks for Touch ID or your Mac's password."
                 if count else "None yet. Import them from a file exported by Chrome, Firefox or a password manager."
                 if not MAC else "None yet. Import them from Arc, or from a file exported by Passwords (File → Export "
                               "All Passwords), Chrome or Firefox.")
        fill_box, save_box = QCheckBox(), QCheckBox()
        fill_box.setChecked(store_settings.get(FILL_SETTING, True))
        fill_box.toggled.connect(lambda on: setting(FILL_SETTING, on))
        save_box.setChecked(store_settings.get(SAVE_SETTING, True))
        save_box.toggled.connect(lambda on: setting(SAVE_SETTING, on))
        ask = _combo([("launch", "Once each time Eclipse opens"), ("every", "Every time")],
                     store_settings.get(UNLOCK_SETTING, "launch"))
        ask.currentIndexChanged.connect(lambda: setting(UNLOCK_SETTING, ask.currentData()))
        saved_row = settings._row("Saved passwords", about, None)
        h.addStretch(1)
        saved_row.layout().itemAt(0).layout().addSpacing(6)
        saved_row.layout().itemAt(0).layout().addWidget(buttons)  # (under the words: four buttons beside them crushed them)
        rows = [saved_row,
                settings._row("Offer to fill passwords", "A card on a sign-in page offers your accounts for the site.",
                              fill_box),
                settings._row("Offer to save passwords", "After you sign in somewhere new.", save_box),
                *([settings._row(f"Ask for {owner.asks_for()} before filling", None, ask)] if owner.asks_for() else [])]
        breach_button = QPushButton("Check")
        breach_button.clicked.connect(check_breaches)
        allow(breach_button, logins, none)
        found = state["breaches"]
        rows.append(settings._row(
            "Breached passwords",
            ("Checked: " + (f"{sum(1 for e in logins if password_store.breach_key(e['password']) in found)} turned "
                            f"up in known data breaches (flagged below)." if found else
                            "none turned up in a known breach.") + " " if found is not None else "") +
            "Asks Have I Been Pwned, sending only the first 5 characters of each password's SHA-1 hash, never the "
            "password: the match is found on this Mac.", breach_button))
        never = store_settings.get(NEVER_SETTING, [])
        if never:
            clear = QPushButton("Clear")
            clear.clicked.connect(lambda: (setting(NEVER_SETTING, []), fill()))
            rows.append(settings._row("Never saved for", ", ".join(sorted(never)[:6]) + ("…" if len(never) > 6 else ""),
                                      clear))
        cards.append(settings._card(rows))
        if state["shown"] and logins:
            search = QLineEdit(state["search"])
            search.setPlaceholderText("Search")
            search.textChanged.connect(lambda text: (state.__setitem__("search", text), refill_later.start()))
            wanted = state["search"].lower()
            issues = password_store.health(logins, state["breaches"])
            reused = sum("reused" in found for found in issues.values())
            weak = sum("weak" in found for found in issues.values())
            leaked = sum("breached" in found for found in issues.values())
            summary = ((f"{leaked} in data breaches, " if leaked else "") +
                       f"{reused} reused on more than one site, {weak} easy to guess. Worth changing on those sites "
                       f"(Edit, then Suggest a Strong One)." if issues else "None reused, none easy to guess.")
            listed = [settings._row("", summary, search)]
            for login in sorted(logins, key=lambda e: (password_store.site_of(e["origin"]), e["username"])):
                site = password_store.site_of(login["origin"])
                if wanted and wanted not in site and wanted not in login["username"].lower():
                    continue
                actions = QWidget()
                a = QHBoxLayout(actions)
                a.setContentsMargins(0, 0, 0, 0)
                for label, act in (("Copy", lambda _=False, e=login: copy(e)),
                                   *([("Code", lambda _=False, e=login: copy_code(e))] if login.get("otp") else []),
                                   ("Edit", lambda _=False, e=login: edit_login(e)),
                                   ("Remove", lambda _=False, e=login: remove_login(e))):
                    button = QPushButton(label)
                    button.clicked.connect(act)
                    a.addWidget(button)
                flags = {"breached": "⚠︎ in a data breach", "reused": "⚠︎ reused", "weak": "⚠︎ easy to guess"}
                note = "".join(f" · {flags[i]}" for i in issues.get(login["id"], []))
                note += " · verification codes" if login.get("otp") else ""
                listed.append(settings._row(site, (login["username"] or "No username") + note, actions))
            cards.append(settings._card(listed))
        if MAC:  # (iCloud Keychain)
            icloud = QCheckBox()
            icloud.setEnabled(False)
            icloud.setToolTip("Waiting for Apple's approval")
            cards.append(settings._card([settings._row(
                "Use iCloud Keychain", "Coming once Apple approves Eclipse as a browser for it (macOS lets only approved "
                                       "browsers use iCloud Keychain). Passwords and passkeys saved here can then move "
                                       "over with macOS's import.", icloud)]))
        # Passkeys
        passkeys = sorted(passkey_store.all_passkeys(), key=lambda p: (p["rp_id"], p.get("user_name", "")))
        listed = []
        for passkey in passkeys:
            remove_button = QPushButton("Remove")
            remove_button.clicked.connect(lambda _=False, p=passkey: remove_passkey(p))
            when = time.strftime(portable("%b %-d, %Y"), time.localtime(passkey.get("created") or 0))
            note = ("" if passkey_store.has_key(passkey) else " · needs your recovery PIN" if recovery.is_set()
                    else " · not on this Mac (no recovery PIN was set)")
            listed.append(settings._row(f"Passkey · {passkey['rp_id']}",
                                        f"{passkey.get('user_name') or 'Your account'} · saved {when}{note}",
                                        remove_button))
        if not listed:
            listed = [settings._row("No passkeys yet", "When a site offers to make a passkey, Eclipse can save it: "
                                                       "you then sign in with " + (
                                                           owner.asks_for() or ("Windows Hello" if not LINUX else "it")) + ", no password to type." + (
                                                           " Many sites only offer once you've set a recovery PIN."
                                                           if LINUX and not owner.can() else ""), None)]
        cards.append(settings._card([*sync_rows(), *listed]))
        outer.addWidget(settings._stack(*cards))

    refill_later = QTimer(page, singleShot=True, interval=250, timeout=fill)
    fill()
    return page
