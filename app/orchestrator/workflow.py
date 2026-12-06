"""Orchestration of one form-filling session (Member 1).

Sequence: observe -> explain -> answer -> interpret -> propose -> CONFIRM
-> fill -> verify.

Safety rules enforced here:
- `confirmed=True` reaches `fill_field` only through `confirm(field_id)`, i.e.
  after an explicit user click on one specific field. There is no implicit
  or grouped confirmation.
- A failing block never corrupts the session: the error is returned as a
  message (block name and exception type only, never user content) and the
  session keeps its previous valid state.
- The form is never submitted: `Blocks` has no submit function.
- Every block output is validated before use.

Status meaning: EXPLAINING = explanation due, AWAITING_RESPONSE = waiting for
the user's answer, AWAITING_CONFIRMATION = a proposal waits for the user's click.

Contract point for the browser block: after a successful `fill_field`,
`inserted_value` must be the value read back from the page, equal to the value
passed in. Otherwise the orchestrator reports the field as not verified.
"""

import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from app.models.schemas import (
    AutomationResult,
    FieldType,
    FormField,
    InterpretedResponse,
    SessionState,
    SessionStatus,
)

logger = logging.getLogger("langkreyolla.workflow")


def install_cloud_tracking() -> str | None:
    """Wrap the configured language model so its cloud calls are reported.

    Returns the cloud provider's name, or None when no model is configured
    (explain/interpret then report it) or the model is local.
    """
    from app.intelligence import form_interpreter
    from app.intelligence.providers import LanguageModelUnavailableError
    from app.services.cloud_activity import TrackedLanguageModel, cloud_activity

    try:
        provider = form_interpreter.get_provider()
    except LanguageModelUnavailableError:
        provider = None
    if provider is not None and not isinstance(provider, TrackedLanguageModel):
        provider = TrackedLanguageModel(provider)
        form_interpreter.set_provider(provider)
    name = provider.name if provider is not None and provider.is_cloud else None
    cloud_activity.set_configured(name)
    logger.info("cloud tracking installed: provider=%s", name or "none")
    return name


@dataclass(frozen=True)
class Blocks:
    """The four contract functions, injected so tests can use stubs."""

    detect_fields: Callable[[Any], list[FormField]]
    fill_field: Callable[[str, str, bool], AutomationResult]
    explain: Callable[[FormField], str]
    interpret: Callable[[FormField, str], InterpretedResponse]
    # Optional: (field_id, value) -> the exact value the browser will insert
    # (e.g. "haiti" -> option "Haiti"). Raises if the value cannot be used.
    # The proposal shows that value, so what the user confirms is what is
    # filled and read back.
    preview: Callable[[str, str], str] | None = None

    @classmethod
    def real(cls) -> "Blocks":
        """The real blocks of Members 2 and 3.

        The language model is wrapped so that every real cloud call turns on
        the cloud indicator of /status (CLAUDE.md section 8).
        """
        from app.automation.form_detector import detect_fields
        from app.automation.form_filler import fill_field
        from app.intelligence.form_interpreter import explain, interpret

        install_cloud_tracking()
        return cls(
            detect_fields=detect_fields,
            fill_field=fill_field,
            explain=explain,
            interpret=interpret,
        )


@dataclass(frozen=True)
class Proposal:
    """What the confirmation screen shows for one field."""

    field_id: str
    field_label: str | None
    original_question: str | None
    explanation: str | None
    user_answer: str = field(repr=False)
    proposed_value: str = field(repr=False)


@dataclass(frozen=True)
class StepResult:
    """Outcome of one step.

    `message` never contains user values. It may quote the form's own
    question (page text), so the interface must display it as plain text.
    """

    ok: bool
    message: str | None = None
    proposal: Proposal | None = None
    clarification: str | None = None


def _invalid(block: str) -> str:
    return f"Le bloc « {block} » a renvoyé un résultat invalide."


