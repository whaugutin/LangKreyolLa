"""Validation of language model output (Member 3).

A provider's "JSON mode" is a hint, never a guarantee. Every model output
goes through three deterministic checks before it is used:

1. JSON + Pydantic schema (`ModelInterpretation`, `ModelExplanation`);
2. consistency with the field (`normalize_for_field`): type, format, options;
3. grounding in the user's answer (`is_grounded`): a date, number, phone or
   e-mail the user wrote must be the one returned, not an invented one.

`generate_validated` runs the call, retries once on invalid output, and
returns None after that: the caller then asks the user for clarification.
Nothing here logs prompt, answer or value text.
"""

import json
import logging
import re
from collections.abc import Callable
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Literal, TypeVar

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from app.intelligence.kreyol_rules import MONTHS, parse_phone, words
from app.intelligence.providers import LanguageModelProvider, LanguageModelResponseError
from app.models.schemas import FieldType, FormField

logger = logging.getLogger("langkreyolla.intelligence.response_manager")

T = TypeVar("T")

MAX_ATTEMPTS = 2  # one call + one retry
MAX_TEXT_CHARS = 500
MAX_TEXTAREA_CHARS = 5000
MAX_CLARIFICATION_CHARS = 300
MAX_EXPLANATION_CHARS = 800

RETRY_NOTE = (
    "\n\nYour previous reply was not valid. Reply again with one JSON object "
    "only, exactly in the required format, and nothing else."
)


# --- output schemas ----------------------------------------------------------------


class ModelInterpretation(BaseModel):
    """What the model must return for `interpret`."""

    model_config = ConfigDict(extra="ignore")

    status: Literal["ok", "clarify"]
    value: str | list[str] | None = None
    clarification_question: str | None = Field(default=None, max_length=MAX_CLARIFICATION_CHARS)

    @field_validator("value", mode="before")
    @classmethod
    def _scalars_to_text(cls, value: object) -> object:
        if isinstance(value, bool):
            return "true" if value else "false"
        if isinstance(value, int | float):
            return str(value)
        return value

    @model_validator(mode="after")
    def _check_status(self) -> "ModelInterpretation":
        if self.status == "ok":
            if self.value is None or (isinstance(self.value, str) and not self.value.strip()):
                raise ValueError("status 'ok' needs a non-empty value")
        elif not (self.clarification_question or "").strip():
            raise ValueError("status 'clarify' needs a clarification_question")
        return self


class ModelExplanation(BaseModel):
    """What the model must return for `explain`."""

    model_config = ConfigDict(extra="ignore")

    explanation: str = Field(min_length=1, max_length=MAX_EXPLANATION_CHARS)

    @field_validator("explanation")
    @classmethod
    def _not_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("explanation is blank")
        return value


# --- JSON parsing ------------------------------------------------------------------

_FENCE = re.compile(r"^```(?:json)?\s*(.*?)\s*```$", re.DOTALL | re.IGNORECASE)


def parse_json_output(text: str, model_cls: type[BaseModel]) -> BaseModel | None:
    """Validate `text` as one JSON object of `model_cls`; None if invalid.

    A Markdown code fence around the JSON is tolerated; any other text is not.
    """
    raw = text.strip()
    if match := _FENCE.match(raw):
        raw = match.group(1)
    try:
        return model_cls.model_validate_json(raw)
    except ValidationError:
        return None


# --- consistency with the field -------------------------------------------------------

_EMAIL = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")
_ISO_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
_NUMBER = re.compile(r"-?\d+(?:\.\d+)?")


def _one_option(value: str, options: list[str]) -> str | None:
    matching = [o for o in options if words(o) == words(value)]
    return matching[0] if len(matching) == 1 else None


def normalize_for_field(field: FormField, value: str | list[str]) -> str | None:
    """Return the value in the automation layer's format, or None if it does
    not fit the field's type or options."""
    kind = field.field_type
    options = field.options or []

    if kind is FieldType.CHECKBOX and options:
        if isinstance(value, str):
            try:
                value = json.loads(value)
            except json.JSONDecodeError:
                return None
        if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
            return None
        labels = [_one_option(v, options) for v in value]
        if None in labels or len(set(labels)) != len(labels):
            return None
        return json.dumps(labels, ensure_ascii=False)

    if not isinstance(value, str):
        return None
    text = value.strip()
    if not text:
        return None

    if kind is FieldType.TEXT:
        return text if "\n" not in text and len(text) <= MAX_TEXT_CHARS else None
    if kind is FieldType.TEXTAREA:
        return text if len(text) <= MAX_TEXTAREA_CHARS else None
    if kind is FieldType.EMAIL:
        return text if _EMAIL.fullmatch(text) else None
    if kind is FieldType.DATE:
        if not _ISO_DATE.fullmatch(text):
            return None
        try:
            date.fromisoformat(text)
        except ValueError:
            return None
        return text
    if kind is FieldType.NUMBER:
        return text if _NUMBER.fullmatch(text) else None
    if kind is FieldType.TEL:
        return parse_phone(text)
    if kind in (FieldType.SELECT, FieldType.RADIO):
        return _one_option(text, options)
    if kind is FieldType.CHECKBOX:
        return text.lower() if text.lower() in ("true", "false") else None
    return None  # UNSUPPORTED: never filled by the assistant


