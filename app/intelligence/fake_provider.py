"""Fake language model provider: no key, no network, fully deterministic.

Used by the tests of the whole team, and as a stand-in while no API key is
configured. It never pretends to understand anything: it returns exactly
what it was told to return.

Resolution order for each call:
1. `responder` (a function of the prompts), if given;
2. otherwise the next scripted response, in order; a scripted response may be
   an exception instance, which is raised to simulate a failure;
3. otherwise `default_response`.

Example:
    fake = FakeLanguageModelProvider(responses=["not json", '{"value": "x"}'])
"""

from collections import deque
from collections.abc import Callable, Iterable
from dataclasses import dataclass

from app.intelligence.providers import (
    LanguageModelError,
    LanguageModelProvider,
    LanguageModelUnavailableError,
)

Responder = Callable[[str, str, bool], str]
ScriptedResponse = str | Exception

DEFAULT_RESPONSE = "{}"


@dataclass(frozen=True)
class FakeCall:
    """One recorded call, kept in memory only (never logged)."""

    system_prompt: str
    user_prompt: str
    json_mode: bool


class FakeLanguageModelProvider(LanguageModelProvider):
    """Deterministic, local, offline `LanguageModelProvider` for tests and demos."""

    name = "fake"
    is_cloud = False

    def __init__(
        self,
        responses: Iterable[ScriptedResponse] | None = None,
        *,
        responder: Responder | None = None,
        default_response: str = DEFAULT_RESPONSE,
        available: bool = True,
    ) -> None:
        """Create the fake.

        Args:
            responses: scripted answers, consumed one per call.
            responder: function `(system_prompt, user_prompt, json_mode) -> str`;
                takes precedence over `responses`.
            default_response: answer once the script is empty (default "{}",
                which a strict schema rejects: callers then ask for clarification).
            available: False simulates a provider that cannot be used.
        """
        self._responses: deque[ScriptedResponse] = deque(responses or ())
        self._responder = responder
        self.default_response = default_response
        self.available = available
        self.calls: list[FakeCall] = []

    def is_available(self) -> bool:
        """Return the configured availability; never touches the network."""
        return self.available

    def queue(self, *responses: ScriptedResponse) -> None:
        """Append scripted responses (strings or exceptions to raise)."""
        self._responses.extend(responses)

    @property
    def pending_responses(self) -> int:
        """Number of scripted responses not used yet."""
        return len(self._responses)

    @property
    def call_count(self) -> int:
        return len(self.calls)

    def _generate(self, system_prompt: str, user_prompt: str, *, json_mode: bool) -> str:
        if not self.available:
            raise LanguageModelUnavailableError("fake: provider disabled")
        self.calls.append(FakeCall(system_prompt, user_prompt, json_mode))

        if self._responder is not None:
            return self._responder(system_prompt, user_prompt, json_mode)
        if self._responses:
            response = self._responses.popleft()
            if isinstance(response, Exception):
                raise response
            return response
        return self.default_response


__all__ = [
    "DEFAULT_RESPONSE",
    "FakeCall",
    "FakeLanguageModelProvider",
    "LanguageModelError",
]
