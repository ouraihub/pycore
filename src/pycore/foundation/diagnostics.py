"""Allowlisted JSON Lines formatting shared by library and tool boundaries."""

from __future__ import annotations

import json
import logging
from abc import ABC, abstractmethod
from collections.abc import Mapping
from typing import Any


class JsonLinesFormatter(logging.Formatter, ABC):
    """Encode a record projection; do not serialize raw exception messages."""

    @abstractmethod
    def fields(self, record: logging.LogRecord) -> dict[str, Any]:
        """Project approved fields for the specific diagnostics contract."""

    def format(self, record: logging.LogRecord) -> str:
        fields = self.fields(record)
        if record.exc_info and record.exc_info[0] is not None:
            fields["error_type"] = record.exc_info[0].__name__
        append_trace(fields, record)
        return json.dumps(fields, ensure_ascii=False, separators=(",", ":"))


def append_trace(fields: dict[str, Any], record: logging.LogRecord) -> None:
    trace = getattr(record, "_pycore_trace", None)
    if trace is not None:
        fields["trace_id"] = trace.trace_id
        fields["span_id"] = trace.span_id
        if trace.parent_span_id is not None:
            fields["parent_span_id"] = trace.parent_span_id


def scalar_fields(
    values: Mapping[str, Any], allowed: frozenset[str]
) -> dict[str, Any]:
    """Project approved scalar fields; callers must supply safe values."""
    return {
        key: value
        for key, value in values.items()
        if key in allowed and (value is None or type(value) in (str, int, bool, float))
    }
