"""Session view: question, answer box and confirmation, driven by a Workflow.

Workflow steps (which may call a language model or a browser) run in a worker
thread; the UI thread only displays. All controls are disabled while a step
runs, and the workflow state is read only when no step is running.

The pool has ONE thread that never expires, so every block call comes from the
same thread (needed by the Playwright sync API, to be confirmed with Member 2).
"""

from collections.abc import Callable
from typing import Any

from PySide6.QtCore import Qt, QThreadPool
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from app.interface.confirmation_panel import ConfirmationPanel
from app.interface.workers import Worker
from app.models.schemas import FormField, SessionStatus
from app.orchestrator.workflow import StepResult, Workflow

DONE_TEXT = "Terminé. Relisez le formulaire et soumettez-le vous-même."
SKIPPED_TITLE = "À remplir vous-même dans le navigateur :"
UNLABELLED = "Champ sans étiquette"


def skipped_text(fields: list[FormField], reason: Callable[[str], str | None]) -> str:
    """One line per field the assistant leaves to the user, with the reason."""
    if not fields:
        return ""
    lines = [SKIPPED_TITLE]
    for field in fields:
        name = field.question or field.label or UNLABELLED
        why = reason(field.field_id)
        lines.append(f"• {name} — {why}" if why else f"• {name}")
    return "\n".join(lines)


class SessionView(QWidget):
    def __init__(
        self,
        workflow: Workflow,
        page_provider: Callable[[], Any] | None = None,
        parent: QWidget | None = None,
        skip_reason: Callable[[str], str | None] | None = None,
    ) -> None:
        super().__init__(parent)
        self._wf = workflow
        self._page_provider = page_provider or (lambda: None)
        self._skip_reason = skip_reason or (lambda _field_id: None)
        self._busy = False
        self._then_explain = False
        self._message = ""
        self._keep: list[Worker] = []  # keep workers alive until shutdown
        self._pool = QThreadPool(self)
        self._pool.setMaxThreadCount(1)
        self._pool.setExpiryTimeout(-1)

        self.start_button = QPushButton("Analyser le formulaire")
        self.question_label = QLabel("")
        self.question_label.setWordWrap(True)
        self.question_label.setStyleSheet("font-weight: bold;")
        self.explanation_label = QLabel("")
        self.explanation_label.setWordWrap(True)
        self.answer_input = QLineEdit()
        self.answer_input.setPlaceholderText("Tapez votre réponse")
        self.send_button = QPushButton("Envoyer")
        self.skip_button = QPushButton("Passer ce champ")
        self.message_label = QLabel("")
        self.message_label.setWordWrap(True)
        self.message_label.setStyleSheet("color: #b00020;")
        self.confirmation = ConfirmationPanel()
        # Fields the assistant leaves to the user (password, legal box...).
        self.skipped_label = QLabel("")
        self.skipped_label.setWordWrap(True)
        self.skipped_label.setStyleSheet("color: #664d03; background: #fff3cd; padding: 6px;")
        # These labels show page text (questions) and model text: never as HTML.
        for label in (self.question_label, self.explanation_label, self.message_label, self.skipped_label):
            label.setTextFormat(Qt.TextFormat.PlainText)

        row = QHBoxLayout()
        row.addWidget(self.answer_input, 1)
        row.addWidget(self.send_button)
        row.addWidget(self.skip_button)
        layout = QVBoxLayout(self)
        for item in (
            self.start_button,
            self.question_label,
            self.explanation_label,
        ):
            layout.addWidget(item)
        layout.addLayout(row)
        layout.addWidget(self.message_label)
        layout.addWidget(self.confirmation)
        layout.addWidget(self.skipped_label)

        self.start_button.clicked.connect(self._start)
        self.send_button.clicked.connect(self._send)
        self.answer_input.returnPressed.connect(self._send)
        self.skip_button.clicked.connect(self._skip)
        self.confirmation.confirm_requested.connect(self._confirm)
        self.confirmation.reject_requested.connect(self._reject)
        self._render()

    # -- actions ---------------------------------------------------------

    def _start(self) -> None:
        self._run(self._observe_and_explain)

    def _observe_and_explain(self) -> StepResult:
        result = self._wf.observe(self._page_provider())
        return result if not result.ok else self._wf.explain_current()

    def _send(self) -> None:
        text = self.answer_input.text()
        if text.strip():
            self._run(lambda: self._wf.submit_answer(text))

    def _skip(self) -> None:
        self._run(self._wf.skip_current, then_explain=True)

    def _confirm(self, field_id: str) -> None:
        # The only path to confirmed=True: an explicit click on this field.
        self._run(lambda: self._wf.confirm(field_id), then_explain=True)

    def _reject(self, field_id: str) -> None:
        self._run(lambda: self._wf.reject(field_id))

    # -- threading -------------------------------------------------------

    def _run(self, fn: Callable[[], StepResult], then_explain: bool = False) -> None:
        if self._busy:
            return
        self._busy = True
        self._then_explain = then_explain
        for control in (
            self.start_button,
            self.send_button,
            self.skip_button,
            self.answer_input,
        ):
            control.setEnabled(False)
        self.confirmation.set_busy(True)
        worker = Worker(fn)
        worker.signals.done.connect(self._on_done)
        self._keep.append(worker)
        self._pool.start(worker)

    def _on_done(self, result: object) -> None:
        self._busy = False
        self._busy = False
        step = result if isinstance(result, StepResult) else None
        self._message = ""
        if step is not None and not step.ok:
            self._message = step.message or ""
        elif step is not None and step.clarification:
            self._message = step.clarification
        if step is not None and step.proposal is not None:
            self.answer_input.clear()
        status = self._wf.state.current_status
        if (
            step is not None
            and step.ok
            and self._then_explain
            and status is SessionStatus.EXPLAINING
            and self._wf.current_field is not None
        ):
            self._run(self._wf.explain_current)
            return
        self._render()

    def wait_idle(self, timeout_ms: int = 2000) -> None:
        self._pool.waitForDone(timeout_ms)

    def shutdown(self) -> None:
        if self._pool.waitForDone(3000):
            self._keep.clear()

    # -- display (reads the workflow only when no step is running) -------

    def _render(self) -> None:
        wf = self._wf
        status = wf.state.current_status
        field = wf.current_field
        done = status is SessionStatus.COMPLETED
        if field is not None:
            self.question_label.setText(field.question or field.label or field.field_id)
        else:
            self.question_label.setText(DONE_TEXT if done else "")
        self.explanation_label.setText(wf.explanation or "")

        proposal = (
            wf.pending_proposal
            if status is SessionStatus.AWAITING_CONFIRMATION
            else None
        )
        if proposal is not None:
            self.confirmation.show_proposal(proposal)
        else:
            self.confirmation.clear()

        can_answer = field is not None and status in (
            SessionStatus.EXPLAINING,
            SessionStatus.AWAITING_RESPONSE,
        )
        self.answer_input.setEnabled(can_answer)
        self.send_button.setEnabled(can_answer)
        self.skip_button.setEnabled(
            field is not None
            and status
            in (
                SessionStatus.EXPLAINING,
                SessionStatus.AWAITING_RESPONSE,
                SessionStatus.AWAITING_CONFIRMATION,
            )
        )
        self.start_button.setEnabled(status in (SessionStatus.IDLE, SessionStatus.COMPLETED))
        self.message_label.setText(self._message)
        skipped = skipped_text(wf.skipped_fields, self._skip_reason)
        self.skipped_label.setText(skipped)
        self.skipped_label.setVisible(bool(skipped))