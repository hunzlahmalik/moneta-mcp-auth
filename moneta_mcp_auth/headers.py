"""HTTP-mode auth: derive a trusted identity header from the validated Cognito token.

In HTTP mode FastMCP's ``AWSCognitoProvider`` validates the inbound Bearer
against the Cognito user pool's JWKS and exposes the filtered claims via
``get_access_token()``. We never forward the Cognito Bearer to the upstream
backend — instead we extract a configurable claim (default: ``username``) and
inject it as a configurable header (default: ``X-Auth-Request-User``),
mirroring how oauth2-proxy fronts the Moneta web apps.

The upstream backend's middleware (e.g. SurfSense's ``ProxyAuthMiddleware``)
reads the header, optionally synthesizes an email from the username, and
auto-provisions/loads the user. The MCP → backend call therefore goes direct
on the docker network with no second OIDC round-trip.

This module is intentionally tiny: no I/O, no module-level state, no caches.
"""

from __future__ import annotations

from collections.abc import Callable

from fastmcp.server.auth.auth import AccessToken
from fastmcp.server.dependencies import get_access_token

DEFAULT_CLAIM = "username"
DEFAULT_HEADER = "X-Auth-Request-User"


def request_token() -> AccessToken | None:
    """Return the FastMCP-validated access token for the in-flight HTTP request.

    Returns ``None`` outside an HTTP request scope (i.e. in stdio mode), where
    ``get_access_token()`` raises ``RuntimeError`` because there's no auth
    context to read from. Consumers use the ``None`` return as the signal to
    fall back to a stdio-mode JWT.
    """
    try:
        return get_access_token()
    except RuntimeError:
        return None


def extract_header_from_token(
    token: AccessToken,
    *,
    claim: str = DEFAULT_CLAIM,
    header: str = DEFAULT_HEADER,
) -> dict[str, str]:
    """Build ``{<header>: <claim value>}`` from a validated access token.

    Raises ``RuntimeError`` with an actionable message if the requested claim
    is missing or non-string. We fail fast rather than silently send a request
    with no identity — a request with no header would be auto-provisioned as
    some other (anonymous-ish) user on the backend.
    """
    claims = token.claims or {}
    value = claims.get(claim)
    if not isinstance(value, str) or not value:
        raise RuntimeError(
            f"Cognito {claim!r} claim missing on validated token — cannot identify "
            f"the upstream user. Check the Cognito user pool's user_id_claim and that "
            f"AWSCognitoProvider is in use."
        )
    return {header: value}


def make_header_extractor(
    claim: str = DEFAULT_CLAIM,
    header: str = DEFAULT_HEADER,
) -> Callable[[], dict[str, str] | None]:
    """Return a closure that yields the header dict for the in-flight request.

    Returns ``None`` outside an HTTP request scope, so callers can use the
    closure as a single dispatch point that falls through to a stdio JWT
    path when there's no Cognito context.
    """

    def _extract() -> dict[str, str] | None:
        token = request_token()
        if token is None:
            return None
        return extract_header_from_token(token, claim=claim, header=header)

    return _extract
