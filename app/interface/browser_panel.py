"""Browser panel: open a form and explicitly authorize it (real mode only).

The assistant reads or fills nothing before the user has said "yes" to one
precise page in a dialog showing its address (CLAUDE.md, step 2). Browser
calls run in a worker thread; the UI thread only displays.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

from PySide6.QtCore import QObject, QRunnable, Qt, QThreadPool, QTimer, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from app.automation.controller import BrowserController
from app.automation.errors import BrowserNotStartedError
from app.interface.theme import icon, primary, set_tone
from app.orchestrator.workflow import describe_error

FORMS_DIR = Path(__file__).resolve().parents[2] / "tests" / "fixtures" / "forms"
# Opened automatically when the application starts (the user still authorizes it).
DEFAULT_FORM = FORMS_DIR / "form_simple.html"
TEST_FORMS = [DEFAULT_FORM, FORMS_DIR / "form_en.html", FORMS_DIR / "form_fr.html"]

STATUS_CLOSED = "Navigateur : fermé. Ouvrez un formulaire."
STATUS_WORKING = "Navigateur : en cours…"
STATUS_NOT_AUTHORIZED = "Page affichée, NON autorisée : l'assistant n'y touche pas."
LAUNCH_FAILED = (
    "Impossible de lancer le navigateur (ni Chromium ni Edge). "
    "Lancez : python -m playwright install chromium"
)
# Tones of the status pill (see theme.py).
_AUTHORIZED_STYLE = "ok"
_WARNING_STYLE = "warn"


def status_authorized(url: str) -> str:
    return f"Page autorisée : {url}"


def permission_text(url: str) -> str:
    return (
        "LangKreyolLa va lire les questions de cette page et ne remplira un champ "
        "qu'après votre confirmation, champ par champ.\n"
        "Il n'envoie jamais le formulaire : c'est vous qui le soumettrez.\n\n"
        f"Page : {url}\n\nAutoriser cette page ?"
    )


def ask_permission_dialog(parent: QWidget, url: str) -> bool:
    """Default permission dialog: an explicit Yes/No, No by default."""
    box = QMessageBox(parent)
    box.setWindowTitle("Autoriser cette page ?")
    box.setTextFormat(Qt.TextFormat.PlainText)
    box.setText(permission_text(url))
    box.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
    box.setDefaultButton(QMessageBox.StandardButton.No)
    return box.exec() == QMessageBox.StandardButton.Yes


class _Signals(QObject):
    done = Signal(object, object)  # (value, exception)


class _Task(QRunnable):
    def __init__(self, fn: Callable[[], Any]) -> None:
        super().__init__()
        self._fn = fn
        self.signals = _Signals()
        self.setAutoDelete(False)

    def run(self) -> None:
        try:
            value, error = self._fn(), None
        except Exception as exc:  # noqa: BLE001 - reported in the panel
            value, error = None, exc
        self.signals.done.emit(value, error)


class BrowserPanel(QFrame):
    """Open a form in the controlled window and authorize it."""

    authorization_changed = Signal(bool)

    def __init__(
        self,
        controller: BrowserController,
        ask_permission: Callable[[QWidget, str], bool] = ask_permission_dialog,
        parent: QWidget | None = None,
        auto_open: str | Path | None = None,
    ) -> None:
        """`auto_open`: a form opened as soon as the event loop runs. Opening is
        not authorizing: the permission dialog is still shown."""
        super().__init__(parent)
        self.setObjectName("formCard")
        self._controller = controller
        self._ask = ask_permission
        self._busy = False
        self._keep: list[_Task] = []
        self._pool = QThreadPool(self)
        self._pool.setMaxThreadCount(1)
        self._last_authorized: str | None = None
        self._error_state: tuple[bool, str | None] | None = None

        self.url_input = QComboBox()
        self.url_input.setEditable(True)
        # A long path must not widen the window.
        self.url_input.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.url_input.setMinimumContentsLength(18)
        for form in TEST_FORMS:
            self.url_input.addItem(str(form))
        self.url_input.setToolTip("Adresse web (https://…) ou fichier HTML local")
        self.open_button = QPushButton("Ouvrir dans le navigateur")
        self.authorize_button = QPushButton("Autoriser la page affichée")
        self.status_label = QLabel(STATUS_CLOSED)
        self.status_label.setObjectName("statusPill")
        self.status_label.setWordWrap(False)
        self.status_label.setTextFormat(Qt.TextFormat.PlainText)

        row = QHBoxLayout()
        primary(self.open_button)
        self.open_button.setIcon(icon("globe", "#FFFFFF", 18))
        title = QLabel("FORMULAIRE")
        title.setObjectName("eyebrow")
        hint = QLabel("Choisissez un formulaire, ouvrez-le, puis autorisez l'assistant à le lire.")
        hint.setObjectName("muted")
        hint.setWordWrap(True)
        row.setSpacing(10)
        row.addWidget(self.url_input, 1)
        row.addWidget(self.open_button)
        row.addWidget(self.authorize_button)
        status_row = QHBoxLayout()
        status_row.addWidget(self.status_label)
        status_row.addStretch(1)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 22, 28, 22)
        layout.setSpacing(12)
        layout.addWidget(title)
        layout.addWidget(hint)
        layout.addLayout(row)
        layout.addLayout(status_row)

        self.open_button.clicked.connect(self.open_form)
        self.authorize_button.clicked.connect(self.authorize_displayed_page)
        self._timer = QTimer(self)
        self._timer.setInterval(1500)
        self._timer.timeout.connect(self.refresh)
        self._timer.start()
        self.refresh()
        if auto_open is not None:
            self.url_input.setCurrentText(str(auto_open))
            QTimer.singleShot(0, self.open_form)

    # -- actions ---------------------------------------------------------------

    def open_form(self) -> None:
        url = self.url_input.currentText().strip()
        if url:
            self._run(lambda: self._controller.open(url), self._ask_then_authorize)

    def authorize_displayed_page(self) -> None:
        self._run(self._controller.current_url, self._ask_then_authorize)

    def _ask_then_authorize(self, url: str) -> None:
        if not self._ask(self, url):
            self._controller.revoke()
            self.refresh()
            return
        self._run(self._controller.authorize, lambda _url: self.refresh())

    # -- threading ---------------------------------------------------------------

    def _run(self, fn: Callable[[], Any], on_success: Callable[[Any], None]) -> None:
        if self._busy:
            return
        self._busy = True
        self._set_enabled(False)
        self._show(STATUS_WORKING, "")
        task = _Task(fn)
        task.signals.done.connect(lambda value, error: self._on_done(value, error, on_success))
        self._keep.append(task)
        self._pool.start(task)

    def _on_done(self, value: Any, error: Exception | None, on_success: Callable[[Any], None]) -> None:
        self._busy = False
        self._set_enabled(True)
        if error is not None:
            if isinstance(error, BrowserNotStartedError) and not self._controller.is_running:
                message = LAUNCH_FAILED
            else:
                message = describe_error("navigateur", error)
            self._show(message, _WARNING_STYLE)
            self._error_state = (self._controller.is_running, self._controller.authorized_url)
            self._notify()
            return
        self._error_state = None
        on_success(value)

    def wait_idle(self, timeout_ms: int = 5000) -> None:
        self._pool.waitForDone(timeout_ms)

    def shutdown(self) -> None:
        self._timer.stop()
        if self._pool.waitForDone(5000):
            self._keep.clear()

    # -- display ----------------------------------------------------------------

    def refresh(self) -> None:
        """Show the authorization state (reads controller flags only).

        An error message stays visible until the state changes.
        """
        if self._busy:
            return
        state = (self._controller.is_running, self._controller.authorized_url)
        if self._error_state is None or self._error_state != state:
            self._error_state = None
            running, url = state
            if url is not None:
                self._show(status_authorized(url), _AUTHORIZED_STYLE)
            elif running:
                self._show(STATUS_NOT_AUTHORIZED, _WARNING_STYLE)
            else:
                self._show(STATUS_CLOSED, "")
        self.authorize_button.setEnabled(self._controller.is_running)
        self._notify()

    def _notify(self) -> None:
        url = self._controller.authorized_url
        if url != self._last_authorized:
            self._last_authorized = url
            self.authorization_changed.emit(url is not None)

    def _show(self, text: str, tone: str) -> None:
        self.status_label.setText(text)
        set_tone(self.status_label, tone or "neutral")

    def _set_enabled(self, enabled: bool) -> None:
        self.open_button.setEnabled(enabled)
        self.url_input.setEnabled(enabled)
        self.authorize_button.setEnabled(enabled and self._controller.is_running)


class AssistantView(QWidget):
    """Browser panel above the session view; closes the browser on shutdown."""

    def __init__(
        self,
        controller: BrowserController,
        session_view: QWidget,
        ask_permission: Callable[[QWidget, str], bool] = ask_permission_dialog,
        parent: QWidget | None = None,
        auto_open: str | Path | None = None,
    ) -> None:
        super().__init__(parent)
        self.controller = controller
        self.browser_panel = BrowserPanel(controller, ask_permission, auto_open=auto_open)
        self.session_view = session_view
        # The main window shows this list in its side panel.
        self.progress_widget = getattr(session_view, "progress_widget", None)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.browser_panel)
        layout.addWidget(session_view)

    def shutdown(self) -> None:
        shutdown = getattr(self.session_view, "shutdown", None)
        if callable(shutdown):
            shutdown()
        self.browser_panel.shutdown()
        self.controller.close()
