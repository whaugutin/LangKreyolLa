"""Form field detection (Member 2)."""

from typing import Any

from app.models.schemas import FormField


def detect_fields(page: Any) -> list[FormField]:
    """Return the fields found on `page` (a Playwright page).

    Synchronous. Password and file fields are reported as UNSUPPORTED.
    """
    raise NotImplementedError("Member 2: implement detect_fields")