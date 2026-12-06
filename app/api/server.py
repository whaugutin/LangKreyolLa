"""FastAPI application factory and server builder (loopback only)."""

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