def describe_error(block: str, exc: Exception) -> str:
    """A clear French message for a block failure, never quoting user content.

    Known failures of the language model and the browser get an explanation
    and what to do; anything else keeps the block name and exception type.
    """
    from app.automation.errors import (
        AutomationError,
        BrowserDisconnectedError,
        BrowserNotStartedError,
        FieldChangedError,
        PageChangedError,
        PageNotAuthorizedError,
        UnsupportedPageError,
    )
    from app.intelligence.providers import (
        LanguageModelError,
        LanguageModelRateLimitError,
        LanguageModelResponseError,
        LanguageModelTimeoutError,
        LanguageModelUnavailableError,
    )

    known: list[tuple[type[Exception], str]] = [
        (
            LanguageModelRateLimitError,
            "Le modèle de langue a atteint sa limite d'utilisation. Attendez une minute, puis réessayez.",
        ),
        (
            LanguageModelUnavailableError,
            "Le modèle de langue est injoignable : clé absente ou refusée dans .env, "
            "ou pas de connexion Internet.",
        ),
        (LanguageModelTimeoutError, "Le modèle de langue n'a pas répondu à temps. Réessayez."),
        (LanguageModelResponseError, "Le modèle de langue a renvoyé une réponse inutilisable. Réessayez."),
        (LanguageModelError, "Le modèle de langue a échoué. Réessayez."),
        (
            BrowserNotStartedError,
            "Aucun formulaire n'est ouvert. Ouvrez-le dans le panneau « Formulaire », puis autorisez-le.",
        ),
        (BrowserDisconnectedError, "Le navigateur est fermé ou déconnecté. Rouvrez le formulaire."),
        (PageNotAuthorizedError, "La page n'est pas autorisée. Ouvrez le formulaire et autorisez-le."),
        (
            PageChangedError,
            "La page a changé depuis son autorisation. Autorisez-la de nouveau, puis relancez l'analyse.",
        ),
        (
            UnsupportedPageError,
            "Cette page n'est pas prise en charge : ouvrez une page web (http, https) ou un fichier HTML.",
        ),
        (FieldChangedError, "Le champ a changé sur la page. Relancez l'analyse du formulaire."),
        (AutomationError, "Le navigateur a signalé une erreur. Relancez l'analyse du formulaire."),
    ]
    from app.automation.validator import FillRefused

    if isinstance(exc, FillRefused):
        # The validator's reason never quotes the value (it is safe to show).
        reason = str(exc).removeprefix("refusé : ")
        return f"Contrôle de sécurité : {reason}."
    for kinds, message in known:
        if isinstance(exc, kinds):
            return message
    return f"Le bloc « {block} » a échoué ({type(exc).__name__})."


def _quote(field: FormField) -> str:
    """The question as written on the form (page text, never user content)."""
    return field.question or field.label or field.field_id


