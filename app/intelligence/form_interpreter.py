"""Explanation and interpretation of answers (Member 3).

Contract (do not change the signatures):
    explain(field) -> str
    interpret(field, response) -> InterpretedResponse

The language model is chosen with `set_provider()`; `get_provider()` returns
it. Without an injected provider it uses the one configured in `.env`
(Groq key, else Gemini key). With neither, `get_provider()` raises
`LanguageModelUnavailableError`: nothing pretends to work. The UI can show
`get_provider().is_cloud` to tell the user when text leaves the computer.

Pipeline of `interpret`:
    unsupported field -> user fills it (nothing is sent anywhere)
    empty answer      -> clarification
    Kreyòl rules      -> value, or clarification for "I don't know"
    number/date/phone without any digit -> ask for digits (no model call)
    language model    -> validated JSON, one retry, else clarification
`requires_confirmation` is always True. Nothing here logs user content.
"""

import logging

from app.intelligence import messages
from app.intelligence.cloud_providers import provider_from_settings
from app.intelligence.kreyol_rules import apply_rules
from app.intelligence.providers import LanguageModelProvider
from app.intelligence.response_manager import (
    ModelExplanation,
    contains_link,
    generate_validated,
    interpretation_parser,
    parse_json_output,
)
from app.intelligence.translator import (
    build_explain_prompts,
    build_interpret_prompts,
    question_text,
)
from app.models.schemas import FieldType, FormField, InterpretedResponse

logger = logging.getLogger("langkreyolla.intelligence.form_interpreter")

_provider: LanguageModelProvider | None = None  # injected with set_provider()
_default: LanguageModelProvider | None = None  # built from .env on first use


def set_provider(provider: LanguageModelProvider | None) -> None:
    """Use `provider` for every call; None goes back to the configured default."""
    global _provider, _default
    if provider is not None and not isinstance(provider, LanguageModelProvider):
        raise TypeError("provider must be a LanguageModelProvider")
    _provider = provider
    _default = None  # re-read the settings next time


def _default_provider() -> LanguageModelProvider:
    """Build the configured provider once (Groq, else Gemini, else raise)."""
    global _default
    if _default is None:
        _default = provider_from_settings()
    return _default


def get_provider() -> LanguageModelProvider:
    """Return the language model in use.

    Raises:
        LanguageModelUnavailableError: no provider injected and none configured.
    """
    return _provider if _provider is not None else _default_provider()


# --- explain -------------------------------------------------------------------------------


def _explanation_parser(source: str):
    def parse(text: str) -> ModelExplanation | None:
        result = parse_json_output(text, ModelExplanation)
        if not isinstance(result, ModelExplanation):
            return None
        if contains_link(result.explanation) and not contains_link(source):
            return None
        return result

    return parse


def explain(field: FormField) -> str:
    """Return an explanation of the question in Haitian Creole.

    Raises:
        LanguageModelUnavailableError, LanguageModelTimeoutError: the model
            could not be reached (the caller shows the original question).
    """
    question = question_text(field)
    if question is None:
        return messages.NO_QUESTION

    provider = get_provider()
    system_prompt, user_prompt = build_explain_prompts(field)
    result = generate_validated(
        provider, system_prompt, user_prompt, _explanation_parser(question)
    )
    if result is None:
        logger.warning("explain: no valid explanation, showing the original question")
        text = f"{messages.EXPLANATION_UNAVAILABLE} « {question} »"
    else:
        text = result.explanation

    if field.field_type is FieldType.UNSUPPORTED:
        text = f"{text} {messages.FILL_YOURSELF}"
    elif field.required:
        text = f"{text} {messages.REQUIRED_SUFFIX}"
    return text


# --- interpret -----------------------------------------------------------------------------


def _clarify(field: FormField, response: str, question: str) -> InterpretedResponse:
    return InterpretedResponse(
        field_id=field.field_id,
        original_response=response,
        normalized_value=None,
        target_language=field.form_language,
        requires_confirmation=True,
        clarification_required=True,
        clarification_question=question,
    )


def _value(field: FormField, response: str, value: str) -> InterpretedResponse:
    return InterpretedResponse(
        field_id=field.field_id,
        original_response=response,
        normalized_value=value,
        target_language=field.form_language,
        requires_confirmation=True,
        clarification_required=False,
    )


# Field types whose value must come from digits the user wrote (or from a sure
# local rule): a model reading number words can be wrong (25 read as 55).
_DIGITS_REQUIRED = {
    FieldType.NUMBER: messages.WRITE_NUMBER_IN_DIGITS,
    FieldType.DATE: messages.WRITE_DATE_IN_DIGITS,
    FieldType.TEL: messages.WRITE_PHONE_IN_DIGITS,
}


def interpret(field: FormField, response: str) -> InterpretedResponse:
    """Interpret the user's answer for `field`. Ask for clarification if unsure.

    Raises:
        LanguageModelUnavailableError, LanguageModelTimeoutError: the model
            was needed but could not be reached.
    """
    response = response if isinstance(response, str) else ""
    kind = field.field_type.value

    if field.field_type is FieldType.UNSUPPORTED:
        logger.info("interpret field_type=%s path=refused", kind)
        return _clarify(field, response, messages.FILL_YOURSELF)
    if not response.strip():
        logger.info("interpret field_type=%s path=empty", kind)
        return _clarify(field, response, messages.EMPTY_ANSWER)

    match = apply_rules(field, response)
    if match is not None:
        logger.info("interpret field_type=%s path=rules rule=%s", kind, match.rule)
        if match.value is None:
            return _clarify(field, response, messages.UNCERTAIN)
        return _value(field, response, match.value)

    if field.field_type in _DIGITS_REQUIRED and not any(c.isdigit() for c in response):
        # Strict guard: number words are never converted by the model.
        logger.info("interpret field_type=%s path=digits_required", kind)
        return _clarify(field, response, _DIGITS_REQUIRED[field.field_type])

    provider = get_provider()
    system_prompt, user_prompt = build_interpret_prompts(field, response)
    result = generate_validated(
        provider, system_prompt, user_prompt, interpretation_parser(field, response)
    )
    if result is None:
        logger.info("interpret field_type=%s path=model outcome=invalid", kind)
        return _clarify(field, response, messages.NOT_UNDERSTOOD)
    if result.status == "clarify":
        logger.info("interpret field_type=%s path=model outcome=clarify", kind)
        return _clarify(field, response, (result.clarification_question or "").strip())
    logger.info("interpret field_type=%s path=model outcome=value", kind)
    return _value(field, response, result.value)  # type: ignore[arg-type]
