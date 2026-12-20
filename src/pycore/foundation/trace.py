"""Trace identity for independently owned operations."""

from __future__ import annotations

from dataclasses import dataclass
from uuid import uuid4


@dataclass(frozen=True, slots=True)
class TraceContext:
    """Immutable identity that callers can explicitly pass across threads."""

    trace_id: str
    span_id: str
    parent_span_id: str | None = None

    @classmethod
    def root(cls) -> TraceContext:
        return cls(uuid4().hex, uuid4().hex[:16])

    def child(self) -> TraceContext:
        return TraceContext(self.trace_id, uuid4().hex[:16], self.span_id)
