"""Фильтры и коррекции изображения (Phase 8)."""

from __future__ import annotations

from typing import Optional, Callable
import numpy as np
from PIL import Image, ImageFilter, ImageEnhance


# ---------------------------------------------------------------------------
# sRGB <-> linear RGB (perceptual linearisation, Photoshop-compatible)
# ---------------------------------------------------------------------------

# sRGB → XYZ (D65) — матрица IEC 61966-2-1
_SRGB_TO_XYZ = np.array([
    [0.4124564, 0.3575761, 0.1804375],
    [0.2126729, 0.7151522, 0.0721750],
    [0.0193339, 0.1191920, 0.9503041],
], dtype=np.float32)

_XYZ_TO_SRGB = np.linalg.inv(_SRGB_TO_XYZ)

# D65 illuminant white point (XYZ), normalized Y=1
_D65_X = 0.950489
_D65_Y = 1.0
_D65_Z = 1.088840

_EPS = 0.008856  # CIE LAB epsilon
_KAPPA = 903.3   # CIE LAB kappa (116*...)


def _srgb_to_linear(c: np.ndarray) -> np.ndarray:
    """sRGB → linear-light RGB (IEC 61966-2-1)."""
    mask = c <= 0.04045
    out = np.empty_like(c)
    out[mask] = c[mask] / 12.92
    out[~mask] = ((c[~mask] + 0.055) / 1.055) ** 2.4
    return out


def _linear_to_srgb(c: np.ndarray) -> np.ndarray:
    """linear-light RGB → sRGB (IEC 61966-2-1)."""
    mask = c <= 0.0031308
    out = np.empty_like(c)
    out[mask] = c[mask] * 12.92
    out[~mask] = 1.055 * (c[~mask] ** (1.0 / 2.4)) - 0.055
    return out


# ---------------------------------------------------------------------------
# CIE XYZ  <->  CIELAB  <->  LCH(ab)  — Photoshop-compatible
# ---------------------------------------------------------------------------

def _xyz_to_lab(xyz: np.ndarray) -> np.ndarray:
    """XYZ (D65, Y normalized 0..1) → CIELAB."""
    x, y, z = xyz[..., 0], xyz[..., 1], xyz[..., 2]
    # нормализация на белую точку
    fx = x / _D65_X
    fy = y / _D65_Y
    fz = z / _D65_Z

    def f(t):
        mask = t > _EPS
        out = np.empty_like(t)
        out[mask] = np.cbrt(t[mask])
        out[~mask] = (_KAPPA * t[~mask] + 16.0) / 116.0
        return out

    fx, fy, fz = f(fx), f(fy), f(fz)
    L = 116.0 * fy - 16.0
    a = 500.0 * (fx - fy)
    b = 200.0 * (fy - fz)
    return np.stack([L, a, b], axis=-1)


def _lab_to_xyz(lab: np.ndarray) -> np.ndarray:
    """CIELAB → XYZ (D65, Y 0..1)."""
    L, a_star, b_star = lab[..., 0], lab[..., 1], lab[..., 2]
    fy = (L + 16.0) / 116.0
    fx = a_star / 500.0 + fy
    fz = fy - b_star / 200.0

    def f_inv(t):
        mask = t > _EPS ** (1.0 / 3.0)
        out = np.empty_like(t)
        out[mask] = t[mask] ** 3.0
        out[~mask] = (116.0 * t[~mask] - 16.0) / _KAPPA
        return out

    x = _D65_X * f_inv(fx)
    y = _D65_Y * f_inv(fy)
    z = _D65_Z * f_inv(fz)
    return np.stack([x, y, z], axis=-1)


def _lab_to_lch(lab: np.ndarray) -> np.ndarray:
    """CIELAB → LCH(ab)."""
    L, a, b = lab[..., 0], lab[..., 1], lab[..., 2]
    C = np.sqrt(a * a + b * b)
    h = np.degrees(np.arctan2(b, a)) % 360.0
    return np.stack([L, C, h], axis=-1)


