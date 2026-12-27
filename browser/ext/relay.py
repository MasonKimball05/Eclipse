# The relay a VPN extension's traffic goes through (vpn.py starts it, for a protected launch).
#
# Qt can't be told to use a VPN's proxy for one extension, nor to ask that extension for its password, and Chromium
# notices a changed proxy one page late. So for as long as Eclipse is protected, everything it loads goes to this one
# small proxy on this Mac, whose address never changes, and the relay decides where each connection goes next:
#
#   WAIT      nobody has connected yet (Eclipse just opened): connections are held a while, then refused
#   UPSTREAM  through the VPN's server, but for the addresses the extension left out
#   DIRECT    straight there (the VPN was turned off)
#
# Anything that goes wrong is a refusal, never a way around the VPN. It runs on a thread of its own, on asyncio, and
# only knows about connections: no Qt here.

import asyncio
import base64
import hmac
import ipaddress
import logging
import re
import ssl
import threading
import time
from dataclasses import dataclass, field
from urllib.parse import urlsplit

log = logging.getLogger(__name__)

WAIT, UPSTREAM, DIRECT = "wait", "upstream", "direct"
HELD_AT_MOST = 24        # connections waiting for the VPN (Chromium opens only so many to one proxy: some are kept free)
HOLD_S = 25              # how long one waits
CONNECT_S = 20
ANSWER_S = 300            # how long a page may take to start answering (as Chrome waits)
ASK_S = 15               # how long the extension has to give its password
SULK_S = 3               # after it's refused, how long before it's asked again
CHUNK = 256 * 1024
HEAD = 128 * 1024
BODY_KEPT = 1024 * 1024  # a request's body kept to send again, once the password's known
LINGER_S = 10
HOP = {"proxy-connection", "proxy-authorization", "connection", "keep-alive", "expect"}


class Refused(Exception):
    """This connection goes nowhere: what to say about it."""


class Bypass:
    """The addresses an extension leaves out of its VPN, as Chrome reads them. Only the plain kinds: one that can't be
    read is an error (ValueError), as guessing could send a site around the VPN."""

    NAME = re.compile(r"(\*?\.)?[a-z0-9_-]+(\.[a-z0-9_-]+)*\Z")

    def __init__(self, patterns=()):
        self.patterns = [str(p).strip() for p in patterns]
        self.local, self.networks, self.names = False, [], []
        for pattern in self.patterns:
            self._add(pattern.lower())

    def __eq__(self, other):
        return isinstance(other, Bypass) and self.patterns == other.patterns

    def _add(self, pattern):
        if pattern == "<local>":
            self.local = True
            return
        port = None
        if found := re.match(r"(\[[^\]]*\]|[^:]*):(\d+)\Z", pattern):
            pattern, port = found[1], int(found[2])
        try:
            self.networks.append((ipaddress.ip_network(pattern.strip("[]"), strict=False), port))
            return
        except ValueError:
            pass
        if re.fullmatch(r"[\d./]+", pattern) or not self.NAME.match(pattern):
            raise ValueError(f"can't read the address {pattern!r}")
        self.names.append((pattern.removeprefix("*"), port))

    def matches(self, host: str, port: int) -> bool:
        host = host.lower()
        address = _address(host)
        if address is not None:
            return any(address.version == net.version and address in net and p in (None, port) for net, p in self.networks)
        if self.local and "." not in host:
            return True
        return any(p in (None, port) and (host.endswith(name) if name.startswith(".") else host == name)
                   for name, p in self.names)


def _address(host):
    try:
        return ipaddress.ip_address(host.strip("[]"))
    except ValueError:
        return None


def own_machine(host: str) -> bool:
    """This Mac itself, and what's plugged straight into it: never sent to a proxy (Chrome's own rule)."""
    address = _address(host)
    if address is not None:
        return address.is_loopback or address.is_link_local
    return host.lower() == "localhost" or host.lower().endswith(".localhost")


