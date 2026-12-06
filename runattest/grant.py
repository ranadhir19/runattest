"""Part 3 — Capability & Approval Protocol.

Control as a protocol, not a settings page: grants that scope what a
session may touch, budgets that bind before money is spent, approvals
as first-class recorded messages, and revocation that works mid-run.

Reservation semantics (normative in the spec): post-hoc accounting
cannot enforce a hard cap when steps run in parallel, so a harness
claiming hard budget enforcement MUST reserve estimated cost before
executing a step and MUST record both the estimate and the reconciled
actual in the trace. The governor below is built around a lock so
concurrent reservations cannot jointly overshoot a hard cap.
"""

from __future__ import annotations

import copy
import threading
import time

from .errors import BudgetExceeded, ValidationError


def _require(cond, msg):
    if not cond:
        raise ValidationError(msg)


def _money(value, field):
    if value is None:
        return None
    _require(isinstance(value, dict) and "amount" in value
             and "currency" in value,
             f"{field} must be a money object {{amount, currency}}")
    return {"amount": float(value["amount"]), "currency": value["currency"]}


class CapabilityGrant:
    """A validated CapabilityGrant document, with live revocation state."""

    def __init__(self, doc: dict):
        if not isinstance(doc, dict):
            raise ValidationError("grant must be a JSON object")
        doc = copy.deepcopy(doc)
        _require(doc.get("runattest_version") == "0.1",
                 "runattest_version must be '0.1'")
        _require(doc.get("kind") == "CapabilityGrant",
                 "kind must be 'CapabilityGrant'")
        for field in ("id", "session_id"):
            _require(doc.get(field), f"grant field {field!r} is required")
        caps = doc.get("capabilities")
        _require(isinstance(caps, list) and caps,
                 "a grant needs at least one capability")
        for cap in caps:
            _require(cap.get("resource"), "each capability needs a resource")
            _require(isinstance(cap.get("actions"), list) and cap["actions"],
                     "each capability needs actions")
        budget = doc.get("budget") or {}
        if "max_cost" in budget:
            budget["max_cost"] = _money(budget["max_cost"], "budget.max_cost")
        doc["budget"] = budget
        self._doc = doc
        self._revoked_resources = set()
        self._revoked_all = False

    @property
    def doc(self) -> dict:
        return copy.deepcopy(self._doc)

    @property
    def id(self) -> str:
        return self._doc["id"]

    @property
    def session_id(self) -> str:
        return self._doc["session_id"]

    @property
    def budget(self) -> dict:
        return copy.deepcopy(self._doc.get("budget") or {})

    def capability_for(self, resource: str):
        for cap in self._doc["capabilities"]:
            if cap["resource"] == resource:
                return copy.deepcopy(cap)
        return None

    def allows(self, resource: str, action: str = "call") -> bool:
        if self._revoked_all or resource in self._revoked_resources:
            return False
        cap = self.capability_for(resource)
        return bool(cap) and action in cap["actions"]

    def approval_required(self, resource: str) -> bool:
        cap = self.capability_for(resource)
        if not cap:
            return False
        return (cap.get("constraints") or {}).get("approval") == "required"

    def revoke(self, resources=None):
        """Withdraw some (by resource) or all capabilities, immediately."""
        if resources is None:
            self._revoked_all = True
        else:
            self._revoked_resources.update(resources)

    def is_revoked(self, resource=None) -> bool:
        if self._revoked_all:
            return True
        return resource in self._revoked_resources if resource else False


