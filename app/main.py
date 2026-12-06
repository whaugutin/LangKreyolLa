"""Entry point: starts the local backend, then the desktop window.

`python -m app.main --stub` uses stand-in blocks (fake data, no browser, no model).
Without `--stub`, the real blocks of Members 2 and 3 are used: the user opens
a form in the controlled browser window, authorizes it explicitly, then the
assistant explains, proposes and fills after each confirmation.
"""

import dataclasses
import os
import sys

from PySide6.QtWidgets import QApplication, QMessageBox, QWidget

from app.api.server import build_server, start_in_thread, wait_until_started
from app.automation.controller import BrowserController
from app.config import get_settings
from app.interface.browser_panel import AssistantView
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

    controller: BrowserController | None = None
    if use_stub:
        blocks = StubBlocks().blocks()
        logger.info("stub blocks enabled")
    else:
        # Playwright objects stay on the browser session's own thread: the
        # workflow detects and previews through the controller, and
        # fill_field acts through the session the controller activates.
        controller = BrowserController()
        blocks = dataclasses.replace(
            Blocks.real(),
            detect_fields=controller.detect_fields,
            preview=controller.preview,
        )
    workflow = Agent(blocks).start()
    view: QWidget = SessionView(
        workflow, skip_reason=controller.skip_reason if controller is not None else None
    )
    if controller is not None:
        view = AssistantView(controller, view)
    window = Dashboard(
        settings.backend_url,
        session_view=view,
        banner=STUB_BANNER if use_stub else None,
    )
    window.show()
    code = app.exec()

    if controller is not None:
        controller.close()
    server.should_exit = True
    thread.join(timeout=5)
    logger.info("application stopped")
    return code


if __name__ == "__main__":
    raise SystemExit(main())