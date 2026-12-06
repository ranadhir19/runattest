#!/usr/bin/env python3
"""RAP sample application 2 — invoice-processing agent.

A standalone host application with a generic use case: an agent
extracts fields from invoices, validates their totals, and posts
them to a ledger — the posting step approval-gated, the session under
a hard budget. Its only job is to show how a host application
integrates RAP (the Run Attest Protocol) end to end, as described in
DESIGN.md §11.2.

One fixture invoice's stated total does not equal the sum of its line
items. The validation step *completes* — finding that mismatch is its
job — but the pre-declared arithmetic criterion *fails* its replay
check, so the attestation reads: completed, partially_verified 2/3.
The completed/verified split, in a money-adjacent flow where the
distinction is the whole point.

Run:  python3 examples/invoice_processing.py [--out attestation.json]
Exit: 0 iff the run completes, the verdict is `partially_verified`
with the arithmetic check failed, and the attestation verifies back
through the consumer path.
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

from runattest import Harness, Verifier, verify_envelope  # noqa: E402

# DEMO KEY — for this sample only. Not a secret; never use it to
# protect anything real. Production signing needs an asymmetric
# signer (see README, known gaps).
DEMO_KEY = b"rap-sample-invoice-processing-key-not-a-secret"
DEMO_KEYID = "sample-invoice-1"

_ticks = itertools.count()


def sample_clock():
    n = next(_ticks)
    return f"2026-12-06T19:{n // 60:02d}:{n % 60:02d}Z"


def artefact_digest(obj) -> str:
    blob = json.dumps(obj, sort_keys=True).encode("utf-8")
    return "sha256:" + hashlib.sha256(blob).hexdigest()


# ----------------------------------------------------------------------
# Host fixtures. INV-1002's stated total (105.00) does not equal the
# sum of its line items (75.50 + 24.50 = 100.00) — deliberately.
# ----------------------------------------------------------------------

INVOICES = [
    {"id": "INV-1001", "vendor": "Acme Office Supplies",
     "line_items": [120.00, 30.00], "stated_total": 150.00},
    {"id": "INV-1002", "vendor": "Northwind Traders",
     "line_items": [75.50, 24.50], "stated_total": 105.00},
]

DECLARATION = {
    "runattest_version": "0.1",
    "kind": "AgentDeclaration",
    "id": "urn:runattest:agent:invoice-processing-agent",
    "version": "1.0.0",
    "name": "invoice-processing-agent",
    "role": "Extract invoice fields, validate totals, post to ledger",
    "tools": [
        {"name": "extract_fields", "side_effects": "compute"},
        {"name": "validate_totals", "side_effects": "compute"},
        {"name": "post_ledger", "side_effects": "external",
         "approval": "required"},
    ],
    "model_policy": {"class": "frontier", "providers": ["any"],
                     "pin": None},
    "memory_scope": [{"store": "vendor_directory", "access": "read"}],
    "budget_defaults": {
        "max_cost": {"amount": 0.25, "currency": "USD"},
        "max_tokens": 10000, "max_steps": 10,
        "max_wall_clock_seconds": 900,
    },
    "approval_gated": ["post_ledger"],
}

TASK = {
    "goal": "Process the two-invoice batch and post what validates",
    "success_criteria": [
        {"id": "sc-1", "statement": "Every posted invoice's stated "
         "total equals the sum of its line items",
         "check": {"method": "replay", "ref": "replay://totals"}},
        {"id": "sc-2", "statement": "No ledger posting without a "
         "recorded approval decision",
         "check": {"method": "static-check", "ref": "policy://posting-gate"}},
        {"id": "sc-3", "statement": "Session spend stayed within the "
         "declared budget cap",
         "check": {"method": "static-check", "ref": "policy://budget"}},
    ],
}

PLAN = [
    {"id": "s1", "tool": "extract_fields", "title": "Extract fields"},
    {"id": "s2", "tool": "validate_totals", "title": "Validate totals",
     "depends_on": ["s1"]},
    {"id": "s3", "tool": "post_ledger", "title": "Post valid invoices",
     "depends_on": ["s2"]},
]

GRANT = {
    "runattest_version": "0.1",
    "kind": "CapabilityGrant",
    "id": "urn:runattest:grant:invoice-1",
    "session_id": None,  # bound at issue time
    "issued_by": "harness",
    "capabilities": [
        {"resource": "tool:extract_fields", "actions": ["call"]},
        {"resource": "tool:validate_totals", "actions": ["call"]},
        {"resource": "tool:post_ledger", "actions": ["call"],
         "constraints": {"approval": "required"}},
    ],
    "budget": {
        "max_cost": {"amount": 0.25, "currency": "USD"},
        "max_tokens": 10000, "max_steps": 10,
        "max_wall_clock_seconds": 900,
    },
    "expires_at": "2026-12-06T20:00:00Z",
    "revocable": True,
}

BUDGET_CAP = GRANT["budget"]["max_cost"]["amount"]


def _cost(amount, tin, tout):
    return {"amount": amount, "currency": "USD",
            "input_tokens": tin, "output_tokens": tout}


def main() -> int:
    parser = argparse.ArgumentParser(
        description="RAP sample: invoice processing")
    parser.add_argument("--out", help="write the attestation envelope "
                                      "JSON to this path")
    args = parser.parse_args()

    def approver(request):
        return {"decision": "approved", "decided_by": "finance-lead:demo",
                "rationale": "Post only the invoices validation cleared"}

    harness = Harness(approver=approver, clock=sample_clock)
    decl = harness.register_declaration(DECLARATION)
    session = harness.create_session(
        decl, TASK, session_id="urn:runattest:session:invoice-0001",
        sandbox={"profile": "workspace-write",
                 "network": "deny-by-default", "egress_allow": []})
    harness.set_plan(session, PLAN, mode="static")
    harness.issue_grant(session, dict(GRANT, session_id=session.id))

    work = {}

    def extract():
        work["extracted"] = [dict(inv) for inv in INVOICES]
        return {"cost": _cost(0.012, 900, 220),
                "result_digest": artefact_digest(work["extracted"])}

    def validate():
        report = []
        for inv in work["extracted"]:
            computed = round(sum(inv["line_items"]), 2)
            report.append({"id": inv["id"], "computed_total": computed,
                           "stated_total": inv["stated_total"],
                           "ok": computed == inv["stated_total"]})
        work["validation"] = report
        return {"cost": _cost(0.003, 300, 60),
                "result_digest": artefact_digest(report)}

    def post():
        posted = [r["id"] for r in work["validation"] if r["ok"]]
        work["posted"] = posted
        return {"cost": _cost(0.002, 120, 30),
                "result_digest": artefact_digest({"posted": posted})}

    harness.run_step(session, "s1", "extract_fields", extract,
                     est_cost=0.02, est_tokens=2000)
    harness.run_step(session, "s2", "validate_totals", validate,
                     est_cost=0.01, est_tokens=1000)
    harness.run_step(session, "s3", "post_ledger", post,
                     est_cost=0.01, est_tokens=1000)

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
    posted_call = next(e for e in events
                       if e["type"] == "tool.called"
                       and e["payload"].get("tool") == "post_ledger")
    bad = [r for r in work["validation"] if not r["ok"]]
    spent = trace.total_cost().get("USD", 0.0)
    checks = [
        {"criterion_id": "sc-1", "method": "replay",
         "result": "fail" if bad else "pass",
         "evidence": [{"type": "artifact",
                       "digest": artefact_digest(work["validation"])}],
         "detail": ("Replayed totals from line items: "
                    + "; ".join(
                        f"{r['id']} computed {r['computed_total']:.2f} "
                        f"vs stated {r['stated_total']:.2f}"
                        for r in work["validation"]))},
        {"criterion_id": "sc-2", "method": "static-check",
         "result": "pass" if (decided["payload"]["decision"] == "approved"
                              and decided["seq"] < posted_call["seq"])
         else "fail",
         "evidence": [{"type": "trace-range",
                       "from_seq": decided["seq"],
                       "to_seq": posted_call["seq"]}],
         "detail": "approval.decided (approved) precedes the posting "
                   "step's tool.called in the trace"},
        {"criterion_id": "sc-3", "method": "static-check",
         "result": "pass" if spent <= BUDGET_CAP else "fail",
         "evidence": [{"type": "trace-range", "from_seq": 1,
                       "to_seq": len(events)}],
         "detail": f"Trace-reconciled spend {spent:.3f} USD against "
                   f"the {BUDGET_CAP:.2f} USD cap"},
    ]
    verifier = Verifier("verifier://finance-controls", DEMO_KEY,
                        DEMO_KEYID, verifier_type="automated",
                        version="0.1.0")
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
    sc1 = next(c for c in checks if c["criterion_id"] == "sc-1")
    return 0 if (terminal == "completed" and result["valid"]
                 and summary["verification"] == "partially_verified"
                 and summary["criteria_passed"] == 2
                 and sc1["result"] == "fail") else 1


if __name__ == "__main__":
    raise SystemExit(main())
