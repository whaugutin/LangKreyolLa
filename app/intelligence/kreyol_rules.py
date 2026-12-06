"""Deterministic Haitian Creole rules, applied before the language model.

These rules are NEW: no earlier implementation was found in the repository
history (no TypeScript rules, no commit b3db7e2). They must be reviewed by a
Haitian Creole speaker before being trusted.

Design rules:
- A rule returns a value only when the answer is unambiguous; otherwise it
  returns None and the caller asks the language model (or the user).
- Only vocabulary we are sure of is used. Doubtful words are listed in
  `UNREVIEWED_CANDIDATES` and deliberately NOT used.
- Whole-answer matching: a rule never picks a value out of a longer sentence
  unless the sentence shape is explicitly supported (for example "mwen fèt
  12 me 1990"), so negations and hedges are never ignored.
- Nothing is logged here.
"""

import json
import re
import unicodedata
from dataclasses import dataclass
from datetime import date

from app.models.schemas import FieldType, FormField

# --- text normalisation ------------------------------------------------------


def fold(text: str) -> str:
    """Lowercase, strip accents, turn apostrophes into spaces, collapse spaces.

    "M'pa SÈTEN " -> "m pa seten". Punctuation other than apostrophes is kept.
    """
    decomposed = unicodedata.normalize("NFD", text.casefold())
    stripped = "".join(c for c in decomposed if not unicodedata.combining(c))
    stripped = re.sub(r"['’`]", " ", stripped)
    return " ".join(stripped.split())


def words(text: str) -> str:
    """`fold`, then drop every punctuation sign: "Wi, wi!" -> "wi wi"."""
    return " ".join(re.sub(r"[^\w\s]", " ", fold(text)).split())


# --- vocabulary (folded forms) ----------------------------------------------

YES_ANSWERS = frozenset({"wi", "wi wi", "oui", "yes"})
NO_ANSWERS = frozenset({"non", "non non", "no"})

# "maybe", "I don't know", "I'm not sure": the user explicitly has no answer.
UNCERTAIN_ANSWERS = frozenset(
    {
        "petet",
        "m pa konnen",
        "mwen pa konnen",
        "pa konnen",
        "m pa seten",
        "mwen pa seten",
    }
)

# Option labels a form uses for yes / no, in English, French or Kreyòl.
_YES_OPTION_LABELS = frozenset({"yes", "oui", "wi"})
_NO_OPTION_LABELS = frozenset({"no", "non"})

# Cardinal numbers we are sure of. Composite numbers (21-29, 31-39, ...,
# 70, 80, 90) have several spellings in use: they are left to the model.
NUMBER_WORDS: dict[str, int] = {
    "zewo": 0,
    "en": 1,
    "youn": 1,
    "de": 2,
    "twa": 3,
    "kat": 4,
    "senk": 5,
    "sis": 6,
    "set": 7,
    "uit": 8,
    "nef": 9,
    "dis": 10,
    "onz": 11,
    "douz": 12,
    "trez": 13,
    "katoz": 14,
    "kenz": 15,
    "sez": 16,
    "diset": 17,
    "dizuit": 18,
    "diznef": 19,
    "ven": 20,
    "trant": 30,
    "karant": 40,
    "senkant": 50,
    "swasant": 60,
}

# Month names: Kreyòl, plus French (users often mix both).
MONTHS: dict[str, int] = {
    "janvye": 1,
    "fevriye": 2,
    "mas": 3,
    "avril": 4,
    "me": 5,
    "jen": 6,
    "jiye": 7,
    "out": 8,
    "septanm": 9,
    "oktob": 10,
    "novanm": 11,
    "desanm": 12,
    "janvier": 1,
    "fevrier": 2,
    "mars": 3,
    "mai": 5,
    "juin": 6,
    "juillet": 7,
    "aout": 8,
    "septembre": 9,
    "octobre": 10,
    "novembre": 11,
    "decembre": 12,
}

