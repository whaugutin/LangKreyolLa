"""Logging that masks sensitive content.

Policy: never log user answers, transcripts, field values or keys.
This formatter is a safety net: it redacts what slips through, including
inside tracebacks.
"""

import logging
import re

_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\b(?:gsk_|sk-|AIza)[A-Za-z0-9_\-]{8,}"), "[REDACTED_KEY]"),
    (re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+"), "[REDACTED_EMAIL]"),
    (
        re.compile(
            r"(?i)\b(value|response|answer|text|transcript|original_response|"
            r"normalized_value|inserted_value|password|api_key)\s*[=:]\s*"
            r"""(?:"[^"]*"|'[^']*'|\S+)"""
        ),
        r"\1=[REDACTED]",
    ),
]


def redact(text: str) -> str:
    """Return `text` with keys, e-mails and sensitive key=value pairs masked."""
    for pattern, replacement in _PATTERNS:
        text = pattern.sub(replacement, text)
    return text


class RedactingFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        return redact(super().format(record))


def setup_logging(level: str = "INFO") -> logging.Logger:
    """Configure the `langkreyolla` logger (idempotent)."""
    logger = logging.getLogger("langkreyolla")
    logger.setLevel(level.upper())
    logger.handlers.clear()
    handler = logging.StreamHandler()
    handler.setFormatter(
        RedactingFormatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    )
    logger.addHandler(handler)
    logger.propagate = False
    return logger