@dataclass(frozen=True)
class Server:
    scheme: str  # "https" or "http": how the proxy itself is spoken to
    host: str
    port: int


@dataclass(frozen=True)
class Way:
    """Where the relay sends things. Replaced whole, never changed, so any thread reads one that makes sense."""
    state: str
    server: Server | None = None
    bypass: Bypass = field(default_factory=Bypass)

    def route(self, host, port):
        """DIRECT, WAIT, or the Server to go through."""
        if self.state == DIRECT or own_machine(host) or self.bypass.matches(host, port):
            return DIRECT
        return self.server if self.state == UPSTREAM else WAIT


class Relay:
    def __init__(self, secret="", ask=None, trouble=None, context=None):
        """ask(number, server, realm): get the VPN's password (then call answer(number, …), from any thread).
        trouble(what): "gave up" waiting, or the VPN's server couldn't be reached ("proxy") or refused ("tunnel").
        context(): what checks the server's certificate."""
        self.secret, self.ask, self.trouble = secret, ask, trouble
        self._make_context, self._context = context or ssl.create_default_context, None
        self.port = None
        self.way = Way(WAIT)
        self.gave_up = False
        self._held = 0
        self._open = {}      # each connection's task → (host, port, the route it took)
        self._answers = {}   # number → the future waiting for a password
        self._numbers = 0
        self._password = {}  # Server → its Proxy-Authorization
        self._refused = {}   # Server → when its password was last refused, or never came
        self._loop = self._server = None

    # --- From the app (any thread) ------------------------------------------------------------------------

    def start(self) -> int:
        ready = threading.Event()
        threading.Thread(target=self._run, args=(ready,), name="vpn-relay", daemon=True).start()
        ready.wait(10)
        if self.port is None:
            raise OSError("the relay couldn't start")
        return self.port

    def stop(self):
        if self._loop is not None and self._loop.is_running():
            self._loop.call_soon_threadsafe(self._loop.stop)

    def upstream(self, server: Server, bypass: Bypass):
        self._go(Way(UPSTREAM, server, bypass))

    def wait(self, bypass: Bypass | None = None):
        self._go(Way(WAIT, None, self.way.bypass if bypass is None else bypass))

    def direct(self):
        self._go(Way(DIRECT))

    def answer(self, number: int, username=None, password=None):
        self._loop.call_soon_threadsafe(self._answered, number, username, password)

    def _go(self, way: Way):
        """Takes hold at once for new connections; those already open the wrong way are cut off before this returns."""
        self.way = way
        self.gave_up = False
        if self._loop is None:
            return
        done = threading.Event()
        self._loop.call_soon_threadsafe(self._changed, done)
        done.wait(2)

    # --- On the relay's thread ----------------------------------------------------------------------------

    def _run(self, ready):
        self._loop = loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        self._moved = asyncio.Event()
        self._asking = asyncio.Lock()
        try:
            self._server = loop.run_until_complete(asyncio.start_server(self._client, "127.0.0.1", 0, limit=CHUNK))
            self.port = self._server.sockets[0].getsockname()[1]
        except OSError:
            log.exception("The VPN relay couldn't start")
            return
        finally:
            ready.set()
        try:
            loop.run_forever()
        finally:
            self._server.close()
            for task in asyncio.all_tasks(loop):
                task.cancel()
            loop.run_until_complete(asyncio.sleep(0))
            loop.close()

    def _changed(self, done):
        moved, self._moved = self._moved, asyncio.Event()
        moved.set()
        for task, (host, port, route) in list(self._open.items()):
            if self.way.route(host, port) != route:
                task.cancel()
        done.set()

    async def _client(self, reader, writer):
        try:
            await self._serve(reader, writer)
        except Refused as why:
            await self._say(writer, 502, str(why))
        except (OSError, asyncio.IncompleteReadError, asyncio.LimitOverrunError, asyncio.TimeoutError, ValueError):
            pass
        except asyncio.CancelledError:  # (cut off: the VPN changed)
            writer.transport.abort()
        except Exception:
            log.exception("The VPN relay lost a connection")
        finally:
            self._open.pop(asyncio.current_task(), None)
            writer.close()

    async def _serve(self, reader, writer):
        async with asyncio.timeout(60):
            line, headers = _head(await reader.readuntil(b"\r\n\r\n"))
        if self.secret and not hmac.compare_digest(_get(headers, "proxy-authorization").encode(), self._own.encode()):
            await self._say(writer, 407, "This is Eclipse's own.", 'Proxy-Authenticate: Basic realm="Eclipse"\r\n')
            return
        method, target, *_ = line.split(" ")
        if method == "CONNECT":
            host, port = _host_port(target, 443)
        elif target.lower().startswith("http://"):
            host, port = _host_port(urlsplit(target).netloc.rpartition("@")[2], 80)
        else:  # (a web page poking at this port, say)
            await self._say(writer, 400, "Nothing here.")
            return
        if own_machine(host) and port == self.port:
            raise Refused("That's the relay itself.")
        route = await self._route(host, port)
        self._open[asyncio.current_task()] = (host, port, route)
        if method == "CONNECT":
            await self._tunnel(reader, writer, host, port, route)
        else:
            await self._plain(reader, writer, method, target, headers, host, port, route)

    @property
    def _own(self):
        return _basic("eclipse", self.secret)

    async def _route(self, host, port):
        route = self.way.route(host, port)
        if route != WAIT:
            return route
        if self.gave_up or self._held >= HELD_AT_MOST:
            raise Refused("The VPN isn't connected.")
        self._held += 1
        try:
            async with asyncio.timeout(HOLD_S):
                while (route := self.way.route(host, port)) == WAIT:
                    await self._moved.wait()
            return route
        except TimeoutError:
            if self.way.state == WAIT and not self.gave_up:
                self.gave_up = True
                self._tell("gave up")
            raise Refused("The VPN didn't connect.") from None
        finally:
            self._held -= 1

    async def _dial(self, host, port, route):
        """A connection to the site itself, or to the VPN's server."""
        way = (host.strip("[]"), port, None) if route == DIRECT else (route.host, route.port, route.scheme)
        context = None
        if way[2] == "https":
            if self._context is None:
                self._context = await self._loop.run_in_executor(None, self._make_context)
            context = self._context
        try:
            async with asyncio.timeout(CONNECT_S):
                return await asyncio.open_connection(way[0], way[1], ssl=context, limit=CHUNK)
        except (OSError, TimeoutError) as why:
            if route != DIRECT:
                self._tell("proxy")
                raise Refused("The VPN's server can't be reached.") from why
            raise Refused("The site can't be reached.") from why

    async def _tunnel(self, reader, writer, host, port, route):
        if route == DIRECT:
            far = await self._dial(host, port, route)
        else:
            where = target = f"{host}:{port}"
            far, (line, _), _ = await self._through(
                route, lambda password: f"CONNECT {target} HTTP/1.1\r\nHost: {where}\r\n{password}\r\n".encode())
            if line.split(" ")[1] != "200":
                far[1].close()
                raise Refused("The VPN's server turned it down.")
        try:
            writer.write(b"HTTP/1.1 200 Connection established\r\n\r\n")
            await _both(reader, writer, *far)
        finally:
            _shut(far[1])

    async def _plain(self, reader, writer, method, target, headers, host, port, route):
        """An http:// request: one for each connection (the answer says it's closing)."""
        length = int(_get(headers, "content-length") or 0)
        if length < 0 or "chunked" in _get(headers, "transfer-encoding").lower():
            raise ValueError("a body with no length")
        body = await reader.readexactly(length) if length <= BODY_KEPT else None
        parts = urlsplit(target)
        asked = target if route != DIRECT else (parts.path or "/") + (f"?{parts.query}" if parts.query else "")
        kept = "".join(f"{k}: {v}\r\n" for k, v in headers if k.lower() not in HOP)

        def request(password=""):
            return f"{method} {asked} HTTP/1.1\r\n{kept}{password}Connection: close\r\n\r\n".encode("latin-1") + (body or b"")
        sending = None

        def rest(far):  # (as soon as it's been asked: a site answers once it has it all, and each waited for the other)
            nonlocal sending
            sending = asyncio.ensure_future(_some(reader, far[1], length))
            return sending
        if route == DIRECT:
            far = await self._dial(host, port, route)
            far[1].write(request())
            answer = None
        elif body is not None:
            far, answer, _ = await self._through(route, request, wait=ANSWER_S)
        else:
            if not self._password.get(route):  # (too big to send twice: whether there's a password is found out first)
                where = f"[{host.strip('[]')}]:{port}" if ":" in host else f"{host}:{port}"
                probe, _, _ = await self._through(
                    route, lambda password: f"CONNECT {where} HTTP/1.1\r\nHost: {where}\r\n{password}\r\n".encode())
                _shut(probe[1])
            try:
                far, answer, _ = await self._through(route, request, again=False, rest=rest, wait=ANSWER_S)
            except BaseException:
                if sending is not None:
                    sending.cancel()
                raise
        try:
            if body is None and route == DIRECT:
                sending = asyncio.ensure_future(_some(reader, far[1], length))
            while True:
                line, said = answer or _head(await far[0].readuntil(b"\r\n\r\n"))
                answer = None
                more = line.split(" ")[1].startswith("1")  # ("100 Continue": the real one follows)
                writer.write((f"{line}\r\n" + "".join(f"{k}: {v}\r\n" for k, v in said if k.lower() not in HOP)
                              + ("" if more else "Connection: close\r\n") + "\r\n").encode("latin-1"))
                if not more:
                    break
            await _copy(far[0], writer)
        finally:
            if sending is not None:
                sending.cancel()
            _shut(far[1])

    async def _through(self, server, request, again=True, rest=None, wait=None):
        """`request(password header)` sent to the VPN's server: (the connection, its answer's head, the password it
        took). Asked for a password, the extension gives one, and it's sent again. `rest(connection)` starts sending
        what follows it; `wait`: how long the answer may take, once all of it's been sent."""
        password = self._password.get(server, "")
        for attempt in range(3):
            far = await self._dial(None, None, server)
            try:
                far[1].write(request(f"Proxy-Authorization: {password}\r\n" if password else ""))
                if rest is not None:
                    head = await self._answer_while(far, rest(far), wait or CONNECT_S * 3)
                else:
                    async with asyncio.timeout(wait or CONNECT_S * 3):
                        head = _head(await far[0].readuntil(b"\r\n\r\n"))
            except (OSError, TimeoutError, asyncio.IncompleteReadError) as why:
                _shut(far[1])
                self._tell("tunnel")
                raise Refused("The VPN's server didn't answer.") from why
            except BaseException:
                _shut(far[1])
                raise
            if head[0].split(" ")[1] != "407":
                return far, head, password
            _shut(far[1])
            if not again:  # (its password's out of date: asked for the next time, not refused for a while)
                self._password.pop(server, None)
                raise Refused("The VPN needs its password again. Try once more.")
            if attempt == 2:
                break
            password = await self._get_password(server, password, _get(head[1], "proxy-authenticate"))
        self._refused[server] = time.monotonic()
        self._tell("tunnel")
        raise Refused("The VPN's server didn't take the extension's password.")

    @staticmethod
    async def _answer_while(far, sending, wait):
        """The answer's head: it can come before all of the body's been sent (a site turning it down), and the wait for
        it begins once it has."""
        answer = asyncio.ensure_future(far[0].readuntil(b"\r\n\r\n"))
        try:
            await asyncio.wait((answer, sending), return_when=asyncio.FIRST_COMPLETED)
            async with asyncio.timeout(wait):
                return _head(await answer)
        finally:
            answer.cancel()

    async def _get_password(self, server, refused, challenge):
        async with self._asking:  # (many connections at once: asked for it once)
            known = self._password.get(server, "")
            if known and known != refused:
                return known
            self._password.pop(server, None)
            if self.ask is None or time.monotonic() - self._refused.get(server, -SULK_S) < SULK_S:
                raise Refused("The VPN needs a password.")
            self._numbers += 1
            number, answer = self._numbers, self._loop.create_future()
            self._answers[number] = answer
            realm = re.search(r'realm="([^"]*)"', challenge)
            self.ask(number, server, realm[1] if realm else "")
            try:
                async with asyncio.timeout(ASK_S):
                    given = await answer
            except TimeoutError:
                given = None
            finally:
                self._answers.pop(number, None)
            if not given:
                self._refused[server] = time.monotonic()
                raise Refused("The VPN's extension didn't give its password.")
            self._password[server] = given
            return given

    def _answered(self, number, username, password):
        answer = self._answers.get(number)
        if answer is not None and not answer.done():
            answer.set_result(_basic(username, password) if username is not None else None)

    def _tell(self, what):
        if self.trouble is not None:
            self.trouble(what)

    async def _say(self, writer, status, text, extra=""):
        words = {400: "Bad Request", 407: "Proxy Authentication Required", 502: "Bad Gateway"}[status]
        body = text.encode()
        try:
            writer.write(f"HTTP/1.1 {status} {words}\r\nContent-Type: text/plain; charset=utf-8\r\nCache-Control: no-store\r\n"
                         f"{extra}Content-Length: {len(body)}\r\nConnection: close\r\n\r\n".encode() + body)
            await writer.drain()
        except OSError:
            pass


