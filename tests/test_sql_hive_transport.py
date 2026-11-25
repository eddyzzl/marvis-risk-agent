"""Verified local TLS and bounded Thrift transport, never a business server."""

from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import ipaddress
import ssl
import threading

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID
import httpx
import pytest

from marvis.data.sql_hive_transport import HiveHTTPTransport, HiveTransportError
from tests.test_sql_warehouse import hive_spec


@contextmanager
def tls_server(tmp_path):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "localhost")])
    now = datetime.now(timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(now - timedelta(minutes=1))
            .not_valid_after(now + timedelta(hours=1)).add_extension(x509.SubjectAlternativeName([
                x509.DNSName("localhost"), x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]), critical=False)
            .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True).sign(key, hashes.SHA256()))
    ca, pem = tmp_path / "ca.pem", tmp_path / "key.pem"
    ca.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    pem.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                     serialization.NoEncryption()))
    calls = []
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_args):
            pass

        def do_POST(self):
            body = self.rfile.read(int(self.headers["Content-Length"]))
            calls.append((self.headers.get("Authorization"), body))
            response = b"bounded-thrift-response"
            self.send_response(307 if body == b"redirect" else 200)
            self.send_header("Content-Length", str(len(response)))
            self.send_header("Location", "https://should-never-be-contacted.invalid/")
            self.end_headers()
            self.wfile.write(response)
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(ca, pem)
    server.socket = context.wrap_socket(server.socket, server_side=True)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"https://127.0.0.1:{server.server_port}/cliservice/", str(ca), calls
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
        assert not thread.is_alive()


def test_transport_requires_trusted_tls_and_never_follows_redirect_or_proxy(tmp_path, monkeypatch):
    monkeypatch.setenv("HTTPS_PROXY", "http://unavailable-proxy.invalid:1")
    monkeypatch.setenv("NO_PROXY", "")
    with tls_server(tmp_path) as (url, ca, calls):
        untrusted = HiveHTTPTransport(hive_spec(https_url=url), threading.Event())
        try:
            untrusted.open()
            untrusted.write(b"private-request")
            with pytest.raises(HiveTransportError, match="^hive_transport_failed$"):
                untrusted.flush()
            assert not calls
        finally:
            untrusted.close()
        transport = HiveHTTPTransport(hive_spec(https_url=url, tls_ca_file=ca), threading.Event())
        try:
            transport.open()
            transport.write(b"native-request")
            transport.flush()
            assert transport.readAll(len(b"bounded-thrift-response")) == b"bounded-thrift-response"
            assert calls[0][0].startswith("Basic ") and calls[0][1] == b"native-request"
            transport.write(b"redirect")
            with pytest.raises(HiveTransportError):
                transport.flush()
            assert len(calls) == 2
        finally:
            transport.close()


def test_transport_budgets_and_cancel_cleanup(monkeypatch):
    client = httpx.Client
    calls, configs = [], []
    def handler(request):
        calls.append(request.content)
        return httpx.Response(200, content=b"12345")
    def mock_client(**kwargs):
        configs.append(kwargs)
        return client(**kwargs, transport=httpx.MockTransport(handler))
    monkeypatch.setattr("marvis.data.sql_hive_transport.httpx.Client", mock_client)
    cancelled = threading.Event()
    transport = HiveHTTPTransport(hive_spec(), cancelled)
    transport.open()
    try:
        assert configs[0]["verify"].verify_mode == ssl.CERT_REQUIRED
        assert configs[0]["verify"].check_hostname
        assert configs[0]["trust_env"] is False and configs[0]["follow_redirects"] is False
        transport.MAX_REQUEST_BYTES = 4
        with pytest.raises(HiveTransportError):
            transport.write(b"12345")
        assert not calls
        transport.MAX_RESPONSE_BYTES = 4
        transport.write(b"q")
        with pytest.raises(HiveTransportError):
            transport.flush()
        assert transport.read(10) == b""
        transport.MAX_RESPONSE_BYTES = 10
        cancelled.set()
        transport.write(b"q")
        with pytest.raises(HiveTransportError):
            transport.flush()
        assert calls == [b"q"]
        with transport.cleanup_rpc():
            transport.write(b"stop")
            transport.flush()
        assert calls == [b"q", b"stop"]
        assert cancelled.is_set()
    finally:
        transport.close()
