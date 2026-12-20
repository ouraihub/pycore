"""Structured JSON Lines logging for library callers."""

from __future__ import annotations

import logging
import os
import sys
from collections.abc import Iterable, MutableMapping
from dataclasses import dataclass
from threading import Lock
from typing import Any

from .diagnostics import JsonLinesFormatter, scalar_fields
from .errors import ConfigError
from .trace import TraceContext

_LEVELS = {name: logging.getLevelName(name) for name in (
    "DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL",
)}
_RESERVED = frozenset({"ts", "level", "module", "msg", "error_type", "trace_id",
                       "span_id", "parent_span_id"})
_FIELDS = frozenset({"event", "status", "code", "elapsed_ms", "count", "task_id",
                     "result_count", "attempt", "next_delay", "timeout", "reason"})
_lock = Lock()
_handler: logging.Handler | None = None


@dataclass(frozen=True, slots=True)
class LogLevel:
    """Effective severity and its configuration source."""

    name: str
    source: str


class _JsonFormatter(JsonLinesFormatter):
    def fields(self, record: logging.LogRecord) -> dict[str, Any]:
        return {
            "ts": self.formatTime(record, "%Y-%m-%dT%H:%M:%S"),
            "level": record.levelname.lower(),
            "module": record.name.removeprefix("pycore."),
            "msg": record.getMessage(),
            **getattr(record, "_pycore_fields", {}),
        }


def _configure(level: str | None, preference: str | None) -> LogLevel:
    root = logging.getLogger("pycore")
    if level is not None and level.upper() not in _LEVELS:
        raise ConfigError("Invalid explicit log level", field="log_level")
    global _handler
    if _handler is None:
        _handler = logging.StreamHandler(sys.stderr)
        _handler.setFormatter(_JsonFormatter())
        root.addHandler(_handler)
        root.propagate = False
    effective = LogLevel("INFO", "default")
    invalid: list[str] = []
    for value, source in ((level, "explicit"), (os.getenv("LOG_LEVEL"), "environment"),
                          (preference, "preference")):
        if value is None:
            continue
        name = value.upper()
        if name in _LEVELS:
            effective = LogLevel(name, source)
            break
        invalid.append(source)
    for source in invalid:
        # Configuration diagnostics stay visible even under an earlier threshold.
        record = root.makeRecord(root.name, logging.WARNING, __file__, 0,
                                 f"Ignoring invalid {source} log level", (), None)
        _handler.handle(record)
    root.setLevel(_LEVELS[effective.name])
    return effective


def configure_logging(*, level: str | None = None, preference: str | None = None) -> LogLevel:
    """Apply a new threshold; optional persisted preference is read by the caller."""
    with _lock:
        return _configure(level, preference)


class _LoggerAdapter(logging.LoggerAdapter):
    def __init__(
        self, target: logging.Logger, fields: frozenset[str], trace: TraceContext | None
    ) -> None:
        super().__init__(target)
        self._fields = fields
        self._trace = trace

    def log(self, level: int, msg: Any, *args: Any, **kwargs: Any) -> None:
        if _handler is None:
            with _lock:
                if _handler is None:
                    _configure(None, None)
        kwargs["stacklevel"] = kwargs.get("stacklevel", 1) + 1
        super().log(level, msg, *args, **kwargs)

    def process(
        self, msg: Any, kwargs: MutableMapping[str, Any]
    ) -> tuple[Any, MutableMapping[str, Any]]:
        supplied = kwargs.pop("extra", None) or {}
        fields = scalar_fields(supplied, self._fields)
        for key in tuple(kwargs):
            if key not in ("exc_info", "stack_info", "stacklevel"):
                value = kwargs.pop(key)
                if key in self._fields and (value is None or type(value) in
                                           (str, int, bool, float)):
                    fields[key] = value
        kwargs["extra"] = {
            "_pycore_fields": fields, "_pycore_trace": self._trace,
        }
        return msg, kwargs


def logger(
    name: str, *, fields: Iterable[str] = (), trace: TraceContext | None = None
) -> _LoggerAdapter:
    """Bind approved fields without configuring logging until the first log call.

    Message and approved field values must already be safe for diagnostics.
    """
    return _LoggerAdapter(logging.getLogger(f"pycore.{name}"),
                          (_FIELDS | frozenset(fields)) - _RESERVED, trace)
