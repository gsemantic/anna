"""Фоновое выполнение долгих операций, чтобы интерфейс не замерзал.

Генерация изображения и проверка подключения идут в потоке QThreadPool;
результат возвращается в GUI-поток через сигнал (queued connection).
"""

from __future__ import annotations

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal


class _Signals(QObject):
    done = Signal(object)


class _Job(QRunnable):
    def __init__(self, fn, signals: _Signals) -> None:
        super().__init__()
        self.fn = fn
        self.signals = signals

    def run(self) -> None:  # pragma: no cover - выполняется в потоке
        try:
            result = self.fn()
        except Exception as exc:  # noqa: BLE001
            result = exc
        self.signals.done.emit(result)


def run_async(fn, callback, owner: QObject | None = None):
    """Выполнить fn() в фоновом потоке, callback(результат) — в GUI-потоке.

    owner — QObject-хозяин (обычно виджет): при его уничтожении сигнал
    отключается сам, висящих вызовов не остаётся.
    """
    signals = _Signals(owner) if owner is not None else _Signals()
    signals.done.connect(callback)
    job = _Job(fn, signals)
    QThreadPool.globalInstance().start(job)
    return job
