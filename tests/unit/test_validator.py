"""Unit tests for the deterministic safety gate (no browser)."""

import json

import pytest

from app.automation.form_detector import (
    DetectedField,
    FieldConstraints,
    FieldLocator,
    FormDetection,
    Restriction,
    UnresolvedReason,
)
from app.automation.validator import FillRefused, plan_fill, validate_fill
from app.models.schemas import FieldType, FormField


def detected(field_id="id:f", field_type=FieldType.TEXT, *, options=None, values=None, **extra):
    return DetectedField(
        field=FormField(field_id=field_id, label="Label", question="Label", field_type=field_type,
                        options=options),
        resolved=extra.pop("resolved", True),
        locator=extra.pop("locator", FieldLocator(strategy="css", value="#f")),
        option_values=values,
        **extra,
    )


def detection(*fields):
    return FormDetection(url="https://example.org/f", fields=list(fields))


def plan(field, value):
    return validate_fill(detection(field), field.field.field_id, value, True)


def refused(field, value, confirmed=True):
    with pytest.raises(FillRefused) as info:
        validate_fill(detection(field), field.field.field_id, value, confirmed)
    return str(info.value)


# -- confirmation -----------------------------------------------------------------


@pytest.mark.parametrize("confirmed", [False, None, 1, "true", "yes", [True], object()])
def test_anything_but_true_is_not_a_confirmation(confirmed):
    message = refused(detected(), "Ana Pierre", confirmed)
    assert "confirmed" in message


def test_confirmation_is_checked_before_anything_else():
    with pytest.raises(FillRefused, match="confirmed"):
        validate_fill(None, "id:unknown", 42, False)


def test_plan_fill_alone_never_confirms():
    """plan_fill is a preview; only validate_fill enforces the confirmation."""
    field = detected()
    assert plan_fill(detection(field), "id:f", "Ana").display_value == "Ana"
    with pytest.raises(FillRefused):
        validate_fill(detection(field), "id:f", "Ana", False)


# -- field checks ------------------------------------------------------------------


def test_unknown_field_and_missing_detection():
    with pytest.raises(FillRefused, match="aucun formulaire"):
        validate_fill(None, "id:f", "x", True)
    with pytest.raises(FillRefused, match="inconnu"):
        validate_fill(detection(detected()), "id:other", "x", True)
    with pytest.raises(FillRefused, match="inconnu"):
        validate_fill(detection(detected()), None, "x", True)


@pytest.mark.parametrize(
    ("restriction", "words"),
    [
        (Restriction.PASSWORD, "mot de passe"),
        (Restriction.FILE_UPLOAD, "fichier"),
        (Restriction.PAYMENT, "paiement"),
        (Restriction.CAPTCHA, "CAPTCHA"),
        (Restriction.AUTHENTICATION, "code de vérification"),
        (Restriction.LEGAL_AGREEMENT, "conditions"),
    ],
)
def test_restricted_fields_are_always_refused(restriction, words):
    field_type = FieldType.CHECKBOX if restriction is Restriction.LEGAL_AGREEMENT else FieldType.UNSUPPORTED
    assert words in refused(detected(field_type=field_type, restriction=restriction), "true")


def test_unresolved_disabled_readonly_and_unsupported_are_refused():
    assert "identifié" in refused(
        detected(resolved=False, unresolved_reason=UnresolvedReason.NO_LABEL), "x"
    )
    assert "identifié" in refused(detected(locator=None), "x")
    assert "désactivé" in refused(detected(disabled=True), "x")
    assert "lecture seule" in refused(detected(readonly=True), "x")
    assert "pas pris en charge" in refused(detected(field_type=FieldType.UNSUPPORTED), "x")


def test_messages_never_contain_the_value():
    secret = "Ana-Pierre-1985@@"
    for field in (detected(field_type=FieldType.EMAIL), detected(field_type=FieldType.DATE),
                  detected(restriction=Restriction.PASSWORD, field_type=FieldType.UNSUPPORTED)):
        assert secret not in refused(field, secret)


# -- text values -----------------------------------------------------------------


def test_text_is_stripped():
    result = plan(detected(), "  Ana Pierre  ")
    assert result.action == "text" and result.text == "Ana Pierre"


@pytest.mark.parametrize("value", ["", "   ", "line\nbreak", "zero\x00byte", "rtl‮override", "x" * 2001, 42, None])
def test_bad_text_values(value):
    refused(detected(), value)


def test_textarea_accepts_several_lines():
    assert plan(detected(field_type=FieldType.TEXTAREA), "line one\nline two").text == "line one\nline two"


@pytest.mark.parametrize(
    ("value", "ok"),
    [("ana@example.org", True), ("ana@example", False), ("ana example.org", False), ("@x.org", False)],
)
def test_email(value, ok):
    field = detected(field_type=FieldType.EMAIL)
    if ok:
        assert plan(field, value).text == value
    else:
        assert "e-mail" in refused(field, value)


