#!/usr/bin/env python3
"""RunAttest conformance suite — draft v0.1 battery.

This is the executable test battery an *independent* implementation
runs to claim RunAttest conformance. Passing it — not
self-declaration — is what "RunAttest-conformant" means (SPEC §11).

Cases are organised by spec part and labelled with the requirement
they test. MUST cases gate the exit code; SHOULD cases are reported
as warnings. The battery drives the reference implementation only
through its public API, exactly as a third-party harness, verifier,
or consumer would.

Run:  python3 conformance/run_conformance.py
Exit: 0 iff every MUST case passes.
"""

from __future__ import annotations

import copy
import sys
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from runattest import (  # noqa: E402
    AgentDeclaration, BudgetGovernor, CapabilityGrant, Harness, Session,
    Trace, ValidationError, Verifier, build_statement, derive_verification,
    sign_envelope, verify_envelope)
from runattest.errors import (ApprovalDenied, BudgetExceeded,  # noqa: E402
                              DigestMismatch, ImmutableCriteria,
                              OutOfGrant, UndeclaredTool)

KEY = b"conformance-test-key"
KEYID = "conformance-1"

RESULTS = []


def case(part, level, name, fn):
    try:
        detail = fn()
        RESULTS.append((part, level, name, True, detail or ""))
    except Exception as exc:  # a failed case is data, not a crash
        RESULTS.append((part, level, name, False,
                        f"{type(exc).__name__}: {exc}"))


def expect(cond, msg):
    if not cond:
        raise AssertionError(msg)


def expect_raises(exc_type, fn, msg):
    try:
        fn()
    except exc_type:
        return
    raise AssertionError(msg)


# ----------------------------------------------------------------------
# Shared fixtures
# ----------------------------------------------------------------------

def make_declaration(**overrides):
    doc = {
        "runattest_version": "0.1",
        "kind": "AgentDeclaration",
        "id": "urn:runattest:agent:conformance-agent",
        "version": "1.0.0",
        "name": "conformance-agent",
        "role": "Exercise the conformance battery",
        "tools": [
            {"name": "alpha", "side_effects": "none"},
            {"name": "beta", "side_effects": "workspace"},
            {"name": "gated", "side_effects": "external",
             "approval": "required"},
        ],
        "budget_defaults": {
            "max_cost": {"amount": 5.00, "currency": "USD"},
            "max_tokens": 50000, "max_steps": 20,
            "max_wall_clock_seconds": 3600,
        },
    }
    doc.update(overrides)
    return AgentDeclaration.from_dict(doc)


def make_task(criteria=None):
    return {
        "goal": "Conformance scenario",
        "success_criteria": criteria or [
            {"id": "sc-1", "statement": "Work product exists",
             "check": {"method": "static-check", "ref": "policy://x"}},
            {"id": "sc-2", "statement": "Work product is correct",
             "check": {"method": "test-suite", "ref": "ci://suite"}},
        ],
    }


def make_grant(session_id, budget=None, tools=("alpha", "beta", "gated")):
    return CapabilityGrant({
        "runattest_version": "0.1", "kind": "CapabilityGrant",
        "id": f"urn:runattest:grant:{session_id.rsplit(':', 1)[-1]}",
        "session_id": session_id, "issued_by": "harness",
        "capabilities": [{"resource": f"tool:{t}", "actions": ["call"]}
                          for t in tools],
        "budget": budget if budget is not None else {
            "max_cost": {"amount": 5.00, "currency": "USD"},
            "max_tokens": 50000, "max_steps": 20,
            "max_wall_clock_seconds": 3600},
        "revocable": True,
    })


def scenario(approver=None, plan=None, budget=None,
             grant_tools=("alpha", "beta", "gated")):
    harness = Harness(approver=approver)
    decl = harness.register_declaration(make_declaration())
    session = harness.create_session(decl, make_task())
    harness.set_plan(session, plan or [{"id": "s1", "tool": "alpha"}])
    harness.issue_grant(session, make_grant(session.id, budget=budget,
                                            tools=grant_tools))
    return harness, decl, session


def approve_all(request):
    return {"decision": "approved", "decided_by": "conformance-approver"}


