"""Общие фикстуры для тестов Anna."""

from __future__ import annotations

import os
import tempfile
from typing import Generator

import pytest
from PySide6.QtWidgets import QApplication


@pytest.fixture(scope="session")
def qapp() -> Generator[QApplication, None, None]:
    """QApplication на всё время тестовой сессии (offscreen)."""
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    yield app


@pytest.fixture(scope="function")
def tmp_config() -> Generator[str, None, None]:
    """Временный каталог конфига (XDG_CONFIG_HOME)."""
    tmp = tempfile.mkdtemp(prefix="anna-test-")
    old = os.environ.get("XDG_CONFIG_HOME")
    os.environ["XDG_CONFIG_HOME"] = tmp
    yield tmp
    if old:
        os.environ["XDG_CONFIG_HOME"] = old
    else:
        os.environ.pop("XDG_CONFIG_HOME", None)


@pytest.fixture(scope="function")
def main_window(qapp, tmp_config):
    """MainWindow с offscreen и временным конфигом."""
    from anna.ui.main_window import MainWindow
    win = MainWindow()
    yield win
    win.close()
    del win