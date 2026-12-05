import inspect

import pytest

from app.automation.form_detector import detect_fields
from app.automation.form_filler import fill_field
from app.intelligence.form_interpreter import explain, interpret
from app.intelligence.providers import LanguageDetectionProvider, LanguageModelProvider
from app.models.schemas import FormField
from app.speech.providers import SpeechRecognitionProvider, SpeechSynthesisProvider


def _params(fn):
    return list(inspect.signature(fn).parameters)


def test_signatures_match_the_contract():
    assert _params(detect_fields) == ["page"]
    assert _params(fill_field) == ["field_id", "value", "confirmed"]
    assert _params(explain) == ["field"]
    assert _params(interpret) == ["field", "response"]


def test_fill_field_refuses_without_confirmation():
    result = fill_field("a", "x", False)
    assert result.success is False and "confirmed" in result.error


def test_stubs_raise_not_implemented():
    field = FormField(field_id="a", field_type="text")
    with pytest.raises(NotImplementedError):
        explain(field)
    with pytest.raises(NotImplementedError):
        interpret(field, "x")


@pytest.mark.parametrize(
    "provider",
    [
        LanguageModelProvider,
        LanguageDetectionProvider,
        SpeechRecognitionProvider,
        SpeechSynthesisProvider,
    ],
)
def test_providers_are_abstract(provider):
    with pytest.raises(TypeError):
        provider()