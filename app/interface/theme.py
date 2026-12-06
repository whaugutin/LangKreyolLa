"""Visual theme of the desktop window (colors, Qt style sheet, icons).

Follows the "LangKreyolLa — maquette de l'interface" design: a navy side
panel, a light work area, white cards, one blue accent. Fonts: Segoe UI,
the Windows system font (the mock-up's Inter / Space Grotesk are not
installed on the demo machine).

Widgets get their look from their `objectName` and from the dynamic
property `tone` (see `set_tone`), never from inline colors.
"""

from __future__ import annotations

from PySide6.QtCore import QByteArray, Qt
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtWidgets import QWidget

# -- palette ---------------------------------------------------------------------

INK = "#0F172A"
MUTED = "#556078"
BACKGROUND = "#F4F6FB"
CARD = "#FFFFFF"
BORDER = "#E3E7F0"
CONTROL_BORDER = "#D3D9E8"
INPUT_BORDER = "#C3CBDD"
ACCENT = "#1D4ED8"
ACCENT_DARK = "#1E40AF"
ACCENT_SOFT = "#F4F7FF"
SIDEBAR = "#0B1F4B"
SIDEBAR_MUTED = "#B6C2E2"
SIDEBAR_TEXT = "#C9D3EE"
SUCCESS = "#15803D"
SUCCESS_SOFT = "#E7F6EC"
SUCCESS_BORDER = "#BFE3CB"
WARN_TEXT = "#5C3300"
WARN_SOFT = "#FFF7E6"
WARN_BORDER = "#F3DDA6"
ERROR = "#B00020"
ERROR_SOFT = "#FDECEE"
INFO_TEXT = "#1E3A8A"
INFO_SOFT = "#EEF3FF"
INFO_BORDER = "#CBD9FB"

# Progress dots in the side panel.
DOT_DONE = "#4ADE80"
DOT_CURRENT = "#6EA0FF"
DOT_TODO = "#5B6C95"

FONT = "'Segoe UI', 'Segoe UI Variable Text', Arial, sans-serif"
DISPLAY_FONT = "'Segoe UI Variable Display', 'Segoe UI Semibold', 'Segoe UI', Arial, sans-serif"

STYLE_SHEET = f"""
QWidget {{ font-family: {FONT}; font-size: 14px; color: {INK}; }}
QMainWindow, #root, #main, #mainScroll, #mainScroll > QWidget > QWidget {{ background: {BACKGROUND}; }}
QScrollArea {{ border: none; }}

/* -- side panel ------------------------------------------------------------- */
#sidebar {{ background: {SIDEBAR}; }}
#sidebar QLabel {{ color: {SIDEBAR_TEXT}; background: transparent; }}
#sidebar #logo {{ background: {ACCENT}; border-radius: 12px; }}
#brandTitle {{ color: #FFFFFF; font-family: {DISPLAY_FONT}; font-size: 19px; font-weight: 700; }}
#brandTagline {{ color: {SIDEBAR_MUTED}; font-size: 12px; }}
#sidebarTitle {{ color: {SIDEBAR_MUTED}; font-size: 11px; font-weight: 600; letter-spacing: 1px; }}
#progressRow {{ border-radius: 10px; background: transparent; }}
#progressRow[current="true"] {{ background: rgba(255, 255, 255, 0.10); }}
#progressName {{ color: #FFFFFF; font-size: 14px; }}
#progressStatus {{ color: {SIDEBAR_TEXT}; font-size: 12px; }}
#progressEmpty {{ color: {SIDEBAR_MUTED}; font-size: 13px; }}
#statusRow {{ font-size: 13px; color: {SIDEBAR_TEXT}; }}
#statusRow[tone="ok"] {{ color: #7EE0A2; }}
#statusRow[tone="active"] {{ color: #FFD58A; font-weight: 600; }}
#statusRow[tone="error"] {{ color: #FCA5A5; font-weight: 600; }}

/* -- work area -------------------------------------------------------------- */
#pageTitle {{ font-family: {DISPLAY_FONT}; font-size: 28px; font-weight: 600; }}
#pageSubtitle {{ color: {MUTED}; font-size: 14px; }}
#stubBanner {{ background: {WARN_SOFT}; color: {WARN_TEXT}; border: 1px solid {WARN_BORDER};
               border-radius: 10px; font-weight: 600; }}
#cloudBanner {{ background: {INFO_SOFT}; color: {INFO_TEXT}; border: 1px solid {INFO_BORDER};
                border-radius: 12px; font-size: 13px; }}

#card, #formCard {{ background: {CARD}; border: 1px solid {BORDER}; border-radius: 16px; }}
#confirmCard {{ background: {CARD}; border: 2px solid {ACCENT}; border-radius: 16px; }}
#eyebrow {{ color: {ACCENT}; font-size: 12px; font-weight: 700; letter-spacing: 1px; }}
#chip {{ color: {MUTED}; background: #F1F4FA; border-radius: 10px; padding: 4px 10px; font-size: 12px; }}
#cardTitle {{ font-family: {DISPLAY_FONT}; font-size: 24px; font-weight: 600; }}
#muted {{ color: {MUTED}; font-size: 14px; }}
#fieldLabel {{ font-size: 13px; font-weight: 600; }}
#explainBox {{ background: {ACCENT_SOFT}; border-radius: 12px; }}
#explainTitle {{ color: {ACCENT}; font-size: 12px; font-weight: 600; }}
#explainText {{ font-size: 17px; }}

#message {{ border-radius: 10px; font-size: 13px; }}
#message[tone="error"] {{ background: {ERROR_SOFT}; color: {ERROR}; }}
#message[tone="info"] {{ background: {INFO_SOFT}; color: {INFO_TEXT}; }}
#message[tone="success"] {{ background: {SUCCESS_SOFT}; color: {SUCCESS}; border: 1px solid {SUCCESS_BORDER}; }}

#skippedBox {{ background: {WARN_SOFT}; color: {WARN_TEXT}; border: 1px solid {WARN_BORDER};
               border-radius: 14px; font-size: 14px; }}

#dt {{ background: #F7F8FC; border: none; border-bottom: 1px solid {BORDER}; }}
#dd {{ background: {CARD}; border: none; border-bottom: 1px solid {BORDER}; }}
#dtText {{ color: {MUTED}; background: transparent; }}
#ddText {{ background: transparent; }}
#ddStrongText {{ background: transparent; color: {ACCENT}; font-size: 16px; font-weight: 700; }}
#detailTable {{ border: 1px solid {BORDER}; border-radius: 12px; background: {CARD}; }}

#statusPill {{ border-radius: 14px; padding: 7px 14px; font-size: 13px; font-weight: 600; }}
#statusPill[tone="ok"] {{ background: {SUCCESS_SOFT}; color: {SUCCESS}; }}
#statusPill[tone="warn"] {{ background: {ERROR_SOFT}; color: {ERROR}; }}
#statusPill[tone="neutral"] {{ background: #F1F4FA; color: {MUTED}; }}

/* -- controls --------------------------------------------------------------- */
QPushButton {{ min-height: 44px; padding: 0 18px; border-radius: 10px; font-size: 14px; font-weight: 500;
               background: {CARD}; color: {INK}; border: 1px solid {CONTROL_BORDER}; }}
QPushButton:hover {{ background: #F7F8FC; }}
QPushButton:focus {{ border: 2px solid {ACCENT}; }}
QPushButton:disabled {{ color: #9AA3B5; background: #F4F6FB; border-color: {BORDER}; }}
QPushButton[primary="true"] {{ background: {ACCENT}; color: #FFFFFF; border: none; font-weight: 600; padding: 0 24px; }}
QPushButton[primary="true"]:hover {{ background: {ACCENT_DARK}; }}
QPushButton[primary="true"]:focus {{ border: 2px solid {INK}; }}
QPushButton[primary="true"]:disabled {{ background: #A9BCEB; color: #FFFFFF; }}
QPushButton#iconButton {{ min-width: 44px; max-width: 44px; padding: 0; }}

QLineEdit, QComboBox {{ min-height: 44px; border: 1px solid {INPUT_BORDER}; border-radius: 10px;
                         padding: 0 12px; background: {CARD}; font-size: 15px; }}
QLineEdit:focus, QComboBox:focus {{ border: 2px solid {ACCENT}; }}
QLineEdit:disabled, QComboBox:disabled {{ background: #F4F6FB; color: #7A859B; }}
QComboBox::drop-down {{ border: none; width: 28px; }}
QToolTip {{ background: {INK}; color: #FFFFFF; border: none; padding: 6px 8px; }}
"""

