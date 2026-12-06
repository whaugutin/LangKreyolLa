"""FastAPI dependencies."""

from app.config import Settings, get_settings
from app.services.cloud_activity import CloudActivity, cloud_activity


def get_current_settings() -> Settings:
    return get_settings()


def get_cloud_activity() -> CloudActivity:
    """The process-wide cloud indicator, shared with the workflow thread."""
    return cloud_activity
