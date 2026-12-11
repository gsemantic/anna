"""Smoke-проверка: разрешение ссылок Яндекс.Диска."""

import os
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def _api_handler(responses: dict[str, tuple[int, str]]):
    class H(BaseHTTPRequestHandler):
        def do_GET(self):
            from urllib.parse import urlparse, parse_qs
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


def main() -> int:
    from anna.utils.yadisk import is_yadisk_url, resolve_yadisk_url, YADISK_API

    results = []

    # --- is_yadisk_url ---
    ok1 = is_yadisk_url("https://disk.yandex.ru/i/Zfoj69qM8rzamg")
    results.append(("опознаёт disk.yandex.ru", ok1, ""))

    ok2 = not is_yadisk_url("https://example.com/image.png")
    results.append(("не опознаёт сторонние ссылки", ok2, ""))

    ok3 = is_yadisk_url("http://disk.yandex.com/i/abc")
    results.append(("опознаёт http и .com", ok3, ""))

    # --- resolve_yadisk_url с мок-сервером ---
    direct_url = "https://downloader.disk.yandex.ru/preview/test.jpg"
    server = _Server(
        _api_handler(
            {
                "https://disk.yandex.ru/i/test": (200, '{"href": "' + direct_url + '"}'),
                "https://disk.yandex.ru/i/empty": (200, "{}"),
                "https://disk.yandex.ru/i/error": (500, '{"error": "server error"}'),
            }
        )
    )

    # переопределяем YADISK_API на наш сервер
    import anna.utils.yadisk as yd

    orig_api = yd.YADISK_API
    yd.YADISK_API = server.url

    href, err = resolve_yadisk_url("https://disk.yandex.ru/i/test")
    ok4 = href == direct_url and not err
    results.append(("resolve: успех", ok4, (href, err)))

    href, err = resolve_yadisk_url("https://disk.yandex.ru/i/empty")
    ok5 = href is None and "нет ссылки" in err
    results.append(("resolve: пустой ответ", ok5, (href, err)))

    href, err = resolve_yadisk_url("https://disk.yandex.ru/i/error")
    ok6 = href is None and "HTTP 500" in err
    results.append(("resolve: ошибка сервера", ok6, (href, err)))

    yd.YADISK_API = orig_api
    server.stop()

    ok = True
    for name, good, val in results:
        ok = ok and good
        print(f"  {name}: {val} -> {good}")
    print("Всё работает:", ok)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
