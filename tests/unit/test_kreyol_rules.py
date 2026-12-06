"""Tests of the deterministic Kreyòl rules.

These rules are NEW (no earlier test cases were found in the repository):
the cases below must be reviewed by a Haitian Creole speaker.
"""

import json

import pytest

from app.intelligence.kreyol_rules import (
    NUMBER_WORDS,
    UNREVIEWED_CANDIDATES,
    RuleMatch,
    apply_rules,
    fold,
    is_uncertain,
    match_option,
    parse_date,
    parse_email,
    parse_number,
    parse_phone,
    parse_yes_no,
)
from app.models.schemas import FormField


def _field(kind: str, options: list[str] | None = None) -> FormField:
    return FormField(field_id="f", field_type=kind, options=options, form_language="en")


# --- normalisation ---------------------------------------------------------------


def test_fold_lowercases_strips_accents_and_apostrophes():
    assert fold("  M'pa SÈTEN  ") == "m pa seten"
    assert fold("Katòz") == "katoz"


# --- yes / no ---------------------------------------------------------------------


@pytest.mark.parametrize("text", ["wi", "Wi", "WI!", "wi, wi", " wi. ", "oui", "yes"])
def test_yes(text):
    assert parse_yes_no(text) is True


@pytest.mark.parametrize("text", ["non", "Non.", "non non", "NO"])
def test_no(text):
    assert parse_yes_no(text) is False


@pytest.mark.parametrize(
    "text",
    ["wi non", "wi men", "petèt", "m pa konnen", "wi, men pa kounye a", "dakò", "se sa", ""],
)
def test_not_a_clear_yes_or_no(text):
    assert parse_yes_no(text) is None


@pytest.mark.parametrize(
    "text", ["petèt", "Petet", "m pa konnen", "Mwen pa konnen.", "m' pa sèten", "pa konnen"]
)
def test_uncertain_answers(text):
    assert is_uncertain(text) is True


@pytest.mark.parametrize("text", ["wi", "mwen konnen", "m pa konnen non plis li"])
def test_not_uncertain(text):
    assert is_uncertain(text) is False


# --- numbers -------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("25", "25"),
        (" 25. ", "25"),
        ("2,5", "2.5"),
        ("2.5", "2.5"),
        ("zewo", "0"),
        ("youn", "1"),
        ("twa", "3"),
        ("sèt", "7"),
        ("set", "7"),
        ("nèf", "9"),
        ("katòz", "14"),
        ("diznèf", "19"),
        ("ven", "20"),
        ("swasant", "60"),
        ("Mwen gen 25 an", "25"),
        ("m gen 3 pitit", "3"),
    ],
)
def test_numbers(text, expected):
    assert parse_number(text) == expected


@pytest.mark.parametrize(
    "text",
    [
        "1,000",  # thousands or decimals?
        "1.000",
        "mwen gen 3 oswa 4 pitit",
        "20 a 25",
        "anviwon 25",
        "m pa gen 25 an",
        "petèt 3",
        "katreven",  # 80: spelling not reviewed
        "vennde",  # 22: spelling not reviewed
        "san",  # 100, but also "without"
        "mwen gen de pitit ak 3 neve",
        "",
    ],
)
def test_numbers_not_certain(text):
    assert parse_number(text) is None


def test_number_words_have_no_doubtful_entries():
    for doubtful in ("san", "katreven", "swasanndis", "yon"):
        assert doubtful not in NUMBER_WORDS


# --- dates -------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("12 me 1990", "1990-05-12"),
        ("12 Me, 1990", "1990-05-12"),
        ("premye janvye 2000", "2000-01-01"),
        ("Mwen fèt 3 jiyè 1985.", "1985-07-03"),
        ("m fèt nan dat 25 desanm 1999", "1999-12-25"),
        ("14 fevriye 2001", "2001-02-14"),
        ("5 out 1970", "1970-08-05"),
        ("2 oktòb 1960", "1960-10-02"),
        ("12 mai 1990", "1990-05-12"),
        ("1er septembre 2010", "2010-09-01"),
        ("29 fevriye 2000", "2000-02-29"),
        ("1990-05-12", "1990-05-12"),
        ("13/05/1990", "1990-05-13"),
        ("05/13/1990", "1990-05-13"),
        ("12/12/1990", "1990-12-12"),
    ],
)
def test_dates(text, expected):
    assert parse_date(text) == expected


