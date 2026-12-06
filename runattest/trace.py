"""Part 4 — Trace & Cost Schema.

The trace is the run's exact record: an append-only, hash-chained
sequence of events. Each event carries the previous event's hash, so
deleting, editing, or reordering any event breaks every later hash.
Costs ride on the events that incur them, and a session's total cost
must reconcile from the trace alone.
"""

from __future__ import annotations

import copy
from datetime import datetime, timezone

from .canonical import digest as _digest
from .errors import ValidationError

GENESIS_HASH = "sha256:" + "0" * 64

EVENT_TYPES = (
    "session.started", "session.ended",
    "plan.compiled",
    "step.started", "step.completed", "step.failed", "step.blocked",
    "tool.called", "model.called",
    "capability.granted", "capability.revoked",
    "approval.requested", "approval.decided",
    "budget.reserved", "budget.consumed",
    "recovery.retried", "recovery.replanned",
    "verification.attested",
)


def utcnow_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class Trace:
    """An append-only hash-chained event record for one session."""

    def __init__(self, session_id: str, clock=None):
        self.session_id = session_id
        self._clock = clock or utcnow_iso
        self._events = []

    def __len__(self):
        return len(self._events)

    @property
    def events(self):
        return copy.deepcopy(self._events)

    def head_hash(self) -> str:
        if not self._events:
            return GENESIS_HASH
        return self._events[-1]["event_hash"]

    def append(self, type_, actor=None, payload=None, cost=None,
               event_id=None) -> dict:
        if type_ not in EVENT_TYPES:
            raise ValidationError(f"unknown trace event type {type_!r}")
        seq = len(self._events) + 1
        event = {
            "runattest_version": "0.1",
            "kind": "TraceEvent",
            "event_id": event_id or f"urn:runattest:event:{seq:06d}",
            "session_id": self.session_id,
            "seq": seq,
            "ts": self._clock(),
            "type": type_,
            "actor": actor or {},
            "prev_event_hash": self.head_hash(),
            "payload": payload or {},
        }
        if cost is not None:
            event["cost"] = copy.deepcopy(cost)
        event["event_hash"] = _digest(event, omit=("event_hash",))
        self._events.append(event)
        return copy.deepcopy(event)

    def total_cost(self) -> dict:
        """Sum of event costs per currency, reconciled from the trace."""
        totals = {}
        for event in self._events:
            cost = event.get("cost")
            if cost and "amount" in cost:
                cur = cost.get("currency", "USD")
                totals[cur] = round(totals.get(cur, 0.0) + cost["amount"], 10)
        return totals

    def total_tokens(self) -> dict:
        totals = {"input_tokens": 0, "output_tokens": 0}
        for event in self._events:
            cost = event.get("cost")
            if cost:
                totals["input_tokens"] += cost.get("input_tokens", 0)
                totals["output_tokens"] += cost.get("output_tokens", 0)
        return totals

    def verify_chain(self, events=None):
        """Recompute the chain. Returns (ok, problems).

        Verifies sequence continuity (a gap is evidence of loss), the
        prev-hash links, and every event hash.
        """
        events = self._events if events is None else events
        problems = []
        prev = GENESIS_HASH
        for i, event in enumerate(events):
            expected_seq = i + 1
            if event.get("seq") != expected_seq:
                problems.append(
                    f"seq gap or reorder at position {i}: "
                    f"expected {expected_seq}, found {event.get('seq')}")
            if event.get("prev_event_hash") != prev:
                problems.append(
                    f"prev_event_hash mismatch at seq {event.get('seq')}")
            recomputed = _digest(event, omit=("event_hash",))
            if recomputed != event.get("event_hash"):
                problems.append(
                    f"event_hash mismatch at seq {event.get('seq')}")
            prev = event.get("event_hash")
        return (not problems, problems)

    @classmethod
    def from_events(cls, session_id, events, clock=None):
        trace = cls(session_id, clock=clock)
        trace._events = copy.deepcopy(list(events))
        return trace
