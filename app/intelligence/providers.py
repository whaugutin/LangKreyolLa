"""Provider interfaces for language models and language detection (Member 3).

`LanguageModelProvider.generate()` is a template method: it validates the
call, measures it, logs metadata only (never prompt or response text) and
turns unexpected failures into `LanguageModelError`. Concrete providers
(fake, Groq, Gemini) implement `_generate()`.
"""

import logging
import time
from abc import abstractmethod

from app.models.provider_base import Provider

logger = logging.getLogger("langkreyolla.intelligence.providers")


class LanguageModelError(Exception):
    """Base error for every language model failure.

    Messages must describe the problem without quoting prompts, answers or keys.
    """


class LanguageModelUnavailableError(LanguageModelError):
    """The provider cannot be used (missing key, service down, disabled)."""


class LanguageModelRateLimitError(LanguageModelUnavailableError):
    """The provider refused the call because a usage limit was reached (HTTP 429)."""


class LanguageModelTimeoutError(LanguageModelError):
    """The provider did not answer within the allowed time."""


class LanguageModelResponseError(LanguageModelError):
    """The provider answered, but the answer is unusable (empty, wrong type)."""


class LanguageModelProvider(Provider):
    """A text-generation model (Groq by default, Gemini as fallback).

    Subclasses set `name` and `is_cloud`, and implement `is_available()` and
    `_generate()`. Callers use `generate()` and validate any JSON with Pydantic:
    a provider's JSON mode is a hint, never a guarantee.
    """

    def generate(
        self, system_prompt: str, user_prompt: str, *, json_mode: bool = False
    ) -> str:
        """Return the raw model text.

        Raises:
            ValueError: if a prompt is empty or not a string.
            LanguageModelError: for any provider failure (subclasses give detail).
        """
        if not isinstance(system_prompt, str) or not system_prompt.strip():
            raise ValueError("system_prompt must be a non-empty string")
        if not isinstance(user_prompt, str) or not user_prompt.strip():
            raise ValueError("user_prompt must be a non-empty string")

        start = time.perf_counter()
        try:
            text = self._generate(system_prompt, user_prompt, json_mode=json_mode)
        except LanguageModelError as exc:
            logger.warning(
                "provider=%s cloud=%s failed: %s",
                self.name,
                self.is_cloud,
                type(exc).__name__,
            )
            raise
        except Exception as exc:
            # The original message may quote content: keep only the type name,
            # and chain the exception for debugging.
            logger.warning(
                "provider=%s cloud=%s unexpected failure: %s",
                self.name,
                self.is_cloud,
                type(exc).__name__,
            )
            raise LanguageModelError(
                f"{self.name}: unexpected {type(exc).__name__}"
            ) from exc

        if not isinstance(text, str):
            raise LanguageModelResponseError(f"{self.name}: response is not text")
        if not text.strip():
            raise LanguageModelResponseError(f"{self.name}: empty response")

        logger.info(
            "provider=%s cloud=%s json_mode=%s prompt_chars=%d response_chars=%d "
            "duration_ms=%d",
            self.name,
            self.is_cloud,
            json_mode,
            len(system_prompt) + len(user_prompt),
            len(text),
            round((time.perf_counter() - start) * 1000),
        )
        return text

    @abstractmethod
    def _generate(self, system_prompt: str, user_prompt: str, *, json_mode: bool) -> str:
        """Call the model and return its raw text.

        Raise a `LanguageModelError` subclass for known failures.
        """


class LanguageDetectionProvider(Provider):
    @abstractmethod
    def detect(self, text: str) -> str | None:
        """Return an ISO 639-1 code, or None if the language is unknown."""
