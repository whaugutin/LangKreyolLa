"""Voice output in the session view: fake speaker, no model, no sound, no network."""

import os
import socket
import threading

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication

from app.interface.session_view import SessionView
from app.interface.voice_panel import UNAVAILABLE_TIP, VoiceController
from app.orchestrator.stubs import StubBlocks
from app.orchestrator.workflow import Workflow
from app.services.session_manager import SessionManager
from app.speech.synthesizer import SpeakResult


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def blocked(*args, **kwargs):
        raise AssertionError("network access attempted")

    monkeypatch.setattr(socket.socket, "connect", blocked)


class FakeProvider:
    name = "fake-tts"
    is_cloud = False

    def __init__(self, available=True):
        self.available = available
        self.loads = 0

    def is_available(self):
        return self.available

    def unavailable_reason(self):
        return None if self.available else "model missing"

    def load(self):
        self.loads += 1


class FakeSpeaker:
    def __init__(self, provider, result=SpeakResult(True), gate=None):
        self.provider = provider
        self.result = result
        self.gate = gate
        self.spoken = []
        self.stops = 0

    def speak(self, text):
        self.spoken.append(text)
        if self.gate is not None:
            self.gate.wait(timeout=5)
        return self.result

    def stop(self):
        self.stops += 1
        if self.gate is not None:
            self.gate.set()


_OWNED: list = []


@pytest.fixture(autouse=True)
def _cleanup(qapp):
    yield
    while _OWNED:
        item = _OWNED.pop()
        item.shutdown()
        item.deleteLater()
    qapp.processEvents()


def _settle(qapp, *items):
    for _ in range(8):
        for item in items:
            item.wait_idle()
        qapp.processEvents()


def _view(qapp, speaker):
    voice = VoiceController(speaker)
    view = SessionView(Workflow(StubBlocks().blocks(), SessionManager().create()), voice=voice)
    _OWNED.append(view)
    return view, voice


def _explained(qapp, speaker):
    view, voice = _view(qapp, speaker)
    view.start_button.click()
    _settle(qapp, view, voice)
    assert view.explanation_label.text()
    return view, voice


def test_without_voice_the_view_still_works(qapp):
    view = SessionView(Workflow(StubBlocks().blocks(), SessionManager().create()))
    _OWNED.append(view)
    view.start_button.click()
    _settle(qapp, view)
    assert view.listen_button.isEnabled() is False


def test_unavailable_voice_disables_listen_with_a_reason(qapp):
    view, _ = _explained(qapp, FakeSpeaker(FakeProvider(available=False)))
    assert view.listen_button.isEnabled() is False
    assert view.listen_button.toolTip() == UNAVAILABLE_TIP


def test_listen_is_disabled_until_an_explanation_is_shown(qapp):
    view, _ = _view(qapp, FakeSpeaker(FakeProvider()))
    assert view.listen_button.isEnabled() is False


def test_listen_speaks_the_displayed_explanation(qapp):
    speaker = FakeSpeaker(FakeProvider())
    view, voice = _explained(qapp, speaker)
    assert view.listen_button.isEnabled() is True
    view.listen_button.click()
    _settle(qapp, view, voice)
    assert speaker.spoken == [view.explanation_label.text()]
    assert view.listen_button.text() == "Écouter"


def test_listen_button_becomes_stop_while_speaking(qapp):
    gate = threading.Event()
    speaker = FakeSpeaker(FakeProvider(), gate=gate)
    view, voice = _explained(qapp, speaker)
    view.listen_button.click()
    qapp.processEvents()
    assert voice.speaking is True
    assert view.listen_button.text() == "Arrêter"
    view.listen_button.click()  # stop
    _settle(qapp, view, voice)
    assert speaker.stops == 1
    assert voice.speaking is False
    assert view.listen_button.text() == "Écouter"


def test_voice_failure_keeps_text_and_shows_message(qapp):
    result = SpeakResult(False, "La synthèse vocale a échoué. Le texte reste affiché.")
    view, voice = _explained(qapp, FakeSpeaker(FakeProvider(), result=result))
    shown = view.explanation_label.text()
    view.listen_button.click()
    _settle(qapp, view, voice)
    assert view.explanation_label.text() == shown
    assert "Le texte reste affiché" in view.message_label.text()


def test_a_new_action_interrupts_the_reading(qapp):
    gate = threading.Event()
    speaker = FakeSpeaker(FakeProvider(), gate=gate)
    view, voice = _explained(qapp, speaker)
    view.listen_button.click()
    qapp.processEvents()
    view.skip_button.click()
    _settle(qapp, view, voice)
    assert speaker.stops >= 1


def test_preload_loads_in_background_only_when_available(qapp):
    provider = FakeProvider()
    voice = VoiceController(FakeSpeaker(provider))
    _OWNED.append(voice)
    voice.preload()
    _settle(qapp, voice)
    assert provider.loads == 1

    missing = FakeProvider(available=False)
    other = VoiceController(FakeSpeaker(missing))
    _OWNED.append(other)
    other.preload()
    _settle(qapp, other)
    assert missing.loads == 0


def test_controller_refuses_empty_text_and_double_speak(qapp):
    gate = threading.Event()
    voice = VoiceController(FakeSpeaker(FakeProvider(), gate=gate))
    _OWNED.append(voice)
    assert voice.speak("   ") is False
    assert voice.speak("Bonjou") is True
    assert voice.speak("Bonswa") is False
    gate.set()
    _settle(qapp, voice)
    assert voice.speaking is False


def test_controller_without_speaker():
    voice = VoiceController(None)
    assert voice.available is False
    assert voice.speak("Bonjou") is False
    voice.stop()
