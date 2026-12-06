"""The Harness — the platform that declares, runs, governs, records.

This facade wires the five parts together the way a real harness
would: a session is created against a digest-checked declaration,
planned, granted capabilities and budget, and executed step by step.
Every refusal (undeclared tool, out-of-grant action, denial, budget
breach) is recorded in the trace before it is raised, because a
refusal that leaves no record is a governance claim, not a fact.
"""

from __future__ import annotations

import itertools

from .attestation import envelope_digest
from .declaration import AgentDeclaration
from .errors import (ApprovalDenied, BudgetExceeded, DigestMismatch,
                     OutOfGrant, UndeclaredTool, ValidationError)
from .grant import BudgetGovernor, CapabilityGrant
from .session import Session
from .trace import Trace, utcnow_iso

_id_counter = itertools.count(1)


def _default_id(prefix):
    return f"urn:runattest:{prefix}:{next(_id_counter):06d}"


class Harness:
    def __init__(self, approver=None, clock=None):
        """``approver`` is a callable taking an approval-request dict and
        returning a decision dict {decision, decided_by, rationale?}."""
        self._approver = approver
        self._clock = clock or utcnow_iso
        self._declarations = {}   # (id, version) -> AgentDeclaration
        self._sessions = {}       # session_id -> record dict

    # -- declarations ------------------------------------------------------
    def register_declaration(self, doc) -> AgentDeclaration:
        decl = doc if isinstance(doc, AgentDeclaration) \
            else AgentDeclaration.from_dict(doc)
        self._declarations[(decl.id, decl.version)] = decl
        return decl

    # -- sessions ------------------------------------------------------------
    def create_session(self, declaration, task, session_id=None,
                       sandbox=None) -> Session:
        decl = declaration if isinstance(declaration, AgentDeclaration) \
            else self._declarations.get(
                (declaration["id"], declaration["version"]))
        if decl is None:
            raise ValidationError("unknown declaration")
        ref = decl.reference()
        supplied = task.get("_declaration_digest")
        if supplied is not None and supplied != ref["digest"]:
            raise DigestMismatch(
                "the session's declaration digest does not match the "
                "referenced declaration")
        doc = {
            "runattest_version": "0.1",
            "kind": "Session",
            "id": session_id or _default_id("session"),
            "declaration": ref,
            "task": {k: v for k, v in task.items()
                     if not k.startswith("_")},
        }
        if sandbox is not None:
            doc["sandbox"] = sandbox
        session = Session(doc)  # enforces >= 1 success criterion
        trace = Trace(session.id, clock=self._clock)
        self._sessions[session.id] = {
            "session": session, "trace": trace, "declaration": decl,
            "grant": None, "governor": None,
        }
        trace.append("session.started", actor={"harness": "runattest"},
                     payload={"session_id": session.id,
                              "declaration": ref})
        return session

    def _record(self, session):
        sid = session.id if isinstance(session, Session) else session
        return self._sessions[sid]

    def trace_of(self, session) -> Trace:
        return self._record(session)["trace"]

    # -- planning --------------------------------------------------------------
    def set_plan(self, session, steps, mode="dynamic"):
        rec = self._record(session)
        digest = rec["session"].set_plan(steps, mode=mode)
        rec["trace"].append("plan.compiled", actor={"harness": "runattest"},
                            payload={"plan_digest": digest,
                                     "steps": len(steps), "mode": mode})
        return digest

    # -- grants ------------------------------------------------------------------
    def issue_grant(self, session, grant_doc) -> CapabilityGrant:
        rec = self._record(session)
        grant = grant_doc if isinstance(grant_doc, CapabilityGrant) \
            else CapabilityGrant(grant_doc)
        if grant.session_id != rec["session"].id:
            raise ValidationError("grant is bound to a different session")
        budget = grant.budget or rec["declaration"].budget_defaults() or {}
        rec["grant"] = grant
        rec["governor"] = BudgetGovernor(budget)
        from .canonical import digest as _digest
        rec["trace"].append(
            "capability.granted", actor={"harness": "runattest"},
            payload={"grant_id": grant.id,
                     "grant_digest": _digest(grant.doc)})
        return grant

    def revoke(self, session, resources=None):
        rec = self._record(session)
        if rec["grant"] is None:
            raise ValidationError("no grant to revoke")
        rec["grant"].revoke(resources)
        rec["trace"].append(
            "capability.revoked", actor={"harness": "runattest"},
            payload={"grant_id": rec["grant"].id,
                     "resources": resources or "all"})

    # -- approvals -----------------------------------------------------------------
    def _request_approval(self, rec, session, step_id, tool_name):
        trace = rec["trace"]
        session.mark_awaiting_approval()
        request = {
            "action": "call", "resource": f"tool:{tool_name}",
            "step": step_id, "session_id": session.id,
        }
        trace.append("approval.requested",
                     actor={"agent": rec["declaration"].name, "step": step_id},
                     payload=dict(request))
        if self._approver is None:
            decision = {"decision": "denied",
                        "decided_by": "harness:no-approver-configured",
                        "rationale": "no approver configured; gated "
                                     "actions deny by default"}
        else:
            decision = self._approver(dict(request))
        trace.append("approval.decided",
                     actor={"approver": decision.get("decided_by", "unknown")},
                     payload={"step": step_id, "tool": tool_name,
                              "decision": decision["decision"],
                              "decided_by": decision.get("decided_by"),
                              "rationale": decision.get("rationale"),
                              "ts": self._clock()})
        session.mark_running()
        return decision

    # -- execution -------------------------------------------------------------------
    def run_step(self, session, step_id, tool_name, fn, est_cost=0.0,
                 est_tokens=0, model=None, provider=None, attempts=1):
        """Execute one planned step under declaration + grant + budget.

        ``fn`` is a zero-argument callable returning a dict that MAY
        carry ``cost`` ({amount, currency, input_tokens, output_tokens})
        and ``result_digest``. Refusals are traced, then raised.
        """
        rec = self._record(session)
        session = rec["session"]
        trace = rec["trace"]
        decl = rec["declaration"]
        actor = {"agent": decl.name, "step": step_id}

        if session.state == "created":
            raise ValidationError("session has no plan; call set_plan first")
        if session.state == "planned":
            session.mark_running()

        # Part 1: the declaration binds. An undeclared tool MUST NOT run.
        if not decl.declares_tool(tool_name):
            trace.append("step.blocked", actor=actor,
                         payload={"reason": "undeclared_tool",
                                  "tool": tool_name})
            session.record_step(step_id, "blocked",
                                block_reason="undeclared_tool")
            raise UndeclaredTool(
                f"tool {tool_name!r} is not in the declaration")

        # Part 3: the grant binds. Out-of-grant actions are refused.
        grant = rec["grant"]
        if grant is None or not grant.allows(f"tool:{tool_name}"):
            trace.append("step.blocked", actor=actor,
                         payload={"reason": "out_of_grant",
                                  "tool": tool_name})
            session.record_step(step_id, "blocked",
                                block_reason="out_of_grant")
            raise OutOfGrant(
                f"tool {tool_name!r} is outside the session's grant")

        # Part 3: approval gates are first-class messages.
        if decl.tool_requires_approval(tool_name) or \
                grant.approval_required(f"tool:{tool_name}"):
            decision = self._request_approval(rec, session, step_id,
                                              tool_name)
            if decision["decision"] != "approved":
                trace.append("step.blocked", actor=actor,
                             payload={"reason": "denial",
                                      "tool": tool_name})
                session.record_step(step_id, "blocked",
                                    block_reason="denial")
                self._block_dependents(rec, step_id)
                raise ApprovalDenied(
                    f"approval denied for {tool_name!r} by "
                    f"{decision.get('decided_by')}")

        governor = rec["governor"]
        try:
            governor.begin_step()
            reservation = governor.reserve(est_cost, est_tokens)
        except BudgetExceeded:
            trace.append("step.blocked", actor=actor,
                         payload={"reason": "budget", "tool": tool_name})
            session.record_step(step_id, "blocked", block_reason="budget")
            session.flag_budget_exceeded()
            raise
        trace.append("budget.reserved", actor=actor,
                     payload={"reservation": reservation,
                              "estimate_cost": est_cost,
                              "estimate_tokens": est_tokens})

        session.record_step(step_id, "running")
        trace.append("step.started", actor=actor,
                     payload={"tool": tool_name})
        last_error = None
        for attempt in range(1, attempts + 1):
            if attempt > 1:
                trace.append("recovery.retried", actor=actor,
                             payload={"step": step_id, "attempt": attempt,
                                      "reason": str(last_error)})
            trace.append("tool.called", actor=actor,
                         payload={"tool": tool_name, "attempt": attempt})
            try:
                outcome = fn() or {}
            except Exception as exc:  # step failure is a recorded fact
                last_error = exc
                continue
            cost = outcome.get("cost")
            if cost:
                trace.append("model.called", actor=actor, cost=cost,
                             payload={"tool": tool_name,
                                      "provider": provider,
                                      "model": model})
            actual_cost = (cost or {}).get("amount", 0.0)
            actual_tokens = ((cost or {}).get("input_tokens", 0)
                             + (cost or {}).get("output_tokens", 0))
            reconciliation = governor.consume(reservation, actual_cost,
                                              actual_tokens)
            trace.append("budget.consumed", actor=actor,
                         payload=dict(reconciliation))
            session.record_step(step_id, "completed")
            trace.append("step.completed", actor=actor,
                         payload={"status": "ok", "attempts": attempt,
                                  "result_digest":
                                      outcome.get("result_digest")})
            if reconciliation["over_cap"]:
                session.flag_budget_exceeded()
            return outcome
        # all attempts failed
        governor.release(reservation)
        session.record_step(step_id, "failed")
        trace.append("step.failed", actor=actor,
                     payload={"attempts": attempts,
                              "error": str(last_error)})
        raise last_error

    def _block_dependents(self, rec, step_id):
        session = rec["session"]
        for dep in session.dependents_blocked_by(step_id):
            session.record_step(dep, "blocked", block_reason="dependency")
            rec["trace"].append(
                "step.blocked",
                actor={"agent": rec["declaration"].name, "step": dep},
                payload={"reason": "dependency", "blocked_by": step_id})

    # -- termination -----------------------------------------------------------------
    def end_session(self, session) -> str:
        rec = self._record(session)
        session = rec["session"]
        state = session.close()
        rec["trace"].append(
            "session.ended", actor={"harness": "runattest"},
            payload={"terminal_state": state,
                     **session.summary_counts(),
                     "total_cost": rec["trace"].total_cost()})
        return state

    def cancel_session(self, session) -> str:
        rec = self._record(session)
        rec["session"].cancel()
        return self.end_session(session)

    def note_attestation(self, session, envelope):
        """Record a Part 5 attestation in the session's trace."""
        rec = self._record(session)
        rec["trace"].append(
            "verification.attested", actor={"harness": "runattest"},
            payload={"attestation_digest": envelope_digest(envelope)})
