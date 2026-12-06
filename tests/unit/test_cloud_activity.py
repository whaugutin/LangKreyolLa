"""Cloud indicator: recorded on real cloud calls only, shown by /status."""

import threading

import pytest
from fastapi.testclient import TestClient

from app.api.dependencies import get_cloud_activity, get_current_settings
from app.api.server import create_app
from app.config import Settings
from app.intelligence import form_interpreter
from app.intelligence.fake_provider import FakeLanguageModelProvider
from app.intelligence.providers import LanguageModelTimeoutError, LanguageModelUnavailableError
from app.orchestrator.workflow import install_cloud_tracking
from app.services.cloud_activity import CloudActivity, TrackedLanguageModel, cloud_activity


class FakeClock:
    def __init__(self) -> None:
        self.now = 100.0

    def __call__(self) -> float:
        return self.now


class CloudFake(FakeLanguageModelProvider):
    """The offline fake, declared as a cloud service for these tests."""

    name = "groq"
    is_cloud = True


@pytest.fixture(autouse=True)
def clean_state():
    cloud_activity.reset()
    yield
    cloud_activity.reset()
    form_interpreter.set_provider(None)


# -- CloudActivity ------------------------------------------------------------------


def test_idle_by_default():
    assert CloudActivity().snapshot().active is False
    assert CloudActivity().snapshot().provider is None


def test_active_during_a_call_and_for_the_hold_window():
    clock = FakeClock()
    activity = CloudActivity(hold_seconds=5, clock=clock)
    with activity.track("groq"):
        assert activity.snapshot().active is True
        assert activity.snapshot().provider == "groq"
    clock.now += 4.9
    assert activity.snapshot().active is True  # still visible for the 2 s polling
    clock.now += 0.2
    assert activity.snapshot().active is False


def test_call_that_fails_still_ends():
    clock = FakeClock()
    activity = CloudActivity(hold_seconds=1, clock=clock)
    with pytest.raises(RuntimeError), activity.track("groq"):
        raise RuntimeError("boom")
    clock.now += 2
    assert activity.snapshot().active is False


def test_configured_provider_shown_while_idle():
    activity = CloudActivity()
    activity.set_configured("gemini")
    assert activity.snapshot().active is False
    assert activity.snapshot().provider == "gemini"


def test_concurrent_calls_are_counted():
    clock = FakeClock()
    activity = CloudActivity(hold_seconds=0, clock=clock)
    started, release = threading.Barrier(5), threading.Event()

    def call():
        with activity.track("groq"):
            started.wait()
            release.wait()

    threads = [threading.Thread(target=call) for _ in range(4)]
    for thread in threads:
        thread.start()
    started.wait()
    assert activity.snapshot().active is True
    release.set()
    for thread in threads:
        thread.join()
    clock.now += 1
    assert activity.snapshot().active is False


# -- TrackedLanguageModel -------------------------------------------------------------


def test_cloud_call_is_recorded_while_it_runs():
    activity = CloudActivity(hold_seconds=0)
    seen = []
    inner = CloudFake(responder=lambda *_: seen.append(activity.snapshot().active) or '{"ok": true}')
    wrapped = TrackedLanguageModel(inner, activity)
    assert wrapped.generate("system", "user", json_mode=True) == '{"ok": true}'
    assert seen == [True]
    assert (wrapped.name, wrapped.is_cloud, wrapped.is_available()) == ("groq", True, True)


def test_local_model_never_turns_the_indicator_on():
    activity = CloudActivity(hold_seconds=60)
    seen = []
    inner = FakeLanguageModelProvider(responder=lambda *_: seen.append(activity.snapshot().active) or "ok")
    wrapped = TrackedLanguageModel(inner, activity)
    wrapped.generate("system", "user")
    assert seen == [False]
    assert activity.snapshot().active is False
    assert wrapped.is_cloud is False


def test_errors_are_passed_through_unchanged():
    def fail(*_):
        raise LanguageModelTimeoutError("groq: no answer")

    activity = CloudActivity(hold_seconds=0)
    wrapped = TrackedLanguageModel(CloudFake(responder=fail), activity)
    with pytest.raises(LanguageModelTimeoutError):
        wrapped.generate("system", "user")
    assert activity.snapshot().active is False


# -- installation in the real workflow --------------------------------------------------


def test_install_wraps_the_configured_cloud_model():
    form_interpreter.set_provider(CloudFake())
    assert install_cloud_tracking() == "groq"
    provider = form_interpreter.get_provider()
    assert isinstance(provider, TrackedLanguageModel)
    assert cloud_activity.snapshot().provider == "groq"
    # Installing twice does not wrap twice.
    install_cloud_tracking()
    assert isinstance(form_interpreter.get_provider().inner, CloudFake)


def test_install_without_any_model_configured(monkeypatch):
    def no_key():
        raise LanguageModelUnavailableError("no key")

    monkeypatch.setattr(form_interpreter, "_provider", None)
    monkeypatch.setattr(form_interpreter, "_default_provider", no_key)
    assert install_cloud_tracking() is None
    assert cloud_activity.snapshot().provider is None


def test_rules_answer_does_not_turn_the_indicator_on():
    """A yes/no answer resolved by the local Kreyol rules never calls the model."""
    from app.models.schemas import FormField

    calls = []
    form_interpreter.set_provider(CloudFake(responder=lambda *_: calls.append(1) or "{}"))
    install_cloud_tracking()
    field = FormField(field_id="id:newsletter", field_type="checkbox", label="Newsletter",
                      question="Send me the newsletter")
    form_interpreter.interpret(field, "wi")
    assert calls == []
    assert cloud_activity.snapshot().active is False


# -- /status -------------------------------------------------------------------------


def _client(activity: CloudActivity) -> TestClient:
    api = create_app()
    api.dependency_overrides[get_current_settings] = lambda: Settings(_env_file=None)
    api.dependency_overrides[get_cloud_activity] = lambda: activity
    return TestClient(api)


def test_status_reports_cloud_activity():
    activity = CloudActivity(hold_seconds=60)
    client = _client(activity)
    data = client.get("/status").json()
    assert (data["cloud_processing_active"], data["cloud_provider"]) == (False, None)

    activity.set_configured("groq")
    data = client.get("/status").json()
    assert (data["cloud_processing_active"], data["cloud_provider"]) == (False, "groq")

    with activity.track("groq"):
        pass
    data = client.get("/status").json()
    assert (data["cloud_processing_active"], data["cloud_provider"]) == (True, "groq")
