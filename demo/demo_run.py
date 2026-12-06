#!/usr/bin/env python3
"""RunAttest demo — the spec's worked example, executed end to end.

A four-step research-brief run on the reference harness: three
research steps and a write step. One research step fails once and is
retried (recovery is a trace event, not an edit). All four steps
complete. The verifier then checks the four success criteria declared
before execution:

  sc-1  every sub-question answered with a cited source ... pass
  sc-2  every computed figure reproduces from cited inputs . pass
  sc-3  no claim without a citation ........................ FAIL
        (the judge found one uncited claim in the brief)
  sc-4  the publication step was approved .................. not_checked
        (the external CMS record was unreachable; recorded
         honestly rather than assumed)

Result: completed 4/4, verified 2/4 — the sentence this protocol
exists to make portable. The demo emits a real DSSE-signed
attestation (demo key, clearly labelled) and verifies it back.

Run:  python3 demo/demo_run.py [--out attestation.json]
"""

from __future__ import annotations

import argparse
import base64
import itertools
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from runattest import Harness, Verifier, verify_envelope  # noqa: E402

# DEMO KEY — for this demonstration only. Not a secret; never use it
# to protect anything real. Production signing needs an asymmetric
# signer (see README, known gaps).
DEMO_KEY = b"runattest-demo-key-not-a-secret"
DEMO_KEYID = "demo-key-1"

_ticks = itertools.count()


def demo_clock():
    n = next(_ticks)
    return f"2026-12-06T17:{n // 60:02d}:{n % 60:02d}Z"


DECLARATION = {
    "runattest_version": "0.1",
    "kind": "AgentDeclaration",
    "id": "urn:runattest:agent:research-brief-writer",
    "version": "0.9.0",
    "name": "research-brief-writer",
    "role": "Answer a four-part research question and write a brief",
    "tools": [
        {"name": "search", "side_effects": "external"},
        {"name": "fetch", "side_effects": "external"},
        {"name": "compute", "side_effects": "compute"},
        {"name": "write_file", "side_effects": "workspace"},
    ],
    "model_policy": {"class": "frontier", "providers": ["any"], "pin": None},
    "memory_scope": [{"store": "project_facts", "access": "read"}],
    "budget_defaults": {
        "max_cost": {"amount": 1.00, "currency": "USD"},
        "max_tokens": 100000, "max_steps": 30,
        "max_wall_clock_seconds": 1800,
    },
}

TASK = {
    "goal": "Answer a four-part research question and write a brief",
    "success_criteria": [
        {"id": "sc-1", "statement": "Every sub-question answered with a "
         "cited source", "check": {"method": "human-review",
                                   "ref": "review://brief"}},
        {"id": "sc-2", "statement": "Every computed figure reproduces "
         "from the cited inputs", "check": {"method": "replay",
                                             "ref": "replay://figures"}},
        {"id": "sc-3", "statement": "The brief contains no claim "
         "without a citation", "check": {"method": "model-judge",
                                          "ref": "judge://citations"}},
        {"id": "sc-4", "statement": "The brief's publication step was "
         "approved", "check": {"method": "external-system",
                                "ref": "cms://publication-record"}},
    ],
}

PLAN = [
    {"id": "step-1", "tool": "search", "title": "Research sub-questions 1-2"},
    {"id": "step-2", "tool": "fetch", "title": "Fetch and read sources"},
    {"id": "step-3", "tool": "compute", "title": "Compute the figures"},
    {"id": "step-4", "tool": "write_file", "title": "Write the brief",
     "depends_on": ["step-1", "step-2", "step-3"]},
]

GRANT = {
    "runattest_version": "0.1",
    "kind": "CapabilityGrant",
    "id": "urn:runattest:grant:demo-1",
    "session_id": None,  # bound at issue time
    "issued_by": "harness",
    "capabilities": [
        {"resource": "tool:search", "actions": ["call"]},
        {"resource": "tool:fetch", "actions": ["call"]},
        {"resource": "tool:compute", "actions": ["call"]},
        {"resource": "tool:write_file", "actions": ["call"]},
        {"resource": "network:egress", "actions": ["connect"],
         "constraints": {"hosts": ["search.example"]}},
    ],
    "budget": {
        "max_cost": {"amount": 1.00, "currency": "USD"},
        "max_tokens": 100000, "max_steps": 30,
        "max_wall_clock_seconds": 1800,
    },
    "expires_at": "2026-12-06T18:00:00Z",
    "revocable": True,
}


