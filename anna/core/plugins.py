"""Реестр плагинов: базовый класс и загрузчик точек расширения."""

from __future__ import annotations

import importlib
import logging
from dataclasses import dataclass, field
from typing import Any, Callable

log = logging.getLogger(__name__)


@dataclass
class Plugin:
    """Базовый класс плагина. Наследники переопределяют setup()."""

    name: str = "plugin"
    version: str = "0.0.0"
    #: Точки расширения, которые плагин хочет зарегистрировать: menu/tools/panels
    provides: list[str] = field(default_factory=list)

    def setup(self, ctx: "PluginContext") -> None:
        """Вызывается при загрузке. ctx даёт доступ к API приложения."""


class PluginContext:
    """Контекст, передаваемый плагину при инициализации."""

    def __init__(self, app: Any) -> None:
        self.app = app

    def register_tool(self, tool: Any) -> None:
        self.app.register_tool(tool)

    def register_panel(self, panel_factory: Callable[[], Any]) -> None:
        self.app.register_panel(panel_factory)

    def register_menu_action(self, action: Any) -> None:
        self.app.register_menu_action(action)


class PluginRegistry:
    """Находит и загружает плагины из пакета anna.plugins.*."""

    def __init__(self) -> None:
        self._plugins: dict[str, Plugin] = {}

    def discover(self) -> list[str]:
        """Имена модулей с точкой расширения PLUGIN.

        Демонстрационный плагин удалён: по умолчанию плагинов нет.
        Чтобы добавить свой, положите модуль в anna/plugins и верните его имя здесь.
        """
        return []

    def load_all(self, ctx: PluginContext) -> None:
        for module_name in self.discover():
            try:
                module = importlib.import_module(module_name)
            except Exception:  # noqa: BLE001
                log.exception("Не удалось импортировать плагин %s", module_name)
                continue
            factory = getattr(module, "PLUGIN", None)
            if factory is None:
                continue
            plugin = factory()
            try:
                plugin.setup(ctx)
            except Exception:  # noqa: BLE001
                log.exception("Ошибка setup плагина %s", plugin.name)
                continue
            self._plugins[plugin.name] = plugin
            log.info("Плагин загружен: %s %s", plugin.name, plugin.version)

    def get(self, name: str) -> Plugin | None:
        return self._plugins.get(name)

    def all(self) -> list[Plugin]:
        return list(self._plugins.values())


plugin_registry = PluginRegistry()