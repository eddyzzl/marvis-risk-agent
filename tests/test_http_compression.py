import asyncio
import gzip
import json

import pytest
from fastapi.responses import FileResponse, JSONResponse
from fastapi.testclient import TestClient
from starlette.datastructures import Headers

from marvis.app import create_app
from marvis.http_compression import ScopedGZipMiddleware
from marvis.ui_locale import UiLocaleMiddleware


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    workspace = tmp_path_factory.mktemp("http-compression")
    app = create_app(workspace)
    payload = {"items": [f"item-{index:04d}" for index in range(500)]}
    download = workspace / "report.json"
    download.write_text(json.dumps(payload))

    @app.get("/api/compression-fixture")
    def json_response():
        return JSONResponse(payload, headers={"Cache-Control": "private, no-store", "Vary": "X-Test", "ETag": '"json-v1"'})

    @app.get("/api/compression-download")
    def json_download():
        return FileResponse(download, filename="report.json", media_type="application/json")

    with TestClient(app) as test_client:
        yield test_client


def test_real_static_gzip_preserves_content_and_cache_validators(client):
    plain = client.get("/static/app.js", headers={"Accept-Encoding": "identity"})
    compressed = client.get("/static/app.js", headers={"Accept-Encoding": "gzip"})
    assert compressed.status_code == plain.status_code == 200
    assert compressed.content == plain.content
    assert compressed.headers["content-type"] == plain.headers["content-type"]
    assert compressed.headers["content-encoding"] == "gzip"
    assert int(compressed.headers.get("content-length", "0")) < len(plain.content)
    assert compressed.headers["cache-control"] == plain.headers["cache-control"] == "no-cache"
    assert compressed.headers["last-modified"] == plain.headers["last-modified"]
    assert compressed.headers["etag"] == f'W/{plain.headers["etag"]}'
    assert "accept-encoding" in compressed.headers["vary"].lower()
    assert "accept-encoding" in plain.headers["vary"].lower()

    versioned = client.get("/static/app.js?v=compression-test", headers={"Accept-Encoding": "gzip"})
    assert versioned.headers["cache-control"] == "public, max-age=31536000, immutable"
    assert versioned.content == plain.content


def test_real_static_conditional_request_remains_304(client):
    compressed = client.get("/static/js/state.js", headers={"Accept-Encoding": "gzip"})
    cached = client.get(
        "/static/js/state.js",
        headers={"Accept-Encoding": "gzip", "If-None-Match": compressed.headers["etag"]},
    )
    assert cached.status_code == 304
    assert cached.content == b""
    assert "content-encoding" not in cached.headers
    assert cached.headers["cache-control"] == "no-cache"
    assert "accept-encoding" in cached.headers["vary"].lower()


def test_real_static_range_and_head_keep_identity_bytes(client):
    plain = client.get("/static/js/state.js", headers={"Accept-Encoding": "identity"})
    partial = client.get("/static/js/state.js", headers={"Accept-Encoding": "gzip", "Range": "bytes=0-63"})
    assert partial.status_code == 206
    assert partial.content == plain.content[:64]
    assert partial.headers["content-range"] == f"bytes 0-63/{len(plain.content)}"
    assert "content-encoding" not in partial.headers
    assert partial.headers["etag"] == plain.headers["etag"]

    head = client.head("/static/js/state.js", headers={"Accept-Encoding": "gzip"})
    assert head.status_code == 200
    assert head.content == b""
    assert int(head.headers["content-length"]) == len(plain.content)
    assert "content-encoding" not in head.headers
    assert "accept-encoding" in head.headers["vary"].lower()


def test_real_json_gzip_keeps_values_and_private_cache_policy(client):
    plain = client.get("/api/compression-fixture", headers={"Accept-Encoding": "identity"})
    compressed = client.get("/api/compression-fixture", headers={"Accept-Encoding": "gzip"})
    assert compressed.status_code == 200
    assert compressed.json() == plain.json()
    assert compressed.headers["content-encoding"] == "gzip"
    assert int(compressed.headers["content-length"]) < len(plain.content)
    assert compressed.headers["cache-control"] == "private, no-store"
    assert compressed.headers["etag"] == 'W/"json-v1"'
    assert {part.strip().lower() for part in compressed.headers["vary"].split(",")} == {"x-test", "accept-encoding"}


