# Contributing to moneta-mcp-auth

Shared scaffolding for Moneta MCP servers — kept small on purpose. Most
changes will land here, then ripple to consumers (e.g. `surfsense-mcp-server`)
when they pin a new version.

## Local development

```bash
uv venv
uv sync --all-extras

uv run pytest -q                     # Tests
uv run ruff check moneta_mcp_auth tests
uv run ruff format moneta_mcp_auth tests
```

CI runs the same three commands plus a build-clean wheel check (`python -m
build` + grep METADATA for path-style requirements). Run them locally before
opening a PR.

## Semver policy

- **Pre-1.0 (`0.x`)**: a breaking change to the public API in
  `moneta_mcp_auth/__init__.py.__all__` bumps the **minor** version
  (`0.1.x` → `0.2.0`). Consumers pin `>=0.1.0,<0.2.0` so a minor bump
  forces them to opt in.
- **Post-1.0**: standard semver — breaking changes bump major.
- Adding a new exported symbol or a new optional kwarg with a backward-
  compatible default is a **patch** bump.
- Anything internal (`_*` prefix, files not re-exported in `__init__.py`)
  can change without a version bump.

## What counts as a breaking change

- Removing or renaming any function/class/constant in `__all__`.
- Changing required parameter names, types, or order on any exported function.
- Tightening a type that consumers may already be using more loosely.
- Switching a default value in a way that changes runtime behavior of the
  Cognito provider, OAuth state storage, or claim extraction.
- Bumping the minimum supported `fastmcp` major version.
- Removing or renaming an env var the lib reads.

## Release process

The lib publishes to PyPI on manual workflow dispatch. The first publish
must use a token (the project doesn't exist on PyPI yet); subsequent
publishes use Trusted Publishing (OIDC) — no token in repo secrets.

### One-time PyPI setup (only before the first publish)

1. Reserve `moneta-mcp-auth` on PyPI by uploading `0.0.1` from a local
   machine: `python -m build && twine upload --repository pypi dist/*`
   (use a personal account; transfer ownership later if needed).
   Alternative: ask someone with the `pressingly`/`arbisoft` org PyPI
   account to do the first upload.
2. On pypi.org → moneta-mcp-auth project → Publishing → Add a Trusted
   Publisher:
   - **Owner**: `arbisoft`
   - **Repository name**: `moneta-mcp-auth`
   - **Workflow filename**: `publish-pypi.yml`
   - **Environment name**: `pypi`
3. In the GitHub repo: Settings → Environments → New environment named
   `pypi`. Optional: add required reviewers for production gating.
4. Yank the `0.0.1` placeholder from PyPI.

### Per-release

1. Bump `version` in `pyproject.toml` (semver per policy above).
2. Update `README.md` version-compatibility table if the supported
   `fastmcp` range changed.
3. Commit + push to `main`.
4. GitHub → Actions → "Publish moneta-mcp-auth to PyPI" → **Run workflow**.
5. Workflow builds, validates wheel METADATA is clean, publishes via OIDC,
   creates a GitHub Release tagged `v<version>`.
6. Notify consumer maintainers (currently surfsense-mcp-server) so they
   can bump their pin if the change is breaking.

## PR checklist

- [ ] Tests pass: `uv run pytest -q`
- [ ] Ruff clean: `uv run ruff check moneta_mcp_auth tests && uv run ruff format --check moneta_mcp_auth tests`
- [ ] If touching public API: bump `version` per semver policy
- [ ] If env var added/renamed: README updated; semver judged accordingly
- [ ] If a new public function: re-exported in `moneta_mcp_auth/__init__.py.__all__`