class BudgetGovernor:
    """Reserve-before-execute budget enforcement for one session.

    Thread-safe: the reservation check and the reservation itself are
    one locked operation, so parallel steps cannot jointly overshoot.
    """

    def __init__(self, budget: dict, clock=time.monotonic):
        budget = copy.deepcopy(budget or {})
        if "max_cost" in budget and budget["max_cost"] is not None:
            budget["max_cost"] = _money(budget["max_cost"], "max_cost")
        self._budget = budget
        self._clock = clock
        self._lock = threading.Lock()
        self._reservations = {}   # id -> {estimate, tokens, actual, status}
        self._next_id = 0
        self._reserved_cost = 0.0
        self._consumed_cost = 0.0
        self._reserved_tokens = 0
        self._consumed_tokens = 0
        self._steps_started = 0
        self._started_at = None

    # -- limits ------------------------------------------------------------
    def _cap_cost(self):
        mc = self._budget.get("max_cost")
        return mc["amount"] if mc else None

    def _cap_tokens(self):
        return self._budget.get("max_tokens")

    def _cap_steps(self):
        return self._budget.get("max_steps")

    def _cap_wall(self):
        return self._budget.get("max_wall_clock_seconds")

    def _check_wall(self):
        cap = self._cap_wall()
        if cap is None or self._started_at is None:
            return
        if self._clock() - self._started_at > cap:
            raise BudgetExceeded("wall-clock budget exceeded")

    # -- step slots ----------------------------------------------------------
    def begin_step(self):
        with self._lock:
            if self._started_at is None:
                self._started_at = self._clock()
            self._check_wall()
            cap = self._cap_steps()
            if cap is not None and self._steps_started >= cap:
                raise BudgetExceeded(
                    f"step budget exceeded ({self._steps_started}/{cap})")
            self._steps_started += 1

    # -- reservations ---------------------------------------------------------
    def reserve(self, est_cost: float = 0.0, est_tokens: int = 0) -> str:
        """Reserve estimated spend before a step runs. Returns an id."""
        with self._lock:
            self._check_wall()
            cap_cost = self._cap_cost()
            if cap_cost is not None:
                projected = self._consumed_cost + self._reserved_cost + est_cost
                if projected > cap_cost + 1e-9:
                    raise BudgetExceeded(
                        f"reservation of {est_cost} would breach the hard "
                        f"cost cap {cap_cost} (consumed {self._consumed_cost}, "
                        f"already reserved {self._reserved_cost})")
            cap_tokens = self._cap_tokens()
            if cap_tokens is not None:
                projected_t = (self._consumed_tokens + self._reserved_tokens
                               + est_tokens)
                if projected_t > cap_tokens:
                    raise BudgetExceeded(
                        f"reservation of {est_tokens} tokens would breach "
                        f"the token cap {cap_tokens}")
            self._next_id += 1
            rid = f"rsv-{self._next_id}"
            self._reservations[rid] = {
                "estimate_cost": est_cost, "estimate_tokens": est_tokens,
                "actual_cost": None, "actual_tokens": 0, "status": "open",
            }
            self._reserved_cost += est_cost
            self._reserved_tokens += est_tokens
            return rid

    def consume(self, reservation_id: str, actual_cost: float = 0.0,
                actual_tokens: int = 0) -> dict:
        """Reconcile a reservation with the actual spend.

        Returns a reconciliation record {estimate, actual}. The actual
        is always recorded — money spent is spent — but if the actual
        breaches the cap the governor flags it and the harness MUST
        stop the session as budget_exceeded.
        """
        with self._lock:
            rsv = self._reservations.get(reservation_id)
            _require(rsv is not None and rsv["status"] == "open",
                     f"unknown or closed reservation {reservation_id!r}")
            self._reserved_cost -= rsv["estimate_cost"]
            self._reserved_tokens -= rsv["estimate_tokens"]
            self._consumed_cost += actual_cost
            self._consumed_tokens += actual_tokens
            rsv["actual_cost"] = actual_cost
            rsv["actual_tokens"] = actual_tokens
            rsv["status"] = "consumed"
            over = False
            cap_cost = self._cap_cost()
            if cap_cost is not None and self._consumed_cost > cap_cost + 1e-9:
                over = True
            cap_tokens = self._cap_tokens()
            if cap_tokens is not None and self._consumed_tokens > cap_tokens:
                over = True
            return {"reservation": reservation_id,
                    "estimate_cost": rsv["estimate_cost"],
                    "actual_cost": actual_cost,
                    "estimate_tokens": rsv["estimate_tokens"],
                    "actual_tokens": actual_tokens,
                    "over_cap": over}

    def release(self, reservation_id: str):
        """Release an unconsumed reservation (step never ran)."""
        with self._lock:
            rsv = self._reservations.get(reservation_id)
            _require(rsv is not None and rsv["status"] == "open",
                     f"unknown or closed reservation {reservation_id!r}")
            self._reserved_cost -= rsv["estimate_cost"]
            self._reserved_tokens -= rsv["estimate_tokens"]
            rsv["status"] = "released"

    # -- reporting ------------------------------------------------------------
    def totals(self) -> dict:
        with self._lock:
            return {
                "consumed_cost": round(self._consumed_cost, 10),
                "reserved_cost": round(self._reserved_cost, 10),
                "consumed_tokens": self._consumed_tokens,
                "reserved_tokens": self._reserved_tokens,
                "steps_started": self._steps_started,
            }
