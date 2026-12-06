"""Voice folders found next to the project without any .env line."""

from app.config import Settings
from app.main import VOICE_DEFAULT_DIRS, with_voice_defaults


def _settings(monkeypatch, **env):
    for key in VOICE_DEFAULT_DIRS:
        monkeypatch.delenv(f"LANGKREYOLLA_{key.upper()}", raising=False)
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    return Settings(_env_file=None)


def test_existing_folders_are_used(monkeypatch, tmp_path):
    for folder in VOICE_DEFAULT_DIRS.values():
        (tmp_path / folder).mkdir(parents=True)
    result = with_voice_defaults(_settings(monkeypatch), tmp_path)
    for key, folder in VOICE_DEFAULT_DIRS.items():
        assert getattr(result, key) == str(tmp_path / folder)


def test_missing_folders_stay_unset(monkeypatch, tmp_path):
    settings = _settings(monkeypatch)
    result = with_voice_defaults(settings, tmp_path)
    assert all(getattr(result, key) is None for key in VOICE_DEFAULT_DIRS)


def test_env_value_wins(monkeypatch, tmp_path):
    for folder in VOICE_DEFAULT_DIRS.values():
        (tmp_path / folder).mkdir(parents=True)
    settings = _settings(monkeypatch, LANGKREYOLLA_TTS_MODEL_DIR="elsewhere")
    assert with_voice_defaults(settings, tmp_path).tts_model_dir == "elsewhere"
