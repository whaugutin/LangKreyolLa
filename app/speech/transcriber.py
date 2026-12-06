"""Haitian Creole speech recognition with Oswald-ASR (Member 3, Phase 3).

Model: Oswald-ASR-0.6-V2 GGUF (jsbeaudry, Apache-2.0), a Kreyòl fine-tune of
Qwen3-ASR-0.6B, run locally on the CPU by llama.cpp's `llama-mtmd-cli`
(MIT) as a subprocess. Each call loads the model, transcribes, and exits:
memory is freed between answers (one large model at a time).

Rules:
- Never fabricate text: an empty or failed transcription returns no text.
- The transcription is shown to the user, who corrects it before sending.
- The audio goes to a temporary file that is deleted right after the call.
- Neither the audio nor the transcribed text is logged.
"""

import logging
import os
import re
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from app.models.schemas import SpeechResponse, TranscriptionStatus
from app.speech.providers import SpeechRecognitionProvider

logger = logging.getLogger("langkreyolla.speech.transcriber")

PROJECT_ROOT = Path(__file__).resolve().parents[2]
MODEL_FILE = "Oswald-ASR-0.6-V2-Q4_K_M.gguf"
MMPROJ_FILE = "mmproj-Oswald-ASR-0.6-V2-Q8_0.gguf"
CLI_NAME = "llama-mtmd-cli.exe" if sys.platform == "win32" else "llama-mtmd-cli"
TIMEOUT_SECONDS = 120.0
MAX_TOKENS = 256
# The default context is huge for Qwen3 and reserves ~6.5 GiB (measured);
# 2048 tokens hold 30 s of audio plus the answer: ~1.15 GiB, 6x faster.
CONTEXT_TOKENS = 2048

_LANGUAGES = {"haitian creole": "ht", "french": "fr", "english": "en"}
_OUTPUT = re.compile(r"language\s+(?P<lang>[^<\r\n]*?)\s*<asr_text>(?P<text>.*)", re.DOTALL)

Runner = Callable[..., Any]


def _resolve(path: str | Path | None) -> Path | None:
    if path is None or not str(path).strip():
        return None
    p = Path(path).expanduser()
    return p if p.is_absolute() else PROJECT_ROOT / p


def parse_output(stdout: str) -> tuple[str | None, str]:
    """Return (ISO language or None, text) from llama-mtmd-cli's output.

    The model writes "language Haitian Creole<asr_text>…". Without that tag,
    the whole output is taken as text and the language is unknown.
    """
    match = _OUTPUT.search(stdout)
    if match is None:
        return None, " ".join(stdout.split())
    language = _LANGUAGES.get(match["lang"].strip().lower())
    return language, " ".join(match["text"].split())


