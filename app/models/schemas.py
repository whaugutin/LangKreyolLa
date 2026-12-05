"""Shared data models: the contract between the three blocks.

Owner: Member 1. Do not change without telling the team.

Rules:
- absent values are None, never invented;
- unknown fields are rejected (extra="forbid");
- user content is hidden from repr() so it cannot leak into logs;
- language codes are ISO 639-1: "ht" (Haitian Creole), "en", "fr".
"""

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, model_validator


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class FieldType(StrEnum):
    """Closed set of supported form field types.

    Fields the application must never fill (password, file upload, anything
    unknown) are reported as UNSUPPORTED by the detector.
    """

    TEXT = "text"
    EMAIL = "email"
    DATE = "date"
    SELECT = "select"
    RADIO = "radio"
    CHECKBOX = "checkbox"
    TEXTAREA = "textarea"
    NUMBER = "number"
    TEL = "tel"
    UNSUPPORTED = "unsupported"


class TranscriptionStatus(StrEnum):
    OK = "ok"
    EMPTY = "empty"
    UNCLEAR = "unclear"
    FAILED = "failed"


class SessionStatus(StrEnum):
    IDLE = "idle"
    OBSERVING = "observing"
    EXPLAINING = "explaining"
    AWAITING_RESPONSE = "awaiting_response"
    AWAITING_CONFIRMATION = "awaiting_confirmation"
    FILLING = "filling"
    VERIFYING = "verifying"
    COMPLETED = "completed"
    ERROR = "error"


class FormField(_Model):
    """A question/field detected on the form (produced by Member 2)."""

    field_id: str = Field(min_length=1)
    label: str | None = None
    question: str | None = None
    field_type: FieldType
    required: bool = False
    options: list[str] | None = None
    form_language: str | None = None

    @model_validator(mode="after")
    def _check_options(self) -> "FormField":
        if self.field_type in (FieldType.SELECT, FieldType.RADIO) and not self.options:
            raise ValueError("select and radio fields need a non-empty options list")
        return self


class SpeechResponse(_Model):
    """Result of a transcription (or of a typed answer)."""

    original_text: str | None = Field(default=None, repr=False)
    normalized_text: str | None = Field(default=None, repr=False)
    language: str | None = None
    transcription_status: TranscriptionStatus


class InterpretedResponse(_Model):
    """The user's answer interpreted for one field (produced by Member 3)."""

    field_id: str = Field(min_length=1)
    original_response: str = Field(repr=False)
    normalized_value: str | None = Field(default=None, repr=False)
    target_language: str | None = None
    requires_confirmation: bool = True
    clarification_required: bool = False
    clarification_question: str | None = None

    @model_validator(mode="after")
    def _check_value_or_clarification(self) -> "InterpretedResponse":
        if self.normalized_value is None and not self.clarification_required:
            raise ValueError(
                "normalized_value is required unless clarification_required is True"
            )
        return self


class AutomationResult(_Model):
    """Outcome of a fill attempt (produced by Member 2).

    `error` must describe the problem without including user values.
    """

    field_id: str = Field(min_length=1)
    success: bool
    inserted_value: str | None = Field(default=None, repr=False)
    error: str | None = None

    @model_validator(mode="after")
    def _check_error(self) -> "AutomationResult":
        if not self.success and not self.error:
            raise ValueError("a failed result must carry an error message")
        if self.success and self.error is not None:
            raise ValueError("a successful result must not carry an error")
        return self


class SessionState(_Model):
    """State of one assistance session (owned by the orchestrator)."""

    session_id: str = Field(min_length=1)
    user_language: str = "ht"
    form_language: str | None = None
    current_question: FormField | None = None
    collected_responses: dict[str, InterpretedResponse] = Field(
        default_factory=dict, repr=False
    )
    current_status: SessionStatus = SessionStatus.IDLE