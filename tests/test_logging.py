"""Tests for ``moneta_mcp_auth.logging``.

Covers ``resolve_log_level`` (env var dispatch), ``JSONFormatter`` (output
shape), and ``configure_json_logging`` (handler-swap idempotency + import-
time inertness).
"""

from __future__ import annotations

import importlib
import json
import logging
import sys

import pytest

from moneta_mcp_auth.logging import (
    JSONFormatter,
    configure_json_logging,
    resolve_log_level,
)

# ---------------------------------------------------------------------------
# resolve_log_level
# ---------------------------------------------------------------------------


def test_default_is_debug_when_env_unset() -> None:
    assert resolve_log_level() == logging.DEBUG


def test_development_explicit_is_debug(monkeypatch) -> None:
    monkeypatch.setenv("MCP_ENV", "development")
    assert resolve_log_level() == logging.DEBUG


def test_production_is_info(monkeypatch) -> None:
    monkeypatch.setenv("MCP_ENV", "production")
    assert resolve_log_level() == logging.INFO


def test_explicit_override_wins_over_production(monkeypatch) -> None:
    monkeypatch.setenv("MCP_ENV", "production")
    monkeypatch.setenv("MCP_LOG_LEVEL", "DEBUG")
    assert resolve_log_level() == logging.DEBUG


def test_explicit_override_is_case_insensitive(monkeypatch) -> None:
    monkeypatch.setenv("MCP_LOG_LEVEL", "warning")
    assert resolve_log_level() == logging.WARNING


@pytest.mark.parametrize(
    ("level_str", "expected"),
    [
        ("DEBUG", logging.DEBUG),
        ("INFO", logging.INFO),
        ("WARNING", logging.WARNING),
        ("ERROR", logging.ERROR),
        ("CRITICAL", logging.CRITICAL),
    ],
)
def test_each_known_level_resolves(level_str, expected, monkeypatch) -> None:
    monkeypatch.setenv("MCP_LOG_LEVEL", level_str)
    assert resolve_log_level() == expected


def test_bogus_level_falls_through_to_env_default(monkeypatch, caplog) -> None:
    monkeypatch.setenv("MCP_ENV", "production")
    monkeypatch.setenv("MCP_LOG_LEVEL", "verbose")
    with caplog.at_level(logging.WARNING):
        level = resolve_log_level()
    assert level == logging.INFO  # production default, not the bogus override
    assert any(
        "MCP_LOG_LEVEL" in r.getMessage() and "VERBOSE" in r.getMessage().upper()
        for r in caplog.records
    )


def test_bogus_level_falls_through_to_dev_default_when_env_unset(monkeypatch) -> None:
    monkeypatch.setenv("MCP_LOG_LEVEL", "loud")
    assert resolve_log_level() == logging.DEBUG


def test_resolve_log_level_uses_custom_env_var(monkeypatch) -> None:
    monkeypatch.setenv("OTHER_LEVEL", "ERROR")
    assert resolve_log_level(env_var="OTHER_LEVEL") == logging.ERROR


# ---------------------------------------------------------------------------
# JSONFormatter
# ---------------------------------------------------------------------------


def _make_record(level: int = logging.INFO, msg: str = "hello") -> logging.LogRecord:
    return logging.LogRecord(
        name="moneta.test",
        level=level,
        pathname=__file__,
        lineno=1,
        msg=msg,
        args=(),
        exc_info=None,
    )


def test_json_formatter_emits_required_fields() -> None:
    record = _make_record(logging.INFO, "hello world")
    payload = json.loads(JSONFormatter().format(record))
    assert set(payload.keys()) >= {"timestamp", "level", "logger", "message"}
    assert payload["level"] == "INFO"
    assert payload["logger"] == "moneta.test"
    assert payload["message"] == "hello world"


def test_json_formatter_includes_exception_when_present() -> None:
    try:
        raise RuntimeError("boom")
    except RuntimeError:
        exc_info = sys.exc_info()
    record = _make_record()
    record.exc_info = exc_info
    payload = json.loads(JSONFormatter().format(record))
    assert payload["error"] == {"type": "RuntimeError", "message": "boom"}


# ---------------------------------------------------------------------------
# configure_json_logging
# ---------------------------------------------------------------------------


def test_configure_json_logging_swaps_handlers() -> None:
    sentinel = logging.NullHandler()
    fastmcp_logger = logging.getLogger("fastmcp")
    fastmcp_logger.addHandler(sentinel)

    configure_json_logging(level=logging.DEBUG)

    assert sentinel not in fastmcp_logger.handlers
    assert any(isinstance(h.formatter, JSONFormatter) for h in fastmcp_logger.handlers)
    assert fastmcp_logger.level == logging.DEBUG
    assert fastmcp_logger.propagate is False


def test_configure_json_logging_is_idempotent() -> None:
    """Calling twice should leave a single JSON handler — no buildup."""
    configure_json_logging(level=logging.INFO)
    configure_json_logging(level=logging.INFO)
    fastmcp_logger = logging.getLogger("fastmcp")
    json_handlers = [h for h in fastmcp_logger.handlers if isinstance(h.formatter, JSONFormatter)]
    assert len(json_handlers) == 1


def test_configure_json_logging_respects_logger_names() -> None:
    """Pass an explicit list to also cover uvicorn loggers."""
    configure_json_logging(level=logging.INFO, logger_names=("uvicorn", "uvicorn.error"))
    for name in ("uvicorn", "uvicorn.error"):
        target = logging.getLogger(name)
        assert any(isinstance(h.formatter, JSONFormatter) for h in target.handlers)


def test_importing_module_does_not_mutate_fastmcp_logger() -> None:
    """Logging reconfiguration belongs to ``configure_json_logging``, not import.

    Importing the module must leave the ``fastmcp`` logger untouched so
    library consumers and test runners don't lose their own handlers.
    """
    fastmcp_logger = logging.getLogger("fastmcp")
    sentinel = logging.NullHandler()
    fastmcp_logger.addHandler(sentinel)
    original_propagate = fastmcp_logger.propagate
    fastmcp_logger.propagate = True
    try:
        sys.modules.pop("moneta_mcp_auth.logging", None)
        importlib.import_module("moneta_mcp_auth.logging")

        assert sentinel in fastmcp_logger.handlers
        assert fastmcp_logger.propagate is True
    finally:
        fastmcp_logger.removeHandler(sentinel)
        fastmcp_logger.propagate = original_propagate
