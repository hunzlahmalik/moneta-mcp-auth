"""Generic runtime helpers shared by every Moneta MCP server.

Port resolution, CORS origin parsing, server-mode enum, env-var truthiness,
and the production-storage warning. None of these are FastMCP- or
Cognito-specific — they're just the plumbing every MCP server re-implements
identically.
"""

from __future__ import annotations

import os
from collections.abc import Sequence
from enum import Enum

from fastmcp.utilities.logging import get_logger

logger = get_logger(__name__)

DEFAULT_HTTP_PORT = 8211

REQUIRED_HTTP_ENV_VARS: tuple[str, ...] = (
    "MCP_BASE_URL",
    "COGNITO_USER_POOL_ID",
    "COGNITO_AWS_REGION",
    "OIDC_CLIENT_ID",
    "OIDC_CLIENT_SECRET",
)

# Default — covers Claude Desktop, Cursor, and MCP Inspector on a developer
# laptop. Non-localhost MCP clients (e.g. third-party AI apps) must be added
# via MCP_ALLOWED_CLIENT_REDIRECT_URIS to register at /register (DCR shim).
DEFAULT_ALLOWED_CLIENT_REDIRECT_URIS: tuple[str, ...] = (
    "http://localhost:*/*",
    "http://127.0.0.1:*/*",
)

_TRUTHY_ENV_VALUES: frozenset[str] = frozenset({"1", "true", "yes", "on"})


class ServerMode(str, Enum):
    """Transport mode for an MCP server entry point."""

    STDIO = "stdio"
    HTTP = "http"


def env_flag(name: str, *, default: bool = False) -> bool:
    """Treat an env var as a boolean. Truthy: ``1``, ``true``, ``yes``, ``on``."""
    raw = os.getenv(name, "").strip().lower()
    if not raw:
        return default
    return raw in _TRUTHY_ENV_VALUES


def log_payloads_enabled() -> bool:
    """Whether the structured-logging middleware should include tool payloads.

    Defaults to ``False`` because tool inputs/outputs include chat prompts,
    document bodies, and base64-encoded uploads — logging those by default
    would leak sensitive user data and balloon log volume. Operators opt in
    via ``MCP_LOG_PAYLOADS=1`` for short debugging windows.
    """
    return env_flag("MCP_LOG_PAYLOADS")


def resolve_http_port(env_var: str = "MCP_HTTP_PORT", default: int = DEFAULT_HTTP_PORT) -> int:
    """Resolve the HTTP listener port from an env var.

    Garbage or out-of-range values fall back to ``default`` rather than
    crashing the container at boot — operators who mistype the env var
    get a usable server they can then reconfigure.
    """
    raw = os.getenv(env_var, "").strip()
    if not raw:
        return default
    try:
        port = int(raw)
    except ValueError:
        logger.warning("%s=%r is not an integer; using default %d", env_var, raw, default)
        return default
    if not (1 <= port <= 65535):
        logger.warning("%s=%d is out of range; using default %d", env_var, port, default)
        return default
    return port


def resolve_cors_origins(env_var: str = "MCP_ALLOWED_ORIGINS") -> list[str]:
    """Parse a comma-separated CORS origin list; fall back to ``['*']``.

    In production this still defaults to ``['*']`` but emits a warning so
    operators can tighten CORS by setting explicit origins.
    """
    raw = os.getenv(env_var, "").strip()
    env = os.getenv("MCP_ENV", "development").strip().lower()

    if raw:
        origins = [o.strip() for o in raw.split(",") if o.strip()]
        if origins:
            if env == "production" and "*" in origins:
                logger.warning(
                    "%s contains '*' in production — tighten to explicit origins before public exposure",
                    env_var,
                )
            return origins

    if env == "production":
        logger.warning(
            "%s is unset in production — defaulting to '*'. Set %s to restrict CORS.",
            env_var,
            env_var,
        )
    return ["*"]


def resolve_allowed_client_redirect_uris(
    env_var: str = "MCP_ALLOWED_CLIENT_REDIRECT_URIS",
    defaults: Sequence[str] = DEFAULT_ALLOWED_CLIENT_REDIRECT_URIS,
) -> list[str]:
    """Parse the DCR redirect-URI allow-list.

    Unset/empty → ``defaults`` (localhost only). Operators opt in to broader
    allow-lists by listing specific patterns — do not allow arbitrary redirect
    URIs, they let an attacker DCR-register a malicious client and exfiltrate
    user tokens once the user authorizes.
    """
    raw = os.getenv(env_var, "").strip()
    if not raw:
        return list(defaults)

    allowed = [uri.strip() for uri in raw.split(",") if uri.strip()]
    if not allowed:
        return list(defaults)

    return allowed


def warn_if_storage_missing_in_production(env_var: str = "MCP_OAUTH_STORAGE_URL") -> None:
    """Warn when running in production without external OAuth-state storage.

    Without ``MCP_OAUTH_STORAGE_URL`` set, FastMCP keeps OAuth state in an
    encrypted file tree on the container's writable layer. That state is
    wiped on container recreation, forcing every MCP client to re-OAuth.
    Warn but don't block — someone running an MCP image for evaluation
    shouldn't be forced to stand up Valkey first.
    """
    env = os.getenv("MCP_ENV", "development").strip().lower()
    if env != "production":
        return
    if os.getenv(env_var, "").strip():
        return
    logger.warning(
        "%s is unset in production — OAuth state will live on the container "
        "filesystem and be lost on container recreation. Point this at a "
        "Valkey/Redis URL (e.g. redis://valkey:6379/11) for persistent, "
        "multi-replica-safe storage.",
        env_var,
    )


def require_http_env_vars(names: Sequence[str] = REQUIRED_HTTP_ENV_VARS) -> None:
    """Raise if any of the required HTTP-mode env vars are unset.

    Called by consumer entry points before they boot the HTTP server, so a
    missing var shows up as a clear startup error rather than an opaque
    KeyError deep in provider construction.
    """
    missing = [name for name in names if not os.getenv(name)]
    if missing:
        raise ValueError("http mode is missing required env vars: " + ", ".join(missing))
