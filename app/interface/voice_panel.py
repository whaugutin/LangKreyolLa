"""Voice output for the UI: runs `Speaker` off the UI thread (Member 3).

`VoiceController` owns one `Speaker` and its own one-thread pool, separate
from the workflow's pool, so a 5-second synthesis never blocks the workflow
or the browser thread. Results come back to the UI thread through signals.

The text is always displayed by the view before speaking; voice failures
only add a message ("Le texte reste affiché").
"""

from collections.abc import Callable

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal

from app.speech.synthesizer import SpeakResult, Speaker

UNAVAILABLE_TIP = "Voix non installée : voir docs/synthese_vocale.md. Le texte reste affiché."
LISTEN_TIP = "Écouter l'explication (voix kreyòl locale, Fatiman-TTS)"


class _Signals(QObject):
    finished = Signal(object)


class _Job(QRunnable):
    def __init__(self, fn: Callable[[], object]) -> None:
        super().__init__()
        self.fn = fn
        self.signals = _Signals()
        self.setAutoDelete(False)

    def run(self) -> None:
        try:
            result = self.fn()
        except Exception as exc:  # noqa: BLE001 - never crash the pool thread
            result = SpeakResult(False, f"Erreur interne de la voix ({type(exc).__name__}).")
        self.signals.finished.emit(result)


class VoiceController(QObject):
    """Speak texts in a worker thread; `speaking` tells the view what to show."""

    started = Signal()
    finished = Signal(object)  # SpeakResult

    def __init__(self, speaker: Speaker | None, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.speaker = speaker
        self.speaking = False
        self._jobs: list[_Job] = []
        self._pool = QThreadPool(self)
        self._pool.setMaxThreadCount(1)

    @property
    def available(self) -> bool:
        """True if a voice can be produced. Never raises."""
        provider = getattr(self.speaker, "provider", None)
        try:
            return provider is not None and bool(provider.is_available())
        except Exception:  # noqa: BLE001
            return False

    @property
    def unavailable_reason(self) -> str | None:
        provider = getattr(self.speaker, "provider", None)
        reason = getattr(provider, "unavailable_reason", None)
        try:
            return reason() if callable(reason) else None
        except Exception:  # noqa: BLE001
            return None

    def _submit(self, fn: Callable[[], object], on_done: Callable[[object], None]) -> None:
        job = _Job(fn)
        job.signals.finished.connect(on_done)
        self._jobs.append(job)
        self._pool.start(job)

    def preload(self) -> None:
        """Load the model in the background so the first "Écouter" is faster."""
        load = getattr(getattr(self.speaker, "provider", None), "load", None)
        if self.available and callable(load):
            self._submit(lambda: load() or SpeakResult(True), lambda _result: None)

    def speak(self, text: str) -> bool:
        """Start speaking `text`; False if busy, unavailable or empty."""
        if self.speaker is None or self.speaking or not text.strip():
            return False
        self.speaking = True
        self.started.emit()
        self._submit(lambda: self.speaker.speak(text), self._on_finished)
        return True

    def _on_finished(self, result: object) -> None:
        self.speaking = False
        self.finished.emit(result if isinstance(result, SpeakResult) else SpeakResult(False))

    def stop(self) -> None:
        """Stop synthesis and playback. Never raises."""
        if self.speaker is not None:
            self.speaker.stop()

    def wait_idle(self, timeout_ms: int = 5000) -> bool:
        return self._pool.waitForDone(timeout_ms)

    def shutdown(self) -> None:
        self.stop()
        if self._pool.waitForDone(3000):
            self._jobs.clear()
