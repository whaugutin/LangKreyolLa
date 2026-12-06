"""Groq and Gemini providers, tested ONLY with simulated HTTP responses.

No key, no network: every request goes to an `httpx.MockTransport`. These
tests do not prove that the real APIs accept the requests.
"""

import json
import logging
import socket
from types import SimpleNamespace

import httpx
import pytest
from pydantic import SecretStr

from app.intelligence import cloud_providers, form_interpreter
from app.intelligence.cloud_providers import GeminiProvider, GroqProvider, provider_from_settings
from app.intelligence.form_interpreter import get_provider, set_provider
from app.intelligence.providers import (
    LanguageModelError,
    LanguageModelRateLimitError,
    LanguageModelResponseError,
    LanguageModelTimeoutError,
    LanguageModelUnavailableError,
)

FAKE_KEY = "gsk_TEST_ONLY_not_a_real_key_123456"
SYSTEM = "Explain the question in Haitian Creole."
USER = "<form_data>{}</form_data>"


@pytest.fixture(autouse=True)
def no_network_and_no_real_keys(monkeypatch):
    def blocked(*args, **kwargs):
        raise AssertionError("network access attempted")

    monkeypatch.setattr(socket, "socket", blocked)
    monkeypatch.setattr(socket, "create_connection", blocked)
    no_keys = SimpleNamespace(groq_api_key=None, gemini_api_key=None)
    monkeypatch.setattr(cloud_providers, "get_settings", lambda: no_keys)
    set_provider(None)
    yield
    set_provider(None)


def _client(handler) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(handler))


def _reply(status: int = 200, payload: object = None, *, text: str | None = None):
    def handler(request: httpx.Request) -> httpx.Response:
        handler.requests.append(request)
        if text is not None:
            return httpx.Response(status, text=text)
        return httpx.Response(status, json=payload)

    handler.requests = []
    return handler


def _groq_ok(content: object = '{"explanation": "Ki travay ou fè?"}') -> dict:
    return {"choices": [{"message": {"role": "assistant", "content": content}}]}


def _gemini_ok(text: str = '{"explanation": "Ki travay ou fè?"}') -> dict:
    return {"candidates": [{"content": {"role": "model", "parts": [{"text": text}]}}]}


def _groq(handler) -> GroqProvider:
    return GroqProvider(FAKE_KEY, client=_client(handler))


def _gemini(handler) -> GeminiProvider:
    return GeminiProvider(FAKE_KEY, client=_client(handler))


# --- identity and availability ---------------------------------------------------------


@pytest.mark.parametrize("cls", [GroqProvider, GeminiProvider])
def test_cloud_providers_say_they_are_cloud(cls):
    assert cls.is_cloud is True


@pytest.mark.parametrize("cls", [GroqProvider, GeminiProvider])
@pytest.mark.parametrize("key", [None, "", "   "])
def test_unavailable_without_key(cls, key):
    provider = cls(key)
    assert provider.is_available() is False
    with pytest.raises(LanguageModelUnavailableError):
        provider.generate(SYSTEM, USER)


@pytest.mark.parametrize("cls", [GroqProvider, GeminiProvider])
def test_available_with_key_without_calling_the_network(cls):
    handler = _reply(200, {})
    provider = cls(SecretStr(FAKE_KEY), client=_client(handler))
    assert provider.is_available() is True
    assert handler.requests == []


def test_key_read_from_settings(monkeypatch):
    keys = SimpleNamespace(groq_api_key=SecretStr(FAKE_KEY), gemini_api_key=None)
    monkeypatch.setattr(cloud_providers, "get_settings", lambda: keys)
    assert GroqProvider().is_available() is True
    assert GeminiProvider().is_available() is False


@pytest.mark.parametrize("cls", [GroqProvider, GeminiProvider])
def test_key_never_in_repr(cls):
    assert FAKE_KEY not in repr(cls(FAKE_KEY))


# --- Groq --------------------------------------------------------------------------------


