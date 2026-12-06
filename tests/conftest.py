"""Shared test setup: ONE QApplication for the whole session.

Qt does not support destroying a QApplication and creating another one in the
same process, so it is created once here and kept alive until the end.
"""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication


@pytest.fixture(scope="session", autouse=True)
def _qt_application():
    app = QApplication.instance() or QApplication([])
    yield app