"""Entry point: starts the local backend, then the desktop window.

`python -m app.main --stub` uses stand-in blocks (fake data, no browser, no model).
Without `--stub`, the real blocks of Members 2 and 3 are used: the user opens
a form in the controlled browser window, authorizes it explicitly, then the
assistant explains, proposes and fills after each confirmation. The assistant
never opens a page by itself.
"""

import dataclasses
import os
import sys
from pathlib import Path

from PySide6.QtCore import QElapsedTimer, QTimer
from PySide6.QtWidgets import QApplication, QMessageBox, QWidget

from app.api.server import build_server, start_in_thread, wait_until_started
from app.automation.controller import BrowserController
from app.config import get_settings
from app.interface.browser_panel import AssistantView
from app.interface.dashboard import Dashboard
from app.interface.session_view import SessionView
from app.interface.splash import GREETING, MAX_WAIT_MS, MIN_VISIBLE_MS, StartupGate, build_splash
from app.interface.voice_panel import VoiceController
from app.logging_config import setup_logging
from app.orchestrator.agent import Agent
from app.orchestrator.stubs import StubBlocks
from app.orchestrator.workflow import Blocks
from app.speech import player
from app.speech.recorder import Recorder
from app.speech.synthesizer import Speaker
from app.speech.synthesizer import provider_from_settings as tts_from_settings
from app.speech.transcriber import provider_from_settings as asr_from_settings

PROJECT_ROOT = Path(__file__).resolve().parents[1]
# Where scripts/download_*_model.py put the local voice files (ignored by Git).
VOICE_DEFAULT_DIRS = {
    "tts_model_dir": "models/fatiman-tts-v1",
    "asr_model_dir": "models/oswald-asr-v2",
    "llama_cpp_dir": "models/llama.cpp/b13034",
}


def with_voice_defaults(settings, root: Path = PROJECT_ROOT):
    """Fill unset voice folders with the download scripts' folders, when present.

    Values set in .env always win; nothing is invented for a missing folder.
    """
    update = {
        key: str(root / folder)
        for key, folder in VOICE_DEFAULT_DIRS.items()
        if getattr(settings, key) is None and (root / folder).is_dir()
    }
    return settings.model_copy(update=update) if update else settings


STUB_BANNER = "MODE BOUCHON : données fictives, aucun navigateur, aucun modèle."


def main() -> int:
    settings = get_settings()
    logger = setup_logging(settings.log_level)
    use_stub = "--stub" in sys.argv

    app = QApplication(sys.argv)
    splash = build_splash()
    splash.show()
    shown_for = QElapsedTimer()
    shown_for.start()
    app.processEvents()

    server = build_server(settings)
    thread = start_in_thread(server)
    logger.info("backend starting on %s", settings.backend_url)
    if not wait_until_started(server, thread):
        logger.error("backend failed to start on %s", settings.backend_url)
        server.should_exit = True
        thread.join(timeout=2)
        splash.close()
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
    # Local Kreyòl voice (optional): never blocks startup, text always works.
    voice_settings = with_voice_defaults(settings)
    tts = tts_from_settings(voice_settings)
    asr = asr_from_settings(voice_settings)
    voice = VoiceController(
        Speaker(tts, player.play_wav, stop_playback=player.stop),
        recorder=Recorder(),
        asr=asr,
    )
    greeting = False
    if voice.available:
        logger.info("voice output available: provider=%s cloud=%s", tts.name, tts.is_cloud)
        # Spoken greeting; it also loads the model. Synthesized once, then cached.
        cache = PROJECT_ROOT / "models" / "cache" / f"greeting_{tts.voice}.wav"
        greeting = voice.speak(GREETING, cache=cache)
        voice.preload()  # queued after the greeting: the first "Écouter" stays fast
    else:
        logger.info("voice output unavailable: %s", tts.unavailable_reason())
    if voice.can_record:
        logger.info("voice input available: provider=%s cloud=%s", asr.name, asr.is_cloud)
    else:
        logger.info("voice input unavailable: %s", asr.unavailable_reason() or "no microphone")
    session_view = SessionView(
        workflow,
        skip_reason=controller.skip_reason if controller is not None else None,
        voice=voice,
    )
    view: QWidget = session_view
    if controller is not None:
        view = AssistantView(controller, view)
    window = Dashboard(
        settings.backend_url,
        session_view=view,
        banner=STUB_BANNER if use_stub else None,
    )


    def open_window() -> None:
        splash.close()
        window.show()
        logger.info("main window opened after %d ms", shown_for.elapsed())

    # The window opens only after the splash time and the spoken greeting.
    gate = StartupGate(open_window, {"splash", "greeting"} if greeting else {"splash"})
    if greeting:
        voice.finished.connect(lambda _result: gate.done("greeting"))
    QTimer.singleShot(max(0, MIN_VISIBLE_MS - shown_for.elapsed()), lambda: gate.done("splash"))
    QTimer.singleShot(MAX_WAIT_MS, gate.force)
    code = app.exec()

    if controller is not None:
        controller.close()
    server.should_exit = True
    thread.join(timeout=5)
    logger.info("application stopped")
    return code


if __name__ == "__main__":
    raise SystemExit(main())