def _lch_to_lab(lch: np.ndarray) -> np.ndarray:
    """LCH(ab) → CIELAB."""
    L, C, h = lch[..., 0], lch[..., 1], lch[..., 2]
    h_rad = np.radians(h)
    a = C * np.cos(h_rad)
    b = C * np.sin(h_rad)
    return np.stack([L, a, b], axis=-1)


def _srgb_to_lch(rgb: np.ndarray) -> np.ndarray:
    """sRGB (0..1) → LCH(ab) — полный путь."""
    linear = _srgb_to_linear(rgb)
    xyz = linear @ _SRGB_TO_XYZ.T
    lab = _xyz_to_lab(xyz)
    return _lab_to_lch(lab)


def _lch_to_srgb(lch: np.ndarray) -> np.ndarray:
    """LCH(ab) → sRGB (0..1) — полный путь."""
    lab = _lch_to_lab(lch)
    xyz = _lab_to_xyz(lab)
    linear = xyz @ _XYZ_TO_SRGB.T
    return _linear_to_srgb(np.clip(linear, 0.0, 1.0))


# ---------------------------------------------------------------------------
# Brightness / Contrast — Photoshop-style (S-curve, offset)
# ---------------------------------------------------------------------------

def brightness_contrast(img: Image.Image, brightness: float = 0.0,
                        contrast: float = 0.0) -> Image.Image:
    """Яркость (offset) / контраст (S-кривая) в linear-light.

    * brightness — аддитивный сдвиг в linear-light: -1..1 → -255..255
    * contrast   — S-кривая: -1..1, где 0 = нет эффекта,
      tan() вокруг 0.5 в linear-light (Photoshop-совместимо).
    """
    if brightness == 0.0 and contrast == 0.0:
        return img if img.mode == "RGBA" else img.convert("RGBA")

    arr = np.array(img, dtype=np.float32) / 255.0
    alpha = arr[:, :, 3:4] if arr.shape[2] == 4 else None
    linear = _srgb_to_linear(arr[:, :, :3])

    # Brightness (аддитивный сдвиг, как в Photoshop)
    if brightness != 0.0:
        linear = linear + brightness

    # Contrast (S-curve around 0.5, as in PS "legacy")
    if contrast != 0.0:
        slope = np.tan((contrast + 1.0) * np.pi / 4.0)
        linear = (linear - 0.5) * slope + 0.5

    linear = np.clip(linear, 0.0, 1.0, dtype=np.float32)
    srgb = _linear_to_srgb(linear)
    srgb = np.clip(srgb, 0.0, 1.0)

    if alpha is not None:
        srgb = np.concatenate([srgb, alpha], axis=2)
    return Image.fromarray((srgb * 255).astype(np.uint8), mode=img.mode)


# ---------------------------------------------------------------------------
# Hue / Saturation — через LCH(ab) (перцептуально-равномерное)
# ---------------------------------------------------------------------------