@pytest.mark.parametrize(("value", "ok"), [("1990-05-17", True), ("2024-02-29", True), ("2023-02-29", False),
                                           ("17/05/1990", False), ("1990-5-17", False), ("17 mai 1990", False)])
def test_date(value, ok):
    field = detected(field_type=FieldType.DATE)
    if ok:
        assert plan(field, value).text == value
    else:
        refused(field, value)


def test_date_bounds():
    field = detected(field_type=FieldType.DATE, constraints=FieldConstraints(min="1900-01-01", max="2010-12-31"))
    assert plan(field, "2000-01-01").text == "2000-01-01"
    assert "le ou après le" in refused(field, "1899-12-31")
    assert "le ou avant le" in refused(field, "2011-01-01")


@pytest.mark.parametrize(
    ("value", "ok"), [("42", True), ("-3.5", True), ("4,5", False), ("douz", False), ("1e5", False)]
)
def test_number(value, ok):
    field = detected(field_type=FieldType.NUMBER)
    if ok:
        assert plan(field, value).text == value
    else:
        refused(field, value)


def test_number_bounds():
    field = detected(field_type=FieldType.NUMBER, constraints=FieldConstraints(min="0", max="120"))
    assert "au plus" in refused(field, "121")
    assert "au moins" in refused(field, "-1")


@pytest.mark.parametrize(
    ("value", "ok"),
    [("+509 3712 3456", True), ("(509) 37-12-34-56", True), ("12", False), ("call me", False)],
)
def test_tel(value, ok):
    field = detected(field_type=FieldType.TEL)
    if ok:
        assert plan(field, value).text == value
    else:
        refused(field, value)


def test_length_and_pattern_constraints():
    field = detected(constraints=FieldConstraints(max_length=5, min_length=2, pattern="[A-Z]+"))
    assert plan(field, "ABC").text == "ABC"
    assert "au plus 5" in refused(field, "ABCDEF")
    assert "au moins 2" in refused(field, "A")
    assert "format" in refused(field, "abc")


def test_javascript_only_pattern_is_left_to_the_browser():
    field = detected(constraints=FieldConstraints(pattern="(?<year>[0-9]{4)"))
    assert plan(field, "2024").text == "2024"


# -- choices --------------------------------------------------------------------


COUNTRIES = dict(field_type=FieldType.SELECT, options=["Haïti", "United States", "Canada"], values=["HT", "US", "CA"])


@pytest.mark.parametrize("value", ["Haïti", "haiti", "  HAÏTI ", "HT"])
def test_select_matches_label_or_value(value):
    result = plan(detected(**COUNTRIES), value)
    assert result.action == "select"
    assert result.dom_values == ["HT"]
    assert result.display_value == "Haïti"


def test_select_refuses_values_outside_the_list():
    assert "ne fait pas partie des options" in refused(detected(**COUNTRIES), "Mexico")
    refused(detected(**COUNTRIES), "")


def test_ambiguous_option_is_refused():
    field = detected(field_type=FieldType.SELECT, options=["Paris", "paris"], values=["a", "b"])
    assert plan(field, "Paris").dom_values == ["a"]  # exact match wins
    assert "plusieurs options" in refused(field, "PARIS")


def test_radio_plan():
    field = detected(field_type=FieldType.RADIO, options=["Employed", "Student"], values=["employed", "student"])
    result = plan(field, "student")
    assert (result.action, result.dom_values, result.display_value) == ("radio", ["student"], "Student")


@pytest.mark.parametrize(("value", "checked"), [("true", True), ("Oui", True), ("wi", True), ("yes", True),
                                                ("false", False), ("non", False), ("No", False), ("0", False)])
def test_single_checkbox(value, checked):
    result = plan(detected(field_type=FieldType.CHECKBOX), value)
    assert result.action == "checkbox" and result.checked is checked


def test_single_checkbox_needs_yes_or_no():
    assert "oui ou non" in refused(detected(field_type=FieldType.CHECKBOX), "maybe")


LANGUAGES = dict(
    field_type=FieldType.CHECKBOX, options=["Haitian Creole", "French", "English"], values=["ht", "fr", "en"]
)


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ('["English", "Haitian Creole"]', ["ht", "en"]),
        ("French; english", ["fr", "en"]),
        ("French", ["fr"]),
        ("[]", []),
        ('["French", "fr"]', ["fr"]),
    ],
)
def test_checkbox_group(value, expected):
    result = plan(detected(**LANGUAGES), value)
    assert result.action == "checkbox_group"
    assert result.dom_values == expected
    assert json.loads(result.display_value) == [
        label for label, dom in zip(LANGUAGES["options"], LANGUAGES["values"], strict=True) if dom in expected
    ]


@pytest.mark.parametrize("value", ['["Spanish"]', "[1, 2]", "[broken", "   ", ";;"])
def test_checkbox_group_refusals(value):
    refused(detected(**LANGUAGES), value)
