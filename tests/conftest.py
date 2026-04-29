"""Shared pytest fixtures for moneta-mcp-auth tests."""

from __future__ import annotations

import logging

import pytest


@pytest.fixture(autouse=True)
def _isolate_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Strip every env var the lib reads so tests start from a clean slate."""
    for name in (
        "MCP_OAUTH_STORAGE_URL",
        "MCP_HTTP_PORT",
        "MCP_ALLOWED_ORIGINS",
        "MCP_ALLOWED_CLIENT_REDIRECT_URIS",
        "MCP_LOG_LEVEL",
        "MCP_LOG_PAYLOADS",
        "MCP_ENV",
        "MCP_BASE_URL",
        "OIDC_CLIENT_ID",
        "OIDC_CLIENT_SECRET",
        "COGNITO_USER_POOL_ID",
        "COGNITO_AWS_REGION",
        "MCP_UPSTREAM_JWT",
    ):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture(autouse=True)
def _restore_logger_handlers() -> None:
    """Restore named loggers' handlers after each test, and enable
    propagation on the ``fastmcp`` logger so ``caplog`` can capture
    warnings emitted via :func:`fastmcp.utilities.logging.get_logger`.

    FastMCP installs its own Rich handler with ``propagate=False`` for
    production use. That's correct in production (no double-emission),
    but caplog only captures records that propagate to the root logger,
    so without this opt-in our env-warning tests can't observe them.
    """
    saved: dict[str, tuple[list[logging.Handler], int, bool]] = {}
    for name in ("fastmcp", "uvicorn", "uvicorn.error"):
        target = logging.getLogger(name)
        saved[name] = (list(target.handlers), target.level, target.propagate)
    logging.getLogger("fastmcp").propagate = True
    yield
    for name, (handlers, level, propagate) in saved.items():
        target = logging.getLogger(name)
        for h in target.handlers[:]:
            target.removeHandler(h)
        for h in handlers:
            target.addHandler(h)
        target.setLevel(level)
        target.propagate = propagate