class Workflow:
    def __init__(self, blocks: Blocks, state: SessionState) -> None:
        self._blocks = blocks
        self.state = state
        self.fields: list[FormField] = []
        self.skipped: list[str] = []
        # Fields left to the user (shown in the interface), in form order.
        self.skipped_fields: list[FormField] = []
        self.filled: set[str] = set()
        self.explanation: str | None = None
        self._proposals: dict[str, Proposal] = {}
        self._index = 0

    # -- helpers ---------------------------------------------------------

    @property
    def current_field(self) -> FormField | None:
        return self.fields[self._index] if self._index < len(self.fields) else None

    @property
    def pending_proposal(self) -> Proposal | None:
        current = self.current_field
        return self._proposals.get(current.field_id) if current else None

    def _run(
        self, block: str, function: Callable[..., Any], *args: Any
    ) -> tuple[Any, str | None]:
        try:
            return function(*args), None
        except NotImplementedError:
            return None, f"Le bloc « {block} » n'est pas encore livré."
        except Exception as exc:  # noqa: BLE001 - a block must never crash the session
            logger.warning("block %s failed: %s", block, type(exc).__name__)
            return None, describe_error(block, exc)

    def _advance(self) -> None:
        self._index += 1
        self.explanation = None
        following = self.current_field
        self.state.current_question = following
        self.state.current_status = (
            SessionStatus.EXPLAINING if following else SessionStatus.COMPLETED
        )

    # -- steps -----------------------------------------------------------

    def observe(self, page: Any) -> StepResult:
        """Detect the fields of the page. Unsupported fields are skipped."""
        previous = self.state.current_status
        self.state.current_status = SessionStatus.OBSERVING
        detected, error = self._run("detect_fields", self._blocks.detect_fields, page)
        if error is None and (
            not isinstance(detected, list)
            or not all(isinstance(item, FormField) for item in detected)
        ):
            error = _invalid("detect_fields")
        if error is not None:
            self.state.current_status = previous
            return StepResult(False, f"Analyse du formulaire impossible. {error}")

        self.fields = [f for f in detected if f.field_type is not FieldType.UNSUPPORTED]
        self.skipped_fields = [f for f in detected if f.field_type is FieldType.UNSUPPORTED]
        self.skipped = [f.field_id for f in self.skipped_fields]
        self.filled.clear()
        self._proposals.clear()
        self.explanation = None
        self._index = 0
        self.state.collected_responses.clear()
        if self.state.form_language is None:
            self.state.form_language = next(
                (f.form_language for f in detected if f.form_language), None
            )
        self.state.current_question = self.current_field
        if not self.fields:
            self.state.current_status = SessionStatus.IDLE
            return StepResult(False, "Aucun champ pris en charge n'a été détecté.")
        self.state.current_status = SessionStatus.EXPLAINING
        return StepResult(True)

    def explain_current(self) -> StepResult:
        current = self.current_field
        if current is None:
            return StepResult(False, "Aucune question en cours.")
        text, error = self._run("explain", self._blocks.explain, current)
        if error is None and (not isinstance(text, str) or not text.strip()):
            error = _invalid("explain")
        if error is not None:
            # The user can still answer the original question.
            self.explanation = None
            self.state.current_status = SessionStatus.AWAITING_RESPONSE
            return StepResult(
                False,
                f"Explication indisponible. {error}\n"
                f"Question d'origine : « {_quote(current)} ». Vous pouvez y répondre directement.",
            )
        self.explanation = text
        self.state.current_status = SessionStatus.AWAITING_RESPONSE
        return StepResult(True, text)

    def submit_answer(self, text: str) -> StepResult:
        """Interpret the user's answer and build a proposal (nothing is filled)."""
        current = self.current_field
        if current is None:
            return StepResult(False, "Aucune question en cours.")
        if self.state.current_status not in (
            SessionStatus.EXPLAINING,
            SessionStatus.AWAITING_RESPONSE,
        ):
            return StepResult(False, "Aucune réponse n'est attendue pour le moment.")
        if not text.strip():
            return StepResult(False, "La réponse est vide.")

        result, error = self._run("interpret", self._blocks.interpret, current, text)
        if error is None and (
            not isinstance(result, InterpretedResponse)
            or result.field_id != current.field_id
        ):
            error = _invalid("interpret")
        if error is not None:
            return StepResult(
                False,
                f"Votre réponse n'a pas pu être interprétée. {error}\n"
                f"Question : « {_quote(current)} ». Réessayez, ou passez ce champ.",
            )

        if result.clarification_required or result.normalized_value is None:
            self.state.current_status = SessionStatus.AWAITING_RESPONSE
            return StepResult(
                True,
                clarification=result.clarification_question
                or "Pouvez-vous préciser votre réponse ?",
            )

        value = result.normalized_value
        if self._blocks.preview is not None:
            checked, error = self._run("preview", self._blocks.preview, current.field_id, value)
            if error is None and (not isinstance(checked, str) or not checked):
                error = _invalid("preview")
            if error is not None:
                self.state.current_status = SessionStatus.AWAITING_RESPONSE
                return StepResult(
                    False,
                    f"Cette réponse ne peut pas être utilisée pour ce champ. {error}\n"
                    f"Question : « {_quote(current)} ». Réessayez, ou passez ce champ.",
                )
            value = checked

        self.state.collected_responses[current.field_id] = result
        proposal = Proposal(
            field_id=current.field_id,
            field_label=current.label,
            original_question=current.question,
            explanation=self.explanation,
            user_answer=text,
            proposed_value=value,
        )
        self._proposals[current.field_id] = proposal
        self.state.current_status = SessionStatus.AWAITING_CONFIRMATION
        return StepResult(True, proposal=proposal)

    def confirm(self, field_id: str) -> StepResult:
        """The ONLY place where confirmed=True is sent to fill_field."""
        proposal = self._proposals.get(field_id)
        current = self.current_field
        if (
            proposal is None
            or current is None
            or current.field_id != field_id
            or self.state.current_status is not SessionStatus.AWAITING_CONFIRMATION
        ):
            return StepResult(False, "Aucune proposition à confirmer pour ce champ.")

        self.state.current_status = SessionStatus.FILLING
        outcome, problem = self._run(
            "fill_field", self._blocks.fill_field, field_id, proposal.proposed_value, True
        )
        if problem is not None:
            problem = f"Remplissage impossible. {problem}"
        else:
            problem = self._check_outcome(outcome, proposal)
        if problem is not None:
            self.state.current_status = SessionStatus.AWAITING_CONFIRMATION
            return StepResult(False, problem, proposal=proposal)

        self.filled.add(field_id)
        self._proposals.pop(field_id, None)
        self._advance()
        return StepResult(True)

    @staticmethod
    def _check_outcome(outcome: Any, proposal: Proposal) -> str | None:
        if not isinstance(outcome, AutomationResult) or outcome.field_id != proposal.field_id:
            return _invalid("fill_field")
        if not outcome.success:
            return f"Le remplissage a échoué : {outcome.error}"
        if outcome.inserted_value is None:
            return "La valeur n'a pas pu être vérifiée dans le champ."
        if outcome.inserted_value != proposal.proposed_value:
            return "La valeur lue dans le champ ne correspond pas à la valeur proposée."
        return None

    def reject(self, field_id: str) -> StepResult:
        """The user refuses the proposal: back to waiting for an answer."""
        if (
            field_id not in self._proposals
            or self.state.current_status is not SessionStatus.AWAITING_CONFIRMATION
        ):
            return StepResult(False, "Aucune proposition à refuser pour ce champ.")
        self._proposals.pop(field_id, None)
        self.state.collected_responses.pop(field_id, None)
        self.state.current_status = SessionStatus.AWAITING_RESPONSE
        return StepResult(True)

    def skip_current(self) -> StepResult:
        """Leave the current field empty and move on."""
        current = self.current_field
        if current is None:
            return StepResult(False, "Aucune question en cours.")
        self._proposals.pop(current.field_id, None)
        self.state.collected_responses.pop(current.field_id, None)
        self._advance()
        return StepResult(True)