# --- grounding in the user's answer ---------------------------------------------------


def _numbers_in(text: str) -> set[Decimal]:
    found = set()
    for token in re.findall(r"\d+(?:[.,]\d+)?", text):
        try:
            found.add(Decimal(token.replace(",", ".")))
        except InvalidOperation:
            continue
    return found


def _date_is_grounded(value: str, response: str) -> bool:
    """Day, month and year of `value` must all come from the answer.

    Day and year must be written in digits; the month in digits or as a month
    name from the reviewed list (`kreyol_rules.MONTHS`).
    """
    numbers = {int(n) for n in re.findall(r"\d+", response)}
    year, month, day = (int(part) for part in value.split("-"))
    if year not in numbers or day not in numbers:
        return False
    named_months = {MONTHS[w] for w in words(response).split() if w in MONTHS}
    return month in numbers or month in named_months


def is_grounded(field: FormField, value: str, response: str) -> bool:
    """Deterministic anti-fabrication checks.

    When the user wrote digits or an e-mail address, the value must use them:
    a different date, number, phone number or address means the model
    invented or changed it. Answers without digits for numbers, dates and
    phones never reach this point (`interpret` asks for digits). Free text
    cannot be checked this way: it relies on the user's confirmation.
    """
    kind = field.field_type
    digit_groups = re.findall(r"\d+", response)
    if kind is FieldType.DATE:
        return not digit_groups or _date_is_grounded(value, response)
    if kind is FieldType.NUMBER and digit_groups:
        try:
            return Decimal(value) in _numbers_in(response)
        except InvalidOperation:
            return False
    if kind is FieldType.TEL and digit_groups:
        return re.sub(r"\D", "", value) == "".join(digit_groups)
    if kind is FieldType.EMAIL and "@" in response:
        return value.casefold() in response.casefold()
    return True


_LINK = re.compile(r"(?i)\b(?:https?://|www\.)|\b[\w-]+\.(?:com|net|org|io|ht|fr)\b")


def contains_link(text: str) -> bool:
    """True if `text` contains a URL or a bare domain name.

    Model text shown to the user must not carry links: a web page could use
    the model to push the user toward another site.
    """
    return bool(_LINK.search(text))


def interpretation_parser(
    field: FormField, response: str
) -> Callable[[str], ModelInterpretation | None]:
    """Build a parser that accepts only a valid, field-consistent, grounded output.

    On success, an "ok" result carries the normalized value (always a string).
    """

    def parse(text: str) -> ModelInterpretation | None:
        result = parse_json_output(text, ModelInterpretation)
        if not isinstance(result, ModelInterpretation):
            return None
        if result.status == "clarify":
            return None if contains_link(result.clarification_question or "") else result
        value = normalize_for_field(field, result.value)  # type: ignore[arg-type]
        if value is None or not is_grounded(field, value, response):
            return None
        return result.model_copy(update={"value": value})

    return parse


# --- call with one retry -------------------------------------------------------------


def generate_validated(
    provider: LanguageModelProvider,
    system_prompt: str,
    user_prompt: str,
    parse: Callable[[str], T | None],
    *,
    max_attempts: int = MAX_ATTEMPTS,
) -> T | None:
    """Call the model, validate with `parse`, retry once; None if still invalid.

    Empty or unusable responses count as invalid output. Unavailability and
    timeouts are not retried here: they propagate as `LanguageModelError`.
    """
    for attempt in range(1, max_attempts + 1):
        prompt = user_prompt if attempt == 1 else user_prompt + RETRY_NOTE
        try:
            text = provider.generate(system_prompt, prompt, json_mode=True)
        except LanguageModelResponseError:
            logger.warning("provider=%s attempt=%d unusable response", provider.name, attempt)
            continue
        result = parse(text)
        if result is not None:
            return result
        logger.warning("provider=%s attempt=%d invalid output", provider.name, attempt)
    return None
