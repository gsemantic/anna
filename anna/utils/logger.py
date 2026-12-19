"""Централизованная настройка логирования для диагностики.

Лог-файл пишется в каталог настроек приложения (``~/.config/anna/logs/anna.log``)
и дублируется в консоль. При каждом запуске приложения лог-файл
**перезаписывается** (хранится только последняя сессия).

Включается/выключается ключом ``logging.enabled`` в настройках
(``anna.core.settings``). При ``enabled=False`` уровень файла ставится в
``CRITICAL+1`` (записей нет), консольная строка остаётся ``WARNING`` —
фатальные проблемы всё равно видны разработчику без затрат на диск.

API::

    from anna.utils.logger import setup_logging, ui_event

    # в main.py до создания QApplication:
    setup_logging(get_settings())

    # в коде UI:
    from anna.utils.logger import ui_event
    ui_event("menu.open", action="File.Open")
"""

from __future__ import annotations

import logging
import os
import sys
import time
from pathlib import Path
from typing import Any

# Имя корневего логгера приложения: все ``logging.getLogger(__name__)``
# внутри пакета ``anna`` автоматически наследуют настройки.
ROOT_NAME = "anna"

# --- перезапись при старте (только последняя сессия) ---
_MAX_BYTES = 10 * 1024 * 1024  # 10 МБ (не используется, оставлено для совместимости)

_FMT = "%(asctime)s  %(levelname)-8s  %(name)s:%(lineno)d  %(message)s"
_DATE_FMT = "%Y-%m-%d %H:%M:%S"

_state: dict[str, Any] = {"enabled": False, "level": logging.DEBUG}


def log_dir() -> Path:
    """Каталог для лог-файла: $XDG_CONFIG_HOME/anna/logs или ~/.config/anna/logs."""
    base = os.environ.get("XDG_CONFIG_HOME")
    root = Path(base) if base else Path.home() / ".config"
    path = root / "anna" / "logs"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _resolve_level(settings: Any) -> tuple[int, bool]:
    """Уровень и флаг вкл/выкл из настроек; невалидные — DEBUG (подробнее)."""
    enabled = bool(settings.get("logging.enabled", True))
    raw = settings.get("logging.level", "DEBUG")
    if isinstance(raw, str):
        level = getattr(logging, raw.upper(), logging.DEBUG)
    elif isinstance(raw, int):
        level = raw
    else:
        level = logging.DEBUG
    return level, enabled


def setup_logging(settings: Any) -> None:
    """Инициализировать логирование приложения.

    Безопасен к повторным вызовам (идемпотентен): существующие хендлеры
    заменяются. ``settings`` — объект ``anna.core.settings.Settings``.
    """
    level, enabled = _resolve_level(settings)
    _state["enabled"] = enabled
    _state["level"] = level

    root = logging.getLogger(ROOT_NAME)
    # Сбрасываем старые хендлеры (например, от предыдущего запуска в тестах).
    for h in list(root.handlers):
        root.removeHandler(h)
        try:
            h.close()
        except Exception:  # noqa: BLE001
            pass

    if enabled:
        file_handler = logging.FileHandler(
            log_dir() / "anna.log",
            mode="w",
            encoding="utf-8",
        )
        file_handler.setFormatter(logging.Formatter(_FMT, datefmt=_DATE_FMT))
        root.addHandler(file_handler)
        root.setLevel(level)

        # Консоль (stderr): минимум INFO, чтобы не заспамливать терминал.
        console = logging.StreamHandler(sys.stderr)
        console.setFormatter(logging.Formatter(_FMT, datefmt=_DATE_FMT))
        console.setLevel(max(level, logging.INFO))
        root.addHandler(console)
    else:
        # Логирование отключено: в файл не пишем, в stderr — только CRITICAL.
        console = logging.StreamHandler(sys.stderr)
        console.setFormatter(logging.Formatter(_FMT, datefmt=_DATE_FMT))
        console.setLevel(logging.CRITICAL)
        root.addHandler(console)
        root.setLevel(logging.CRITICAL)

    # Логгер по умолчанию для модулей без явного ``logging.getLogger(__name__)``.
    logging.getLogger().setLevel(logging.CRITICAL)


def apply_settings(settings: Any) -> None:
    """Пересоздать хендлеры после изменения ``logging.*`` в настройках.

    Вызывается, когда пользователь меняет настройки на лету
    (например, через меню «Настройки → Логирование»).
    """
    setup_logging(settings)


def is_enabled() -> bool:
    """Включено ли подробное (файловое) логирование."""
    return _state["enabled"]


def ui_event(name: str, **data: Any) -> None:
    """Записать структурированное событие UI в лог.

    Формат строки: ``name  key=value key2=value`` — легко грезиться/поиском.
    Если подробное логирование выключено — вызов практически без затрат
    (проверка уровня в логгере ``anna`` отбросит запись до записи в файл).

    Примеры::

        ui_event("menu.open", action="File.Save")
        ui_event("doc.open", path="/home/user/pic.png", fmt="PNG")
        ui_event("canvas.tool", tool="Brush", size=12)
    """
    log = logging.getLogger(ROOT_NAME)
    if not log.isEnabledFor(logging.DEBUG):
        # Отключено (уровень CRITICAL+1 или выше) — не тратим время на сборку строки.
        return
    parts = [name]
    for k, v in data.items():
        # Сокращаем длинные пути/значения, чтобы строка не разрасталась.
        # Списки/словари сериализуем JSON-подобно, чтобы снимок стека
        # (focus.stack) читался в логе.
        s = _serialize(v)
        if len(s) > 200:
            s = s[:197] + "..."
        parts.append(f"{k}={s}")
    log.debug("  ".join(parts))


def _serialize(v: Any) -> str:
    """Значение -> компактная строка для лога (списки/словари — JSON)."""
    if isinstance(v, (list, dict)):
        try:
            import json

            return json.dumps(v, ensure_ascii=False, default=str)
        except Exception:  # noqa: BLE001
            return str(v)
    return str(v)
