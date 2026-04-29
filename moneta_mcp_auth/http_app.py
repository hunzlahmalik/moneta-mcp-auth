"""Starlette wrapping for FastMCP's HTTP-mode app.

Wraps an authenticated FastMCP instance in a Starlette app that:

- adds CORS with the headers MCP requires,
- mounts a ``/healthz`` probe in front of the MCP routes,
- preserves the ``lifespan=header_app.lifespan`` invariant required by
  FastMCP v3 (a lambda wrapper here breaks startup).

``AWSCognitoProvider`` publishes ``/.well-known/oauth-protected-resource``
and ``/.well-known/oauth-authorization-server`` natively on the mounted
app, so we don't have to add them here.
"""

from __future__ import annotations

from collections.abc import Sequence

from fastmcp import FastMCP
from starlette.applications import Starlette
from starlette.middleware import Middleware
from starlette.middleware.cors import CORSMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import BaseRoute, Mount, Route

from moneta_mcp_auth.runtime import resolve_cors_origins

# Headers MCP clients always send / read on the wire. Hardcoded here because
# this is the MCP protocol surface, not application config.
_MCP_CORS_ALLOWED_HEADERS: tuple[str, ...] = (
    "mcp-protocol-version",
    "mcp-session-id",
    "Authorization",
    "Content-Type",
)
_MCP_CORS_EXPOSED_HEADERS: tuple[str, ...] = ("mcp-session-id",)


async def _healthz(_request: Request) -> JSONResponse:
    return JSONResponse({"status": "ok"})


def build_http_app(
    mcp: FastMCP,
    *,
    cors_origins: Sequence[str] | None = None,
    extra_routes: Sequence[BaseRoute] = (),
    healthz_path: str = "/healthz",
    stateless_http: bool = True,
) -> Starlette:
    """Wrap a FastMCP instance in a Starlette app ready for ``uvicorn.run()``.

    ``cors_origins`` defaults to :func:`resolve_cors_origins` (env-driven).
    ``extra_routes`` lets consumers prepend routes ahead of the MCP mount —
    rare, but useful for sidecar endpoints that need to bypass MCP auth.

    The crucial invariant: ``lifespan`` MUST be the literal
    ``header_app.lifespan`` attribute, not a lambda wrapping it. FastMCP v3
    relies on the underlying lifespan callable being the same identity object
    so its session manager initializes correctly. The smoke test in the lib's
    test suite asserts this identity holds.
    """
    origins = list(cors_origins) if cors_origins is not None else resolve_cors_origins()

    cors = [
        Middleware(
            CORSMiddleware,
            allow_origins=origins,
            allow_credentials=False,
            allow_methods=["*"],
            allow_headers=list(_MCP_CORS_ALLOWED_HEADERS),
            expose_headers=list(_MCP_CORS_EXPOSED_HEADERS),
        )
    ]
    header_app = mcp.http_app(middleware=cors, stateless_http=stateless_http)

    routes: list[BaseRoute] = [
        Route(healthz_path, _healthz, methods=["GET"]),
        *extra_routes,
        Mount("/", app=header_app),
    ]

    return Starlette(routes=routes, lifespan=header_app.lifespan)
