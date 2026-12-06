"""Form field detection from the DOM (Member 2).

Detection runs in two steps:

1. ``_EXTRACT_SCRIPT`` is evaluated once in the page. It only *reads* the
   DOM (no click, no focus, no event) and returns plain data about every
   visible form control: type, stable selectors, labels, options, constraints.
2. :func:`build_detection` turns that raw data into validated Pydantic
   objects. This step is pure Python and is unit-tested without a browser.

Page text (labels, placeholders, hints) is untrusted data: it is cleaned,
truncated and stored, never interpreted as an instruction. Keyword matching
on it is only used to *restrict* what may be filled (legal agreements,
payment, CAPTCHA), never to permit anything.
"""

from __future__ import annotations

import logging
import re
import unicodedata
from enum import StrEnum
from typing import Any, Literal
from urllib.parse import urlsplit, urlunsplit

from pydantic import BaseModel, ConfigDict, Field

from app.automation.errors import UnsupportedPageError
from app.models.schemas import FieldType, FormField

logger = logging.getLogger(__name__)

SUPPORTED_SCHEMES = frozenset({"http", "https", "file"})
MAX_TEXT_LENGTH = 300

# Input types that are not questions for the user and are never reported.
_IGNORED_INPUT_TYPES = frozenset({"hidden", "submit", "reset", "button", "image"})

_INPUT_TYPES: dict[str, FieldType] = {
    "text": FieldType.TEXT,
    "search": FieldType.TEXT,
    "url": FieldType.TEXT,
    "email": FieldType.EMAIL,
    "date": FieldType.DATE,
    "number": FieldType.NUMBER,
    "tel": FieldType.TEL,
    "checkbox": FieldType.CHECKBOX,
    "radio": FieldType.RADIO,
}


class Restriction(StrEnum):
    """Why the application must never fill a field itself (CLAUDE.md, section 6)."""

    PASSWORD = "password"
    FILE_UPLOAD = "file_upload"
    PAYMENT = "payment"
    CAPTCHA = "captcha"
    AUTHENTICATION = "authentication"
    LEGAL_AGREEMENT = "legal_agreement"


# Restrictions that make the whole field unsupported (never filled, whatever the type).
_UNSUPPORTED_RESTRICTIONS = frozenset(
    {Restriction.PAYMENT, Restriction.CAPTCHA, Restriction.AUTHENTICATION}
)


class UnresolvedReason(StrEnum):
    """Why a field cannot be identified reliably; the user must help."""

    NO_LABEL = "no_label"
    NO_STABLE_SELECTOR = "no_stable_selector"
    AMBIGUOUS_SELECTOR = "ambiguous_selector"
    MISSING_OPTION_LABEL = "missing_option_label"


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class FieldLocator(_Model):
    """How the automation layer finds a field again. Never screen coordinates.

    ``css`` selectors are built from ``id`` or ``name`` and were checked to be
    unique in the page; ``label`` means the exact accessible label text.
    """

    strategy: Literal["css", "label"]
    value: str = Field(min_length=1)


class FieldConstraints(_Model):
    """HTML constraints declared by the page, used later by the validator."""

    pattern: str | None = None
    min: str | None = None
    max: str | None = None
    min_length: int | None = None
    max_length: int | None = None


class DetectedField(_Model):
    """A :class:`FormField` plus what the automation layer needs to act safely."""

    field: FormField
    resolved: bool
    unresolved_reason: UnresolvedReason | None = None
    restriction: Restriction | None = None
    disabled: bool = False
    readonly: bool = False
    locator: FieldLocator | None = None
    option_values: list[str] | None = None
    hint: str | None = None
    error_message: str | None = None
    constraints: FieldConstraints | None = None

    @property
    def fillable(self) -> bool:
        """True when the field may be offered for filling after confirmation."""
        return (
            self.resolved
            and self.locator is not None
            and self.restriction is None
            and not self.disabled
            and not self.readonly
            and self.field.field_type is not FieldType.UNSUPPORTED
        )


