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


# --- spoken answers (microphone + recognition) -------------------------------------------------

from app.models.schemas import SpeechResponse, TranscriptionStatus  # noqa: E402
from app.speech.recorder import MicrophoneUnavailableError, RecordingError  # noqa: E402


class FakeRecorder:
    def __init__(self, available=True, fail_start=False, too_short=False):
        self.available = available
        self.fail_start = fail_start
        self.too_short = too_short
        self.recording = False
        self.cancelled = 0

    def is_available(self):
        return self.available

    def start(self):
        if self.fail_start:
            raise MicrophoneUnavailableError("no mic")
        self.recording = True

    def stop(self):
        self.recording = False
        if self.too_short:
            raise RecordingError("too short")
        return b"RIFF....WAVE"

    def cancel(self):
        self.recording = False
        self.cancelled += 1


class FakeAsr:
    name = "fake-asr"
    is_cloud = False

    def __init__(self, response=None, available=True):
        self.response = response or SpeechResponse(
            original_text="mwen se etidyan",
            normalized_text="mwen se etidyan",
            language="ht",
            transcription_status=TranscriptionStatus.OK,
        )
        self.available = available
        self.calls = 0

    def is_available(self):
        return self.available

    def transcribe(self, audio, language=None):
        self.calls += 1
        return self.response


def _mic_view(qapp, recorder=None, asr=None, speaker=None):
    voice = VoiceController(
        speaker or FakeSpeaker(FakeProvider()),
        recorder=recorder or FakeRecorder(),
        asr=asr or FakeAsr(),
    )
    view = SessionView(Workflow(StubBlocks().blocks(), SessionManager().create()), voice=voice)
    _OWNED.append(view)
    view.start_button.click()
    _settle(qapp, view, voice)
    return view, voice


def test_mic_disabled_without_recognizer(qapp):
    view, _ = _mic_view(qapp, asr=FakeAsr(available=False))
    assert view.mic_button.isEnabled() is False
    assert "non installée" in view.mic_button.toolTip()


def test_mic_records_then_puts_text_in_the_answer_box_without_sending(qapp):
    asr = FakeAsr()
    view, voice = _mic_view(qapp, asr=asr)
    proposals_before = view.confirmation.isVisible()
    assert view.mic_button.isEnabled() is True
    view.mic_button.click()
    assert voice.recording is True
    assert view.mic_button.text() == "Arrêter"
    view.mic_button.click()
    _settle(qapp, view, voice)
    assert asr.calls == 1
    assert view.answer_input.text() == "mwen se etidyan"
    assert "Vérifiez et corrigez" in view.message_label.text()
    assert view.confirmation.isVisible() == proposals_before  # nothing was sent
    assert view.mic_button.text() == ""


@pytest.mark.parametrize(
    ("status", "expected"),
    [(TranscriptionStatus.EMPTY, "rien entendu"), (TranscriptionStatus.FAILED, "a échoué")],
)
def test_failed_or_empty_transcription_leaves_the_box_untouched(qapp, status, expected):
    view, voice = _mic_view(qapp, asr=FakeAsr(SpeechResponse(transcription_status=status)))
    view.answer_input.setText("déjà tapé")
    view.mic_button.click()
    view.mic_button.click()
    _settle(qapp, view, voice)
    assert view.answer_input.text() == "déjà tapé"
    assert expected in view.message_label.text()


def test_microphone_error_is_shown(qapp):
    view, voice = _mic_view(qapp, recorder=FakeRecorder(fail_start=True))
    view.mic_button.click()
    qapp.processEvents()
    assert voice.recording is False
    assert "micro n'est pas disponible" in view.message_label.text()


def test_too_short_recording_is_reported(qapp):
    asr = FakeAsr()
    view, voice = _mic_view(qapp, recorder=FakeRecorder(too_short=True), asr=asr)
    view.mic_button.click()
    view.mic_button.click()
    _settle(qapp, view, voice)
    assert asr.calls == 0
    assert "trop court" in view.message_label.text()


def test_recording_stops_the_assistant_voice(qapp):
    gate = threading.Event()
    speaker = FakeSpeaker(FakeProvider(), gate=gate)
    view, voice = _mic_view(qapp, speaker=speaker)
    view.listen_button.click()
    qapp.processEvents()
    view.mic_button.click()
    assert speaker.stops >= 1
    voice.cancel_recording()
    _settle(qapp, view, voice)


def test_a_new_action_closes_the_microphone(qapp):
    recorder = FakeRecorder()
    view, voice = _mic_view(qapp, recorder=recorder)
    view.mic_button.click()
    assert recorder.recording is True
    view.skip_button.click()
    _settle(qapp, view, voice)
    assert recorder.recording is False and recorder.cancelled == 1
