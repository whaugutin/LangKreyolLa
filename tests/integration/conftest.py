"""Shared fixtures for browser integration tests (headless Chromium).

Prerequisite: ``python -m playwright install chromium``. If Chromium cannot
be launched, the browser tests are skipped with the reason, never reported
as passed.
"""

from pathlib import Path

import pytest

FORMS_DIR = Path(__file__).resolve().parents[1] / "fixtures" / "forms"

# Records every submit and click in the page, before any page script runs.
EVENT_SPY = """
window.__events = [];
for (const type of ["submit", "click", "input", "change", "focus"]) {
  document.addEventListener(type, (e) => {
    window.__events.push(type + ":" + (e.target && e.target.id || e.target && e.target.tagName));
  }, true);
}
"""


@pytest.fixture(scope="session")
def playwright_instance():
    sync_api = pytest.importorskip("playwright.sync_api")
    manager = sync_api.sync_playwright().start()
    yield manager
    manager.stop()


@pytest.fixture(scope="session")
def chromium(playwright_instance):
    try:
        browser = playwright_instance.chromium.launch(headless=True)
    except Exception as exc:  # noqa: BLE001
        pytest.skip(f"Chromium cannot be launched ({type(exc).__name__}); run: playwright install chromium")
    yield browser
    browser.close()


@pytest.fixture
def page(chromium):
    context = chromium.new_context(accept_downloads=False)
    page = context.new_page()
    page.add_init_script(EVENT_SPY)
    yield page
    context.close()


@pytest.fixture
def form_url():
    def url(name: str) -> str:
        return (FORMS_DIR / name).as_uri()

    return url
