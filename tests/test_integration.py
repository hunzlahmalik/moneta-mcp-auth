"""Integration tests covering the cognito + http_app + headers chain end-to-end.

The unit tests in ``test_storage`` / ``test_headers`` / ``test_runtime`` /
``test_logging`` / ``test_http_app`` cover each module in isolation. These
tests verify they fit together: a single ``build_cognito_mcp(...) ``
followed by ``build_http_app(...)`` produces a working Starlette app that
mounts the MCP endpoints, exposes ``/healthz``, wires the
``AWSCognitoProvider`` with the right kwargs, and that tools registered via
the ``register_tools`` callback can read the validated token's claims via
the lib's helper.
"""

from __future__ import annotations

import time

import httpx
import pytest
from fastmcp import FastMCP
from fastmcp.server.auth.auth import AccessToken
from fastmcp.server.auth.providers.aws import AWSCognitoProvider
from mcp.server.auth.middleware.auth_context import auth_context_var
from mcp.server.auth.middleware.bearer_auth import AuthenticatedUser
from starlette.applications import Starlette
from starlette.routing import Mount

from moneta_mcp_auth import (
    build_cognito_mcp,
    build_cognito_provider,
    build_http_app,
    extract_header_from_token,
    request_token,
)

# ---------------------------------------------------------------------------
# Cognito discovery is a sync httpx.get inside OIDCProxy.__init__ — stub it
# so tests don't hit the real Cognito service.
# ---------------------------------------------------------------------------


@pytest.fixture
def stub_cognito_discovery(monkeypatch):
    """Patch ``httpx.get`` so AWSCognitoProvider's OIDC discovery returns a static doc."""
    pool_url = "https://cognito-idp.ap-southeast-1.amazonaws.com/ap-southeast-1_TEST123"
    discovery_doc = {
        "issuer": pool_url,
        "authorization_endpoint": f"{pool_url}/oauth2/authorize",
        "token_endpoint": f"{pool_url}/oauth2/token",
        "jwks_uri": f"{pool_url}/.well-known/jwks.json",
        "response_types_supported": ["code"],
        "subject_types_supported": ["public"],
        "id_token_signing_alg_values_supported": ["RS256"],
    }

    def _stub(url, **_kwargs):
        return httpx.Response(200, json=discovery_doc, request=httpx.Request("GET", url))

    monkeypatch.setattr(httpx, "get", _stub)


@pytest.fixture
def cognito_env(monkeypatch):
    """Set the env vars build_cognito_provider expects."""
    monkeypatch.setenv("COGNITO_USER_POOL_ID", "ap-southeast-1_TEST123")
    monkeypatch.setenv("COGNITO_AWS_REGION", "ap-southeast-1")
    monkeypatch.setenv("OIDC_CLIENT_ID", "test-client-id")
    monkeypatch.setenv("OIDC_CLIENT_SECRET", "test-client-secret")
    monkeypatch.setenv("MCP_BASE_URL", "https://mcp.test.example.com")


# ---------------------------------------------------------------------------
# build_cognito_provider — wires env vars + Moneta defaults onto AWSCognitoProvider
# ---------------------------------------------------------------------------


def test_build_cognito_provider_uses_env_defaults(stub_cognito_discovery, cognito_env):
    provider = build_cognito_provider()
    assert isinstance(provider, AWSCognitoProvider)
    assert provider._redirect_path == "/auth/callback"
    assert provider._forward_resource is False
    # No MCP_ALLOWED_CLIENT_REDIRECT_URIS set → localhost-only defaults.
    assert provider._allowed_client_redirect_uris == [
        "http://localhost:*/*",
        "http://127.0.0.1:*/*",
    ]


def test_build_cognito_provider_kwarg_overrides_env(stub_cognito_discovery, cognito_env):
    """Explicit kwargs win over env vars (lets tests + embedded use override)."""
    provider = build_cognito_provider(
        base_url="https://override.example",
        redirect_path="/custom/cb",
        allowed_client_redirect_uris=["cursor://*"],
    )
    assert provider._redirect_path == "/custom/cb"
    assert provider._allowed_client_redirect_uris == ["cursor://*"]


def test_build_cognito_provider_forwards_client_storage(stub_cognito_discovery, cognito_env, monkeypatch):
    """The storage object reaches AWSCognitoProvider as ``client_storage``.

    Without forwarding, the provider keeps its default file store and refresh
    tokens vanish on container recreation. We patch the constructor and assert
    on the kwarg rather than wiring up real Valkey.
    """
    captured: dict[str, object] = {}

    def fake_init(self, **kwargs):
        captured.update(kwargs)
        raise RuntimeError("stop after constructor capture")

    monkeypatch.setattr(AWSCognitoProvider, "__init__", fake_init)

    sentinel = object()
    with pytest.raises(RuntimeError, match="stop after constructor capture"):
        build_cognito_provider(client_storage=sentinel)

    assert captured.get("client_storage") is sentinel


