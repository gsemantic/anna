"""Дочернее окно с заголовком, кнопками управления, перемещением и масштабированием."""

from __future__ import annotations

from PySide6.QtCore import QEvent, QPoint, QRect, QSize, Qt, Signal
from PySide6.QtWidgets import (
    QGraphicsOpacityEffect,
    QHBoxLayout,
    QLabel,
    QMdiArea,
    QMdiSubWindow,
    QPushButton,
    QWidget,
)

from ..utils.logger import ui_event


class _ResizeGrip(QWidget):
    """Уголок изменения размера, меняющий размер именно DockWindow."""

    def __init__(self, target: "DockWindow") -> None:
        super().__init__(target)
        self.target = target
        self.setFixedSize(18, 18)
        self.setCursor(Qt.SizeFDiagCursor)
        self._origin: QPoint | None = None
        self._start_rect: QRect | None = None

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.LeftButton:
            self._origin = event.globalPosition().toPoint()
            self._start_rect = self.target.geometry()
            event.accept()

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._origin is not None and self._start_rect is not None:
            delta = event.globalPosition().toPoint() - self._origin
            r = QRect(self._start_rect)
            r.setWidth(max(self.target.MIN_W, self._start_rect.width() + delta.x()))
            r.setHeight(max(self.target.MIN_H, self._start_rect.height() + delta.y()))
            self.target.setGeometry(self.target._clamp_rect(r))
            event.accept()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        self._origin = None
        self._start_rect = None