class FormDetection(_Model):
    """Everything found on one page, in DOM order."""

    url: str
    form_language: str | None = None
    fields: list[DetectedField] = Field(default_factory=list)
    ignored_hidden_count: int = 0
    iframe_count: int = 0
    warnings: list[str] = Field(default_factory=list)

    @property
    def supported(self) -> bool:
        """False when nothing on the page can be presented to the user."""
        return bool(self.fields)

    def form_fields(self) -> list[FormField]:
        """The plain contract objects, in DOM order."""
        return [detected.field for detected in self.fields]

    def get(self, field_id: str) -> DetectedField | None:
        """Return the detected field with this id, or None."""
        for detected in self.fields:
            if detected.field.field_id == field_id:
                return detected
        return None

    def to_json(self) -> str:
        """Serialize the detection (for the API and for debugging)."""
        return self.model_dump_json(indent=2)


# --------------------------------------------------------------------------
# Public entry points
# --------------------------------------------------------------------------


def detect_fields(page: Any) -> list[FormField]:
    """Return the fields found on `page` (a Playwright page).

    Synchronous. Password, file, payment and CAPTCHA fields are reported as
    UNSUPPORTED. Fields that cannot be identified reliably are still returned
    (so the interface can ask the user for help); use :func:`detect_form` to
    know which ones are resolved and fillable.
    """
    return detect_form(page).form_fields()


def detect_form(page: Any) -> FormDetection:
    """Read the DOM of `page` and return the full detection result.

    Raises:
        TypeError: `page` is not a Playwright page.
        UnsupportedPageError: the address scheme is not http, https or file.
    """
    if not callable(getattr(page, "evaluate", None)):
        raise TypeError("detect_form expects a Playwright Page")
    scheme = urlsplit(page.url).scheme.lower()
    if scheme not in SUPPORTED_SCHEMES:
        raise UnsupportedPageError(
            f"unsupported page address scheme {scheme!r}; open an http, https or file page"
        )
    raw = page.evaluate(_EXTRACT_SCRIPT)
    detection = build_detection(raw)
    logger.info(
        "form detection: %d fields (%d unresolved, %d restricted), %d hidden ignored",
        len(detection.fields),
        sum(1 for f in detection.fields if not f.resolved),
        sum(1 for f in detection.fields if f.restriction is not None),
        detection.ignored_hidden_count,
    )
    return detection


# --------------------------------------------------------------------------
# Raw data -> validated models (pure Python)
# --------------------------------------------------------------------------


def build_detection(raw: dict[str, Any]) -> FormDetection:
    """Build a :class:`FormDetection` from the data returned by the page script."""
    page_language = normalize_language(raw.get("lang"))
    controls: list[dict[str, Any]] = list(raw.get("controls") or [])

    fields: list[DetectedField] = []
    hidden = 0
    unresolved_counter = 0
    groups: dict[tuple[str, str], list[dict[str, Any]]] = {}
    group_order: list[tuple[str, str] | int] = []

    for index, control in enumerate(controls):
        tag = control.get("tag")
        input_type = (control.get("type") or "text").lower()
        if tag == "input" and input_type in _IGNORED_INPUT_TYPES:
            continue
        if not control.get("visible", False):
            # Invisible or trap fields: ignored, their text is never reported.
            hidden += 1
            continue
        name = control.get("name")
        if tag == "input" and input_type in ("radio", "checkbox") and name:
            if input_type == "radio" or int(control.get("nameCount") or 0) > 1:
                key = (input_type, name)
                if key not in groups:
                    groups[key] = []
                    group_order.append(key)
                groups[key].append(control)
                continue
        group_order.append(index)

    for item in group_order:
        if isinstance(item, tuple):
            detected = _build_group(item[0], item[1], groups[item], page_language)
        else:
            detected = _build_single(controls[item], page_language)
        if detected.field.field_id.startswith("unresolved:"):
            unresolved_counter += 1
            detected = _renumber(detected, unresolved_counter)
        fields.append(detected)

    fields = _resolve_duplicate_ids(fields)
    fields = _check_label_locators(fields)

    warnings: list[str] = []
    if raw.get("captchaFrames"):
        warnings.append("captcha_present")
    if int(raw.get("iframeCount") or 0) > 0:
        warnings.append("iframes_not_analysed")
    if not fields:
        warnings.append("no_fields_detected")

    return FormDetection(
        url=sanitize_url(raw.get("url") or ""),
        form_language=page_language,
        fields=fields,
        ignored_hidden_count=hidden,
        iframe_count=int(raw.get("iframeCount") or 0),
        warnings=warnings,
    )


