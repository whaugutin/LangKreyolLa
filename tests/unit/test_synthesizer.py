"""Speech synthesis, offline: no model, no pocket-tts, no real sound, no network."""

import io
import logging
import socket
import threading
import wave

import pytest

from app.config import Settings
from app.speech import synthesizer
from app.speech.providers import SpeechSynthesisProvider
from app.speech.synthesizer import (
    MAX_TEXT_CHARS,
    PocketTtsProvider,
    Speaker,
    SpeakResult,
    SpeechSynthesisBusyError,
    SpeechSynthesisError,
    SpeechSynthesisUnavailableError,
    provider_from_settings,
    wav_bytes,
)

SECRET_TEXT = "Mwen rele Jak Bontan, mwen fèt douz me"


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def blocked(*args, **kwargs):
        raise AssertionError("network access attempted")

    monkeypatch.setattr(socket, "socket", blocked)
    monkeypatch.setattr(socket, "create_connection", blocked)


class FakeModel:
    """Stands in for pocket-tts' TTSModel: yields float chunks."""

    sample_rate = 24000

    def __init__(self, chunks=None, error=None, gate=None):
        self.chunks = chunks if chunks is not None else [[0.0, 0.5], [-0.5, 1.0]]
        self.error = error
        self.gate = gate
        self.texts = []

    def generate_audio_stream(self, voice_state, text, stop=None):
        self.texts.append(text)
        if self.gate is not None:
            self.gate.wait(timeout=5)
        if self.error is not None:
            raise self.error
        yield from self.chunks


def _model_dir(tmp_path, voice="female1", files=("model.safetensors", "tokenizer.json", "config.template.yaml")):
    for name in files:
        (tmp_path / name).write_bytes(b"x")
    (tmp_path / "voices").mkdir()
    if voice:
        (tmp_path / "voices" / f"{voice}.safetensors").write_bytes(b"x")
    return tmp_path


def _provider(tmp_path, model=None, **kwargs):
    model = model or FakeModel()
    loads = []

    def loader(model_dir, voice_path):
        loads.append((model_dir, voice_path))
        return model, "voice-state"

    provider = PocketTtsProvider(_model_dir(tmp_path), "female1", loader=loader, **kwargs)
    provider.loads = loads
    return provider


# --- wav_bytes ----------------------------------------------------------------------------


def test_wav_bytes_is_16_bit_mono():
    data = wav_bytes([0.0, 0.5, -0.5, 1.0, -1.0], 24000)
    with wave.open(io.BytesIO(data)) as wav:
        assert wav.getnchannels() == 1
        assert wav.getsampwidth() == 2
        assert wav.getframerate() == 24000
        assert wav.getnframes() == 5
        frames = wav.readframes(5)
    values = [int.from_bytes(frames[i : i + 2], "little", signed=True) for i in range(0, 10, 2)]
    assert values == [0, 16383, -16383, 32767, -32767]


def test_wav_bytes_clips_out_of_range_values():
    data = wav_bytes([3.0, -7.0], 16000)
    with wave.open(io.BytesIO(data)) as wav:
        frames = wav.readframes(2)
    assert frames == (32767).to_bytes(2, "little", signed=True) + (-32767).to_bytes(
        2, "little", signed=True
    )


def test_wav_bytes_accepts_tolist_objects():
    class Array:
        def tolist(self):
            return [0.25, -0.25]

    assert wav_bytes(Array(), 8000)[:4] == b"RIFF"


@pytest.mark.parametrize("rate", [0, -1, 24000.0])
def test_wav_bytes_rejects_bad_sample_rate(rate):
    with pytest.raises(ValueError):
        wav_bytes([0.0], rate)


# --- provider identity and availability ----------------------------------------------------


def test_provider_is_local_and_follows_the_interface():
    assert issubclass(PocketTtsProvider, SpeechSynthesisProvider)
    assert PocketTtsProvider.name == "pocket-tts-kreyol"
    assert PocketTtsProvider.is_cloud is False