def test_groq_success_and_request_format():
    handler = _reply(200, _groq_ok())
    text = _groq(handler).generate(SYSTEM, USER, json_mode=True)
    assert text == '{"explanation": "Ki travay ou fè?"}'

    (request,) = handler.requests
    assert str(request.url) == "https://api.groq.com/openai/v1/chat/completions"
    assert request.headers["Authorization"] == f"Bearer {FAKE_KEY}"
    assert FAKE_KEY not in str(request.url)
    body = json.loads(request.content)
    assert body["model"] == "openai/gpt-oss-120b"
    assert body["messages"] == [
        {"role": "system", "content": SYSTEM},
        {"role": "user", "content": USER},
    ]
    assert body["temperature"] == 0
    assert body["response_format"] == {"type": "json_object"}


def test_groq_without_json_mode_has_no_response_format():
    handler = _reply(200, _groq_ok("text"))
    _groq(handler).generate(SYSTEM, USER)
    assert "response_format" not in json.loads(handler.requests[0].content)


def test_groq_timeout_is_8_seconds():
    assert GroqProvider(FAKE_KEY).timeout == 8.0
    assert GeminiProvider(FAKE_KEY).timeout == 8.0


# --- errors (both providers) --------------------------------------------------------------

PROVIDERS = [pytest.param(_groq, id="groq"), pytest.param(_gemini, id="gemini")]


@pytest.mark.parametrize("make", PROVIDERS)
def test_timeout(make):
    def handler(request):
        raise httpx.ReadTimeout("timed out", request=request)

    with pytest.raises(LanguageModelTimeoutError):
        make(handler).generate(SYSTEM, USER)


@pytest.mark.parametrize("make", PROVIDERS)
def test_network_error(make):
    def handler(request):
        raise httpx.ConnectError("no route", request=request)

    with pytest.raises(LanguageModelUnavailableError):
        make(handler).generate(SYSTEM, USER)


@pytest.mark.parametrize("make", PROVIDERS)
@pytest.mark.parametrize("status", [401, 403])
def test_key_refused(make, status):
    with pytest.raises(LanguageModelUnavailableError, match=str(status)):
        make(_reply(status, {"error": {"message": "Invalid API Key"}})).generate(SYSTEM, USER)


@pytest.mark.parametrize("make", PROVIDERS)
def test_rate_limited(make):
    with pytest.raises(LanguageModelRateLimitError):
        make(_reply(429, {"error": {"message": "Rate limit"}})).generate(SYSTEM, USER)


def test_rate_limit_is_a_kind_of_unavailability():
    assert issubclass(LanguageModelRateLimitError, LanguageModelUnavailableError)


@pytest.mark.parametrize("make", PROVIDERS)
@pytest.mark.parametrize("status", [500, 502, 503])
def test_server_error(make, status):
    with pytest.raises(LanguageModelUnavailableError):
        make(_reply(status, {"error": "boom"})).generate(SYSTEM, USER)


@pytest.mark.parametrize("make", PROVIDERS)
def test_bad_request_is_an_unusable_response(make):
    # Groq answers 400 when the model's output fails JSON mode.
    with pytest.raises(LanguageModelResponseError):
        make(_reply(400, {"error": {"code": "json_validate_failed"}})).generate(SYSTEM, USER)


@pytest.mark.parametrize(
    ("make", "payload"),
    [
        (_groq, _groq_ok("")),
        (_groq, _groq_ok("   ")),
        (_groq, _groq_ok(None)),
        (_groq, {"choices": []}),
        (_groq, {}),
        (_gemini, _gemini_ok("")),
        (_gemini, {"candidates": []}),
        (_gemini, {"promptFeedback": {"blockReason": "SAFETY"}}),
        (_gemini, {"candidates": [{"content": {"parts": []}}]}),
    ],
)
def test_empty_or_malformed_response(make, payload):
    with pytest.raises(LanguageModelResponseError):
        make(_reply(200, payload)).generate(SYSTEM, USER)


@pytest.mark.parametrize("make", PROVIDERS)
def test_body_that_is_not_json(make):
    with pytest.raises(LanguageModelResponseError):
        make(_reply(200, text="<html>gateway</html>")).generate(SYSTEM, USER)


