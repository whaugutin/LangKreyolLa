"""Playback with a fake winsound: no real sound is ever played."""

import threading

import pytest

from app.speech import player
from app.speech.player import PlaybackError
from app.speech.synthesizer import wav_bytes

WAV = wav_bytes([0.0, 0.1], 8000)


class FakeWinsound:
    SND_MEMORY = 4
    SND_NODEFAULT = 2

    def __init__(self, error=None):
        self.error = error
        self.calls = []

    def PlaySound(self, sound, flags):  # noqa: N802 - mirrors winsound
        self.calls.append((sound, flags))
        if self.error is not None:
            raise self.error


@pytest.fixture
def fake(monkeypatch):
    sound = FakeWinsound()
    monkeypatch.setattr(player, "_load_winsound", lambda: sound)
    return sound


def _in_worker(fn, *args):
    """Run fn in a worker thread; return its exception, if any."""
    box = {}

    def run():
        try:
            fn(*args)
        except Exception as exc:
            box["error"] = exc

    worker = threading.Thread(target=run)
    worker.start()
    worker.join(timeout=5)
    return box.get("error")


def test_play_in_a_worker_thread(fake):
    assert _in_worker(player.play_wav, WAV) is None
    assert fake.calls == [(WAV, 4 | 2)]


def test_play_is_refused_on_the_main_thread(fake):
    with pytest.raises(PlaybackError, match="worker thread"):
        player.play_wav(WAV)
    assert fake.calls == []


@pytest.mark.parametrize("data", [b"", b"not a wav file at all", "RIFF....WAVE", None])
def test_invalid_data_is_refused(fake, data):
    assert isinstance(_in_worker(player.play_wav, data), PlaybackError)
    assert fake.calls == []


def test_winsound_failure_becomes_playback_error(monkeypatch):
    monkeypatch.setattr(player, "_load_winsound", lambda: FakeWinsound(RuntimeError("device")))
    assert isinstance(_in_worker(player.play_wav, WAV), PlaybackError)


def test_without_winsound(monkeypatch):
    def missing():
        raise PlaybackError("audio playback needs Windows (winsound is missing)")

    monkeypatch.setattr(player, "_load_winsound", missing)
    assert player.is_available() is False
    assert isinstance(_in_worker(player.play_wav, WAV), PlaybackError)
    with pytest.raises(PlaybackError):
        player.stop()


def test_stop(fake):
    player.stop()
    assert fake.calls == [(None, 0)]


def test_stop_failure(monkeypatch):
    monkeypatch.setattr(player, "_load_winsound", lambda: FakeWinsound(RuntimeError("x")))
    with pytest.raises(PlaybackError):
        player.stop()
