"""Form vocabulary in the prompts: a form field is "chan", not "jaden"."""

from app.models.schemas import FieldType, FormField
from app.intelligence.translator import build_explain_prompts, build_interpret_prompts

FIELD = FormField(field_id="f1", question="Remplissez ce champ", field_type=FieldType.TEXT, form_language="fr")


def test_both_prompts_carry_the_glossary():
    explain_system, _ = build_explain_prompts(FIELD)
    interpret_system, _ = build_interpret_prompts(FIELD, "Jak")
    for system in (explain_system, interpret_system):
        assert '"chan"' in system and 'never "jaden"' in system


def test_glossary_stays_outside_the_untrusted_block():
    _, user = build_explain_prompts(FIELD)
    assert "jaden" not in user
