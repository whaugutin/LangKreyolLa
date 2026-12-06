import dataclasses
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication

from app.interface.session_view import DONE_TEXT, SessionView
from app.orchestrator.stubs import StubBlocks
from app.orchestrator.workflow import Workflow
from app.services.session_manager import SessionManager


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


# Views created by a test. Each one owns a worker thread: it is shut down and
# deleted at the end of the test, never left to the garbage collector (which
# could destroy it while another view waits for its own thread and abort Qt).
_VIEWS: list[SessionView] = []


@pytest.fixture(autouse=True)
def _close_views(qapp):
    yield
    while _VIEWS:
        view = _VIEWS.pop()
        view.shutdown()
        view.deleteLater()
    qapp.processEvents()


def _view(blocks_factory=None):
    stub = StubBlocks()
    blocks = blocks_factory(stub) if blocks_factory else stub.blocks()
    view = SessionView(Workflow(blocks, SessionManager().create()))
    _VIEWS.append(view)
    return view, stub


def _settle(qapp, view):
    for _ in range(6):
        view.wait_idle()
        qapp.processEvents()


def _start(qapp, view):
    view.start_button.click()
    _settle(qapp, view)


def _answer(qapp, view, text):
    view.answer_input.setText(text)
    view.send_button.click()
    _settle(qapp, view)


def _confirm(qapp, view):
    view.confirmation.confirm_button.click()
    _settle(qapp, view)


def test_initial_state(qapp):
    view, _ = _view()
    assert view.start_button.isEnabled()
    assert not view.answer_input.isEnabled()
    assert view.confirmation.isHidden()


def test_start_shows_first_question(qapp):
    view, _ = _view()
    _start(qapp, view)
    assert view.question_label.text() == "Quel est votre nom complet ?"
    assert "BOUCHON" in view.explanation_label.text()
    assert view.answer_input.isEnabled()
    assert view.confirmation.isHidden()
    assert not view.start_button.isEnabled()


def test_answer_shows_proposal_and_fills_nothing(qapp):
    view, stub = _view()
    _start(qapp, view)
    _answer(qapp, view, "Jean Pierre")
    assert not view.confirmation.isHidden()
    assert view.confirmation.proposed_value.text() == "Jean Pierre"
    assert view.confirmation.field_value.text() == "Nom complet"
    assert stub.fill_calls == []
    assert not view.answer_input.isEnabled()


def test_confirm_fills_and_moves_on(qapp):
    view, stub = _view()
    _start(qapp, view)
    _answer(qapp, view, "Jean Pierre")
    _confirm(qapp, view)
    assert stub.fill_calls == [("full_name", True)]
    assert view.question_label.text() == "Quelle est votre adresse courriel ?"
    assert "BOUCHON" in view.explanation_label.text()
    assert view.confirmation.isHidden()


def test_reject_fills_nothing(qapp):
    view, stub = _view()
    _start(qapp, view)
    _answer(qapp, view, "Jean Pierre")
    view.confirmation.reject_button.click()
    _settle(qapp, view)
    assert stub.fill_calls == []
    assert view.question_label.text() == "Quel est votre nom complet ?"
    assert view.answer_input.isEnabled()
    assert view.confirmation.isHidden()


def test_skip_moves_on_without_filling(qapp):
    view, stub = _view()
    _start(qapp, view)
    view.skip_button.click()
    _settle(qapp, view)
    assert view.question_label.text() == "Quelle est votre adresse courriel ?"
    assert stub.fill_calls == []


def test_block_failure_is_shown_without_user_content(qapp):
    def boom(field, response):
        raise RuntimeError("SECRET")

    view, _ = _view(lambda stub: dataclasses.replace(stub.blocks(), interpret=boom))
    _start(qapp, view)
    _answer(qapp, view, "Jean")
    text = view.message_label.text()
    assert "RuntimeError" in text
    assert "SECRET" not in text and "Jean" not in text
    assert view.confirmation.isHidden()
    assert view.answer_input.isEnabled()


def test_full_journey_ends_with_user_submitting(qapp):
    view, stub = _view()
    _start(qapp, view)
    for answer in ("Jean Pierre", "jean@mail.com", "Canada"):
        _answer(qapp, view, answer)
        _confirm(qapp, view)
    assert view.question_label.text() == DONE_TEXT
    assert len(stub.fill_calls) == 3
    assert all(confirmed is True for _, confirmed in stub.fill_calls)
    assert view.start_button.isEnabled()