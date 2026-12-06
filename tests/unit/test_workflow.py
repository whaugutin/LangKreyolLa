import dataclasses

from app.models.schemas import AutomationResult, InterpretedResponse, SessionStatus
from app.orchestrator.agent import Agent
from app.orchestrator.stubs import StubBlocks
from app.orchestrator.workflow import Workflow
from app.services.session_manager import SessionManager


def _workflow(blocks=None, stub=None):
    stub = stub or StubBlocks()
    return Workflow(blocks or stub.blocks(), SessionManager().create()), stub


def _to_confirmation(wf, answer="Jean Pierre"):
    assert wf.observe(None).ok
    assert wf.explain_current().ok
    result = wf.submit_answer(answer)
    assert result.ok and result.proposal is not None
    return result.proposal


def _fill_current(wf, answer):
    assert wf.explain_current().ok
    result = wf.submit_answer(answer)
    assert result.proposal is not None
    assert wf.confirm(result.proposal.field_id).ok


def test_observe_keeps_supported_fields_only():
    wf, _ = _workflow()
    assert wf.observe(None).ok
    assert [f.field_id for f in wf.fields] == ["full_name", "email", "country"]
    assert wf.skipped == ["password"]
    assert wf.state.current_question.field_id == "full_name"
    assert wf.state.current_status is SessionStatus.EXPLAINING
    assert wf.state.form_language == "fr"


def test_nothing_is_filled_before_confirmation():
    wf, stub = _workflow()
    proposal = _to_confirmation(wf)
    assert proposal.proposed_value == "Jean Pierre"
    assert proposal.field_label == "Nom complet"
    assert proposal.original_question
    assert proposal.explanation
    assert stub.fill_calls == []
    assert wf.state.current_status is SessionStatus.AWAITING_CONFIRMATION
    assert "Jean" not in repr(proposal)


def test_confirm_fills_with_explicit_confirmation():
    wf, stub = _workflow()
    _to_confirmation(wf)
    assert wf.confirm("full_name").ok
    assert stub.fill_calls == [("full_name", True)]
    assert stub.filled == {"full_name": "Jean Pierre"}
    assert wf.filled == {"full_name"}
    assert wf.state.current_question.field_id == "email"
    assert wf.state.current_status is SessionStatus.EXPLAINING


def test_confirm_refused_for_another_field():
    wf, stub = _workflow()
    _to_confirmation(wf)
    assert wf.confirm("email").ok is False
    assert stub.fill_calls == []


def test_confirm_refused_without_proposal():
    wf, stub = _workflow()
    wf.observe(None)
    wf.explain_current()
    assert wf.confirm("full_name").ok is False
    assert stub.fill_calls == []


def test_reject_goes_back_to_waiting_for_an_answer():
    wf, stub = _workflow()
    _to_confirmation(wf)
    assert wf.reject("full_name").ok
    assert wf.state.current_status is SessionStatus.AWAITING_RESPONSE
    assert "full_name" not in wf.state.collected_responses
    assert stub.fill_calls == []
    result = wf.submit_answer("Marie")
    assert result.proposal.proposed_value == "Marie"


def test_clarification_for_a_select_field():
    wf, _ = _workflow()
    wf.observe(None)
    _fill_current(wf, "Jean Pierre")
    _fill_current(wf, "jean@mail.com")
    wf.explain_current()
    result = wf.submit_answer("Mars")
    assert result.ok and result.proposal is None
    assert result.clarification
    assert wf.state.current_status is SessionStatus.AWAITING_RESPONSE
    assert wf.submit_answer("Canada").proposal.proposed_value == "Canada"


def test_full_journey_never_confirms_implicitly():
    wf, stub = _workflow()
    wf.observe(None)
    _fill_current(wf, "Jean Pierre")
    _fill_current(wf, "jean@mail.com")
    _fill_current(wf, "Canada")
    assert wf.state.current_status is SessionStatus.COMPLETED
    assert wf.state.current_question is None
    assert stub.filled == {
        "full_name": "Jean Pierre",
        "email": "jean@mail.com",
        "country": "Canada",
    }
    assert len(stub.fill_calls) == 3
    assert all(confirmed is True for _, confirmed in stub.fill_calls)


