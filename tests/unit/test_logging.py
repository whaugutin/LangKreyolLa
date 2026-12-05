import logging
import sys

from app.logging_config import RedactingFormatter, redact, setup_logging


def test_redacts_api_keys():
    assert "gsk_abcdefgh1234" not in redact("key gsk_abcdefgh1234 used")
    assert "AIzaSyABCDEFGHIJKL" not in redact("key AIzaSyABCDEFGHIJKL used")


def test_redacts_emails():
    assert "jean@mail.com" not in redact("contact jean@mail.com")


def test_redacts_sensitive_key_values():
    out = redact('answer="Jean Pierre" value=42 field=name')
    assert "Jean" not in out
    assert "42" not in out
    assert "field=name" in out


def test_keeps_harmless_text():
    text = "backend started on 127.0.0.1:8765"
    assert redact(text) == text


def test_formatter_redacts_tracebacks():
    try:
        raise ValueError("value=SECRET123")
    except ValueError:
        record = logging.LogRecord(
            "t", logging.ERROR, __file__, 1, "failed", None, sys.exc_info()
        )
    assert "SECRET123" not in RedactingFormatter("%(message)s").format(record)


def test_setup_logging_is_idempotent():
    setup_logging("INFO")
    logger = setup_logging("DEBUG")
    assert len(logger.handlers) == 1
    assert logger.level == logging.DEBUG