# --- Small things ---------------------------------------------------------------------------------------

def _basic(username, password) -> str:
    return "Basic " + base64.b64encode(f"{username}:{password}".encode()).decode()


def _head(data: bytes):
    line, *rest = data.decode("latin-1").removesuffix("\r\n\r\n").split("\r\n")
    if line.count(" ") < 1:
        raise ValueError("not HTTP")
    headers = []
    for row in rest:
        name, colon, value = row.partition(":")
        if not colon or not name or name != name.strip():
            raise ValueError("not a header")
        headers.append((name, value.strip()))
    return line, headers


def _get(headers, name) -> str:
    return next((v for k, v in headers if k.lower() == name), "")


def _host_port(text, port):
    if found := re.fullmatch(r"(\[[0-9a-fA-F:.]+\]|[^:\[\]/@\s]+)(?::(\d{1,5}))?", text):
        return found[1], int(found[2] or port)
    raise ValueError("not an address")


async def _copy(reader, writer):
    while data := await reader.read(CHUNK):
        writer.write(data)
        await writer.drain()


async def _some(reader, writer, length):
    while length and (data := await reader.read(min(CHUNK, length))):
        length -= len(data)
        writer.write(data)
        await writer.drain()


async def _both(near_in, near_out, far_in, far_out):
    """Each side's bytes to the other. Once one has finished, the other has a moment to."""
    async def one(reader, writer):
        try:
            await _copy(reader, writer)
            if writer.can_write_eof():
                writer.write_eof()
        except OSError:
            pass
    ways = [asyncio.ensure_future(one(near_in, far_out)), asyncio.ensure_future(one(far_in, near_out))]
    try:
        await asyncio.wait(ways, return_when=asyncio.FIRST_COMPLETED)
        await asyncio.wait(ways, timeout=0.2 if ways[0].done() and not far_out.can_write_eof() else LINGER_S)
    finally:
        for way in ways:
            way.cancel()


def _shut(writer):
    """Closed now: what it hasn't sent is wanted by nobody (and TLS's goodbye is never waited for)."""
    writer.transport.abort() if writer.is_closing() else writer.close()
