from fastapi.testclient import TestClient

from app import __version__
from app.api.dependencies import get_current_settings
from app.api.server import build_server, create_app
from app.config import Settings


def _client() -> TestClient:
    api = create_app()
    api.dependency_overrides[get_current_settings] = lambda: Settings(
        _env_file=None, backend_port=9999
    )
    return TestClient(api)


def test_health():
    response = _client().get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_status():
    data = _client().get("/status").json()
    assert data["app"] == "langkreyolla"
    assert data["version"] == __version__
    assert data["host"] == "127.0.0.1"
    assert data["port"] == 9999
    assert data["microphone_active"] is False
    assert data["screen_capture_active"] is False
    assert data["cloud_processing_active"] is False


def test_unknown_route_is_404():
    assert _client().get("/nope").status_code == 404


def test_server_binds_to_loopback_only():
    server = build_server(Settings(_env_file=None))
    assert server.config.host == "127.0.0.1"

def test_status_reports_the_real_microphone_state():
    from app.speech.recorder import microphone

    client = _client()
    microphone.set(True)
    try:
        assert client.get("/status").json()["microphone_active"] is True
    finally:
        microphone.set(False)
    assert client.get("/status").json()["microphone_active"] is False