def hue_saturation(img: Image.Image, hue_shift: float = 0.0,
                   saturation: float = 0.0, lightness: float = 0.0
                   ) -> Image.Image:
    """Оттенок / насыщенность / лёгкость через LCH(ab).

    Photoshop-совместимая LCH-коррекция:
      * hue_shift   — сдвиг оттенка в градусах (-180..180)
      * saturation  — масштаб Chroma C: -1 = -100%, 0 = нет, 1 = +100%
      * lightness   — сдвиг L*: -1 = -100, 0 = нет, 1 = +100

    Путь: sRGB → linear RGB → XYZ → CIELAB → LCH → коррекция → обратно.
    """
    if hue_shift == 0.0 and saturation == 0.0 and lightness == 0.0:
        return img if img.mode == "RGBA" else img.convert("RGBA")

    arr = np.array(img, dtype=np.float32) / 255.0
    alpha = arr[:, :, 3:4] if arr.shape[2] == 4 else None
    rgb = arr[:, :, :3]

    lch = _srgb_to_lch(rgb)

    # Hue shift — поворот тонального угла
    if hue_shift != 0.0:
        lch[:, :, 2] = (lch[:, :, 2] + hue_shift) % 360.0

    # Saturation — масштаб Chroma
    #   -1.0 → C' = 0 (greyscale, как в PS)
    #    0.0 → C' = C (нет эффекта)
    #    1.0 → C' = C * 2
    if saturation != 0.0:
        scale = 1.0 + saturation  # -1 → 0, 0 → 1, 1 → 2
        lch[:, :, 1] = lch[:, :, 1] * max(scale, 0.0)

    # Lightness — аддитивный сдвиг L*
    #   -1.0 → L' = L - 100
    #    0.0 → L' = L (нет эффекта)
    #    1.0 → L' = L + 100
    if lightness != 0.0:
        lch[:, :, 0] = lch[:, :, 0] + lightness * 100.0

    # Clip L* (0..100), C (≥0), h (0..360 уже)
    lch[:, :, 0] = np.clip(lch[:, :, 0], 0.0, 100.0)
    lch[:, :, 1] = np.clip(lch[:, :, 1], 0.0, None)

    srgb = _lch_to_srgb(lch)
    srgb = np.clip(srgb, 0.0, 1.0)

    if alpha is not None:
        srgb = np.concatenate([srgb, alpha], axis=2)
    return Image.fromarray((srgb * 255).astype(np.uint8), mode=img.mode)


# ---------------------------------------------------------------------------
# Levels — гистограммное растяжение (Photoshop-style)
# ---------------------------------------------------------------------------

def levels(img: Image.Image,
           in_black: float = 0.0, in_white: float = 1.0,
           gamma: float = 1.0,
           out_black: float = 0.0, out_white: float = 1.0) -> Image.Image:
    """Коррекция уровней (гистограммное растяжение), как в Photoshop.

    Параметры в диапазоне 0..1 (пиксельные значения 0..255 нормированные).
      * in_black  — входной уровень чёрного (все пиксели ≤ него → 0)
      * in_white  — входной уровень белого (все пиксели ≥ него → 1)
      * gamma     — кривая средних тонов (1.0 = линейно; <1.0 светлеет; >1.0 темнеет)
      * out_black — выходной уровень чёрного
      * out_white — выходной уровень белого

    Формула (на каждый канал RGB, в гамма-корректированном sRGB):
      1. in_clipped = clamp((v - in_black) / (in_white - in_black), 0, 1)
      2. in_gamma   = in_clipped ** (1 / gamma)   # gamma-gamma (PS convention)
      3. v_out      = out_black + in_gamma * (out_white - out_black)

    Если in_white == in_black — early-exit (нет эффекта).
    """
    if in_white <= in_black or abs(in_white - in_black) < 1e-7:
        return img if img.mode == "RGBA" else img.convert("RGBA")

    arr = np.array(img, dtype=np.float32) / 255.0
    alpha = arr[:, :, 3:4] if arr.shape[2] == 4 else None
    rgb = arr[:, :, :3]

    # 1. Clamp input range
    rgb = np.clip((rgb - in_black) / (in_white - in_black), 0.0, 1.0)

    # 2. Gamma
    if gamma != 1.0:
        rgb = rgb ** (1.0 / gamma)

    # 3. Output range
    rgb = out_black + rgb * (out_white - out_black)
    rgb = np.clip(rgb, 0.0, 1.0)

    if alpha is not None:
        rgb = np.concatenate([rgb, alpha], axis=2)
    return Image.fromarray((rgb * 255).astype(np.uint8), mode=img.mode)


# ---------------------------------------------------------------------------
# Curves — Photoshop-style (монотонный кубический сплайн, LUT, linear-light)
# ---------------------------------------------------------------------------

