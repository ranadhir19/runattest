"""Part 2 — Session Contract.

A session is one bounded run: one declaration, one task, one plan,
one terminal state. Success criteria are declared before execution
and are immutable for the life of the session — an attestation is
meaningless against criteria written after the fact. Terminal states
are derived from step outcomes, never asserted by the agent.
"""

from __future__ import annotations

import copy

from .canonical import digest as _digest
from .errors import ImmutableCriteria, InvalidTransition, ValidationError

CHECK_METHODS = ("test-suite", "static-check", "replay", "model-judge",
                 "human-review", "external-system")

NON_TERMINAL_STATES = ("created", "planned", "running", "awaiting_approval")
TERMINAL_STATES = ("completed", "completed_partial", "completed_with_denials",
                   "failed", "budget_exceeded", "denied", "cancelled")

STEP_STATES = ("pending", "running", "completed", "failed", "blocked")


def _require(cond, msg):
    if not cond:
        raise ValidationError(msg)


class Session:
    """A Session document plus its live step-outcome record."""

    def __init__(self, doc: dict, known_extensions=()):
        if not isinstance(doc, dict):
            raise ValidationError("session must be a JSON object")
        doc = copy.deepcopy(doc)
        _require(doc.get("runattest_version") == "0.1",
                 "runattest_version must be '0.1'")
        _require(doc.get("kind") == "Session", "kind must be 'Session'")
        _require(isinstance(doc.get("id"), str) and doc["id"],
                 "session id is required")
        decl = doc.get("declaration") or {}
        for field in ("id", "version", "digest"):
            _require(decl.get(field), f"declaration.{field} is required")
        task = doc.get("task") or {}
        _require(isinstance(task.get("goal"), str) and task["goal"],
                 "task.goal is required")
        criteria = task.get("success_criteria")
        _require(isinstance(criteria, list) and len(criteria) >= 1,
                 "a session MUST NOT start without at least one "
                 "success criterion")
        ids = set()
        for crit in criteria:
            _require(crit.get("id") and crit["id"] not in ids,
                     "each success criterion needs a unique id")
            ids.add(crit["id"])
            check = crit.get("check") or {}
            _require(check.get("method") in CHECK_METHODS,
                     f"criterion {crit['id']!r} has invalid check method "
                     f"{check.get('method')!r}")
        for ext in doc.get("critical_extensions", []):
            _require(ext in known_extensions,
                     f"unrecognised critical extension {ext!r}: "
                     "consumers MUST reject documents whose critical "
                     "extensions they do not understand")
        doc.setdefault("state", "created")
        self._doc = doc
        self._criteria_snapshot = copy.deepcopy(criteria)
        self._steps = {}          # step_id -> outcome record
        self._plan_digest = None
        self._cancelled = False
        self._budget_exceeded = False

    # -- document access -------------------------------------------------
    @property
    def doc(self) -> dict:
        out = copy.deepcopy(self._doc)
        out["state"] = self.state
        if self._plan_digest is not None:
            plan = dict(out.get("plan") or {})
            plan["digest"] = self._plan_digest
            plan["steps"] = len(self._steps)
            out["plan"] = plan
        return out

    @property
    def id(self) -> str:
        return self._doc["id"]

    @property
    def state(self) -> str:
        return self._doc["state"]

    def declaration_ref(self) -> dict:
        return copy.deepcopy(self._doc["declaration"])

    # -- success criteria (immutable) ------------------------------------
    def success_criteria(self):
        return copy.deepcopy(self._criteria_snapshot)

    def criteria_digest(self) -> str:
        """Digest of the criteria array as declared before execution."""
        return _digest(self._criteria_snapshot)

    def set_success_criteria(self, criteria):
        raise ImmutableCriteria(
            "success criteria are immutable once a session exists; "
            "changing them requires a new session")

    def assert_criteria_unchanged(self):
        current = (self._doc.get("task") or {}).get("success_criteria")
        if current != self._criteria_snapshot:
            raise ImmutableCriteria(
                "the session document's criteria no longer match the "
                "criteria declared before execution")

    # -- plan --------------------------------------------------------------
    def set_plan(self, steps, mode="dynamic"):
        """Record the plan and its digest before any step executes."""
        _require(self.state == "created",
                 f"cannot plan a session in state {self.state!r}")
        _require(isinstance(steps, list) and steps,
                 "a plan needs at least one step")
        plan_doc = {"steps": [dict(s) for s in steps], "mode": mode}
        self._plan_digest = _digest(plan_doc)
        for step in steps:
            _require(step.get("id"), "each plan step needs an id")
            self._steps[step["id"]] = {
                "status": "pending", "tool": step.get("tool"),
                "depends_on": list(step.get("depends_on", [])),
                "block_reason": None, "attempts": 0,
            }
        self._doc["state"] = "planned"
        return self._plan_digest

    @property
    def plan_digest(self):
        return self._plan_digest

    def step_ids(self):
        return list(self._steps)

    def step_outcome(self, step_id):
        return copy.deepcopy(self._steps[step_id])

    # -- lifecycle ---------------------------------------------------------
    def mark_running(self):
        _require(self.state in ("planned", "awaiting_approval"),
                 f"cannot start running from state {self.state!r}")
        self._doc["state"] = "running"

    def mark_awaiting_approval(self):
        _require(self.state == "running",
                 "only a running session can await approval")
        self._doc["state"] = "awaiting_approval"

    def record_step(self, step_id, status, block_reason=None):
        _require(step_id in self._steps, f"unknown step {step_id!r}")
        _require(status in STEP_STATES, f"invalid step status {status!r}")
        rec = self._steps[step_id]
        rec["status"] = status
        rec["block_reason"] = block_reason
        if status in ("completed", "failed", "blocked"):
            rec["attempts"] += 1

    def dependents_blocked_by(self, step_id):
        return [sid for sid, rec in self._steps.items()
                if step_id in rec["depends_on"] and rec["status"] == "pending"]

    def flag_budget_exceeded(self):
        self._budget_exceeded = True

    def cancel(self):
        if self.state in TERMINAL_STATES:
            raise InvalidTransition("session is already terminal")
        self._cancelled = True

    # -- derived terminal state ---------------------------------------------
    def derive_terminal_state(self) -> str:
        """Derive the terminal state from step outcomes. Never asserted."""
        if self._cancelled:
            return "cancelled"
        if self._budget_exceeded:
            return "budget_exceeded"
        outcomes = [rec["status"] for rec in self._steps.values()]
        completed = outcomes.count("completed")
        failed = outcomes.count("failed")
        denied = sum(1 for rec in self._steps.values()
                     if rec["status"] == "blocked"
                     and rec["block_reason"] == "denial")
        blocked = outcomes.count("blocked")
        if outcomes and completed == len(outcomes):
            return "completed"
        if denied and completed == 0 and failed == 0:
            return "denied"
        if denied and completed > 0:
            return "completed_with_denials"
        if completed > 0:
            return "completed_partial"
        if failed > 0 or blocked > 0:
            return "failed"
        return "failed"

    def close(self) -> str:
        """Derive and fix the terminal state."""
        if self.state in TERMINAL_STATES:
            return self.state
        self._doc["state"] = self.derive_terminal_state()
        return self._doc["state"]

    def summary_counts(self):
        outcomes = [rec["status"] for rec in self._steps.values()]
        return {
            "steps_completed": outcomes.count("completed"),
            "steps_total": len(outcomes),
        }
