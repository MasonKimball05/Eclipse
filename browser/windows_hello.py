# Windows' check that it's you (Windows Hello: face, fingerprint or PIN), for passkeys: what Touch ID is on a Mac.
#
# Windows offers it as a WinRT class, UserConsentVerifier, reached here through its plain COM interfaces, with no
# package to install. Anything at all going wrong counts as "not checked", never as "it's you": without it, Eclipse's
# passkeys work as before on Windows, for sites that don't insist on a check. (Passwords and cards don't use it.)
#
# Interface ids and the order of their methods are from Microsoft's own headers (UserConsentVerifierInterop.h and
# windows.security.credentials.ui.h). Answers are looked for every so often, rather than having Windows call back.

import ctypes
import sys
import uuid

from PyQt6.QtCore import QObject, QTimer

CLASS = "Windows.Security.Credentials.UI.UserConsentVerifier"
STATICS = "af4f3f91-564c-4ddc-b8b5-973447627c65"        # IUserConsentVerifierStatics
INTEROP = "39e050c3-4e74-441a-8dc0-b81104df949c"        # IUserConsentVerifierInterop
RESULT_LATER = "fd596ffd-2318-558f-9dbe-d21df43764a5"   # IAsyncOperation<UserConsentVerificationResult>
ASYNC_INFO = "00000036-0000-0000-c000-000000000046"     # IAsyncInfo
QUERY, RELEASE, FIRST = 0, 2, 6  # (where methods are in an interface: every WinRT one's own start at 6)
STARTED, COMPLETED = 0, 1  # (AsyncStatus)
AVAILABLE = VERIFIED = 0   # (UserConsentVerifierAvailability, UserConsentVerificationResult)
LOOK_MS = 100
MOST_LOOKS = 5 * 60 * 1000 // LOOK_MS  # (five minutes)


class _Guid(ctypes.Structure):
    _fields_ = [("bytes", ctypes.c_ubyte * 16)]

    def __init__(self, text):
        super().__init__((ctypes.c_ubyte * 16)(*uuid.UUID(text).bytes_le))


