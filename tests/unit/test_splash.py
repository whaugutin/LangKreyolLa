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


from app.interface.splash import StartupGate  # noqa: E402


def test_gate_waits_for_every_step_and_opens_once():
    opened = []
    gate = StartupGate(lambda: opened.append(1), {"splash", "greeting"})
    gate.done("splash")
    assert opened == []
    gate.done("greeting")
    gate.done("greeting")
    gate.force()
    assert opened == [1]


def test_gate_force_opens_when_the_voice_hangs():
    opened = []
    gate = StartupGate(lambda: opened.append(1), {"splash", "greeting"})
    gate.force()
    assert opened == [1] and gate.opened
