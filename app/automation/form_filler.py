"""Field filling (Member 2)."""

from app.models.schemas import AutomationResult


def fill_field(field_id: str, value: str, confirmed: bool) -> AutomationResult:
    """Fill one field after explicit confirmation.

    Must refuse to act unless `confirmed` is exactly True. Never clicks,
    never submits. Reads the value back after insertion.
    """
    raise NotImplementedError("Member 2: implement fill_field")