"""Strict guard: numbers, dates and phones written in words are never converted
by the model (live test on 2026-12-06: Groq read "vennsenk" (25) as 55).

Fake provider only: no key, no network. The fake deliberately returns wrong
values to prove the guard blocks them.
"""

import json

import pytest

from app.intelligence import form_interpreter, messages
from app.intelligence.fake_provider import FakeLanguageModelProvider
from app.intelligence.form_interpreter import interpret, set_provider
from app.intelligence.kreyol_rules import NUMBER_WORDS, UNREVIEWED_CANDIDATES
from app.intelligence.providers import LanguageModelUnavailableError
from app.intelligence.response_manager import is_grounded
from app.models.schemas import FormField


@pytest.fixture(autouse=True)
def _isolated_provider(monkeypatch):
    def no_default():
        raise LanguageModelUnavailableError("no key in tests")

    monkeypatch.setattr(form_interpreter, "_default_provider", no_default)
    set_provider(None)
    yield
    set_provider(None)


def _use(*responses) -> FakeLanguageModelProvider:
    fake = FakeLanguageModelProvider(responses=responses)
    set_provider(fake)
    return fake


def _ok(value: str) -> str:
    return json.dumps({"status": "ok", "value": value})


AGE = FormField(field_id="age", question="Quel est votre âge ?", field_type="number", form_language="fr")
BIRTH = FormField(field_id="dob", question="Date of birth", field_type="date", form_language="en")
PHONE = FormField(field_id="tel", question="Phone number", field_type="tel", form_language="en")


# --- the live defect -------------------------------------------------------------------------


def test_vennsenk_gives_a_clarification_never_55():
    fake = _use(_ok("55"), _ok("55"))  # the wrong value seen with the real model
    result = interpret(AGE, "Mwen gen vennsenk an")
    assert result.clarification_required is True
    assert result.normalized_value is None
    assert result.clarification_question == messages.WRITE_NUMBER_IN_DIGITS
    assert fake.call_count == 0  # the answer is not even sent to the model


@pytest.mark.parametrize(
    "answer", ["vennsenk", "katreven", "Mwen gen karannsenk an", "swasanndis", "de san"]
)
def test_number_words_outside_the_rules_require_digits(answer):
    fake = _use(_ok("55"), _ok("55"))
    result = interpret(AGE, answer)
    assert result.clarification_required is True
    assert result.clarification_question == messages.WRITE_NUMBER_IN_DIGITS
    assert fake.call_count == 0


def test_no_new_kreyol_word_was_added_to_the_rules():
    for word in ("vennsenk", "karannsenk", "katreven", "swasanndis"):
        assert word not in NUMBER_WORDS
    assert "vennsenk" in UNREVIEWED_CANDIDATES


# --- dates in words --------------------------------------------------------------------------


@pytest.mark.parametrize(
    "answer",
    [
        "douz me mil nèf san katreven dis",
        "Mwen fèt premye janvye de mil",
        "nan mwa me",
    ],
)
def test_dates_in_words_require_digits(answer):
    fake = _use(_ok("1990-05-12"), _ok("1990-05-12"))
    result = interpret(BIRTH, answer)
    assert result.clarification_required is True
    assert result.normalized_value is None
    assert result.clarification_question == messages.WRITE_DATE_IN_DIGITS
    assert fake.call_count == 0


def test_date_with_day_in_words_cannot_take_the_models_day():
    # "douz me 1990": only the year is in digits. The model's day is not trusted.
    fake = _use(_ok("1990-05-12"), _ok("1990-05-21"))
    result = interpret(BIRTH, "douz me 1990")
    assert result.clarification_required is True
    assert result.normalized_value is None
    assert fake.call_count == 2  # sent, but both answers rejected


@pytest.mark.parametrize(
    ("value", "response", "expected"),
    [
        ("1990-05-12", "12 me 1990", True),
        ("1990-05-12", "12/05/1990", True),
        ("1990-05-12", "douz me 1990", False),  # day not in digits
        ("1990-05-21", "12 me 1990", False),  # day changed
        ("1990-06-12", "12 me 1990", False),  # month changed
        ("1990-05-12", "le 12 du mois, 1990", False),  # month not given
    ],
)
def test_date_grounding_checks_day_month_and_year(value, response, expected):
    assert is_grounded(BIRTH, value, response) is expected


# --- phones in words -------------------------------------------------------------------------


def test_phone_in_words_requires_digits():
    fake = _use(_ok("3712 3456"))
    result = interpret(PHONE, "twa sèt en de twa kat senk sis")
    assert result.clarification_required is True
    assert result.clarification_question == messages.WRITE_PHONE_IN_DIGITS
    assert fake.call_count == 0


# --- number grounding is exact -----------------------------------------------------------------


@pytest.mark.parametrize(
    ("value", "response", "expected"),
    [
        ("25", "Mwen gen 25 an", True),
        ("2.5", "2,5", True),
        ("25", "mwen gen 2 pitit ak 5 neve", False),  # digits glued together
        ("55", "Mwen gen 25 an", False),
    ],
)
def test_number_grounding_is_exact(value, response, expected):
    assert is_grounded(AGE, value, response) is expected


# --- existing behaviour still works ------------------------------------------------------------


@pytest.mark.parametrize(
    ("field", "answer", "expected"),
    [
        (AGE, "25", "25"),
        (AGE, "Mwen gen 25 an", "25"),
        (AGE, "ven", "20"),  # reviewed-list word, handled by the local rules
        (BIRTH, "12 me 1990", "1990-05-12"),
        (PHONE, "+509 3712 3456", "+509 3712 3456"),
        (
            FormField(field_id="j", question="Employed?", field_type="radio", options=["Yes", "No"]),
            "wi",
            "Yes",
        ),
        (FormField(field_id="n", question="Newsletter?", field_type="checkbox"), "non", "false"),
    ],
)
def test_digits_and_yes_no_still_work_without_the_model(field, answer, expected):
    fake = _use()
    assert interpret(field, answer).normalized_value == expected
    assert fake.call_count == 0


def test_phone_with_digits_in_a_sentence_still_uses_the_model():
    fake = _use(_ok("3712 3456"))
    result = interpret(PHONE, "nimewo telefòn mwen se 3712 3456")
    assert result.normalized_value == "3712 3456"
    assert fake.call_count == 1


def test_number_with_digits_in_a_sentence_and_wrong_model_value_is_rejected():
    _use(_ok("55"), _ok("55"))
    result = interpret(AGE, "Mwen gen 25 an, pitit mwen gen 3")  # two numbers: model path
    assert result.clarification_required is True
