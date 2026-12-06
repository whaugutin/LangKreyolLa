"""Splash screen shown while LangKreyolLa starts."""

from PySide6.QtCore import QRect, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPixmap
from PySide6.QtWidgets import QSplashScreen

from app.interface.theme import ACCENT, SIDEBAR, SIDEBAR_TEXT

TITLE = "LangKreyolLa"
GREETING = "Bonjou, byenvini chè itilizatè"
SLOGAN = "Speak Kreyòl. Let AI Handle the Interface."
LOADING = "Chajman…"
MIN_VISIBLE_MS = 1500

WIDTH, HEIGHT = 560, 320


def _font(size: int, bold: bool = False) -> QFont:
    font = QFont("Segoe UI", size)
    font.setBold(bold)
    return font


def build_splash() -> QSplashScreen:
    """Return a splash screen with the app name and a Kreyòl greeting."""
    pixmap = QPixmap(WIDTH, HEIGHT)
    pixmap.fill(QColor(SIDEBAR))
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)
    painter.fillRect(QRect(0, HEIGHT - 6, WIDTH, 6), QColor(ACCENT))
    painter.setPen(QColor("#FFFFFF"))
    painter.setFont(_font(34, bold=True))
    painter.drawText(QRect(0, 70, WIDTH, 60), Qt.AlignmentFlag.AlignCenter, TITLE)
    painter.setFont(_font(16))
    painter.drawText(QRect(0, 140, WIDTH, 40), Qt.AlignmentFlag.AlignCenter, GREETING)
    painter.setPen(QColor(SIDEBAR_TEXT))
    painter.setFont(_font(10))
    painter.drawText(QRect(0, 190, WIDTH, 30), Qt.AlignmentFlag.AlignCenter, SLOGAN)
    painter.drawText(QRect(0, 260, WIDTH, 30), Qt.AlignmentFlag.AlignCenter, LOADING)
    painter.end()
    splash = QSplashScreen(pixmap, Qt.WindowType.WindowStaysOnTopHint)
    splash.setAccessibleName(f"{TITLE} — {GREETING}")
    return splash
