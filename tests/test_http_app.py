"""Smoke test for ``moneta_mcp_auth.http_app.build_http_app``.

The critical regression guard here is that ``Starlette(lifespan=...)`` receives
the *literal* ``header_app.lifespan`` attribute, not a lambda wrapping it.
FastMCP v3 relies on the underlying lifespan callable being the same identity
object so its session manager initializes correctly. Each call to
``mcp.http_app()`` returns a new closure, so we monkey-patch it to capture the
specific instance ``build_http_app`` constructed and assert identity against
that.
"""

from __future__ import annotations

import pytest
from fastmcp import FastMCP
from starlette.applications import Starlette
from starlette.routing import Mount

from moneta_mcp_auth.http_app import build_http_app


@pytest.fixture
def mcp() -> FastMCP:
    """Bare FastMCP instance — no auth, no tools. Enough to exercise the wrapper."""
    return FastMCP("test-server")


def test_build_http_app_returns_starlette(mcp: FastMCP) -> None:
    app = build_http_app(mcp)
    assert isinstance(app, Starlette)


def test_build_http_app_exposes_healthz(mcp: FastMCP) -> None:
    app = build_http_app(mcp)
    paths = {getattr(r, "path", None) for r in app.routes}
    assert "/healthz" in paths


def test_build_http_app_preserves_lifespan_identity(mcp: FastMCP, monkeypatch) -> None:
    """The literal ``header_app.lifespan`` reference must be passed through.

    A lambda wrapping it (or any callable that delegates) would break
    FastMCP v3's session-manager startup. Each ``mcp.http_app()`` call
    returns a new closure, so we patch the method to record the inner app
    ``build_http_app`` actually built and assert object identity against
    *that* lifespan.
    """
    real_http_app = mcp.http_app
    captured: dict[str, Starlette] = {}

    def recording_http_app(*args, **kwargs):
        inner = real_http_app(*args, **kwargs)
        captured["inner"] = inner
        return inner

    monkeypatch.setattr(mcp, "http_app", recording_http_app)

    app = build_http_app(mcp)
    inner = captured["inner"]
    assert app.router.lifespan_context is inner.lifespan


def test_build_http_app_passes_cors_to_inner_app(mcp: FastMCP, monkeypatch) -> None:
    """Explicit ``cors_origins`` flows through to the inner ``http_app`` call.

    The CORS middleware is mounted *inside* the FastMCP app (via the
    ``middleware=`` kwarg on ``http_app``), not on the outer Starlette
    wrapper, so the assertion has to inspect what we asked FastMCP for.
    """
    real_http_app = mcp.http_app
    captured: dict[str, object] = {}

    def recording_http_app(middleware=None, **kwargs):
        captured["middleware"] = list(middleware or [])
        captured["kwargs"] = kwargs
        return real_http_app(middleware=middleware, **kwargs)

    monkeypatch.setattr(mcp, "http_app", recording_http_app)

    build_http_app(mcp, cors_origins=["https://only-this-host.example"])

    middlewares = captured["middleware"]
    assert middlewares, "CORS middleware should have been forwarded"
    cors = middlewares[0]
    assert "CORSMiddleware" in cors.cls.__name__
    assert cors.kwargs.get("allow_origins") == ["https://only-this-host.example"]


def test_build_http_app_default_cors_uses_resolver(mcp: FastMCP, monkeypatch) -> None:
    """Without an explicit ``cors_origins`` arg the resolver is consulted."""
    monkeypatch.setenv("MCP_ALLOWED_ORIGINS", "https://a.example,https://b.example")

    real_http_app = mcp.http_app
    captured: dict[str, object] = {}

    def recording_http_app(middleware=None, **kwargs):
        captured["middleware"] = list(middleware or [])
        return real_http_app(middleware=middleware, **kwargs)

    monkeypatch.setattr(mcp, "http_app", recording_http_app)

    build_http_app(mcp)

    cors = captured["middleware"][0]
    assert cors.kwargs.get("allow_origins") == ["https://a.example", "https://b.example"]


def test_build_http_app_custom_healthz_path(mcp: FastMCP) -> None:
    app = build_http_app(mcp, healthz_path="/_health")
    paths = {getattr(r, "path", None) for r in app.routes}
    assert "/_health" in paths
    assert "/healthz" not in paths


def test_build_http_app_mounts_inner_at_root(mcp: FastMCP) -> None:
    """The MCP app must be mounted at ``/`` (so ``/mcp`` reaches FastMCP)."""
    app = build_http_app(mcp)
    mounts = [r for r in app.routes if isinstance(r, Mount)]
    assert any(getattr(m, "path", None) == "" for m in mounts), "expected a Mount at '/' (path='')"
