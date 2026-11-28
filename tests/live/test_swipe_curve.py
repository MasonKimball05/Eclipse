# Where the Spaces are, frame by frame, through a swipe (gentle and hard), as the window's told ("scrolled"): how fast
# they go under the fingers, and as they glide on after. Only run when asked:
#   ECLIPSE_SWIPE_CURVE=curve.json pytest tests/live/test_swipe_curve.py --live

import ctypes
import json
import os
import time

import pytest

from tests.live.test_native_swipe import _scroll_view, _swipe
from tests.live.test_spaces_benchmark import _no_app_nap, _spaces, wait_until


@pytest.mark.skipif(not os.environ.get("ECLIPSE_SWIPE_CURVE"), reason="a measurement: ECLIPSE_SWIPE_CURVE=curve.json")
def test_how_the_spaces_move_through_a_swipe(window, monkeypatch):
    from browser import sidebar_native
    monkeypatch.setenv("ECLIPSE_NATIVE", "1")
    if not sidebar_native.available():
        pytest.skip("the native sidebar needs macOS 14 and the native pages built")
    _no_app_nap()
    spaces = _spaces(window)
    window.resize(1100, 760)
    window.show()
    window.sidebar.use_native(True)
    body = window.sidebar.native
    curves = {}
    for name, dx in (("gentle", -12), ("medium", -30), ("hard", -60)):
        window.switch_space(spaces[0])
        wait_until(lambda: False, 1.0)
        target = _scroll_view(ctypes.c_void_p(body.page.view()))
        middle = body.container.mapToGlobal(body.container.rect().center())
        points = []
        started = time.perf_counter()
        real = body._scrolled

        def scrolled(at, real=real):
            points.append((round((time.perf_counter() - started) * 1000, 1), round(at, 4)))
            real(at)
        monkeypatch.setattr(body, "_scrolled", scrolled)
        _swipe(target, (middle.x(), middle.y()), dx, [], then=600)
        curves[name] = {"dx": dx, "points": points, "width": body.container.width()}
        monkeypatch.undo()
        monkeypatch.setenv("ECLIPSE_NATIVE", "1")
    with open(os.environ["ECLIPSE_SWIPE_CURVE"], "w") as f:
        json.dump(curves, f)