# Words a speaker should confirm before they are added to the rules above.
UNREVIEWED_CANDIDATES: dict[str, str] = {
    "dakò / pa dakò": "agree / disagree: a yes/no answer, or only for consent?",
    "se sa": "'that's right': a yes in every context?",
    "pa ditou": "'not at all': a no in every context?",
    "m pa si": "'I'm not sure': common enough to add?",
    "san": "100, but also 'without' and 'blood'",
    "vennyen / venteyen, vennde, ...": "spellings of 21-29 and 31-69",
    "vennsenk": "25: a live model read it as 55; until reviewed, digits are required",
    "swasanndis, katreven, katrevendis": "70, 80, 90 and their compounds",
    "jiyet": "variant of jiyè (July)?",
    "anviwon / apeprè": "'about': treated as a hedge (no value), confirm",
}

# Hedges and negations: their presence blocks number extraction from a sentence.
_BLOCKING_TOKENS = frozenset({"pa", "petet", "anviwon", "apepre", "oswa", "konnen"})

# --- results -----------------------------------------------------------------


@dataclass(frozen=True)
class RuleMatch:
    """Outcome of a deterministic rule.

    `value` is the normalized value; None means the user explicitly said they
    do not know (the caller must ask for clarification, never guess).
    """

    rule: str
    value: str | None


# --- individual rules ----------------------------------------------------------


def parse_yes_no(text: str) -> bool | None:
    """Return True for "wi", False for "non", None for anything else."""
    answer = words(text)
    if answer in YES_ANSWERS:
        return True
    if answer in NO_ANSWERS:
        return False
    return None


def is_uncertain(text: str) -> bool:
    """True when the whole answer says "maybe" / "I don't know"."""
    return words(text) in UNCERTAIN_ANSWERS


_DIGITS = re.compile(r"^\d+(?:[.,]\d+)?$")
_NUMBER_IN_SENTENCE = re.compile(r"\d+(?:[.,]\d+)?")


def _canonical_number(token: str) -> str | None:
    separator = "," if "," in token else "." if "." in token else None
    if separator is None:
        return token
    whole, decimals = token.split(separator, 1)
    if len(decimals) == 3:  # "1,000" / "1.000": thousands or decimals? Ambiguous.
        return None
    return f"{whole}.{decimals}"


def parse_number(text: str) -> str | None:
    """Return the number as digits ("25", "2.5"), or None if not certain.

    Accepted: a bare number ("25", "2,5"), a sure number word ("ven"), or a
    sentence with exactly one number and no hedge or negation
    ("Mwen gen 25 an").
    """
    answer = fold(text).strip(" .!?")
    if _DIGITS.match(answer):
        return _canonical_number(answer)
    bare = words(text)
    if bare in NUMBER_WORDS:
        return str(NUMBER_WORDS[bare])
    tokens = bare.split()
    if _BLOCKING_TOKENS.intersection(tokens):
        return None
    found = _NUMBER_IN_SENTENCE.findall(answer)
    if len(found) != 1 or any(t in NUMBER_WORDS for t in tokens):
        return None
    return _canonical_number(found[0])


_DATE_PREFIX = r"(?:(?:mwen|m) fet )?(?:(?:le|nan dat) )?"
_MONTH_NAMES = "|".join(sorted(MONTHS, key=len, reverse=True))
_DATE_WORDS = re.compile(
    rf"^{_DATE_PREFIX}(?P<day>\d{{1,2}}|premye|1er) (?P<month>{_MONTH_NAMES}) "
    rf"(?P<year>\d{{4}})$"
)
_DATE_ISO = re.compile(r"^(?P<year>\d{4})-(?P<month>\d{1,2})-(?P<day>\d{1,2})$")
_DATE_NUMERIC = re.compile(r"^(?P<a>\d{1,2})[/.-](?P<b>\d{1,2})[/.-](?P<year>\d{4})$")

_MIN_YEAR, _MAX_YEAR = 1900, 2100


