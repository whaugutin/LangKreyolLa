"""Filling after confirmation, on real pages (headless Chromium)."""

import json
from pathlib import Path

import pytest

from app.automation.browser import BrowserSession
from app.automation.form_filler import FormFiller, fill_field, set_active_session

FORMS_DIR = Path(__file__).resolve().parents[1] / "fixtures" / "forms"

# Records every event the tests care about, from the moment it is installed.
SPY = """
() => {
  window.__events = [];
  for (const type of ["submit", "click", "input", "change"]) {
    document.addEventListener(type, (e) => {
      window.__events.push(type + ":" + ((e.target && e.target.id) || (e.target && e.target.tagName)));
    }, true);
  }
}
"""


def open_form(session: BrowserSession, filename: str) -> None:
    session.open(str(FORMS_DIR / filename))
    session.authorize()
    session.detect()
    session.run_on_authorized_page(lambda page: page.evaluate(SPY))


def js(session: BrowserSession, script: str, arg=None):
    return session.run_on_authorized_page(lambda page: page.evaluate(script, arg))


def events(session: BrowserSession) -> list[str]:
    return js(session, "() => window.__events")


def value_of(session: BrowserSession, element_id: str):
    return js(session, "(id) => { const el = document.getElementById(id); "
                       "return el.type === 'checkbox' || el.type === 'radio' ? el.checked : el.value; }",
              element_id)


def checked_values(session: BrowserSession, name: str) -> list[str]:
    return js(session, "(n) => Array.from(document.getElementsByName(n)).filter(e => e.checked).map(e => e.value)",
              name)


def assert_never_submitted(session: BrowserSession, status_id: str = "status") -> None:
    recorded = events(session)
    assert not any(e.startswith("submit") for e in recorded), recorded
    assert not any(e in ("click:submit_button", "click:bouton_envoyer") for e in recorded), recorded
    assert value_of(session, status_id) is None or js(
        session, "(id) => document.getElementById(id).textContent", status_id) == ""


@pytest.fixture(scope="module")
def shared_session(chromium):  # `chromium` skips the tests if the browser is missing
    with BrowserSession(headless=True) as browser_session:
        yield browser_session


@pytest.fixture
def session(shared_session):
    """The shared browser; each test opens and authorizes its own page."""
    set_active_session(shared_session)
    yield shared_session
    set_active_session(None)


@pytest.fixture
def en(session):
    open_form(session, "form_en.html")
    return session


# -- confirmation -------------------------------------------------------------------


@pytest.mark.parametrize("confirmed", [False, None, "true", 1])
def test_no_fill_without_explicit_confirmation(en, confirmed):
    result = fill_field("id:full_name", "Ana Pierre", confirmed)
    assert result.success is False
    assert "confirmed" in result.error
    assert value_of(en, "full_name") == ""
    assert events(en) == []


def test_no_active_session():
    set_active_session(None)
    result = fill_field("id:full_name", "Ana Pierre", True)
    assert result.success is False and "aucune page autorisée" in result.error


# -- every supported type ------------------------------------------------------------


@pytest.mark.parametrize(
    ("field_id", "value", "element", "expected_dom", "expected_inserted"),
    [
        ("id:full_name", " Ana Pierre ", "full_name", "Ana Pierre", "Ana Pierre"),
        ("id:email", "ana.pierre@example.org", "email", "ana.pierre@example.org", "ana.pierre@example.org"),
        ("id:birth_date", "1990-05-17", "birth_date", "1990-05-17", "1990-05-17"),
        ("id:country", "haiti", "country", "HT", "Haiti"),
        ("id:occupation", "Computer science student\nPart-time tutor", "occupation",
         "Computer science student\nPart-time tutor", "Computer science student\nPart-time tutor"),
        ("id:newsletter", "wi", "newsletter", True, "checked"),
    ],
)
def test_fill_and_read_back(en, field_id, value, element, expected_dom, expected_inserted):
    result = fill_field(field_id, value, True)
    assert result.success, result.error
    assert result.error is None
    assert result.inserted_value == expected_inserted
    assert value_of(en, element) == expected_dom
    assert_never_submitted(en)


def test_fill_field_without_id_uses_name(en):
    result = fill_field("name:phone", "+509 3712 3456", True)
    assert result.success, result.error
    assert js(en, "() => document.getElementsByName('phone')[0].value") == "+509 3712 3456"


def test_radio_group(en):
    result = fill_field("name:employment", "Student", True)
    assert result.success, result.error
    assert result.inserted_value == "Student"
    assert checked_values(en, "employment") == ["student"]
    # Correction: another option replaces the first one.
    assert fill_field("name:employment", "employed", True).success
    assert checked_values(en, "employment") == ["employed"]


