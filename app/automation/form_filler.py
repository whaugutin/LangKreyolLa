"""Field filling after explicit confirmation (Member 2).

There is no "click" function here. The only actions are: fill a text field,
select an option, check or uncheck a box or radio button. The submit button
is never touched.

Each fill follows the same steps, all on the authorized page:

1. :func:`app.automation.validator.validate_fill` refuses anything that is
   not confirmed, unknown, restricted or badly typed.
2. The field is located again with its stable locator and inspected live:
   same element type, still visible, enabled and not read-only, same options,
   no new legal wording. Otherwise the page changed: nothing is done.
3. A temporary capture listener cancels any ``submit`` event while acting.
4. The value is inserted, then **read back** from the page and compared.
   If it differs, the page rejects it, or the page navigates, the previous
   state is restored and the result is a failure. Success is never assumed.
"""

from __future__ import annotations

import logging
from typing import Any

from app.automation.browser import BrowserSession
from app.automation.errors import (
    AutomationError,
    BrowserDisconnectedError,
    BrowserNotStartedError,
    FieldChangedError,
    PageChangedError,
    PageNotAuthorizedError,
    UnsupportedPageError,
)
from app.automation.form_detector import DetectedField, legal_restriction
from app.automation.validator import LEGAL_REFUSAL, FillPlan, FillRefused, validate_fill
from app.models.schemas import AutomationResult, FieldType

logger = logging.getLogger(__name__)

ACTION_TIMEOUT_MS = 5_000

# Expected live element for each detected type: (tag, allowed input types).
_EXPECTED_ELEMENT: dict[FieldType, tuple[str, frozenset[str]]] = {
    FieldType.TEXT: ("input", frozenset({"text", "search", "url"})),
    FieldType.EMAIL: ("input", frozenset({"email"})),
    FieldType.DATE: ("input", frozenset({"date"})),
    FieldType.NUMBER: ("input", frozenset({"number"})),
    FieldType.TEL: ("input", frozenset({"tel"})),
    FieldType.TEXTAREA: ("textarea", frozenset({"textarea"})),
    FieldType.SELECT: ("select", frozenset({"select"})),
    FieldType.RADIO: ("input", frozenset({"radio"})),
    FieldType.CHECKBOX: ("input", frozenset({"checkbox"})),
}


class FormFiller:
    """Fills fields of the page authorized in a :class:`BrowserSession`."""

    def __init__(self, session: BrowserSession) -> None:
        self._session = session

    def fill(self, field_id: str, value: str, confirmed: bool) -> AutomationResult:
        """Fill one field after explicit confirmation; never raises."""
        result_id = field_id if isinstance(field_id, str) and field_id else "unknown"
        try:
            if confirmed is True and not self._session.is_running:
                raise BrowserDisconnectedError(
                    "le navigateur est fermé ou pas encore ouvert ; ouvrez le formulaire"
                )
            plan = validate_fill(self._session.last_detection, field_id, value, confirmed)
            detection = self._session.last_detection
            assert detection is not None  # validate_fill refused otherwise
            detected = detection.get(field_id)
            assert detected is not None
            result = self._session.run_on_authorized_page(
                lambda page: _execute(page, detected, plan)
            )
        except FillRefused as exc:
            result = AutomationResult(field_id=result_id, success=False, error=str(exc))
        except AutomationError as exc:
            result = AutomationResult(field_id=result_id, success=False, error=french_error(exc))
        except Exception as exc:  # noqa: BLE001 - the contract returns a result
            result = AutomationResult(
                field_id=result_id, success=False, error=_describe_browser_error(exc)
            )
        logger.info(
            "fill %s: %s", result.field_id, "verified" if result.success else "not filled"
        )
        return result


_FRENCH_ERRORS: list[tuple[type[AutomationError], str]] = [
    (BrowserNotStartedError, "aucun formulaire n'est ouvert ; ouvrez-le puis autorisez-le"),
    (BrowserDisconnectedError, "le navigateur est fermé ou déconnecté ; rouvrez le formulaire"),
    (PageNotAuthorizedError, "la page n'est pas autorisée ; autorisez-la d'abord"),
    (
        PageChangedError,
        "la page a changé depuis son autorisation ; autorisez-la de nouveau puis relancez l'analyse",
    ),
    (UnsupportedPageError, "cette page n'est pas prise en charge"),
]


