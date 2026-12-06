"""Clear error messages: what failed, what to do, and the original question."""

import dataclasses
import os

import pytest

from app.automation.errors import (
    BrowserDisconnectedError,
    FieldChangedError,
    PageChangedError,
    PageNotAuthorizedError,
    UnsupportedPageError,
)
from app.intelligence.providers import (
    LanguageModelError,
    LanguageModelRateLimitError,
    LanguageModelResponseError,
    LanguageModelTimeoutError,
    LanguageModelUnavailableError,
)
from app.models.schemas import SessionStatus
from app.orchestrator.stubs import StubBlocks
from app.orchestrator.workflow import Workflow, describe_error
from app.services.session_manager import SessionManager

LLM_ERRORS = [
    (LanguageModelRateLimitError("groq: usage limit reached (HTTP 429)"), "limite d'utilisation"),
    (LanguageModelUnavailableError("groq: API key refused (HTTP 401)"), "clé absente ou refusée"),
    (LanguageModelTimeoutError("groq: no answer within 8 s"), "pas répondu à temps"),
    (LanguageModelResponseError("groq: empty response"), "réponse inutilisable"),
    (LanguageModelError("groq: unexpected KeyError"), "modèle de langue a échoué"),
]


def _workflow(**overrides):
    stub = StubBlocks()
    blocks = dataclasses.replace(stub.blocks(), **overrides)
    return Workflow(blocks, SessionManager().create())


def _raising(exc):
    def block(*_args):
        raise exc

    return block


@pytest.mark.parametrize(("exc", "words"), LLM_ERRORS)
def test_explain_failure_shows_the_reason_and_the_original_question(exc, words):
    wf = _workflow(explain=_raising(exc))
    assert wf.observe(None).ok
    question = wf.current_field.question or wf.current_field.label
    result = wf.explain_current()
    assert result.ok is False
    assert result.message.startswith("Explication indisponible.")
    assert words in result.message
    assert f"Question d'origine : « {question} »" in result.message
    assert "Le bloc" not in result.message
    # The provider's own (English, technical) text is not shown.
    assert "groq" not in result.message and "HTTP" not in result.message


def test_after_an_explain_failure_the_user_can_still_answer():
    wf = _workflow(explain=_raising(LanguageModelTimeoutError("slow")))
    wf.observe(None)
    wf.explain_current()
    assert wf.explanation is None
    assert wf.state.current_status is SessionStatus.AWAITING_RESPONSE
    result = wf.submit_answer("Jean Pierre")
    assert result.ok and result.proposal is not None
    assert result.proposal.explanation is None


def test_invalid_explanation_also_shows_the_question():
    wf = _workflow(explain=lambda field: "   ")
    wf.observe(None)
    result = wf.explain_current()
    assert result.ok is False
    assert "invalide" in result.message
    assert "Question d'origine" in result.message


@pytest.mark.parametrize(("exc", "words"), LLM_ERRORS)
def test_interpret_failure_is_explained_without_the_answer(exc, words):
    wf = _workflow(interpret=_raising(exc))
    wf.observe(None)
    wf.explain_current()
    result = wf.submit_answer("Jean SECRET Pierre")
    assert result.ok is False
    assert result.message.startswith("Votre réponse n'a pas pu être interprétée.")
    assert words in result.message
    assert "Question :" in result.message
    assert "SECRET" not in result.message and "Jean" not in result.message
    assert wf.state.current_status is SessionStatus.AWAITING_RESPONSE
    assert wf.state.collected_responses == {}


@pytest.mark.parametrize(
    ("exc", "words"),
    [
        (BrowserDisconnectedError("closed"), "navigateur est fermé"),
        (PageNotAuthorizedError("no"), "pas autorisée"),
        (PageChangedError("changed"), "Autorisez-la de nouveau"),
        (UnsupportedPageError("about"), "pas prise en charge"),
    ],
)
def test_observe_failure_is_explained(exc, words):
    wf = _workflow(detect_fields=_raising(exc))
    result = wf.observe(None)
    assert result.ok is False
    assert result.message.startswith("Analyse du formulaire impossible.")
    assert words in result.message
    assert wf.state.current_status is SessionStatus.IDLE


def test_fill_exception_is_explained_and_the_proposal_kept():
    wf = _workflow(fill_field=_raising(FieldChangedError("gone")))
    wf.observe(None)
    wf.explain_current()
    proposal = wf.submit_answer("Jean Pierre").proposal
    result = wf.confirm(proposal.field_id)
    assert result.ok is False
    assert result.message.startswith("Remplissage impossible.")
    assert "Relancez l'analyse" in result.message
    assert wf.state.current_status is SessionStatus.AWAITING_CONFIRMATION
    assert wf.pending_proposal == proposal


def test_unknown_errors_keep_the_block_and_type_only():
    message = describe_error("explain", RuntimeError("SECRET user text"))
    assert message == "Le bloc « explain » a échoué (RuntimeError)."


# -- the interface shows page text as plain text, never as HTML ----------------------------


def test_session_labels_are_plain_text():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication

    from app.interface.session_view import SessionView

    QApplication.instance() or QApplication([])
    view = SessionView(_workflow())
    labels = [view.question_label, view.explanation_label, view.message_label]
    labels += [
        view.confirmation.field_value,
        view.confirmation.question_value,
        view.confirmation.explanation_value,
        view.confirmation.answer_value,
        view.confirmation.proposed_value,
    ]
    assert all(label.textFormat() == Qt.TextFormat.PlainText for label in labels)
    view.shutdown()
    view.deleteLater()
