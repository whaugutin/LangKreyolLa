"""Oswald-ASR provider with a fake llama-mtmd-cli: no model, no subprocess."""

import logging
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.config import Settings
from app.models.schemas import TranscriptionStatus
from app.speech.providers import SpeechRecognitionProvider
from app.speech.recorder import pcm_to_wav
from app.speech.transcriber import (
    CLI_NAME,
    MMPROJ_FILE,
    MODEL_FILE,
    LlamaCppAsrProvider,
    parse_output,
    provider_from_settings,
)

WAV = pcm_to_wav(b"\x00\x00" * 16000)


def _dirs(tmp_path):
    llama = tmp_path / "llama"
    model = tmp_path / "model"
    llama.mkdir()
    model.mkdir()
    (llama / CLI_NAME).write_bytes(b"exe")
    (model / MODEL_FILE).write_bytes(b"gguf")
    (model / MMPROJ_FILE).write_bytes(b"gguf")
    return model, llama


def _provider(tmp_path, stdout=b"", returncode=0, error=None):
    calls = []

    def runner(command, **kwargs):
        wav = Path(command[command.index("--audio") + 1])
        calls.append({"command": command, "kwargs": kwargs, "wav_existed": wav.exists(), "wav": wav})
        if error is not None:
            raise error
        return SimpleNamespace(returncode=returncode, stdout=stdout, stderr=b"log")

    model, llama = _dirs(tmp_path)
    provider = LlamaCppAsrProvider(model, llama, runner=runner)
    provider.calls = calls
    return provider


def test_provider_is_local():
    assert issubclass(LlamaCppAsrProvider, SpeechRecognitionProvider)
    assert LlamaCppAsrProvider.is_cloud is False


@pytest.mark.parametrize(
    ("stdout", "language", "text"),
    [
        ("language Haitian Creole<asr_text>ki travay ou fè kounye a\r\n", "ht", "ki travay ou fè kounye a"),
        ("language French<asr_text>bonjour", "fr", "bonjour"),
        ("language Klingon<asr_text>x", None, "x"),
        ("just text", None, "just text"),
        ("language Haitian Creole<asr_text>\n\n", "ht", ""),
    ],
)
def test_parse_output(stdout, language, text):
    assert parse_output(stdout) == (language, text)


def test_transcribe_success_and_temp_file_is_deleted(tmp_path):
    provider = _provider(tmp_path, stdout="language Haitian Creole<asr_text>ou gen 25 an\r\n".encode())
    result = provider.transcribe(WAV)
    assert result.transcription_status is TranscriptionStatus.OK
    assert result.original_text == "ou gen 25 an"
    assert result.language == "ht"
    call = provider.calls[0]
    assert call["wav_existed"] is True
    assert not call["wav"].exists()  # deleted right after
    assert call["command"][call["command"].index("-p") + 1] == " "
    assert call["command"][call["command"].index("-c") + 1] == "2048"  # bounded RAM
    assert call["kwargs"]["stdin"] is subprocess.DEVNULL
    assert call["kwargs"]["timeout"] > 0


def test_empty_transcription_never_invents_text(tmp_path):
    result = _provider(tmp_path, stdout=b"language Haitian Creole<asr_text>\r\n").transcribe(WAV)
    assert result.transcription_status is TranscriptionStatus.EMPTY
    assert result.original_text is None


def test_other_language_is_unclear(tmp_path):
    result = _provider(tmp_path, stdout=b"language French<asr_text>bonjour").transcribe(WAV)
    assert result.transcription_status is TranscriptionStatus.UNCLEAR
    assert result.language == "fr"


@pytest.mark.parametrize(
    "kwargs",
    [
        {"returncode": 1},
        {"error": subprocess.TimeoutExpired("cli", 1)},
        {"error": OSError("cannot run")},
    ],
)
def test_failures_return_failed_and_delete_the_audio(tmp_path, kwargs):
    provider = _provider(tmp_path, **kwargs)
    result = provider.transcribe(WAV)
    assert result.transcription_status is TranscriptionStatus.FAILED
    assert result.original_text is None
    assert not provider.calls[0]["wav"].exists()


def test_not_a_wav_is_refused_without_running(tmp_path):
    provider = _provider(tmp_path)
    assert provider.transcribe(b"not audio").transcription_status is TranscriptionStatus.FAILED
    assert provider.calls == []


@pytest.mark.parametrize("missing", ["cli", "model", "mmproj", "llama_dir", "model_dir"])
def test_unavailable_when_something_is_missing(tmp_path, missing):
    model, llama = _dirs(tmp_path)
    if missing == "cli":
        (llama / CLI_NAME).unlink()
    if missing == "model":
        (model / MODEL_FILE).unlink()
    if missing == "mmproj":
        (model / MMPROJ_FILE).unlink()
    provider = LlamaCppAsrProvider(
        None if missing == "model_dir" else model, None if missing == "llama_dir" else llama
    )
    assert provider.is_available() is False
    assert provider.transcribe(WAV).transcription_status is TranscriptionStatus.FAILED


def test_text_never_logged(tmp_path, caplog):
    provider = _provider(tmp_path, stdout="language Haitian Creole<asr_text>Mwen rele Jak Bontan".encode())
    with caplog.at_level(logging.DEBUG, logger="langkreyolla"):
        provider.transcribe(WAV)
    assert "asr done" in caplog.text
    assert "Jak" not in caplog.text and "Bontan" not in caplog.text


def test_settings(monkeypatch, tmp_path):
    monkeypatch.setenv("LANGKREYOLLA_ASR_MODEL_DIR", str(tmp_path / "m"))
    monkeypatch.setenv("LANGKREYOLLA_LLAMA_CPP_DIR", str(tmp_path / "l"))
    provider = provider_from_settings(Settings(_env_file=None))
    assert provider.model_dir == tmp_path / "m"
    assert provider.llama_cpp_dir == tmp_path / "l"
    monkeypatch.delenv("LANGKREYOLLA_ASR_MODEL_DIR")
    monkeypatch.delenv("LANGKREYOLLA_LLAMA_CPP_DIR")
    defaults = Settings(_env_file=None)
    assert defaults.asr_model_dir is None and defaults.llama_cpp_dir is None
