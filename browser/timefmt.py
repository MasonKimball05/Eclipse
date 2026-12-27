# Date formats that work everywhere. "%-d" (the day without a leading zero: "Oct 7", not "Oct 07") is what
# macOS and Linux understand; Windows's C library rejects it and wants "%#d". portable() writes the format
# for the system it's running on, so each format can stay written the readable way.

import sys
from datetime import datetime


def portable(fmt: str) -> str:
    return fmt.replace("%-", "%#") if sys.platform == "win32" else fmt


def exactly(ts: float) -> str:
    """"Friday, December 26, 2026 at 3:14 PM": a tooltip's, where the row has only "Dec 26"."""
    return datetime.fromtimestamp(ts).strftime(portable("%A, %B %-d, %Y at %-I:%M %p")) if ts else ""