def test_html_and_json_attachment_are_not_compressed(client):
    html = client.get("/", headers={"Accept-Encoding": "gzip"})
    attachment = client.get("/api/compression-download", headers={"Accept-Encoding": "gzip"})
    assert html.status_code == attachment.status_code == 200
    assert "content-encoding" not in html.headers
    assert "content-encoding" not in attachment.headers
    assert attachment.headers["content-disposition"] == 'attachment; filename="report.json"'
    assert attachment.json() == client.get("/api/compression-fixture").json()


def _run_messages(messages, *, path="/api/example", accept_encoding="gzip", extra_headers=()):
    sent = []

    async def app(scope, receive, send):
        for message in messages:
            await send({**message, "headers": list(message["headers"])} if "headers" in message else dict(message))
            if message.get("more_body") and not path.startswith("/static/"):
                # Streaming output must be visible before producing the next chunk.
                assert sent[-1] == message

    async def send(message):
        sent.append(message)

    async def receive():
        return {"type": "http.request", "body": b"", "more_body": False}

    asyncio.run(ScopedGZipMiddleware(UiLocaleMiddleware(app), minimum_size=100)(
        {"type": "http", "method": "GET", "path": path, "headers": [(b"accept-encoding", accept_encoding.encode()), *extra_headers]},
        receive,
        send,
    ))
    return sent


@pytest.mark.parametrize("content_type", [b"text/event-stream", b"application/json", b"application/x-ndjson"])
def test_application_streams_keep_original_chunks(content_type):
    messages = [
        {"type": "http.response.start", "status": 200, "headers": [(b"content-type", content_type)]},
        {"type": "http.response.body", "body": b"first chunk\n" * 100, "more_body": True},
        {"type": "http.response.body", "body": b"last chunk\n", "more_body": False},
    ]
    assert _run_messages(messages, extra_headers=[(b"x-marvis-ui-locale", b"en")]) == messages


@pytest.mark.parametrize("encoding,compressed", [("gzip", True), ("br, gzip;q=0.5", True), ("*;q=1", True), ("gzip;q=0", False), ("gzip;q=0, *;q=1", False), ("identity", False), ("", False)])
def test_gzip_accept_encoding_negotiation(encoding, compressed):
    body = b'{"value":"' + b"x" * 1000 + b'"}'
    sent = _run_messages([
        {"type": "http.response.start", "status": 200, "headers": [(b"content-type", b"application/problem+json"), (b"content-length", str(len(body)).encode())]},
        {"type": "http.response.body", "body": body},
    ], accept_encoding=encoding)
    headers = Headers(raw=sent[0]["headers"])
    assert (headers.get("content-encoding") == "gzip") is compressed
    assert (gzip.decompress(sent[1]["body"]) if compressed else sent[1]["body"]) == body
    assert "accept-encoding" in headers["vary"].lower()


def test_static_chunked_response_uses_bounded_gzip_writer():
    chunks = [b"const value = 1;\n" * 100, b"const other = 2;\n" * 100]
    sent = _run_messages([
        {"type": "http.response.start", "status": 200, "headers": [(b"content-type", b"application/javascript")]},
        {"type": "http.response.body", "body": chunks[0], "more_body": True},
        {"type": "http.response.body", "body": chunks[1], "more_body": False},
    ], path="/static/example.js")
    assert Headers(raw=sent[0]["headers"])["content-encoding"] == "gzip"
    assert gzip.decompress(b"".join(message["body"] for message in sent[1:])) == b"".join(chunks)


def test_already_encoded_response_and_small_json_are_unchanged():
    body = gzip.compress(b"x" * 1000)
    for payload, headers in [
        (body, [(b"content-type", b"application/json"), (b"content-encoding", b"gzip")]),
        (b'{"ok":true}', [(b"content-type", b"application/json")]),
    ]:
        messages = [
            {"type": "http.response.start", "status": 200, "headers": headers},
            {"type": "http.response.body", "body": payload},
        ]
        sent = _run_messages(messages)
        assert sent[1]["body"] == payload
        assert Headers(raw=sent[0]["headers"]).get("content-encoding") == Headers(raw=headers).get("content-encoding")


@pytest.mark.parametrize("extra_headers", [
    [(b"cache-control", b"private, no-transform")],
    [(b"content-disposition", b'attachment; filename="report.json"')],
    [(b"content-range", b"bytes 0-999/2000")],
])
def test_response_opt_out_headers_preserve_original_body(extra_headers):
    messages = [
        {"type": "http.response.start", "status": 200, "headers": [(b"content-type", b"application/json"), *extra_headers]},
        {"type": "http.response.body", "body": b"x" * 1000},
    ]
    assert _run_messages(messages) == messages