# ---------------------------------------------------------------------------
# build_cognito_mcp — composes provider + StructuredLoggingMiddleware + tools
# ---------------------------------------------------------------------------


def _stub_register_tools(mcp: FastMCP) -> None:
    @mcp.tool()
    def whoami() -> str:
        """Return the X-Auth-Request-User header value the lib would inject."""
        token = request_token()
        if token is None:
            return "no-auth-context"
        return extract_header_from_token(token)["X-Auth-Request-User"]


def test_build_cognito_mcp_returns_fastmcp_with_provider(stub_cognito_discovery, cognito_env):
    mcp = build_cognito_mcp(
        server_name="test-server (http)",
        register_tools=_stub_register_tools,
    )
    assert isinstance(mcp, FastMCP)
    assert isinstance(mcp.auth, AWSCognitoProvider)


def test_build_cognito_mcp_passes_extra_middleware(stub_cognito_discovery, cognito_env, monkeypatch):
    """``extra_middleware=`` instances are added (in order) after the structured-log one.

    FastMCP doesn't expose its middleware list on a stable public attribute,
    so we patch ``FastMCP.add_middleware`` and observe what's passed in.
    """
    captured: list[object] = []

    real_add = FastMCP.add_middleware

    def recording_add(self, middleware):
        captured.append(middleware)
        return real_add(self, middleware)

    monkeypatch.setattr(FastMCP, "add_middleware", recording_add)

    class Marker:
        def __init__(self, name: str) -> None:
            self.name = name

    first, second = Marker("first"), Marker("second")
    build_cognito_mcp(
        server_name="t",
        register_tools=_stub_register_tools,
        extra_middleware=[first, second],
    )

    # The lib adds StructuredLoggingMiddleware first, then the extras in order.
    extras_in_order = [m for m in captured if isinstance(m, Marker)]
    assert extras_in_order == [first, second]


# ---------------------------------------------------------------------------
# build_http_app over a real build_cognito_mcp result
# ---------------------------------------------------------------------------


def test_full_chain_produces_starlette_with_healthz_and_mcp_mount(stub_cognito_discovery, cognito_env):
    mcp = build_cognito_mcp(server_name="t", register_tools=_stub_register_tools)
    app = build_http_app(mcp)
    assert isinstance(app, Starlette)

    healthz_paths = {getattr(r, "path", None) for r in app.routes}
    assert "/healthz" in healthz_paths

    mounts = [r for r in app.routes if isinstance(r, Mount)]
    assert mounts, "expected a Mount for the FastMCP app"
    # The lib mounts FastMCP at '/' (Mount.path is "" for root mounts).
    assert any(getattr(m, "path", None) == "" for m in mounts)


def test_healthz_returns_ok_via_test_client(stub_cognito_discovery, cognito_env):
    """Live HTTP probe: /healthz must return 200 even without auth."""
    from starlette.testclient import TestClient

    mcp = build_cognito_mcp(server_name="t", register_tools=_stub_register_tools)
    app = build_http_app(mcp)
    with TestClient(app) as client:
        response = client.get("/healthz")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_well_known_oauth_metadata_is_published(stub_cognito_discovery, cognito_env):
    """AWSCognitoProvider publishes RFC 8414 + RFC 9728 endpoints natively.

    Lib regression: if ``build_http_app`` ever stops mounting the FastMCP app
    at ``/``, the well-known endpoints become unreachable and MCP clients
    can't discover the auth flow. This test catches that.
    """
    from starlette.testclient import TestClient

    mcp = build_cognito_mcp(server_name="t", register_tools=_stub_register_tools)
    app = build_http_app(mcp)
    with TestClient(app) as client:
        meta = client.get("/.well-known/oauth-authorization-server")

    assert meta.status_code == 200
    body = meta.json()
    # Minimum required fields for RFC 8414 discovery:
    assert "issuer" in body
    assert "authorization_endpoint" in body
    assert "token_endpoint" in body


# ---------------------------------------------------------------------------
# Headers helper, exercised via a real auth_context (the wiring tools depend on)
# ---------------------------------------------------------------------------


def _make_token(claims: dict) -> AccessToken:
    return AccessToken(
        token="cognito-access-token-zzz",
        client_id="mcp-client",
        scopes=["openid"],
        expires_at=int(time.time() + 3600),
        claims=claims,
    )


def test_extract_header_inside_request_scope_returns_username():
    """Tools call ``request_token()`` to read the validated token; the lib's
    extractor must produce the right header from it. Exercises the same path
    that runs on a real /mcp request, just with a hand-set auth context."""
    token = _make_token({"sub": "abc-1234", "username": "alice"})
    reset = auth_context_var.set(AuthenticatedUser(token))
    try:
        in_scope = request_token()
        assert in_scope is token
        assert extract_header_from_token(in_scope) == {"X-Auth-Request-User": "alice"}
    finally:
        auth_context_var.reset(reset)
