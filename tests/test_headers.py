"""Tests for ``moneta_mcp_auth.headers``.

Cover:

- ``request_token`` returns ``None`` outside an HTTP scope.
- ``extract_header_from_token`` builds the right dict, honours configurable
  claim/header names, raises on missing/non-string claim.
- ``make_header_extractor`` produces a closure that returns ``None`` outside
  an HTTP scope and the dict otherwise.
"""

from __future__ import annotations

import time

import pytest
from fastmcp.server.auth.auth import AccessToken
from mcp.server.auth.middleware.auth_context import auth_context_var
from mcp.server.auth.middleware.bearer_auth import AuthenticatedUser

from moneta_mcp_auth import headers as headers_mod
from moneta_mcp_auth.headers import (
    extract_header_from_token,
    make_header_extractor,
    request_token,
)


def _set_request_token(token: AccessToken):
    return auth_context_var.set(AuthenticatedUser(token))


def _reset_request_token(reset_token) -> None:
    auth_context_var.reset(reset_token)


def _make_token(claims: dict) -> AccessToken:
    return AccessToken(
        token="cognito-access-token-zzz",
        client_id="mcp-client",
        scopes=["openid"],
        expires_at=int(time.time() + 3600),
        claims=claims,
    )


# ---------------------------------------------------------------------------
# request_token
# ---------------------------------------------------------------------------


def test_request_token_returns_none_outside_request_scope() -> None:
    """Stdio mode never has a FastMCP HTTP scope; the wrapper must swallow
    the underlying RuntimeError to return ``None``."""
    assert request_token() is None


def test_request_token_returns_access_token_inside_scope() -> None:
    token = _make_token({"sub": "abc-1234", "username": "alice"})
    reset = _set_request_token(token)
    try:
        assert request_token() is token
    finally:
        _reset_request_token(reset)


# ---------------------------------------------------------------------------
# extract_header_from_token
# ---------------------------------------------------------------------------


def test_extract_default_username_claim() -> None:
    token = _make_token({"sub": "abc-1234", "username": "alice"})
    assert extract_header_from_token(token) == {"X-Auth-Request-User": "alice"}


def test_extract_honours_custom_claim_and_header() -> None:
    token = _make_token({"sub": "abc-1234", "email": "alice@example.com"})
    result = extract_header_from_token(token, claim="email", header="X-Auth-Request-Email")
    assert result == {"X-Auth-Request-Email": "alice@example.com"}


def test_extract_raises_when_claim_missing() -> None:
    token = _make_token({"sub": "abc-1234"})
    with pytest.raises(RuntimeError, match="'username' claim missing"):
        extract_header_from_token(token)


def test_extract_raises_when_claim_empty_string() -> None:
    token = _make_token({"sub": "abc-1234", "username": ""})
    with pytest.raises(RuntimeError, match="'username' claim missing"):
        extract_header_from_token(token)


def test_extract_raises_when_claim_wrong_type() -> None:
    """A claim provider that hands us a non-string value (e.g. a list) should
    raise rather than coerce — wrong type usually means a pool-config problem
    the operator needs to fix."""
    token = _make_token({"sub": "abc-1234", "username": ["alice"]})
    with pytest.raises(RuntimeError, match="'username' claim missing"):
        extract_header_from_token(token)


def test_extract_raises_when_claims_dict_empty() -> None:
    token = _make_token({})
    with pytest.raises(RuntimeError, match="'username' claim missing"):
        extract_header_from_token(token)


def test_extract_error_message_quotes_custom_claim_name() -> None:
    """Operators should see the actual claim name they configured in the error."""
    token = _make_token({"sub": "abc-1234"})
    with pytest.raises(RuntimeError, match="'preferred_username' claim missing"):
        extract_header_from_token(token, claim="preferred_username")


# ---------------------------------------------------------------------------
# make_header_extractor
# ---------------------------------------------------------------------------


def test_extractor_returns_none_outside_request_scope() -> None:
    extractor = make_header_extractor()
    assert extractor() is None


def test_extractor_returns_dict_inside_request_scope() -> None:
    token = _make_token({"sub": "abc-1234", "username": "bob"})
    reset = _set_request_token(token)
    try:
        extractor = make_header_extractor()
        assert extractor() == {"X-Auth-Request-User": "bob"}
    finally:
        _reset_request_token(reset)


def test_extractor_uses_configured_claim_and_header() -> None:
    token = _make_token({"sub": "abc-1234", "email": "carol@example.com"})
    reset = _set_request_token(token)
    try:
        extractor = make_header_extractor(claim="email", header="X-Forwarded-Email")
        assert extractor() == {"X-Forwarded-Email": "carol@example.com"}
    finally:
        _reset_request_token(reset)


def test_module_exposes_default_constants() -> None:
    """Consumers should be able to refer to the defaults without magic strings."""
    assert headers_mod.DEFAULT_CLAIM == "username"
    assert headers_mod.DEFAULT_HEADER == "X-Auth-Request-User"
