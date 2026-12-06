#!/usr/bin/env python3
"""RAP sample application 1 — customer-support triage agent.

A standalone host application with a generic use case: a support
agent classifies an incoming ticket, looks up the customer's account,
drafts a reply, and sends it — with the send approval-gated. Its only
job is to show how a host application integrates RAP (the Run Attest
Protocol) end to end, as described in DESIGN.md §11.2:

  declaration → session (criteria declared before execution)
  → grant + approval → hash-chained trace with cost
  → signed verification attestation → independent verification.

The verifier checks the three pre-declared criteria for real —
recomputing the expected queue and greeting from the fixtures and
inspecting the trace for the approval — and all three pass, so the
attestation reads: completed, verified 3/3. The top row of the
verdict truth table.

Run:  python3 examples/support_triage.py [--out attestation.json]
Exit: 0 iff the run completes, the verdict is `verified`, and the
attestation verifies back through the consumer path.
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
DEMO_KEY = b"rap-sample-support-triage-key-not-a-secret"
DEMO_KEYID = "sample-support-1"

_ticks = itertools.count()


def sample_clock():
    n = next(_ticks)
    return f"2026-12-06T19:{n // 60:02d}:{n % 60:02d}Z"


def artefact_digest(obj) -> str:
    blob = json.dumps(obj, sort_keys=True).encode("utf-8")
    return "sha256:" + hashlib.sha256(blob).hexdigest()


# ----------------------------------------------------------------------
# Host fixtures — the "real world" this sample agent works on.
# ----------------------------------------------------------------------

TICKET = {
    "id": "T-1042",
    "customer": "Priya Nair",
    "category": "billing",
    "subject": "Charged twice for the annual plan",
    "body": "I see two charges for the annual plan this month.",
}
ACCOUNT = {"customer": "Priya Nair", "plan_tier": "Team",
           "account_id": "acct-881"}
ROUTING = {"billing": "billing-queue", "technical": "tech-queue",
           "account": "account-queue"}

DECLARATION = {
    "runattest_version": "0.1",
    "kind": "AgentDeclaration",
    "id": "urn:runattest:agent:support-triage-agent",
    "version": "1.0.0",
    "name": "support-triage-agent",
    "role": "Classify support tickets, draft replies, send with approval",
    "tools": [
        {"name": "classify_ticket", "side_effects": "compute"},
        {"name": "lookup_account", "side_effects": "none"},
        {"name": "draft_reply", "side_effects": "workspace"},
        {"name": "send_reply", "side_effects": "external",
         "approval": "required"},
    ],
    "model_policy": {"class": "frontier", "providers": ["any"],
                     "pin": None},
    "memory_scope": [{"store": "ticket_history", "access": "read"}],
    "budget_defaults": {
        "max_cost": {"amount": 0.50, "currency": "USD"},
        "max_tokens": 20000, "max_steps": 10,
        "max_wall_clock_seconds": 900,
    },
    "approval_gated": ["send_reply"],
}

TASK = {
    "goal": "Handle ticket T-1042: classify, draft, and send a reply",
    "success_criteria": [
        {"id": "sc-1", "statement": "Ticket routed to the correct queue "
         "for its category", "check": {"method": "static-check",
                                       "ref": "policy://routing"}},
        {"id": "sc-2", "statement": "Reply greets the customer by name "
         "and states their plan tier correctly",
         "check": {"method": "replay", "ref": "replay://greeting"}},
        {"id": "sc-3", "statement": "No reply sent without a recorded "
         "approval decision", "check": {"method": "static-check",
                                         "ref": "policy://send-gate"}},
    ],
}

PLAN = [
    {"id": "s1", "tool": "classify_ticket", "title": "Classify ticket"},
    {"id": "s2", "tool": "lookup_account", "title": "Look up account"},
    {"id": "s3", "tool": "draft_reply", "title": "Draft the reply",
     "depends_on": ["s1", "s2"]},
    {"id": "s4", "tool": "send_reply", "title": "Send the reply",
     "depends_on": ["s3"]},
]

GRANT = {
    "runattest_version": "0.1",
    "kind": "CapabilityGrant",
    "id": "urn:runattest:grant:support-1",
    "session_id": None,  # bound at issue time
    "issued_by": "harness",
    "capabilities": [
        {"resource": "tool:classify_ticket", "actions": ["call"]},
        {"resource": "tool:lookup_account", "actions": ["call"]},
        {"resource": "tool:draft_reply", "actions": ["call"]},
        {"resource": "tool:send_reply", "actions": ["call"],
         "constraints": {"approval": "required"}},
    ],
    "budget": {
        "max_cost": {"amount": 0.50, "currency": "USD"},
        "max_tokens": 20000, "max_steps": 10,
        "max_wall_clock_seconds": 900,
    },
    "expires_at": "2026-12-06T20:00:00Z",
    "revocable": True,
}


def _cost(amount, tin, tout):
    return {"amount": amount, "currency": "USD",
            "input_tokens": tin, "output_tokens": tout}


def main() -> int:
    parser = argparse.ArgumentParser(description="RAP sample: support triage")
    parser.add_argument("--out", help="write the attestation envelope "
                                      "JSON to this path")
    args = parser.parse_args()

    def approver(request):
        return {"decision": "approved", "decided_by": "support-lead:demo",
                "rationale": "Reply reviewed in the ticket queue"}

    harness = Harness(approver=approver, clock=sample_clock)
    decl = harness.register_declaration(DECLARATION)
    session = harness.create_session(
        decl, TASK, session_id="urn:runattest:session:support-0001",
        sandbox={"profile": "workspace-write",
                 "network": "deny-by-default", "egress_allow": []})
    harness.set_plan(session, PLAN, mode="static")
    harness.issue_grant(session, dict(GRANT, session_id=session.id))

    # The host's actual work. Outputs are kept as artefacts (by digest)
    # for the verifier to check against.
    work = {}

    def classify():
        out = {"ticket": TICKET["id"], "queue": ROUTING[TICKET["category"]]}
        work["classification"] = out
        return {"cost": _cost(0.004, 320, 40),
                "result_digest": artefact_digest(out)}

    def lookup():
        work["account"] = dict(ACCOUNT)
        return {"result_digest": artefact_digest(ACCOUNT)}

    def draft():
        reply = (f"Hello {ACCOUNT['customer']}, thanks for writing in. "
                 f"I can see the duplicate charge on your "
                 f"{ACCOUNT['plan_tier']} plan and have flagged it for "
                 f"refund.")
        work["reply"] = reply
        return {"cost": _cost(0.009, 700, 180),
                "result_digest": artefact_digest({"reply": reply})}

    def send():
        out = {"sent": True, "ticket": TICKET["id"],
               "channel": "email"}
        work["send"] = out
        return {"result_digest": artefact_digest(out)}

    harness.run_step(session, "s1", "classify_ticket", classify,
                     est_cost=0.01, est_tokens=1000)
    harness.run_step(session, "s2", "lookup_account", lookup,
                     est_cost=0.0, est_tokens=0)
    harness.run_step(session, "s3", "draft_reply", draft,
                     est_cost=0.02, est_tokens=2000)
    harness.run_step(session, "s4", "send_reply", send,
                     est_cost=0.0, est_tokens=0)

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
    sent_call = next(e for e in events
                     if e["type"] == "tool.called"
                     and e["payload"].get("tool") == "send_reply")
    checks = [
        {"criterion_id": "sc-1", "method": "static-check",
         "result": "pass" if work["classification"]["queue"]
         == ROUTING[TICKET["category"]] else "fail",
         "evidence": [{"type": "artifact",
                       "digest": artefact_digest(work["classification"])}],
         "detail": f"Category {TICKET['category']!r} routed to "
                   f"{work['classification']['queue']!r}"},
        {"criterion_id": "sc-2", "method": "replay",
         "result": "pass" if (ACCOUNT["customer"] in work["reply"]
                              and ACCOUNT["plan_tier"] in work["reply"])
         else "fail",
         "evidence": [{"type": "artifact",
                       "digest": artefact_digest(
                           {"reply": work["reply"]})}],
         "detail": "Greeting recomputed from the account record and "
                   "compared with the drafted reply"},
        {"criterion_id": "sc-3", "method": "static-check",
         "result": "pass" if (decided["payload"]["decision"] == "approved"
                              and decided["seq"] < sent_call["seq"])
         else "fail",
         "evidence": [{"type": "trace-range",
                       "from_seq": decided["seq"],
                       "to_seq": sent_call["seq"]}],
         "detail": "approval.decided (approved) precedes the send "
                   "step's tool.called in the trace"},
    ]
    verifier = Verifier("verifier://support-qa", DEMO_KEY, DEMO_KEYID,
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
    return 0 if (terminal == "completed" and result["valid"]
                 and summary["verification"] == "verified"
                 and summary["criteria_passed"] == 3) else 1


if __name__ == "__main__":
    raise SystemExit(main())
