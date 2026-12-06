"""Stand-in blocks so the text journey is testable before Members 2 and 3 deliver.

These are STUBS: they never touch a browser and never call a model.
"""

from typing import Any

from app.models.schemas import (
    AutomationResult,
    FieldType,
    FormField,
    InterpretedResponse,
)
from app.orchestrator.workflow import Blocks


class StubBlocks:
    def __init__(self) -> None:
        self.filled: dict[str, str] = {}
        # (field_id, confirmed) for every fill_field call; no user values.
        self.fill_calls: list[tuple[str, bool]] = []

    def detect_fields(self, page: Any) -> list[FormField]:
        return [
            FormField(
                field_id="full_name",
                label="Nom complet",
                question="Quel est votre nom complet ?",
                field_type=FieldType.TEXT,
                required=True,
                form_language="fr",
            ),
            FormField(
                field_id="email",
                label="Courriel",
                question="Quelle est votre adresse courriel ?",
                field_type=FieldType.EMAIL,
                form_language="fr",
            ),
            FormField(
                field_id="country",
                label="Pays",
                question="Dans quel pays habitez-vous ?",
                field_type=FieldType.SELECT,
                options=["Haïti", "Canada", "États-Unis"],
                form_language="fr",
            ),
            FormField(
                field_id="password",
                label="Mot de passe",
                field_type=FieldType.UNSUPPORTED,
                form_language="fr",
            ),
        ]

    def explain(self, field: FormField) -> str:
        return f"[BOUCHON] Fòm nan mande : {field.question or field.label}"

    def interpret(self, field: FormField, response: str) -> InterpretedResponse:
        value = response.strip()
        if field.field_type is FieldType.SELECT and field.options and value not in field.options:
            return InterpretedResponse(
                field_id=field.field_id,
                original_response=response,
                clarification_required=True,
                clarification_question="Choisissez parmi : " + ", ".join(field.options),
            )
        return InterpretedResponse(
            field_id=field.field_id,
            original_response=response,
            normalized_value=value,
            target_language=field.form_language,
        )

    def fill_field(self, field_id: str, value: str, confirmed: bool) -> AutomationResult:
        self.fill_calls.append((field_id, confirmed))
        if confirmed is not True:
            return AutomationResult(
                field_id=field_id, success=False, error="Confirmation explicite requise."
            )
        self.filled[field_id] = value
        return AutomationResult(field_id=field_id, success=True, inserted_value=value)

    def blocks(self) -> Blocks:
        return Blocks(
            detect_fields=self.detect_fields,
            fill_field=self.fill_field,
            explain=self.explain,
            interpret=self.interpret,
        )