@pytest.mark.parametrize(
    "text",
    [
        "05/06/1990",  # 5 June or May 6?
        "12 me 90",  # two-digit year
        "30 fevriye 2000",  # does not exist
        "29 fevriye 2001",
        "12 me",  # no year
        "me 1990",  # no day
        "m pa fèt 12 me 1990",
        "petèt 12 me 1990",
        "12 me 1990 oswa 13 me 1990",
        "12 me 1850",  # out of range
        "",
    ],
)
def test_dates_not_certain(text):
    assert parse_date(text) is None


# --- e-mail and phone -------------------------------------------------------------


def test_email_found_in_sentence():
    assert parse_email("Imèl mwen se jan.pyè@example.com.") == "jan.pyè@example.com"


@pytest.mark.parametrize("text", ["jan arobas example pwen com", "a@x.com oswa b@y.com", ""])
def test_email_not_certain(text):
    assert parse_email(text) is None


@pytest.mark.parametrize("text", ["+509 3712 3456", "(509) 3712-3456", "50937123456"])
def test_phone(text):
    assert parse_phone(text) == text


@pytest.mark.parametrize("text", ["nimewo m se 3712 3456", "123", "12/05/1990"])
def test_phone_not_certain(text):
    assert parse_phone(text) is None


# --- options -----------------------------------------------------------------------


def test_option_exact_match_ignores_case_and_accents():
    assert match_option("haiti", ["Haïti", "France", "Canada"]) == "Haïti"


@pytest.mark.parametrize(
    ("text", "options", "expected"),
    [
        ("wi", ["Yes", "No"], "Yes"),
        ("non", ["Oui", "Non"], "Non"),
        ("Wi", ["Wi", "Non"], "Wi"),
    ],
)
def test_option_yes_no(text, options, expected):
    assert match_option(text, options) == expected


@pytest.mark.parametrize(
    ("text", "options"),
    [
        ("mwen renmen Ayiti", ["Haïti", "France"]),  # not an exact option
        ("wi", ["Student", "Employed"]),  # no yes/no option
        ("haiti", ["Haïti", "HAITI"]),  # two identical options
    ],
)
def test_option_not_certain(text, options):
    assert match_option(text, options) is None


# --- apply_rules ----------------------------------------------------------------


def test_apply_rules_date_field():
    assert apply_rules(_field("date"), "12 me 1990") == RuleMatch("date", "1990-05-12")


def test_apply_rules_number_field():
    assert apply_rules(_field("number"), "ven") == RuleMatch("number", "20")


def test_apply_rules_single_checkbox():
    assert apply_rules(_field("checkbox"), "wi") == RuleMatch("checkbox", "true")
    assert apply_rules(_field("checkbox"), "non") == RuleMatch("checkbox", "false")


def test_apply_rules_checkbox_group_gives_json_list():
    match = apply_rules(_field("checkbox", ["French", "English"]), "english")
    assert match is not None and json.loads(match.value) == ["English"]


def test_apply_rules_radio():
    assert apply_rules(_field("radio", ["Yes", "No"]), "wi") == RuleMatch("radio", "Yes")


def test_apply_rules_uncertain_answer_has_no_value():
    assert apply_rules(_field("date"), "m pa konnen") == RuleMatch("uncertain", None)


@pytest.mark.parametrize(
    ("kind", "text"),
    [
        ("text", "Mwen se etidyan nan enfòmatik."),  # free text: the model translates
        ("textarea", "wi"),
        ("date", "nan mwa me"),
        ("number", "katreven"),
        ("unsupported", "wi"),
        ("date", "   "),
    ],
)
def test_apply_rules_leaves_the_rest_to_the_model(kind, text):
    assert apply_rules(_field(kind), text) is None


def test_doubtful_vocabulary_is_listed_for_review():
    assert "dakò / pa dakò" in UNREVIEWED_CANDIDATES
    assert "san" in UNREVIEWED_CANDIDATES
