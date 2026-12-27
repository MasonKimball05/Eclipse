# The relay a VPN extension's traffic goes through (browser/ext/relay.py): where each connection goes, and that nothing
# that goes wrong ever goes straight out.

import http.server
import socket
import ssl
import threading
import time

import pytest

from browser.ext import relay as r
from vpn_stand_in import StandIn, certificate, head

BIG = 60 * 1024 * 1024


class _Site(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    hits = []

    def do_GET(self):
        self.hits.append(f"{self.command} {self.path}")
        body = self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"the site"
        if self.path == "/headers":
            body = str(self.headers).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(BIG if self.path == "/big" else len(body)))
        self.end_headers()
        if self.path == "/big":
            for _ in range(60):
                self.wfile.write(bytes(1024 * 1024))
        else:
            self.wfile.write(body)

    do_POST = do_GET

    def log_message(self, *args):
        pass


class _Server(http.server.ThreadingHTTPServer):
    request_queue_size = 64  # (5 as it comes: twenty at once were turned away by this, not by the relay)


@pytest.fixture(scope="module")
def papers(tmp_path_factory):
    return certificate(tmp_path_factory.mktemp("papers"))


@pytest.fixture
def world(papers):
    """A site, a VPN's server and the relay, not connected yet."""
    ca, cert, key = papers
    _Site.hits = []
    site = _Server(("127.0.0.1", 0), _Site)
    threading.Thread(target=site.serve_forever, daemon=True).start()
    vpn = StandIn(cert, key, site.server_address)
    class World:
        asked, troubles, says = [], [], ("me", "open sesame")
        def ask(self, number, server, realm):
            self.asked.append((server, realm))
            relay.answer(number, *(self.says or ()))
        def get(self, url="http://site.test/", method="GET", body=b"", extra=""):
            """The relay's answer: (status, body)."""
            with socket.create_connection(("127.0.0.1", relay.port), 10) as sock:
                host = url.split("/")[2]
                sock.sendall(f"{method} {url} HTTP/1.1\r\nHost: {host}\r\nContent-Length: {len(body)}\r\n{extra}\r\n".encode() + body)
                data = bytearray()  # (as bytes, all of it was copied again at each read: that was most of the time)
                while more := sock.recv(262144):
                    data += more
            top, _, rest = data.partition(b"\r\n\r\n")
            assert b"connection: close" in top.lower()
            return int(top.split()[1]), bytes(rest)
        def tunnel(self, where="site.test:443"):
            sock = socket.create_connection(("127.0.0.1", relay.port), 10)
            sock.sendall(f"CONNECT {where} HTTP/1.1\r\nHost: {where}\r\n\r\n".encode())
            return sock, int(head(sock).split()[1])
        def connect(self, bypass=()):
            relay.upstream(self.server, r.Bypass(bypass))
    world = World()
    world.asked, world.troubles = [], []
    relay = world.relay = r.Relay(ask=world.ask, trouble=world.troubles.append,
                                  context=lambda: ssl.create_default_context(cafile=str(ca)))
    relay.start()
    world.site, world.vpn, world.server = site, vpn, r.Server("https", "127.0.0.1", vpn.port)
    yield world
    relay.stop()
    vpn.close()
    site.shutdown()
    site.server_close()


def test_everything_goes_through_the_vpn_and_its_password_is_asked_for_once(world):
    world.connect()
    assert world.get("http://site.test/a?b=1") == (200, b"the site")
    assert world.get(method="POST", body=b"x" * 5000)[1] == b"x" * 5000
    sock, status = world.tunnel()
    sock.sendall(b"GET /inside HTTP/1.1\r\nHost: x\r\nConnection: close\r\n\r\n")
    assert status == 200 and b"200 OK" in head(sock)
    assert world.vpn.seen == ["GET http://site.test/a?b=1 HTTP/1.1", "POST http://site.test/ HTTP/1.1",
                              "CONNECT site.test:443 HTTP/1.1"]
    assert _Site.hits == ["GET /a?b=1", "POST /", "GET /inside"]
    assert world.asked == [(world.server, "vpn")]


def test_many_at_once_ask_for_the_password_once(world):
    world.connect()
    done = []
    threads = [threading.Thread(target=lambda: done.append(world.get()[0])) for _ in range(20)]
    [t.start() for t in threads]
    [t.join(15) for t in threads]
    assert done == [200] * 20 and len(world.asked) == 1


@pytest.mark.parametrize("says", [None, ("me", "wrong")])
def test_with_no_password_or_a_wrong_one_nothing_gets_out(world, says):
    world.says = says
    world.connect()
    assert world.get()[0] == 502 and world.tunnel()[1] == 502
    assert _Site.hits == [] and world.vpn.seen == []
    assert len(world.asked) <= 3  # (not asked again and again)


def test_a_vpn_that_drops_or_isnt_who_it_says_gets_nothing_out(world):
    world.connect()
    assert world.get()[0] == 200
    _Site.hits.clear()
    world.vpn.close()
    assert world.get()[0] == 502 and world.tunnel()[1] == 502 and _Site.hits == []
    assert "proxy" in world.troubles