def _build_single(control: dict[str, Any], page_language: str | None) -> DetectedField:
    tag = control.get("tag")
    input_type = (control.get("type") or "text").lower()
    field_type, restriction = _classify_type(tag, input_type, control)

    label = accessible_label(control)
    options: list[str] | None = None
    option_values: list[str] | None = None
    if field_type is FieldType.SELECT:
        options, option_values = _select_options(control)

    restriction = (
        restriction
        or _sensitive_restriction(control, [label])
        or legal_restriction(field_type, [label, *(options or [])])
    )
    if restriction in _UNSUPPORTED_RESTRICTIONS:
        field_type = FieldType.UNSUPPORTED
    if field_type is FieldType.SELECT and not options:
        field_type = FieldType.UNSUPPORTED
        options, option_values = None, None

    locator, selector_problem = _single_locator(control, label)
    if field_type is FieldType.RADIO:
        # A radio button without a group name is not a usable question.
        options = [label or "?"]
        option_values = [str(control.get("value") or "on")]
        locator, selector_problem = None, UnresolvedReason.NO_STABLE_SELECTOR
    reason = selector_problem
    if label is None and reason is None:
        reason = UnresolvedReason.NO_LABEL
    resolved = reason is None

    field_id = _field_id(control) if locator is not None and locator.strategy == "css" else None
    if field_id is None and locator is not None:
        field_id = f"label:{slugify(locator.value)}"
    if field_id is None or not resolved and selector_problem is not None:
        field_id = "unresolved:0"

    return DetectedField(
        field=FormField(
            field_id=field_id,
            label=label,
            question=label,
            field_type=field_type,
            required=bool(control.get("required")),
            options=options,
            form_language=normalize_language(control.get("lang")) or page_language,
        ),
        resolved=resolved,
        unresolved_reason=reason,
        restriction=restriction,
        disabled=bool(control.get("disabled")),
        readonly=bool(control.get("readonly")),
        locator=locator if selector_problem is None else None,
        option_values=option_values,
        hint=clean_text(control.get("describedByText")),
        error_message=clean_text(control.get("errorText")),
        constraints=_constraints(control),
    )


def _build_group(
    input_type: str, name: str, members: list[dict[str, Any]], page_language: str | None
) -> DetectedField:
    first = members[0]
    field_type = FieldType.RADIO if input_type == "radio" else FieldType.CHECKBOX
    question = clean_text(first.get("groupLabel"))
    options: list[str] = []
    values: list[str] = []
    missing_option_label = False
    for member in members:
        option_label = accessible_label(member)
        if option_label is None:
            missing_option_label = True
            option_label = clean_text(member.get("value")) or "?"
        options.append(option_label)
        values.append(str(member.get("value") if member.get("value") is not None else "on"))

    restriction = _sensitive_restriction(first, [question, *options]) or legal_restriction(
        field_type, [question, *options]
    )
    if restriction in _UNSUPPORTED_RESTRICTIONS:
        field_type = FieldType.UNSUPPORTED

    reason: UnresolvedReason | None = None
    if int(first.get("nameCount") or 0) != len(members):
        reason = UnresolvedReason.AMBIGUOUS_SELECTOR
    elif question is None:
        reason = UnresolvedReason.NO_LABEL
    elif missing_option_label:
        reason = UnresolvedReason.MISSING_OPTION_LABEL

    return DetectedField(
        field=FormField(
            field_id=f"name:{name}",
            label=question,
            question=question,
            field_type=field_type,
            required=any(bool(m.get("required")) for m in members),
            options=options,
            form_language=normalize_language(first.get("lang")) or page_language,
        ),
        resolved=reason is None,
        unresolved_reason=reason,
        restriction=restriction,
        disabled=all(bool(m.get("disabled")) for m in members),
        readonly=False,
        locator=FieldLocator(strategy="css", value=first["groupSelector"])
        if reason is not UnresolvedReason.AMBIGUOUS_SELECTOR and first.get("groupSelector")
        else None,
        option_values=values,
        hint=clean_text(first.get("describedByText")),
        error_message=clean_text(first.get("errorText")),
    )


