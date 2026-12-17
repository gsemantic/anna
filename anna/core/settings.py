"""Настройки приложения с сохранением в JSON в папке пользователя."""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)

APP_NAME = "anna"


def config_dir() -> Path:
    """Каталог настроек: $XDG_CONFIG_HOME/anna или ~/.config/anna."""
    base = os.environ.get("XDG_CONFIG_HOME")
    root = Path(base) if base else Path.home() / ".config"
    path = root / APP_NAME
    path.mkdir(parents=True, exist_ok=True)
    return path


DEFAULTS: dict[str, Any] = {
    "active_profile": "default",
    "grid": {"enabled": True, "cell": 20, "snap": True},
    "ui": {"grid_step": 200},
    "windows": {},
    # Подключения к AI: список именованных записей и имя активной.
    # history — журнал запросов (промпт, режим, размер, итог).
    "ai": {"connections": [], "active": "", "history": []},
    "last_session": {},
    # Логирование: enabled=False экономит ресурсы (в файл не пишем),
    # level — гранулярность при включённом логировании (DEBUG/INFO/WARNING).
    "logging": {"enabled": True, "level": "DEBUG"},
}


class Settings:
    """Сloed настроек с deep-merge и атомарной записью."""

    def __init__(self, path: Path | None = None) -> None:
        self.path = path or (config_dir() / "settings.json")
        self.data: dict[str, Any] = json.loads(json.dumps(DEFAULTS))
        self.load()

    def load(self) -> None:
        if self.path.exists():
            try:
                stored = json.loads(self.path.read_text(encoding="utf-8"))
                self.data = _merge(self.data, stored)
            except Exception:  # noqa: BLE001
                log.exception("Не удалось прочитать настройки %s", self.path)

    def save(self) -> None:
        tmp = self.path.with_suffix(".tmp")
        try:
            tmp.write_text(
                json.dumps(self.data, indent=2, ensure_ascii=False), encoding="utf-8"
            )
            os.replace(tmp, self.path)
        except Exception:  # noqa: BLE001
            log.exception("Не удалось сохранить настройки %s", self.path)

    def get(self, key: str, default: Any = None) -> Any:
        cur: Any = self.data
        for part in key.split("."):
            if not isinstance(cur, dict) or part not in cur:
                return default
            cur = cur[part]
        return cur

    def set(self, key: str, value: Any) -> None:
        parts = key.split(".")
        cur = self.data
        for part in parts[:-1]:
            cur = cur.setdefault(part, {})
        cur[parts[-1]] = value


def _merge(base: dict, override: dict) -> dict:
    out = dict(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _merge(out[key], value)
        else:
            out[key] = value
    return out


_instance: Settings | None = None


def get_settings() -> Settings:
    global _instance
    if _instance is None:
        _instance = Settings()
    return _instance