"""Session view: question, answer box and confirmation, driven by a Workflow.

Workflow steps (which may call a language model or a browser) run in a worker
thread; the UI thread only displays. All controls are disabled while a step
runs, and the workflow state is read only when no step is running.

The pool has ONE thread that never expires, so every block call comes from the
same thread (needed by the Playwright sync API, to be confirmed with Member 2).

Look: the "LangKreyolLa — maquette de l'interface" design (`theme.py`). The
view also exposes `progress_widget`, which the main window shows in its side
panel.
"""

from collections.abc import Callable
from typing import Any

from PySide6.QtCore import Qt, QThreadPool
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from app.interface.confirmation_panel import ConfirmationPanel
from app.interface.theme import DOT_CURRENT, DOT_DONE, DOT_TODO, ERROR, MUTED, icon, pad, primary, set_flag, set_tone
from app.interface.voice_panel import (
    LISTEN_TIP,
    MIC_STOP_TIP,
    MIC_TIP,
    MIC_UNAVAILABLE_TIP,
    TRANSCRIBING,
    UNAVAILABLE_TIP,
    VoiceController,
    transcription_message,
)
from app.interface.workers import Worker
from app.models.schemas import FieldType, FormField, SessionStatus
from app.orchestrator.workflow import StepResult, Workflow

DONE_TEXT = "Terminé. Relisez le formulaire et soumettez-le vous-même."
SKIPPED_TITLE = "À remplir vous-même dans le navigateur :"
UNLABELLED = "Champ sans étiquette"
IDLE_HINT = "Ouvrez un formulaire, autorisez-le, puis cliquez sur « Analyser le formulaire »."
WORKING_TEXT = "L'assistant travaille…"
SOON = "Bientôt disponible"

FIELD_KINDS = {
    FieldType.TEXT: "Texte",
    FieldType.EMAIL: "Courriel",
    FieldType.DATE: "Date",
    FieldType.SELECT: "Liste déroulante",
    FieldType.RADIO: "Choix unique",
    FieldType.CHECKBOX: "Case à cocher",
    FieldType.TEXTAREA: "Zone de texte",
    FieldType.NUMBER: "Nombre",
    FieldType.TEL: "Téléphone",
    FieldType.UNSUPPORTED: "Non pris en charge",
}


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


def field_kind(field: FormField) -> str:
    """"Texte · obligatoire", "Case à cocher"…"""
    kind = FIELD_KINDS.get(field.field_type, field.field_type.value)
    if field.field_type is FieldType.CHECKBOX and field.options:
        kind = "Cases à cocher"
    return f"{kind} · obligatoire" if field.required else kind


def _plain(name: str, text: str = "") -> QLabel:
    """A label for page, model or user text: plain text only, never HTML."""
    label = QLabel(text)
    label.setObjectName(name)
    label.setWordWrap(True)
    label.setTextFormat(Qt.TextFormat.PlainText)
    return label


