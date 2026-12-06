"""Voice for the UI: spoken explanations and spoken answers (Member 3).

`VoiceController` owns:
- one `Speaker` (Fatiman-TTS) with its own one-thread pool;
- optionally a `Recorder` and a speech recognition provider (Oswald-ASR),
  with a second one-thread pool for transcriptions.
Both pools are separate from the workflow's pool, so a 5-10 second model
call never blocks the workflow, the browser thread or the UI. Results come
back to the UI thread through signals.

The text is always displayed by the view; voice failures only add a message.
A transcription is never sent automatically: it goes into the answer box,
where the user reads and corrects it, then clicks "Envoyer".
"""

from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QObject, QRunnable, QThreadPool, QTimer, Signal

from app.models.schemas import SpeechResponse, TranscriptionStatus
from app.speech.providers import SpeechRecognitionProvider
from app.speech.recorder import MAX_SECONDS, Recorder, RecordingError
from app.speech.synthesizer import SpeakResult, Speaker

UNAVAILABLE_TIP = "Voix non installée : voir docs/synthese_vocale.md. Le texte reste affiché."
LISTEN_TIP = "Écouter l'explication (voix kreyòl locale, Fatiman-TTS)"
MIC_TIP = "Répondre à voix haute : cliquez pour parler, cliquez encore pour arrêter"
MIC_STOP_TIP = "Micro actif : cliquez pour arrêter l'enregistrement"
MIC_UNAVAILABLE_TIP = (
    "Reconnaissance vocale non installée : voir docs/reconnaissance_vocale.md. "
    "Tapez votre réponse."
)
MIC_ERROR = "Le micro n'est pas disponible. Tapez votre réponse."
TOO_SHORT = "Enregistrement trop court. Réessayez, ou tapez votre réponse."
TRANSCRIBING = "Transcription en cours (sur cet ordinateur)…"
HEARD = "Vérifiez et corrigez le texte reconnu, puis cliquez sur « Envoyer »."
HEARD_UNCLEAR = (
    "La langue reconnue ne semble pas être le kreyòl : vérifiez bien le texte, "
    "puis cliquez sur « Envoyer »."
)
NOTHING_HEARD = "Je n'ai rien entendu. Réessayez, ou tapez votre réponse."
ASR_FAILED = "La reconnaissance vocale a échoué. Tapez votre réponse."


def transcription_message(response: SpeechResponse) -> str:
    """French message shown after a transcription (never the text itself)."""
    status = response.transcription_status
    if status is TranscriptionStatus.OK:
        return HEARD
    if status is TranscriptionStatus.UNCLEAR:
        return HEARD_UNCLEAR
    if status is TranscriptionStatus.EMPTY:
        return NOTHING_HEARD
    return ASR_FAILED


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
    recording_changed = Signal(bool)
    transcribing_started = Signal()
    transcribed = Signal(object)  # SpeechResponse
    voice_error = Signal(str)  # French message for the user

    def __init__(
        self,
        speaker: Speaker | None,
        parent: QObject | None = None,
        *,
        recorder: Recorder | None = None,
        asr: SpeechRecognitionProvider | None = None,
    ) -> None:
        super().__init__(parent)
        self.speaker = speaker
        self.recorder = recorder
        self.asr = asr
        self.speaking = False
        self.transcribing = False
        self._can_record: bool | None = None
        self._jobs: list[_Job] = []
        self._pool = QThreadPool(self)
        self._pool.setMaxThreadCount(1)
        self._asr_pool = QThreadPool(self)
        self._asr_pool.setMaxThreadCount(1)
        self._limit = QTimer(self)
        self._limit.setSingleShot(True)
        self._limit.timeout.connect(self.stop_recording)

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

    def _submit(
        self,
        fn: Callable[[], object],
        on_done: Callable[[object], None],
        pool: QThreadPool | None = None,
    ) -> None:
        job = _Job(fn)
        job.signals.finished.connect(on_done)
        self._jobs.append(job)
        (pool or self._pool).start(job)

    def preload(self) -> None:
        """Load the model in the background so the first "Écouter" is faster."""
        load = getattr(getattr(self.speaker, "provider", None), "load", None)
        if self.available and callable(load):
            self._submit(lambda: load() or SpeakResult(True), lambda _result: None)

    def speak(self, text: str, cache: Path | None = None) -> bool:
        """Start speaking `text`; False if busy, unavailable or empty.

        `cache` is passed to the speaker only for fixed texts (the greeting).
        """
        if self.speaker is None or self.speaking or not text.strip():
            return False
        self.speaking = True
        self.started.emit()
        if cache is None:
            job = lambda: self.speaker.speak(text)  # noqa: E731
        else:
            job = lambda: self.speaker.speak(text, cache=cache)  # noqa: E731
        self._submit(job, self._on_finished)
        return True

    def _on_finished(self, result: object) -> None:
        self.speaking = False
        self.finished.emit(result if isinstance(result, SpeakResult) else SpeakResult(False))

    def stop(self) -> None:
        """Stop synthesis and playback. Never raises."""
        if self.speaker is not None:
            self.speaker.stop()

    # -- spoken answers --------------------------------------------------------

    @property
    def can_record(self) -> bool:
        """True if both the microphone and the recognizer can be used.

        Checked once (querying audio devices is not free); a failure when the
        microphone is actually opened is still reported to the user.
        """
        if self._can_record is None:
            try:
                self._can_record = (
                    self.recorder is not None
                    and self.asr is not None
                    and self.recorder.is_available()
                    and bool(self.asr.is_available())
                )
            except Exception:  # noqa: BLE001
                self._can_record = False
        return self._can_record

    @property
    def recording(self) -> bool:
        return self.recorder is not None and self.recorder.recording

    def start_recording(self) -> bool:
        """Open the microphone after the user's click. False on failure."""
        if not self.can_record or self.recording or self.transcribing:
            return False
        if self.speaking:
            self.stop()  # never record the assistant's own voice
        try:
            self.recorder.start()
        except RecordingError:
            self.voice_error.emit(MIC_ERROR)
            return False
        self._limit.start(int(MAX_SECONDS * 1000))
        self.recording_changed.emit(True)
        return True

    def stop_recording(self) -> None:
        """Close the microphone and transcribe in the background."""
        self._limit.stop()
        if not self.recording:
            return
        try:
            audio = self.recorder.stop()
        except RecordingError:
            self.recording_changed.emit(False)
            self.voice_error.emit(TOO_SHORT)
            return
        self.recording_changed.emit(False)
        self.transcribing = True
        self.transcribing_started.emit()
        asr = self.asr
        self._submit(lambda: asr.transcribe(audio, language="ht"), self._on_transcribed, self._asr_pool)

    def cancel_recording(self) -> None:
        self._limit.stop()
        if self.recording:
            self.recorder.cancel()
            self.recording_changed.emit(False)

    def _on_transcribed(self, result: object) -> None:
        self.transcribing = False
        if not isinstance(result, SpeechResponse):
            result = SpeechResponse(transcription_status=TranscriptionStatus.FAILED)
        self.transcribed.emit(result)

    # -- lifecycle ---------------------------------------------------------------

    def wait_idle(self, timeout_ms: int = 5000) -> bool:
        done = self._pool.waitForDone(timeout_ms)
        return self._asr_pool.waitForDone(timeout_ms) and done

    def shutdown(self) -> None:
        self.cancel_recording()
        self.stop()
        if self._pool.waitForDone(3000) and self._asr_pool.waitForDone(3000):
            self._jobs.clear()
