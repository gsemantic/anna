"""Точка входа Anna Image Editor."""

from __future__ import annotations

import sys


def main() -> int:
    from PySide6.QtWidgets import QApplication

    from anna.ui.main_window import MainWindow

    app = QApplication(sys.argv)
    app.setApplicationName("Anna Image Editor")
    win = MainWindow()
    win.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())