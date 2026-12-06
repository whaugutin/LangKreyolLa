import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication

from app.interface import dashboard as ui
from app.services.backend_client import BackendStatus


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def test_dashboard_initial_state(qapp):
    window = ui.Dashboard("http://127.0.0.1:1", autostart=False)
    assert window.state_label.text() == ui.STATE_CHECKING
    assert window.mic_label.text() == ui.MIC_OFF
    assert window.cloud_label.text() == ui.CLOUD_OFF


def test_dashboard_offline_then_online(qapp):
    window = ui.Dashboard("http://127.0.0.1:1", autostart=False)
    window.apply_status(BackendStatus(online=False, error="ConnectError"))
    assert window.state_label.text() == ui.STATE_OFFLINE
    window.apply_status(BackendStatus(online=True, version="0.1.0"))
    assert window.state_label.text() == ui.state_online("0.1.0")


def test_dashboard_shows_active_indicators(qapp):
    window = ui.Dashboard("http://127.0.0.1:1", autostart=False)
    window.apply_status(
        BackendStatus(
            online=True,
            microphone_active=True,
            screen_capture_active=True,
            cloud_processing_active=True,
        )
    )
    assert window.mic_label.text() == ui.MIC_ON
    assert window.capture_label.text() == ui.CAPTURE_ON
    assert window.cloud_label.text() == ui.CLOUD_ON


def test_dashboard_names_the_cloud_provider(qapp):
    window = ui.Dashboard("http://127.0.0.1:1", autostart=False)
    window.apply_status(BackendStatus(online=True, cloud_provider="groq"))
    assert window.cloud_label.text() == ui.cloud_ready("groq")
    assert "Groq" in window.cloud_label.text()
    window.apply_status(BackendStatus(online=True, cloud_processing_active=True, cloud_provider="groq"))
    assert window.cloud_label.text() == ui.cloud_on("groq")
    assert "envoi en cours vers Groq" in window.cloud_label.text()
    window.apply_status(BackendStatus(online=True))
    assert window.cloud_label.text() == ui.CLOUD_OFF