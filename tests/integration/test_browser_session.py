"""Authorized browser session (dedicated Playwright thread, headless)."""

import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from app.automation.browser import BrowserSession, check_supported_url, page_address
from app.automation.errors import (
    BrowserDisconnectedError,
    BrowserNotStartedError,
    PageChangedError,
    PageNotAuthorizedError,
    UnsupportedPageError,
)

FORMS_DIR = Path(__file__).resolve().parents[1] / "fixtures" / "forms"


@pytest.fixture
def session(chromium):  # `chromium` skips the tests if the browser is missing
    with BrowserSession(headless=True, timeout_s=30) as browser_session:
        yield browser_session


def test_check_supported_url():
    local = FORMS_DIR / "form_en.html"
    assert check_supported_url(str(local)).startswith("file:///")
    assert check_supported_url("https://example.org/x") == "https://example.org/x"
    for bad in ("javascript:alert(1)", "chrome://settings", "about:blank", "data:text/html,x", "nothing"):
        with pytest.raises(UnsupportedPageError):
            check_supported_url(bad)


def test_page_address_ignores_fragment_only():
    assert page_address("HTTPS://Example.org/a?x=1#top") == "https://example.org/a?x=1"


def test_operations_need_a_started_session():
    session = BrowserSession(headless=True)
    with pytest.raises(BrowserNotStartedError):
        session.detect()
    session.close()  # closing a session that never started is harmless


def test_detection_requires_explicit_authorization(session):
    session.open(str(FORMS_DIR / "form_en.html"))
    assert not session.is_authorized
    with pytest.raises(PageNotAuthorizedError):
        session.detect()


def test_open_authorize_detect(session):
    opened = session.open(str(FORMS_DIR / "form_fr.html"))
    assert opened == "file:///…/form_fr.html"
    assert session.authorize() == opened
    detection = session.detect()
    assert detection.form_language == "fr"
    assert detection.get("id:nom_complet") is not None
    assert session.last_detection is detection


def test_navigation_revokes_authorization(session):
    session.open(str(FORMS_DIR / "form_en.html"))
    session.authorize()
    session.run_on_authorized_page(lambda page: page.goto((FORMS_DIR / "form_fr.html").as_uri()))
    with pytest.raises(PageChangedError):
        session.detect()
    assert not session.is_authorized
    with pytest.raises(PageNotAuthorizedError):
        session.detect()


def test_opening_a_new_page_revokes_authorization(session):
    session.open(str(FORMS_DIR / "form_en.html"))
    session.authorize()
    session.open(str(FORMS_DIR / "form_fr.html"))
    assert not session.is_authorized


def test_fragment_change_keeps_authorization(session):
    session.open(str(FORMS_DIR / "form_en.html"))
    session.authorize()
    session.run_on_authorized_page(lambda page: page.evaluate("location.hash = 'section-2'"))
    assert session.detect().get("id:full_name") is not None


def test_other_tabs_are_never_inspected(session):
    session.open(str(FORMS_DIR / "form_en.html"))
    session.authorize()

    def open_other_tab(page):
        other = page.context.new_page()
        other.goto((FORMS_DIR / "form_fr.html").as_uri())
        other.bring_to_front()

    session.run_on_authorized_page(open_other_tab)
    detection = session.detect()
    assert detection.form_language == "en"
    assert detection.get("id:nom_complet") is None


def test_unsupported_address_is_refused(session):
    with pytest.raises(UnsupportedPageError):
        session.open("javascript:alert(1)")
    with pytest.raises(UnsupportedPageError):
        session.authorize()  # still on about:blank


def test_closed_page_is_reported_as_disconnected(session):
    session.open(str(FORMS_DIR / "form_en.html"))
    session.authorize()
    session.run_on_authorized_page(lambda page: page.close())
    with pytest.raises(BrowserDisconnectedError):
        session.detect()
    assert not session.is_running
    assert not session.is_authorized


def test_closed_session_refuses_operations(chromium):
    session = BrowserSession(headless=True)
    session.start()
    session.close()
    session.close()
    with pytest.raises(BrowserNotStartedError):
        session.open(str(FORMS_DIR / "form_en.html"))


def test_session_can_be_used_from_several_threads(session):
    """FastAPI serves requests from a thread pool: calls must still work."""
    session.open(str(FORMS_DIR / "form_en.html"))
    session.authorize()
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(lambda _i: len(session.detect().fields), range(8)))
    assert results == [14] * 8
    assert threading.current_thread() is threading.main_thread()
