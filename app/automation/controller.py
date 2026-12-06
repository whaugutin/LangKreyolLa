"""Glue between the desktop application and the browser block (Member 2).

The workflow runs in a Qt worker thread, while Playwright objects may only be
used from the thread that created them. The workflow therefore never gets a
raw Playwright page: it calls :meth:`BrowserController.detect_fields` and
:meth:`BrowserController.preview`, and ``fill_field`` acts through the active
:class:`BrowserSession`, whose own worker thread runs every Playwright call.

Flow in the application:
1. the user opens a form: :meth:`open` (launches the browser if needed);
2. the user explicitly authorizes the displayed page: :meth:`authorize`;
3. the workflow detects the fields, previews each value, and fills only
   after the user's confirmation.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from typing import Any

from app.automation.browser import BrowserSession
from app.automation.errors import BrowserNotStartedError
from app.automation.form_detector import DetectedField, Restriction
from app.automation.form_filler import set_active_session
from app.automation.validator import plan_fill
from app.models.schemas import FieldType, FormField

logger = logging.getLogger(__name__)

# Playwright's Chromium first; Microsoft Edge (installed with Windows 10/11)
# if Chromium was never downloaded with `playwright install chromium`.
DEFAULT_CHANNELS: tuple[str | None, ...] = (None, "msedge")


def workflow_field(detected: DetectedField) -> FormField:
    """The field as the workflow should see it.

    Fields the assistant must not fill (restricted, unresolved, disabled...)
    are handed over as UNSUPPORTED, so the workflow skips them and the user
    fills them in the browser.
    """
    if detected.fillable:
        return detected.field
    return detected.field.model_copy(update={"field_type": FieldType.UNSUPPORTED})


_RESTRICTION_REASONS = {
    Restriction.PASSWORD: "mot de passe",
    Restriction.FILE_UPLOAD: "fichier à téléverser",
    Restriction.PAYMENT: "paiement ou données bancaires",
    Restriction.CAPTCHA: "CAPTCHA",
    Restriction.AUTHENTICATION: "code de vérification",
    Restriction.LEGAL_AGREEMENT: "conditions, déclaration ou signature",
}


def skip_reason(detected: DetectedField) -> str:
    """Short French reason why the user must fill this field themselves."""
    if detected.restriction is not None:
        return _RESTRICTION_REASONS[detected.restriction]
    if not detected.resolved:
        return "champ non identifié de façon fiable"
    if detected.disabled:
        return "champ désactivé"
    if detected.readonly:
        return "champ en lecture seule"
    return "type de champ non pris en charge"


class BrowserController:
    """Owns the application's browser session; safe to call from any thread."""

    def __init__(
        self,
        *,
        headless: bool = False,
        channels: Sequence[str | None] = DEFAULT_CHANNELS,
    ) -> None:
        self._headless = headless
        self._channels = tuple(channels)
        self._session: BrowserSession | None = None
        self._authorized_url: str | None = None
        self.channel: str | None = None

    # -- lifecycle -------------------------------------------------------------

    def ensure_started(self) -> BrowserSession:
        """Launch the browser window if it is not running."""
        if self._session is not None and self._session.is_running:
            return self._session
        self.close()
        last_error: Exception | None = None
        for channel in self._channels:
            session = BrowserSession(headless=self._headless, channel=channel)
            try:
                session.start()
            except Exception as exc:  # noqa: BLE001 - try the next browser
                logger.warning("browser channel %s unavailable: %s", channel or "chromium", type(exc).__name__)
                last_error = exc
                continue
            self._session = session
            self.channel = channel
            set_active_session(session)
            logger.info("browser started: %s", channel or "chromium")
            return session
        raise BrowserNotStartedError(
            "no browser could be started; run: python -m playwright install chromium"
        ) from last_error

    def close(self) -> None:
        """Close the browser window. Safe to call twice."""
        session, self._session = self._session, None
        self._authorized_url = None
        if session is not None:
            set_active_session(None)
            session.close()

    # -- user actions ----------------------------------------------------------

    def open(self, url: str) -> str:
        """Open `url` in the controlled window. Any authorization is withdrawn."""
        session = self.ensure_started()
        self._authorized_url = None
        return session.open(url)

    def current_url(self) -> str:
        """Address of the page displayed in the controlled window."""
        return self._require().current_url()

    def authorize(self) -> str:
        """Record the user's explicit permission for the displayed page."""
        self._authorized_url = self._require().authorize()
        return self._authorized_url

    def revoke(self) -> None:
        """Withdraw the authorization."""
        self._authorized_url = None
        if self._session is not None:
            self._session.revoke()

    @property
    def is_running(self) -> bool:
        return self._session is not None and self._session.is_running

    @property
    def authorized_url(self) -> str | None:
        """The sanitized address of the authorized page, or None."""
        if self._session is None or not self._session.is_authorized:
            return None
        return self._authorized_url

    # -- blocks for the workflow ----------------------------------------------------

    def detect_fields(self, _page: Any = None) -> list[FormField]:
        """Contract-compatible detection on the authorized page (argument ignored)."""
        detection = self._require().detect()
        return [workflow_field(detected) for detected in detection.fields]

    def preview(self, field_id: str, value: str) -> str:
        """The exact value that will be inserted, as shown for confirmation.

        Raises:
            FillRefused: the value cannot be used for this field.
        """
        session = self._require()
        return plan_fill(session.last_detection, field_id, value).display_value

    def skip_reason(self, field_id: str) -> str | None:
        """Why the assistant leaves this field to the user, in French (None if unknown)."""
        session = self._session
        detection = session.last_detection if session is not None else None
        detected = detection.get(field_id) if detection is not None else None
        return skip_reason(detected) if detected is not None else None

    def _require(self) -> BrowserSession:
        if self._session is None or not self._session.is_running:
            raise BrowserNotStartedError("no form is open; open a form first")
        return self._session