class DockWindow(QMdiSubWindow):
    """Плавающее дочернее окно внутри QMdiArea (рабочей области)."""

    TITLE_H = 32
    MIN_W = 260
    MIN_H = 200
    BORDER = 5  # толщина зоны захвата границы

    visibilityChanged = Signal(bool)

    def __init__(self, key: str, title: str, child: QWidget) -> None:
        super().__init__()
        self.key = key
        self.setProperty("title", title)
        self._drag_offset: QPoint | None = None
        self._resize_mode: str | None = None
        self._resize_start: QPoint | None = None
        self._resize_rect: QRect | None = None
        self._user_visible = True
        self._cursor_saved: dict[QWidget, object] = {}
        self._cursor_tracked: set[QWidget] = set()
        self._base_cursor = Qt.ArrowCursor
        # Функция примагничивания позиции (задаёт DockManager).
        self.snap_func = None
        self.setWindowFlags(Qt.FramelessWindowHint)
        self.setMinimumSize(QSize(self.MIN_W, self.MIN_H))
        self.resize(380, 320)
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setMouseTracking(True)

        # --- заголовок с кнопками управления ---
        self.title_bar = QWidget(self)
        self.title_bar.setFixedHeight(self.TITLE_H)
        self.title_bar.setObjectName("dockTitleBar")

        lbl = QLabel(title, self.title_bar)
        lbl.setObjectName("dockTitleLabel")
        lbl.setAlignment(Qt.AlignCenter)

        self.btn_min = QPushButton("─", self.title_bar)
        self.btn_min.setObjectName("dockBtn")
        self.btn_min.setFixedSize(24, 20)
        self.btn_min.setToolTip("Свернуть")
        self.btn_min.clicked.connect(self.toggle_minimize)

        self.btn_close = QPushButton("✕", self.title_bar)
        self.btn_close.setObjectName("dockBtnClose")
        self.btn_close.setFixedSize(24, 20)
        self.btn_close.setToolTip("Закрыть")
        self.btn_close.clicked.connect(self.close_by_user)

        tb = QHBoxLayout(self.title_bar)
        tb.setContentsMargins(6, 2, 4, 2)
        tb.setSpacing(4)
        tb.addWidget(lbl, 1)
        tb.addWidget(self.btn_min)
        tb.addWidget(self.btn_close)

        self.body = child
        self.body.setObjectName("dockBody")
        # Без этого атрибута QSS-фон для QWidget не рисуется, и тело
        # «проваливается» до цвета рабочей области — окно кажется пустым.
        self.body.setAttribute(Qt.WA_StyledBackground, True)
        # Тело окна чуть прозрачное: при перекрытии видно нижележащее окно.
        self._body_effect = QGraphicsOpacityEffect(self.body)
        self._body_effect.setOpacity(0.92)
        self.body.setGraphicsEffect(self._body_effect)

        # QMdiSubWindow уже имеет собственный layout (с нулевыми полями) —
        # используем его, чтобы не плодить вложенные контейнеры.
        lay = self.layout()
        # Поля равны зоне захвата: границы окна не перекрыты дочерними
        # виджетами, поэтому курсор изменения размера виден и работает.
        lay.setContentsMargins(self.BORDER, self.BORDER, self.BORDER, self.BORDER)
        lay.setSpacing(0)
        lay.addWidget(self.title_bar)
        lay.addWidget(self.body, 1)

        self.grip = _ResizeGrip(self)
        self.grip.raise_()
        self.setCursor(Qt.ArrowCursor)
        self._install_cursor_tracking()

    # --- ограничение положения окна ---
    def _clamp_rect(self, rect: QRect) -> QRect:
        """Не дать окну уйти за пределы рабочей области (заголовок всегда виден)."""
        parent = self.parentWidget()
        if parent is None:
            return rect
        pw, ph = parent.width(), parent.height()
        # Пока рабочая область не разложена (старт приложения, загрузка
        # профиля), её размер ещё не соответствует реальному. Ограничивать
        # геометрию в этот момент нельзя — иначе сохранённые позиции окон
        # схлопывались бы в левый верхний угол.
        if pw <= 0 or ph <= 0 or not parent.isVisible():
            return rect
        w = min(max(rect.width(), self.MIN_W), pw)
        h = min(max(rect.height(), self.MIN_H), ph)
        x = min(max(rect.x(), 0), max(0, pw - w))
        y = min(max(rect.y(), 0), max(0, ph - h))
        return QRect(x, y, w, h)

    def _apply_clamp(self) -> None:
        clamped = self._clamp_rect(self.geometry())
        if clamped != self.geometry():
            self.setGeometry(clamped)

    def _activate(self) -> None:
        """Сделать окно активным в MDI-области (без raise_(), чтобы не
        снимать фокус с дочерних виджетов во время клика)."""
        area = self.mdiArea()
        if area is not None:
            if area.activeSubWindow() is not self:
                ui_event("dock.activate", key=self.key, from_active=area.activeSubWindow() is not None)
                area.setActiveSubWindow(self)
            else:
                # Активным окно уже является (например, клик по заголовку
                # после клика по телу): сам QMdiSubWindow не делает его
                # topmost. Поднимаем только в рамках MDI-стека — это не
                # трогает топ-уровень главного/документного/тул-окон и
                # не отбирает у них активацию.
                ui_event("dock.raise", key=self.key)
                self.raise_()

    # --- масштабирование: уголок всегда в правом нижнем углу ---
    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._place_grip()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._user_visible = True
        # Дети могли появиться после конструктора — подхватываем их.
        self._install_cursor_tracking()
        self._apply_clamp()
        self._place_grip()
        self.visibilityChanged.emit(True)

    def hideEvent(self, event) -> None:  # noqa: N802
        super().hideEvent(event)
        self.visibilityChanged.emit(False)

    def close_by_user(self) -> None:
        """Закрытие по кнопке: запоминаем, что окно скрыл сам пользователь."""
        self._user_visible = False
        self.hide()

    def set_user_visible(self, visible: bool) -> None:
        """Показ/скрытие по действию пользователя (меню, менеджер окон)."""
        self._user_visible = visible
        self.setVisible(visible)

    def _place_grip(self) -> None:
        self.grip.move(
            self.width() - self.grip.width() - 1,
            self.height() - self.grip.height() - 1,
        )
        self.grip.raise_()

    def set_body_opacity(self, value: float) -> None:
        """Задать прозрачность тела окна (0.3…1.0)."""
        self._body_effect.setOpacity(max(0.3, min(1.0, float(value))))

    # --- сворачивание ---
    def toggle_minimize(self) -> None:
        # Внутри MDI-области сворачиванием управляет сама QMdiArea.
        if self.isMinimized():
            self.showNormal()
        else:
            self.showMinimized()

    # --- определение зоны захвата границы ---
    # Граница — только полосы по краям, НЕ заголовок: клик по заголовку
    # всегда начинает перетаскивание, а не ресайз. Зоны лежат в полях
    # layout (BORDER px вокруг тела), поэтому контент панелей никогда не
    # попадает в зону ресайза.
    def _hit_border(self, pos: QPoint) -> str | None:
        """Режим ресайза для точки в системе DockWindow.

        Точки в заголовке и теле (body) — не зона ресайза: в теле клики
        доходят до контента панелей, а курсор — обычная стрелка. Зона
        ресайза — только полосы BORDER px вокруг тела (полями layout).
        """
        if self._in_title(pos):
            return None
        body_geo = self.body.geometry()
        if body_geo.contains(pos):
            return None
        b = self.BORDER
        w, h = self.width(), self.height()
        parts: list[str] = []
        if pos.x() <= b:
            parts.append("left")
        elif pos.x() >= w - b:
            parts.append("right")
        if pos.y() <= b:
            parts.append("top")
        elif pos.y() >= h - b:
            parts.append("bottom")
        return "+".join(parts) if parts else None

    def _in_title(self, pos: QPoint) -> bool:
        return self.title_bar.geometry().contains(pos)

    # Заголовок — зона перетаскивания. Полосы по краям (BORDER px) — зона
    # ресайза. Остальная площадь (включая тело) — обычное окно: курсор стрелка,
    # клики доходят до контента.

    @staticmethod
    def _cursor_for(mode: str | None) -> Qt.CursorShape:
        if not mode:
            return Qt.ArrowCursor
        left, right = "left" in mode, "right" in mode
        top, bottom = "top" in mode, "bottom" in mode
        if (left and top) or (right and bottom):
            return Qt.SizeFDiagCursor
        if (right and top) or (left and bottom):
            return Qt.SizeBDiagCursor
        if left or right:
            return Qt.SizeHorCursor
        if top or bottom:
            return Qt.SizeVerCursor
        return Qt.ArrowCursor

    def _update_cursor(self, pos: QPoint) -> None:
        self._apply_cursor_to(self, self._hit_border(pos))

    def _install_cursor_tracking(self) -> None:
        """Следить за мышью и на дочерних виджетах.

        Курсор, выставленный на DockWindow, наследуется детьми, но их
        mouseMoveEvent до окна не доходит — без фильтра курсор ресайза
        «залипал» бы на всей площади окна.
        """
        for w in [self, *self.findChildren(QWidget)]:
            if w in self._cursor_tracked:
                continue
            if w is self.grip:
                # У уголка свой постоянный курсор — не перебиваем его.
                continue
            self._cursor_tracked.add(w)
            w.setMouseTracking(True)
            w.installEventFilter(self)

    def eventFilter(self, obj, event) -> bool:  # noqa: N802
        # QLayoutItem (spacer items и т.п.) тоже приходят в фильтр —
        # они не имеют .type(); отфильтровываем ДО обращения к event.type().
        if not isinstance(obj, QWidget):
            return super().eventFilter(obj, event)
        etype = event.type()
        if etype == QEvent.MouseButtonPress:
            # Клик по содержимому тоже активирует окно: иначе активное окно
            # оставалось под соседним, хотя работают именно с ним.
            self._activate()
        if etype in (QEvent.MouseMove, QEvent.Enter):
            if self._resize_mode is None and self._drag_offset is None:
                try:
                    pos = obj.mapTo(self, event.position().toPoint())
                except AttributeError:
                    pos = None
                if pos is not None:
                    self._apply_cursor_to(obj, self._hit_border(pos))
                    if obj is not self:
                        # Указатель ушёл с границы на дочерний виджет —
                        # снимаем курсор ресайза с самого окна.
                        self._restore_cursor(self)
        elif etype == QEvent.Leave:
            self._restore_cursor(obj)
        return super().eventFilter(obj, event)

    def _apply_cursor_to(self, widget: QWidget, mode: str | None) -> None:
        """Курсор ресайза — только в полосе границы, иначе родной курсор виджета."""
        if mode:
            if widget not in self._cursor_saved:
                # Для самого окна «родной» курсор — базовый, иначе при
                # повторном входе в границу сохранился бы курсор ресайза.
                self._cursor_saved[widget] = (
                    self._base_cursor if widget is self else widget.cursor()
                )
            widget.setCursor(self._cursor_for(mode))
        else:
            self._restore_cursor(widget)

    def _restore_cursor(self, widget: QWidget) -> None:
        """Вернуть виджету обычный курсор (стрелку), сбросив «залипший» курсор ресайза.

        Если курсор не сохранялся (виджет не был в зоне границы), всё равно
        сбрасываем явно: QMdiSubWindow сам может выставить курсор ресайза у
        краёв, и без явной стрелки он «залипал» бы на теле окна и дочерних
        виджетах.
        """
        original = self._cursor_saved.pop(widget, None)
        if original is not None:
            widget.setCursor(original)
        elif widget is self:
            widget.setCursor(self._base_cursor)
        else:
            # Дочерний виджет: не наследовать «залипший» курсор ресайза —
            # ставим стрелку явно (родной курсор кнопок/списков — стрелка).
            widget.setCursor(Qt.ArrowCursor)

    def leaveEvent(self, event) -> None:  # noqa: N802
        if self._resize_mode is None and self._drag_offset is None:
            for w in list(self._cursor_saved):
                self._restore_cursor(w)
        super().leaveEvent(event)

    # --- перемещение / изменение размера ---
    def mousePressEvent(self, event) -> None:  # noqa: N802
        self._activate()
        pos = event.position().toPoint()
        if event.button() == Qt.LeftButton:
            mode = self._hit_border(pos)
            if mode:
                self._resize_mode = mode
                self._resize_start = event.globalPosition().toPoint()
                self._resize_rect = self.geometry()
                self._apply_cursor_to(self, mode)
                event.accept()
                return
            if self._in_title(pos):
                self._drag_offset = (
                    event.globalPosition().toPoint() - self.frameGeometry().topLeft()
                )
                event.accept()
                return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        pos = event.position().toPoint()
        if self._resize_mode and self._resize_start is not None and self._resize_rect is not None:
            delta = event.globalPosition().toPoint() - self._resize_start
            r = QRect(self._resize_rect)
            if "right" in self._resize_mode:
                r.setWidth(max(self.MIN_W, self._resize_rect.width() + delta.x()))
            if "left" in self._resize_mode:
                new_w = max(self.MIN_W, self._resize_rect.width() - delta.x())
                r.setX(self._resize_rect.x() + (self._resize_rect.width() - new_w))
                r.setWidth(new_w)
            if "bottom" in self._resize_mode:
                r.setHeight(max(self.MIN_H, self._resize_rect.height() + delta.y()))
            if "top" in self._resize_mode:
                new_h = max(self.MIN_H, self._resize_rect.height() - delta.y())
                r.setY(self._resize_rect.y() + (self._resize_rect.height() - new_h))
                r.setHeight(new_h)
            self.setGeometry(self._clamp_rect(r))
            event.accept()
            return
        if self._drag_offset is not None and event.buttons() & Qt.LeftButton:
            target = event.globalPosition().toPoint() - self._drag_offset
            if self.snap_func is not None:
                target = self.snap_func(target)
            rect = self._clamp_rect(QRect(target, self.size()))
            self.move(rect.topLeft())
            event.accept()
            return
        # Курсор подсказывает, что за границу окно можно растянуть.
        # После super(): QMdiSubWindow сам ставит курсор у краёв, наш должен
        # применяться последним, иначе встроенная логика его перебьёт.
        super().mouseMoveEvent(event)
        self._update_cursor(pos)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        self._drag_offset = None
        self._resize_mode = None
        self._resize_start = None
        self._resize_rect = None
        self._apply_clamp()
        self._update_cursor(event.position().toPoint())
        super().mouseReleaseEvent(event)

    @property
    def user_visible(self) -> bool:
        return self._user_visible

    # --- сериализация ---
    def to_dict(self) -> dict:
        g = self.geometry()
        return {
            "x": g.x(),
            "y": g.y(),
            "w": g.width(),
            "h": g.height(),
            "visible": self.isVisible(),
        }

    def from_dict(self, data: dict) -> None:
        rect = QRect(
            int(data.get("x", 20)),
            int(data.get("y", 20)),
            int(data.get("w", 380)),
            int(data.get("h", 320)),
        )
        self.setGeometry(self._clamp_rect(rect))
        self.set_user_visible(bool(data.get("visible", True)))

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(380, 320)

    def mouseDoubleClickEvent(self, event) -> None:  # noqa: N802
        if self._in_title(event.position().toPoint()):
            self.toggle_minimize()
            event.accept()
            return
        super().mouseDoubleClickEvent(event)
