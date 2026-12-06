import socket

import pytest

from app.api.server import build_server, start_in_thread, wait_until_started
from app.config import Settings


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def test_backend_starts_then_stops():
    server = build_server(Settings(_env_file=None, backend_port=_free_port()))
    thread = start_in_thread(server)
    try:
        assert wait_until_started(server, thread, timeout=10) is True
    finally:
        server.should_exit = True
        thread.join(timeout=5)
    assert not thread.is_alive()


@pytest.mark.filterwarnings("ignore::pytest.PytestUnhandledThreadExceptionWarning")
def test_startup_failure_is_detected_when_port_is_busy():
    with socket.socket() as busy:
        busy.bind(("127.0.0.1", 0))
        busy.listen()
        port = busy.getsockname()[1]
        server = build_server(Settings(_env_file=None, backend_port=port))
        thread = start_in_thread(server)
        assert wait_until_started(server, thread, timeout=10) is False
        thread.join(timeout=5)
        assert not thread.is_alive()