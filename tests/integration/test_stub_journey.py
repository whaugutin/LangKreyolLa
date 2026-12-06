import dataclasses

from app.models.schemas import AutomationResult, SessionStatus
from app.orchestrator.agent import Agent
from app.orchestrator.stubs import StubBlocks
from app.orchestrator.workflow import Blocks


def _answer_and_confirm(wf, text):
    assert wf.explain_current().ok
    result = wf.submit_answer(text)
    assert result.proposal is not None
    return wf.confirm(result.proposal.field_id)


def test_blocks_have_no_submit_capability():
    names = {f.name for f in dataclasses.fields(Blocks)}
    # assert names == {"detect_fields", "fill_field", "explain", "interpret"}
    # `preview` only checks a value against the field; nothing can submit a form.
    assert names == {"detect_fields", "fill_field", "explain", "interpret", "preview"}


def test_full_text_journey_with_stubs():
    stub = StubBlocks()
    agent = Agent(stub.blocks())
    wf = agent.start()
    assert wf.observe(None).ok
    for text in ("Jean Pierre", "jean@mail.com", "Canada"):
        assert _answer_and_confirm(wf, text).ok
    assert wf.state.current_status is SessionStatus.COMPLETED
    assert stub.filled == {
        "full_name": "Jean Pierre",
        "email": "jean@mail.com",
        "country": "Canada",
    }
    assert "password" not in stub.filled
    assert all(confirmed is True for _, confirmed in stub.fill_calls)
    agent.stop(wf)
    assert agent.sessions.get(wf.state.session_id) is None


def test_one_failing_field_does_not_stop_the_session():
    stub = StubBlocks()

    def fill(field_id, value, confirmed):
        if field_id == "email":
            return AutomationResult(
                field_id=field_id, success=False, error="champ introuvable"
            )
        return stub.fill_field(field_id, value, confirmed)

    wf = Agent(dataclasses.replace(stub.blocks(), fill_field=fill)).start()
    wf.observe(None)
    assert _answer_and_confirm(wf, "Jean Pierre").ok
    failed = _answer_and_confirm(wf, "jean@mail.com")
    assert failed.ok is False
    assert wf.state.current_status is SessionStatus.AWAITING_CONFIRMATION
    assert wf.skip_current().ok
    assert _answer_and_confirm(wf, "Canada").ok
    assert wf.state.current_status is SessionStatus.COMPLETED
    assert stub.filled == {"full_name": "Jean Pierre", "country": "Canada"}