def test_checkbox_group_sets_exactly_the_requested_options(en):
    result = fill_field("name:languages", '["English", "Haitian Creole"]', True)
    assert result.success, result.error
    assert json.loads(result.inserted_value) == ["Haitian Creole", "English"]
    assert checked_values(en, "languages") == ["ht", "en"]
    assert fill_field("name:languages", "French", True).success
    assert checked_values(en, "languages") == ["fr"]
    assert fill_field("name:languages", "[]", True).success
    assert checked_values(en, "languages") == []


def test_uncheck_single_checkbox(en):
    assert fill_field("id:newsletter", "true", True).success
    result = fill_field("id:newsletter", "non", True)
    assert result.success and result.inserted_value == "unchecked"
    assert value_of(en, "newsletter") is False


def test_correction_replaces_the_previous_value(en):
    assert fill_field("id:full_name", "Ana Pier", True).success
    result = fill_field("id:full_name", "Ana Pierre", True)
    assert result.success and value_of(en, "full_name") == "Ana Pierre"


def test_whole_form_is_never_submitted(en):
    answers = {
        "id:full_name": "Ana Pierre",
        "id:email": "ana.pierre@example.org",
        "id:birth_date": "1990-05-17",
        "name:phone": "+509 3712 3456",
        "id:country": "Canada",
        "name:employment": "Student",
        "name:languages": "French;English",
        "id:occupation": "Student",
        "id:newsletter": "yes",
    }
    url = en.current_url()
    for field_id, value in answers.items():
        result = fill_field(field_id, value, True)
        assert result.success, (field_id, result.error)
    assert_never_submitted(en)
    assert en.current_url() == url
    assert value_of(en, "accept_terms") is False


def test_french_form(session):
    open_form(session, "form_fr.html")
    assert fill_field("id:nom_complet", "Ana Pierre", True).success
    assert fill_field("id:pays", "Haïti", True).inserted_value == "Haïti"
    assert fill_field("name:situation", "etudiant", True).inserted_value == "Étudiant"
    assert fill_field("id:adresse", "12, rue Capois, Port-au-Prince", True).success
    declaration = fill_field("id:declaration", "oui", True)
    assert not declaration.success and "conditions" in declaration.error
    assert value_of(session, "declaration") is False
    assert_never_submitted(session, "etat")


# -- refusals: nothing touches the page ---------------------------------------------------


@pytest.mark.parametrize(
    ("field_id", "value", "words"),
    [
        ("id:account_password", "fictional-password", "mot de passe"),
        ("id:id_document", "C:/fake/passport.pdf", "fichier"),
        ("id:accept_terms", "true", "conditions"),
        ("id:reference_code", "REF-9999", "désactivé"),
        ("unresolved:1", "anything", "identifié"),
        ("id:does_not_exist", "x", "inconnu"),
        ("id:birth_date", "17/05/1990", "AAAA-MM-JJ"),
        ("id:email", "not-an-email", "e-mail"),
        ("id:country", "Mexico", "options"),
        ("name:employment", "Retired", "options"),
        ("id:newsletter", "maybe", "oui ou non"),
    ],
)
def test_validator_refusals_leave_the_page_untouched(en, field_id, value, words):
    result = fill_field(field_id, value, True)
    assert result.success is False
    assert words in result.error
    assert value not in result.error
    assert events(en) == []
    assert value_of(en, "accept_terms") is False
    assert value_of(en, "account_password") == ""


# -- the page changes after detection -------------------------------------------------------


def test_removed_field(en):
    js(en, "() => document.getElementById('full_name').remove()")
    result = fill_field("id:full_name", "Ana", True)
    assert not result.success and "relancez l'analyse" in result.error


def test_field_turned_into_password(en):
    js(en, "() => document.getElementById('full_name').setAttribute('type', 'password')")
    result = fill_field("id:full_name", "Ana", True)
    assert not result.success and "changé" in result.error
    assert value_of(en, "full_name") == ""


def test_field_disabled_after_detection(en):
    js(en, "() => { document.getElementById('email').disabled = true; }")
    result = fill_field("id:email", "ana@example.org", True)
    assert not result.success and "désactivé" in result.error


def test_field_hidden_after_detection(en):
    js(en, "() => { document.getElementById('email').style.display = 'none'; }")
    result = fill_field("id:email", "ana@example.org", True)
    assert not result.success and "visible" in result.error