def _classify_type(
    tag: str | None, input_type: str, control: dict[str, Any]
) -> tuple[FieldType, Restriction | None]:
    if tag == "textarea":
        return FieldType.TEXTAREA, None
    if tag == "select":
        if control.get("multiple"):
            return FieldType.UNSUPPORTED, None
        return FieldType.SELECT, None
    if input_type == "password":
        return FieldType.UNSUPPORTED, Restriction.PASSWORD
    if input_type == "file":
        return FieldType.UNSUPPORTED, Restriction.FILE_UPLOAD
    return _INPUT_TYPES.get(input_type, FieldType.UNSUPPORTED), None


def _single_locator(
    control: dict[str, Any], label: str | None
) -> tuple[FieldLocator | None, UnresolvedReason | None]:
    if control.get("idSelector"):
        if control.get("idUnique"):
            return FieldLocator(strategy="css", value=control["idSelector"]), None
        return None, UnresolvedReason.AMBIGUOUS_SELECTOR
    if control.get("nameSelector"):
        if int(control.get("nameCount") or 0) == 1:
            return FieldLocator(strategy="css", value=control["nameSelector"]), None
        return None, UnresolvedReason.AMBIGUOUS_SELECTOR
    raw_label = _normalize_space(control.get("labelText") or control.get("ariaLabel"))
    if label is not None and raw_label:
        # Uniqueness across the page is checked in _check_label_locators().
        return FieldLocator(strategy="label", value=raw_label[:MAX_TEXT_LENGTH]), None
    return None, UnresolvedReason.NO_STABLE_SELECTOR


def _field_id(control: dict[str, Any]) -> str | None:
    if control.get("id") and control.get("idUnique"):
        return f"id:{control['id']}"
    if control.get("name") and int(control.get("nameCount") or 0) == 1:
        return f"name:{control['name']}"
    return None


def _renumber(detected: DetectedField, number: int) -> DetectedField:
    field = detected.field.model_copy(update={"field_id": f"unresolved:{number}"})
    return detected.model_copy(update={"field": field})


def _resolve_duplicate_ids(fields: list[DetectedField]) -> list[DetectedField]:
    """Two fields may never share an id; mark every duplicate as unresolved."""
    counts: dict[str, int] = {}
    for detected in fields:
        counts[detected.field.field_id] = counts.get(detected.field.field_id, 0) + 1
    result: list[DetectedField] = []
    number = sum(1 for f in fields if f.field.field_id.startswith("unresolved:"))
    for detected in fields:
        if counts[detected.field.field_id] > 1 and not detected.field.field_id.startswith(
            "unresolved:"
        ):
            number += 1
            detected = _renumber(detected, number).model_copy(
                update={
                    "resolved": False,
                    "unresolved_reason": UnresolvedReason.AMBIGUOUS_SELECTOR,
                    "locator": None,
                }
            )
        result.append(detected)
    return result


def _check_label_locators(fields: list[DetectedField]) -> list[DetectedField]:
    """A label locator is only stable if no other field has the same label."""
    labels: dict[str, int] = {}
    for detected in fields:
        if detected.field.label:
            key = detected.field.label.casefold()
            labels[key] = labels.get(key, 0) + 1
    result: list[DetectedField] = []
    for detected in fields:
        locator = detected.locator
        if (
            locator is not None
            and locator.strategy == "label"
            and labels.get((detected.field.label or "").casefold(), 0) > 1
        ):
            detected = detected.model_copy(
                update={
                    "resolved": False,
                    "unresolved_reason": UnresolvedReason.AMBIGUOUS_SELECTOR,
                    "locator": None,
                }
            )
        result.append(detected)
    return result


