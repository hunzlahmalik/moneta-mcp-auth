"""moneta-mcp-auth — shared mPass / Cognito SSO scaffolding for Moneta MCP servers.

Public API. Anything not exported here is internal and may change without
a minor-version bump.
"""

from __future__ import annotations

from moneta_mcp_auth.cognito import build_cognito_mcp, build_cognito_provider
from moneta_mcp_auth.headers import (
    DEFAULT_CLAIM,
    DEFAULT_HEADER,
    extract_header_from_token,
    make_header_extractor,
    request_token,
)
from moneta_mcp_auth.http_app import build_http_app
from moneta_mcp_auth.logging import (
    JSONFormatter,
    configure_json_logging,
    resolve_log_level,
)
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
from moneta_mcp_auth.stdio_jwt import resolve_jwt_from_env
from moneta_mcp_auth.storage import (
    ValkeyConfig,
    build_oauth_storage,
    parse_storage_url,
)

__all__ = [
    "DEFAULT_ALLOWED_CLIENT_REDIRECT_URIS",
    "DEFAULT_CLAIM",
    "DEFAULT_HEADER",
    "DEFAULT_HTTP_PORT",
    "JSONFormatter",
    "REQUIRED_HTTP_ENV_VARS",
    "ServerMode",
    "ValkeyConfig",
    "build_cognito_mcp",
    "build_cognito_provider",
    "build_http_app",
    "build_oauth_storage",
    "configure_json_logging",
    "env_flag",
    "extract_header_from_token",
    "log_payloads_enabled",
    "make_header_extractor",
    "parse_storage_url",
    "request_token",
    "require_http_env_vars",
    "resolve_allowed_client_redirect_uris",
    "resolve_cors_origins",
    "resolve_http_port",
    "resolve_jwt_from_env",
    "resolve_log_level",
    "warn_if_storage_missing_in_production",
]

__version__ = "0.1.0"
