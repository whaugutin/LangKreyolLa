"""Main window: side panel (brand, progress, system state) and the work area.

HTTP calls run in a worker thread (QThreadPool); the UI thread only displays.
Layout and colors follow the "LangKreyolLa — maquette de l'interface" design
(see `theme.py`).
"""

import html

from PySide6.QtCore import QObject, QRunnable, Qt, QThreadPool, QTimer, Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from app.interface.theme import STYLE_SHEET, icon_pixmap, pad, set_tone
from app.services.backend_client import BackendStatus, fetch_status

STATE_CHECKING = "Backend : vérification…"
STATE_OFFLINE = "Backend : hors ligne"
MIC_OFF = "Micro : inactif"
MIC_ON = "Micro : ACTIF"
CAPTURE_OFF = "Capture d'écran : inactive"
CAPTURE_ON = "Capture d'écran : ACTIVE"
CLOUD_OFF = "Cloud : aucun envoi"
CLOUD_ON = "Cloud : traitement en cours (données envoyées)"

TAGLINE = "Speak Kreyòl. Let AI Handle the Interface."
PAGE_TITLE = "Session d'assistance"
PAGE_SUBTITLE = "Répondez en kreyòl. L'assistant lit le formulaire et le remplit après votre accord."


def cloud_ready(provider: str) -> str:
    """A cloud model is configured but idle: say where text will go."""
    return f"Cloud : {provider.capitalize()} (questions et réponses envoyées pour les expliquer)"


def cloud_on(provider: str | None) -> str:
    """A cloud call is running (or just finished)."""
    if not provider:
        return CLOUD_ON
    return f"Cloud : envoi en cours vers {provider.capitalize()} (données envoyées)"


def cloud_banner_html(provider: str) -> str:
    """Blue banner shown while a cloud model is configured (our own text only)."""
    name = html.escape(provider.capitalize())
    return (
        f"<b>Traitement cloud actif.</b> Vos questions et réponses sont envoyées à {name} "
        "pour être expliquées et traduites. N'utilisez que des données fictives en démonstration."
    )


def state_online(version: str | None) -> str:
    return f"Backend : en ligne (v{version})" if version else "Backend : en ligne"


class _TaskSignals(QObject):
    finished = Signal(object)


class _StatusTask(QRunnable):
    def __init__(self, base_url: str) -> None:
        super().__init__()
        self._base_url = base_url
        self.signals = _TaskSignals()

    def run(self) -> None:
        self.signals.finished.emit(fetch_status(self._base_url))


def _section_title(text: str) -> QLabel:
    label = QLabel(text.upper())
    label.setObjectName("sidebarTitle")
    return label


