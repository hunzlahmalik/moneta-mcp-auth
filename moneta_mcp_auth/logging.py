"""JSON logging for MCP servers.

FastMCP ships a Rich-formatted logger by default, which is great in a
developer terminal but produces ANSI escape sequences inside container
logs. This module swaps the Rich handler for a JSON formatter so log
aggregators (Loki, CloudWatch, Datadog) can index fields directly.

Side-effecting on import is *not* OK — importing the package must leave
global logging state untouched. Call :func:`configure_json_logging` from
your ``main()``, never at module top level.
"""

from __future__ import annotations

import json
import logging
import sys
from collections.abc import Sequence
from datetime import datetime, timezone

DEFAULT_LOGGER_NAMES: tuple[str, ...] = ("fastmcp",)

_VALID_LOG_LEVELS: dict[str, int] = {
    "DEBUG": logging.DEBUG,
    "INFO": logging.INFO,
    "WARNING": logging.WARNING,
    "ERROR": logging.ERROR,
    "CRITICAL": logging.CRITICAL,
}


class JSONFormatter(logging.Formatter):
    """JSON log formatter for structured logging."""

    def format(self, record: logging.LogRecord) -> str:
        log_entry = {
            "timestamp": datetime.fromtimestamp(record.created, tz=timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        if record.exc_info and record.exc_info[1]:
            log_entry["error"] = {
                "type": type(record.exc_info[1]).__name__,
                "message": str(record.exc_info[1]),
            }
        return json.dumps(log_entry)


def resolve_log_level(env_var: str = "MCP_LOG_LEVEL") -> int:
    """Pick the runtime log level from env vars.

    Resolution order:

    1. ``MCP_LOG_LEVEL`` (explicit override; case-insensitive).
    2. ``MCP_ENV=production`` → ``INFO`` (quieter for hosted deploys).
    3. Anything else (including ``development``) → ``DEBUG``.

    A bogus override (e.g. ``verbose``) logs a warning via the root
    logger and falls through to the env-derived default rather than
    blocking startup.
    """
    import os

    raw = os.getenv(env_var, "").strip().upper()
    if raw:
        if raw in _VALID_LOG_LEVELS:
            return _VALID_LOG_LEVELS[raw]
        # The fastmcp logger may not have its handlers attached yet at the
        # point this is called, so the warning rides on the root stderr
        # logger — visible regardless. ``logging.warning`` honours the
        # root logger's lazy-init basicConfig.
        logging.warning(
            "%s=%r is not a known level; expected one of %s. Falling back to MCP_ENV-derived default.",
            env_var,
            raw,
            ", ".join(_VALID_LOG_LEVELS),
        )

    env = os.getenv("MCP_ENV", "development").strip().lower()
    return logging.INFO if env == "production" else logging.DEBUG


def configure_json_logging(
    level: int | None = None,
    logger_names: Sequence[str] = DEFAULT_LOGGER_NAMES,
) -> None:
    """Replace the named loggers' handlers with a JSON formatter on stderr.

    Called from your ``main()`` entry point, not at import time — importing
    this module must not mutate global logging handlers (would leak across
    tests and any in-process consumer that imports the package).

    Pass additional logger names (e.g. ``("uvicorn", "uvicorn.error")``) for
    the HTTP path so uvicorn's own logs also land as JSON.
    """
    if level is None:
        level = resolve_log_level()

    for name in logger_names:
        target = logging.getLogger(name)
        for handler in target.handlers[:]:
            target.removeHandler(handler)
        handler = logging.StreamHandler(sys.stderr)
        handler.setFormatter(JSONFormatter())
        target.addHandler(handler)
        target.setLevel(level)
        target.propagate = False