def french_error(exc: AutomationError) -> str:
    """The message shown to the user for a browser error, in French.

    The session's own exception texts stay in English for the logs; the
    filler's own FieldChangedError messages are already written in French.
    """
    if isinstance(exc, FieldChangedError):
        return str(exc)
    for kind, message in _FRENCH_ERRORS:
        if isinstance(exc, kind):
            return message
    return "le navigateur n'a pas répondu à temps ou a signalé une erreur ; réessayez"


# --------------------------------------------------------------------------
# Contract entry point
# --------------------------------------------------------------------------

_active_filler: FormFiller | None = None


def set_active_session(session: BrowserSession | None) -> None:
    """Select the browser session used by :func:`fill_field` (None to clear)."""
    global _active_filler
    _active_filler = FormFiller(session) if session is not None else None


def fill_field(field_id: str, value: str, confirmed: bool) -> AutomationResult:
    """Fill one field after explicit confirmation.

    Refuses to act unless `confirmed` is exactly True. Never clicks a button,
    never submits. Reads the value back after insertion. Acts on the page of
    the session given to :func:`set_active_session`, using its last detection.
    """
    result_id = field_id if isinstance(field_id, str) and field_id else "unknown"
    if confirmed is not True:
        return AutomationResult(
            field_id=result_id,
            success=False,
            error="refusé : cette valeur n'a pas été confirmée explicitement par l'utilisateur (confirmed=True requis)",
        )
    if _active_filler is None:
        return AutomationResult(
            field_id=result_id,
            success=False,
            error="aucune page autorisée : ouvrez le formulaire puis autorisez-le",
        )
    return _active_filler.fill(field_id, value, confirmed)


# --------------------------------------------------------------------------
# Execution on the page (runs on the Playwright worker thread)
# --------------------------------------------------------------------------


def _execute(page: Any, detected: DetectedField, plan: FillPlan) -> AutomationResult:
    field_id = detected.field.field_id
    locator = _locate(page, detected)
    before = _inspect(locator)
    _check_live(detected, plan, before)

    navigated = AutomationResult(
        field_id=field_id,
        success=False,
        error="la page a changé d'adresse pendant le remplissage ; vérifiez le formulaire",
    )
    url_before = page.url
    page.evaluate(_GUARD_INSTALL)
    # The guard stays active until the very end, including during the
    # restore, whose input/change events could also trigger a submission.
    try:
        _act(locator, plan, detected)
        if page.url != url_before:
            return navigated
        after = _inspect(locator)
        if len(after) != len(before):
            problem: str | None = "le champ a changé sur la page pendant le remplissage"
        else:
            problem = _verify(plan, detected, after)
        if problem is None and _guard_count(page):
            problem = "la page a tenté d'envoyer le formulaire ; l'envoi a été bloqué"
        if problem is not None:
            _restore(locator, before)
            return AutomationResult(
                field_id=field_id,
                success=False,
                error=problem + " ; l'ancienne valeur a été remise",
            )
        return AutomationResult(
            field_id=field_id, success=True, inserted_value=_read_display(plan, detected, after)
        )
    finally:
        _remove_guard(page, url_before)


def _locate(page: Any, detected: DetectedField) -> Any:
    locator = detected.locator
    if locator is None:  # validate_fill already refused this case
        raise FieldChangedError("the field has no stable locator")
    if locator.strategy == "label":
        return page.get_by_label(locator.value, exact=True)
    return page.locator(locator.value)


def _expected_count(detected: DetectedField) -> int:
    field = detected.field
    if field.field_type is FieldType.RADIO or (
        field.field_type is FieldType.CHECKBOX and field.options
    ):
        return len(field.options or [])
    return 1


def _inspect(locator: Any) -> list[dict[str, Any]]:
    return locator.evaluate_all(_INSPECT_SCRIPT)