class Dashboard(QMainWindow):
    def __init__(
        self,
        base_url: str,
        poll_interval_ms: int = 2000,
        autostart: bool = True,
        session_view: QWidget | None = None,
        banner: str | None = None,
    ) -> None:
        super().__init__()
        self._base_url = base_url
        self._task: _StatusTask | None = None
        self._keep: _StatusTask | None = None
        self._session_view = session_view

        self.setWindowTitle("LangKreyolLa")
        self.setStyleSheet(STYLE_SHEET)
        self.setMinimumSize(720, 420 if session_view is None else 640)
        self.resize(1280, 860)

        # -- side panel ---------------------------------------------------------------
        sidebar = QFrame()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(284)
        side = QVBoxLayout(sidebar)
        side.setContentsMargins(22, 28, 22, 24)
        side.setSpacing(28)

        logo = QLabel()
        logo.setObjectName("logo")
        logo.setFixedSize(40, 40)
        logo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        logo.setPixmap(icon_pixmap("chat", "#FFFFFF", 22))
        title = QLabel("LangKreyolLa")
        title.setObjectName("brandTitle")
        tagline = QLabel(TAGLINE)
        tagline.setObjectName("brandTagline")
        tagline.setWordWrap(True)
        names = QVBoxLayout()
        names.setSpacing(2)
        names.addWidget(title)
        names.addWidget(tagline)
        brand = QHBoxLayout()
        brand.setSpacing(12)
        brand.addWidget(logo, 0, Qt.AlignmentFlag.AlignTop)
        brand.addLayout(names, 1)
        side.addLayout(brand)

        progress_box = QVBoxLayout()
        progress_box.setSpacing(12)
        progress_box.addWidget(_section_title("Progression"))
        progress = getattr(session_view, "progress_widget", None)
        if isinstance(progress, QWidget):
            progress_box.addWidget(progress)
        side.addLayout(progress_box)
        side.addStretch(1)

        self.state_label = QLabel(STATE_CHECKING)
        self.mic_label = QLabel(MIC_OFF)
        self.capture_label = QLabel(CAPTURE_OFF)
        self.cloud_label = QLabel(CLOUD_OFF)
        status_box = QVBoxLayout()
        status_box.setSpacing(9)
        status_box.addWidget(_section_title("État du système"))
        for label in (self.state_label, self.mic_label, self.capture_label, self.cloud_label):
            label.setObjectName("statusRow")
            label.setWordWrap(True)
            set_tone(label, "idle")
            status_box.addWidget(label)
        side.addLayout(status_box)

        # -- work area ----------------------------------------------------------------
        main = QWidget()
        main.setObjectName("main")
        work = QVBoxLayout(main)
        work.setContentsMargins(40, 32, 40, 40)
        work.setSpacing(18)
        page_title = QLabel(PAGE_TITLE)
        page_title.setObjectName("pageTitle")
        page_subtitle = QLabel(PAGE_SUBTITLE)
        page_subtitle.setObjectName("pageSubtitle")
        page_subtitle.setWordWrap(True)
        work.addWidget(page_title)
        work.addWidget(page_subtitle)
        if banner:
            self.banner_label = QLabel(banner)
            self.banner_label.setObjectName("stubBanner")
            pad(self.banner_label, 12, 8)
            self.banner_label.setWordWrap(True)
            work.addWidget(self.banner_label)
        self.cloud_banner = QLabel("")
        self.cloud_banner.setObjectName("cloudBanner")
        pad(self.cloud_banner, 16, 12)
        self.cloud_banner.setWordWrap(True)
        self.cloud_banner.setTextFormat(Qt.TextFormat.RichText)
        self.cloud_banner.setVisible(False)
        work.addWidget(self.cloud_banner)
        if session_view is not None:
            work.addWidget(session_view)
        work.addStretch(1)

        scroll = QScrollArea()
        scroll.setObjectName("mainScroll")
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidget(main)

        root = QWidget()
        root.setObjectName("root")
        row = QHBoxLayout(root)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        row.addWidget(sidebar)
        row.addWidget(scroll, 1)
        self.setCentralWidget(root)

        self._timer = QTimer(self)
        self._timer.setInterval(poll_interval_ms)
        self._timer.timeout.connect(self.refresh)
        if autostart:
            self._timer.start()
            QTimer.singleShot(0, self.refresh)

    def refresh(self) -> None:
        """Start one status check in a worker thread (skipped if one is running)."""
        if self._task is not None:
            return
        task = _StatusTask(self._base_url)
        task.setAutoDelete(False)
        task.signals.finished.connect(self._on_finished)
        self._task = task
        self._keep = task  # keep the runnable alive until the next check
        QThreadPool.globalInstance().start(task)

    def _on_finished(self, status: object) -> None:
        self._task = None
        if isinstance(status, BackendStatus):
            self.apply_status(status)

    def apply_status(self, status: BackendStatus) -> None:
        if status.online:
            self.state_label.setText(state_online(status.version))
            set_tone(self.state_label, "ok")
        else:
            self.state_label.setText(STATE_OFFLINE)
            set_tone(self.state_label, "error")
        self._set(self.mic_label, status.microphone_active, MIC_ON, MIC_OFF)
        self._set(
            self.capture_label, status.screen_capture_active, CAPTURE_ON, CAPTURE_OFF
        )
        idle = cloud_ready(status.cloud_provider) if status.cloud_provider else CLOUD_OFF
        self._set(
            self.cloud_label,
            status.cloud_processing_active,
            cloud_on(status.cloud_provider),
            idle,
        )
        if status.cloud_provider:
            self.cloud_banner.setText(cloud_banner_html(status.cloud_provider))
        # Banner hidden at the team's request; the sidebar "Cloud" line still tells the user.
        self.cloud_banner.setVisible(False)

    @staticmethod
    def _set(label: QLabel, active: bool, on: str, off: str) -> None:
        label.setText(on if active else off)
        set_tone(label, "active" if active else "idle")

    def closeEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        self._timer.stop()
        if self._session_view is not None:
            self._session_view.shutdown()
        QThreadPool.globalInstance().waitForDone(3000)
        super().closeEvent(event)
