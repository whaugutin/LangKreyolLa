"""Cloud language model providers: Groq (default) and Gemini (fallback).

NOT TESTED AGAINST THE REAL APIs: only with simulated HTTP responses
(`httpx.MockTransport`). Request formats follow the public documentation and
must be checked with a real key before the demo.

Rules:
- The key comes from the settings (`.env`), never from the code. It is sent
  in a header, never in the URL, and never logged or put in an error message.
- Both providers are `is_cloud = True`: the UI must tell the user that the
  question and the answer of the current field leave the computer.
- `is_available()` only checks that a key is configured; it never calls the
  network.
- Errors never quote the response body (it may echo the user's text).
- The provider is chosen once (`provider_from_settings`): Groq if its key is
  set, else Gemini, else `LanguageModelUnavailableError`. There is no silent
  switch from one service to another during a session.
"""

import logging

import httpx
from pydantic import SecretStr

from app.config import get_settings
from app.intelligence.providers import (
    LanguageModelProvider,
    LanguageModelRateLimitError,
    LanguageModelResponseError,
    LanguageModelTimeoutError,
    LanguageModelUnavailableError,
)

logger = logging.getLogger("langkreyolla.intelligence.cloud_providers")

TIMEOUT_SECONDS = 8.0
MAX_OUTPUT_TOKENS = 1024


def _secret(value: SecretStr | str | None) -> SecretStr | None:
    if isinstance(value, str):
        value = SecretStr(value)
    if value is None or not value.get_secret_value().strip():
        return None
    return value


class _HttpLanguageModel(LanguageModelProvider):
    """Shared HTTP plumbing: client, timeout and error mapping."""

    is_cloud = True

    def __init__(
        self,
        api_key: SecretStr | str | None,
        *,
        model: str,
        client: httpx.Client | None = None,
        timeout: float = TIMEOUT_SECONDS,
    ) -> None:
        self._api_key = _secret(api_key)
        self.model = model
        self.timeout = timeout
        self._client = client

    def __repr__(self) -> str:  # never show the key
        return f"{type(self).__name__}(model={self.model!r}, key_set={self._api_key is not None})"

    def is_available(self) -> bool:
        """True if a key is configured. Does not contact the service."""
        return self._api_key is not None

    def _key(self) -> str:
        if self._api_key is None:
            raise LanguageModelUnavailableError(f"{self.name}: no API key configured")
        return self._api_key.get_secret_value()

    def _http(self) -> httpx.Client:
        if self._client is None:
            self._client = httpx.Client(timeout=httpx.Timeout(self.timeout))
        return self._client

    def _post(self, url: str, headers: dict[str, str], body: dict[str, object]) -> dict:
        try:
            response = self._http().post(url, headers=headers, json=body, timeout=self.timeout)
        except httpx.TimeoutException as exc:
            raise LanguageModelTimeoutError(
                f"{self.name}: no answer within {self.timeout:g} s"
            ) from exc
        except httpx.HTTPError as exc:
            raise LanguageModelUnavailableError(
                f"{self.name}: network error ({type(exc).__name__})"
            ) from exc

        code = response.status_code
        if code in (401, 403):
            raise LanguageModelUnavailableError(
                f"{self.name}: API key refused (HTTP {code})"
            )
        if code == 429:
            raise LanguageModelRateLimitError(f"{self.name}: usage limit reached (HTTP 429)")
        if code >= 500:
            raise LanguageModelUnavailableError(f"{self.name}: service error (HTTP {code})")
        if code >= 400:
            # Includes Groq's 400 when the model output fails JSON mode:
            # treated as an unusable answer, so the caller retries once.
            raise LanguageModelResponseError(f"{self.name}: request refused (HTTP {code})")
        try:
            data = response.json()
        except ValueError as exc:
            raise LanguageModelResponseError(f"{self.name}: response is not JSON") from exc
        if not isinstance(data, dict):
            raise LanguageModelResponseError(f"{self.name}: unexpected response shape")
        return data


