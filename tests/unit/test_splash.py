"""Startup splash screen."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from app.interface.splash import GREETING, TITLE, build_splash


def test_splash_has_name_and_greeting():
    app = QApplication.instance() or QApplication([])
    splash = build_splash()
    assert GREETING == "Bonjou, byenvini chè itilizatè"
    assert TITLE in splash.accessibleName() and GREETING in splash.accessibleName()
    assert not splash.pixmap().isNull()
    splash.close()
    app.processEvents()