# Дефолтные узлы (Photoshop "Auto" / линейная кривая)
_DEFAULT_CURVE_POINTS: list[tuple[float, float]] = [
    (0.0, 0.0), (64.0, 64.0), (128.0, 128.0), (192.0, 192.0), (255.0, 255.0),
]


def _pchip_monotone(x, y) -> Callable[[float], float]:
    """Кусочно-кубический монотонный сплайн (Fritsch–Carlson, 1980).

    Возвращает функцию f(t) для t в [x[0], x[-1]]. Гарантирует, что f
    монотонна там же, где монотонны данные (нет «горбов» между узлами).

    Алгоритм:
      1. h_i = x_{i+1} - x_i
      2. sec_i = (y_{i+1} - y_i) / h_i
      3. m_i — наклоны в узлах: tridiagonal solve (Fritsch–Carlson):
            2*m_i + m_{i+1} = 3*sec_i  (для i=0)
            m_{i-1} + 4*m_i + m_{i+1} = 8*sec_i  (внутри)
            m_{i-1} + 2*m_i = 3*sec_{i-1}  (для i=n-1)
         с последующим «прищипыванием» (clamp) наклона к ±3/2*sec,
         если знак наклона не совпадает с sec или |m| > 3|sec|.
      4. Кубический Эрмит на каждом сегменте:
            f(t) = h00(s)*y_i + h10(s)*h_i*m_i + h01(s)*y_{i+1} + h11(s)*h_i*m_{i+1}
            s = (t - x_i) / h_i
    """
    import numpy as _np

    xs = _np.asarray(x, dtype=_np.float64)
    ys = _np.asarray(y, dtype=_np.float64)
    n = xs.size
    if n < 2:
        raise ValueError("Need at least 2 points for spline")
    if n == 2:
        # Линейный fallback — производные = secants
        m0 = (ys[1] - ys[0]) / (xs[1] - xs[0])
        m1 = m0

        def f_lin(t):
            tt = _np.asarray(t, dtype=_np.float64)
            out = ys[0] + (tt - xs[0]) * m0
            return float(out) if out.ndim == 0 else out

        return f_lin

    h = _np.diff(xs)
    sec = _np.diff(ys) / h

    # Tridiagonal solve для наклонов m_i (Fritsch–Carlson, 1980).
    # Граничные узлы:
    #   i=0:        2*m0 + m1 = 3*sec0
    #   i=n-1:      m_{n-2} + 2*m_{n-1} = 3*sec_{n-2}
    # Внутренние (i=1..n-2):
    #   h_{i-1}*m_{i-1} + 2*(h_{i-1}+h_i)*m_i + h_i*m_{i+1}
    #     = 3*(h_{i-1}*sec_i + h_i*sec_{i-1})
    A = _np.zeros((n, n), dtype=_np.float64)
    b = _np.zeros(n, dtype=_np.float64)
    A[0, 0] = 2.0
    A[0, 1] = 1.0
    b[0] = 3.0 * sec[0]
    for i in range(1, n - 1):
        A[i, i - 1] = h[i - 1]
        A[i, i] = 2.0 * (h[i - 1] + h[i])
        A[i, i + 1] = h[i]
        b[i] = 3.0 * (h[i - 1] * sec[i] + h[i] * sec[i - 1])
    A[n - 1, n - 2] = 1.0
    A[n - 1, n - 1] = 2.0
    b[n - 1] = 3.0 * sec[n - 2]
    m = _np.linalg.solve(A, b)

    # Fritsch–Carlson «прищипывание» (clamp) наклонов.
    for i in range(n - 1):
        if sec[i] == 0.0:
            m[i] = 0.0
            m[i + 1] = 0.0
        elif (_np.sign(m[i]) != _np.sign(sec[i])) or (_np.sign(m[i + 1]) != _np.sign(sec[i])):
            # оба наклона к нулю
            m[i] = 0.0
            m[i + 1] = 0.0
        elif (m[i] > 0 and (m[i] > 3.0 * sec[i] or m[i] < -3.0 * sec[i])) or \
             (m[i] < 0 and (m[i] < 3.0 * sec[i] or m[i] > -3.0 * sec[i])):
            # оба наклона к ±3/2*sec
            tau = 1.5 * sec[i]
            m[i] = _np.sign(m[i]) * min(abs(m[i]), abs(tau))
            m[i + 1] = _np.sign(m[i + 1]) * min(abs(m[i + 1]), abs(tau))

    # Кубический Эрмит на каждом сегменте.
    def _hermite(t):
        tt = _np.asarray(t, dtype=_np.float64)
        scalar = tt.ndim == 0
        tt = _np.atleast_1d(tt)
        # Ограничиваем t в [x[0], x[-1]] (Photoshop: за краями — экстраполяция линейно по крайнему secant)
        tt_clamped = _np.clip(tt, xs[0], xs[-1])
        # Находим сегмент для каждого t через searchsorted.
        idx = _np.searchsorted(xs, tt_clamped, side="right") - 1
        idx = _np.clip(idx, 0, n - 2)
        x0 = xs[idx]
        x1 = xs[idx + 1]
        y0 = ys[idx]
        y1 = ys[idx + 1]
        m0 = m[idx]
        m1 = m[idx + 1]
        h_seg = x1 - x0
        s = (tt_clamped - x0) / h_seg
        s2 = s * s
        s3 = s2 * s
        # Базисные функции Эрмита
        h00 = 2.0 * s3 - 3.0 * s2 + 1.0
        h10 = s3 - 2.0 * s2 + s
        h01 = -2.0 * s3 + 3.0 * s2
        h11 = s3 - s2
        out = h00 * y0 + h10 * h_seg * m0 + h01 * y1 + h11 * h_seg * m1
        if scalar:
            return float(out[0])
        return out

    return _hermite


