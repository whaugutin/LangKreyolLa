"""Authorized browser session (Member 2).

The application launches its own Chromium window (Playwright) with a fresh
profile: no cookies, history or passwords of the user are read. Only one
page is controlled. Tabs or pop-ups the user opens are never inspected.

Authorization is explicit: the user opens a form, then confirms "this page"
in the interface, which calls :meth:`BrowserSession.authorize`. Every later
operation checks that the page is still on the authorized address; if it
navigated elsewhere, the authorization is revoked and the operation fails.

Playwright's sync API must always be called from the thread that started
it, while FastAPI serves requests from a thread pool. Every call is
therefore run on one dedicated worker thread owned by the session.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeoutError
from pathlib import Path
from typing import Any, TypeVar
from urllib.parse import urlsplit, urlunsplit

from app.automation.errors import (
    AutomationError,
    BrowserDisconnectedError,
    BrowserNotStartedError,
    PageChangedError,
    PageNotAuthorizedError,
    UnsupportedPageError,
)
from app.automation.form_detector import (
    SUPPORTED_SCHEMES,
    FormDetection,
    detect_form,
    sanitize_url,
)

logger = logging.getLogger(__name__)

T = TypeVar("T")

DEFAULT_TIMEOUT_S = 30.0
PAGE_TIMEOUT_MS = 15_000


def page_address(url: str) -> str:
    """The part of a URL that identifies an authorized page (no fragment)."""
    parts = urlsplit(url)
    return urlunsplit((parts.scheme.lower(), parts.netloc.lower(), parts.path, parts.query, ""))


def check_supported_url(url: str) -> str:
    """Return `url` if it can be opened, else raise UnsupportedPageError.

    A local path to an existing file is turned into a ``file://`` URL.
    """
    candidate = url.strip()
    path = Path(candidate)
    if "://" not in candidate and path.suffix.lower() in (".html", ".htm") and path.is_file():
        return path.resolve().as_uri()
    scheme = urlsplit(candidate).scheme.lower()
    if scheme not in SUPPORTED_SCHEMES:
        raise UnsupportedPageError(
            f"unsupported address scheme {scheme or '(none)'!r}; use http, https or file"
        )
    return candidate


class BrowserSession:
    """One Chromium window controlled by the application, one page.

    Args:
        headless: run without a window (tests). The real application shows
            the window so the user sees every action.
        channel: ``None`` for Playwright's Chromium, or an installed browser
            such as ``"msedge"`` or ``"chrome"``.
        timeout_s: maximum wait for one operation.
    """

    def __init__(
        self,
        *,
        headless: bool = False,
        channel: str | None = None,
        timeout_s: float = DEFAULT_TIMEOUT_S,
    ) -> None:
        self._headless = headless
        self._channel = channel
        self._timeout_s = timeout_s
        self._executor: ThreadPoolExecutor | None = None
        self._lock = threading.Lock()
        self._playwright: Any = None
        self._browser: Any = None
        self._page: Any = None
        self._page_closed = False
        self._authorized_address: str | None = None
        self._last_detection: FormDetection | None = None

    # -- lifecycle ---------------------------------------------------------

    def start(self) -> None:
        """Launch the browser and open one blank page."""
        with self._lock:
            if self._executor is not None:
                return
            self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="playwright")
        try:
            self._run(self._start_on_worker)
        except BaseException:
            self.close()
            raise
        logger.info("browser session started (headless=%s)", self._headless)

    def _start_on_worker(self) -> None:
        from playwright.sync_api import sync_playwright

        self._playwright = sync_playwright().start()
        launch_args: dict[str, Any] = {"headless": self._headless}
        if self._channel:
            launch_args["channel"] = self._channel
        if not self._headless:
            # The user sees this window: open it maximized.
            launch_args["args"] = ["--start-maximized"]
        self._browser = self._playwright.chromium.launch(**launch_args)
        # Visible window: the page follows the window size (Playwright would
        # otherwise pin it to 1280x720 and leave the rest of the window empty).
        # Headless (tests): keep Playwright's fixed default viewport.
        context = self._browser.new_context(accept_downloads=False, no_viewport=not self._headless)
        self._page = context.new_page()
        self._page.set_default_timeout(PAGE_TIMEOUT_MS)
        self._page_closed = False
        self._page.on("close", lambda _page: self._mark_closed())
        self._browser.on("disconnected", lambda _browser: self._mark_closed())

    def _mark_closed(self) -> None:
        self._page_closed = True
        self._authorized_address = None
        self._last_detection = None

    def close(self) -> None:
        """Close the browser and stop the worker thread. Safe to call twice."""
        with self._lock:
            executor, self._executor = self._executor, None
        if executor is None:
            return
        try:
            executor.submit(self._close_on_worker).result(timeout=self._timeout_s)
        except Exception:  # noqa: BLE001 - closing must never raise
            logger.warning("browser session did not close cleanly")
        finally:
            executor.shutdown(wait=False, cancel_futures=True)
            self._mark_closed()
        logger.info("browser session closed")

    def _close_on_worker(self) -> None:
        try:
            if self._browser is not None:
                self._browser.close()
        finally:
            self._browser = None
            self._page = None
            if self._playwright is not None:
                self._playwright.stop()
                self._playwright = None

    def __enter__(self) -> BrowserSession:
        self.start()
        return self

    def __exit__(self, *_exc: object) -> None:
        self.close()

    # -- state ---------------------------------------------------------------

    @property
    def is_running(self) -> bool:
        """True while the browser and its page are open."""
        return self._executor is not None and self._page is not None and not self._page_closed

    @property
    def is_authorized(self) -> bool:
        """True when the user has authorized the page currently displayed."""
        return self._authorized_address is not None

    @property
    def last_detection(self) -> FormDetection | None:
        """The most recent detection on the authorized page, if any."""
        return self._last_detection

    def current_url(self) -> str:
        """Address of the controlled page, without query or local folders."""
        return sanitize_url(self._run(lambda: self._require_page().url))

    # -- user actions ----------------------------------------------------------

    def open(self, url: str) -> str:
        """Navigate the controlled page to `url` (http, https, file or local .html).

        Opening a page revokes any previous authorization. Returns the
        sanitized address.
        """
        target = check_supported_url(url)
        self._authorized_address = None
        self._last_detection = None

        def navigate() -> str:
            page = self._require_page()
            page.goto(target, wait_until="domcontentloaded")
            return page.url

        final_url = self._run(navigate)
        logger.info("page opened: %s", sanitize_url(final_url))
        return sanitize_url(final_url)

    def authorize(self) -> str:
        """Record the user's explicit permission for the page now displayed.

        Call only after the user confirmed it in the interface.
        """
        url = self._run(lambda: self._require_page().url)
        scheme = urlsplit(url).scheme.lower()
        if scheme not in SUPPORTED_SCHEMES:
            raise UnsupportedPageError(
                f"cannot authorize a page with address scheme {scheme!r}"
            )
        self._authorized_address = page_address(url)
        self._last_detection = None
        logger.info("page authorized: %s", sanitize_url(url))
        return sanitize_url(url)

    def revoke(self) -> None:
        """Withdraw the authorization (the user stops the assistance)."""
        self._authorized_address = None
        self._last_detection = None

    def detect(self) -> FormDetection:
        """Detect the form fields of the authorized page."""

        def run() -> FormDetection:
            page = self._require_authorized_page()
            page.wait_for_load_state("domcontentloaded")
            return detect_form(page)

        detection = self._run(run)
        self._last_detection = detection
        return detection

    def run_on_authorized_page(self, action: Callable[[Any], T]) -> T:
        """Run `action(page)` on the worker thread, on the authorized page only.

        Used by the form filler (Phase 7); not meant for arbitrary scripts.
        """
        return self._run(lambda: action(self._require_authorized_page()))

    # -- internals -------------------------------------------------------------

    def _require_page(self) -> Any:
        if self._page is None or self._page_closed or self._page.is_closed():
            self._mark_closed()
            raise BrowserDisconnectedError("the browser page is closed; start a new session")
        return self._page

    def _require_authorized_page(self) -> Any:
        page = self._require_page()
        if self._authorized_address is None:
            raise PageNotAuthorizedError("the user has not authorized this page")
        if page_address(page.url) != self._authorized_address:
            self._authorized_address = None
            self._last_detection = None
            raise PageChangedError(
                "the page changed since it was authorized; ask the user to authorize it again"
            )
        return page

    def _run(self, fn: Callable[[], T]) -> T:
        executor = self._executor
        if executor is None:
            raise BrowserNotStartedError("the browser session is not started")
        try:
            return executor.submit(fn).result(timeout=self._timeout_s)
        except AutomationError:
            raise
        except FutureTimeoutError as exc:
            raise AutomationError("the browser did not answer in time") from exc
        except RuntimeError as exc:
            if "cannot schedule new futures" in str(exc):
                raise BrowserNotStartedError("the browser session is closed") from exc
            raise
        except Exception as exc:
            if _is_closed_error(exc):
                self._mark_closed()
                raise BrowserDisconnectedError(
                    "the browser was closed or disconnected; start a new session"
                ) from exc
            raise


def _is_closed_error(exc: Exception) -> bool:
    from playwright.sync_api import Error as PlaywrightError

    if not isinstance(exc, PlaywrightError):
        return False
    message = str(exc).lower()
    return any(
        marker in message
        for marker in ("has been closed", "target closed", "browser has disconnected")
    )
