"""Provider interfaces for language models and language detection (Member 3)."""

from abc import abstractmethod

from app.models.provider_base import Provider


class LanguageModelProvider(Provider):
    """A text-generation model (Groq by default, Gemini as fallback)."""

    @abstractmethod
    def generate(
        self, system_prompt: str, user_prompt: str, *, json_mode: bool = False
    ) -> str:
        """Return the raw model text. The caller validates any JSON with Pydantic."""


class LanguageDetectionProvider(Provider):
    @abstractmethod
    def detect(self, text: str) -> str | None:
        """Return an ISO 639-1 code, or None if the language is unknown."""