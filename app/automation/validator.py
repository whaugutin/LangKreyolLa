"""Deterministic safety gate for every fill operation (Member 2).

Whatever the caller (orchestrator, LLM suggestion, interface) asks, a value
reaches the page only if :func:`validate_fill` accepts it. The validator does
not touch the page: it turns a confirmed, well-typed value into a
:class:`FillPlan` that the filler executes, or raises :class:`FillRefused`.

Refused, always (CLAUDE.md section 6, MEMBRE_2.md):
- any fill without ``confirmed is True``;
- a field unknown to the current detection, unresolved or without locator;
- password, file upload, payment and CAPTCHA fields;
- legal agreement / declaration checkboxes (the user ticks them);
- disabled or read-only fields, unsupported field types;
- a value that does not match the field type (malformed date, option not
  in the list, ...).

Refusal messages never contain the value itself.
"""

from __future__ import annotations

import json
import re
import unicodedata
from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.automation.form_detector import DetectedField, FormDetection, Restriction
from app.models.schemas import FieldType

MAX_VALUE_LENGTH = 2000

_RESTRICTION_MESSAGES = {
    Restriction.PASSWORD: "l'assistant ne remplit jamais un mot de passe : tapez-le vous-même",
    Restriction.FILE_UPLOAD: "l'assistant ne téléverse jamais de fichier : choisissez-le vous-même",
    Restriction.PAYMENT: "l'assistant ne remplit jamais de données de paiement ou bancaires : saisissez-les vous-même",
    Restriction.CAPTCHA: "l'assistant ne répond jamais à un CAPTCHA",
    Restriction.AUTHENTICATION: (
        "l'assistant ne saisit jamais de code de vérification : tapez-le vous-même"
    ),
    Restriction.LEGAL_AGREEMENT: (
        "l'assistant n'accepte jamais de conditions, de déclaration ni de signature "
        "à votre place : faites-le vous-même"
    ),
}

# Shared with the filler's live check, so both refusals read the same.
LEGAL_REFUSAL = "refusé : " + _RESTRICTION_MESSAGES[Restriction.LEGAL_AGREEMENT]

_TRUE_WORDS = frozenset({"true", "yes", "oui", "wi", "checked", "check", "on", "1", "coche", "cochee"})
_FALSE_WORDS = frozenset(
    {"false", "no", "non", "unchecked", "uncheck", "off", "0", "decoche", "non coche", "pa koche"}
)

_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_NUMBER = re.compile(r"^-?\d+(?:\.\d+)?$")
_TEL = re.compile(r"^\+?[0-9 ()\-.]{4,30}$")
_CONTROL_CHARS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f‪-‮⁦-⁩]")


class FillRefused(Exception):
    """The validator refused the operation. The message is safe to display."""


class FillPlan(BaseModel):
    """A validated operation, ready for the filler.

    ``text`` actions carry ``text``; ``select``/``radio`` carry one DOM value
    in ``dom_values``; ``checkbox`` carries ``checked``; ``checkbox_group``
    carries the DOM values that must be checked (all others are unchecked).
    """

    model_config = ConfigDict(extra="forbid")

    field_id: str = Field(min_length=1)
    action: Literal["text", "select", "radio", "checkbox", "checkbox_group"]
    text: str | None = Field(default=None, repr=False)
    dom_values: list[str] = Field(default_factory=list, repr=False)
    checked: bool | None = None
    display_value: str = Field(repr=False)


def validate_fill(
    detection: FormDetection | None, field_id: str, value: object, confirmed: object
) -> FillPlan:
    """Check everything that can be checked without the page.

    Raises:
        FillRefused: with a message that never includes the value.
    """
    if confirmed is not True:
        raise FillRefused(
            "refusé : cette valeur n'a pas été confirmée explicitement par l'utilisateur "
            "(confirmed=True requis)"
        )
    return plan_fill(detection, field_id, value)


