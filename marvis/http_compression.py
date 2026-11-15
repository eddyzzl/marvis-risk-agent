"""Compress UI assets and ordinary JSON without changing streaming/downloads."""

from starlette.datastructures import Headers, MutableHeaders
from starlette.middleware.gzip import GZipMiddleware
from starlette.types import ASGIApp, Message, Receive, Scope, Send


_STATIC_CONTENT_TYPES = {
    "application/javascript",
    "application/json",
    "application/wasm",
    "application/xml",
    "image/svg+xml",
}


def _accepts_gzip(value: str) -> bool:
    encodings: dict[str, float] = {}
    for entry in value.lower().split(","):
        encoding, *parameters = entry.strip().split(";")
        quality = 1.0
        for parameter in parameters:
            name, separator, raw_value = parameter.strip().partition("=")
            if name == "q" and separator:
                try:
                    quality = float(raw_value)
                except ValueError:
                    quality = 0.0
        encodings[encoding.strip()] = quality
    return 0 < encodings.get("gzip", encodings.get("*", 0.0)) <= 1


class ScopedGZipMiddleware:
    """Route eligible messages through Starlette's public GZipMiddleware.

    Only the response-start event is held while deciding whether the first body
    belongs to an application stream. Body buffering/compression stays entirely
    with Starlette, and each request has its own routing state.
    """

    def __init__(self, app: ASGIApp, minimum_size: int = 500, compresslevel: int = 6) -> None:
        self.app = app
        self.minimum_size = minimum_size
        self.compresslevel = compresslevel

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        path = scope["path"]
        root_path = scope.get("root_path", "")
        if root_path and path.startswith(root_path + "/"):
            path = path[len(root_path):]
        is_static = path.startswith("/static/")
        request_headers = Headers(scope=scope)
        if "range" in request_headers:
            await self.app(scope, receive, send)
            return

        async def send_response(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(raw=message["headers"])
                vary = [part.strip() for part in headers.get("vary", "").split(",") if part.strip()]
                if not any(part.lower() in {"accept-encoding", "*"} for part in vary):
                    vary.append("Accept-Encoding")
                    headers["Vary"] = ", ".join(vary)
                # Compression changes the representation bytes. Retain the source
                # validator as a weak ETag, which StaticFiles can revalidate.
                if headers.get("content-encoding") == "gzip":
                    etag = headers.get("etag")
                    if etag and not etag.startswith("W/"):
                        headers["ETag"] = f"W/{etag}"
            await send(message)

        async def selective_app(_scope: Scope, receive: Receive, compressed_send: Send) -> None:
            initial: Message | None = None
            output: Send | None = None

            async def select_send(message: Message) -> None:
                nonlocal initial, output
                if message["type"] == "http.response.start":
                    initial = message
                    return
                if initial is not None:
                    headers = Headers(raw=initial["headers"])
                    content_type = headers.get("content-type", "").split(";", 1)[0].lower()
                    is_json = content_type == "application/json" or (
                        content_type.startswith("application/") and content_type.endswith("+json")
                    )
                    static_content = is_static and (
                        content_type.startswith("text/")
                        or content_type in _STATIC_CONTENT_TYPES
                        or initial["status"] == 304
                    )
                    eligible = (
                        (static_content or is_json)
                        and content_type != "text/event-stream"
                        and "content-disposition" not in headers
                        and "content-range" not in headers
                        and "content-encoding" not in headers
                        and "no-transform" not in {
                            part.strip().lower() for part in headers.get("cache-control", "").split(",")
                        }
                        and initial["status"] not in {204, 205, 206}
                        and message["type"] == "http.response.body"
                        and (is_static or not message.get("more_body", False))
                    )
                    output = compressed_send if eligible else send
                    await output(initial)
                    initial = None
                await (output or send)(message)

            await self.app(scope, receive, select_send)

        # Normalize quality values and wildcard negotiation for the compressor;
        # endpoint receives the original, unmodified scope/headers.
        accepts_gzip = scope["method"] != "HEAD" and _accepts_gzip(request_headers.get("accept-encoding", ""))
        encoding = b"gzip" if accepts_gzip else b"identity"
        compression_scope = {
            **scope,
            "headers": [(key, value) for key, value in scope["headers"] if key.lower() != b"accept-encoding"]
            + [(b"accept-encoding", encoding)],
        }
        await GZipMiddleware(selective_app, self.minimum_size, self.compresslevel)(
            compression_scope, receive, send_response,
        )
