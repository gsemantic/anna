"""Отдельное окно с холстом — без панелей, оформление как в главном окне."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFileDialog, QMainWindow, QMessageBox

from ..images.document import ImageDocument
from ..images.io import file_dialog_filter, load_image, save_image
from .canvas import Canvas
from .themes import Theme


class ImageWindow(QMainWindow):
    """Окно с одним холстом; тема берётся из главного окна."""

    def __init__(
        self,
        doc: ImageDocument | None = None,
        theme: Theme | None = None,
        parent=None,
    ) -> None:
        # Топ-уровневое окно: без parent оно не прячется под главным при потере фокуса.
        # Ссылку держит MainWindow._image_windows, чтобы не было GC-удаления.
        super().__init__(parent, Qt.Window)
        self.setWindowTitle("Anna — изображение")
        self.resize(800, 600)
        self.doc = doc
        self.theme = theme

        self.canvas = Canvas(self.doc)
        self.setCentralWidget(self.canvas)

        self._build_menu()
        self.apply_theme(theme)
        if self.doc is not None:
            self.canvas._fit_to_view()

    def apply_theme(self, theme: Theme | None) -> None:
        """Применить оформление главного окна."""
        self.theme = theme
        if theme is not None:
            self.setStyleSheet(theme.qss())

    def _build_menu(self) -> None:
        file_menu = self.menuBar().addMenu("&Файл")
        file_menu.addAction("&Открыть...", self.open_file, "Ctrl+O")
        file_menu.addAction("&Сохранить", self.save_file, "Ctrl+S")
        file_menu.addAction("Сохранить как...", self.save_file_as, "Ctrl+Shift+S")
        file_menu.addSeparator()
        file_menu.addAction("&Закрыть", self.close, "Ctrl+W")

    # --- файлы ---
    def save_file(self) -> None:
        if self.doc and self.doc.path:
            save_image(self.doc.flattened(), self.doc.path)

    def save_file_as(self) -> None:
        if not self.doc:
            return
        path, _ = QFileDialog.getSaveFileName(
            self, "Сохранить как", "", file_dialog_filter()
        )
        if path:
            save_image(self.doc.flattened(), path)
            self.doc.path = path
            self.setWindowTitle(f"Anna — {path.rsplit('/', 1)[-1]}")

    def open_file(self) -> None:
        """Открыть файл: при уже открытом документе — новым слоем."""
        path, _ = QFileDialog.getOpenFileName(
            self, "Открыть", "", file_dialog_filter()
        )
        if not path:
            return
        try:
            img = load_image(path)
        except Exception as exc:
            QMessageBox.critical(self, "Ошибка", str(exc))
            return
        if self.doc is None:
            self.doc = ImageDocument.from_image(img, path)
            self.canvas.document = self.doc
            self.canvas._fit_to_view()
            self.setWindowTitle(f"Anna — {path.rsplit('/', 1)[-1]}")
        else:
            from ..images.document import Layer

            self.doc.add_layer(Layer(path.rsplit("/", 1)[-1], img.convert("RGBA")))
            self.canvas.refresh()