def _select_options(control: dict[str, Any]) -> tuple[list[str], list[str]]:
    labels: list[str] = []
    values: list[str] = []
    for option in control.get("options") or []:
        value = option.get("value")
        if option.get("disabled") or option.get("hidden") or value in (None, ""):
            # Empty or disabled options are placeholders ("-- Select --").
            continue
        text = clean_text(option.get("text"), strip_marks=False) or clean_text(value)
        if text is None:
            continue
        labels.append(text)
        values.append(str(value))
    return labels, values


def _constraints(control: dict[str, Any]) -> FieldConstraints | None:
    raw = control.get("constraints") or {}
    constraints = FieldConstraints(
        pattern=raw.get("pattern") or None,
        min=raw.get("min") or None,
        max=raw.get("max") or None,
        min_length=_positive_int(raw.get("minLength")),
        max_length=_positive_int(raw.get("maxLength")),
    )
    return constraints if constraints.model_dump(exclude_none=True) else None


def _positive_int(value: Any) -> int | None:
    try:
        number = int(value)
    except (TypeError, ValueError):
        return None
    return number if number >= 0 else None


# --------------------------------------------------------------------------
# Text helpers
# --------------------------------------------------------------------------

_CONTROL_CHARS = re.compile(r"[\x00-\x08\x0b-\x1f\x7f​-‏‪-‮⁦-⁩]")
_TRAILING_MARKS = re.compile(r"[\s:*：]+$")
_LEADING_MARKS = re.compile(r"^[\s*]+")


def _normalize_space(text: Any) -> str:
    if not isinstance(text, str):
        return ""
    return " ".join(_CONTROL_CHARS.sub(" ", text).split())


def clean_text(text: Any, *, strip_marks: bool = True) -> str | None:
    """Normalize untrusted page text: whitespace, control characters, length.

    With `strip_marks`, the trailing ``*`` and ``:`` used to decorate labels
    ("Full name *", "Nom complet :") are removed. Returns None for empty text.
    """
    cleaned = _normalize_space(text)
    if strip_marks:
        cleaned = _LEADING_MARKS.sub("", _TRAILING_MARKS.sub("", cleaned))
    if len(cleaned) > MAX_TEXT_LENGTH:
        cleaned = cleaned[: MAX_TEXT_LENGTH - 1].rstrip() + "…"
    return cleaned or None


def accessible_label(control: dict[str, Any]) -> str | None:
    """Approximate the accessible name: aria-labelledby, aria-label, <label>,
    title, then placeholder."""
    for key in ("labelledByText", "ariaLabel", "labelText", "title", "placeholder"):
        text = clean_text(control.get(key))
        if text:
            return text
    return None


def normalize_language(value: Any) -> str | None:
    """Return a two-letter ISO 639-1 code from a lang attribute, or None."""
    if not isinstance(value, str):
        return None
    primary = value.strip().lower().replace("_", "-").split("-")[0]
    return primary if re.fullmatch(r"[a-z]{2}", primary) else None


def slugify(text: str) -> str:
    """ASCII slug used for label-based field ids."""
    ascii_text = _fold(text)
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_text).strip("-")
    return slug[:60] or "field"


def sanitize_url(url: str) -> str:
    """Drop query, fragment, credentials and local folders from an address."""
    parts = urlsplit(url)
    if parts.scheme == "file":
        filename = parts.path.rsplit("/", 1)[-1]
        return f"file:///…/{filename}" if filename else "file:///"
    host = parts.hostname or ""
    if parts.port:
        host = f"{host}:{parts.port}"
    return urlunsplit((parts.scheme, host, parts.path, "", ""))