def _make_date(year: int, month: int, day: int) -> date | None:
    if not _MIN_YEAR <= year <= _MAX_YEAR:
        return None
    try:
        return date(year, month, day)
    except ValueError:
        return None


def parse_date(text: str) -> str | None:
    """Return an ISO date "YYYY-MM-DD", or None if not certain.

    Accepted: "12 me 1990", "premye janvye 2000", "mwen fèt 12 me 1990",
    "1990-05-12", and "13/05/1990". A numeric date that reads both as
    day/month and month/day ("05/06/1990") is ambiguous: None.
    Two-digit years are ambiguous: None.
    """
    answer = re.sub(r"[,!?]", " ", fold(text))
    answer = " ".join(answer.split()).rstrip(".")
    if match := _DATE_WORDS.match(answer):
        raw_day = match["day"]
        day = 1 if raw_day in ("premye", "1er") else int(raw_day)
        result = _make_date(int(match["year"]), MONTHS[match["month"]], day)
        return result.isoformat() if result else None
    if match := _DATE_ISO.match(answer):
        result = _make_date(int(match["year"]), int(match["month"]), int(match["day"]))
        return result.isoformat() if result else None
    if match := _DATE_NUMERIC.match(answer):
        year, a, b = int(match["year"]), int(match["a"]), int(match["b"])
        readings = {d for d in (_make_date(year, b, a), _make_date(year, a, b)) if d}
        if len(readings) == 1:
            return readings.pop().isoformat()
    return None


_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")


def parse_email(text: str) -> str | None:
    """Return the single e-mail address written in the answer, or None."""
    found = _EMAIL.findall(text)
    if len(found) != 1:
        return None
    return found[0].rstrip(".")


_PHONE = re.compile(r"^\+?[\d\s().-]+$")


def parse_phone(text: str) -> str | None:
    """Return the answer as typed if it is only a phone number, else None."""
    answer = text.strip().rstrip(".")
    digits = re.sub(r"\D", "", answer)
    if _PHONE.match(answer) and 7 <= len(digits) <= 15:
        return answer
    return None


def match_option(text: str, options: list[str]) -> str | None:
    """Return the one option the answer names exactly, or None.

    Case and accents are ignored. Yes/no answers also pick a yes/no option
    ("wi" picks "Yes" or "Oui") when exactly one option matches.
    """
    answer = words(text)
    exact = [o for o in options if words(o) == answer]
    if len(exact) == 1:
        return exact[0]
    if exact:
        return None
    yes_no = parse_yes_no(text)
    if yes_no is None:
        return None
    labels = _YES_OPTION_LABELS if yes_no else _NO_OPTION_LABELS
    matching = [o for o in options if words(o) in labels]
    return matching[0] if len(matching) == 1 else None


# --- entry point -----------------------------------------------------------------


def apply_rules(field: FormField, response: str) -> RuleMatch | None:
    """Try the deterministic rules for `field`; None means "ask the model".

    The returned values follow the automation layer's formats: ISO dates,
    digits for numbers, "true"/"false" for a single checkbox, an option label
    for select/radio, a JSON list of labels for a checkbox group.
    """
    if not response or not response.strip():
        return None
    if is_uncertain(response):
        return RuleMatch("uncertain", None)

    kind = field.field_type
    value: str | None = None
    rule = kind.value
    if kind is FieldType.DATE:
        value = parse_date(response)
    elif kind is FieldType.NUMBER:
        value = parse_number(response)
    elif kind is FieldType.EMAIL:
        value = parse_email(response)
    elif kind is FieldType.TEL:
        value = parse_phone(response)
    elif kind in (FieldType.SELECT, FieldType.RADIO):
        value = match_option(response, field.options or [])
    elif kind is FieldType.CHECKBOX and not field.options:
        yes_no = parse_yes_no(response)
        value = None if yes_no is None else ("true" if yes_no else "false")
    elif kind is FieldType.CHECKBOX:
        option = match_option(response, field.options or [])
        value = json.dumps([option], ensure_ascii=False) if option else None
    return RuleMatch(rule, value) if value is not None else None
