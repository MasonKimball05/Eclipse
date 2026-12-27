# A VPN's server, standing in for a real one: an https proxy on this Mac that wants a password, with a certificate from
# a made-up authority only the test trusts.

import base64
import shutil
import socket
import ssl
import subprocess
import threading

import pytest


def certificate(folder):
    """(a context that trusts the made-up authority, the server's certificate and key) for 127.0.0.1 and vpn.test."""
    openssl = shutil.which("openssl")
    if openssl is None:
        pytest.skip("needs openssl, for the stand-in's certificate")
    run = lambda *args: subprocess.run([openssl, *args], cwd=folder, check=True, capture_output=True)  # noqa: E731
    key = ("-newkey", "rsa:2048", "-nodes")
    (folder / "ca.cnf").write_text("[req]\ndistinguished_name=d\nx509_extensions=e\nprompt=no\n[d]\nCN=Stand-in\n"
                                   "[e]\nbasicConstraints=critical,CA:TRUE\nkeyUsage=critical,keyCertSign\n"
                                   "subjectKeyIdentifier=hash\n")
    (folder / "site.cnf").write_text("subjectAltName=IP:127.0.0.1,DNS:vpn.test\nauthorityKeyIdentifier=keyid\n")
    run("req", "-x509", *key, "-keyout", "ca.key", "-out", "ca.pem", "-days", "2", "-config", "ca.cnf")
    run("req", *key, "-keyout", "site.key", "-out", "site.csr", "-subj", "/CN=vpn.test", "-config", "ca.cnf")
    run("x509", "-req", "-in", "site.csr", "-CA", "ca.pem", "-CAkey", "ca.key", "-CAcreateserial", "-days", "2",
        "-extfile", "site.cnf", "-out", "site.pem")
    return folder / "ca.pem", folder / "site.pem", folder / "site.key"


def head(sock):
    data = b""
    while b"\r\n\r\n" not in data and (more := sock.recv(65536)):
        data += more
    return data


class StandIn:
    """`seen`: each request's first line. Every site it's asked for is really `site` (host, port)."""

    def __init__(self, cert, key, site, password="me:open sesame"):
        self.seen, self.site, self.refused = [], site, 0
        self.want = "Basic " + base64.b64encode(password.encode()).decode()
        self.context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        self.context.load_cert_chain(cert, key)
        self.sock = socket.create_server(("127.0.0.1", 0))
        self.port = self.sock.getsockname()[1]
        self.open = []
        threading.Thread(target=self._serve, daemon=True).start()

    def close(self):
        try:
            self.sock.shutdown(socket.SHUT_RDWR)  # (on Linux, closing alone leaves accept() waiting for one more)
        except OSError:
            pass  # (a Mac's: it was only listening)
        self.sock.close()
        for sock in self.open:
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass

    def _serve(self):
        while True:
            try:
                raw, _ = self.sock.accept()
            except OSError:
                return
            threading.Thread(target=self._one, args=(raw,), daemon=True).start()

    def _one(self, raw):
        try:
            with self.context.wrap_socket(raw, server_side=True) as near:
                self.open.append(near)
                data = head(near)
                if not data:
                    return
                line = data.split(b"\r\n")[0].decode()
                if f"proxy-authorization: {self.want}".lower().encode() not in data.lower():
                    self.refused += 1
                    near.sendall(b'HTTP/1.1 407 Who?\r\nProxy-Authenticate: Basic realm="vpn"\r\nContent-Length: 0\r\n'
                                 b"Connection: close\r\n\r\n")
                    return
                self.seen.append(line)
                with socket.create_connection(self.site) as far:
                    if line.startswith("CONNECT"):
                        near.sendall(b"HTTP/1.1 200 OK\r\n\r\n")
                    else:
                        method, target, _ = line.split(" ")
                        far.sendall(data.replace(target.encode(), b"/" + target.split("/", 3)[3].encode(), 1))
                    back = threading.Thread(target=self._pump, args=(far, near), daemon=True)
                    back.start()
                    self._pump(near, far)
                    back.join(10)
        except OSError:
            pass

    @staticmethod
    def _pump(source, to):
        try:
            while data := source.recv(262144):
                to.sendall(data)
            to.shutdown(socket.SHUT_WR) if not isinstance(to, ssl.SSLSocket) else to.unwrap()
        except (OSError, ValueError):
            pass