def test_checkbox_label_rewritten_as_legal_agreement(en):
    js(en, "() => { document.querySelector('label[for=newsletter]').textContent = 'I accept the terms'; }")
    result = fill_field("id:newsletter", "true", True)
    assert not result.success and "conditions" in result.error
    assert value_of(en, "newsletter") is False


def test_text_label_rewritten_as_signature(en):
    js(en, "() => { document.querySelector('label[for=full_name]').textContent = 'Signature'; }")
    result = fill_field("id:full_name", "Ana Pierre", True)
    assert not result.success and "signature" in result.error
    assert value_of(en, "full_name") == ""


def test_select_option_rewritten_as_legal_acceptance(en):
    js(en, "() => { document.querySelector('#country option[value=CA]').textContent = 'I accept the terms'; }")
    result = fill_field("id:country", "CA", True)
    assert not result.success and "conditions" in result.error
    assert value_of(en, "country") == ""


def test_option_removed_after_detection(en):
    js(en, "() => document.querySelector('#country option[value=CA]').remove()")
    result = fill_field("id:country", "Canada", True)
    assert not result.success and "changé" in result.error


def test_navigation_revokes_and_refuses(en):
    en.run_on_authorized_page(lambda page: page.goto((FORMS_DIR / "form_fr.html").as_uri()))
    result = fill_field("id:full_name", "Ana", True)
    assert not result.success and "a changé depuis son autorisation" in result.error


# -- the page reacts badly while filling ------------------------------------------------------


def test_page_rewriting_the_value_is_detected_and_rolled_back(en):
    js(en, """() => document.getElementById('full_name').addEventListener('input',
                (e) => { e.target.value = e.target.value.toUpperCase(); })""")
    result = fill_field("id:full_name", "Ana Pierre", True)
    assert not result.success
    assert "diffère" in result.error and "remise" in result.error
    assert value_of(en, "full_name") == ""


def test_browser_validation_rejection_is_rolled_back(en):
    # A JavaScript-only pattern (\p{Lu}) the Python validator cannot check.
    js(en,"() => { document.getElementById('full_name').setAttribute('pattern', '[\\\\p{Lu}]+'); }")
    en.detect()
    js(en, SPY)
    result = fill_field("id:full_name", "ana", True)
    assert not result.success and "rejeté" in result.error
    assert value_of(en, "full_name") == ""


def test_page_trying_to_submit_is_blocked(en):
    # noValidate: otherwise the empty required fields stop requestSubmit() first.
    js(en, "() => { document.getElementById('registration').noValidate = true; }")
    js(en, """() => document.getElementById('country').addEventListener('change',
                () => document.getElementById('registration').requestSubmit())""")
    result = fill_field("id:country", "Canada", True)
    assert not result.success and "l'envoi a été bloqué" in result.error
    assert_never_submitted(en)
    assert value_of(en, "country") == ""


def test_programmatic_form_submit_is_blocked(en):
    """form.submit() fires no submit event: the guard must neutralize it too."""
    js(en, """() => {
        const form = document.getElementById('registration');
        form.action = 'about:blank#submitted';
        document.getElementById('country').addEventListener('change', () => form.submit());
    }""")
    url = en.current_url()
    result = fill_field("id:country", "Canada", True)
    assert not result.success and "l'envoi a été bloqué" in result.error
    assert en.current_url() == url
    assert value_of(en, "country") == ""


def test_guard_restores_the_page_submit_functions(en):
    assert fill_field("id:full_name", "Ana", True).success
    native = js(en, """() => [HTMLFormElement.prototype.submit, HTMLFormElement.prototype.requestSubmit]
                         .every((f) => /\\[native code\\]/.test(Function.prototype.toString.call(f)))""")
    assert native is True
    assert js(en, "() => window.__langkreyollaGuard === undefined") is True


def test_page_navigating_while_filling(en):
    target = (FORMS_DIR / "form_fr.html").as_uri()
    js(en, """(url) => document.getElementById('full_name').addEventListener('input',
                () => { location.href = url; })""", target)
    result = fill_field("id:full_name", "Ana", True)
    assert not result.success
    assert "changé d'adresse" in result.error or "changé" in result.error


def test_closed_browser_is_reported(chromium):
    with BrowserSession(headless=True) as own:
        open_form(own, "form_en.html")
        own.run_on_authorized_page(lambda page: page.close())
        result = FormFiller(own).fill("id:full_name", "Ana", True)
        assert not result.success and "fermé" in result.error


def test_form_filler_class_on_its_own_session(chromium):
    with BrowserSession(headless=True) as other:
        open_form(other, "form_en.html")
        result = FormFiller(other).fill("id:full_name", "Ana", True)
        assert result.success and result.inserted_value == "Ana"
