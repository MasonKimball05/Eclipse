# A photo of a printed page, as words to quote, and of a book's barcode, as its ISBN. Read by the Mac itself
# (native/Sources/PagePhoto.swift): the photo's never sent anywhere, nor kept. Only on a Mac, with the native pages built.

import ctypes
import json
import os
import re
import sys

from .errand import Refused

KINDS = "Photos (*.jpg *.jpeg *.png *.heic *.heif *.tif *.tiff *.webp)"


def _reader():
    from . import native
    lib = native.library() if sys.platform == "darwin" else None
    return getattr(lib, "eclipse_native_read_photo", None) if lib is not None else None


def available() -> bool:
    return _reader() is not None


def read(path) -> dict:
    """{"lines", "codes"} (on a thread: it takes a second or two)"""
    reader = _reader()
    if reader is None:
        raise Refused("Photos can't be read on this computer")
    reader.argtypes, reader.restype = [ctypes.c_char_p], ctypes.c_void_p
    pointer = reader(os.fsencode(path))
    if not pointer:
        raise Refused("That photo couldn't be opened")
    try:
        return json.loads(ctypes.string_at(pointer).decode())
    finally:
        free = ctypes.CDLL(None).free
        free.argtypes = [ctypes.c_void_p]
        free(pointer)


def words(lines) -> str:
    """The lines as they'd be typed: one after another, and a word that was split at a line's end whole again. With a book open flat,
    the left page is before the right."""
    left = [line for line in lines if line[1] + line[3] <= 0.52]
    right = [line for line in lines if line[1] >= 0.48]
    if len(left) >= 5 and len(right) >= 5 and len(lines) - len(left) - len(right) <= len(lines) * 0.1:
        lines = [*left, *(line for line in lines if line not in left)]
    out = ""
    for line in lines:
        said = " ".join(line[0].split())
        if re.search(r"[^\W\d_][-‐­]$", out) and re.match(r"[^\W\d_]", said) and said[0].islower():
            out = out[:-1] + said
        else:
            out += (" " if out and said else "") + said
    return out


def choose(window, title) -> str:
    from PyQt6.QtWidgets import QFileDialog
    return QFileDialog.getOpenFileName(window, title, "", KINDS)[0]
