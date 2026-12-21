"""Тесты скачивания изображений по URL через fetch_image / ConnectionProvider.

Перенесено из scripts/smoke_ai_fetch.py.
"""

from __future__ import annotations

import base64
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import BytesIO
from urllib.parse import parse_qs, urlsplit

import pytest
from PIL import Image

from anna.ai.base import AIRequest
from anna.ai.connections import AIConnection
from anna.ai.providers import ConnectionProvider


def _png(color=(10, 200, 30)) -> bytes:
    buf = BytesIO()
    Image.new("RGB", (3, 3), color).save(buf, "PNG")
    return buf.getvalue()


class _FixtureServer:
    """HTTP-сервер для тестов fetch."""

    def __init__(self, handler_class) -> None:
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), handler_class)
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.httpd.server_address[1]}"

    def stop(self) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()


def _make_cookie_handler(body: bytes):
    """POST ставит cookie, GET без неё — 403, с ней — картинка."""
    class H(BaseHTTPRequestHandler):
        def do_POST(self):
            self.rfile.read(int(self.headers.get("Content-Length", 0)))
            data = json.dumps({"data": [{"url": f"http://{self.headers.get('Host', 'localhost')}/out.png"}]}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Set-Cookie", "cdn=ok; Path=/")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            if "cdn=ok" not in (self.headers.get("Cookie") or ""):
                self.send_response(403)
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            self.send_response(200)
            self.send_header("Content-Type", "image/png")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass
    return H


def _make_header_handler(header: str, value: str, body: bytes):
    """GET пускает только с нужным заголовком."""
    class H(BaseHTTPRequestHandler):
        def do_POST(self):
            self.rfile.read(int(self.headers.get("Content-Length", 0)))
            data = json.dumps({"data": [{"url": f"http://{self.headers.get('Host', 'localhost')}/out.png"}]}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            if self.headers.get(header) != value:
                self.send_response(403)
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            self.send_response(200)
            self.send_header("Content-Type", "image/png")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass
    return H


def _make_query_handler(param: str, value: str, body: bytes):
    """GET пускает только с ключом в адресе."""
    class H(BaseHTTPRequestHandler):
        def do_POST(self):
            self.rfile.read(int(self.headers.get("Content-Length", 0)))
            data = json.dumps({"data": [{"url": f"http://{self.headers.get('Host', 'localhost')}/out.png"}]}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            qs = parse_qs(urlsplit(self.path).query)
            if qs.get(param, [""])[0] != value:
                self.send_response(403)
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            self.send_response(200)
            self.send_header("Content-Type", "image/png")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass
    return H


@pytest.fixture
def server():
    _servers = []

    def _make(handler_class):
        s = _FixtureServer(handler_class)
        _servers.append(s)
        return s

    yield _make
    for s in _servers:
        s.stop()


def _run(handler, api_key="k123"):
    httpd = _FixtureServer(handler)
    conn = AIConnection(
        name="t", base_url=httpd.url, api_key=api_key, model="m", kind="openai"
    )
    result = ConnectionProvider(conn).generate(AIRequest(prompt="кот"))
    httpd.stop()
    return result


class TestFetchImage:
    """Скачивание изображений по URL: cookie, заголовки, query, base64."""

    def test_cookie_from_generation(self):
        body = _png((10, 200, 30))
        handler = _make_cookie_handler(body)
        res = _run(handler)
        assert res.ok
        assert res.image is not None
        assert res.image.size == (3, 3)

    def test_key_in_header(self):
        handler = _make_header_handler("x-api-key", "k123", _png((200, 10, 10)))
        res = _run(handler, api_key="k123")
        assert res.ok
        assert res.image is not None

    def test_key_in_url(self):
        handler = _make_query_handler("api_key", "k123", _png((10, 10, 200)))
        res = _run(handler, api_key="k123")
        assert res.ok
        assert res.image is not None

    def test_base64_no_download(self):
        """base64 в ответе: скачивание не нужно вовсе."""
        body = _png((1, 2, 3))
        b64 = base64.b64encode(body).decode()

        class B64(BaseHTTPRequestHandler):
            def do_POST(self):
                self.rfile.read(int(self.headers.get("Content-Length", 0)))
                data = json.dumps({"data": [{"b64_json": b64}]}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, *args):
                pass

        res = _run(B64)
        assert res.ok
        assert res.image is not None
        assert res.image.size == (3, 3)

    def test_request_format_b64(self):
        """Запрос просит base64, чтобы не зависеть от CDN."""
        conn = AIConnection(name="t", base_url="https://x/v1", api_key="k", model="m")
        payload = ConnectionProvider(conn)._payload(AIRequest(prompt="кот"))
        assert payload.get("response_format") == "b64_json"

    def test_closed_link_error_body(self):
        """Закрытая ссылка: в ошибке видно тело ответа."""
        class Closed(BaseHTTPRequestHandler):
            def do_POST(self):
                self.rfile.read(int(self.headers.get("Content-Length", 0)))
                data = json.dumps({"data": [{"url": "http://127.0.0.1:1/x.png"}]}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, *args):
                pass

        res = _run(Closed)
        assert not res.ok
        assert "403" in (res.error or "") or "ConnectionError" in (res.error or "")