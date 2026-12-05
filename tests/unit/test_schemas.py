import pytest
from pydantic import ValidationError

from app.models.schemas import (
    AutomationResult,
    FieldType,
    FormField,
    InterpretedResponse,
    SessionState,
    SessionStatus,
)


def test_field_type_is_a_closed_set():
    assert {t.value for t in FieldType} == {
        "text", "email", "date", "select", "radio",
        "checkbox", "textarea", "number", "tel", "unsupported",
    }


def test_unknown_field_type_is_rejected():
    with pytest.raises(ValidationError):
        FormField(field_id="pwd", field_type="password")


def test_select_and_radio_need_options():
    with pytest.raises(ValidationError):
        FormField(field_id="c", field_type="select")
    field = FormField(field_id="c", field_type="radio", options=["yes", "no"])
    assert field.options == ["yes", "no"]


def test_absent_values_are_none():
    field = FormField(field_id="name", field_type="text")
    assert field.label is None
    assert field.question is None
    assert field.options is None
    assert field.form_language is None


def test_unknown_keys_are_rejected():
    with pytest.raises(ValidationError):
        FormField(field_id="a", field_type="text", surprise=1)


def test_value_required_unless_clarification():
    with pytest.raises(ValidationError):
        InterpretedResponse(field_id="a", original_response="mwen pa konnen")
    ok = InterpretedResponse(
        field_id="a", original_response="mwen pa konnen", clarification_required=True
    )
    assert ok.normalized_value is None
    assert ok.requires_confirmation is True


def test_failed_result_needs_an_error():
    with pytest.raises(ValidationError):
        AutomationResult(field_id="a", success=False)
    with pytest.raises(ValidationError):
        AutomationResult(field_id="a", success=True, error="boom")
    assert AutomationResult(field_id="a", success=False, error="not found").error


def test_user_content_is_hidden_from_repr():
    response = InterpretedResponse(
        field_id="a", original_response="SECRET-A", normalized_value="SECRET-B"
    )
    result = AutomationResult(field_id="a", success=True, inserted_value="SECRET-C")
    text = repr(response) + repr(result)
    assert "SECRET" not in text


def test_session_defaults():
    session = SessionState(session_id="s1")
    assert session.user_language == "ht"
    assert session.form_language is None
    assert session.current_question is None
    assert session.collected_responses == {}
    assert session.current_status is SessionStatus.IDLE