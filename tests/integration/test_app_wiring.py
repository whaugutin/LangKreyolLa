"""The real workflow wired to the browser (headless Chromium, fake language blocks)."""

import os
from pathlib import Path

import pytest

from app.automation.controller import BrowserController
from app.automation.errors import BrowserNotStartedError
from app.automation.form_filler import fill_field
from app.models.schemas import FieldType, InterpretedResponse, SessionStatus
from app.orchestrator.workflow import Blocks, Workflow
from app.services.session_manager import SessionManager

FORMS_DIR = Path(__file__).resolve().parents[1] / "fixtures" / "forms"

# What a user would answer (already normalized by Member 3's block).
ANSWERS = {
    "id:full_name": "Ana Pierre",
    "id:email": "ana.pierre@example.org",
    "id:birth_date": "1990-05-17",
    "name:phone": "+509 3712 3456",
    "id:country": "haiti",
    "name:employment": "student",
    "name:languages": "French; English",
    "id:occupation": "Computer science student",
    "id:newsletter": "wi",
}
# What the browser block will really insert, shown for confirmation.
EXPECTED_PROPOSALS = {
    "id:country": "Haiti",
    "name:employment": "Student",
    "name:languages": '["French", "English"]',
    "id:newsletter": "checked",
}


def fake_interpret(field, response):
    return InterpretedResponse(
        field_id=field.field_id,
        original_response=response,
        normalized_value=response,
        target_language=field.form_language,
    )


@pytest.fixture
def controller(chromium):  # `chromium` skips the tests if the browser is missing
    ctrl = BrowserController(headless=True)
    yield ctrl
    ctrl.close()


def make_workflow(ctrl):
    blocks = Blocks(
        detect_fields=ctrl.detect_fields,
        fill_field=fill_field,
        explain=lambda field: f"Eksplikasyon: {field.question}",
        interpret=fake_interpret,
        preview=ctrl.preview,
    )
    return Workflow(blocks, SessionManager().create())


def page_js(ctrl, script):
    return ctrl._require().run_on_authorized_page(lambda page: page.evaluate(script))


def test_full_text_workflow_on_the_english_form(controller):
    controller.open(str(FORMS_DIR / "form_en.html"))
    controller.authorize()
    wf = make_workflow(controller)

    assert wf.observe(None).ok
    assert [f.field_id for f in wf.fields] == list(ANSWERS)
    # Restricted, disabled and unresolved fields are left to the user.
    assert set(wf.skipped) == {
        "id:account_password", "id:id_document", "id:reference_code", "unresolved:1", "id:accept_terms",
    }

    while wf.current_field is not None:
        field_id = wf.current_field.field_id
        assert wf.explain_current().ok
        step = wf.submit_answer(ANSWERS[field_id])
        assert step.ok, step.message
        assert step.proposal.proposed_value == EXPECTED_PROPOSALS.get(field_id, ANSWERS[field_id].strip())
        confirmed = wf.confirm(field_id)
        assert confirmed.ok, confirmed.message

    assert wf.state.current_status is SessionStatus.COMPLETED
    assert wf.filled == set(ANSWERS)
    values = page_js(controller, """() => ({
        name: document.getElementById('full_name').value,
        country: document.getElementById('country').value,
        employment: document.querySelector('[name=employment]:checked').value,
        languages: [...document.querySelectorAll('[name=languages]:checked')].map(e => e.value),
        newsletter: document.getElementById('newsletter').checked,
        terms: document.getElementById('accept_terms').checked,
        status: document.getElementById('status').textContent,
    })""")
    assert values == {
        "name": "Ana Pierre", "country": "HT", "employment": "student", "languages": ["fr", "en"],
        "newsletter": True, "terms": False, "status": "",
    }