def _scipy_spline(x, y) -> Callable[[float], float]:
    """Сплайн через scipy (если установлен). Pchip → CubicSpline → make_interp_spline."""
    try:
        from scipy.interpolate import PchipInterpolator  # type: ignore
        interp = PchipInterpolator(x, y)
        return lambda t: float(interp(t)) if hasattr(t, "__float__") else interp(t)
    except Exception:
        pass
    try:
        from scipy.interpolate import CubicSpline  # type: ignore
        interp = CubicSpline(x, y)
        return lambda t: float(interp(t)) if hasattr(t, "__float__") else interp(t)
    except Exception:
        pass
    try:
        from scipy.interpolate import make_interp_spline  # type: ignore
        interp = make_interp_spline(x, y, k=3)
        return lambda t: float(interp(t)) if hasattr(t, "__float__") else interp(t)
    except Exception:
        pass
    # fallback — собственный PCHIP
    return _pchip_monotone(x, y)


def _build_curve_lut(points: list[tuple[float, float]]) -> np.ndarray:
    """Предвычислить 1D LUT (256 байт) по точкам кривой.

    points: список (x, y) в пиксельных значениях 0..255.
    Возвращает np.ndarray uint8 длины 256.
    """
    if not points:
        return np.arange(256, dtype=np.uint8)
    # Сортируем по x и удаляем дубликаты по x (последний побеждает).
    pts = sorted(points, key=lambda p: p[0])
    dedup: list[tuple[float, float]] = []
    for x, y in pts:
        if dedup and abs(dedup[-1][0] - x) < 1e-9:
            dedup[-1] = (x, y)
        else:
            dedup.append((x, y))
    if len(dedup) < 2:
        # вырожденный случай — плоская кривая
        return np.full(256, max(0, min(255, int(round(dedup[0][1])))), dtype=np.uint8)
    xs = np.array([p[0] for p in dedup], dtype=np.float64)
    ys = np.array([p[1] for p in dedup], dtype=np.float64)
    # Зажимаем x в [0, 255] и расширяем границами, если нужно.
    if xs[0] > 0.0:
        xs = np.concatenate(([0.0], xs))
        ys = np.concatenate(([ys[0]], ys))
    if xs[-1] < 255.0:
        xs = np.concatenate((xs, [255.0]))
        ys = np.concatenate((ys, [ys[-1]]))
    # Строим сплайн.
    spline = _scipy_spline(xs, ys)
    grid = np.arange(256, dtype=np.float64)
    lut = spline(grid)
    lut = np.clip(lut, 0.0, 255.0)
    return np.round(lut).astype(np.uint8)