class SessionView(QWidget):
    def __init__(
        self,
        workflow: Workflow,
        page_provider: Callable[[], Any] | None = None,
        parent: QWidget | None = None,
        skip_reason: Callable[[str], str | None] | None = None,
        voice: VoiceController | None = None,
    ) -> None:
        super().__init__(parent)
        self._wf = workflow
        self._voice = voice
        self._page_provider = page_provider or (lambda: None)
        self._skip_reason = skip_reason or (lambda _field_id: None)
        self._busy = False
        self._then_explain = False
        self._message = ""
        self._tone = "error"
        self._success = ""  # "filled and verified" note, kept until the next action
        self._pending: tuple[str, str] | None = None  # (label, value) being confirmed
        self._keep: list[Worker] = []  # keep workers alive until shutdown
        self._pool = QThreadPool(self)
        self._pool.setMaxThreadCount(1)
        self._pool.setExpiryTimeout(-1)

        # -- question card ----------------------------------------------------------
        self.start_button = primary(QPushButton("Analyser le formulaire"))
        self.counter_label = QLabel("")
        self.counter_label.setObjectName("eyebrow")
        self.kind_label = QLabel("")
        self.kind_label.setObjectName("chip")
        self.question_label = _plain("cardTitle")
        self.origin_label = _plain("muted")
        self.explanation_label = _plain("explainText")
        self.listen_button = QPushButton(icon("speaker", MUTED, 18), "Écouter")
        self.listen_button.setEnabled(False)
        self.listen_button.setToolTip(f"Lecture vocale de l'explication : {SOON.lower()}")
        self.listen_button.setAccessibleName("Écouter l'explication (bientôt disponible)")
        self.answer_input = QLineEdit()
        self.answer_input.setPlaceholderText("Tapez votre réponse en kreyòl")
        self.answer_input.setAccessibleName("Votre réponse")
        self.mic_button = QPushButton(icon("mic", MUTED, 20), "")
        self.mic_button.setObjectName("iconButton")
        self.mic_button.setEnabled(False)
        self.mic_button.setToolTip(f"Répondre à voix haute : {SOON.lower()}")
        self.mic_button.setAccessibleName("Parler (bientôt disponible)")
        self.send_button = primary(QPushButton("Envoyer"))
        self.skip_button = QPushButton("Passer ce champ")
        self.message_label = pad(_plain("message"), 14, 10)
        self.confirmation = ConfirmationPanel()
        # Fields the assistant leaves to the user (password, legal box...).
        self.skipped_label = pad(_plain("skippedBox"), 20, 16)

        top = QHBoxLayout()
        top.addWidget(self.counter_label)
        top.addStretch(1)
        top.addWidget(self.kind_label)

        explain_title = QLabel("Eksplikasyon an kreyòl")
        explain_title.setObjectName("explainTitle")
        explain_text = QVBoxLayout()
        explain_text.setSpacing(6)
        explain_text.addWidget(explain_title)
        explain_text.addWidget(self.explanation_label)
        self.explain_box = QFrame()
        self.explain_box.setObjectName("explainBox")
        explain_row = QHBoxLayout(self.explain_box)
        explain_row.setContentsMargins(18, 16, 18, 16)
        explain_row.setSpacing(14)
        explain_row.addLayout(explain_text, 1)
        explain_row.addWidget(self.listen_button, 0, Qt.AlignmentFlag.AlignTop)

        answer_title = QLabel("Votre réponse")
        answer_title.setObjectName("fieldLabel")
        answer_title.setBuddy(self.answer_input)
        answer_row = QHBoxLayout()
        answer_row.setSpacing(10)
        answer_row.addWidget(self.answer_input, 1)
        answer_row.addWidget(self.mic_button)
        answer_row.addWidget(self.send_button)
        answer_row.addWidget(self.skip_button)
        self.answer_area = QWidget()
        answer_box = QVBoxLayout(self.answer_area)
        answer_box.setContentsMargins(0, 0, 0, 0)
        answer_box.setSpacing(8)
        answer_box.addWidget(answer_title)
        answer_box.addLayout(answer_row)

        self.question_card = QFrame()
        self.question_card.setObjectName("card")
        card = QVBoxLayout(self.question_card)
        card.setContentsMargins(28, 26, 28, 26)
        card.setSpacing(16)
        card.addLayout(top)
        card.addWidget(self.question_label)
        card.addWidget(self.origin_label)
        card.addWidget(self.explain_box)
        card.addWidget(self.answer_area)

        start_row = QHBoxLayout()
        start_row.addWidget(self.start_button)
        start_row.addStretch(1)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(18)
        layout.addLayout(start_row)
        layout.addWidget(self.question_card)
        layout.addWidget(self.confirmation)
        layout.addWidget(self.message_label)
        layout.addWidget(self.skipped_label)

        # -- progress list (shown by the main window in its side panel) ---------------
        self.progress_widget = QWidget()
        self.progress_widget.setObjectName("progressList")
        self._progress_layout = QVBoxLayout(self.progress_widget)
        self._progress_layout.setContentsMargins(0, 0, 0, 0)
        self._progress_layout.setSpacing(6)

        self.start_button.clicked.connect(self._start)
        self.send_button.clicked.connect(self._send)
        self.answer_input.returnPressed.connect(self._send)
        self.skip_button.clicked.connect(self._skip)
        self.confirmation.confirm_requested.connect(self._confirm)
        self.confirmation.reject_requested.connect(self._reject)
        self.listen_button.clicked.connect(self._listen)
        self.mic_button.clicked.connect(self._mic)
        if voice is not None:
            voice.started.connect(self._render_listen)
            voice.finished.connect(self._on_voice_finished)
            voice.recording_changed.connect(self._on_recording_changed)
            voice.transcribing_started.connect(self._on_transcribing)
            voice.transcribed.connect(self._on_transcribed)
            voice.voice_error.connect(self._on_voice_error)
        self._render()

    # -- actions ---------------------------------------------------------

    def _start(self) -> None:
        self._success = ""
        self._run(self._observe_and_explain)

    def _observe_and_explain(self) -> StepResult:
        result = self._wf.observe(self._page_provider())
        return result if not result.ok else self._wf.explain_current()

    def _send(self) -> None:
        text = self.answer_input.text()
        if text.strip():
            self._success = ""
            self._run(lambda: self._wf.submit_answer(text))

    def _skip(self) -> None:
        self._success = ""
        self._run(self._wf.skip_current, then_explain=True)

    def _confirm(self, field_id: str) -> None:
        # The only path to confirmed=True: an explicit click on this field.
        proposal = self._wf.pending_proposal
        self._pending = (
            (proposal.field_label or proposal.field_id, proposal.proposed_value)
            if proposal is not None
            else None
        )
        self._success = ""
        self._run(lambda: self._wf.confirm(field_id), then_explain=True)

    def _reject(self, field_id: str) -> None:
        self._success = ""
        self._run(lambda: self._wf.reject(field_id))

    # -- voice -------------------------------------------------------------

    def _listen(self) -> None:
        """Speak the explanation shown on screen, or stop if already speaking."""
        if self._voice is None:
            return
        if self._voice.speaking:
            self._voice.stop()
            return
        self._voice.speak(self._wf.explanation or "")

    def _on_voice_finished(self, result: object) -> None:
        message = getattr(result, "message", None)
        if not getattr(result, "ok", False) and message:
            self._show_message(message, "info")
        self._render_listen()

    def _mic(self) -> None:
        """First click opens the microphone, second click stops and transcribes."""
        voice = self._voice
        if voice is None:
            return
        if voice.recording:
            voice.stop_recording()
        else:
            voice.start_recording()

    def _on_recording_changed(self, recording: bool) -> None:
        if recording:
            self._show_message("Micro ACTIF : parlez, puis cliquez de nouveau sur le micro.", "info")
        self._render_mic()
        self._render_listen()

    def _on_transcribing(self) -> None:
        self._show_message(TRANSCRIBING, "info")
        self._render_mic()

    def _on_transcribed(self, response: object) -> None:
        text = getattr(response, "original_text", None)
        if text and self.answer_input.isEnabled():
            # Shown for correction; never sent automatically.
            self.answer_input.setText(text)
            self.answer_input.setFocus()
        self._show_message(transcription_message(response), "info")
        self._render_mic()

    def _on_voice_error(self, message: str) -> None:
        self._show_message(message, "info")
        self._render_mic()

    def _render_mic(self) -> None:
        voice = self._voice
        can = voice is not None and voice.can_record
        recording = voice is not None and voice.recording
        transcribing = voice is not None and voice.transcribing
        answering = self.answer_input.isEnabled() and not self._busy
        self.mic_button.setEnabled(can and (recording or (answering and not transcribing)))
        self.mic_button.setIcon(icon("mic", ERROR if recording else MUTED, 20))
        self.mic_button.setText("Arrêter" if recording else "")
        tip = (MIC_STOP_TIP if recording else MIC_TIP) if can else MIC_UNAVAILABLE_TIP
        self.mic_button.setToolTip(tip)
        self.mic_button.setAccessibleName(
            "Arrêter l'enregistrement" if recording else ("Parler" if can else tip)
        )

    def _render_listen(self) -> None:
        voice = self._voice
        available = voice is not None and voice.available
        has_text = bool(self._wf.explanation) and not self.explain_box.isHidden()
        speaking = voice is not None and voice.speaking
        self.listen_button.setText("Arrêter" if speaking else "Écouter")
        self.listen_button.setEnabled(available and (has_text or speaking))
        tip = LISTEN_TIP if available else UNAVAILABLE_TIP
        self.listen_button.setToolTip(tip)
        self.listen_button.setAccessibleName(
            "Arrêter la lecture" if speaking else ("Écouter l'explication" if available else tip)
        )

    # -- threading -------------------------------------------------------

    def _run(self, fn: Callable[[], StepResult], then_explain: bool = False) -> None:
        if self._busy:
            return
        if self._voice is not None and self._voice.speaking:
            self._voice.stop()  # a new action interrupts the reading
        if self._voice is not None and self._voice.recording:
            self._voice.cancel_recording()  # never keep the microphone open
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
        self.mic_button.setEnabled(False)
        self._show_message(WORKING_TEXT, "info")
        worker = Worker(fn)
        worker.signals.done.connect(self._on_done)
        self._keep.append(worker)
        self._pool.start(worker)

    def _on_done(self, result: object) -> None:
        self._busy = False
        step = result if isinstance(result, StepResult) else None
        self._message = ""
        self._tone = "error"
        if step is not None and not step.ok:
            self._message = step.message or ""
        elif step is not None and step.clarification:
            self._message = step.clarification
            self._tone = "info"
        if step is not None and step.ok and self._pending is not None and not step.clarification:
            label, value = self._pending
            self._success = f"Champ rempli et vérifié : « {value} » a été relu dans le champ « {label} » de la page."
        self._pending = None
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
        if self._voice is not None:
            self._voice.shutdown()
        if self._pool.waitForDone(3000):
            self._keep.clear()

    # -- display (reads the workflow only when no step is running) -------

    def _show_message(self, text: str, tone: str) -> None:
        self.message_label.setText(text)
        set_tone(self.message_label, tone)
        self.message_label.setVisible(bool(text))

    def _render(self) -> None:
        wf = self._wf
        status = wf.state.current_status
        field = wf.current_field
        done = status is SessionStatus.COMPLETED
        total = len(wf.fields)
        idle = status is SessionStatus.IDLE and field is None and not done

        if field is not None:
            position = wf.fields.index(field) + 1 if field in wf.fields else 1
            self.counter_label.setText(f"CHAMP {position} SUR {total}")
            self.kind_label.setText(field_kind(field))
            self.question_label.setText(field.question or field.label or field.field_id)
            label = field.label or ""
            shown = field.question or field.label or ""
            self.origin_label.setText(f"Champ du formulaire : {label}" if label and label != shown else "")
        else:
            self.counter_label.setText("SESSION TERMINÉE" if done else "PRÊT")
            self.kind_label.setText("")
            self.question_label.setText(DONE_TEXT if done else "")
            self.origin_label.setText("" if done else IDLE_HINT)
        self.kind_label.setVisible(bool(self.kind_label.text()))
        self.origin_label.setVisible(bool(self.origin_label.text()))
        self.question_label.setVisible(bool(self.question_label.text()))
        self.explanation_label.setText(wf.explanation or "")
        self.explain_box.setVisible(field is not None and bool(wf.explanation))
        self.answer_area.setVisible(field is not None)

        proposal = (
            wf.pending_proposal
            if status is SessionStatus.AWAITING_CONFIRMATION
            else None
        )
        if proposal is not None:
            self.confirmation.show_proposal(proposal)
        else:
            self.confirmation.clear()
        # While a proposal waits, the confirmation card replaces the question card.
        self.question_card.setVisible(proposal is None)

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
        self.start_button.setVisible(idle or done or status is SessionStatus.IDLE)

        if self._message:
            self._show_message(self._message, self._tone)
        elif self._success:
            self._show_message(self._success, "success")
        else:
            self._show_message("", "info")

        self._render_listen()
        self._render_mic()
        skipped = skipped_text(wf.skipped_fields, self._skip_reason)
        self.skipped_label.setText(skipped)
        self.skipped_label.setVisible(bool(skipped))
        self._render_progress()

    def _render_progress(self) -> None:
        """Rebuild the side-panel list: one row per field the assistant handles."""
        while self._progress_layout.count():
            item = self._progress_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        wf = self._wf
        if not wf.fields:
            self._progress_layout.addWidget(_plain("progressEmpty", "Aucun formulaire analysé."))
            return
        current = wf.current_field
        position = wf.fields.index(current) if current in wf.fields else len(wf.fields)
        for index, field in enumerate(wf.fields):
            if field.field_id in wf.filled:
                status, dot = "Rempli", DOT_DONE
            elif index == position:
                status, dot = "En cours", DOT_CURRENT
            elif index < position:
                status, dot = "Passé", DOT_TODO
            else:
                status, dot = "À faire", DOT_TODO
            row = QFrame()
            row.setObjectName("progressRow")
            set_flag(row, "current", index == position)
            line = QHBoxLayout(row)
            line.setContentsMargins(10, 8, 10, 8)
            line.setSpacing(10)
            marker = QLabel()
            marker.setFixedSize(10, 10)
            marker.setStyleSheet(f"background: {dot}; border-radius: 5px;")
            full_name = field.label or field.question or UNLABELLED
            name = _plain("progressName")
            name.setWordWrap(False)
            name.setText(name.fontMetrics().elidedText(full_name, Qt.TextElideMode.ElideRight, 140))
            name.setToolTip(field.question or field.label or "")
            state = QLabel(status)
            state.setObjectName("progressStatus")
            line.addWidget(marker)
            line.addWidget(name, 1)
            line.addWidget(state)
            self._progress_layout.addWidget(row)