class LlamaCppAsrProvider(SpeechRecognitionProvider):
    """Oswald-ASR-0.6-V2 through llama-mtmd-cli, on the local CPU."""

    name = "oswald-asr-llamacpp"
    is_cloud = False

    def __init__(
        self,
        model_dir: str | Path | None,
        llama_cpp_dir: str | Path | None,
        *,
        runner: Runner | None = None,
        timeout: float = TIMEOUT_SECONDS,
    ) -> None:
        """Configure the provider; nothing runs until `transcribe`.

        Args:
            model_dir: folder with the GGUF decoder and its audio projector.
            llama_cpp_dir: folder with `llama-mtmd-cli` (llama.cpp release).
            runner: replaces `subprocess.run` (tests).
        """
        self.model_dir = _resolve(model_dir)
        self.llama_cpp_dir = _resolve(llama_cpp_dir)
        self._runner = runner or subprocess.run
        self.timeout = timeout
        self.last_seconds: float | None = None

    @property
    def cli_path(self) -> Path | None:
        return None if self.llama_cpp_dir is None else self.llama_cpp_dir / CLI_NAME

    def unavailable_reason(self) -> str | None:
        """Why transcription is impossible, or None. Never raises."""
        try:
            if self.llama_cpp_dir is None:
                return "LANGKREYOLLA_LLAMA_CPP_DIR is not set"
            if not self.cli_path.is_file():
                return f"{CLI_NAME} not found"
            if self.model_dir is None:
                return "LANGKREYOLLA_ASR_MODEL_DIR is not set"
            missing = [f for f in (MODEL_FILE, MMPROJ_FILE) if not (self.model_dir / f).is_file()]
            if missing:
                return f"model files missing: {', '.join(missing)}"
            return None
        except Exception as exc:  # noqa: BLE001
            return f"availability check failed ({type(exc).__name__})"

    def is_available(self) -> bool:
        return self.unavailable_reason() is None

    def _failed(self) -> SpeechResponse:
        return SpeechResponse(transcription_status=TranscriptionStatus.FAILED)

    def transcribe(self, audio: bytes, language: str | None = None) -> SpeechResponse:
        """Transcribe a WAV recording. Never raises; never invents text.

        Returns FAILED when the engine is missing or crashes, EMPTY when it
        heard nothing, UNCLEAR when the language is not Haitian Creole.
        """
        reason = self.unavailable_reason()
        if reason is not None:
            logger.warning("asr unavailable: %s", reason)
            return self._failed()
        if not isinstance(audio, bytes | bytearray) or audio[:4] != b"RIFF":
            logger.warning("asr refused: not a WAV file")
            return self._failed()

        handle, wav_path = tempfile.mkstemp(prefix="langkreyolla_asr_", suffix=".wav")
        start = time.perf_counter()
        try:
            with os.fdopen(handle, "wb") as wav_file:
                wav_file.write(audio)
            command = [
                str(self.cli_path),
                "-m", str(self.model_dir / MODEL_FILE),
                "--mmproj", str(self.model_dir / MMPROJ_FILE),
                "--audio", wav_path,
                "-p", " ",  # an empty prompt switches this CLI to chat mode
                "--temp", "0",
                "-n", str(MAX_TOKENS),
                "-c", str(CONTEXT_TOKENS),
            ]  # fmt: skip
            kwargs: dict[str, Any] = {
                "capture_output": True,
                "stdin": subprocess.DEVNULL,
                "timeout": self.timeout,
                "cwd": str(self.llama_cpp_dir),
            }
            if sys.platform == "win32":
                kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW
            result = self._runner(command, **kwargs)
        except subprocess.TimeoutExpired:
            logger.warning("asr timed out after %d s", round(self.timeout))
            return self._failed()
        except Exception as exc:  # noqa: BLE001
            logger.warning("asr failed (%s)", type(exc).__name__)
            return self._failed()
        finally:
            Path(wav_path).unlink(missing_ok=True)

        self.last_seconds = time.perf_counter() - start
        if result.returncode != 0:
            logger.warning("asr failed: exit code %s", result.returncode)
            return self._failed()
        stdout = result.stdout
        text_out = stdout.decode("utf-8", "replace") if isinstance(stdout, bytes) else stdout
        detected, text = parse_output(text_out)
        logger.info(
            "asr done: provider=%s language=%s chars=%d duration_ms=%d",
            self.name,
            detected,
            len(text),
            round(self.last_seconds * 1000),
        )
        if not text:
            return SpeechResponse(language=detected, transcription_status=TranscriptionStatus.EMPTY)
        status = TranscriptionStatus.OK if detected in (None, "ht") else TranscriptionStatus.UNCLEAR
        return SpeechResponse(
            original_text=text,
            normalized_text=text,
            language=detected,
            transcription_status=status,
        )


def provider_from_settings(settings: Any = None) -> LlamaCppAsrProvider:
    """Build the local ASR provider from the settings (it may be unavailable)."""
    if settings is None:
        from app.config import get_settings

        settings = get_settings()
    return LlamaCppAsrProvider(settings.asr_model_dir, settings.llama_cpp_dir)