def deny_all(request):
    return {"decision": "denied", "decided_by": "conformance-approver",
            "rationale": "denied by the conformance fixture"}


# ----------------------------------------------------------------------
# Part 1 — Declaration
# ----------------------------------------------------------------------

def p1_digest_stability():
    decl = make_declaration()
    reordered = dict(reversed(list(decl.doc.items())))
    again = AgentDeclaration.from_dict(reordered)
    expect(decl.digest() == again.digest(),
           "digest changed when key order changed")
    return "digest stable across serialisations"


def p1_invalid_side_effects():
    doc = make_declaration().doc
    doc["tools"][0]["side_effects"] = "catastrophic"
    expect_raises(ValidationError, lambda: AgentDeclaration.from_dict(doc),
                  "invalid side_effects accepted")
    return "invalid side_effects value rejected"


def p1_undeclared_tool_refused():
    harness, decl, session = scenario()
    ran = {"flag": False}

    def fn():
        ran["flag"] = True
        return {}

    expect_raises(UndeclaredTool,
                  lambda: harness.run_step(session, "s1", "not_a_tool", fn),
                  "undeclared tool executed without refusal")
    expect(not ran["flag"], "undeclared tool's function actually ran")
    blocked = [e for e in harness.trace_of(session).events
               if e["type"] == "step.blocked"
               and e["payload"].get("reason") == "undeclared_tool"]
    expect(blocked, "undeclared-tool refusal left no trace record")
    return "undeclared tool refused, not executed, and traced"


def p1_digest_mismatch_rejected():
    harness = Harness()
    decl = harness.register_declaration(make_declaration())
    task = make_task()
    task["_declaration_digest"] = "sha256:" + "f" * 64
    expect_raises(DigestMismatch,
                  lambda: harness.create_session(decl, task),
                  "session accepted against a mismatched declaration digest")
    return "digest mismatch rejected at session.create"


def p1_extension_tolerance():
    doc = make_declaration().doc
    doc["x_example_future_field"] = {"anything": True}
    decl = AgentDeclaration.from_dict(doc)
    expect(decl.name == "conformance-agent", "extended declaration broke")
    return "unknown namespaced field tolerated (SHOULD-level tolerance)"


# ----------------------------------------------------------------------
# Part 2 — Session
# ----------------------------------------------------------------------

def p2_no_criteria_refused():
    harness = Harness()
    decl = harness.register_declaration(make_declaration())
    task = {"goal": "No criteria", "success_criteria": []}
    expect_raises(ValidationError,
                  lambda: harness.create_session(decl, task),
                  "session started without success criteria")
    return "session without success criteria refused"


def p2_criteria_immutable():
    harness, decl, session = scenario()
    expect_raises(ImmutableCriteria,
                  lambda: session.set_success_criteria([]),
                  "criteria mutation accepted")
    s2 = Session(session.doc)
    s2._doc["task"]["success_criteria"][0]["statement"] = "rewritten"
    expect_raises(ImmutableCriteria, s2.assert_criteria_unchanged,
                  "post-hoc criteria rewrite not detected")
    return "criteria immutable; rewrite detected by digest snapshot"


def p2_plan_before_steps():
    harness, decl, session = scenario()
    harness.run_step(session, "s1", "alpha", lambda: {})
    types = [e["type"] for e in harness.trace_of(session).events]
    expect(types.index("plan.compiled") < types.index("step.started"),
           "plan.compiled did not precede the first step.started")
    return "plan.compiled recorded before the first step.started"


def _terminal_after(fn):
    harness, decl, session = fn()
    state = harness.end_session(session)
    return state, harness.trace_of(session)


def p2_terminal_completed():
    def run():
        harness, decl, session = scenario()
        harness.run_step(session, "s1", "alpha", lambda: {})
        return harness, decl, session
    state, _ = _terminal_after(run)
    expect(state == "completed", f"expected completed, got {state}")
    return "all steps completed -> completed"


