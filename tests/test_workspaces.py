"""Тесты рабочих областей (workspaces) главного окна (Qt, offscreen)."""

import json
import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QInputDialog  # noqa: E402
from anna.ui.main_window import MainWindow  # noqa: E402


@pytest.fixture
def patched_home(tmp_config, monkeypatch):
    """Подменяет Path.home() на tmp_config, чтобы не трогать реальный дом."""
    monkeypatch.setattr(Path, "home", lambda: Path(tmp_config))
    return Path(tmp_config)


def test_save_workspace_creates_file(main_window, patched_home, monkeypatch):
    mw = main_window
    canvas = mw._active_canvas()

    # Устанавливаем угол поворота
    canvas.set_view_rotation(45.0)

    # Мокаем диалог ввода имени
    monkeypatch.setattr(QInputDialog, "getText", lambda parent, title, label: ("ws1", True))

    mw._save_workspace()

    ws_file = patched_home / ".config" / "anna" / "workspaces" / "ws1.json"
    assert ws_file.exists(), "Файл рабочей области не создан"

    data = json.loads(ws_file.read_text(encoding="utf-8"))
    assert data["view_rotation"] == 45.0
    assert "windows" in data
    assert "screen_mode" in data


def test_save_workspace_cancelled(main_window, patched_home, monkeypatch):
    mw = main_window
    ws_dir = patched_home / ".config" / "anna" / "workspaces"

    # Отмена диалога
    monkeypatch.setattr(QInputDialog, "getText", lambda parent, title, label: ("", False))

    mw._save_workspace()

    assert not ws_dir.exists() or not any(ws_dir.iterdir())


def test_load_workspace_applies_rotation(main_window, patched_home, monkeypatch):
    mw = main_window
    canvas = mw._active_canvas()

    ws_dir = patched_home / ".config" / "anna" / "workspaces"
    ws_dir.mkdir(parents=True, exist_ok=True)
    (ws_dir / "ws2.json").write_text(
        json.dumps({"windows": {}, "screen_mode": 0, "view_rotation": 90.0}),
        encoding="utf-8",
    )

    # Мокаем диалог выбора
    monkeypatch.setattr(
        QInputDialog, "getItem",
        lambda parent, title, label, items, index, editable: ("ws2", True),
    )

    mw._load_workspace()

    assert canvas._view_rotation == 90.0


def test_load_workspace_no_files(main_window, patched_home, monkeypatch):
    mw = main_window
    # Каталога нет — должен показать статус и не вызывать диалог
    called = []
    monkeypatch.setattr(
        QInputDialog, "getItem",
        lambda *a, **kw: called.append(True) or ("", False),
    )

    mw._load_workspace()

    assert not called, "Диалог не должен вызываться при отсутствии файлов"


def test_load_workspace_invalid_json(main_window, patched_home, monkeypatch):
    mw = main_window
    canvas = mw._active_canvas()

    ws_dir = patched_home / ".config" / "anna" / "workspaces"
    ws_dir.mkdir(parents=True, exist_ok=True)
    (ws_dir / "bad.json").write_text("{corrupt json", encoding="utf-8")

    monkeypatch.setattr(
        QInputDialog, "getItem",
        lambda parent, title, label, items, index, editable: ("bad", True),
    )

    # Не должно упасть
    mw._load_workspace()
    # Угол не изменился (был 0)
    assert canvas._view_rotation == 0.0


def test_load_workspace_missing_view_rotation(main_window, patched_home, monkeypatch):
    mw = main_window
    canvas = mw._active_canvas()
    canvas.set_view_rotation(30.0)

    ws_dir = patched_home / ".config" / "anna" / "workspaces"
    ws_dir.mkdir(parents=True, exist_ok=True)
    (ws_dir / "novr.json").write_text(
        json.dumps({"windows": {}}), encoding="utf-8"
    )

    monkeypatch.setattr(
        QInputDialog, "getItem",
        lambda parent, title, label, items, index, editable: ("novr", True),
    )

    mw._load_workspace()

    # Угол остался прежним (нет ключа view_rotation)
    assert canvas._view_rotation == 30.0


def test_workspace_roundtrip(main_window, patched_home, monkeypatch):
    mw = main_window
    canvas = mw._active_canvas()

    canvas.set_view_rotation(77.0)

    # Save
    monkeypatch.setattr(QInputDialog, "getText", lambda parent, title, label: ("rt", True))
    mw._save_workspace()

    # Load
    monkeypatch.setattr(
        QInputDialog, "getItem",
        lambda parent, title, label, items, index, editable: ("rt", True),
    )
    canvas.set_view_rotation(0.0)  # сбрасываем
    mw._load_workspace()

    assert canvas._view_rotation == 77.0
