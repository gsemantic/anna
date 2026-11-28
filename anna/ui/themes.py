"""Темы оформления: стандартные тёмная и светлая + реестр для расширения."""

from __future__ import annotations

from dataclasses import dataclass, field


def _rgba(hex_color: str, alpha: float) -> str:
    """#rrggbb -> rgba(r, g, b, a) для QSS."""
    h = hex_color.lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    return f"rgba({r}, {g}, {b}, {alpha:.3f})"


@dataclass
class Theme:
    """Палитра и QSS-стили темы."""

    name: str
    # палитра
    bg: str = "#ffffff"
    surface: str = "#f5f5f5"
    surface_alt: str = "#e8e8e8"
    border: str = "#c0c0c0"
    text: str = "#101010"
    text_dim: str = "#505050"
    accent: str = "#3a6df0"
    accent_text: str = "#ffffff"
    danger: str = "#c0392b"
    workspace: str = "#d0d0d0"
    grid: str = "#c8c8c8"
    title_bar: str = "#e0e0e0"
    title_text: str = "#101010"
    # Непрозрачность тела дочерних окон: чуть меньше 1, чтобы при
    # перекрытии было видно нижележащее окно.
    body_opacity: float = 0.96

    def qss(self) -> str:
        """Сформировать QSS для темы."""
        return f"""
        QWidget {{ background: {self.bg}; color: {self.text}; }}
        QMainWindow, QDialog {{ background: {self.bg}; }}
        /* Фон самого окна прозрачный (рисуем только рамку), а тело имеет
           собственный фон и лёгкую прозрачность — при перекрытии видно
           нижележащее окно, но содержимое остаётся читаемым. */
        DockWindow {{ background: transparent; border: 1px solid {self.border}; border-radius: 8px; }}
        #dockBody {{ background: {self.surface}; }}
        QMenuBar {{ background: {self.surface_alt}; color: {self.text}; }}
        QMenuBar::item:selected {{ background: {self.accent}; color: {self.accent_text}; }}
        QMenu {{ background: {self.surface}; color: {self.text}; border: 1px solid {self.border}; }}
        QMenu::item:selected {{ background: {self.accent}; color: {self.accent_text}; }}
        QToolBar {{ background: {self.surface_alt}; border: none; }}
        QStatusBar {{ background: {self.surface_alt}; color: {self.text_dim}; }}
        QLabel {{ color: {self.text}; background: transparent; }}
        QLineEdit, QSpinBox, QComboBox, QTextEdit {{
            background: {self.surface};
            color: {self.text};
            border: 1px solid {self.border};
            border-radius: 4px;
            padding: 2px 4px;
        }}
        QPushButton {{
            background: {self.surface_alt};
            color: {self.text};
            border: 1px solid {self.border};
            border-radius: 4px;
            padding: 4px 8px;
        }}
        QPushButton:hover {{ background: {self.accent}; color: {self.accent_text}; }}
        QListWidget {{ background: {self.surface}; color: {self.text}; border: 1px solid {self.border}; }}
        #dockTitleBar {{ background: {self.title_bar}; }}
        #dockTitleLabel {{ color: {self.title_text}; font-weight: 600; }}
        #dockBtn, #dockBtnClose {{
            background: {self.surface_alt};
            color: {self.text};
            border: 1px solid {self.border};
            border-radius: 4px;
        }}
        #dockBtn:hover {{ background: {self.accent}; color: {self.accent_text}; }}
        #dockBtnClose:hover {{ background: {self.danger}; color: #ffffff; }}
        """


DARK = Theme(
    name="dark",
    bg="#1e1e1e",
    surface="#252526",
    surface_alt="#2d2d30",
    border="#3c3c3c",
    text="#e8e8e8",
    text_dim="#a0a0a0",
    accent="#3a6df0",
    accent_text="#ffffff",
    danger="#c0392b",
    workspace="#18181a",
    grid="#2a2a2e",
    title_bar="#4a4a50",
    title_text="#ffffff",
    body_opacity=0.96,
)

LIGHT = Theme(
    name="light",
    bg="#ffffff",
    surface="#f5f5f5",
    surface_alt="#e8e8e8",
    border="#c0c0c0",
    text="#101010",
    text_dim="#505050",
    accent="#3a6df0",
    accent_text="#ffffff",
    danger="#c0392b",
    workspace="#d0d0d0",
    grid="#c8c8c8",
    title_bar="#e0e0e0",
    title_text="#101010",
    body_opacity=0.96,
)


_registry: dict[str, Theme] = {t.name: t for t in (DARK, LIGHT)}


def register_theme(theme: Theme) -> None:
    """Добавить/переопределить тему (точка расширения)."""
    _registry[theme.name] = theme


def get_theme(name: str) -> Theme:
    return _registry.get(name, LIGHT)


def theme_names() -> list[str]:
    return list(_registry)