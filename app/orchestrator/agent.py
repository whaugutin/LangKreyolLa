"""Entry point of the orchestration: creates one workflow per session."""

from app.orchestrator.workflow import Blocks, Workflow
from app.services.session_manager import SessionManager


class Agent:
    def __init__(self, blocks: Blocks, sessions: SessionManager | None = None) -> None:
        self._blocks = blocks
        self.sessions = sessions or SessionManager()

    def start(self, user_language: str = "ht") -> Workflow:
        state = self.sessions.create(user_language=user_language)
        return Workflow(self._blocks, state)

    def stop(self, workflow: Workflow) -> None:
        self.sessions.close(workflow.state.session_id)