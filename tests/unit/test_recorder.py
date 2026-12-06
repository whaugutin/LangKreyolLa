"""Recorder with a fake audio stream: no real microphone is ever opened."""

import io
import logging
import wave

import pytest

from app.speech.recorder import (
    SAMPLE_RATE,
    MicrophoneState,
    MicrophoneUnavailableError,
    Recorder,
    RecordingError,
    pcm_to_wav,
)


class FakeStream:
    def __init__(self, callback, fail_on_start=False):
        self.callback = callback
        self.fail_on_start = fail_on_start
        self.started = self.stopped = self.closed = False

    def start(self):
        if self.fail_on_start:
            raise OSError("no device")
        self.started = True

    def stop(self):
        self.stopped = True

    def close(self):
        self.closed = True

    def feed(self, seconds):
        frames = int(seconds * SAMPLE_RATE)
        self.callback(b"\x01\x00" * frames, frames, None, None)


def _recorder(max_seconds=30.0, fail=False):
    streams = []

    def factory(**kwargs):
        assert kwargs["samplerate"] == SAMPLE_RATE
        assert kwargs["channels"] == 1 and kwargs["dtype"] == "int16"
        stream = FakeStream(kwargs["callback"], fail_on_start=fail)
        streams.append(stream)
        return stream

    state = MicrophoneState()
    return Recorder(factory, state=state, max_seconds=max_seconds), streams, state


def test_pcm_to_wav():
    data = pcm_to_wav(b"\x00\x00" * 10)
    with wave.open(io.BytesIO(data)) as wav:
        assert (wav.getnchannels(), wav.getsampwidth(), wav.getframerate()) == (1, 2, SAMPLE_RATE)
        assert wav.getnframes() == 10


def test_record_returns_wav_and_toggles_the_indicator():
    recorder, streams, state = _recorder()
    assert state.active is False
    recorder.start()
    assert state.active is True and recorder.recording
    streams[0].feed(1.0)
    data = recorder.stop()
    assert state.active is False and not recorder.recording
    assert streams[0].stopped and streams[0].closed
    with wave.open(io.BytesIO(data)) as wav:
        assert wav.getnframes() == SAMPLE_RATE


def test_audio_beyond_the_limit_is_dropped():
    recorder, streams, _ = _recorder(max_seconds=2.0)
    recorder.start()
    for _ in range(5):
        streams[0].feed(1.0)
    with wave.open(io.BytesIO(recorder.stop())) as wav:
        assert wav.getnframes() == 2 * SAMPLE_RATE


def test_too_short_recording_is_refused_and_closes_the_mic():
    recorder, streams, state = _recorder()
    recorder.start()
    streams[0].feed(0.1)
    with pytest.raises(RecordingError, match="too short"):
        recorder.stop()
    assert state.active is False and streams[0].closed


def test_stop_without_recording():
    recorder, _, _ = _recorder()
    with pytest.raises(RecordingError):
        recorder.stop()


def test_cannot_start_twice():
    recorder, _, _ = _recorder()
    recorder.start()
    with pytest.raises(RecordingError):
        recorder.start()
    recorder.cancel()


def test_microphone_failure_is_reported_and_indicator_stays_off():
    recorder, _, state = _recorder(fail=True)
    with pytest.raises(MicrophoneUnavailableError):
        recorder.start()
    assert state.active is False and not recorder.recording


def test_cancel_drops_audio_and_never_raises():
    recorder, streams, state = _recorder()
    recorder.start()
    streams[0].feed(1.0)
    recorder.cancel()
    assert state.active is False
    recorder.cancel()  # second cancel: still fine
    with pytest.raises(RecordingError):
        recorder.stop()


def test_audio_after_close_is_ignored():
    recorder, streams, _ = _recorder()
    recorder.start()
    streams[0].feed(1.0)
    recorder.stop()
    streams[0].feed(1.0)  # late callback from the audio thread
    recorder.start()
    streams[1].feed(0.5)
    with wave.open(io.BytesIO(recorder.stop())) as wav:
        assert wav.getnframes() == SAMPLE_RATE // 2


def test_unavailable_without_sounddevice(monkeypatch):
    import app.speech.recorder as module

    monkeypatch.setattr(module.importlib.util, "find_spec", lambda name: None)
    recorder = Recorder()
    assert recorder.is_available() is False
    assert "sounddevice" in recorder.unavailable_reason()


def test_logs_have_no_audio_content(caplog):
    recorder, streams, _ = _recorder()
    with caplog.at_level(logging.DEBUG, logger="langkreyolla"):
        recorder.start()
        streams[0].feed(0.5)
        recorder.stop()
    assert "microphone opened" in caplog.text and "audio_ms=500" in caplog.text
    assert "\\x01" not in caplog.text
