"""Утилиты для работы с Яндекс.Диском: извлечение прямой ссылки на скачивание.

Публичная ссылка вида https://disk.yandex.ru/i/<id> не ведёт напрямую на
изображение — это HTML-страница. Чтобы получить картинку, нужно:

1. Вызвать API https://cloud-api.yandex.net/v1/disk/public/resources/download
   с параметром public_key=<url>.
2. Из ответа взять поле href — это прямая ссылка на скачивание (временная,
   с подписью).
"""

from __future__ import annotations

import logging
from typing import Optional

log = logging.getLogger(__name__)

YADISK_API = "https://cloud-api.yandex.net/v1/disk/public/resources/download"


def is_yadisk_url(url: str) -> bool:
    """Проверить, ведёт ли ссылка на Яндекс.Диск."""
    lower = url.lower().strip()
    return lower.startswith("https://disk.yandex.") or lower.startswith(
        "http://disk.yandex."
    )


def resolve_yadisk_url(url: str, timeout: int = 30) -> tuple[Optional[str], str]:
    """Преобразовать публичную ссылку Яндекс.Диска в прямую ссылку на скачивание.

    Возвращает (прямая_ссылка, ошибка). При успехе ошибка пуста.
    """
    try:
        import requests
    except ImportError:
        return None, "требуется requests"

    try:
        resp = requests.get(
            YADISK_API,
            params={"public_key": url},
            headers={"User-Agent": "Anna/1.0"},
            timeout=timeout,
        )
        resp.raise_for_status()
        data = resp.json()
    except Exception as exc:  # noqa: BLE001
        log.warning("Не удалось получить ссылку с Яндекс.Диска: %s", exc)
        status = getattr(getattr(exc, "response", None), "status_code", None)
        note = f"HTTP {status}" if status else type(exc).__name__
        return None, f"Яндекс.Диск: {note}"

    href = data.get("href") if isinstance(data, dict) else None
    if not href:
        return None, "Яндекс.Диск: в ответе нет ссылки на скачивание"
    return str(href), ""
