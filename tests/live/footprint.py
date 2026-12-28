# How much memory a program really holds, for the live tests' memory caps.

import ctypes
import re
import subprocess
import sys


def kinds(pid: int) -> dict[str, float]:
    """What a program's memory is, on a Mac: MB by kind, as `footprint` has it (to say what grew, when something did)."""
    found = {}
    try:
        out = subprocess.run(["footprint", "-p", str(pid)], capture_output=True, text=True, timeout=30).stdout
    except (OSError, subprocess.TimeoutExpired):
        return found
    for line in out.splitlines():
        if row := re.match(r"\s*([\d.]+) (B|KB|MB|GB)\s+[\d.]+ \w+\s+[\d.]+ \w+\s+\d+\s+(\S.*)", line):
            size = float(row[1]) * {"B": 2 ** -20, "KB": 2 ** -10, "MB": 1, "GB": 2 ** 10}[row[2]]
            found[row[3].strip()] = found.get(row[3].strip(), 0) + size
    return found


def footprint_gb(pid: int) -> float:
    """As Activity Monitor counts it: with what's compressed or swapped out, and graphics memory (a closed window's
    picture). `ps` leaves all of those out: it said 0.4 GB of a run that held 8."""
    if sys.platform == "darwin":
        try:
            answer = (ctypes.c_uint64 * 64)()  # (rusage_info_v4: a 16-byte UUID, then numbers; the 8th is the footprint)
            if ctypes.CDLL("/usr/lib/libproc.dylib").proc_pid_rusage(pid, 4, ctypes.byref(answer)) == 0:
                return answer[9] / 2 ** 30
        except (OSError, AttributeError):
            pass
    try:
        out = subprocess.run(["ps", "-o", "rss=", "-p", str(pid)], capture_output=True, text=True, timeout=5)
        return int(out.stdout.strip()) / 2 ** 20
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return 0.0
