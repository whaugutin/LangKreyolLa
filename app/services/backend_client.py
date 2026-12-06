"""Client for the local backend. Runs in worker threads, never in the UI thread."""

from dataclasses import dataclass

import httpx


@dataclass(frozen=True)
class BackendStatus:
    online: bool
    version: str | None = None
    microphone_active: bool = False
    screen_capture_active: bool = False
    cloud_processing_active: bool = False
    cloud_provider: str | None = None  # e.g. "groq": in use, or configured while idle
    error: str | None = None  # exception type name only, never user content


def fetch_status(
    base_url: str,
    *,
    timeout: float = 2.0,
    transport: httpx.BaseTransport | None = None,
) -> BackendStatus:
    """Ask /health then /status. Never raises: returns an offline status instead."""
    try:
        with httpx.Client(
            base_url=base_url, timeout=timeout, transport=transport, trust_env=False
        ) as client:
            health = client.get("/health")
            health.raise_for_status()
            if health.json().get("status") != "ok":
                return BackendStatus(online=False, error="UnexpectedHealthResponse")
            response = client.get("/status")
            response.raise_for_status()
            data = response.json()
    except (httpx.HTTPError, ValueError) as exc:
        return BackendStatus(online=False, error=type(exc).__name__)
    return BackendStatus(
        online=True,
        version=data.get("version"),
        microphone_active=bool(data.get("microphone_active")),
        screen_capture_active=bool(data.get("screen_capture_active")),
        cloud_processing_active=bool(data.get("cloud_processing_active")),
        cloud_provider=data.get("cloud_provider") if isinstance(data.get("cloud_provider"), str) else None,
    )