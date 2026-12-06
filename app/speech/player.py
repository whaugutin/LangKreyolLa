"""WAV playback on Windows with the standard `winsound` module (Member 3).

`winsound.SND_MEMORY` cannot be combined with `SND_ASYNC`, so `play_wav`
plays synchronously: it blocks until the sound ends. It therefore refuses
to run on the main (UI) thread; call it from a worker thread.

`stop()` asks Windows to stop the waveform sound of this process
(`PlaySound(None, 0)`). Nothing is written to disk.
"""

import logging
import threading
from types import ModuleType

logger = logging.getLogger("langkreyolla.speech.player")


class PlaybackError(Exception):
    """Audio playback is unavailable or failed."""


def _load_winsound() -> ModuleType:
    """Import `winsound` (Windows only). Replaced by a fake in tests."""
    try:
        import winsound
    except ImportError as exc:
        raise PlaybackError("audio playback needs Windows (winsound is missing)") from exc
    return winsound


def is_available() -> bool:
    """True if `winsound` can be used on this system. Never raises."""
    try:
        _load_winsound()
    except Exception:
        return False
    return True


def play_wav(data: bytes) -> None:
    """Play a WAV file held in memory; blocks until the end of the sound.

    Raises:
        PlaybackError: on the UI thread, with invalid data, without winsound,
            or if Windows cannot play the sound.
    """
    if threading.current_thread() is threading.main_thread():
        raise PlaybackError("play_wav blocks: call it from a worker thread, not the UI thread")
    if not isinstance(data, bytes | bytearray) or data[:4] != b"RIFF" or data[8:12] != b"WAVE":
        raise PlaybackError("not a WAV file")
    winsound = _load_winsound()
    try:
        winsound.PlaySound(bytes(data), winsound.SND_MEMORY | winsound.SND_NODEFAULT)
    except Exception as exc:
        logger.warning("playback failed (%s)", type(exc).__name__)
        raise PlaybackError(f"playback failed ({type(exc).__name__})") from exc


def stop() -> None:
    """Stop the sound being played by this process.

    Raises:
        PlaybackError: without winsound.
    """
    winsound = _load_winsound()
    try:
        winsound.PlaySound(None, 0)  # documented way to stop; SND_PURGE is obsolete
    except Exception as exc:
        raise PlaybackError(f"stop failed ({type(exc).__name__})") from exc