class GroqProvider(_HttpLanguageModel):
    """Groq, OpenAI-compatible chat completions API (default provider)."""

    name = "groq"
    URL = "https://api.groq.com/openai/v1/chat/completions"
    DEFAULT_MODEL = "openai/gpt-oss-120b"

    def __init__(
        self,
        api_key: SecretStr | str | None = None,
        *,
        model: str = DEFAULT_MODEL,
        client: httpx.Client | None = None,
        timeout: float = TIMEOUT_SECONDS,
    ) -> None:
        """Create the provider; without `api_key`, the key is read from settings."""
        if api_key is None:
            api_key = get_settings().groq_api_key
        super().__init__(api_key, model=model, client=client, timeout=timeout)

    def _generate(self, system_prompt: str, user_prompt: str, *, json_mode: bool) -> str:
        body: dict[str, object] = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "temperature": 0,
            "max_completion_tokens": MAX_OUTPUT_TOKENS,
            "reasoning_effort": "low",
        }
        if json_mode:
            body["response_format"] = {"type": "json_object"}
        headers = {"Authorization": f"Bearer {self._key()}"}
        data = self._post(self.URL, headers, body)
        try:
            content = data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise LanguageModelResponseError(f"{self.name}: no message in response") from exc
        if not isinstance(content, str):
            raise LanguageModelResponseError(f"{self.name}: no text in response")
        return content


class GeminiProvider(_HttpLanguageModel):
    """Google AI Studio (Gemini API), used when no Groq key is configured."""

    name = "gemini"
    BASE_URL = "https://generativelanguage.googleapis.com/v1beta/models"
    # To check against the models available on the demo day.
    DEFAULT_MODEL = "gemini-2.5-flash"

    def __init__(
        self,
        api_key: SecretStr | str | None = None,
        *,
        model: str = DEFAULT_MODEL,
        client: httpx.Client | None = None,
        timeout: float = TIMEOUT_SECONDS,
    ) -> None:
        """Create the provider; without `api_key`, the key is read from settings."""
        if api_key is None:
            api_key = get_settings().gemini_api_key
        super().__init__(api_key, model=model, client=client, timeout=timeout)

    def _generate(self, system_prompt: str, user_prompt: str, *, json_mode: bool) -> str:
        config: dict[str, object] = {
            "temperature": 0,
            "maxOutputTokens": MAX_OUTPUT_TOKENS,
            "thinkingConfig": {"thinkingBudget": 0},
        }
        if json_mode:
            config["responseMimeType"] = "application/json"
        body: dict[str, object] = {
            "systemInstruction": {"parts": [{"text": system_prompt}]},
            "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
            "generationConfig": config,
        }
        headers = {"x-goog-api-key": self._key()}
        data = self._post(f"{self.BASE_URL}/{self.model}:generateContent", headers, body)
        try:
            parts = data["candidates"][0]["content"]["parts"]
            texts = [p["text"] for p in parts if isinstance(p.get("text"), str) and not p.get("thought")]
        except (KeyError, IndexError, TypeError, AttributeError) as exc:
            # No candidate: the prompt was blocked or the answer was cut off.
            raise LanguageModelResponseError(f"{self.name}: no candidate in response") from exc
        if not texts:
            raise LanguageModelResponseError(f"{self.name}: no text in response")
        return "".join(texts)


def provider_from_settings(settings=None) -> LanguageModelProvider:
    """Return Groq if its key is set, else Gemini, else raise.

    Raises:
        LanguageModelUnavailableError: no key configured.
    """
    settings = settings if settings is not None else get_settings()
    if _secret(settings.groq_api_key):
        provider: LanguageModelProvider = GroqProvider(settings.groq_api_key)
    elif _secret(settings.gemini_api_key):
        provider = GeminiProvider(settings.gemini_api_key)
    else:
        raise LanguageModelUnavailableError(
            "no language model configured: set LANGKREYOLLA_GROQ_API_KEY or "
            "LANGKREYOLLA_GEMINI_API_KEY in .env"
        )
    logger.info("language model selected: provider=%s cloud=%s", provider.name, provider.is_cloud)
    return provider
