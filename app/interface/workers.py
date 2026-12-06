"""Run one callable in a worker thread and report the result to the UI thread."""

from collections.abc import Callable

from PySide6.QtCore import QObject, QRunnable, Signal

from app.orchestrator.workflow import StepResult


class _Signals(QObject):
    done = Signal(object)


class Worker(QRunnable):
    def __init__(self, fn: Callable[[], object]) -> None:
        super().__init__()
        self._fn = fn
        self.signals = _Signals()
        self.setAutoDelete(False)

    def run(self) -> None:
        try:
            result: object = self._fn()
        except Exception as exc:  # noqa: BLE001 - never crash the pool thread
            result = StepResult(False, f"Erreur interne ({type(exc).__name__}).")
        self.signals.done.emit(result)