def _cost(amount, tin, tout):
    return {"amount": amount, "currency": "USD",
            "input_tokens": tin, "output_tokens": tout}


def main() -> int:
    parser = argparse.ArgumentParser(description="RunAttest demo run")
    parser.add_argument("--out", help="write the attestation envelope "
                                      "JSON to this path")
    args = parser.parse_args()

    harness = Harness(clock=demo_clock)
    decl = harness.register_declaration(DECLARATION)
    session = harness.create_session(
        decl, TASK, session_id="urn:runattest:session:demo-0001",
        sandbox={"profile": "workspace-write",
                 "network": "deny-by-default",
                 "egress_allow": ["search.example"]})
    harness.set_plan(session, PLAN, mode="dynamic")
    grant_doc = dict(GRANT, session_id=session.id)
    harness.issue_grant(session, grant_doc)

    # Steps execute. Step 2's first attempt fails (a source fetch
    # errors); the retry succeeds — recovery is part of the record.
    harness.run_step(session, "step-1", "search",
                     lambda: {"cost": _cost(0.021, 1200, 300),
                              "result_digest": "sha256:" + "a" * 64},
                     est_cost=0.03, est_tokens=2000)
    attempts = {"n": 0}

    def flaky_fetch():
        attempts["n"] += 1
        if attempts["n"] == 1:
            raise RuntimeError("source fetch timed out")
        return {"cost": _cost(0.014, 2000, 150),
                "result_digest": "sha256:" + "b" * 64}

    harness.run_step(session, "step-2", "fetch", flaky_fetch,
                     est_cost=0.02, est_tokens=3000, attempts=2)
    harness.run_step(session, "step-3", "compute",
                     lambda: {"cost": _cost(0.006, 400, 90),
                              "result_digest": "sha256:" + "c" * 64},
                     est_cost=0.01, est_tokens=1000)
    harness.run_step(session, "step-4", "write_file",
                     lambda: {"cost": _cost(0.018, 2600, 700),
                              "result_digest": "sha256:" + "d" * 64},
                     est_cost=0.03, est_tokens=4000)

    terminal = harness.end_session(session)
    trace = harness.trace_of(session)
    counts = session.summary_counts()
    print(f"session terminal state (derived): {terminal}")
    print(f"steps completed: {counts['steps_completed']}/"
          f"{counts['steps_total']}")
    print(f"trace events: {len(trace)}; chain verifies: "
          f"{trace.verify_chain()[0]}; total cost: {trace.total_cost()}")

    # The verifier checks the pre-declared criteria and signs.
    checks = [
        {"criterion_id": "sc-1", "method": "human-review", "result": "pass",
         "evidence": [{"type": "trace-range", "from_seq": 3, "to_seq": 12}],
         "detail": "All four sub-questions answered with cited sources"},
        {"criterion_id": "sc-2", "method": "replay", "result": "pass",
         "evidence": [{"type": "artifact",
                       "digest": "sha256:" + "c" * 64}],
         "detail": "Figures reproduce from the cited inputs under replay"},
        {"criterion_id": "sc-3", "method": "model-judge", "result": "fail",
         "evidence": [{"type": "artifact",
                       "digest": "sha256:" + "d" * 64}],
         "detail": "One uncited claim found in section 2 of the brief"},
        {"criterion_id": "sc-4", "method": "external-system",
         "result": "not_checked",
         "evidence": [{"type": "external-ref",
                       "uri": "cms://publication-record"}],
         "detail": "CMS record unreachable at verification time; "
                   "recorded as not checked rather than assumed"},
    ]
    verifier = Verifier("verifier://demo-reviewer", DEMO_KEY, DEMO_KEYID,
                        verifier_type="hybrid", version="0.1.0")
    envelope = verifier.attest(session, decl, trace, checks,
                               issued_at="2026-12-06T17:09:02Z")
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
    else:
        print("attestation envelope (DSSE):")
        print(json.dumps(envelope, indent=2))
    return 0 if (terminal == "completed" and result["valid"]
                  and summary["verification"] == "partially_verified") else 1


if __name__ == "__main__":
    raise SystemExit(main())
