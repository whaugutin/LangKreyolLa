"""Entry point: starts the local backend, then the desktop window.

`python -m app.main --stub` uses stand-in blocks (fake data, no browser, no model).
Without `--stub`, the real blocks of Members 2 and 3 are used (reported as
"not delivered yet" until they exist).
"""

import os
import sys

from PySide6.QtWidgets import QApplication, QMessageBox

from app.api.server import build_server, start_in_thread, wait_until_started
from app.config import get_settings
from app.interface.dashboard import Dashboard
from app.interface.session_view import SessionView
from app.logging_config import setup_logging
from app.orchestrator.agent import Agent
from app.orchestrator.stubs import StubBlocks
from app.orchestrator.workflow import Blocks

STUB_BANNER = "MODE BOUCHON : données fictives, aucun navigateur, aucun modèle."


def main() -> int:
    settings = get_settings()
    logger = setup_logging(settings.log_level)
    use_stub = "--stub" in sys.argv

    app = QApplication(sys.argv)

    server = build_server(settings)
    thread = start_in_thread(server)
    logger.info("backend starting on %s", settings.backend_url)
    if not wait_until_started(server, thread):
        logger.error("backend failed to start on %s", settings.backend_url)
        server.should_exit = True
        thread.join(timeout=2)
        if os.environ.get("QT_QPA_PLATFORM") != "offscreen":
            QMessageBox.critical(
                None,
                "LangKreyolLa",
                f"Le backend n'a pas pu démarrer sur {settings.backend_url}.\n"
                "Le port est peut-être déjà utilisé : une autre instance de "
                "LangKreyolLa est-elle ouverte ?",
            )
        return 1

    blocks = StubBlocks().blocks() if use_stub else Blocks.real()
    if use_stub:
        logger.info("stub blocks enabled")
    workflow = Agent(blocks).start()
    view = SessionView(workflow)
    window = Dashboard(
        settings.backend_url,
        session_view=view,
        banner=STUB_BANNER if use_stub else None,
    )
    window.show()
    code = app.exec()

    server.should_exit = True
    thread.join(timeout=5)
    logger.info("application stopped")
    return code


if __name__ == "__main__":
    raise SystemExit(main())