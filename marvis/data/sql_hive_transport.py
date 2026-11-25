"""Direct, verified HTTPS transport for the optional Hive Thrift driver."""

import base64
from contextlib import contextmanager
from io import BytesIO
import ssl

import httpx


class HiveTransportError(ValueError):
    def __init__(self):
        super().__init__("hive_transport_failed")


class HiveHTTPTransport:
    """Thrift transport interface, without ambient proxies or redirects.

    RPC buffers are bounded separately from the SQL stream's decoded batches.
    Cancellation is checked by the same thread that owns the Thrift session;
    a blocked socket has its own finite timeout.
    """

    MAX_REQUEST_BYTES = 8 * 1024**2
    MAX_RESPONSE_BYTES = 64 * 1024**2

    def __init__(self, spec, cancelled):
        context = ssl.create_default_context(cafile=spec.tls_ca_file)
        context.check_hostname = True
        context.verify_mode = ssl.CERT_REQUIRED
        token = base64.b64encode((spec.user + ":" + spec.password).encode()).decode("ascii")
        self._client = httpx.Client(
            verify=context, trust_env=False, follow_redirects=False, timeout=30.0,
            headers={"Authorization": "Basic " + token, "Content-Type": "application/x-thrift",
                     "Accept-Encoding": "identity"},
        )
        self._url = spec.https_url
        self._cancelled = cancelled
        self._request = BytesIO()
        self._response = BytesIO()
        self._opened = False
        self._cleanup = False

    @contextmanager
    def cleanup_rpc(self):
        """Permit bounded CancelOperation/CloseSession on the owning thread."""
        previous = self._cleanup
        self._cleanup = True
        try:
            yield
        finally:
            self._cleanup = previous

    def _cancel_requested(self):
        return self._cancelled.is_set() and not self._cleanup

    def isOpen(self):
        return self._opened

    def open(self):
        self._opened = True

    def close(self):
        self._opened = False
        self._request.close()
        self._response.close()
        self._client.close()

    def write(self, data):
        if self._request.tell() + len(data) > self.MAX_REQUEST_BYTES:
            raise HiveTransportError()
        self._request.write(data)

    def read(self, size):
        return self._response.read(size)

    def readAll(self, size):
        data = self.read(size)
        if len(data) != size:
            raise HiveTransportError()
        return data

    def flush(self):
        payload = self._request.getvalue()
        self._request = BytesIO()
        self._response = BytesIO()
        try:
            if not self._opened or self._cancel_requested():
                raise HiveTransportError()
            with self._client.stream("POST", self._url, content=payload) as response:
                if response.status_code != 200 or response.headers.get("content-encoding", "identity") != "identity":
                    raise HiveTransportError()
                for chunk in response.iter_bytes(chunk_size=65536):
                    if self._cancel_requested() or self._response.tell() + len(chunk) > self.MAX_RESPONSE_BYTES:
                        raise HiveTransportError()
                    self._response.write(chunk)
            self._response.seek(0)
        except Exception:
            self._response = BytesIO()
            raise HiveTransportError() from None