def test_unavailable_without_the_package(tmp_path, monkeypatch):
    monkeypatch.setattr(synthesizer.importlib.util, "find_spec", lambda name: None)
    provider = PocketTtsProvider(_model_dir(tmp_path))
    assert provider.is_available() is False
    assert "pocket-tts" in provider.unavailable_reason()


@pytest.mark.parametrize("model_dir", [None, "", "   "])
def test_unavailable_without_model_dir(model_dir):
    provider = PocketTtsProvider(model_dir, loader=lambda d, v: (None, None))
    assert provider.is_available() is False


def test_unavailable_if_folder_missing(tmp_path):
    provider = PocketTtsProvider(tmp_path / "nope", loader=lambda d, v: (None, None))
    assert provider.is_available() is False
    assert provider.unavailable_reason() == "the model folder does not exist"


def test_unavailable_if_a_model_file_is_missing(tmp_path):
    model_dir = _model_dir(tmp_path, files=("model.safetensors", "config.template.yaml"))
    provider = PocketTtsProvider(model_dir, loader=lambda d, v: (None, None))
    assert provider.is_available() is False
    assert "tokenizer.json" in provider.unavailable_reason()


def test_unavailable_if_voice_missing(tmp_path):
    provider = PocketTtsProvider(_model_dir(tmp_path), "man3", loader=lambda d, v: (None, None))
    assert provider.unavailable_reason() == "voice file not found"


@pytest.mark.parametrize("voice", ["../model", "a/b", "", "x" * 65])
def test_invalid_voice_names_are_refused(tmp_path, voice):
    provider = PocketTtsProvider(_model_dir(tmp_path), voice, loader=lambda d, v: (None, None))
    assert provider.is_available() is False


def test_is_available_never_raises(tmp_path, monkeypatch):
    def boom(name):
        raise RuntimeError("broken import system")

    monkeypatch.setattr(synthesizer.importlib.util, "find_spec", boom)
    provider = PocketTtsProvider(_model_dir(tmp_path))
    assert provider.is_available() is False


def test_relative_model_dir_is_resolved_from_project_root():
    provider = PocketTtsProvider("models/fatiman-tts-v1")
    assert provider.model_dir == synthesizer.PROJECT_ROOT / "models" / "fatiman-tts-v1"


def test_nothing_is_loaded_at_construction_or_availability_check(tmp_path):
    provider = _provider(tmp_path)
    assert provider.is_available() is True
    assert provider.is_loaded is False
    assert provider.loads == []


# --- synthesize -------------------------------------------------------------------------------


def test_synthesize_returns_wav_and_loads_once(tmp_path):
    provider = _provider(tmp_path)
    first = provider.synthesize("Ki travay ou fè kounye a?")
    provider.synthesize("Bonjou")
    with wave.open(io.BytesIO(first)) as wav:
        assert wav.getnframes() == 4 and wav.getframerate() == 24000
    assert len(provider.loads) == 1
    assert provider.last_first_audio_seconds is not None


@pytest.mark.parametrize("language", ["en", "fr", "HT", "", None])
def test_other_languages_are_refused(tmp_path, language):
    provider = _provider(tmp_path)
    with pytest.raises(SpeechSynthesisError):
        provider.synthesize("Hello", language=language)
    assert provider.loads == []


@pytest.mark.parametrize("text", ["", "   \n", None])
def test_empty_text_is_refused(tmp_path, text):
    with pytest.raises(SpeechSynthesisError):
        _provider(tmp_path).synthesize(text)


def test_too_long_text_is_refused(tmp_path):
    provider = _provider(tmp_path)
    provider.synthesize("a" * MAX_TEXT_CHARS)
    with pytest.raises(SpeechSynthesisError, match="too long"):
        provider.synthesize("a" * (MAX_TEXT_CHARS + 1))


def test_unavailable_provider_raises_unavailable(tmp_path):
    provider = PocketTtsProvider(tmp_path / "missing", loader=lambda d, v: (FakeModel(), None))
    with pytest.raises(SpeechSynthesisUnavailableError):
        provider.synthesize("Bonjou")


