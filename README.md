# moneta-mcp-auth

Shared mPass / AWS Cognito SSO scaffolding for Moneta MCP servers.

Wraps FastMCP v3's `AWSCognitoProvider` with the wiring every Moneta MCP server
re-implements identically — Valkey/Redis OAuth state storage, identity-claim →
`X-Auth-Request-User` header extraction, Starlette + CORS + `/healthz` boilerplate,
JSON logging, and port/env helpers — so a new MCP server only writes its tools
and a thin entry point.

The first consumer is `surfsense-mcp-server`. Future MCP servers (plane-mcp,
outline-mcp, penpot-mcp) drop this in instead of re-implementing the auth layer.

## Install

```bash
uv add moneta-mcp-auth
```

## Minimal usage

```python
from moneta_mcp_auth import (
    ServerMode, build_cognito_mcp, build_http_app,
    configure_json_logging, resolve_http_port, resolve_log_level,
    warn_if_storage_missing_in_production,
)
import logging, sys, uvicorn

def main() -> None:
    configure_json_logging()
    if (sys.argv[1:] or ["stdio"])[0] != "http":
        # ...your stdio FastMCP server...
        return
    warn_if_storage_missing_in_production()
    mcp = build_cognito_mcp(server_name="My MCP Server", register_tools=register_tools)
    app = build_http_app(mcp)
    uvicorn.run(app, host="0.0.0.0", port=resolve_http_port(),
                log_level=logging.getLevelName(resolve_log_level()).lower(),
                access_log=False)
```

## Required environment variables (HTTP mode)

| Var | Purpose |
|---|---|
| `COGNITO_USER_POOL_ID` | Cognito user pool ID |
| `COGNITO_AWS_REGION` | AWS region of the pool |
| `OIDC_CLIENT_ID` | Cognito app client ID |
| `OIDC_CLIENT_SECRET` | Cognito app client secret |
| `MCP_BASE_URL` | This MCP server's public base URL |

## Optional

| Var | Default | Purpose |
|---|---|---|
| `MCP_HTTP_PORT` | `8211` | Listener port |
| `MCP_ALLOWED_CLIENT_REDIRECT_URIS` | localhost only | Comma-separated DCR redirect allow-list |
| `MCP_OAUTH_STORAGE_URL` | _unset → file store_ | `redis://host:port/db` for shared/persistent OAuth state |
| `MCP_ALLOWED_ORIGINS` | `*` | Comma-separated CORS origins |
| `MCP_ENV` | `development` | `production` switches log level + warn-on-missing-storage |
| `MCP_LOG_LEVEL` | env-derived | Explicit override (DEBUG/INFO/WARNING/ERROR/CRITICAL) |
| `MCP_LOG_PAYLOADS` | `0` | Set to `1` to log tool input/output payloads (sensitive!) |

## OAuth state storage

`AWSCognitoProvider` keeps six collections of OAuth state. Two backends:

- **Default** — encrypted file tree under `~/.local/share/fastmcp/oauth-proxy/`.
  Single-replica only; wiped on container recreation.
- **Production** — Valkey/Redis (`MCP_OAUTH_STORAGE_URL=redis://host:port/db`).
  Fernet-wrapped with a key derived from `OIDC_CLIENT_SECRET`. Survives
  container recreation; multi-replica safe.

**Eviction caveat.** Valkey/Redis instances configured with
`--maxmemory-policy allkeys-lru` can evict refresh tokens regardless of TTL
under memory pressure. For high-traffic deployments either bump `--maxmemory`
or switch to `volatile-lru`. (Per-DB eviction policies are not a feature of
Valkey/Redis.)

## Cognito-specific quirks

- `forward_resource=False` is the lib's default for `build_cognito_provider`.
  RFC 8707 Resource Indicators are optional in spec but Cognito User Pools
  reject them at `/token` (returning `invalid_grant`). For a generic OIDC IdP
  you'd default this to `True`.
- AWS Cognito has no native Dynamic Client Registration. FastMCP's DCR shim
  proxies `POST /register` over the pre-registered Cognito app client.
- The lib never forwards the Cognito access token to your upstream backend.
  Use `extract_header_from_token` to pull the `username` (or any other) claim
  off the validated token and inject it as a trusted header — your backend
  must then trust that header on its internal-network boundary.

## Version compatibility

| `moneta-mcp-auth` | `fastmcp` | `surfsense-mcp-server` | Notes |
|---|---|---|---|
| `0.1.x` | `>=3.2,<4` | `0.1.x` | Initial release. |

The lib follows semver; pre-1.0, breaking changes bump the minor version
(`0.1.x → 0.2.0`) so consumer pins (`>=0.1.0,<0.2.0`) force an opt-in.

## Releasing

The lib publishes to PyPI on manual workflow dispatch via Trusted Publishing
(OIDC). Per-release flow:

1. Bump `version` in `pyproject.toml`.
2. Update the compatibility table above if the supported `fastmcp` range
   changed.
3. Commit + push to `main` (CI must be green).
4. GitHub → Actions → "Publish moneta-mcp-auth to PyPI" → **Run workflow**.
5. Workflow builds, validates wheel METADATA is clean, publishes via OIDC,
   creates a GitHub Release tagged `v<version>`.
6. Notify consumer maintainers if the change is breaking.

The first publish is bootstrap-only — see `CONTRIBUTING.md` for the
one-time PyPI Trusted Publishing setup.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md) for semver policy, local commands,
and PR checklist.

## License

MIT.
