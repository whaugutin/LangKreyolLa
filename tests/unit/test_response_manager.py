import json
import logging

import pytest

from app.intelligence.fake_provider import FakeLanguageModelProvider
from app.intelligence.providers import LanguageModelTimeoutError, LanguageModelUnavailableError
from app.intelligence.response_manager import (
    RETRY_NOTE,
    ModelExplanation,
    ModelInterpretation,
    generate_validated,
    interpretation_parser,
    is_grounded,
    normalize_for_field,
    parse_json_output,
)
from app.models.schemas import FormField

SYSTEM = "system"
USER = "user"


def _field(kind: str, options: list[str] | None = None) -> FormField:
    return FormField(field_id="f", field_type=kind, options=options, form_language="en")


# --- JSON + schema ------------------------------------------------------------------


@pytest.mark.parametrize(
    "text",
    [
        "not json",
        '{"status": "ok", "value": "x"',  # truncated
        '{"value": "x"}',  # missing status
        '{"status": "ok"}',  # ok without value
        '{"status": "ok", "value": "  "}',
        '{"status": "clarify"}',  # clarify without question
        '{"status": "maybe", "value": "x"}',
        '["ok"]',
        "",
        'Here is the JSON: {"status": "ok", "value": "x"}',
    ],
)
def test_invalid_interpretation_outputs_are_rejected(text):
    assert parse_json_output(text, ModelInterpretation) is None


def test_valid_interpretation_and_code_fence():
    result = parse_json_output('```json\n{"status": "ok", "value": "x"}\n```', ModelInterpretation)
    assert result == ModelInterpretation(status="ok", value="x")


def test_scalar_values_become_text():
    assert parse_json_output('{"status": "ok", "value": 25}', ModelInterpretation).value == "25"
    assert parse_json_output('{"status": "ok", "value": true}', ModelInterpretation).value == "true"


def test_extra_keys_are_ignored():
    text = '{"status": "ok", "value": "x", "confidence": 0.99}'
    assert parse_json_output(text, ModelInterpretation) == ModelInterpretation(status="ok", value="x")


def test_explanation_schema():
    assert parse_json_output('{"explanation": " Ki travay ou fè? "}', ModelExplanation).explanation == (
        "Ki travay ou fè?"
    )
    assert parse_json_output('{"explanation": ""}', ModelExplanation) is None
    assert parse_json_output('{"explanation": "' + "a" * 900 + '"}', ModelExplanation) is None


# --- consistency with the field ----------------------------------------------------


@pytest.mark.parametrize(
    ("kind", "options", "value", "expected"),
    [
        ("text", None, " I am a student. ", "I am a student."),
        ("email", None, "jan@example.com", "jan@example.com"),
        ("date", None, "1990-05-12", "1990-05-12"),
        ("number", None, "2.5", "2.5"),
        ("tel", None, "+509 3712 3456", "+509 3712 3456"),
        ("select", ["Haïti", "France"], "haiti", "Haïti"),
        ("radio", ["Yes", "No"], "No", "No"),
        ("checkbox", None, "TRUE", "true"),
        ("checkbox", ["French", "English"], ["english"], '["English"]'),
        ("checkbox", ["French", "English"], '["French", "English"]', '["French", "English"]'),
        ("checkbox", ["French", "English"], [], "[]"),
    ],
)
def test_values_consistent_with_the_field(kind, options, value, expected):
    assert normalize_for_field(_field(kind, options), value) == expected


@pytest.mark.parametrize(
    ("kind", "options", "value"),
    [
        ("text", None, "line one\nline two"),
        ("text", None, "x" * 600),
        ("email", None, "not an email"),
        ("date", None, "12/05/1990"),
        ("date", None, "1990-02-30"),
        ("number", None, "twenty"),
        ("tel", None, "call me"),
        ("select", ["Haïti", "France"], "Canada"),  # not an option
        ("radio", ["Yes", "No"], "Maybe"),
        ("checkbox", None, "maybe"),
        ("checkbox", ["French", "English"], ["Spanish"]),
        ("checkbox", ["French", "English"], ["French", "french"]),  # duplicate
        ("text", None, ["a", "b"]),  # list for a single value
        ("unsupported", None, "x"),
    ],
)
def test_values_inconsistent_with_the_field(kind, options, value):
    assert normalize_for_field(_field(kind, options), value) is None


