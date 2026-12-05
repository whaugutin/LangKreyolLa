"""Entry point: starts the local backend, then the desktop window."""

import sys
import threading

from PySide6.QtWidgets import QApplication

from app.api.server import build_server
from app.config import get_settings
from app.interface.dashboard import Dashboard
from app.logging_config import setup_logging


def main() -> int:
    settings = get_settings()
    logger = setup_logging(settings.log_level)

    server = build_server(settings)
    thread = threading.Thread(target=server.run, name="backend", daemon=True)
    thread.start()
    logger.info("backend starting on %s", settings.backend_url)

    app = QApplication(sys.argv)
    window = Dashboard(settings.backend_url)
    window.show()
    code = app.exec()

    server.should_exit = True
    thread.join(timeout=5)
    logger.info("application stopped")
    return code


if __name__ == "__main__":
    raise SystemExit(main())