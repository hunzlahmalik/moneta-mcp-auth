"""Tests for ``moneta_mcp_auth.runtime`` env-helper functions."""

from __future__ import annotations

import logging

import pytest

from moneta_mcp_auth.runtime import (
    DEFAULT_ALLOWED_CLIENT_REDIRECT_URIS,
    DEFAULT_HTTP_PORT,
    REQUIRED_HTTP_ENV_VARS,
    ServerMode,
    env_flag,
    log_payloads_enabled,
    require_http_env_vars,
    resolve_allowed_client_redirect_uris,
    resolve_cors_origins,
    resolve_http_port,
    warn_if_storage_missing_in_production,
)

# ---------------------------------------------------------------------------
# ServerMode
# ---------------------------------------------------------------------------


def test_server_mode_round_trips_string_values() -> None:
    assert ServerMode("stdio") is ServerMode.STDIO
    assert ServerMode("http") is ServerMode.HTTP


# ---------------------------------------------------------------------------
# env_flag / log_payloads_enabled
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("value", ["1", "true", "TRUE", "yes", "YES", "on", "ON"])
def test_env_flag_truthy_values(monkeypatch, value: str) -> None:
    monkeypatch.setenv("MCP_FOO", value)
    assert env_flag("MCP_FOO") is True


@pytest.mark.parametrize("value", ["0", "false", "no", "off", "", "   ", "maybe", "2"])
def test_env_flag_non_truthy_values(monkeypatch, value: str) -> None:
    monkeypatch.setenv("MCP_FOO", value)
    assert env_flag("MCP_FOO") is False


def test_env_flag_default(monkeypatch) -> None:
    monkeypatch.delenv("MCP_FOO", raising=False)
    assert env_flag("MCP_FOO") is False
    assert env_flag("MCP_FOO", default=True) is True


def test_log_payloads_enabled_defaults_off(monkeypatch) -> None:
    monkeypatch.delenv("MCP_LOG_PAYLOADS", raising=False)
    assert log_payloads_enabled() is False


def test_log_payloads_enabled_respects_env(monkeypatch) -> None:
    monkeypatch.setenv("MCP_LOG_PAYLOADS", "1")
    assert log_payloads_enabled() is True


# ---------------------------------------------------------------------------
# resolve_http_port
# ---------------------------------------------------------------------------


def test_resolve_http_port_default_when_unset() -> None:
    assert resolve_http_port() == DEFAULT_HTTP_PORT


def test_resolve_http_port_default_when_blank(monkeypatch) -> None:
    monkeypatch.setenv("MCP_HTTP_PORT", "   ")
    assert resolve_http_port() == DEFAULT_HTTP_PORT


def test_resolve_http_port_honors_valid_value(monkeypatch) -> None:
    monkeypatch.setenv("MCP_HTTP_PORT", "9000")
    assert resolve_http_port() == 9000


def test_resolve_http_port_falls_back_on_garbage(monkeypatch) -> None:
    monkeypatch.setenv("MCP_HTTP_PORT", "not-a-number")
    assert resolve_http_port() == DEFAULT_HTTP_PORT


def test_resolve_http_port_falls_back_on_out_of_range(monkeypatch) -> None:
    monkeypatch.setenv("MCP_HTTP_PORT", "70000")
    assert resolve_http_port() == DEFAULT_HTTP_PORT


def test_resolve_http_port_falls_back_on_zero(monkeypatch) -> None:
    monkeypatch.setenv("MCP_HTTP_PORT", "0")
    assert resolve_http_port() == DEFAULT_HTTP_PORT


def test_resolve_http_port_uses_custom_env_var(monkeypatch) -> None:
    monkeypatch.setenv("OTHER_PORT", "8500")
    assert resolve_http_port(env_var="OTHER_PORT") == 8500


def test_resolve_http_port_uses_custom_default(monkeypatch) -> None:
    assert resolve_http_port(default=9999) == 9999


# ---------------------------------------------------------------------------
# resolve_cors_origins
# ---------------------------------------------------------------------------


def test_cors_origins_default_to_wildcard() -> None:
    assert resolve_cors_origins() == ["*"]


