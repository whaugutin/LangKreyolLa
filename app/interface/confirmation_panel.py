"""Confirmation panel: the user explicitly confirms ONE field at a time."""

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
)

from app.interface.theme import primary
from app.orchestrator.workflow import Proposal

NOTE = "Rien n'est écrit dans la page sans votre clic. Le formulaire n'est jamais envoyé automatiquement."


def _value_label(name: str = "ddText") -> QLabel:
    label = QLabel("")
    label.setObjectName(name)
    label.setWordWrap(True)
    # Page text, model text and user text: always shown as plain text, never HTML.
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    return label


def _cell(label: QLabel, name: str) -> QFrame:
    """A table cell: the frame draws background and border, the label only text
    (Qt sizes wrapped labels wrongly when they carry their own box)."""
    cell = QFrame()
    cell.setObjectName(name)
    box = QVBoxLayout(cell)
    box.setContentsMargins(16, 12, 16, 12)
    box.addWidget(label)
    return cell


def _term(text: str) -> QLabel:
    label = QLabel(text)
    label.setObjectName("dtText")
    label.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
    return label


class ConfirmationPanel(QFrame):
    confirm_requested = Signal(str)
    reject_requested = Signal(str)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("confirmCard")
        self._field_id: str | None = None
        self.field_value = _value_label()
        self.question_value = _value_label()
        self.explanation_value = _value_label()
        self.answer_value = _value_label()
        self.proposed_value = _value_label("ddStrongText")

        eyebrow = QLabel("CONFIRMATION REQUISE")
        eyebrow.setObjectName("eyebrow")
        title = QLabel("Voulez-vous remplir ce champ ?")
        title.setObjectName("cardTitle")

        table = QFrame()
        table.setObjectName("detailTable")
        grid = QGridLayout(table)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(0)
        grid.setColumnStretch(1, 1)
        rows = [
            ("Question d'origine", self.question_value),
            ("Explication (kreyòl)", self.explanation_value),
            ("Votre réponse", self.answer_value),
            ("Valeur proposée", self.proposed_value),
            ("Champ visé", self.field_value),
        ]
        for row, (term, value) in enumerate(rows):
            grid.addWidget(_cell(_term(term), "dt"), row, 0)
            grid.addWidget(_cell(value, "dd"), row, 1)
        grid.setColumnMinimumWidth(0, 170)

        self.confirm_button = primary(QPushButton("Confirmer et remplir ce champ"))
        self.reject_button = QPushButton("Refuser")
        self.confirm_button.clicked.connect(self._on_confirm)
        self.reject_button.clicked.connect(self._on_reject)
        note = QLabel(NOTE)
        note.setObjectName("muted")
        note.setWordWrap(True)
        buttons = QHBoxLayout()
        buttons.setSpacing(10)
        buttons.addWidget(self.confirm_button)
        buttons.addWidget(self.reject_button)
        buttons.addWidget(note, 1)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 26, 28, 26)
        layout.setSpacing(18)
        layout.addWidget(eyebrow)
        layout.addWidget(title)
        layout.addWidget(table)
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
