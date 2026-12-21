"""Тесты AI-провайдеров: HTTP-ошибки, повтор запроса, соединение.

Перенесено из scripts/smoke_ai_error_body.py.
"""

from __future__ import annotations

import base64
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import BytesIO

import pytest
from PIL import Image

from anna.ai.base import AIRequest
from anna.ai.connections import AIConnection
from anna.ai.providers import ConnectionProvider


def _handler(statuses, ctype="application/json"):
    """Сервер: ответы по списку statuses, последний повторяется."""
    calls = {"n": 0}

    class H(BaseHTTPRequestHandler):
        def do_POST(self):
            self.rfile.read(int(self.headers.get("Content-Length", 0)))
            idx = min(calls["n"], len(statuses) - 1)
            calls["n"] += 1
            status, body = statuses[idx]
            data = body if isinstance(body, bytes) else body.encode()
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *args):
            pass

    H.calls = calls
    return H


class _TestServer:
    """Локальный HTTP-сервер для тестов."""

    def __init__(self, statuses, ctype="application/json") -> None:
        self.httpd = ThreadingHTTPServer(
            ("127.0.0.1", 0), _handler(statuses, ctype)
        )
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.httpd.server_address[1]}"

    @property
    def calls(self) -> int:
        return self.httpd.RequestHandlerClass.calls["n"]

    def stop(self) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()


def _png_b64() -> str:
    buf = BytesIO()
    Image.new("RGB", (4, 4), (255, 0, 0)).save(buf, "PNG")
    return base64.b64encode(buf.getvalue()).decode()


def _conn_of(server, kind="openai") -> AIConnection:
    return AIConnection(
        name="t",
        base_url=server.url,
        api_key="k",
        model="m",
        kind=kind,
    )


@pytest.fixture
def server():
    """Запустить тестовый HTTP-сервер и остановить после теста."""
    _servers = []

    def _make(statuses, ctype="application/json"):
        s = _TestServer(statuses, ctype)
        _servers.append(s)
        return s

    yield _make
    for s in _servers:
        s.stop()


class TestConnectionProviderErrors:
    """Ошибки HTTP, разбор тела, повтор запроса."""

    def test_openai_style_error(self, server):
        s = server([(400, json.dumps({"error": {"message": "invalid size"}}))])
        res = ConnectionProvider(_conn_of(s)).generate(AIRequest(prompt="кот"))
        assert not res.ok
        assert "HTTP 400" in (res.error or "")
        assert "invalid size" in (res.error or "")

    def test_fastapi_detail_error(self, server):
        s = server([
            (
                422,
                json.dumps(
                    {"detail": [{"msg": "field required", "loc": ["body", "prompt"]}]}
                ),
            )
        ])
        res = ConnectionProvider(_conn_of(s)).generate(AIRequest(prompt="кот"))
        assert not res.ok
        assert "field required" in (res.error or "")

    def test_plain_text_error(self, server):
        s = server([(400, "bad prompt")], ctype="text/plain")
        res = ConnectionProvider(_conn_of(s)).generate(AIRequest(prompt="кот"))
        assert not res.ok
        assert "bad prompt" in (res.error or "")

    def test_retry_minimal_size(self, server):
        """Первый 400 по size, второй успех — повтор минимальным запросом."""
        img_body = json.dumps({"data": [{"b64_json": _png_b64()}]})
        s = server([
            (400, json.dumps({"error": {"message": "size not supported"}})),
            (200, img_body),
        ])
        res = ConnectionProvider(_conn_of(s)).generate(
            AIRequest(prompt="кот", size=(512, 768))
        )
        assert res.ok
        assert res.image is not None
        assert res.image.size == (4, 4)
        assert s.calls == 2

    def test_custom_no_retry(self, server):
        """custom-провайдер: без повтора, один запрос, ошибка с телом."""
        s = server([(400, json.dumps({"message": "нет модели"}))])
        res = ConnectionProvider(_conn_of(s, kind="custom")).generate(
            AIRequest(prompt="кот")
        )
        assert not res.ok
        assert "нет модели" in (res.error or "")
        assert s.calls == 1

    def test_connection_refused(self):
        """Обрыв соединения: имя исключения в ошибке."""
        res = ConnectionProvider(
            AIConnection(
                name="t",
                base_url="http://127.0.0.1:9",
                api_key="k",
                model="m",
            )
        ).generate(AIRequest(prompt="кот"))
        assert not res.ok
        assert (res.error or "").startswith("ConnectionError")