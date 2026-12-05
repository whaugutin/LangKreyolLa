"""HTTP routes of the local backend."""

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app import __version__
from app.api.dependencies import get_current_settings
from app.config import Settings

router = APIRouter()


class HealthResponse(BaseModel):
    status: str


class StatusResponse(BaseModel):
    app: str
    version: str
    host: str
    port: int
    microphone_active: bool
    screen_capture_active: bool
    cloud_processing_active: bool


@router.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    return HealthResponse(status="ok")


@router.get("/status", response_model=StatusResponse)
def status(settings: Settings = Depends(get_current_settings)) -> StatusResponse:
    # Nothing records, captures or goes to the cloud yet: indicators are False.
    return StatusResponse(
        app="langkreyolla",
        version=__version__,
        host=settings.backend_host,
        port=settings.backend_port,
        microphone_active=False,
        screen_capture_active=False,
        cloud_processing_active=False,
    )