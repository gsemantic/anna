"""Smoke-проверка тем: переключение light/dark и достаточный контраст текста."""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def _luminance(hex_color: str) -> float:
    h = hex_color.lstrip("#")
    r, g, b = (int(h[i : i + 2], 16) / 255 for i in (0, 2, 4))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _contrast(a: str, b: str) -> float:
    def lum(h: str) -> float:
        h = h.lstrip("#")
        def ch(v: float) -> float:
            v /= 255
            return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
        r, g, b = (int(h[i : i + 2], 16) for i in (0, 2, 4))
        return 0.2126 * ch(r) + 0.7152 * ch(g) + 0.0722 * ch(b)
    la, lb = lum(a), lum(b)
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


def main() -> int:
    from PySide6.QtWidgets import QApplication

    app = QApplication(sys.argv)  # noqa: F841
    from anna.ui.themes import get_theme, theme_names, register_theme, Theme

    print("Темы:", theme_names())
    ok = True
    for name in ("light", "dark"):
        t = get_theme(name)
        c_text = _contrast(t.text, t.bg)
        c_title = _contrast(t.title_text, t.title_bar)
        print(f"  {name}: текст/фон={c_text:.1f} заголовок={c_title:.1f}")
        if c_text < 4.5 or c_title < 4.5:
            ok = False

    # расширение: регистрируем свою тему
    register_theme(Theme(name="custom", bg="#101820", surface="#1c2733",
                         text="#f0f0f0", title_bar="#1c2733", title_text="#f0f0f0",
                         workspace="#0a0f14", grid="#1a2530"))
    print("После регистрации:", theme_names())
    custom_ok = "custom" in theme_names()

    print("Контраст достаточный:", ok, "| Расширение тем:", custom_ok)
    return 0 if (ok and custom_ok) else 1


if __name__ == "__main__":
    raise SystemExit(main())