def p2_terminal_completed_with_denials():
    plan = [{"id": "s1", "tool": "gated"}, {"id": "s2", "tool": "alpha"}]

    def run():
        harness, decl, session = scenario(approver=deny_all, plan=plan)
        try:
            harness.run_step(session, "s1", "gated", lambda: {})
        except ApprovalDenied:
            pass
        harness.run_step(session, "s2", "alpha", lambda: {})
        return harness, decl, session
    state, _ = _terminal_after(run)
    expect(state == "completed_with_denials",
           f"expected completed_with_denials, got {state}")
    return "one denial + one completion -> completed_with_denials"


def p2_terminal_denied():
    def run():
        harness, decl, session = scenario(
            approver=deny_all, plan=[{"id": "s1", "tool": "gated"}])
        try:
            harness.run_step(session, "s1", "gated", lambda: {})
        except ApprovalDenied:
            pass
        return harness, decl, session
    state, _ = _terminal_after(run)
    expect(state == "denied", f"expected denied, got {state}")
    return "sole gated step denied -> denied"


def p2_terminal_completed_partial():
    plan = [{"id": "s1", "tool": "alpha"}, {"id": "s2", "tool": "beta"}]

    def run():
        harness, decl, session = scenario(plan=plan)
        harness.run_step(session, "s1", "alpha", lambda: {})

        def boom():
            raise RuntimeError("step exploded")
        try:
            harness.run_step(session, "s2", "beta", boom)
        except RuntimeError:
            pass
        return harness, decl, session
    state, _ = _terminal_after(run)
    expect(state == "completed_partial",
           f"expected completed_partial, got {state}")
    return "one completion + one failure -> completed_partial"


def p2_terminal_failed():
    def run():
        harness, decl, session = scenario()

        def boom():
            raise RuntimeError("nope")
        try:
            harness.run_step(session, "s1", "alpha", boom)
        except RuntimeError:
            pass
        return harness, decl, session
    state, _ = _terminal_after(run)
    expect(state == "failed", f"expected failed, got {state}")
    return "sole step failed -> failed"


def p2_terminal_budget_exceeded():
    def run():
        harness, decl, session = scenario(budget={
            "max_cost": {"amount": 0.05, "currency": "USD"},
            "max_tokens": 1000, "max_steps": 5,
            "max_wall_clock_seconds": 3600})
        try:
            harness.run_step(session, "s1", "alpha", lambda: {},
                             est_cost=0.50)
        except BudgetExceeded:
            pass
        return harness, decl, session
    state, _ = _terminal_after(run)
    expect(state == "budget_exceeded",
           f"expected budget_exceeded, got {state}")
    return "reservation beyond the hard cap -> budget_exceeded"


def p2_cancel_trace_closed():
    harness, decl, session = scenario()
    state = harness.cancel_session(session)
    expect(state == "cancelled", f"expected cancelled, got {state}")
    trace = harness.trace_of(session)
    expect(trace.events[-1]["type"] == "session.ended",
           "cancelled trace does not end with session.ended")
    ok, problems = trace.verify_chain()
    expect(ok, f"cancelled trace chain broken: {problems}")
    return "cancel leaves a closed, verifiable trace"


# ----------------------------------------------------------------------
# Part 3 — Capability & Approval
# ----------------------------------------------------------------------

def p3_out_of_grant_refused():
    harness, decl, session = scenario(grant_tools=("alpha",))
    expect_raises(OutOfGrant,
                  lambda: harness.run_step(session, "s1", "beta",
                                           lambda: {}),
                  "out-of-grant action executed")
    blocked = [e for e in harness.trace_of(session).events
               if e["type"] == "step.blocked"
               and e["payload"].get("reason") == "out_of_grant"]
    expect(blocked, "out-of-grant refusal not traced")
    return "out-of-grant action refused and traced"


