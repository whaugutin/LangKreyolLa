"""HTTP routes of the local backend."""

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app import __version__
from app.api.dependencies import get_cloud_activity, get_current_settings
from app.config import Settings
from app.services.cloud_activity import CloudActivity
from app.speech.recorder import microphone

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
    # Cloud language model in use (while active) or configured (while idle).
    cloud_provider: str | None = None


@router.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    return HealthResponse(status="ok")


@router.get("/status", response_model=StatusResponse)
def status(
    settings: Settings = Depends(get_current_settings),
    activity: CloudActivity = Depends(get_cloud_activity),
) -> StatusResponse:
    # The microphone flag is set only while the user records an answer.
    # Screen capture does not exist yet: always False.
    cloud = activity.snapshot()
    return StatusResponse(
        app="langkreyolla",
        version=__version__,
        host=settings.backend_host,
        port=settings.backend_port,
        microphone_active=microphone.active,
        screen_capture_active=False,
        cloud_processing_active=cloud.active,
        cloud_provider=cloud.provider,
    )