def curves(img: Image.Image,
           points: list[tuple[float, float]] | None = None,
           mode: str = "rgb") -> Image.Image:
    """Кривые (Photoshop-style) — произвольная передаточная функция.

    Параметры:
      points — список пар (input, output) в пиксельных значениях 0..255.
               По умолчанию — линейная кривая (5 узлов).
      mode   — "rgb"  : применяется к 3 каналам вместе (тон/контраст).
               "luma" : только яркость, цветовой сдвиг = разница до/после.

    Алгоритм:
      1. sRGB → linear (perceptual linearisation).
      2. Предвычисляем 1D LUT (256 байт) по точкам кривой.
      3. Применяем LUT к каждому каналу (rgb) или к L (luma).
      4. linear → sRGB, alpha не трогаем.
    """
    if points is None:
        points = list(_DEFAULT_CURVE_POINTS)

    # Identity-early-exit: если кривая строго линейна (0,0)-(255,255) — без изменений.
    if (len(points) == 2 and abs(points[0][0]) < 1e-9 and abs(points[0][1]) < 1e-9
            and abs(points[1][0] - 255.0) < 1e-9 and abs(points[1][1] - 255.0) < 1e-9):
        return img if img.mode == "RGBA" else img.convert("RGBA")

    arr = np.array(img, dtype=np.float32) / 255.0
    alpha = arr[:, :, 3:4] if arr.shape[2] == 4 else None
    rgb = arr[:, :, :3]

    linear = _srgb_to_linear(rgb)
    lut = _build_curve_lut(points)  # uint8[256]

    if mode == "luma":
        # Luma = Rec.709: 0.2126 R + 0.7152 G + 0.0722 B (на linear-light).
        luma = (0.2126 * linear[:, :, 0] + 0.7152 * linear[:, :, 1] + 0.0722 * linear[:, :, 2])
        # LUT в sRGB-пространстве (как в Photoshop: кривая рисуется в sRGB).
        luma_srgb = _linear_to_srgb(np.clip(luma, 0.0, 1.0))
        luma_idx = np.clip(np.round(luma_srgb * 255.0), 0, 255).astype(np.uint8)
        luma_new_srgb = lut[luma_idx].astype(np.float32) / 255.0
        luma_new = _srgb_to_linear(np.clip(luma_new_srgb, 0.0, 1.0))
        # Сдвиг цвета: пропорционально текущему каналу (Photoshop-канонический приём).
        # Если luma≈0 — оставляем канал как есть (избегаем деления на ноль).
        safe_luma = np.maximum(luma, 1e-6)
        scale = luma_new / safe_luma
        linear_new = linear * scale[:, :, None]
        linear_new = np.clip(linear_new, 0.0, 1.0)
        srgb = _linear_to_srgb(linear_new)
    else:
        # mode == "rgb": LUT применяется в linear-light (Photoshop-совместимо).
        # 1. linear → sRGB (для индексации LUT)
        # 2. применяем LUT
        # 3. sRGB → linear обратно
        srgb_idx = _linear_to_srgb(np.clip(linear, 0.0, 1.0))
        idx = np.clip(np.round(srgb_idx * 255.0), 0, 255).astype(np.uint8)
        srgb_new = lut[idx].astype(np.float32) / 255.0
        linear_new = _srgb_to_linear(np.clip(srgb_new, 0.0, 1.0))
        srgb = _linear_to_srgb(np.clip(linear_new, 0.0, 1.0))

    srgb = np.clip(srgb, 0.0, 1.0)
    if alpha is not None:
        srgb = np.concatenate([srgb, alpha], axis=2)
    return Image.fromarray((srgb * 255).astype(np.uint8), mode=img.mode)


