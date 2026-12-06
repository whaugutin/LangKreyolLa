"""Confirmation panel: the user explicitly confirms ONE field at a time."""

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
)

from app.orchestrator.workflow import Proposal


def _value_label() -> QLabel:
    label = QLabel("")
    label.setWordWrap(True)
    # Page text, model text and user text: always shown as plain text, never HTML.
    label.setTextFormat(Qt.TextFormat.PlainText)
    return label


class ConfirmationPanel(QGroupBox):
    confirm_requested = Signal(str)
    reject_requested = Signal(str)

    def __init__(self, parent=None) -> None:
        super().__init__("Confirmation requise", parent)
        self._field_id: str | None = None
        self.field_value = _value_label()
        self.question_value = _value_label()
        self.explanation_value = _value_label()
        self.answer_value = _value_label()
        self.proposed_value = _value_label()
        self.proposed_value.setStyleSheet("font-weight: bold;")

        form = QFormLayout()
        form.addRow("Champ visé :", self.field_value)
        form.addRow("Question d'origine :", self.question_value)
        form.addRow("Explication (kreyòl) :", self.explanation_value)
        form.addRow("Votre réponse :", self.answer_value)
        form.addRow("Valeur proposée :", self.proposed_value)

        self.confirm_button = QPushButton("Confirmer et remplir ce champ")
        self.reject_button = QPushButton("Refuser")
        self.confirm_button.clicked.connect(self._on_confirm)
        self.reject_button.clicked.connect(self._on_reject)
        buttons = QHBoxLayout()
        buttons.addWidget(self.confirm_button)
        buttons.addWidget(self.reject_button)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addLayout(buttons)
        self.clear()

    def show_proposal(self, proposal: Proposal) -> None:
        self._field_id = proposal.field_id
        self.field_value.setText(proposal.field_label or proposal.field_id)
        self.question_value.setText(proposal.original_question or "—")
        self.explanation_value.setText(proposal.explanation or "—")
        self.answer_value.setText(proposal.user_answer)
        self.proposed_value.setText(proposal.proposed_value)
        self.set_busy(False)
        self.setVisible(True)

    def clear(self) -> None:
        self._field_id = None
        for label in (
            self.field_value,
            self.question_value,
            self.explanation_value,
            self.answer_value,
            self.proposed_value,
        ):
            label.setText("")
        self.set_busy(True)
        self.setVisible(False)

    def set_busy(self, busy: bool) -> None:
        enabled = self._field_id is not None and not busy
        self.confirm_button.setEnabled(enabled)
        self.reject_button.setEnabled(enabled)

    def _on_confirm(self) -> None:
        if self._field_id is not None:
            self.confirm_requested.emit(self._field_id)

    def _on_reject(self) -> None:
        if self._field_id is not None:
            self.reject_requested.emit(self._field_id)