"""Explanation and interpretation of answers (Member 3)."""

from app.models.schemas import FormField, InterpretedResponse


def explain(field: FormField) -> str:
    """Return an explanation of the question in Haitian Creole."""
    raise NotImplementedError("Member 3: implement explain")


def interpret(field: FormField, response: str) -> InterpretedResponse:
    """Interpret the user's answer for `field`. Ask for clarification if unsure."""
    raise NotImplementedError("Member 3: implement interpret")