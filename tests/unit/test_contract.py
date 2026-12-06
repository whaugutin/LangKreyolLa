import inspect

import pytest

from app.automation.form_detector import detect_fields
from app.automation.form_filler import fill_field
from app.intelligence import form_interpreter
from app.intelligence.form_interpreter import explain, interpret
from app.intelligence.providers import (
    LanguageDetectionProvider,
    LanguageModelProvider,
    LanguageModelUnavailableError,
)
from app.models.schemas import FormField
from app.speech.providers import SpeechRecognitionProvider, SpeechSynthesisProvider


def _no_provider():
    raise LanguageModelUnavailableError("no key")


def _params(fn):
    return list(inspect.signature(fn).parameters)


def test_signatures_match_the_contract():
    assert _params(detect_fields) == ["page"]
    assert _params(fill_field) == ["field_id", "value", "confirmed"]
    assert _params(explain) == ["field"]
    assert _params(interpret) == ["field", "response"]


def test_stubs_raise_not_implemented():
    field = FormField(field_id="a", field_type="text")
    with pytest.raises(NotImplementedError):
        detect_fields(None)
    with pytest.raises(NotImplementedError):
        fill_field("a", "x", False)


def test_intelligence_fails_cleanly_without_a_language_model(monkeypatch):
    # Member 3: implemented. With no provider injected and no key, it must
    # fail with LanguageModelUnavailableError, never pretend to work.
    monkeypatch.setattr(form_interpreter, "_provider", None)
    monkeypatch.setattr(form_interpreter, "_default_provider", _no_provider)
    field = FormField(field_id="a", field_type="text", question="Name?")
    with pytest.raises(LanguageModelUnavailableError):
        explain(field)
    with pytest.raises(LanguageModelUnavailableError):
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