def test_simple_form_is_fully_filled(controller):
    controller.open(str(FORMS_DIR / "form_simple.html"))
    controller.authorize()
    wf = make_workflow(controller)
    assert wf.observe(None).ok
    assert [(f.field_id, f.label, f.field_type.value, f.required) for f in wf.fields] == [
        ("id:nom", "Nom Complet", "text", True),
        ("id:telephone", "Téléphone", "tel", False),
        ("id:date_naissance", "Date de naissance", "date", True),
        ("id:pays", "Pays de résidence", "select", True),
        ("id:occupation", "Occupation", "text", False),
    ]
    assert wf.skipped == []
    assert wf.state.form_language == "fr"

    answers = {
        "id:nom": ("Ana Pierre", "Ana Pierre"),
        "id:telephone": ("+509 3712 3456", "+509 3712 3456"),
        "id:date_naissance": ("1990-05-17", "1990-05-17"),
        "id:pays": ("haiti", "Haïti"),
        "id:occupation": ("Étudiante en informatique", "Étudiante en informatique"),
    }
    while wf.current_field is not None:
        field_id = wf.current_field.field_id
        answer, shown = answers[field_id]
        assert wf.explain_current().ok
        step = wf.submit_answer(answer)
        assert step.ok and step.proposal.proposed_value == shown, step.message
        assert wf.confirm(field_id).ok
    assert wf.state.current_status is SessionStatus.COMPLETED

    values = page_js(controller, """() => ({
        nom: document.getElementById('nom').value,
        pays: document.getElementById('pays').value,
        date: document.getElementById('date_naissance').value,
        etat: document.getElementById('etat').textContent,
    })""")
    assert values == {"nom": "Ana Pierre", "pays": "HT", "date": "1990-05-17", "etat": ""}


def test_simple_english_form_is_fully_filled(controller):
    controller.open(str(FORMS_DIR / "form_simple_en.html"))
    controller.authorize()
    wf = make_workflow(controller)
    assert wf.observe(None).ok
    assert [(f.field_id, f.label, f.field_type.value, f.required) for f in wf.fields] == [
        ("id:full_name", "Full name", "text", True),
        ("id:phone", "Phone number", "tel", False),
        ("id:birth_date", "Date of birth", "date", True),
        ("id:country", "Country of residence", "select", True),
        ("id:occupation", "Occupation", "text", False),
    ]
    assert wf.skipped == []
    assert wf.state.form_language == "en"

    answers = {
        "id:full_name": ("Ana Pierre", "Ana Pierre"),
        "id:phone": ("+509 3712 3456", "+509 3712 3456"),
        "id:birth_date": ("1990-05-17", "1990-05-17"),
        "id:country": ("haiti", "Haiti"),
        "id:occupation": ("Computer science student", "Computer science student"),
    }
    while wf.current_field is not None:
        field_id = wf.current_field.field_id
        answer, shown = answers[field_id]
        assert wf.explain_current().ok
        step = wf.submit_answer(answer)
        assert step.ok and step.proposal.proposed_value == shown, step.message
        assert wf.confirm(field_id).ok
    assert wf.state.current_status is SessionStatus.COMPLETED

    values = page_js(controller, """() => ({
        name: document.getElementById('full_name').value,
        country: document.getElementById('country').value,
        date: document.getElementById('birth_date').value,
        status: document.getElementById('status').textContent,
    })""")
    assert values == {"name": "Ana Pierre", "country": "HT", "date": "1990-05-17", "status": ""}


def test_panel_offers_the_test_forms():
    from app.interface.browser_panel import DEFAULT_FORM, TEST_FORMS

    assert [form.name for form in TEST_FORMS] == [
        "form_simple.html", "form_simple_en.html", "form_en.html", "form_fr.html",
    ]
    assert TEST_FORMS[0] == DEFAULT_FORM
    assert all(form.is_file() for form in TEST_FORMS)


def test_nothing_opens_until_the_user_clicks(controller, qapp):
    """The assistant never opens a page by itself: the simple form is only preselected."""
    from app.interface import browser_panel as ui

    asked = []
    panel = ui.BrowserPanel(controller, ask_permission=lambda _w, url: asked.append(url) or True)
    try:
        settle(panel, qapp)
        assert not controller.is_running
        assert asked == []
        assert panel.url_input.currentText() == str(ui.DEFAULT_FORM)
        panel.open_form()  # the user's click
        settle(panel, qapp)
        assert asked == ["file:///…/form_simple.html"]
    finally:
        panel.shutdown()
        panel.deleteLater()


def test_french_form_proposals_use_the_form_words(controller):
    controller.open(str(FORMS_DIR / "form_fr.html"))
    controller.authorize()
    wf = make_workflow(controller)
    assert wf.observe(None).ok
    assert "id:declaration" in wf.skipped
    assert wf.state.form_language == "fr"
    while wf.current_field is not None and wf.current_field.field_id != "id:pays":
        wf.skip_current()
    wf.explain_current()
    assert wf.submit_answer("haiti").proposal.proposed_value == "Haïti"


def test_value_refused_by_the_validator_before_confirmation(controller):
    controller.open(str(FORMS_DIR / "form_en.html"))
    controller.authorize()
    wf = make_workflow(controller)
    wf.observe(None)
    while wf.current_field.field_id != "id:birth_date":
        wf.skip_current()
    wf.explain_current()
    step = wf.submit_answer("17/05/1990")
    assert step.ok is False
    assert "ne peut pas être utilisée" in step.message and "AAAA-MM-JJ" in step.message
    assert "17/05/1990" not in step.message
    assert wf.state.current_status is SessionStatus.AWAITING_RESPONSE
    assert wf.pending_proposal is None