def test_cors_origins_explicit_list(monkeypatch) -> None:
    monkeypatch.setenv("MCP_ALLOWED_ORIGINS", "https://a.example, https://b.example")
    assert resolve_cors_origins() == ["https://a.example", "https://b.example"]


def test_cors_origins_warns_on_wildcard_in_production(monkeypatch, caplog) -> None:
    monkeypatch.setenv("MCP_ENV", "production")
    monkeypatch.setenv("MCP_ALLOWED_ORIGINS", "*")
    with caplog.at_level(logging.WARNING):
        result = resolve_cors_origins()
    assert result == ["*"]
    assert any("'*' in production" in r.getMessage() for r in caplog.records)


def test_cors_origins_warns_when_unset_in_production(monkeypatch, caplog) -> None:
    monkeypatch.setenv("MCP_ENV", "production")
    with caplog.at_level(logging.WARNING):
        result = resolve_cors_origins()
    assert result == ["*"]
    assert any("unset in production" in r.getMessage() for r in caplog.records)


# ---------------------------------------------------------------------------
# resolve_allowed_client_redirect_uris
# ---------------------------------------------------------------------------


def test_redirect_uris_default_to_localhost() -> None:
    assert resolve_allowed_client_redirect_uris() == list(DEFAULT_ALLOWED_CLIENT_REDIRECT_URIS)


def test_redirect_uris_explicit_list(monkeypatch) -> None:
    monkeypatch.setenv(
        "MCP_ALLOWED_CLIENT_REDIRECT_URIS",
        "cursor://*, https://app.example/oauth/callback",
    )
    assert resolve_allowed_client_redirect_uris() == [
        "cursor://*",
        "https://app.example/oauth/callback",
    ]


def test_redirect_uris_blank_falls_through_to_defaults(monkeypatch) -> None:
    monkeypatch.setenv("MCP_ALLOWED_CLIENT_REDIRECT_URIS", "  ,  , ")
    assert resolve_allowed_client_redirect_uris() == list(DEFAULT_ALLOWED_CLIENT_REDIRECT_URIS)


# ---------------------------------------------------------------------------
# warn_if_storage_missing_in_production
# ---------------------------------------------------------------------------


def test_storage_warning_silent_in_development(monkeypatch, caplog) -> None:
    with caplog.at_level(logging.WARNING):
        warn_if_storage_missing_in_production()
    assert not any("MCP_OAUTH_STORAGE_URL" in r.getMessage() for r in caplog.records)


def test_storage_warning_silent_when_set(monkeypatch, caplog) -> None:
    monkeypatch.setenv("MCP_ENV", "production")
    monkeypatch.setenv("MCP_OAUTH_STORAGE_URL", "redis://valkey:6379/11")
    with caplog.at_level(logging.WARNING):
        warn_if_storage_missing_in_production()
    assert not any("MCP_OAUTH_STORAGE_URL" in r.getMessage() for r in caplog.records)


def test_storage_warning_fires_in_production_when_unset(monkeypatch, caplog) -> None:
    monkeypatch.setenv("MCP_ENV", "production")
    with caplog.at_level(logging.WARNING):
        warn_if_storage_missing_in_production()
    assert any("unset in production" in r.getMessage() for r in caplog.records)


# ---------------------------------------------------------------------------
# require_http_env_vars
# ---------------------------------------------------------------------------


def test_require_http_env_vars_raises_with_full_list(monkeypatch) -> None:
    with pytest.raises(ValueError, match="missing required env vars"):
        require_http_env_vars()


def test_require_http_env_vars_passes_when_all_set(monkeypatch) -> None:
    for name in REQUIRED_HTTP_ENV_VARS:
        monkeypatch.setenv(name, "x")
    require_http_env_vars()  # no raise


def test_require_http_env_vars_lists_missing_in_message(monkeypatch) -> None:
    monkeypatch.setenv("MCP_BASE_URL", "http://x")
    monkeypatch.setenv("COGNITO_USER_POOL_ID", "x")
    monkeypatch.setenv("COGNITO_AWS_REGION", "x")
    # OIDC_CLIENT_ID and OIDC_CLIENT_SECRET intentionally unset
    with pytest.raises(ValueError, match="OIDC_CLIENT_ID.*OIDC_CLIENT_SECRET"):
        require_http_env_vars()
