import httpx

from app.services.backend_client import fetch_status

URL = "http://127.0.0.1:8765"


def test_online_status():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/health":
            return httpx.Response(200, json={"status": "ok"})
        return httpx.Response(
            200,
            json={
                "version": "0.1.0",
                "microphone_active": True,
                "screen_capture_active": False,
                "cloud_processing_active": False,
            },
        )

    status = fetch_status(URL, transport=httpx.MockTransport(handler))
    assert status.online is True
    assert status.version == "0.1.0"
    assert status.microphone_active is True
    assert status.screen_capture_active is False


def test_cloud_fields_are_read():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/health":
            return httpx.Response(200, json={"status": "ok"})
        return httpx.Response(200, json={"cloud_processing_active": True, "cloud_provider": "groq"})

    status = fetch_status(URL, transport=httpx.MockTransport(handler))
    assert status.cloud_processing_active is True
    assert status.cloud_provider == "groq"


def test_bad_cloud_provider_value_is_ignored():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/health":
            return httpx.Response(200, json={"status": "ok"})
        return httpx.Response(200, json={"cloud_provider": {"x": 1}})

    assert fetch_status(URL, transport=httpx.MockTransport(handler)).cloud_provider is None


def test_offline_when_connection_fails():
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused")

    status = fetch_status(URL, transport=httpx.MockTransport(handler))
    assert status.online is False
    assert status.error == "ConnectError"


def test_offline_on_server_error():
    transport = httpx.MockTransport(lambda request: httpx.Response(500))
    status = fetch_status(URL, transport=transport)
    assert status.online is False
    assert status.error == "HTTPStatusError"


def test_offline_on_unexpected_health_payload():
    transport = httpx.MockTransport(
        lambda request: httpx.Response(200, json={"status": "down"})
    )
    assert fetch_status(URL, transport=transport).online is False