def test_a_certificate_nobody_vouches_for_is_refused(world):
    world.relay._make_context = ssl.create_default_context
    world.connect()
    assert world.get()[0] == 502 and _Site.hits == [] and world.vpn.seen == []


def test_connections_wait_for_the_vpn_then_go_through_it(world):
    got = []
    thread = threading.Thread(target=lambda: got.append(world.get()))
    thread.start()
    time.sleep(0.4)
    assert got == [] and _Site.hits == []
    world.connect()
    thread.join(10)
    assert got == [(200, b"the site")] and len(world.vpn.seen) == 1


def test_waiting_ends_in_a_refusal_never_a_way_around(world, monkeypatch):
    monkeypatch.setattr(r, "HOLD_S", 0.3)
    assert world.get()[0] == 502 and world.troubles == ["gave up"]
    began = time.monotonic()
    assert world.tunnel()[1] == 502 and time.monotonic() - began < 0.2 and _Site.hits == []


def test_whats_left_out_goes_straight_there_even_while_waiting(world):
    port = world.site.server_port
    for go in (lambda: world.relay.wait(r.Bypass(["<local>", "127.0.0.0/8"])), lambda: world.connect(["127.0.0.0/8"])):
        go()
        assert world.get(f"http://127.0.0.1:{port}/")[0] == 200
    assert world.vpn.seen == []


def test_connecting_cuts_what_was_open_the_other_way(world):
    """A page's connection from before the VPN went on using the ordinary way for as long as it stayed open."""
    port = world.site.server_port
    world.relay.direct()
    monkey = socket.getaddrinfo
    try:
        socket.getaddrinfo = lambda host, *a, **k: monkey("127.0.0.1" if host == "site.test" else host, *a, **k)
        sock, status = world.tunnel(f"site.test:{port}")
        assert status == 200 and world.vpn.seen == []
    finally:
        socket.getaddrinfo = monkey
    world.connect()
    sock.settimeout(3)
    try:
        assert sock.recv(10) == b""
    except ConnectionError:
        pass
    through, status = world.tunnel()
    assert status == 200
    world.connect()  # (the same again, as an extension does now and then: nothing's cut)
    through.sendall(b"GET /still HTTP/1.1\r\nHost: x\r\nConnection: close\r\n\r\n")
    assert b"200 OK" in head(through)


def test_only_eclipse_may_use_it(world):
    world.connect()
    world.relay.secret = "hush"
    assert world.get()[0] == 407 and _Site.hits == []
    mine = r._basic("eclipse", "hush")
    assert world.get(extra=f"Proxy-Authorization: {mine}\r\n")[0] == 200


def test_a_web_page_poking_at_its_port_gets_nothing(world):
    world.relay.direct()
    for url in ("/x/", f"http://127.0.0.1:{world.relay.port}/", f"http://localhost:{world.relay.port}/"):
        with socket.create_connection(("127.0.0.1", world.relay.port), 5) as sock:
            sock.sendall(f"GET {url} HTTP/1.1\r\nHost: a\r\n\r\n".encode())
            assert head(sock).split()[1] in (b"400", b"502")


def test_its_quick_enough(world):
    """60 MB through the VPN: a fast connection's worth, so the relay is never what's slow."""
    world.connect()
    world.get()
    began = time.monotonic()
    status, body = world.get("http://site.test/big")
    took = time.monotonic() - began
    print(f"{BIG / 1e6 / took:.0f} MB/s")
    assert status == 200 and len(body) == BIG and took < 6


def test_addresses_left_out_are_read_as_chrome_does():
    left = r.Bypass(["account.example.com", ".wide.test", "*.star.test", "127.0.0.1:80", "10.0.0.0/8", "[::1]", "<local>"])
    yes = [("account.example.com", 443), ("ACCOUNT.example.com", 443), ("a.wide.test", 1), ("b.a.star.test", 1),
           ("127.0.0.1", 80), ("10.9.8.7", 5), ("[::1]", 443), ("printer", 80)]
    no = [("example.com", 443), ("x.account.example.com", 443), ("account.example.com.evil.test", 443), ("wide.test", 1),
          ("notwide.test", 1), ("127.0.0.1", 81), ("11.0.0.1", 5), ("8.8.8.8", 443), ("[2001:db8::1]", 443)]
    assert all(left.matches(*a) for a in yes) and not any(left.matches(*a) for a in no)
    for odd in ("*", "a*b.com", "https://a.com", "<-loopback>", "", "1.2.3", "10.0.0.0/99", "a b"):
        with pytest.raises(ValueError):
            r.Bypass([odd])


@pytest.mark.parametrize("known", [False, True])
def test_a_big_upload_gets_through(world, monkeypatch, known):
    monkeypatch.setattr(r, "CONNECT_S", 3)
    world.connect()
    if known:
        assert world.get()[0] == 200
    body = b"x" * 5_000_000
    assert world.get(method="POST", body=body) == (200, body)
    assert len(world.asked) == 1 and _Site.hits.count("POST /") == 1