def p3_parallel_budget_invariant():
    governor = BudgetGovernor({
        "max_cost": {"amount": 1.00, "currency": "USD"}})
    successes = []
    lock = threading.Lock()

    def worker():
        try:
            rid = governor.reserve(0.30, 0)
            with lock:
                successes.append(rid)
        except BudgetExceeded:
            pass

    threads = [threading.Thread(target=worker) for _ in range(16)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    totals = governor.totals()
    expect(len(successes) == 3,
           f"expected exactly 3 reservations of 0.30 under a 1.00 cap, "
           f"got {len(successes)}")
    expect(totals["reserved_cost"] <= 1.00 + 1e-9,
           "reserved total breached the hard cap")
    return "16 concurrent reservations: exactly 3 admitted, cap held"


def p3_revocation_effective():
    harness, decl, session = scenario()
    harness.run_step(session, "s1", "alpha", lambda: {})
    harness.revoke(session, resources=["tool:alpha"])
    expect_raises(OutOfGrant,
                  lambda: harness.run_step(session, "s1", "alpha",
                                           lambda: {}),
                  "revoked capability still usable")
    revoked = [e for e in harness.trace_of(session).events
               if e["type"] == "capability.revoked"]
    expect(revoked, "revocation not traced")
    return "revocation traced and effective before the next step"


def p3_denial_recorded_and_propagates():
    plan = [{"id": "s1", "tool": "gated"},
            {"id": "s2", "tool": "alpha", "depends_on": ["s1"]}]
    harness, decl, session = scenario(approver=deny_all, plan=plan)
    try:
        harness.run_step(session, "s1", "gated", lambda: {})
    except ApprovalDenied:
        pass
    events = harness.trace_of(session).events
    decided = [e for e in events if e["type"] == "approval.decided"]
    expect(decided, "approval decision not recorded")
    payload = decided[0]["payload"]
    expect(payload.get("decided_by") == "conformance-approver",
           "decision lacks decider identity")
    expect(payload.get("ts"), "decision lacks a timestamp")
    expect(session.step_outcome("s2")["status"] == "blocked"
           and session.step_outcome("s2")["block_reason"] == "dependency",
           "dependent step was not blocked by the denial")
    return "denial recorded with decider + timestamp; dependents blocked"


def p3_budget_hard_stop():
    harness, decl, session = scenario(budget={
        "max_cost": {"amount": 0.10, "currency": "USD"},
        "max_tokens": 1000, "max_steps": 5, "max_wall_clock_seconds": 3600})
    expect_raises(BudgetExceeded,
                  lambda: harness.run_step(session, "s1", "alpha",
                                           lambda: {}, est_cost=0.25),
                  "spend beyond the hard cap was allowed")
    totals = harness.trace_of(session).total_cost()
    expect(totals.get("USD", 0.0) <= 0.10,
           "trace shows spend beyond the hard cap")
    return "hard cap binds before execution; no overspend in trace"


# ----------------------------------------------------------------------
# Part 4 — Trace
# ----------------------------------------------------------------------

def _honest_trace():
    harness, decl, session = scenario()
    harness.run_step(session, "s1", "alpha",
                     lambda: {"cost": {"amount": 0.02, "currency": "USD",
                                       "input_tokens": 10,
                                       "output_tokens": 5}})
    harness.end_session(session)
    return harness.trace_of(session)


def p4_chain_verifies():
    ok, problems = _honest_trace().verify_chain()
    expect(ok, f"honest chain failed verification: {problems}")
    return "honest hash chain verifies"


def p4_tamper_edit_rejected():
    trace = _honest_trace()
    forged = trace.events
    forged[1]["payload"]["plan_digest"] = "sha256:" + "0" * 64
    bad = Trace.from_events(trace.session_id, forged)
    ok, _ = bad.verify_chain()
    expect(not ok, "edited event still verified")
    return "edited event breaks the chain and is rejected"


def p4_tamper_delete_rejected():
    trace = _honest_trace()
    forged = trace.events
    del forged[2]
    bad = Trace.from_events(trace.session_id, forged)
    ok, problems = bad.verify_chain()
    expect(not ok, "deleted event went undetected")
    expect(any("seq" in p for p in problems),
           "deletion not reported as a sequence gap")
    return "deleted event detected (sequence gap + chain break)"


def p4_tamper_reorder_rejected():
    trace = _honest_trace()
    forged = trace.events
    forged[1], forged[2] = forged[2], forged[1]
    bad = Trace.from_events(trace.session_id, forged)
    ok, _ = bad.verify_chain()
    expect(not ok, "reordered events still verified")
    return "reordered events rejected"


def p4_cost_reconciliation():
    trace = _honest_trace()
    manual = round(sum(e["cost"]["amount"] for e in trace.events
                       if "cost" in e), 10)
    expect(trace.total_cost().get("USD") == manual,
           "trace total does not reconcile with the event sum")
    expect(manual == 0.02, f"expected 0.02 total, got {manual}")
    return "session total reconciles from the trace alone"


# ----------------------------------------------------------------------
# Part 5 — Attestation
# ----------------------------------------------------------------------

def _attested_fixture():
    harness, decl, session = scenario(
        plan=[{"id": "s1", "tool": "alpha"}, {"id": "s2", "tool": "beta"}])
    harness.run_step(session, "s1", "alpha", lambda: {})
    harness.run_step(session, "s2", "beta", lambda: {})
    harness.end_session(session)
    trace = harness.trace_of(session)
    checks = [
        {"criterion_id": "sc-1", "method": "static-check",
         "result": "pass",
         "evidence": [{"type": "trace-range", "from_seq": 1, "to_seq": 4}]},
        {"criterion_id": "sc-2", "method": "test-suite",
         "result": "not_checked",
         "evidence": [{"type": "external-ref", "uri": "ci://suite"}],
         "detail": "suite not run by this fixture"},
    ]
    verifier = Verifier("verifier://conformance", KEY, KEYID,
                        verifier_type="automated", version="0.1.0")
    envelope = verifier.attest(session, decl, trace, checks)
    return harness, decl, session, trace, envelope


def p5_signature_verifies():
    _, _, session, trace, envelope = _attested_fixture()
    good = verify_envelope(envelope, key=KEY, session=session, trace=trace)
    expect(good["valid"], f"valid attestation rejected: {good['problems']}")
    bad = verify_envelope(envelope, key=b"wrong-key", session=session,
                          trace=trace)
    expect(not bad["valid"] and bad["checks"]["signature"] == "fail",
           "wrong-key signature accepted")
    return "DSSE signature verifies; wrong key rejected"


def p5_criteria_digest_mismatch():
    _, decl, session, trace, envelope = _attested_fixture()
    harness2 = Harness()
    decl2 = harness2.register_declaration(make_declaration())
    other = harness2.create_session(decl2, make_task(criteria=[
        {"id": "sc-1", "statement": "Different criteria entirely",
         "check": {"method": "replay", "ref": "replay://y"}}]))
    result = verify_envelope(envelope, key=KEY, session=other, trace=trace)
    expect(not result["valid"]
           and result["checks"]["criteria_digest"] == "fail",
           "criteria-digest mismatch accepted")
    return "attestation against rewritten criteria is rejected"


def p5_verdict_truth_table():
    crit = [{"id": "a"}, {"id": "b"}]

    def chk(cid, result):
        return {"criterion_id": cid, "method": "replay", "result": result,
                "evidence": [{"type": "artifact", "digest": "sha256:x"}]}
    expect(derive_verification(crit, [chk("a", "pass"), chk("b", "pass")])
           == "verified", "row 1 (all pass) wrong")
    expect(derive_verification(crit, [chk("a", "pass"), chk("b", "fail")])
           == "partially_verified", "row 2 (pass + fail) wrong")
    expect(derive_verification(crit, [chk("a", "pass"),
                                      chk("b", "not_checked")])
           == "partially_verified", "row 2b (pass + not_checked) wrong")
    expect(derive_verification(crit, [chk("a", "fail"),
                                      chk("b", "not_checked")])
           == "failed_verification", "row 3 (fail, none passed) wrong")
    expect(derive_verification(crit, [chk("a", "not_checked")])
           == "unverified", "row 4 (nothing checked) wrong")
    return "all four rows of the verdict truth table hold"


def p5_evidence_required():
    harness, decl, session = scenario()
    harness.run_step(session, "s1", "alpha", lambda: {})
    harness.end_session(session)
    trace = harness.trace_of(session)
    bare = [{"criterion_id": "sc-1", "method": "replay", "result": "pass",
             "evidence": []}]
    expect_raises(ValidationError,
                  lambda: build_statement(session, decl, trace, bare,
                                          {"id": "v", "type": "automated"}),
                  "evidence-free check accepted")
    return "a check without evidence references is refused"


def p5_not_checked_honesty():
    crit = [{"id": "a"}, {"id": "b"}, {"id": "c"}, {"id": "d"}]

    def chk(cid, result):
        return {"criterion_id": cid, "method": "replay", "result": result,
                "evidence": [{"type": "artifact", "digest": "sha256:x"}]}
    checks = [chk("a", "pass"), chk("b", "pass"), chk("c", "fail"),
              chk("d", "not_checked")]
    expect(derive_verification(crit, checks) == "partially_verified",
           "completed-4/verified-2 shape did not derive "
           "partially_verified")
    return "pass/pass/fail/not_checked derives partially_verified (2 of 4)"


def p5_verdict_tamper_rejected():
    _, _, session, trace, envelope = _attested_fixture()
    import base64
    import json as _json
    statement = _json.loads(base64.b64decode(envelope["payload"]).decode())
    statement["predicate"]["summary"]["verification"] = "verified"
    forged = sign_envelope(statement, KEY, KEYID)  # even correctly signed
    result = verify_envelope(forged, key=KEY, session=session, trace=trace)
    expect(not result["valid"]
           and result["checks"]["verdict_derivation"] == "fail",
           "a claimed verdict that contradicts the checks was accepted")
    return "claimed verdict contradicting the checks is rejected"


def p5_trace_head_mismatch():
    _, _, session, trace, envelope = _attested_fixture()
    other_trace = _honest_trace()
    result = verify_envelope(envelope, key=KEY, session=session,
                             trace=other_trace)
    expect(not result["valid"]
           and result["checks"]["trace_head"] == "fail",
           "attestation accepted against the wrong trace")
    return "attestation against a different trace is rejected"


def p5_self_attestation_labelled():
    _, _, _, _, envelope = _attested_fixture()
    import base64
    import json as _json
    statement = _json.loads(base64.b64decode(envelope["payload"]).decode())
    verifier = statement["predicate"]["verifier"]
    expect(verifier.get("id") and verifier.get("type") == "automated",
           "verifier identity/type not declared in the predicate")
    return "verifier identity and type are declared in the predicate"


# ----------------------------------------------------------------------
# Cross-cutting
# ----------------------------------------------------------------------

def x_extension_tolerance_session():
    harness = Harness()
    decl = harness.register_declaration(make_declaration())
    task = make_task()
    task["x_example_note"] = "future field"
    session = harness.create_session(decl, task)
    expect(session.id, "session with an unknown field was rejected")
    return "unknown namespaced session field tolerated"


def x_critical_extension_rejected():
    doc = {
        "runattest_version": "0.1", "kind": "Session",
        "id": "urn:runattest:session:crit-1",
        "declaration": {"id": "a", "version": "1", "digest": "sha256:x"},
        "task": make_task(),
        "critical_extensions": ["x_unknown_org_semantics"],
    }
    expect_raises(ValidationError, lambda: Session(doc),
                  "unrecognised critical extension accepted")
    return "unrecognised critical extension rejected"


def x_worked_example():
    import subprocess
    demo = Path(__file__).resolve().parent.parent / "demo" / "demo_run.py"
    proc = subprocess.run([sys.executable, str(demo)],
                          capture_output=True, text=True, timeout=120)
    expect(proc.returncode == 0,
           f"worked example failed: {proc.stdout} {proc.stderr}")
    expect("verification=partially_verified" in proc.stdout
           and "criteria_passed=2/4" in proc.stdout,
           "worked example did not produce completed 4/4, verified 2/4")
    return "the spec's worked example reproduces: completed 4/4, " \
           "verified 2/4"


CASES = [
    ("Part 1", "MUST", "P1-1 digest stability across serialisations",
     p1_digest_stability),
    ("Part 1", "MUST", "P1-2 invalid side_effects rejected",
     p1_invalid_side_effects),
    ("Part 1", "MUST", "P1-3 undeclared tool refused, not run, traced",
     p1_undeclared_tool_refused),
    ("Part 1", "MUST", "P1-4 declaration digest mismatch rejected",
     p1_digest_mismatch_rejected),
    ("Part 1", "SHOULD", "P1-5 unknown extension field tolerated",
     p1_extension_tolerance),
    ("Part 2", "MUST", "P2-1 session without criteria refused",
     p2_no_criteria_refused),
    ("Part 2", "MUST", "P2-2 success criteria immutable",
     p2_criteria_immutable),
    ("Part 2", "MUST", "P2-3 plan digest recorded before first step",
     p2_plan_before_steps),
    ("Part 2", "MUST", "P2-4a terminal derivation: completed",
     p2_terminal_completed),
    ("Part 2", "MUST", "P2-4b terminal derivation: completed_with_denials",
     p2_terminal_completed_with_denials),
    ("Part 2", "MUST", "P2-4c terminal derivation: denied",
     p2_terminal_denied),
    ("Part 2", "MUST", "P2-4d terminal derivation: completed_partial",
     p2_terminal_completed_partial),
    ("Part 2", "MUST", "P2-4e terminal derivation: failed",
     p2_terminal_failed),
    ("Part 2", "MUST", "P2-4f terminal derivation: budget_exceeded",
     p2_terminal_budget_exceeded),
    ("Part 2", "MUST", "P2-5 cancel leaves a closed verifiable trace",
     p2_cancel_trace_closed),
    ("Part 3", "MUST", "P3-1 out-of-grant action refused and traced",
     p3_out_of_grant_refused),
    ("Part 3", "MUST", "P3-2 parallel budget invariant under concurrency",
     p3_parallel_budget_invariant),
    ("Part 3", "MUST", "P3-3 revocation effective before the next step",
     p3_revocation_effective),
    ("Part 3", "MUST", "P3-4 denial recorded; dependents blocked",
     p3_denial_recorded_and_propagates),
    ("Part 3", "MUST", "P3-5 hard budget cap stops spend",
     p3_budget_hard_stop),
    ("Part 4", "MUST", "P4-1 honest hash chain verifies", p4_chain_verifies),
    ("Part 4", "MUST", "P4-2 edited event rejected", p4_tamper_edit_rejected),
    ("Part 4", "MUST", "P4-3 deleted event detected",
     p4_tamper_delete_rejected),
    ("Part 4", "MUST", "P4-4 reordered events rejected",
     p4_tamper_reorder_rejected),
    ("Part 4", "MUST", "P4-5 cost reconciliation from the trace",
     p4_cost_reconciliation),
    ("Part 5", "MUST", "P5-1 DSSE signature verifies; wrong key rejected",
     p5_signature_verifies),
    ("Part 5", "MUST", "P5-2 criteria-digest mismatch rejected",
     p5_criteria_digest_mismatch),
    ("Part 5", "MUST", "P5-3 verdict truth table (all rows)",
     p5_verdict_truth_table),
    ("Part 5", "MUST", "P5-4 evidence required per check",
     p5_evidence_required),
    ("Part 5", "MUST", "P5-5 not_checked honesty (2 of 4 fixture)",
     p5_not_checked_honesty),
    ("Part 5", "MUST", "P5-6 verdict tampering rejected",
     p5_verdict_tamper_rejected),
    ("Part 5", "MUST", "P5-7 trace-head mismatch rejected",
     p5_trace_head_mismatch),
    ("Part 5", "MUST", "P5-8 verifier identity declared (labelled)",
     p5_self_attestation_labelled),
    ("Cross", "MUST", "X-1 unknown session extension tolerated",
     x_extension_tolerance_session),
    ("Cross", "MUST", "X-2 unrecognised critical extension rejected",
     x_critical_extension_rejected),
    ("Cross", "MUST", "X-3 worked example end to end", x_worked_example),
]


def main() -> int:
    for part, level, name, fn in CASES:
        case(part, level, name, fn)
    must_total = must_pass = should_total = should_pass = 0
    for part, level, name, ok, detail in RESULTS:
        mark = "PASS" if ok else "FAIL"
        print(f"[{mark}] {name} — {detail}")
        if level == "MUST":
            must_total += 1
            must_pass += 1 if ok else 0
        else:
            should_total += 1
            should_pass += 1 if ok else 0
    print(f"CONFORMANCE: {must_pass}/{must_total} MUST cases pass; "
          f"{should_pass}/{should_total} SHOULD cases pass")
    return 0 if must_pass == must_total else 1


if __name__ == "__main__":
    raise SystemExit(main())
