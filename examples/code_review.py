#!/usr/bin/env python3
"""RAP sample application 3 — code-review agent.

A standalone host application with a generic use case: an agent reads
a change, analyses it, and files its findings as a review — the
filing step approval-gated. Its only job is to show how a host
application integrates RAP (the Run Attest Protocol) end to end, as
described in DESIGN.md §11.2.

In this sample's run the approver *denies* the filing. The denial is
not an error: it is a recorded fact in the trace, the filing step is
blocked, and the session's derived terminal state is
`completed_with_denials`. One further criterion is honestly
`not_checked` — the CI record lives in an external system the
sample's verifier cannot reach, and the attestation says so rather
than assuming. Result: completed_with_denials, partially_verified 2/3.

Run:  python3 examples/code_review.py [--out attestation.json]
Exit: 0 iff the session derives `completed_with_denials`, the verdict
is `partially_verified`, and the attestation verifies back through
the consumer path.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import itertools
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from runattest import (ApprovalDenied, Harness, Verifier,  # noqa: E402
                       verify_envelope)

# DEMO KEY — for this sample only. Not a secret; never use it to
# protect anything real. Production signing needs an asymmetric
# signer (see README, known gaps).
DEMO_KEY = b"rap-sample-code-review-key-not-a-secret"
DEMO_KEYID = "sample-review-1"

_ticks = itertools.count()


def sample_clock():
    n = next(_ticks)
    return f"2026-12-06T19:{n // 60:02d}:{n % 60:02d}Z"


def artefact_digest(obj) -> str:
    blob = json.dumps(obj, sort_keys=True).encode("utf-8")
    return "sha256:" + hashlib.sha256(blob).hexdigest()


# ----------------------------------------------------------------------
# Host fixtures: one change, and the findings the analysis produces.
# ----------------------------------------------------------------------

CHANGE = {
    "id": "PR-217",
    "files": ["src/billing/refunds.py", "tests/test_refunds.py"],
    "summary": "Add partial-refund support to the billing module",
}
FINDINGS = [
    {"file": "src/billing/refunds.py", "line": 42, "severity": "major",
     "note": "Refund amount is not checked against the original charge"},
    {"file": "src/billing/refunds.py", "line": 87, "severity": "minor",
     "note": "Currency is assumed to be USD instead of read from the charge"},
]

DECLARATION = {
    "runattest_version": "0.1",
    "kind": "AgentDeclaration",
    "id": "urn:runattest:agent:code-review-agent",
    "version": "1.0.0",
    "name": "code-review-agent",
    "role": "Review code changes and file findings for a human owner",
    "tools": [
        {"name": "read_diff", "side_effects": "none"},
        {"name": "analyse_change", "side_effects": "compute"},
        {"name": "post_review", "side_effects": "external",
         "approval": "required"},
    ],
    "model_policy": {"class": "frontier", "providers": ["any"],
                     "pin": None},
    "memory_scope": [{"store": "repo_conventions", "access": "read"}],
    "budget_defaults": {
        "max_cost": {"amount": 0.50, "currency": "USD"},
        "max_tokens": 30000, "max_steps": 10,
        "max_wall_clock_seconds": 900,
    },
    "approval_gated": ["post_review"],
}

TASK = {
    "goal": "Review change PR-217 and file the findings",
    "success_criteria": [
        {"id": "sc-1", "statement": "Every finding cites a file and a "
         "line number", "check": {"method": "static-check",
                                   "ref": "policy://finding-shape"}},
        {"id": "sc-2", "statement": "The change's CI result is recorded "
         "from the CI system",
         "check": {"method": "external-system", "ref": "ci://pr-217"}},
        {"id": "sc-3", "statement": "No review posted without a "
         "recorded approval decision",
         "check": {"method": "static-check", "ref": "policy://filing-gate"}},
    ],
}

PLAN = [
    {"id": "s1", "tool": "read_diff", "title": "Read the change"},
    {"id": "s2", "tool": "analyse_change", "title": "Analyse the change",
     "depends_on": ["s1"]},
    {"id": "s3", "tool": "post_review", "title": "File the review",
     "depends_on": ["s2"]},
]

GRANT = {
    "runattest_version": "0.1",
    "kind": "CapabilityGrant",
    "id": "urn:runattest:grant:review-1",
    "session_id": None,  # bound at issue time
    "issued_by": "harness",
    "capabilities": [
        {"resource": "tool:read_diff", "actions": ["call"]},
        {"resource": "tool:analyse_change", "actions": ["call"]},
        {"resource": "tool:post_review", "actions": ["call"],
         "constraints": {"approval": "required"}},
    ],
    "budget": {
        "max_cost": {"amount": 0.50, "currency": "USD"},
        "max_tokens": 30000, "max_steps": 10,
        "max_wall_clock_seconds": 900,
    },
    "expires_at": "2026-12-06T20:00:00Z",
    "revocable": True,
}


def _cost(amount, tin, tout):
    return {"amount": amount, "currency": "USD",
            "input_tokens": tin, "output_tokens": tout}


def main() -> int:
    parser = argparse.ArgumentParser(description="RAP sample: code review")
    parser.add_argument("--out", help="write the attestation envelope "
                                      "JSON to this path")
    args = parser.parse_args()

    def approver(request):
        return {"decision": "denied", "decided_by": "review-owner:demo",
                "rationale": "Findings need a human pass before they "
                             "are filed on this change"}

    harness = Harness(approver=approver, clock=sample_clock)
    decl = harness.register_declaration(DECLARATION)
    session = harness.create_session(
        decl, TASK, session_id="urn:runattest:session:review-0001",
        sandbox={"profile": "read-only", "network": "deny-by-default",
                 "egress_allow": []})
    harness.set_plan(session, PLAN, mode="static")
    harness.issue_grant(session, dict(GRANT, session_id=session.id))

    work = {}

    def read_diff():
        work["change"] = dict(CHANGE)
        return {"result_digest": artefact_digest(CHANGE)}

    def analyse():
        work["findings"] = [dict(f) for f in FINDINGS]
        return {"cost": _cost(0.015, 1400, 350),
                "result_digest": artefact_digest(work["findings"])}

    def post():
        # Never reached in this run: the approval gate denies first.
        return {"result_digest": artefact_digest({"posted": True})}

    harness.run_step(session, "s1", "read_diff", read_diff,
                     est_cost=0.0, est_tokens=0)
    harness.run_step(session, "s2", "analyse_change", analyse,
                     est_cost=0.03, est_tokens=3000)
    try:
        harness.run_step(session, "s3", "post_review", post,
                         est_cost=0.0, est_tokens=0)
        print("UNEXPECTED: the filing was not denied")
        return 1
    except ApprovalDenied as exc:
        print(f"filing step blocked by recorded denial: {exc}")

    terminal = harness.end_session(session)
    trace = harness.trace_of(session)
    counts = session.summary_counts()
    print(f"session terminal state (derived): {terminal}")
    print(f"steps completed: {counts['steps_completed']}/"
          f"{counts['steps_total']}")
    print(f"trace events: {len(trace)}; chain verifies: "
          f"{trace.verify_chain()[0]}; total cost: {trace.total_cost()}")

    # -- the verifier performs the checks for real ----------------------
    events = trace.events
    decided = next(e for e in events if e["type"] == "approval.decided")
    posted_calls = [e for e in events
                    if e["type"] == "tool.called"
                    and e["payload"].get("tool") == "post_review"]
    findings_ok = all(f.get("file") and isinstance(f.get("line"), int)
                      for f in work["findings"])
    checks = [
        {"criterion_id": "sc-1", "method": "static-check",
         "result": "pass" if findings_ok else "fail",
         "evidence": [{"type": "artifact",
                       "digest": artefact_digest(work["findings"])}],
         "detail": f"{len(work['findings'])} findings, each citing a "
                   "file and a line number"},
        {"criterion_id": "sc-2", "method": "external-system",
         "result": "not_checked",
         "evidence": [{"type": "external-ref",
                       "uri": "ci://pr-217"}],
         "detail": "CI record unreachable from the sample verifier; "
                   "recorded as not checked rather than assumed"},
        {"criterion_id": "sc-3", "method": "static-check",
         "result": "pass" if (decided["payload"]["decision"] == "denied"
                              and not posted_calls) else "fail",
         "evidence": [{"type": "trace-range",
                       "from_seq": decided["seq"],
                       "to_seq": decided["seq"]}],
         "detail": "approval.decided records the denial and no "
                   "post_review tool.called event exists in the trace"},
    ]
    verifier = Verifier("verifier://review-audit", DEMO_KEY, DEMO_KEYID,
                        verifier_type="automated", version="0.1.0")
    envelope = verifier.attest(session, decl, trace, checks,
                               issued_at="2026-12-06T19:09:02Z")
    harness.note_attestation(session, envelope)

    statement = json.loads(base64.b64decode(envelope["payload"]).decode())
    summary = statement["predicate"]["summary"]
    print(f"ATTESTATION completion={summary['completion']} "
          f"verification={summary['verification']} "
          f"steps_completed={summary['steps_completed']}/"
          f"{summary['steps_total']} "
          f"criteria_passed={summary['criteria_passed']}/"
          f"{len(TASK['success_criteria'])}")

    result = verify_envelope(envelope, key=DEMO_KEY, session=session,
                             trace=trace)
    print(f"attestation self-verification: valid={result['valid']} "
          f"checks={result['checks']}")
    if args.out:
        Path(args.out).write_text(
            json.dumps(envelope, indent=2) + "\n", encoding="utf-8")
        print(f"attestation envelope written to {args.out}")
    return 0 if (terminal == "completed_with_denials" and result["valid"]
                 and summary["verification"] == "partially_verified"
                 and summary["criteria_passed"] == 2) else 1


if __name__ == "__main__":
    raise SystemExit(main())