# ---------------------------------------------------------------------------
# Simple filters (unchanged)
# ---------------------------------------------------------------------------

FILTERS = {
    "blur": lambda img, r=2.0: img.filter(ImageFilter.GaussianBlur(radius=r)),
    "sharpen": lambda img: img.filter(ImageFilter.SHARPEN),
    "edge_enhance": lambda img: img.filter(ImageFilter.EDGE_ENHANCE),
    "emboss": lambda img: img.filter(ImageFilter.EMBOSS),
    "contour": lambda img: img.filter(ImageFilter.CONTOUR),
    "smooth": lambda img: img.filter(ImageFilter.SMOOTH),
    "noise": None,
}


def apply_filter(img: Image.Image, name: str, **kwargs) -> Image.Image:
    img = img.convert("RGBA")
    if name == "blur":
        r = float(kwargs.get("radius", 2.0))
        return img.filter(ImageFilter.GaussianBlur(radius=r))
    if name == "sharpen":
        return img.filter(ImageFilter.SHARPEN)
    if name == "edge_enhance":
        return img.filter(ImageFilter.EDGE_ENHANCE)
    if name == "emboss":
        return img.filter(ImageFilter.EMBOSS)
    if name == "contour":
        return img.filter(ImageFilter.CONTOUR)
    if name == "smooth":
        return img.filter(ImageFilter.SMOOTH)
    if name == "noise":
        import random
        out = img.copy()
        px = out.load()
        w, h = out.size
        amt = float(kwargs.get("amount", 20.0))
        for x in range(w):
            for y in range(h):
                r, g, b, a = px[x, y]
                n = random.randint(-int(amt), int(amt))
                px[x, y] = (max(0, min(255, r + n)), max(0, min(255, g + n)), max(0, min(255, b + n)), a)
        return out
    raise ValueError("Unknown filter: %s" % name)


def apply_to_layer(layer, name: str, **kwargs):
    if getattr(layer, "kind", "raster") != "raster" or layer.image is None:
        return False
    layer.image = apply_filter(layer.image, name, **kwargs)
    return True


# ---------------------------------------------------------------------------
# Combined adjust (backward-compatible)
# ---------------------------------------------------------------------------

def adjust(img: Image.Image, brightness=0.0, contrast=0.0,
           saturation=0.0, hue=0.0) -> Image.Image:
    """Комбинированная коррекция — обратно-совместимая обёртка.

    Значения (отличаются от старой версии!):
      brightness  -1..1, 0 = без изменений (было множитель 1.0)
      contrast    -1..1, 0 = без изменений (было множитель 1.0)
      saturation  -1..1, 0 = без изменений (было множитель 1.0)
      hue         -180..180, 0 = без изменений (градусы)
    """
    if brightness == 0.0 and contrast == 0.0 and saturation == 0.0 and hue == 0.0:
        return img.convert("RGBA") if img.mode != "RGBA" else img.copy()
    img = img.convert("RGBA")
    img = brightness_contrast(img, brightness, contrast)
    if saturation != 0.0 or hue != 0.0:
        img = hue_saturation(img, hue_shift=hue, saturation=saturation)
    return img


FILTER_NAMES = list(FILTERS.keys())


def adjust_layer(layer, **kwargs):
    if getattr(layer, "kind", "raster") != "raster" or layer.image is None:
        return False
    layer.image = adjust(layer.image, **kwargs)
    return True