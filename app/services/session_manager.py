"""In-memory store of assistance sessions (single local user, no persistence)."""

import threading
import uuid

from app.models.schemas import SessionState


class SessionManager:
    def __init__(self) -> None:
        self._sessions: dict[str, SessionState] = {}
        self._lock = threading.Lock()

    def create(
        self, user_language: str = "ht", form_language: str | None = None
    ) -> SessionState:
        state = SessionState(
            session_id=uuid.uuid4().hex,
            user_language=user_language,
            form_language=form_language,
        )
        with self._lock:
            self._sessions[state.session_id] = state
        return state

    def get(self, session_id: str) -> SessionState | None:
        with self._lock:
            return self._sessions.get(session_id)

    def close(self, session_id: str) -> None:
        """Forget a session and everything collected in it."""
        with self._lock:
            self._sessions.pop(session_id, None)

    def __len__(self) -> int:
        with self._lock:
            return len(self._sessions)