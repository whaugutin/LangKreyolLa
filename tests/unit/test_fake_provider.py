import logging
import socket

import pytest

from app.intelligence.fake_provider import FakeCall, FakeLanguageModelProvider
from app.intelligence.providers import (
    LanguageModelError,
    LanguageModelProvider,
    LanguageModelResponseError,
    LanguageModelTimeoutError,
    LanguageModelUnavailableError,
)

SYSTEM = "Explain the question in Haitian Creole."
USER = "What is your current occupation?"


@pytest.fixture
def no_network(monkeypatch):
    """Fail the test if anything tries to open a socket."""

    def _blocked(*args, **kwargs):
        raise AssertionError("network access attempted")

    monkeypatch.setattr(socket, "socket", _blocked)
    monkeypatch.setattr(socket, "create_connection", _blocked)


def test_is_a_local_language_model_provider():
    fake = FakeLanguageModelProvider()
    assert isinstance(fake, LanguageModelProvider)
    assert fake.name == "fake"
    assert fake.is_cloud is False
    assert fake.is_available() is True


def test_works_without_key_or_network(no_network, monkeypatch):
    monkeypatch.delenv("LANGKREYOLLA_GROQ_API_KEY", raising=False)
    monkeypatch.delenv("LANGKREYOLLA_GEMINI_API_KEY", raising=False)
    fake = FakeLanguageModelProvider(responses=["Ki travay ou fè kounye a?"])
    assert fake.generate(SYSTEM, USER) == "Ki travay ou fè kounye a?"


def test_scripted_responses_are_returned_in_order():
    fake = FakeLanguageModelProvider(responses=["first", "second"])
    assert fake.generate(SYSTEM, USER) == "first"
    assert fake.generate(SYSTEM, USER) == "second"
    assert fake.pending_responses == 0


def test_default_response_once_script_is_empty():
    fake = FakeLanguageModelProvider(responses=["only"])
    fake.generate(SYSTEM, USER)
    assert fake.generate(SYSTEM, USER, json_mode=True) == "{}"


def test_custom_default_response():
    fake = FakeLanguageModelProvider(default_response="Mwen pa konnen.")
    assert fake.generate(SYSTEM, USER) == "Mwen pa konnen."


def test_queue_appends_responses():
    fake = FakeLanguageModelProvider()
    fake.queue("a", "b")
    assert fake.pending_responses == 2
    assert fake.generate(SYSTEM, USER) == "a"


def test_responder_receives_prompts_and_takes_precedence():
    seen = []

    def responder(system, user, json_mode):
        seen.append((system, user, json_mode))
        return '{"normalized_value": "x"}' if json_mode else "text"

    fake = FakeLanguageModelProvider(responses=["ignored"], responder=responder)
    assert fake.generate(SYSTEM, USER, json_mode=True) == '{"normalized_value": "x"}'
    assert seen == [(SYSTEM, USER, True)]
    assert fake.pending_responses == 1


def test_records_calls_for_assertions():
    fake = FakeLanguageModelProvider(responses=["ok"])
    fake.generate(SYSTEM, USER, json_mode=True)
    assert fake.call_count == 1
    assert fake.calls[0] == FakeCall(SYSTEM, USER, True)


def test_can_return_invalid_json_unchanged():
    # The fake does not validate: the caller's Pydantic validation must catch it.
    fake = FakeLanguageModelProvider(responses=['{"normalized_value": '])
    assert fake.generate(SYSTEM, USER, json_mode=True) == '{"normalized_value": '


def test_unavailable_provider_raises():
    fake = FakeLanguageModelProvider(available=False)
    assert fake.is_available() is False
    with pytest.raises(LanguageModelUnavailableError):
        fake.generate(SYSTEM, USER)
    assert fake.call_count == 0


@pytest.mark.parametrize(
    "error",
    [LanguageModelTimeoutError("fake: timeout"), LanguageModelUnavailableError("down")],
)
def test_scripted_provider_errors_are_raised_as_is(error):
    fake = FakeLanguageModelProvider(responses=[error, "after"])
    with pytest.raises(type(error)):
        fake.generate(SYSTEM, USER)
    assert fake.generate(SYSTEM, USER) == "after"


def test_unexpected_exception_is_wrapped_without_its_message():
    fake = FakeLanguageModelProvider(responses=[RuntimeError("answer=Jean Pierre")])
    with pytest.raises(LanguageModelError) as info:
        fake.generate(SYSTEM, USER)
    assert "Jean" not in str(info.value)
    assert isinstance(info.value.__cause__, RuntimeError)


@pytest.mark.parametrize("bad", ["", "   \n"])
def test_empty_response_is_rejected(bad):
    fake = FakeLanguageModelProvider(responses=[bad])
    with pytest.raises(LanguageModelResponseError):
        fake.generate(SYSTEM, USER)


def test_non_text_response_is_rejected():
    fake = FakeLanguageModelProvider(responder=lambda s, u, j: None)
    with pytest.raises(LanguageModelResponseError):
        fake.generate(SYSTEM, USER)


@pytest.mark.parametrize(
    ("system", "user"), [("", USER), ("  ", USER), (SYSTEM, ""), (SYSTEM, None)]
)
def test_empty_prompts_are_refused_before_calling(system, user):
    fake = FakeLanguageModelProvider(responses=["ok"])
    with pytest.raises(ValueError):
        fake.generate(system, user)
    assert fake.call_count == 0


def test_logs_metadata_but_never_content(caplog):
    secret_answer = "Mwen rele Jean Pierre, mwen fèt 12 me 1990"
    fake = FakeLanguageModelProvider(responses=[secret_answer])
    with caplog.at_level(logging.INFO, logger="langkreyolla"):
        fake.generate(SYSTEM, "Answer: Jean Pierre")
    text = caplog.text
    assert "provider=fake" in text
    assert "cloud=False" in text
    assert "Jean" not in text
    assert "Pierre" not in text
    assert SYSTEM not in text


def test_failure_logs_do_not_leak_content(caplog):
    fake = FakeLanguageModelProvider(responses=[RuntimeError("value=SECRET42")])
    with caplog.at_level(logging.WARNING, logger="langkreyolla"):
        with pytest.raises(LanguageModelError):
            fake.generate(SYSTEM, USER)
    assert "SECRET42" not in caplog.text
    assert "RuntimeError" in caplog.text