def test_nothing_is_read_before_authorization(controller):
    wf = make_workflow(controller)
    result = wf.observe(None)
    assert result.ok is False and "Ouvrez" in result.message  # no browser yet
    controller.open(str(FORMS_DIR / "form_en.html"))
    result = wf.observe(None)
    assert result.ok is False and "pas autorisée" in result.message
    assert wf.fields == []


def test_navigation_withdraws_the_authorization(controller):
    controller.open(str(FORMS_DIR / "form_en.html"))
    controller.authorize()
    assert controller.authorized_url == "file:///…/form_en.html"
    controller._require().run_on_authorized_page(lambda page: page.goto((FORMS_DIR / "form_fr.html").as_uri()))
    wf = make_workflow(controller)
    assert "Autorisez-la de nouveau" in wf.observe(None).message
    assert controller.authorized_url is None


def test_falls_back_to_the_next_browser(chromium):
    ctrl = BrowserController(headless=True, channels=("no-such-browser-channel", None))
    try:
        ctrl.ensure_started()
        assert ctrl.is_running and ctrl.channel is None
    finally:
        ctrl.close()
    assert not ctrl.is_running


def test_reports_when_no_browser_can_start():
    ctrl = BrowserController(headless=True, channels=("no-such-browser-channel",))
    with pytest.raises(BrowserNotStartedError, match="playwright install chromium"):
        ctrl.ensure_started()


# -- the browser panel ----------------------------------------------------------------------


@pytest.fixture(scope="module")
def qapp():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def settle(panel, qapp, rounds=6):
    for _ in range(rounds):
        panel.wait_idle()
        qapp.processEvents()


@pytest.mark.parametrize("answer", [True, False])
def test_panel_opens_then_asks_permission(controller, qapp, answer):
    from app.interface import browser_panel as ui

    asked = []
    panel = ui.BrowserPanel(controller, ask_permission=lambda _w, url: asked.append(url) or answer)
    try:
        panel.url_input.setCurrentText(str(FORMS_DIR / "form_fr.html"))
        panel.open_form()
        settle(panel, qapp)
        assert asked == ["file:///…/form_fr.html"]
        if answer:
            assert controller.authorized_url == "file:///…/form_fr.html"
            assert panel.status_label.text() == ui.status_authorized("file:///…/form_fr.html")
        else:
            assert controller.authorized_url is None
            assert panel.status_label.text() == ui.STATUS_NOT_AUTHORIZED
    finally:
        panel.shutdown()
        panel.deleteLater()


def test_panel_shows_errors(controller, qapp):
    from app.interface import browser_panel as ui

    panel = ui.BrowserPanel(controller, ask_permission=lambda *_: True)
    try:
        panel.url_input.setCurrentText("javascript:alert(1)")
        panel.open_form()
        settle(panel, qapp)
        assert "pas prise en charge" in panel.status_label.text()
        assert controller.authorized_url is None
    finally:
        panel.shutdown()
        panel.deleteLater()


def test_permission_text_names_the_page_and_the_rules():
    from app.interface.browser_panel import permission_text

    text = permission_text("https://example.org/form")
    assert "https://example.org/form" in text
    assert "confirmation" in text and "jamais" in text


def test_skip_reasons_on_the_english_form(controller):
    controller.open(str(FORMS_DIR / "form_en.html"))
    controller.authorize()
    wf = make_workflow(controller)
    wf.observe(None)
    reasons = {f.field_id: controller.skip_reason(f.field_id) for f in wf.skipped_fields}
    assert reasons == {
        "id:account_password": "mot de passe",
        "id:id_document": "fichier à téléverser",
        "id:reference_code": "champ désactivé",
        "unresolved:1": "champ non identifié de façon fiable",
        "id:accept_terms": "conditions, déclaration ou signature",
    }
    assert controller.skip_reason("id:full_name") is not None  # fillable: reason unused
    assert controller.skip_reason("id:nothing") is None


def test_unsupported_type_for_restricted_fields(controller):
    controller.open(str(FORMS_DIR / "form_en.html"))
    controller.authorize()
    fields = {f.field_id: f for f in controller.detect_fields()}
    assert fields["id:accept_terms"].field_type is FieldType.UNSUPPORTED
    assert fields["id:full_name"].field_type is FieldType.TEXT