def _fold(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text.casefold())
    return "".join(c for c in decomposed if not unicodedata.combining(c)).replace("’", "'")


# --------------------------------------------------------------------------
# Restrictions (rules 4 to 8). Matching only ever adds restrictions.
# --------------------------------------------------------------------------

_LEGAL_PATTERNS = [
    r"\bterms\b",
    r"\bconditions\b",
    r"\bi (?:agree|accept|consent|declare|certify|confirm|attest)\b",
    r"\bprivacy policy\b",
    r"\bunder penalty\b",
    r"\bperjury\b",
    r"\bj'(?:accepte|atteste)\b",
    r"\bje (?:declare|certifie|consens|confirme|reconnais)\b",
    r"\bsur l'honneur\b",
    r"\bpolitique de confidentialite\b",
    r"\bmentions legales\b",
    r"\bcgu\b",
    r"\bcgv\b",
]
# Typing one's name as a signature signs a declaration (rule 4).
_SIGNATURE_PATTERNS = [
    r"\bsignature\b",
    r"\bsign here\b",
    r"\be-?sign(?:ature)?\b",
    r"\bsignez\b",
    r"\bsiyati\b",
]
_LEGAL = re.compile("|".join(_LEGAL_PATTERNS + _SIGNATURE_PATTERNS))
_SIGNATURE = re.compile("|".join(_SIGNATURE_PATTERNS))

_CHOICE_TYPES = frozenset({FieldType.CHECKBOX, FieldType.RADIO, FieldType.SELECT})
_TEXT_TYPES = frozenset(
    {FieldType.TEXT, FieldType.TEXTAREA, FieldType.EMAIL, FieldType.DATE, FieldType.NUMBER, FieldType.TEL}
)

# Card expiry dates are caught through autocomplete="cc-exp"; a plain
# "expiry date" label is not matched because passports have one too.
_PAYMENT = re.compile(
    r"card ?number|credit ?card|debit ?card|\bcvv2?\b|\bcvc\b|card security code"
    r"|\biban\b|\bswift\b|numero de carte|carte bancaire|carte de credit|cryptogramme"
    r"|bank ?account|account ?number|routing ?number|\baba number\b|sort ?code"
    r"|numero de compte|compte bancaire|\brib\b|nimewo kont|kont bank"
)
_CAPTCHA = re.compile(r"captcha|g-recaptcha|h-captcha|cf-turnstile")
# One-time and verification codes belong to authentication (rule 7).
_AUTHENTICATION = re.compile(
    r"one ?time ?(?:pass)?code|one ?time password|verification code|security code|\botp\b"
    r"|\b2fa\b|\bmfa\b|authenticator code|code de verification|code de confirmation"
    r"|code a usage unique|code de securite|kod verifikasyon"
)


def is_legal_text(text: str | None) -> bool:
    """True if `text` looks like a legal agreement, declaration or signature (en/fr/ht)."""
    return bool(text) and bool(_LEGAL.search(_fold(text or "")))


def is_signature_text(text: str | None) -> bool:
    """True if `text` asks for a signature (en/fr/ht)."""
    return bool(text) and bool(_SIGNATURE.search(_fold(text or "")))


def legal_restriction(field_type: FieldType, texts: list[str | None]) -> Restriction | None:
    """LEGAL_AGREEMENT when a field would accept, declare or sign on the user's behalf.

    Choices (checkbox, radio, list) are checked against the question and every
    option; text fields only against signature wording, so an ordinary
    question mentioning "conditions" stays fillable.
    """
    if field_type in _CHOICE_TYPES and any(is_legal_text(t) for t in texts):
        return Restriction.LEGAL_AGREEMENT
    if field_type in _TEXT_TYPES and any(is_signature_text(t) for t in texts):
        return Restriction.LEGAL_AGREEMENT
    return None


