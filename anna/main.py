"""Точка входа Anna Image Editor."""

from __future__ import annotations

import os
import sys
import socket


def _is_already_running() -> bool:
    """Проверить, запущен ли уже экземпляр приложения.

    Используем локальный socket: первый экземпляр создаёт и удерживает
    сокет в каталоге /tmp (Linux) или %LOCALAPPDATA% (Windows).
    Если сокет уже существует — приложение запущено.
    """
    # Имя сокета: уникальное, но стабильное для приложения.
    app_id = "anna_image_editor"
    if sys.platform == "win32":
        local_app_data = os.environ.get("LOCALAPPDATA", os.path.expanduser("~"))
        sock_path = os.path.join(local_app_data, f"{app_id}.sock")
    else:
        sock_path = os.path.join("/tmp", f"{app_id}-{os.getuid()}.sock")

    try:
        # Пытаемся подключиться к уже существующему сокету.
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        s.settimeout(1)
        s.connect(sock_path)
        s.close()
        return True
    except (ConnectionRefusedError, FileNotFoundError, ConnectionError, OSError):
        return False


def _create_single_instance_socket() -> socket.socket | None:
    """Создать сокет для предотвращения повторного запуска.

    Возвращает объект сокета (должен держаться в памяти), или None
    если сокет уже занят (приложение запущено).
    """
    app_id = "anna_image_editor"
    if sys.platform == "win32":
        local_app_data = os.environ.get("LOCALAPPDATA", os.path.expanduser("~"))
        sock_path = os.path.join(local_app_data, f"{app_id}.sock")
    else:
        sock_path = os.path.join("/tmp", f"{app_id}-{os.getuid()}.sock")

    try:
        # Удаляем возможный «труп» сокета от предыдущей сессии.
        if os.path.exists(sock_path):
            try:
                s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
                s.connect(sock_path)
                s.close()
                # Соединение удалось — кто-то уже слушает.
                return None
            except (ConnectionRefusedError, FileNotFoundError, OSError):
                # Сокет существует, но никто не слушает (труп). Удаляем.
                os.unlink(sock_path)

        sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        sock.bind(sock_path)
        sock.listen(1)
        return sock
    except OSError:
        return None


def main() -> int:
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication, QMessageBox

    from anna.ui.main_window import MainWindow

    # --- Предотвращение запуска второго экземпляра ---
    keep_socket = _create_single_instance_socket()
    if keep_socket is None:
        app = QApplication(sys.argv)
        app.setApplicationName("Anna Image Editor")
        msg = QMessageBox()
        msg.setIcon(QMessageBox.Information)
        msg.setWindowTitle("Anna Image Editor")
        msg.setText("Anna Image Editor уже запущена.\n"
                    "Пожалуйста, переключитесь на существующее окно.")
        msg.setStandardButtons(QMessageBox.Ok)
        msg.exec()
        return 0

    try:
        app = QApplication(sys.argv)
        app.setApplicationName("Anna Image Editor")
        win = MainWindow()
        win.show()
        # При старте сразу показать диалог «Новый документ» с пресетом А4.
        QTimer.singleShot(0, win.auto_show_new_document)
        return app.exec()
    finally:
        # Закрываем сокет при выходе: второй экземпляр сможет запуститься.
        try:
            keep_socket.close()
        except OSError:
            pass


if __name__ == "__main__":
    raise SystemExit(main())