def test_loader_failure_is_unavailable_without_message_leak(tmp_path):
    def loader(model_dir, voice_path):
        raise OSError(f"cannot read {SECRET_TEXT}")

    provider = PocketTtsProvider(_model_dir(tmp_path), loader=loader)
    with pytest.raises(SpeechSynthesisUnavailableError) as info:
        provider.synthesize("Bonjou")
    assert "OSError" in str(info.value) and "Jak" not in str(info.value)


def test_generation_failure_is_reported(tmp_path):
    provider = _provider(tmp_path, model=FakeModel(error=RuntimeError(SECRET_TEXT)))
    with pytest.raises(SpeechSynthesisError) as info:
        provider.synthesize("Bonjou")
    assert "Jak" not in str(info.value)


def test_no_audio_is_an_error(tmp_path):
    with pytest.raises(SpeechSynthesisError, match="no audio"):
        _provider(tmp_path, model=FakeModel(chunks=[])).synthesize("Bonjou")


def test_two_simultaneous_syntheses_are_refused(tmp_path):
    gate = threading.Event()
    provider = _provider(tmp_path, model=FakeModel(gate=gate))
    worker = threading.Thread(target=provider.synthesize, args=("Bonjou",))
    worker.start()
    try:
        for _ in range(200):  # wait until the worker holds the lock
            if provider._lock.locked():
                break
            threading.Event().wait(0.01)
        with pytest.raises(SpeechSynthesisBusyError):
            provider.synthesize("Bonswa")
    finally:
        gate.set()
        worker.join(timeout=5)
    assert provider.synthesize("Bonswa")[:4] == b"RIFF"  # lock released


def test_stop_sets_the_event_passed_to_the_model(tmp_path):
    seen = {}

    class Model(FakeModel):
        def generate_audio_stream(self, voice_state, text, stop=None):
            seen["stop"] = stop
            yield [0.1]

    provider = _provider(tmp_path, model=Model())
    provider.synthesize("Bonjou")
    provider.stop()
    assert seen["stop"].is_set()
    provider.synthesize("Bonjou")
    assert not seen["stop"].is_set()  # cleared for the next synthesis


def test_text_never_appears_in_logs(tmp_path, caplog):
    provider = _provider(tmp_path)
    with caplog.at_level(logging.DEBUG):
        provider.synthesize(SECRET_TEXT)
        Speaker(provider, lambda b: (_ for _ in ()).throw(RuntimeError(SECRET_TEXT))).speak(
            SECRET_TEXT
        )
    assert "tts done" in caplog.text
    for word in ("Jak", "Bontan", "douz"):
        assert word not in caplog.text


# --- Speaker ------------------------------------------------------------------------------------


def test_speaker_plays_audio(tmp_path):
    played = []
    result = Speaker(_provider(tmp_path), played.append).speak("Bonjou")
    assert result == SpeakResult(True)
    assert played and played[0][:4] == b"RIFF"


def test_speaker_disabled_does_nothing(tmp_path):
    provider = _provider(tmp_path)
    played = []
    result = Speaker(provider, played.append, enabled=False).speak("Bonjou")
    assert result.ok is False and "désactivée" in result.message
    assert played == [] and provider.loads == []


@pytest.mark.parametrize(
    "make",
    [
        lambda tmp: None,  # no provider
        lambda tmp: PocketTtsProvider(tmp / "missing"),  # model missing
        lambda tmp: _provider(tmp, model=FakeModel(error=RuntimeError("x"))),  # generation fails
        lambda tmp: _provider(tmp, model=FakeModel(chunks=[])),  # no audio
    ],
)
def test_speaker_never_raises_and_says_text_stays(tmp_path, make):
    result = Speaker(make(tmp_path), lambda b: None).speak("Bonjou")
    assert result.ok is False
    assert "Le texte reste affiché" in result.message


