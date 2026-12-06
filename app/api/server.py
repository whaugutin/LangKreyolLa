"""FastAPI application factory and server helpers (loopback only)."""

import threading
import time

import uvicorn
from fastapi import FastAPI

from app import __version__
from app.api.routes import router
from app.config import Settings, get_settings


def create_app() -> FastAPI:
    api = FastAPI(title="LangKreyolLa", version=__version__)
    api.include_router(router)
    return api


def build_server(settings: Settings | None = None) -> uvicorn.Server:
    """Build a uvicorn server bound to the configured loopback address."""
    settings = settings or get_settings()
    config = uvicorn.Config(
        create_app(),
        host=settings.backend_host,
        port=settings.backend_port,
        log_level=settings.log_level.lower(),
        log_config=None,
    )
    return uvicorn.Server(config)


def start_in_thread(server: uvicorn.Server) -> threading.Thread:
    thread = threading.Thread(target=server.run, name="backend", daemon=True)
    thread.start()
    return thread


def wait_until_started(
    server: uvicorn.Server, thread: threading.Thread, timeout: float = 10.0
) -> bool:
    """True once the server accepts requests; False if it died or timed out.

    uvicorn exits its thread when it cannot bind (for example port already in use).
    """
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if server.started:
            return True
        if not thread.is_alive():
            return False
        time.sleep(0.05)
    return False