"""Validate browser request authority before trusting the loopback peer."""

import os
from urllib.parse import urlsplit

from fastapi.responses import JSONResponse


_LOCAL_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})
_SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})


def _authority(value: str) -> tuple[str, int | None] | None:
    # Reject separators/userinfo instead of allowing URL parsing to normalize
    # them into a different host than the proxy or browser used.
    if not value or any(char.isspace() or char in "/\\@?#,%" for char in value):
        return None
    if value.endswith(":"):
        return None
    try:
        parsed = urlsplit("//" + value)
        host, port = parsed.hostname, parsed.port
    except ValueError:
        return None
    if not host or not host.isascii() or (port is not None and port < 1):
        return None
    return host.lower(), port


def _explicitly_allowed(authority: tuple[str, int | None]) -> bool:
    for value in os.environ.get("MARVIS_ALLOWED_HOSTS", "").split(","):
        allowed = _authority(value.strip())
        if allowed and authority[0] == allowed[0] and (allowed[1] is None or authority[1] == allowed[1]):
            return True
    return False


def browser_authority_error(request) -> JSONResponse | None:
    hosts = request.headers.getlist("host")
    host = _authority(hosts[0]) if len(hosts) == 1 else None
    if host is None or not (host[0] in _LOCAL_HOSTS or _explicitly_allowed(host)):
        return JSONResponse(status_code=421, content={"detail": {"code": "host_not_allowed"}})
    origins = request.headers.getlist("origin")
    if request.method.upper() in _SAFE_METHODS or not origins:
        return None
    allowed_origin = False
    if len(origins) == 1 and not any(char.isspace() for char in origins[0]):
        try:
            origin = urlsplit(origins[0])
            origin_host = _authority(origin.netloc)
            if origin.scheme in {"http", "https"} and origin_host and not (origin.path or origin.query or origin.fragment):
                origin_port = origin_host[1] or (443 if origin.scheme == "https" else 80)
                request_port = host[1] or (443 if request.url.scheme == "https" else 80)
                allowed_origin = (
                    (origin_host[0], origin_port) == (host[0], request_port)
                    or _explicitly_allowed((origin_host[0], origin_port))
                )
        except ValueError:
            pass  # Malformed origins are untrusted, including opaque "null".
    if not allowed_origin:
        return JSONResponse(status_code=403, content={"detail": {"code": "origin_not_allowed"}})
    return None