def plan_fill(detection: FormDetection | None, field_id: str, value: object) -> FillPlan:
    """Validate `value` for `field_id` without any confirmation, to show the
    user what would be inserted. Never enough to fill: use validate_fill.

    Raises:
        FillRefused: with a message that never includes the value.
    """
    if detection is None:
        raise FillRefused("refusé : aucun formulaire n'a été analysé sur la page autorisée")
    detected = detection.get(field_id) if isinstance(field_id, str) else None
    if detected is None:
        raise FillRefused("refusé : ce champ est inconnu sur la page actuelle")
    check_field_allowed(detected)
    if not isinstance(value, str):
        raise FillRefused("refusé : la valeur doit être du texte")
    return _plan(detected, value)


def check_field_allowed(detected: DetectedField) -> None:
    """Refuse fields the assistant must never fill, whatever the value."""
    field = detected.field
    if detected.restriction is not None:
        raise FillRefused("refusé : " + _RESTRICTION_MESSAGES[detected.restriction])
    if not detected.resolved or detected.locator is None:
        raise FillRefused(
            "refusé : ce champ n'a pas pu être identifié de façon fiable ; remplissez-le vous-même"
        )
    if field.field_type is FieldType.UNSUPPORTED:
        raise FillRefused("refusé : ce type de champ n'est pas pris en charge ; remplissez-le vous-même")
    if detected.disabled:
        raise FillRefused("refusé : le champ est désactivé sur la page")
    if detected.readonly:
        raise FillRefused("refusé : le champ est en lecture seule sur la page")


def _plan(detected: DetectedField, value: str) -> FillPlan:
    field = detected.field
    field_id = field.field_id
    if _CONTROL_CHARS.search(value):
        raise FillRefused("refusé : la valeur contient des caractères de contrôle invisibles")
    if len(value) > MAX_VALUE_LENGTH:
        raise FillRefused(f"refusé : la valeur dépasse {MAX_VALUE_LENGTH} caractères")

    match field.field_type:
        case FieldType.SELECT | FieldType.RADIO:
            index = _match_option(detected, value)
            return FillPlan(
                field_id=field_id,
                action="select" if field.field_type is FieldType.SELECT else "radio",
                dom_values=[(detected.option_values or [])[index]],
                display_value=(field.options or [])[index],
            )
        case FieldType.CHECKBOX if field.options:
            indexes = _match_options(detected, value)
            values = detected.option_values or []
            labels = field.options or []
            return FillPlan(
                field_id=field_id,
                action="checkbox_group",
                dom_values=[values[i] for i in indexes],
                display_value=json.dumps([labels[i] for i in indexes], ensure_ascii=False),
            )
        case FieldType.CHECKBOX:
            checked = _parse_bool(value)
            return FillPlan(
                field_id=field_id,
                action="checkbox",
                checked=checked,
                display_value="checked" if checked else "unchecked",
            )
        case _:
            text = _check_text(detected, value)
            return FillPlan(field_id=field_id, action="text", text=text, display_value=text)


def _check_text(detected: DetectedField, value: str) -> str:
    field_type = detected.field.field_type
    text = value.strip()
    if not text:
        raise FillRefused("refusé : la valeur est vide")
    if field_type is not FieldType.TEXTAREA and ("\n" in text or "\r" in text):
        raise FillRefused("refusé : ce champ n'accepte qu'une seule ligne")

    constraints = detected.constraints
    if constraints is not None:
        if constraints.max_length is not None and len(text) > constraints.max_length:
            raise FillRefused(f"refusé : la page accepte au plus {constraints.max_length} caractères")
        if constraints.min_length is not None and len(text) < constraints.min_length:
            raise FillRefused(f"refusé : la page demande au moins {constraints.min_length} caractères")

    if field_type is FieldType.EMAIL and not _EMAIL.fullmatch(text):
        raise FillRefused("refusé : ce n'est pas une adresse e-mail valide")
    if field_type is FieldType.TEL and (not _TEL.fullmatch(text) or sum(c.isdigit() for c in text) < 4):
        raise FillRefused("refusé : ce n'est pas un numéro de téléphone valide")
    if field_type is FieldType.DATE:
        _check_date(text, detected)
    if field_type is FieldType.NUMBER:
        _check_number(text, detected)
    if constraints is not None and constraints.pattern:
        _check_pattern(text, constraints.pattern)
    return text


