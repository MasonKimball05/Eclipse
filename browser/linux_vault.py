# secure_store.py's Linux side: the keys that lock your passwords and passkeys, kept in the desktop's keyring (GNOME's,
# or KDE's wallet: whichever answers as the "Secret Service"), through libsecret. Ubuntu's opens with your sign-in; one
# that's closed asks for its password itself, the first time it's needed.
#
# Like Windows' Credential Manager, and unlike macOS's Keychain, it doesn't ask before another program you run reads
# them: anything running as you could.

import base64
import ctypes
import os
import sys

_secret = _glib = None
ATTRIBUTES = ("service", "account")


class _Attribute(ctypes.Structure):
    _fields_ = [("name", ctypes.c_char_p), ("type", ctypes.c_int)]  # (0: a string)


class _Schema(ctypes.Structure):
    _fields_ = [("name", ctypes.c_char_p), ("flags", ctypes.c_int), ("attributes", _Attribute * 32),
                ("reserved", ctypes.c_int), ("reserved_pointers", ctypes.c_void_p * 7)]


_SCHEMA = _Schema(b"browser.eclipse.Vault", 0)
for _i, _name in enumerate(ATTRIBUTES):
    _SCHEMA.attributes[_i] = _Attribute(_name.encode(), 0)

if sys.platform == "linux":
    try:
        _secret, _glib = ctypes.CDLL("libsecret-1.so.0"), ctypes.CDLL("libglib-2.0.so.0")
    except OSError:
        _secret = _glib = None
if _secret is not None:
    _p, _s = ctypes.c_void_p, ctypes.c_char_p
    for _lib, _name, _gives, _takes in (
            (_glib, "g_hash_table_new", _p, [_p, _p]), (_glib, "g_hash_table_insert", ctypes.c_int, [_p, _s, _s]),
            (_glib, "g_hash_table_unref", None, [_p]), (_glib, "g_error_free", None, [_p]),
            (_secret, "secret_password_storev_sync", ctypes.c_int, [_p, _p, _s, _s, _s, _p, _p]),
            (_secret, "secret_password_lookupv_sync", _p, [_p, _p, _p, _p]),
            (_secret, "secret_password_clearv_sync", ctypes.c_int, [_p, _p, _p, _p]),
            (_secret, "secret_password_free", None, [_p])):
        getattr(_lib, _name).restype, getattr(_lib, _name).argtypes = _gives, _takes


def available() -> bool:
    return _secret is not None and bool(os.environ.get("DBUS_SESSION_BUS_ADDRESS"))  # (no desktop, no keyring)


class _Call:
    """One call's attributes and error, freed at the end of it."""

    def __init__(self, service, account):
        self.kept = [b"service", service.encode(), b"account", account.encode()]  # (the table only points at them)
        self.error = ctypes.c_void_p()

    def __enter__(self):
        self.table = _glib.g_hash_table_new(ctypes.cast(_glib.g_str_hash, ctypes.c_void_p),
                                            ctypes.cast(_glib.g_str_equal, ctypes.c_void_p))
        for name, value in (self.kept[:2], self.kept[2:]):
            _glib.g_hash_table_insert(self.table, name, value)
        return self

    def __exit__(self, *exc):
        _glib.g_hash_table_unref(self.table)
        if self.error.value:
            _glib.g_error_free(self.error)


def store(service: str, account: str, secret: bytes, label: str = "") -> bool:
    if not available() or not secret:
        return False
    with _Call(service, account) as call:  # (kept as text: the keyring's secrets are, and a key is any bytes)
        return bool(_secret.secret_password_storev_sync(
            ctypes.byref(_SCHEMA), call.table, b"default", (label or account).encode(), base64.b64encode(secret), None,
            ctypes.byref(call.error))) and not call.error.value


def load(service: str, account: str) -> bytes | None:
    if not available():
        return None
    with _Call(service, account) as call:
        found = _secret.secret_password_lookupv_sync(ctypes.byref(_SCHEMA), call.table, None, ctypes.byref(call.error))
        if not found:
            return None
        try:
            return base64.b64decode(ctypes.string_at(found), validate=True)
        except ValueError:
            return None
        finally:
            _secret.secret_password_free(found)


def delete(service: str, account: str) -> bool:
    if not available():
        return False
    with _Call(service, account) as call:
        _secret.secret_password_clearv_sync(ctypes.byref(_SCHEMA), call.table, None, ctypes.byref(call.error))
        return not call.error.value  # (nothing there to remove is fine too)
