"""Hop's side of it, from outside: another program asks a real Eclipse, on a bus of the test's own (never yours)."""

import json
import shutil
import subprocess
import sys

import pytest

from browser import linux_bus
from browser.models import TODAY, Tab
from live_helpers import wait_until

pytestmark = pytest.mark.skipif(sys.platform != "linux" or not (shutil.which("dbus-daemon") and shutil.which("gdbus")),
                                reason="D-Bus is Linux's")


@pytest.fixture
def ask(window):
    from PyQt6.QtDBus import QDBusConnection
    daemon = subprocess.Popen(["dbus-daemon", "--session", "--nofork", "--print-address"], stdout=subprocess.PIPE, text=True)
    address = daemon.stdout.readline().strip()
    feature = window.feature("linux_bus")
    assert feature.bus is None  # (a throwaway profile isn't on yours)
    feature.start(QDBusConnection.connectToBus(address, "eclipse-test"))
    assert feature.bus is not None

    def ask(method, *args, how="call"):
        words = ["gdbus", how, "--address", address, "--dest", linux_bus.NAME, "--object-path", linux_bus.PATH]
        if how == "call":
            words += ["--method", f"{linux_bus.NAME}1.{method}", *args]
        asked = subprocess.Popen(words, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        assert wait_until(lambda: asked.poll() is not None, 10)
        return asked.stdout.read().strip()
    yield ask
    feature.shutdown()
    QDBusConnection.disconnectFromBus("eclipse-test")
    daemon.terminate()
    daemon.wait(5)


def said(answer):
    assert answer.startswith("(") and answer.endswith(",)"), answer
    return json.loads(eval(answer)[0])  # (gdbus prints what it got as Python would)


def test_what_it_answers_is_what_hop_was_told(ask):
    told = " ".join(ask("", how="introspect").split())
    assert f"interface {linux_bus.NAME}1 {{" in told
    for method in ("ListTabs(out s", "ListSpaces(out s", "ActivateTab(in s", "OpenURL(in s", "CloseTab(in s", "SwitchSpace(in s"):
        assert method in told, told


def test_it_lists_brings_up_and_closes(ask, window):
    store = window.store
    tab = Tab("about:blank#wanted", "Wanted \u2019 it\u2019s \u00e9")
    store.add_tab(tab, TODAY, store.active_space, 0)
    window.private.new_window("about:blank#secret")
    listed = said(ask("ListTabs"))
    assert {"id": tab.id, "title": tab.label, "url": tab.url, "space": store.active_space.name} in listed
    assert not any("secret" in t["url"] for t in listed)
    assert ask("ActivateTab", tab.id, "") == "(true,)" and window.current_tab is tab
    assert ask("CloseTab", tab.id) == "(true,)" and store.find_tab(tab.id) is None
    assert ask("ActivateTab", tab.id, "") == "(false,)"
    assert ask("OpenURL", "file:///etc/hostname", "") == "(false,)"
    spaces = said(ask("ListSpaces"))
    assert [s["name"] for s in spaces if s["active"]] == [store.active_space.name]


def test_turned_off_theres_nothing_to_ask(ask, window):
    window.feature("linux_bus").shutdown()
    assert "Error" in ask("ListTabs")