def _check_live(detected: DetectedField, plan: FillPlan, state: list[dict[str, Any]]) -> None:
    """The page must still contain exactly the field that was detected."""
    changed = FieldChangedError(
        "le champ a changé sur la page depuis l'analyse ; relancez l'analyse du formulaire"
    )
    if len(state) != _expected_count(detected):
        raise changed
    tag, types = _EXPECTED_ELEMENT[detected.field.field_type]
    for element in state:
        if element["tag"] != tag or element["type"] not in types:
            raise changed
        if element["disabled"]:
            raise FieldChangedError("le champ est maintenant désactivé sur la page")
        if element["readonly"] and plan.action == "text":
            raise FieldChangedError("le champ est maintenant en lecture seule sur la page")
        if not element["visible"]:
            raise FieldChangedError("le champ n'est plus visible sur la page")
        live_texts = [element["labelText"], *(o["text"] for o in element["options"] or [])]
        if legal_restriction(detected.field.field_type, live_texts) is not None:
            raise FillRefused(LEGAL_REFUSAL)

    if plan.action in ("radio", "checkbox_group"):
        if [element["value"] for element in state] != list(detected.option_values or []):
            raise changed
    if plan.action == "select":
        enabled = {o["value"] for o in state[0]["options"] if not o["disabled"]}
        if plan.dom_values[0] not in enabled:
            raise changed


def _act(locator: Any, plan: FillPlan, detected: DetectedField) -> None:
    timeout = ACTION_TIMEOUT_MS
    match plan.action:
        case "text":
            locator.fill(plan.text or "", timeout=timeout)
        case "select":
            locator.select_option(value=plan.dom_values[0], timeout=timeout)
        case "checkbox":
            locator.set_checked(bool(plan.checked), timeout=timeout)
        case "radio":
            index = list(detected.option_values or []).index(plan.dom_values[0])
            locator.nth(index).check(timeout=timeout)
        case "checkbox_group":
            for index, dom_value in enumerate(detected.option_values or []):
                locator.nth(index).set_checked(dom_value in plan.dom_values, timeout=timeout)


def _verify(plan: FillPlan, detected: DetectedField, after: list[dict[str, Any]]) -> str | None:
    """Compare what the page really contains with what was asked."""
    mismatch = "la valeur relue dans la page diffère de la valeur confirmée"
    match plan.action:
        case "text":
            if after[0]["value"] != plan.text:
                return mismatch
            if not after[0]["valid"]:
                return "la page a rejeté la valeur (validation du navigateur)"
        case "select":
            if after[0]["value"] != plan.dom_values[0]:
                return mismatch
        case "checkbox":
            if after[0]["checked"] is not plan.checked:
                return mismatch
        case "radio" | "checkbox_group":
            values = list(detected.option_values or [])
            for element, dom_value in zip(after, values, strict=True):
                if element["checked"] is not (dom_value in plan.dom_values):
                    return mismatch
    return None


def _read_display(plan: FillPlan, detected: DetectedField, after: list[dict[str, Any]]) -> str:
    """The value as now present in the page, in the form's own words."""
    if plan.action == "text":
        return str(after[0]["value"])
    if plan.action == "checkbox":
        return "checked" if after[0]["checked"] else "unchecked"
    if plan.action == "select":
        options = detected.field.options or []
        values = detected.option_values or []
        return options[values.index(after[0]["value"])]
    return plan.display_value  # radio and groups: verified equal to the plan


def _restore(locator: Any, before: list[dict[str, Any]]) -> None:
    try:
        locator.evaluate_all(_RESTORE_SCRIPT, before)
    except Exception:  # noqa: BLE001 - reported through the failed result
        logger.warning("could not restore the previous value of a field")


def _guard_count(page: Any) -> int:
    try:
        return int(page.evaluate(_GUARD_COUNT) or 0)
    except Exception:  # noqa: BLE001 - the page may be navigating
        return 0


def _remove_guard(page: Any, url_before: str) -> None:
    if page.url != url_before:
        return
    try:
        page.evaluate(_GUARD_REMOVE)
    except Exception:  # noqa: BLE001 - the page may have navigated
        logger.debug("submit guard not removed (page changed)")


def _describe_browser_error(exc: Exception) -> str:
    from playwright.sync_api import Error as PlaywrightError
    from playwright.sync_api import TimeoutError as PlaywrightTimeoutError

    if isinstance(exc, PlaywrightTimeoutError):
        return "le champ n'a pas répondu à temps (caché, recouvert ou désactivé) ; remplissez-le vous-même"
    message = str(exc).lower()
    if isinstance(exc, PlaywrightError) and (
        "context was destroyed" in message or "navigat" in message
    ):
        return "la page a changé d'adresse pendant le remplissage ; vérifiez le formulaire"
    logger.warning("unexpected browser error during fill: %s", type(exc).__name__)
    return f"erreur inattendue du navigateur ({type(exc).__name__}) ; le champ n'a pas été rempli"