@pytest.mark.parametrize("make", PROVIDERS)
def test_errors_and_logs_never_quote_the_body_or_the_key(make, caplog):
    body = {"error": {"message": "echo: Mwen rele Jean Pierre"}}
    with caplog.at_level(logging.DEBUG):
        with pytest.raises(LanguageModelError) as info:
            make(_reply(401, body)).generate(SYSTEM, USER)
    for secret in ("Jean", FAKE_KEY):
        assert secret not in str(info.value)
        assert secret not in caplog.text


# --- Gemini ------------------------------------------------------------------------------


def test_gemini_success_and_request_format():
    handler = _reply(200, _gemini_ok())
    text = _gemini(handler).generate(SYSTEM, USER, json_mode=True)
    assert text == '{"explanation": "Ki travay ou fè?"}'

    (request,) = handler.requests
    assert str(request.url) == (
        "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent"
    )
    assert request.headers["x-goog-api-key"] == FAKE_KEY
    assert FAKE_KEY not in str(request.url)
    body = json.loads(request.content)
    assert body["systemInstruction"] == {"parts": [{"text": SYSTEM}]}
    assert body["contents"] == [{"role": "user", "parts": [{"text": USER}]}]
    assert body["generationConfig"]["responseMimeType"] == "application/json"
    assert body["generationConfig"]["temperature"] == 0


def test_gemini_skips_thought_parts_and_joins_text():
    payload = {
        "candidates": [
            {"content": {"parts": [{"text": "thinking...", "thought": True}, {"text": '{"a"'}, {"text": ": 1}"}]}}
        ]
    }
    assert _gemini(_reply(200, payload)).generate(SYSTEM, USER) == '{"a": 1}'


# --- selection of the default provider --------------------------------------------------


def test_no_key_means_unavailable():
    with pytest.raises(LanguageModelUnavailableError, match="LANGKREYOLLA_GROQ_API_KEY"):
        provider_from_settings()
    with pytest.raises(LanguageModelUnavailableError):
        get_provider()


def test_groq_is_preferred():
    keys = SimpleNamespace(groq_api_key=SecretStr(FAKE_KEY), gemini_api_key=SecretStr(FAKE_KEY))
    assert isinstance(provider_from_settings(keys), GroqProvider)


def test_gemini_is_the_fallback():
    keys = SimpleNamespace(groq_api_key=None, gemini_api_key=SecretStr(FAKE_KEY))
    assert isinstance(provider_from_settings(keys), GeminiProvider)


def test_get_provider_uses_the_configured_key_and_is_cloud(monkeypatch):
    keys = SimpleNamespace(groq_api_key=SecretStr(FAKE_KEY), gemini_api_key=None)
    monkeypatch.setattr(cloud_providers, "get_settings", lambda: keys)
    provider = get_provider()
    assert isinstance(provider, GroqProvider)
    assert provider.is_cloud is True
    assert get_provider() is provider  # built once
    assert form_interpreter._default is provider


def test_selection_log_names_provider_without_key(caplog):
    keys = SimpleNamespace(groq_api_key=SecretStr(FAKE_KEY), gemini_api_key=None)
    with caplog.at_level(logging.INFO, logger="langkreyolla"):
        provider_from_settings(keys)
    assert "provider=groq cloud=True" in caplog.text
    assert FAKE_KEY not in caplog.text


# --- end to end through interpret, still simulated ---------------------------------------


def test_interpret_through_groq_with_mock_transport():
    from app.intelligence.form_interpreter import interpret
    from app.models.schemas import FormField

    handler = _reply(200, _groq_ok('{"status": "ok", "value": "I am a computer science student."}'))
    set_provider(_groq(handler))
    field = FormField(
        field_id="occupation",
        question="What is your current occupation?",
        field_type="text",
        form_language="en",
    )
    result = interpret(field, "Mwen se etidyan nan enfòmatik.")
    assert result.normalized_value == "I am a computer science student."
    assert len(handler.requests) == 1
