"""Errors raised by the browser automation block (Member 2).

Messages describe the problem without including page text or user values.
"""


class AutomationError(Exception):
    """Base class for every browser automation error."""


class BrowserNotStartedError(AutomationError):
    """An operation needs a browser session that has not been started."""


class BrowserDisconnectedError(AutomationError):
    """The browser, its context or the controlled page has been closed."""


class PageNotAuthorizedError(AutomationError):
    """The user has not authorized the current page."""


class PageChangedError(AutomationError):
    """The page navigated away from the authorized address."""


class FieldChangedError(AutomationError):
    """The field on the page no longer matches what was detected."""


class UnsupportedPageError(AutomationError):
    """The page cannot be analysed (unsupported address scheme, empty page...)."""