# -- icons (inline stroke SVG, recolored per use) ------------------------------------

_ICONS = {
    "chat": '<path d="M21 12a8 8 0 0 1-11.6 7.1L4 20l1-4.6A8 8 0 1 1 21 12z"/><path d="M9 11h6M9 14h4"/>',
    "speaker": '<path d="M11 5 6 9H3v6h3l5 4z"/><path d="M15.5 8.5a5 5 0 0 1 0 7M18.5 5.5a9 9 0 0 1 0 13"/>',
    "mic": '<rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5 11a7 7 0 0 0 14 0M12 18v3"/>',
    "check": '<path d="M20 6 9 17l-5-5"/>',
    "lock": '<rect x="5" y="11" width="14" height="9" rx="2"/><path d="M8 11V8a4 4 0 0 1 8 0v3"/>',
    "cloud": '<path d="M17.5 19a4.5 4.5 0 1 0-1.4-8.8A6 6 0 1 0 5 14.5 4.5 4.5 0 0 0 6.5 19z"/>',
    "globe": '<circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3a14 14 0 0 1 0 18M12 3a14 14 0 0 0 0 18"/>',
}


def icon_pixmap(name: str, color: str = INK, size: int = 20) -> QPixmap:
    """A crisp pixmap of one of the stroke icons above."""
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size}" viewBox="0 0 24 24" '
        f'fill="none" stroke="{color}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">'
        f"{_ICONS[name]}</svg>"
    )
    pixmap = QPixmap()
    pixmap.loadFromData(QByteArray(svg.encode("utf-8")), "SVG")
    return pixmap


def icon(name: str, color: str = INK, size: int = 20) -> QIcon:
    return QIcon(icon_pixmap(name, color, size))


def set_tone(widget: QWidget, tone: str) -> None:
    """Switch a widget's `tone` property and re-apply the style sheet."""
    if widget.property("tone") == tone:
        return
    widget.setProperty("tone", tone)
    widget.style().unpolish(widget)
    widget.style().polish(widget)


def set_flag(widget: QWidget, name: str, value: bool) -> None:
    """Set a boolean dynamic property used by the style sheet (e.g. `current`)."""
    if widget.property(name) == value:
        return
    widget.setProperty(name, value)
    widget.style().unpolish(widget)
    widget.style().polish(widget)


def pad(label: QWidget, horizontal: int = 16, vertical: int = 12) -> QWidget:
    """Inner spacing for a wrapped label (Qt sizes these right only with margins)."""
    label.setContentsMargins(horizontal, vertical, horizontal, vertical)
    return label


def primary(button: QWidget) -> QWidget:
    """Mark a button as the main action of its area."""
    button.setProperty("primary", True)
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    return button
