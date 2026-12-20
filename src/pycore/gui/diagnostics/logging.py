"""Session-scoped GUI evidence sinks using pycore JSON Lines formatting."""

from __future__ import annotations

import logging
from collections.abc import Iterator
from contextlib import closing, contextmanager
from pathlib import Path
from typing import Any

from pycore.foundation.diagnostics import JsonLinesFormatter as BaseJsonLinesFormatter
from pycore.foundation.diagnostics import scalar_fields
from pycore.foundation.trace import TraceContext

_FIELDS = frozenset({"scenario", "pid", "hwnd", "exe", "step", "result", "code"})
_DETAILS = frozenset({
    "x", "y", "screen_x", "screen_y", "width", "height", "dpi", "result", "characters",
    "replace", "class_name", "client", "reason", "virtual_key", "ctrl", "shift",
    "alt", "count", "cancel", "diagnostic", "image",
})


class JsonLinesFormatter(BaseJsonLinesFormatter):
    def fields(self, record: logging.LogRecord) -> dict[str, Any]:
        event = {
            "time_unix_ms": int(record.created * 1000),
            "level": record.levelname,
            "logger": record.name,
            "event": getattr(record, "event", record.getMessage()),
            **scalar_fields(record.__dict__, _FIELDS),
        }
        if isinstance(details := getattr(record, "details", None), dict):
            event["details"] = scalar_fields(details, _DETAILS)
        return event


@contextmanager
def gui_logger(log_path: Path, *, verbose: bool = False) -> Iterator[logging.Logger]:
    """Own both sinks until all window and process cleanup has completed."""
    log_path.parent.mkdir(parents=True, exist_ok=True)
    trace = TraceContext.root()
    logger = logging.Logger(f"pycore.gui.{trace.trace_id}", logging.DEBUG)
    logger.propagate = False

    def attach_trace(record: logging.LogRecord) -> bool:
        record._pycore_trace = trace  # type: ignore[attr-defined]
        return True

    logger.addFilter(attach_trace)
    with closing(logging.FileHandler(log_path, encoding="utf-8")) as file_handler:
        file_handler.setFormatter(JsonLinesFormatter())
        logger.addHandler(file_handler)
        with closing(logging.StreamHandler()) as console:
            console.setLevel(logging.DEBUG if verbose else logging.INFO)
            console.setFormatter(JsonLinesFormatter())
            logger.addHandler(console)
            try:
                yield logger
            finally:
                logger.removeHandler(console)
                logger.removeHandler(file_handler)
