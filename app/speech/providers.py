"""Provider interfaces for speech recognition and synthesis (Member 3)."""

from abc import abstractmethod

from app.models.provider_base import Provider
from app.models.schemas import SpeechResponse


class SpeechRecognitionProvider(Provider):
    @abstractmethod
    def transcribe(self, audio: bytes, language: str | None = None) -> SpeechResponse:
        """Transcribe audio. Never fabricate text for unclear audio."""


class SpeechSynthesisProvider(Provider):
    @abstractmethod
    def synthesize(self, text: str, language: str = "ht") -> bytes:
        """Return audio bytes for the given text."""