"""Refusals are shown in French; fields left to the user are listed with a reason."""

import os
import re

import pytest

from app.automation.controller import skip_reason
from app.automation.errors import (
    AutomationError,
    BrowserDisconnectedError,
    BrowserNotStartedError,
    FieldChangedError,
    PageChangedError,
    PageNotAuthorizedError,
    UnsupportedPageError,
)
from app.automation.form_detector import (
    DetectedField,
    FieldConstraints,
    FieldLocator,
    FormDetection,
    Restriction,
    UnresolvedReason,
)
from app.automation.form_filler import fill_field, french_error
from app.automation.validator import FillRefused, validate_fill
from app.interface.session_view import SKIPPED_TITLE, UNLABELLED, skipped_text
from app.models.schemas import FieldType, FormField
from app.orchestrator.stubs import StubBlocks
from app.orchestrator.workflow import Workflow, describe_error
from app.services.session_manager import SessionManager

# Words that only exist in English ("page" is French too).
ENGLISH = re.compile(r"\b(the|refused|field|value|must|never|user|is|not)\b")


def detected(field_type=FieldType.TEXT, label="Label", options=None, values=None, **extra):
    return DetectedField(
        field=FormField(field_id="id:f", label=label, question=label, field_type=field_type, options=options),
        resolved=extra.pop("resolved", True),
        locator=extra.pop("locator", FieldLocator(strategy="css", value="#f")),
        option_values=values,
        **extra,
    )


def refusal(field, value, confirmed=True):
    with pytest.raises(FillRefused) as info:
        validate_fill(FormDetection(url="https://e.org/f", fields=[field]), "id:f", value, confirmed)
    return str(info.value)


REFUSALS = [
    (detected(), "x", False),
    (detected(restriction=Restriction.PASSWORD, field_type=FieldType.UNSUPPORTED), "x", True),
    (detected(restriction=Restriction.LEGAL_AGREEMENT, field_type=FieldType.CHECKBOX), "oui", True),
    (detected(restriction=Restriction.AUTHENTICATION, field_type=FieldType.UNSUPPORTED), "1", True),
    (detected(resolved=False, unresolved_reason=UnresolvedReason.NO_LABEL), "x", True),
    (detected(disabled=True), "x", True),
    (detected(field_type=FieldType.DATE), "17/05/1990", True),
    (detected(field_type=FieldType.DATE), "2023-02-30", True),
    (detected(field_type=FieldType.EMAIL), "ana", True),
    (detected(field_type=FieldType.TEL), "appelle-moi", True),
    (detected(field_type=FieldType.NUMBER), "douze", True),
    (detected(constraints=FieldConstraints(max_length=2)), "abc", True),
    (detected(field_type=FieldType.SELECT, options=["Haïti"], values=["HT"]), "Mexique", True),
    (detected(field_type=FieldType.CHECKBOX), "peut-être", True),
    (detected(), "   ", True),
]


@pytest.mark.parametrize(("field", "value", "confirmed"), REFUSALS)
def test_refusals_are_in_french(field, value, confirmed):
    message = refusal(field, value, confirmed)
    assert message.startswith("refusé : ")
    assert not ENGLISH.search(message.replace("confirmed=True", "")), message


def test_contract_wording_still_mentions_confirmed():
    assert "confirmed" in fill_field("id:f", "x", False).error


@pytest.mark.parametrize(
    ("exc", "words"),
    [
        (BrowserNotStartedError("x"), "aucun formulaire n'est ouvert"),
        (BrowserDisconnectedError("x"), "navigateur est fermé"),
        (PageNotAuthorizedError("x"), "pas autorisée"),
        (PageChangedError("x"), "a changé depuis son autorisation"),
        (UnsupportedPageError("x"), "pas prise en charge"),
        (AutomationError("the browser did not answer in time"), "réessayez"),
    ],
)
def test_browser_errors_are_translated(exc, words):
    assert words in french_error(exc)
    assert "x" != french_error(exc)


def test_filler_field_changed_messages_are_already_french():
    assert french_error(FieldChangedError("le champ a changé")) == "le champ a changé"


def test_workflow_shows_the_validator_reason_once():
    message = describe_error("preview", FillRefused("refusé : une date s'écrit AAAA-MM-JJ"))
    assert message == "Contrôle de sécurité : une date s'écrit AAAA-MM-JJ."


# -- fields left to the user ---------------------------------------------------------------


@pytest.mark.parametrize(
    ("field", "reason"),
    [
        (detected(restriction=Restriction.PASSWORD, field_type=FieldType.UNSUPPORTED), "mot de passe"),
        (detected(restriction=Restriction.FILE_UPLOAD, field_type=FieldType.UNSUPPORTED), "fichier à téléverser"),
        (detected(restriction=Restriction.PAYMENT, field_type=FieldType.UNSUPPORTED), "paiement ou données bancaires"),
        (detected(restriction=Restriction.CAPTCHA, field_type=FieldType.UNSUPPORTED), "CAPTCHA"),
        (detected(restriction=Restriction.AUTHENTICATION, field_type=FieldType.UNSUPPORTED), "code de vérification"),
        (detected(restriction=Restriction.LEGAL_AGREEMENT), "conditions, déclaration ou signature"),
        (detected(resolved=False, unresolved_reason=UnresolvedReason.NO_LABEL), "champ non identifié de façon fiable"),
        (detected(disabled=True), "champ désactivé"),
        (detected(readonly=True), "champ en lecture seule"),
        (detected(field_type=FieldType.UNSUPPORTED), "type de champ non pris en charge"),
    ],
)
def test_skip_reasons(field, reason):
    assert skip_reason(field) == reason


def test_skipped_text_lists_each_field_with_its_reason():
    fields = [
        FormField(field_id="id:pw", label="Create a password", question="Create a password", field_type="unsupported"),
        FormField(field_id="unresolved:1", field_type="unsupported"),
    ]
    reasons = {"id:pw": "mot de passe"}
    assert skipped_text(fields, reasons.get) == (
        f"{SKIPPED_TITLE}\n• Create a password — mot de passe\n• {UNLABELLED}"
    )
    assert skipped_text([], reasons.get) == ""


def test_workflow_keeps_the_skipped_fields():
    wf = Workflow(StubBlocks().blocks(), SessionManager().create())
    wf.observe(None)
    assert [f.field_id for f in wf.skipped_fields] == wf.skipped == ["password"]


def test_session_view_shows_the_skipped_fields():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    from app.interface.session_view import SessionView

    QApplication.instance() or QApplication([])
    wf = Workflow(StubBlocks().blocks(), SessionManager().create())
    view = SessionView(wf, skip_reason=lambda field_id: "mot de passe" if field_id == "password" else None)
    assert view.skipped_label.isHidden()
    wf.observe(None)
    view._render()
    assert not view.skipped_label.isHidden()
    assert view.skipped_label.text().startswith(SKIPPED_TITLE)
    assert "— mot de passe" in view.skipped_label.text()
    view.shutdown()
    view.deleteLater()
