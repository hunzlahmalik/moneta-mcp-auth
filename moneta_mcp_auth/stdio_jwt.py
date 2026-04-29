"""Universal stdio-mode JWT-from-env helper.

In stdio mode the MCP server is a subprocess of a single user's MCP client
(Claude Desktop, Cursor) on a developer laptop. There's no FastMCP HTTP
auth context, so the server reads its upstream credential from an env var
the user populates.

This module ships only the simplest, universally-applicable form: read a
JWT from an env var and return it verbatim. Backend-specific flows
(email/password login + caching, refresh-token rotation, mTLS) live in
the consuming MCP server, since the login URL, payload shape, and cache
TTL all vary per backend.
"""

from __future__ import annotations

import os


def resolve_jwt_from_env(env_var: str = "MCP_UPSTREAM_JWT") -> str | None:
    """Return the JWT value of ``env_var``, or ``None`` if unset/blank.

    Whitespace-only values are treated as unset so an empty Docker secret
    or a typo in compose env doesn't propagate ``" "`` as a fake token.
    """
    raw = os.getenv(env_var, "").strip()
    return raw or None
