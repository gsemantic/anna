"""Встроенный плагин: добавляет инструмент "размытие" и панель-пример."""

from __future__ import annotations

from PySide6.QtWidgets import QLabel, QWidget

from ..core.plugins import Plugin


class _BlurTool:
    """Простой инструмент-заглушка (демонстрация точки расширения)."""

    name = "blur"


class _ExamplePanel(QWidget):
    def __init__(self) -> None:
        super().__init__()
        QLabel("Панель плагина (пример)", self)


class BuiltinPlugin(Plugin):
    name = "builtin"
    version = "0.1.0"
    provides = ["tools", "panels"]

    def setup(self, ctx) -> None:
        ctx.register_tool(_BlurTool())
        ctx.register_panel(_ExamplePanel)


def PLUGIN() -> BuiltinPlugin:  # noqa: N802 - фабрика для загрузчика
    return BuiltinPlugin()