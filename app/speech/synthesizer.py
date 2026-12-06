"""Haitian Creole speech synthesis (Member 3, Phase 5).

Voice: Fatiman-TTS-v1 (jsbeaudry/Fatiman-TTS-v1, CC-BY-4.0, based on Pocket
TTS by Kyutai), run on the CPU through the optional `pocket-tts` package.

Rules:
- The model is loaded on first use, never at import time, from a local
  folder (`LANGKREYOLLA_TTS_MODEL_DIR`). Nothing is downloaded here.
- `is_available()` never raises and never imports torch.
- Only Haitian Creole ("ht") is accepted; texts are limited to 2000 chars.
- One synthesis at a time (lock); a second call is refused, not queued.
- The text is never logged: only its length, durations and error types.
- Digits are NOT converted to words: the model reads them poorly. The
  explanations the app speaks should spell numbers out (known limitation).

`Speaker` is the UI-facing helper: it never raises and always tells the UI
that the text stays on screen when voice fails. It is synchronous: call it
from a worker thread, never from the UI thread.
"""

import importlib.util
import logging
import os
import re
import sys
import tempfile
import threading
import time
import wave
from array import array
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from typing import Any

from app.speech.providers import SpeechSynthesisProvider

logger = logging.getLogger("langkreyolla.speech.synthesizer")

SUPPORTED_LANGUAGE = "ht"
MAX_TEXT_CHARS = 2000
REQUIRED_MODEL_FILES = ("model.safetensors", "tokenizer.json", "config.template.yaml")
PROJECT_ROOT = Path(__file__).resolve().parents[2]
_VOICE_NAME = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


class SpeechSynthesisError(Exception):
    """Speech synthesis failed. Messages never quote the text."""


class SpeechSynthesisUnavailableError(SpeechSynthesisError):
    """The synthesis engine cannot be used (package, model or voice missing)."""


class SpeechSynthesisBusyError(SpeechSynthesisError):
    """Another synthesis is already running."""


# --- WAV encoding (standard library only) --------------------------------------------------


