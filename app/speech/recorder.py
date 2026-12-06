"""Microphone recording, only on an explicit user action (Member 3, Phase 3).

Rules:
- Recording starts only when the user clicks the microphone button and stops
  on the second click (the UI also stops it after `MAX_SECONDS`; audio beyond
  that limit is dropped).
- While recording, the process-wide `microphone` state is active: `/status`
  reports it and the window shows "Micro : ACTIF".
- Audio stays in memory (16 kHz, 16-bit mono WAV) and is never written to the
  repository; the transcriber deletes its temporary copy right away.
- `sounddevice` (optional `voice` extra) is imported only when recording.
"""

import importlib.util
import io
import logging
import threading
import wave
from collections.abc import Callable
from typing import Any

logger = logging.getLogger("langkreyolla.speech.recorder")

SAMPLE_RATE = 16000
MAX_SECONDS = 30.0
MIN_SECONDS = 0.3


class RecordingError(Exception):
    """Recording failed or produced nothing usable."""


class MicrophoneUnavailableError(RecordingError):
    """No microphone, no permission, or sounddevice missing."""


class MicrophoneState:
    """Thread-safe "is the microphone open" flag shown to the user."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._active = False

    @property
    def active(self) -> bool:
        with self._lock:
            return self._active

    def set(self, active: bool) -> None:
        with self._lock:
            self._active = active


microphone = MicrophoneState()

StreamFactory = Callable[..., Any]


def _sounddevice_stream(**kwargs: Any) -> Any:
    import sounddevice  # optional, imported only when recording

    return sounddevice.RawInputStream(**kwargs)


def pcm_to_wav(pcm: bytes, sample_rate: int = SAMPLE_RATE) -> bytes:
    """Wrap 16-bit mono little-endian PCM in a WAV container."""
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(sample_rate)
        out.writeframes(pcm)
    return buffer.getvalue()


class Recorder:
    """Record from the default microphone between `start()` and `stop()`."""

    def __init__(
        self,
        stream_factory: StreamFactory | None = None,
        *,
        state: MicrophoneState = microphone,
        max_seconds: float = MAX_SECONDS,
    ) -> None:
        self._factory = stream_factory
        self._state = state
        self.max_seconds = max_seconds
        self._lock = threading.Lock()
        self._stream: Any = None
        self._chunks: list[bytes] = []
        self._size = 0
        self._max_bytes = int(max_seconds * SAMPLE_RATE) * 2

    @property
    def recording(self) -> bool:
        with self._lock:
            return self._stream is not None

    def unavailable_reason(self) -> str | None:
        """Why recording is impossible, or None. Never raises."""
        try:
            if self._factory is None:
                if importlib.util.find_spec("sounddevice") is None:
                    return "the optional package sounddevice is not installed"
                import sounddevice

                sounddevice.query_devices(kind="input")
            return None
        except Exception as exc:  # noqa: BLE001 - never raise from a check
            return f"no usable microphone ({type(exc).__name__})"

    def is_available(self) -> bool:
        return self.unavailable_reason() is None

    def _callback(self, data: Any, frames: int, time_info: Any, status: Any) -> None:
        with self._lock:
            if self._stream is None or self._size >= self._max_bytes:
                return  # closed, or over the time limit: drop the audio
            chunk = bytes(data)[: self._max_bytes - self._size]
            self._chunks.append(chunk)
            self._size += len(chunk)

    def start(self) -> None:
        """Open the microphone. Raises MicrophoneUnavailableError."""
        with self._lock:
            if self._stream is not None:
                raise RecordingError("already recording")
        factory = self._factory or _sounddevice_stream
        try:
            stream = factory(
                samplerate=SAMPLE_RATE, channels=1, dtype="int16", callback=self._callback
            )
            with self._lock:
                self._chunks = []
                self._size = 0
                self._stream = stream
            stream.start()
        except Exception as exc:
            with self._lock:
                self._stream = None
            self._state.set(False)
            logger.warning("microphone unavailable (%s)", type(exc).__name__)
            raise MicrophoneUnavailableError(
                f"microphone unavailable ({type(exc).__name__})"
            ) from exc
        self._state.set(True)
        logger.info("microphone opened")

    def _close(self) -> list[bytes]:
        with self._lock:
            stream, self._stream = self._stream, None
            chunks, self._chunks = self._chunks, []
        self._state.set(False)
        if stream is not None:
            for action in ("stop", "close"):
                try:
                    getattr(stream, action)()
                except Exception as exc:  # noqa: BLE001
                    logger.warning("microphone %s failed (%s)", action, type(exc).__name__)
        logger.info("microphone closed")
        return chunks

    def stop(self) -> bytes:
        """Close the microphone and return the recording as WAV bytes.

        Raises:
            RecordingError: nothing was recording, or the recording is too short.
        """
        if not self.recording:
            raise RecordingError("not recording")
        pcm = b"".join(self._close())
        seconds = len(pcm) / 2 / SAMPLE_RATE
        if seconds < MIN_SECONDS:
            raise RecordingError("recording too short")
        logger.info("recording kept in memory: audio_ms=%d", round(seconds * 1000))
        return pcm_to_wav(pcm)

    def cancel(self) -> None:
        """Close the microphone and drop the audio. Never raises."""
        try:
            self._close()
        except Exception as exc:  # noqa: BLE001
            logger.warning("microphone cancel failed (%s)", type(exc).__name__)