class _Windows:
    """The calls themselves. Each raises OSError if Windows says no."""

    def __init__(self):
        self.dll = ctypes.WinDLL("combase")
        pointer = ctypes.c_void_p
        for name, args in (("WindowsCreateString", [ctypes.c_wchar_p, ctypes.c_uint32, ctypes.POINTER(pointer)]),
                           ("WindowsDeleteString", [pointer]),
                           ("RoGetActivationFactory", [pointer, ctypes.POINTER(_Guid), ctypes.POINTER(pointer)])):
            getattr(self.dll, name).argtypes, getattr(self.dll, name).restype = args, ctypes.c_int32

    @staticmethod
    def _good(result):
        if result < 0:
            raise OSError(f"Windows said {result & 0xFFFFFFFF:#010x}")

    def _call(self, thing, index, types, *args):
        table = ctypes.cast(ctypes.cast(thing, ctypes.POINTER(ctypes.c_void_p))[0], ctypes.POINTER(ctypes.c_void_p))
        self._good(ctypes.WINFUNCTYPE(ctypes.c_int32, ctypes.c_void_p, *types)(table[index])(thing, *args))

    def release(self, thing):
        table = ctypes.cast(ctypes.cast(thing, ctypes.POINTER(ctypes.c_void_p))[0], ctypes.POINTER(ctypes.c_void_p))
        ctypes.WINFUNCTYPE(ctypes.c_uint32, ctypes.c_void_p)(table[RELEASE])(thing)

    def _string(self, text):
        made = ctypes.c_void_p()
        self._good(self.dll.WindowsCreateString(text, len(text.encode("utf-16-le")) // 2, ctypes.byref(made)))
        return made

    def _factory(self, interface):
        name, found = self._string(CLASS), ctypes.c_void_p()
        try:
            self._good(self.dll.RoGetActivationFactory(name, ctypes.byref(_Guid(interface)), ctypes.byref(found)))
        finally:
            self.dll.WindowsDeleteString(name)
        return found

    def ask_available(self):
        """Start asking whether it's set up: an operation, to look at with `status`."""
        factory, later = self._factory(STATICS), ctypes.c_void_p()
        try:
            self._call(factory, FIRST, [ctypes.POINTER(ctypes.c_void_p)], ctypes.byref(later))
        finally:
            self.release(factory)
        return later

    def ask_owner(self, window: int, reason: str):
        """Start the check, over this window."""
        factory, later, text = self._factory(INTEROP), ctypes.c_void_p(), None
        try:
            text = self._string(reason)
            self._call(factory, FIRST, [ctypes.c_void_p, ctypes.c_void_p, ctypes.POINTER(_Guid),
                                        ctypes.POINTER(ctypes.c_void_p)],
                       window, text, ctypes.byref(_Guid(RESULT_LATER)), ctypes.byref(later))
        finally:
            if text is not None:
                self.dll.WindowsDeleteString(text)
            self.release(factory)
        return later

    def _info(self, later):
        info = ctypes.c_void_p()
        self._call(later, QUERY, [ctypes.POINTER(_Guid), ctypes.POINTER(ctypes.c_void_p)],
                   ctypes.byref(_Guid(ASYNC_INFO)), ctypes.byref(info))
        return info

    def status(self, later) -> int:
        info, found = self._info(later), ctypes.c_int32(-1)
        try:
            self._call(info, FIRST + 1, [ctypes.POINTER(ctypes.c_int32)], ctypes.byref(found))
        finally:
            self.release(info)
        return found.value

    def cancel(self, later):
        info = self._info(later)
        try:
            self._call(info, FIRST + 3, [])
        finally:
            self.release(info)

    def result(self, later) -> int:
        found = ctypes.c_int32(-1)
        self._call(later, FIRST + 2, [ctypes.POINTER(ctypes.c_int32)], ctypes.byref(found))
        return found.value


_windows = None   # (_Windows, once it's been reached; the tests' stand-in)
_waiting = set()  # (what's being waited for: kept till it's answered)
_ready = False    # (whether Windows last said it's set up)


def _reach():
    global _windows
    if _windows is None and sys.platform == "win32":
        _windows = _Windows()
    return _windows


class _Wait(QObject):
    """An operation, looked at till it's over: then done(its result, or None if it came to nothing)."""

    def __init__(self, windows, later, done):
        super().__init__()
        self.windows, self.later, self.done, self.looks = windows, later, done, 0
        self.timer = QTimer(self, interval=LOOK_MS, timeout=self.look)
        self.timer.start()
        _waiting.add(self)

    def look(self):
        result = None
        self.looks += 1
        try:
            status = self.windows.status(self.later)
            if status == STARTED:
                if self.looks < MOST_LOOKS:
                    return
                self.windows.cancel(self.later)
            elif status == COMPLETED:
                result = self.windows.result(self.later)
        except Exception:  # (not checked, then)
            result = None
        self.timer.stop()
        _waiting.discard(self)
        try:
            self.windows.release(self.later)
        except Exception:
            pass
        self.done(result)


def look():
    """Ask Windows whether Hello is set up here; `available` says so once it's answered (a moment)."""
    def answered(result):
        global _ready
        _ready = result == AVAILABLE and result is not None
    try:
        if (windows := _reach()) is not None:
            _Wait(windows, windows.ask_available(), answered)
    except Exception:
        answered(None)


def available() -> bool:
    return _ready


def verify(window: int, reason: str, done) -> bool:
    """Ask that it's you, over this window: done(bool) once it's answered. False if it couldn't even ask."""
    try:
        windows = _reach()
        if windows is None:
            return False
        later = windows.ask_owner(window, reason)
    except Exception:
        return False
    _Wait(windows, later, lambda result: done(result is not None and result == VERIFIED))
    return True