def wav_bytes(samples: Iterable[float], sample_rate: int) -> bytes:
    """Encode float samples in [-1, 1] as a 16-bit mono PCM WAV file.

    Values outside [-1, 1] are clipped. Accepts any iterable of numbers,
    including objects with a `tolist()` method (numpy arrays, tensors).
    """
    if not isinstance(sample_rate, int) or sample_rate <= 0:
        raise ValueError("sample_rate must be a positive integer")
    if hasattr(samples, "tolist"):
        samples = samples.tolist()
    pcm = array("h", (int(max(-1.0, min(1.0, float(s))) * 32767) for s in samples))
    if pcm.itemsize != 2:  # pragma: no cover - platform guard
        raise SpeechSynthesisError("16-bit integers are not available")
    if sys.byteorder == "big":  # pragma: no cover - WAV is little-endian
        pcm.byteswap()
    buffer = BytesIO()
    with wave.open(buffer, "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(sample_rate)
        out.writeframes(pcm.tobytes())
    return buffer.getvalue()


# --- Pocket TTS provider -------------------------------------------------------------------

Loader = Callable[[Path, Path], tuple[Any, Any]]


def ascii_config(template: str, model_dir: Path) -> str:
    """Fill @MODEL_DIR@ and return the config as pure-ASCII YAML.

    pocket-tts 3.3.0 opens the YAML file without an encoding, so on Windows
    it is read as cp1252 and the template's typographic quotes (UTF-8) fail
    with UnicodeDecodeError. Re-dumping with `allow_unicode=False` writes
    them as \\uXXXX escapes, readable under any default encoding.
    """
    import yaml  # installed with pocket-tts

    filled = template.replace("@MODEL_DIR@", model_dir.resolve().as_posix())
    return yaml.safe_dump(yaml.safe_load(filled), allow_unicode=False, sort_keys=False)


def _load_pocket_tts(model_dir: Path, voice_path: Path) -> tuple[Any, Any]:
    """Load Fatiman-TTS-v1 with pocket-tts from local files only.

    The model ships `config.template.yaml` with an @MODEL_DIR@ placeholder:
    a filled copy is written to a temporary file, used, then deleted.
    """
    from pocket_tts import TTSModel  # heavy import (torch): only here

    template = (model_dir / "config.template.yaml").read_text(encoding="utf-8")
    config_text = ascii_config(template, model_dir)
    handle, config_path = tempfile.mkstemp(prefix="langkreyolla_tts_", suffix=".yaml")
    try:
        with os.fdopen(handle, "w", encoding="ascii") as config_file:
            config_file.write(config_text)
        model = TTSModel.load_model(config=config_path)
    finally:
        Path(config_path).unlink(missing_ok=True)
    voice_state = model.get_state_for_audio_prompt(voice_path)
    return model, voice_state


def _resolve_dir(model_dir: str | Path | None) -> Path | None:
    if model_dir is None or not str(model_dir).strip():
        return None
    path = Path(model_dir).expanduser()
    return path if path.is_absolute() else PROJECT_ROOT / path


def _chunk_to_floats(chunk: Any) -> list[float]:
    if hasattr(chunk, "detach"):  # torch tensor
        chunk = chunk.detach().cpu().reshape(-1)
    if hasattr(chunk, "tolist"):
        chunk = chunk.tolist()
    return [float(x) for x in chunk]


class PocketTtsProvider(SpeechSynthesisProvider):
    """Fatiman-TTS-v1 through pocket-tts, on the local CPU."""

    name = "pocket-tts-kreyol"
    is_cloud = False

    def __init__(
        self,
        model_dir: str | Path | None,
        voice: str = "female1",
        *,
        loader: Loader | None = None,
    ) -> None:
        """Configure the provider. Nothing is loaded until the first synthesis.

        Args:
            model_dir: folder holding the downloaded model (relative paths are
                resolved from the project root).
            voice: name of a file in `<model_dir>/voices/` without extension.
            loader: replaces the pocket-tts loader (tests).
        """
        self.model_dir = _resolve_dir(model_dir)
        self.voice = voice
        self._loader = loader
        self._model: Any = None
        self._voice_state: Any = None
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self.last_load_seconds: float | None = None
        self.last_first_audio_seconds: float | None = None
        self.last_synthesis_seconds: float | None = None

    @property
    def voice_path(self) -> Path | None:
        if self.model_dir is None or not _VOICE_NAME.match(self.voice or ""):
            return None
        return self.model_dir / "voices" / f"{self.voice}.safetensors"

    def unavailable_reason(self) -> str | None:
        """Why the provider cannot be used, or None. Never raises."""
        try:
            if self._loader is None and importlib.util.find_spec("pocket_tts") is None:
                return "the optional package pocket-tts is not installed"
            if self.model_dir is None:
                return "LANGKREYOLLA_TTS_MODEL_DIR is not set"
            if not self.model_dir.is_dir():
                return "the model folder does not exist"
            missing = [f for f in REQUIRED_MODEL_FILES if not (self.model_dir / f).is_file()]
            if missing:
                return f"model files missing: {', '.join(missing)}"
            voice_path = self.voice_path
            if voice_path is None:
                return "invalid voice name"
            if not voice_path.is_file():
                return "voice file not found"
            return None
        except Exception as exc:  # never raise from an availability check
            return f"availability check failed ({type(exc).__name__})"

    def is_available(self) -> bool:
        """True if the package, model files and voice are present. Never raises."""
        return self.unavailable_reason() is None

    @property
    def is_loaded(self) -> bool:
        return self._model is not None

    def _ensure_loaded(self) -> None:
        if self._model is not None:
            return
        reason = self.unavailable_reason()
        if reason is not None:
            raise SpeechSynthesisUnavailableError(f"{self.name}: {reason}")
        loader = self._loader or _load_pocket_tts
        start = time.perf_counter()
        try:
            self._model, self._voice_state = loader(self.model_dir, self.voice_path)
        except Exception as exc:
            raise SpeechSynthesisUnavailableError(
                f"{self.name}: model loading failed ({type(exc).__name__})"
            ) from exc
        self.last_load_seconds = time.perf_counter() - start
        logger.info(
            "tts model loaded: provider=%s voice=%s load_ms=%d",
            self.name,
            self.voice,
            round(self.last_load_seconds * 1000),
        )

    def load(self) -> None:
        """Load the model now (for example in the background at startup).

        Raises:
            SpeechSynthesisBusyError: a synthesis is running.
            SpeechSynthesisUnavailableError: package, model or voice missing.
        """
        if not self._lock.acquire(blocking=False):
            raise SpeechSynthesisBusyError(f"{self.name}: a synthesis is already running")
        try:
            self._ensure_loaded()
        finally:
            self._lock.release()

    def stop(self) -> None:
        """Ask the running synthesis to end early (no effect if none runs)."""
        self._stop.set()

    def synthesize(self, text: str, language: str = SUPPORTED_LANGUAGE) -> bytes:
        """Return a WAV file (16-bit mono) speaking `text` in Haitian Creole.

        Raises:
            SpeechSynthesisError: unsupported language, empty or too long
                text, or generation failure.
            SpeechSynthesisBusyError: another synthesis is running.
            SpeechSynthesisUnavailableError: package, model or voice missing.
        """
        if language != SUPPORTED_LANGUAGE:
            raise SpeechSynthesisError(f"{self.name}: only Haitian Creole ('ht') is supported")
        if not isinstance(text, str) or not text.strip():
            raise SpeechSynthesisError(f"{self.name}: empty text")
        text = text.strip()
        if len(text) > MAX_TEXT_CHARS:
            raise SpeechSynthesisError(
                f"{self.name}: text too long ({len(text)} > {MAX_TEXT_CHARS} characters)"
            )
        if not self._lock.acquire(blocking=False):
            raise SpeechSynthesisBusyError(f"{self.name}: a synthesis is already running")
        try:
            self._ensure_loaded()
            self._stop.clear()
            return self._generate(text)
        finally:
            self._lock.release()

    def _generate(self, text: str) -> bytes:
        start = time.perf_counter()
        samples: list[float] = []
        self.last_first_audio_seconds = None
        try:
            stream = self._model.generate_audio_stream(self._voice_state, text, stop=self._stop)
            for chunk in stream:
                if self.last_first_audio_seconds is None:
                    self.last_first_audio_seconds = time.perf_counter() - start
                samples.extend(_chunk_to_floats(chunk))
        except Exception as exc:
            logger.warning("tts failed: provider=%s error=%s", self.name, type(exc).__name__)
            raise SpeechSynthesisError(
                f"{self.name}: generation failed ({type(exc).__name__})"
            ) from exc
        if not samples:
            raise SpeechSynthesisError(f"{self.name}: no audio generated")
        sample_rate = int(getattr(self._model, "sample_rate", 24000))
        data = wav_bytes(samples, sample_rate)
        self.last_synthesis_seconds = time.perf_counter() - start
        logger.info(
            "tts done: provider=%s chars=%d audio_ms=%d first_audio_ms=%d total_ms=%d",
            self.name,
            len(text),
            round(len(samples) * 1000 / sample_rate),
            round((self.last_first_audio_seconds or 0) * 1000),
            round(self.last_synthesis_seconds * 1000),
        )
        return data


def provider_from_settings(settings: Any = None) -> PocketTtsProvider:
    """Build the local provider from the settings (it may be unavailable)."""
    if settings is None:
        from app.config import get_settings

        settings = get_settings()
    return PocketTtsProvider(settings.tts_model_dir, settings.tts_voice)


# --- UI-facing helper ------------------------------------------------------------------------

TEXT_STAYS = "Le texte reste affiché."


@dataclass(frozen=True)
class SpeakResult:
    """Outcome of `Speaker.speak`: `ok` is True only if audio was played."""

    ok: bool
    message: str | None = None


class Speaker:
    """Speak assistant texts aloud; never raises, never blocks voice-off use.

    Call `speak()` from a worker thread: synthesis takes seconds on a CPU.
    """

    def __init__(
        self,
        provider: SpeechSynthesisProvider | None,
        play: Callable[[bytes], None],
        enabled: bool = True,
        *,
        stop_playback: Callable[[], None] | None = None,
    ) -> None:
        self.provider = provider
        self._play = play
        self._stop_playback = stop_playback
        self.enabled = enabled

    def speak(self, text: str, cache: Path | None = None) -> SpeakResult:
        """Synthesize and play `text`. Returns a French message on failure.

        With `cache` (fixed texts only, such as the greeting), the WAV is read
        from that file when present, and written there after a synthesis.
        """
        if not self.enabled:
            return SpeakResult(False, "La voix est désactivée.")
        if cache is not None and cache.is_file():
            try:
                self._play(cache.read_bytes())
                return SpeakResult(True)
            except Exception as exc:
                logger.warning("speak: cached playback failed (%s)", type(exc).__name__)
        try:
            if self.provider is None or not self.provider.is_available():
                return SpeakResult(
                    False, f"La voix n'est pas disponible (modèle non installé). {TEXT_STAYS}"
                )
            audio = self.provider.synthesize(text, language=SUPPORTED_LANGUAGE)
        except SpeechSynthesisBusyError:
            return SpeakResult(False, f"Une lecture est déjà en cours. {TEXT_STAYS}")
        except SpeechSynthesisUnavailableError as exc:
            logger.warning("speak: synthesis unavailable (%s)", type(exc).__name__)
            return SpeakResult(False, f"La voix n'est pas disponible. {TEXT_STAYS}")
        except Exception as exc:
            logger.warning("speak: synthesis failed (%s)", type(exc).__name__)
            return SpeakResult(False, f"La synthèse vocale a échoué. {TEXT_STAYS}")
        if cache is not None:
            try:
                cache.parent.mkdir(parents=True, exist_ok=True)
                cache.write_bytes(audio)
            except OSError as exc:
                logger.warning("speak: cache not written (%s)", type(exc).__name__)
        try:
            self._play(audio)
        except Exception as exc:
            logger.warning("speak: playback failed (%s)", type(exc).__name__)
            return SpeakResult(False, f"La lecture audio a échoué. {TEXT_STAYS}")
        return SpeakResult(True)

    def stop(self) -> None:
        """Stop synthesis and playback. Never raises."""
        for action in (getattr(self.provider, "stop", None), self._stop_playback):
            if action is None:
                continue
            try:
                action()
            except Exception as exc:
                logger.warning("speak: stop failed (%s)", type(exc).__name__)
