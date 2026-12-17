"""Менеджер пользовательских профилей: хранит настройки и состояние окон."""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path
from typing import Any

from .settings import Settings, config_dir, get_settings

log = logging.getLogger(__name__)


# Секции настроек, которые профили не переносят: это данные приложения
# и состояние последней сессии, а не облик рабочей области. Устаревший
# снимок профиля иначе затирает их при старте (например, сохранённую
# геометрию окна документа из last_session).
EXCLUDED_KEYS = frozenset({"ai", "last_session"})


class ProfileManager:
    """Управляет именованными профилями (каждый — отдельный JSON)."""

    def __init__(self, settings: Settings | None = None) -> None:
        # Важно: используем общий экземпляр настроек. Отдельный Settings()
        # при сохранении профиля перезаписывал settings.json устаревшей
        # копией и затирал сохранённые позиции окон.
        self.settings = settings or get_settings()
        self.dir = config_dir() / "profiles"
        self.dir.mkdir(parents=True, exist_ok=True)

    def list_profiles(self) -> list[str]:
        names = {p.stem for p in self.dir.glob("*.json")}
        names.add("default")
        return sorted(names)

    def _path(self, name: str) -> Path:
        return self.dir / f"{name}.json"

    def load(self, name: str) -> dict[str, Any]:
        path = self._path(name)
        if path.exists():
            try:
                return json.loads(path.read_text(encoding="utf-8"))
            except Exception:  # noqa: BLE001
                log.exception("Битый профиль %s", name)
        return {}

    def save(self, name: str, data: dict[str, Any]) -> None:
        path = self._path(name)
        # В профиль не попадают данные приложения и состояние последней сессии:
        # иначе устаревший снимок затирает их при следующем старте.
        data = {k: v for k, v in data.items() if k not in EXCLUDED_KEYS}
        tmp = path.with_suffix(".tmp")
        try:
            tmp.write_text(
                json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8"
            )
            os.replace(tmp, path)
            self.settings.set("active_profile", name)
            self.settings.save()
        except Exception:  # noqa: BLE001
            log.exception("Не удалось сохранить профиль %s", name)

    def capture(self) -> dict[str, Any]:
        """Снимок текущего состояния (настройки + окна)."""
        data = json.loads(json.dumps(self.settings.data))
        # Секции данных приложения профили не переносят: устаревший
        # снимок иначе затирает их при каждом старте.
        for key in EXCLUDED_KEYS:
            data.pop(key, None)
        return data

    def apply(self, data: dict[str, Any]) -> None:
        """Применить профиль к настройкам."""
        if not data:
            return
        for key in EXCLUDED_KEYS:
            data = {k: v for k, v in data.items() if k != key}
        self.settings.data.update(data)

    def activate(self, name: str) -> dict[str, Any]:
        """Загрузить профиль и сделать его активным. Возвращает данные."""
        data = self.load(name)
        self.apply(data)
        self.settings.set("active_profile", name)
        self.settings.save()
        return data


_instance: ProfileManager | None = None


def get_profile_manager() -> ProfileManager:
    global _instance
    if _instance is None:
        _instance = ProfileManager()
    return _instance