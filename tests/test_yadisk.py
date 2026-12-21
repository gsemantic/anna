"""Тесты разрешения ссылок Яндекс.Диска.

Перенесено из scripts/smoke_yadisk.py.
"""

from __future__ import annotations

import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import pytest

from anna.utils.yadisk import is_yadisk_url, resolve_yadisk_url


def _api_handler(responses: dict[str, tuple[int, str]]):
    class H(BaseHTTPRequestHandler):
        def do_GET(self):
            qs = parse_qs(urlparse(self.path).query)
            keys = qs.get("public_key", [])
            key = keys[0] if keys else ""
            status, body = responses.get(key, (404, "{}"))
            data = body.encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *args):
            pass

    return H


class _Server:
    def __init__(self, handler) -> None:
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.httpd.server_address[1]}"

    def stop(self) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()


class TestYadiskUrl:
    """Распознавание и разрешение ссылок Яндекс.Диска."""

    def test_recognizes_yandex_disk_url(self):
        assert is_yadisk_url("https://disk.yandex.ru/i/Zfoj69qM8rzamg")

    def test_rejects_foreign_url(self):
        assert not is_yadisk_url("https://example.com/image.png")

    def test_recognizes_http_and_com(self):
        assert is_yadisk_url("http://disk.yandex.com/i/abc")

    def test_resolve_success(self):
        direct_url = "https://downloader.disk.yandex.ru/preview/test.jpg"
        server = _Server(
            _api_handler(
                {
                    "https://disk.yandex.ru/i/test": (
                        200,
                        '{"href": "' + direct_url + '"}',
                    ),
                }
            )
        )

        import anna.utils.yadisk as yd

        orig_api = yd.YADISK_API
        yd.YADISK_API = server.url
        try:
            href, err = resolve_yadisk_url("https://disk.yandex.ru/i/test")
            assert href == direct_url
            assert not err
        finally:
            yd.YADISK_API = orig_api
            server.stop()

    def test_resolve_empty_response(self):
        server = _Server(
            _api_handler(
                {
                    "https://disk.yandex.ru/i/empty": (200, "{}"),
                }
            )
        )

        import anna.utils.yadisk as yd

        orig_api = yd.YADISK_API
        yd.YADISK_API = server.url
        try:
            href, err = resolve_yadisk_url("https://disk.yandex.ru/i/empty")
            assert href is None
            assert "нет ссылки" in err
        finally:
            yd.YADISK_API = orig_api
            server.stop()

    def test_resolve_server_error(self):
        server = _Server(
            _api_handler(
                {
                    "https://disk.yandex.ru/i/error": (
                        500,
                        '{"error": "server error"}',
                    ),
                }
            )
        )

        import anna.utils.yadisk as yd

        orig_api = yd.YADISK_API
        yd.YADISK_API = server.url
        try:
            href, err = resolve_yadisk_url("https://disk.yandex.ru/i/error")
            assert href is None
            assert "HTTP 500" in err
        finally:
            yd.YADISK_API = orig_api
            server.stop()