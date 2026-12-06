"""Cloud activity indicator: tells the user when text leaves the computer.

The desktop window and the local backend run in the same process, so one
process-wide :data:`cloud_activity` is shared: the workflow thread records
each real call to a cloud language model, and ``/status`` reports it.

Only real calls count. An answer resolved by the local Kreyol rules never
reaches the model, so it never turns the indicator on.

A call usually lasts about one second while the window polls ``/status``
every two seconds, so the indicator stays on for ``hold_seconds`` after the
last call ends: the user always gets to see it.

Nothing here stores or logs prompt or answer text: only a provider name.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass

from app.intelligence.providers import LanguageModelProvider

HOLD_SECONDS = 5.0


@dataclass(frozen=True)
class CloudStatus:
    """What the interface shows about cloud processing."""

    active: bool
    provider: str | None = None  # cloud provider in use or configured ("groq"...)


class CloudActivity:
    """Thread-safe record of cloud calls in progress or just finished."""

    def __init__(
        self, hold_seconds: float = HOLD_SECONDS, clock: Callable[[], float] = time.monotonic
    ) -> None:
        self._hold = hold_seconds
        self._clock = clock
        self._lock = threading.Lock()
        self._in_flight = 0
        self._last_end: float | None = None
        self._provider: str | None = None  # last provider used
        self._configured: str | None = None  # cloud provider selected at start-up

    def set_configured(self, provider: str | None) -> None:
        """Record the cloud provider chosen for this session (None: none)."""
        with self._lock:
            self._configured = provider

    @contextmanager
    def track(self, provider: str) -> Iterator[None]:
        """Mark one cloud call as running for the duration of the block."""
        with self._lock:
            self._in_flight += 1
            self._provider = provider
        try:
            yield
        finally:
            with self._lock:
                self._in_flight -= 1
                self._last_end = self._clock()

    def snapshot(self) -> CloudStatus:
        """Active while a call runs, and for `hold_seconds` after the last one."""
        with self._lock:
            recent = self._last_end is not None and self._clock() - self._last_end < self._hold
            active = self._in_flight > 0 or recent
            provider = self._provider if active else self._configured
            return CloudStatus(active=active, provider=provider)

    def reset(self) -> None:
        """Forget everything (tests, new session)."""
        with self._lock:
            self._in_flight = 0
            self._last_end = None
            self._provider = None
            self._configured = None


cloud_activity = CloudActivity()


class TrackedLanguageModel(LanguageModelProvider):
    """Wraps a language model so each real call to a cloud one is recorded.

    Name, cloud flag and availability are those of the wrapped provider:
    nothing claims to be local when it is not.
    """

    def __init__(self, inner: LanguageModelProvider, activity: CloudActivity | None = None) -> None:
        self._inner = inner
        self._activity = activity if activity is not None else cloud_activity
        self.name = inner.name
        self.is_cloud = inner.is_cloud

    @property
    def inner(self) -> LanguageModelProvider:
        """The wrapped provider."""
        return self._inner

    def is_available(self) -> bool:
        return self._inner.is_available()

    def generate(self, system_prompt: str, user_prompt: str, *, json_mode: bool = False) -> str:
        if not self._inner.is_cloud:
            return self._inner.generate(system_prompt, user_prompt, json_mode=json_mode)
        with self._activity.track(self._inner.name):
            return self._inner.generate(system_prompt, user_prompt, json_mode=json_mode)

    def _generate(self, system_prompt: str, user_prompt: str, *, json_mode: bool) -> str:
        # Never reached: generate() delegates to the wrapped provider's template.
        return self._inner.generate(system_prompt, user_prompt, json_mode=json_mode)