def _sensitive_restriction(
    control: dict[str, Any], texts: list[str | None]
) -> Restriction | None:
    identifiers = " ".join(
        str(control.get(key) or "") for key in ("id", "name", "className", "autocomplete")
    )
    folded_ids = _fold(identifiers)
    if _CAPTCHA.search(folded_ids):
        return Restriction.CAPTCHA
    autocomplete = (control.get("autocomplete") or "").lower()
    if autocomplete.startswith("cc-"):
        return Restriction.PAYMENT
    if "one-time-code" in autocomplete.split():
        return Restriction.AUTHENTICATION
    spaced_ids = re.sub(r"[_\-\[\].]+", " ", folded_ids)
    folded_texts = " ".join(_fold(t) for t in texts if t)
    if _PAYMENT.search(spaced_ids) or _PAYMENT.search(folded_texts):
        return Restriction.PAYMENT
    if "captcha" in folded_texts:
        return Restriction.CAPTCHA
    if _AUTHENTICATION.search(spaced_ids) or _AUTHENTICATION.search(folded_texts):
        return Restriction.AUTHENTICATION
    return None


# --------------------------------------------------------------------------
# Page script: read-only DOM extraction (main frame only)
# --------------------------------------------------------------------------

_EXTRACT_SCRIPT = r"""
() => {
  const SKIP_TEXT_TAGS = new Set(["INPUT", "SELECT", "TEXTAREA", "BUTTON", "SCRIPT", "STYLE", "TEMPLATE", "NOSCRIPT"]);

  function isRendered(el) {
    if (!el || !el.isConnected) return false;
    if (el.closest('[hidden], [inert], [aria-hidden="true"]')) return false;
    if (typeof el.checkVisibility === "function" &&
        !el.checkVisibility({ checkOpacity: true, checkVisibilityCSS: true,
                              opacityProperty: true, visibilityProperty: true })) {
      return false;
    }
    const style = getComputedStyle(el);
    if (style.display === "none" || style.visibility === "hidden" || style.visibility === "collapse") return false;
    const rect = el.getBoundingClientRect();
    if (rect.width < 2 || rect.height < 2) return false;
    if (isOffPage(rect) || isClipped(el, rect)) return false;
    return true;
  }

  // Traps are often pushed far off the page, in any direction.
  function isOffPage(rect) {
    const x = rect.left + window.scrollX, y = rect.top + window.scrollY;
    if (rect.right + window.scrollX <= 0 || rect.bottom + window.scrollY <= 0) return true;
    return x >= Math.max(window.innerWidth * 3, 5000) || y >= 100000;
  }

  // Hidden by an ancestor that clips its content (overflow hidden/clip, or a
  // zero-size scroll box).
  function isClipped(el, rect) {
    for (let a = el.parentElement; a && a !== document.body && a !== document.documentElement; a = a.parentElement) {
      const s = getComputedStyle(a);
      if (s.overflowX === "visible" && s.overflowY === "visible") continue;
      const r = a.getBoundingClientRect();
      if ((s.overflowX !== "visible" && r.width < 2) || (s.overflowY !== "visible" && r.height < 2)) return true;
      const clips = (v) => v === "hidden" || v === "clip";
      if (clips(s.overflowX) && (rect.right <= r.left || rect.left >= r.right)) return true;
      if (clips(s.overflowY) && (rect.bottom <= r.top || rect.top >= r.bottom)) return true;
    }
    return false;
  }

  // Visible text only: hidden spans (a classic injection trick) are skipped.
  function visibleText(node, includeHidden) {
    let out = "";
    for (const child of node.childNodes) {
      if (child.nodeType === Node.TEXT_NODE) {
        out += child.textContent;
      } else if (child.nodeType === Node.ELEMENT_NODE) {
        if (SKIP_TEXT_TAGS.has(child.tagName)) continue;
        if (!includeHidden) {
          if (child.closest('[hidden], [aria-hidden="true"]')) continue;
          const style = getComputedStyle(child);
          if (style.display === "none" || style.visibility === "hidden") continue;
        }
        out += " " + visibleText(child, includeHidden) + " ";
      }
    }
    return out;
  }

  function textOfIds(ids) {
    if (!ids) return null;
    const parts = [];
    for (const id of ids.split(/\s+/)) {
      const ref = id && document.getElementById(id);
      if (ref) parts.push(visibleText(ref, !isRendered(ref)));
    }
    return parts.join(" ");
  }

  function labelText(el) {
    if (!el.labels || el.labels.length === 0) return null;
    return Array.from(el.labels).map((l) => visibleText(l, false)).join(" ");
  }

  function labelsRendered(el) {
    return !!el.labels && Array.from(el.labels).some(isRendered);
  }

  function groupLabel(el) {
    const group = el.closest('fieldset, [role="radiogroup"], [role="group"]');
    if (!group) return null;
    if (group.tagName === "FIELDSET") {
      const legend = Array.from(group.children).find((c) => c.tagName === "LEGEND");
      if (legend) return visibleText(legend, false);
    }
    return textOfIds(group.getAttribute("aria-labelledby")) || group.getAttribute("aria-label");
  }

  function count(selector) {
    try { return document.querySelectorAll(selector).length; } catch (e) { return 0; }
  }

  const controls = [];
  for (const el of document.querySelectorAll("input, select, textarea")) {
    const tag = el.tagName.toLowerCase();
    const type = tag === "input" ? (el.getAttribute("type") || "text").toLowerCase() : tag;
    const id = el.getAttribute("id") || null;
    const name = el.getAttribute("name") || null;
    const isChoice = type === "radio" || type === "checkbox";
    const visible = isRendered(el) || (isChoice && labelsRendered(el) &&
                    !el.closest('[hidden], [inert], [aria-hidden="true"]'));

    const idSelector = id ? "#" + CSS.escape(id) : null;
    const nameSelector = name ? tag + (tag === "input" ? '[type="' + type + '"]' : "") +
                                '[name="' + CSS.escape(name) + '"]' : null;
    const invalid = el.getAttribute("aria-invalid") === "true";

    const control = {
      tag, type, id, name, visible,
      idSelector,
      idUnique: id ? count(idSelector) === 1 : false,
      nameSelector,
      nameCount: name ? count(nameSelector) : 0,
      groupSelector: isChoice && name ? nameSelector : null,
      value: isChoice ? el.getAttribute("value") : null,
      labelText: labelText(el),
      ariaLabel: el.getAttribute("aria-label"),
      labelledByText: textOfIds(el.getAttribute("aria-labelledby")),
      placeholder: el.getAttribute("placeholder"),
      title: el.getAttribute("title"),
      groupLabel: groupLabel(el),
      describedByText: textOfIds(el.getAttribute("aria-describedby")),
      errorText: invalid ? textOfIds(el.getAttribute("aria-errormessage")) : null,
      required: el.required === true || el.getAttribute("aria-required") === "true",
      disabled: el.disabled === true || !!el.closest("fieldset[disabled]"),
      readonly: el.readOnly === true || el.getAttribute("aria-readonly") === "true",
      multiple: el.multiple === true,
      autocomplete: el.getAttribute("autocomplete"),
      className: typeof el.className === "string" ? el.className : null,
      lang: (el.closest("[lang]") || document.documentElement).getAttribute("lang"),
      constraints: {
        pattern: el.getAttribute("pattern"),
        min: el.getAttribute("min"),
        max: el.getAttribute("max"),
        minLength: el.getAttribute("minlength"),
        maxLength: el.getAttribute("maxlength"),
      },
      options: tag === "select"
        ? Array.from(el.options).map((o) => ({
            text: o.label || o.textContent, value: o.value,
            disabled: o.disabled, hidden: o.hidden,
          }))
        : null,
    };
    controls.push(control);
  }

  const frames = Array.from(document.querySelectorAll("iframe"));
  const captchaFrames = frames.some((f) => /captcha|recaptcha|hcaptcha|turnstile/i.test(
    (f.getAttribute("src") || "") + " " + (f.getAttribute("title") || "")));

  return {
    url: location.href,
    lang: document.documentElement.getAttribute("lang"),
    iframeCount: frames.length,
    captchaFrames,
    controls,
  };
}
"""