# --------------------------------------------------------------------------
# Page scripts
# --------------------------------------------------------------------------

_INSPECT_SCRIPT = r"""
(elements) => {
  function isRendered(el) {
    if (!el || !el.isConnected) return false;
    if (el.closest('[hidden], [inert], [aria-hidden="true"]')) return false;
    if (typeof el.checkVisibility === "function" &&
        !el.checkVisibility({ checkOpacity: true, checkVisibilityCSS: true,
                              opacityProperty: true, visibilityProperty: true })) return false;
    const rect = el.getBoundingClientRect();
    if (rect.width < 2 || rect.height < 2) return false;
    const x = rect.left + window.scrollX, y = rect.top + window.scrollY;
    if (rect.right + window.scrollX <= 0 || rect.bottom + window.scrollY <= 0) return false;
    if (x >= Math.max(window.innerWidth * 3, 5000) || y >= 100000) return false;
    for (let a = el.parentElement; a && a !== document.body && a !== document.documentElement; a = a.parentElement) {
      const s = getComputedStyle(a);
      if (s.overflowX === "visible" && s.overflowY === "visible") continue;
      const r = a.getBoundingClientRect();
      if ((s.overflowX !== "visible" && r.width < 2) || (s.overflowY !== "visible" && r.height < 2)) return false;
      const clips = (v) => v === "hidden" || v === "clip";
      if (clips(s.overflowX) && (rect.right <= r.left || rect.left >= r.right)) return false;
      if (clips(s.overflowY) && (rect.bottom <= r.top || rect.top >= r.bottom)) return false;
    }
    return true;
  }
  return elements.map((el) => {
    const tag = el.tagName.toLowerCase();
    const type = tag === "input" ? (el.getAttribute("type") || "text").toLowerCase() : tag;
    const isChoice = type === "radio" || type === "checkbox";
    const labels = el.labels ? Array.from(el.labels) : [];
    return {
      tag, type,
      value: isChoice ? el.getAttribute("value") : el.value,
      checked: isChoice ? el.checked : null,
      disabled: el.disabled === true || !!el.closest("fieldset[disabled]"),
      readonly: el.readOnly === true,
      visible: isRendered(el) || (isChoice && labels.some(isRendered)),
      valid: el.validity ? el.validity.valid : true,
      labelText: labels.map((l) => l.innerText).join(" ") || el.getAttribute("aria-label") || "",
      options: tag === "select"
        ? Array.from(el.options).map((o) => ({
            value: o.value, disabled: o.disabled, text: o.label || o.textContent,
          }))
        : null,
    };
  });
}
"""

_RESTORE_SCRIPT = r"""
(elements, before) => {
  elements.forEach((el, i) => {
    const prev = before[i];
    if (!prev) return;
    if (prev.checked !== null) el.checked = prev.checked;
    else el.value = prev.value;
    el.dispatchEvent(new Event("input", { bubbles: true }));
    el.dispatchEvent(new Event("change", { bubbles: true }));
  });
}
"""

# Cancels every form submission while a field is being filled: the submit
# event (buttons, Enter, requestSubmit) and the programmatic form.submit(),
# which fires no event at all.
_GUARD_INSTALL = r"""
() => {
  if (window.__langkreyollaGuard) return;
  const proto = HTMLFormElement.prototype;
  const guard = { submits: 0, submit: proto.submit, requestSubmit: proto.requestSubmit };
  guard.handler = (event) => {
    guard.submits += 1;
    event.preventDefault();
    event.stopImmediatePropagation();
  };
  window.addEventListener("submit", guard.handler, true);
  proto.submit = function () { guard.submits += 1; };
  proto.requestSubmit = function () { guard.submits += 1; };
  window.__langkreyollaGuard = guard;
}
"""

_GUARD_COUNT = r"""
() => (window.__langkreyollaGuard ? window.__langkreyollaGuard.submits : 0)
"""

_GUARD_REMOVE = r"""
() => {
  const guard = window.__langkreyollaGuard;
  if (!guard) return 0;
  window.removeEventListener("submit", guard.handler, true);
  HTMLFormElement.prototype.submit = guard.submit;
  HTMLFormElement.prototype.requestSubmit = guard.requestSubmit;
  delete window.__langkreyollaGuard;
  return guard.submits;
}
"""