def test_speaker_reports_playback_failure(tmp_path):
    def play(data):
        raise OSError("no audio device")

    result = Speaker(_provider(tmp_path), play).speak("Bonjou")
    assert result.ok is False and "lecture audio a échoué" in result.message


def test_speaker_survives_a_provider_that_raises_anything():
    class Broken(SpeechSynthesisProvider):
        name = "broken"

        def is_available(self):
            raise RuntimeError("bug")

        def synthesize(self, text, language="ht"):
            raise RuntimeError("bug")

    result = Speaker(Broken(), lambda b: None).speak("Bonjou")
    assert result.ok is False and "Le texte reste affiché" in result.message


def test_speaker_refused_language_and_empty_text(tmp_path):
    speaker = Speaker(_provider(tmp_path), lambda b: None)
    assert speaker.speak("").ok is False
    assert speaker.speak("a" * (MAX_TEXT_CHARS + 1)).ok is False


def test_speaker_stop_never_raises(tmp_path):
    def broken_stop():
        raise OSError("x")

    Speaker(_provider(tmp_path), lambda b: None, stop_playback=broken_stop).stop()
    Speaker(None, lambda b: None).stop()


# --- settings -----------------------------------------------------------------------------------


def test_settings_defaults(monkeypatch):
    monkeypatch.delenv("LANGKREYOLLA_TTS_MODEL_DIR", raising=False)
    monkeypatch.delenv("LANGKREYOLLA_TTS_VOICE", raising=False)
    settings = Settings(_env_file=None)
    assert settings.tts_model_dir is None
    assert settings.tts_voice == "female1"
    provider = provider_from_settings(settings)
    assert provider.model_dir is None and provider.voice == "female1"
    assert provider.is_available() is False


def test_settings_from_environment(monkeypatch, tmp_path):
    monkeypatch.setenv("LANGKREYOLLA_TTS_MODEL_DIR", str(tmp_path))
    monkeypatch.setenv("LANGKREYOLLA_TTS_VOICE", "man3")
    settings = Settings(_env_file=None)
    assert settings.tts_model_dir == str(tmp_path)
    assert settings.tts_voice == "man3"
    provider = provider_from_settings(settings)
    assert provider.model_dir == tmp_path and provider.voice == "man3"


def test_importing_the_module_does_not_import_torch():
    import sys

    assert "pocket_tts" not in sys.modules
    assert "torch" not in sys.modules


# --- config encoding (pocket-tts reads YAML with the default encoding) -------------------------


def test_ascii_config_survives_a_cp1252_reader(tmp_path):
    yaml = pytest.importorskip("yaml")  # only installed with the optional voice extra
    template = (
        "weights_path: @MODEL_DIR@/model.safetensors\n"
        "replace_characters:\n  '“': ''\n  '«': ''\n  '’': \"'\"\n"
    )
    text = synthesizer.ascii_config(template, tmp_path)
    assert text.isascii()
    config = yaml.safe_load(text.encode("ascii").decode("cp1252"))
    assert config["weights_path"] == f"{tmp_path.resolve().as_posix()}/model.safetensors"
    assert config["replace_characters"] == {"“": "", "«": "", "’": "'"}


# --- cached fixed texts (startup greeting) -----------------------------------------------------


class _CountingProvider:
    name = "count"
    is_cloud = False

    def __init__(self):
        self.calls = 0

    def is_available(self):
        return True

    def synthesize(self, text, language="ht"):
        self.calls += 1
        return wav_bytes([0.0] * 240, 24000)


def test_greeting_is_synthesized_once_then_read_from_cache(tmp_path):
    played = []
    provider = _CountingProvider()
    speaker = Speaker(provider, played.append)
    cache = tmp_path / "cache" / "greeting.wav"
    assert speaker.speak("Bonjou", cache=cache).ok
    assert speaker.speak("Bonjou", cache=cache).ok
    assert provider.calls == 1 and cache.is_file() and len(played) == 2
    assert played[0] == played[1]