# --- grounding ---------------------------------------------------------------------


@pytest.mark.parametrize(
    ("kind", "value", "response", "expected"),
    [
        ("date", "1990-05-12", "12 me 1990", True),
        ("date", "1991-05-12", "12 me 1990", False),  # year changed
        ("date", "1990-05-12", "douz me", True),  # no digits: cannot check
        ("number", "25", "mwen gen 25 an", True),
        ("number", "26", "mwen gen 25 an", False),
        ("tel", "3712 3456", "3712-3456", True),
        ("tel", "+509 3712 3456", "3712-3456", False),  # country code added
        ("email", "jan@example.com", "se Jan@Example.com", True),
        ("email", "pyè@example.com", "se jan@example.com", False),
        ("text", "anything", "anything else", True),
    ],
)
def test_grounding(kind, value, response, expected):
    assert is_grounded(_field(kind), value, response) is expected


def test_parser_rejects_invented_year():
    parse = interpretation_parser(_field("date"), "12 me 1990")
    assert parse('{"status": "ok", "value": "1985-05-12"}') is None
    assert parse('{"status": "ok", "value": "1990-05-12"}').value == "1990-05-12"


def test_parser_accepts_clarification():
    parse = interpretation_parser(_field("text"), "x")
    result = parse('{"status": "clarify", "clarification_question": "Ki sa ou vle di?"}')
    assert result.status == "clarify"


# --- retry ----------------------------------------------------------------------------


def _parse(text):
    return parse_json_output(text, ModelInterpretation)


def test_valid_first_time_makes_one_call():
    fake = FakeLanguageModelProvider(responses=['{"status": "ok", "value": "x"}'])
    assert generate_validated(fake, SYSTEM, USER, _parse).value == "x"
    assert fake.call_count == 1
    assert fake.calls[0].json_mode is True


def test_invalid_then_valid_retries_once_with_a_note():
    fake = FakeLanguageModelProvider(responses=["oops", '{"status": "ok", "value": "x"}'])
    assert generate_validated(fake, SYSTEM, USER, _parse).value == "x"
    assert fake.call_count == 2
    assert fake.calls[1].user_prompt == USER + RETRY_NOTE
    assert "oops" not in fake.calls[1].user_prompt  # the bad output is never echoed


@pytest.mark.parametrize(
    "outputs",
    [
        ["not json", '{"status": "ok"'],
        ['{"value": "x"}', '{"status": "clarify"}'],
        ["", "   "],  # empty responses (LanguageModelResponseError)
    ],
)
def test_still_invalid_after_retry_returns_none(outputs):
    fake = FakeLanguageModelProvider(responses=outputs + ['{"status": "ok", "value": "late"}'])
    assert generate_validated(fake, SYSTEM, USER, _parse) is None
    assert fake.call_count == 2


def test_inconsistent_value_counts_as_invalid():
    field = _field("select", ["Haïti", "France"])
    fake = FakeLanguageModelProvider(
        responses=['{"status": "ok", "value": "Canada"}', '{"status": "ok", "value": "Japan"}']
    )
    assert generate_validated(fake, SYSTEM, USER, interpretation_parser(field, "kanada")) is None


@pytest.mark.parametrize(
    "error", [LanguageModelUnavailableError("down"), LanguageModelTimeoutError("slow")]
)
def test_unavailability_is_not_hidden(error):
    fake = FakeLanguageModelProvider(responses=[error])
    with pytest.raises(type(error)):
        generate_validated(fake, SYSTEM, USER, _parse)


def test_invalid_output_is_not_logged(caplog):
    fake = FakeLanguageModelProvider(responses=["SECRET-OUTPUT-1", "SECRET-OUTPUT-2"])
    with caplog.at_level(logging.INFO, logger="langkreyolla"):
        generate_validated(fake, SYSTEM, "user SECRET-PROMPT", _parse)
    assert "invalid output" in caplog.text
    assert "SECRET" not in caplog.text


def test_checkbox_group_json_round_trip():
    value = normalize_for_field(_field("checkbox", ["Kreyòl", "English"]), ["kreyol"])
    assert json.loads(value) == ["Kreyòl"]