def _check_date(text: str, detected: DetectedField) -> None:
    if not _DATE.fullmatch(text):
        raise FillRefused("refusé : une date s'écrit AAAA-MM-JJ (par exemple 1990-05-17)")
    try:
        day = date.fromisoformat(text)
    except ValueError:
        raise FillRefused("refusé : cette date n'existe pas") from None
    constraints = detected.constraints
    for bound, is_min in ((constraints and constraints.min, True), (constraints and constraints.max, False)):
        if not bound:
            continue
        try:
            limit = date.fromisoformat(bound)
        except ValueError:
            continue  # the page's own bound is malformed; the browser check decides
        if (is_min and day < limit) or (not is_min and day > limit):
            raise FillRefused(f"refusé : la date doit être {'le ou après le' if is_min else 'le ou avant le'} {bound}")


def _check_number(text: str, detected: DetectedField) -> None:
    if not _NUMBER.fullmatch(text):
        raise FillRefused("refusé : ce n'est pas un nombre (chiffres, avec un point pour les décimales)")
    number = float(text)
    constraints = detected.constraints
    for bound, is_min in ((constraints and constraints.min, True), (constraints and constraints.max, False)):
        if not bound:
            continue
        try:
            limit = float(bound)
        except ValueError:
            continue
        if (is_min and number < limit) or (not is_min and number > limit):
            raise FillRefused(f"refusé : le nombre doit être {'au moins' if is_min else 'au plus'} {bound}")


def _check_pattern(text: str, pattern: str) -> None:
    try:
        compiled = re.compile(pattern)
    except re.error:
        return  # JavaScript-only syntax: the browser validity check decides after filling
    if not compiled.fullmatch(text):
        raise FillRefused("refusé : la valeur n'a pas le format demandé par la page")


def _fold(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text.casefold().strip())
    folded = "".join(c for c in decomposed if not unicodedata.combining(c))
    return " ".join(folded.split())


def _match_option(detected: DetectedField, value: str) -> int:
    """Index of the single option matching `value` (label or DOM value)."""
    labels = detected.field.options or []
    values = detected.option_values or []
    wanted = value.strip()
    if not wanted:
        raise FillRefused("refusé : la valeur est vide")
    for candidates in (
        [i for i, label in enumerate(labels) if label == wanted],
        [i for i, dom in enumerate(values) if dom == wanted],
        [i for i, label in enumerate(labels) if _fold(label) == _fold(wanted)],
        [i for i, dom in enumerate(values) if _fold(dom) == _fold(wanted)],
    ):
        if len(candidates) == 1:
            return candidates[0]
        if len(candidates) > 1:
            raise FillRefused("refusé : la valeur correspond à plusieurs options ; choisissez-en une")
    raise FillRefused("refusé : la valeur ne fait pas partie des options de ce champ")


def _match_options(detected: DetectedField, value: str) -> list[int]:
    """Options to check in a checkbox group: a JSON list, or labels separated by ';'."""
    text = value.strip()
    items: list[str]
    if text.startswith("["):
        try:
            parsed = json.loads(text)
        except json.JSONDecodeError:
            raise FillRefused("refusé : la liste d'options est mal formée") from None
        if not isinstance(parsed, list) or not all(isinstance(i, str) for i in parsed):
            raise FillRefused("refusé : la liste d'options ne doit contenir que du texte")
        items = parsed
    else:
        items = [part for part in text.split(";") if part.strip()]
        if not items:
            raise FillRefused("refusé : la valeur est vide ; utilisez [] pour tout décocher")
    indexes: list[int] = []
    for item in items:
        index = _match_option(detected, item)
        if index not in indexes:
            indexes.append(index)
    return sorted(indexes)


def _parse_bool(value: str) -> bool:
    word = _fold(value)
    if word in _TRUE_WORDS:
        return True
    if word in _FALSE_WORDS:
        return False
    raise FillRefused("refusé : une case attend oui ou non (oui/non, wi/non, true/false)")
