"""Common base for every replaceable provider (LLM, ASR, TTS, detection)."""

from abc import ABC, abstractmethod


class Provider(ABC):
    """Base class: each provider declares a name and whether it uses the cloud.

    Rules: never claim a model is local unless it is; never switch silently
    to a paid cloud provider; never log sensitive content.
    """

    name: str = "unnamed"
    is_cloud: bool = False

    @abstractmethod
    def is_available(self) -> bool:
        """Return True if the provider can be used right now."""