"""Main window: backend state, privacy indicators and the session view.

HTTP calls run in a worker thread (QThreadPool); the UI thread only displays.
"""

from PySide6.QtCore import QObject, QRunnable, QThreadPool, QTimer, Signal
from PySide6.QtWidgets import QLabel, QMainWindow, QVBoxLayout, QWidget

from app.services.backend_client import BackendStatus, fetch_status

STATE_CHECKING = "Backend : vérification…"
STATE_OFFLINE = "Backend : hors ligne"
MIC_OFF = "Micro : inactif"
MIC_ON = "Micro : ACTIF"
CAPTURE_OFF = "Capture d'écran : inactive"
CAPTURE_ON = "Capture d'écran : ACTIVE"
CLOUD_OFF = "Cloud : aucun envoi"
CLOUD_ON = "Cloud : traitement en cours (données envoyées)"


def cloud_ready(provider: str) -> str:
    """A cloud model is configured but idle: say where text will go."""
    return f"Cloud : {provider.capitalize()} (questions et réponses envoyées pour les expliquer)"


def cloud_on(provider: str | None) -> str:
    """A cloud call is running (or just finished)."""
    if not provider:
        return CLOUD_ON
    return f"Cloud : envoi en cours vers {provider.capitalize()} (données envoyées)"

_ACTIVE_STYLE = "color: #b00020; font-weight: bold;"
_IDLE_STYLE = "color: #555555;"
_BANNER_STYLE = "background: #fff3cd; color: #664d03; padding: 6px;"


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
        self.setMinimumSize(440, 260 if session_view is None else 640)

        title = QLabel("LangKreyolLa")
        title.setStyleSheet("font-size: 22px; font-weight: bold;")
        self.state_label = QLabel(STATE_CHECKING)
        self.mic_label = QLabel(MIC_OFF)
        self.capture_label = QLabel(CAPTURE_OFF)
        self.cloud_label = QLabel(CLOUD_OFF)

        layout = QVBoxLayout()
        layout.addWidget(title)
        if banner:
            self.banner_label = QLabel(banner)
            self.banner_label.setStyleSheet(_BANNER_STYLE)
            self.banner_label.setWordWrap(True)
            layout.addWidget(self.banner_label)
        for widget in (
            self.state_label,
            self.mic_label,
            self.capture_label,
            self.cloud_label,
        ):
            layout.addWidget(widget)
        if session_view is not None:
            layout.addWidget(session_view)
        layout.addStretch()
        central = QWidget()
        central.setLayout(layout)
        self.setCentralWidget(central)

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
        else:
            self.state_label.setText(STATE_OFFLINE)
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

    @staticmethod
    def _set(label: QLabel, active: bool, on: str, off: str) -> None:
        label.setText(on if active else off)
        label.setStyleSheet(_ACTIVE_STYLE if active else _IDLE_STYLE)

    def closeEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        self._timer.stop()
        if self._session_view is not None:
            self._session_view.shutdown()
        QThreadPool.globalInstance().waitForDone(3000)
        super().closeEvent(event)