def test_block_failure_does_not_corrupt_the_session():
    stub = StubBlocks()
    calls = {"n": 0}

    def flaky(field, response):
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("SECRET-ANSWER")
        return stub.interpret(field, response)

    wf, _ = _workflow(dataclasses.replace(stub.blocks(), interpret=flaky), stub)
    wf.observe(None)
    wf.explain_current()
    result = wf.submit_answer("Jean")
    assert result.ok is False
    assert "RuntimeError" in result.message
    assert "SECRET" not in result.message
    assert "Jean" not in result.message
    assert wf.state.current_status is SessionStatus.AWAITING_RESPONSE
    assert wf.state.current_question.field_id == "full_name"
    assert wf.state.collected_responses == {}
    assert wf.submit_answer("Jean").ok is True


def test_undelivered_block_is_reported_clearly():
    stub = StubBlocks()

    def not_delivered(page):
        raise NotImplementedError

    wf, _ = _workflow(dataclasses.replace(stub.blocks(), detect_fields=not_delivered), stub)
    result = wf.observe(None)
    assert result.ok is False
    assert "pas encore livré" in result.message
    assert wf.state.current_status is SessionStatus.IDLE


def test_value_read_back_must_match():
    stub = StubBlocks()

    def other_value(field_id, value, confirmed):
        return AutomationResult(field_id=field_id, success=True, inserted_value="autre")

    wf, _ = _workflow(dataclasses.replace(stub.blocks(), fill_field=other_value), stub)
    _to_confirmation(wf)
    result = wf.confirm("full_name")
    assert result.ok is False
    assert "ne correspond pas" in result.message
    assert wf.state.current_status is SessionStatus.AWAITING_CONFIRMATION
    assert "full_name" not in wf.filled
    assert wf.state.current_question.field_id == "full_name"


def test_unverified_value_is_not_a_success():
    stub = StubBlocks()

    def unverified(field_id, value, confirmed):
        return AutomationResult(field_id=field_id, success=True)

    wf, _ = _workflow(dataclasses.replace(stub.blocks(), fill_field=unverified), stub)
    _to_confirmation(wf)
    assert wf.confirm("full_name").ok is False
    assert "full_name" not in wf.filled


def test_fill_failure_is_reported_and_session_continues():
    stub = StubBlocks()

    def failing(field_id, value, confirmed):
        return AutomationResult(field_id=field_id, success=False, error="champ introuvable")

    wf, _ = _workflow(dataclasses.replace(stub.blocks(), fill_field=failing), stub)
    _to_confirmation(wf)
    result = wf.confirm("full_name")
    assert result.ok is False
    assert "champ introuvable" in result.message
    assert wf.state.current_status is SessionStatus.AWAITING_CONFIRMATION
    assert wf.reject("full_name").ok


def test_invalid_block_result_is_rejected():
    stub = StubBlocks()

    def wrong_field(field, response):
        return InterpretedResponse(
            field_id="other", original_response=response, normalized_value=response
        )

    wf, _ = _workflow(dataclasses.replace(stub.blocks(), interpret=wrong_field), stub)
    wf.observe(None)
    wf.explain_current()
    result = wf.submit_answer("Jean")
    assert result.ok is False
    assert "invalide" in result.message
    assert wf.pending_proposal is None


def test_skip_current_moves_on_without_filling():
    wf, stub = _workflow()
    wf.observe(None)
    wf.explain_current()
    assert wf.skip_current().ok
    assert wf.state.current_question.field_id == "email"
    assert stub.fill_calls == []


def test_agent_creates_and_closes_sessions():
    agent = Agent(StubBlocks().blocks())
    wf = agent.start()
    assert agent.sessions.get(wf.state.session_id) is wf.state
    agent.stop(wf)
    assert agent.sessions.get(wf.state.session_id) is None