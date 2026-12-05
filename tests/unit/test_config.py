import os

import pytest
from pydantic import ValidationError

from app.config import Settings


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    for key in list(os.environ):
        if key.startswith("LANGKREYOLLA_"):
            monkeypatch.delenv(key)


def test_defaults():
    s = Settings(_env_file=None)
    assert s.backend_host == "127.0.0.1"
    assert s.backend_port == 8765
    assert s.log_level == "INFO"
    assert s.groq_api_key is None
    assert s.backend_url == "http://127.0.0.1:8765"


def test_backend_must_be_loopback(monkeypatch):
    monkeypatch.setenv("LANGKREYOLLA_BACKEND_HOST", "0.0.0.0")
    with pytest.raises(ValidationError):
        Settings(_env_file=None)


def test_log_level_is_validated(monkeypatch):
    monkeypatch.setenv("LANGKREYOLLA_LOG_LEVEL", "loud")
    with pytest.raises(ValidationError):
        Settings(_env_file=None)


def test_empty_key_is_none(monkeypatch):
    monkeypatch.setenv("LANGKREYOLLA_GROQ_API_KEY", "")
    assert Settings(_env_file=None).groq_api_key is None


def test_key_is_secret(monkeypatch):
    monkeypatch.setenv("LANGKREYOLLA_GROQ_API_KEY", "gsk_test_value")
    s = Settings(_env_file=None)
    assert "gsk_test_value" not in repr(s)
    assert s.groq_api_key.get_secret_value() == "gsk_test_value"