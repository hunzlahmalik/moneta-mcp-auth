"""AWS Cognito provider factory + one-shot HTTP-mode FastMCP server.

``AWSCognitoProvider`` makes the MCP service a full OAuth 2.0 authorization
server (via OAuthProxy / OIDCProxy). It publishes RFC 7591 + RFC 8414 +
RFC 9728 discovery, implements the ``/register`` DCR shim backed by the
pre-registered Cognito app client, and proxies ``/authorize`` /
``/auth/callback`` / ``/token`` to Cognito. MCP clients (Claude Desktop,
Cursor) discover all of this automatically and run the OAuth flow without
any manual Bearer paste.

The same Cognito access token the client obtains is then Bearer-validated
via Cognito's JWKS on every request to ``/mcp``; tools read the validated
token's claims via ``get_access_token()`` and inject a trusted identity
header (default: ``X-Auth-Request-User`` from the ``username`` claim) when
calling the upstream backend on the internal docker network.

This module wraps the construction so a new MCP server gets the right
defaults (Moneta env-var conventions, Cognito User Pool quirks) for free.
"""

from __future__ import annotations

import os
from collections.abc import Callable, Sequence
from typing import Any

from fastmcp import FastMCP
from fastmcp.server.auth.providers.aws import AWSCognitoProvider
from fastmcp.server.middleware.logging import StructuredLoggingMiddleware
from key_value.aio.protocols.key_value import AsyncKeyValue
from mcp.types import Icon

from moneta_mcp_auth.runtime import (
    log_payloads_enabled,
    resolve_allowed_client_redirect_uris,
)
from moneta_mcp_auth.storage import build_oauth_storage


def build_cognito_provider(
    *,
    base_url: str | None = None,
    redirect_path: str = "/auth/callback",
    required_scopes: Sequence[str] = ("openid",),
    forward_resource: bool = False,
    allowed_client_redirect_uris: Sequence[str] | None = None,
    client_storage: AsyncKeyValue | None = None,
    extra_provider_kwargs: dict[str, Any] | None = None,
) -> AWSCognitoProvider:
    """Build an ``AWSCognitoProvider`` from Moneta env conventions.

    Reads from env by default but every value is overridable for tests and
    embedded use:

    | Env var | Maps to |
    |---|---|
    | ``COGNITO_USER_POOL_ID`` | ``user_pool_id`` |
    | ``COGNITO_AWS_REGION`` | ``aws_region`` |
    | ``OIDC_CLIENT_ID`` | ``client_id`` |
    | ``OIDC_CLIENT_SECRET`` | ``client_secret`` |
    | ``MCP_BASE_URL`` | ``base_url`` (only when not passed in) |
    | ``MCP_ALLOWED_CLIENT_REDIRECT_URIS`` | ``allowed_client_redirect_uris`` |
    | ``MCP_OAUTH_STORAGE_URL`` | ``client_storage`` (Valkey/Redis) |

    ``forward_resource=False`` is the lib's default because Cognito User
    Pools don't honour RFC 8707 Resource Indicators the way the spec
    requires — forwarding ``resource`` on ``/authorize`` without it being
    echoed on ``/token`` causes Cognito to return ``invalid_grant`` on the
    token exchange. MCP clients still send ``resource`` to FastMCP; we just
    don't pass it through to the upstream IdP. For a generic OIDC IdP a
    future ``build_oidc_provider`` helper would default this to ``True``.

    ``client_storage=None`` keeps FastMCP's default encrypted file store —
    fine for single-replica eval; not safe for production. See
    :func:`moneta_mcp_auth.storage.build_oauth_storage`.
    """
    resolved_redirects = (
        list(allowed_client_redirect_uris)
        if allowed_client_redirect_uris is not None
        else resolve_allowed_client_redirect_uris()
    )
    resolved_storage = client_storage if client_storage is not None else build_oauth_storage()

    kwargs: dict[str, Any] = {
        "user_pool_id": os.environ["COGNITO_USER_POOL_ID"],
        "aws_region": os.environ["COGNITO_AWS_REGION"],
        "client_id": os.environ["OIDC_CLIENT_ID"],
        "client_secret": os.environ["OIDC_CLIENT_SECRET"],
        "base_url": base_url if base_url is not None else os.environ["MCP_BASE_URL"],
        "redirect_path": redirect_path,
        "required_scopes": list(required_scopes),
        "allowed_client_redirect_uris": resolved_redirects,
        "forward_resource": forward_resource,
        "client_storage": resolved_storage,
    }
    if extra_provider_kwargs:
        kwargs.update(extra_provider_kwargs)

    return AWSCognitoProvider(**kwargs)


def build_cognito_mcp(
    *,
    server_name: str,
    register_tools: Callable[[FastMCP], None],
    instructions: str | None = None,
    icons: Sequence[Icon] | None = None,
    website_url: str | None = None,
    extra_middleware: Sequence[Any] = (),
    include_payload_logging: bool | None = None,
    provider_overrides: dict[str, Any] | None = None,
) -> FastMCP:
    """One-call HTTP-mode FastMCP server wired with Cognito SSO.

    Equivalent to:

    1. ``build_cognito_provider(**(provider_overrides or {}))``
    2. ``FastMCP(server_name, ..., auth=provider)``
    3. ``mcp.add_middleware(StructuredLoggingMiddleware(include_payloads=...))``
    4. each entry of ``extra_middleware`` (in order)
    5. ``register_tools(mcp)``

    ``include_payload_logging`` defaults to :func:`log_payloads_enabled`
    (env-driven via ``MCP_LOG_PAYLOADS``). Pass ``True``/``False`` to
    override, e.g. for tests.
    """
    provider = build_cognito_provider(**(provider_overrides or {}))

    fastmcp_kwargs: dict[str, Any] = {"auth": provider}
    if instructions is not None:
        fastmcp_kwargs["instructions"] = instructions
    if icons is not None:
        fastmcp_kwargs["icons"] = list(icons)
    if website_url is not None:
        fastmcp_kwargs["website_url"] = website_url

    mcp = FastMCP(server_name, **fastmcp_kwargs)

    payload_logging = log_payloads_enabled() if include_payload_logging is None else include_payload_logging
    mcp.add_middleware(StructuredLoggingMiddleware(include_payloads=payload_logging))
    for mw in extra_middleware:
        mcp.add_middleware(mw)

    register_tools(mcp)
    return mcp
