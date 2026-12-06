"""Part 5 — Verification Attestation.

The piece no adjacent standard provides: a signed, portable statement
of what was checked about a run's result, against which pre-declared
criteria, by what method, citing what evidence, and what passed.

The attestation is an in-toto Statement carried in a DSSE envelope,
with predicate type ``https://runattest.dev/attestation/v1``. The
verdict is derived from the checks by the normative truth table —
never free text — and completion and verification stay on separate
axes: ``completed`` says nothing about ``verified``.

Signing profile (v0.1 reference implementation): DSSE pre-auth
encoding with HMAC-SHA256, keyid-labelled. This is a *demo profile*:
it proves the envelope mechanics with the standard library only.
Production deployments need an asymmetric signer (the spec anticipates
a Sigstore-style keyless profile); that gap is recorded in the README.
"""

from __future__ import annotations

import base64
import copy
import hashlib
import hmac
import json

from .canonical import canonical_bytes, digest as _digest
from .errors import ValidationError
from .session import CHECK_METHODS, TERMINAL_STATES

PREDICATE_TYPE = "https://runattest.dev/attestation/v1"
STATEMENT_TYPE = "https://in-toto.io/Statement/v1"
PAYLOAD_TYPE = "application/vnd.in-toto+json"
SIGNER_PROFILE = "hmac-sha256-demo"
CHECK_RESULTS = ("pass", "fail", "not_checked")


def _require(cond, msg):
    if not cond:
        raise ValidationError(msg)


# ----------------------------------------------------------------------
# Verdict derivation (normative truth table)
# ----------------------------------------------------------------------

def criterion_status(checks_for_criterion) -> str:
    """passed | failed | not_checked for one criterion's checks."""
    if not checks_for_criterion:
        return "not_checked"
    results = [c["result"] for c in checks_for_criterion]
    if any(r == "fail" for r in results):
        return "failed"
    if all(r == "pass" for r in results):
        return "passed"
    return "not_checked"


def derive_verification(criteria, checks) -> str:
    """Derive summary.verification from the declared criteria + checks."""
    by_criterion = {}
    for check in checks:
        by_criterion.setdefault(check["criterion_id"], []).append(check)
    statuses = [criterion_status(by_criterion.get(c["id"], []))
                for c in criteria]
    passed = statuses.count("passed")
    failed = statuses.count("failed")
    if statuses and passed == len(statuses):
        return "verified"
    if passed >= 1 and (failed >= 1 or "not_checked" in statuses):
        return "partially_verified"
    if passed == 0 and failed >= 1:
        return "failed_verification"
    return "unverified"


# ----------------------------------------------------------------------
# Statement construction
# ----------------------------------------------------------------------

def validate_check(check, criteria_ids):
    _require(check.get("criterion_id") in criteria_ids,
             f"check names undeclared criterion "
             f"{check.get('criterion_id')!r} — a verifier MUST NOT attest "
             "criteria that were not declared before execution")
    _require(check.get("method") in CHECK_METHODS,
             f"invalid check method {check.get('method')!r}")
    _require(check.get("result") in CHECK_RESULTS,
             f"invalid check result {check.get('result')!r}")
    evidence = check.get("evidence")
    _require(isinstance(evidence, list) and len(evidence) >= 1,
             "every check MUST carry at least one evidence reference")
    for ref in evidence:
        _require(isinstance(ref, dict) and ref.get("type"),
                 "evidence references need a type")
    return True


def build_statement(session, declaration, trace, checks, verifier,
                    subjects=None, issued_at=None) -> dict:
    """Build the in-toto Statement for a session's verification.

    ``verifier`` is {id, type, version?} with type one of
    automated | human | hybrid. ``checks`` is a list of check objects
    (see validate_check). The summary — including the derived verdict —
    is computed here, never supplied by the caller.
    """
    criteria = session.success_criteria()
    criteria_ids = [c["id"] for c in criteria]
    for check in checks:
        validate_check(check, set(criteria_ids))
    _require(verifier.get("type") in ("automated", "human", "hybrid"),
             "verifier.type must be automated, human or hybrid")
    _require(verifier.get("id"), "verifier.id is required")

    counts = session.summary_counts()
    passed = sum(1 for c in criteria
                 if criterion_status(
                     [k for k in checks if k["criterion_id"] == c["id"]])
                 == "passed")
    predicate = {
        "runattest_version": "0.1",
        "session_id": session.id,
        "declaration_digest": declaration.digest(),
        "trace_head_hash": trace.head_hash(),
        "verifier": copy.deepcopy(verifier),
        "criteria_digest": session.criteria_digest(),
        "checks": copy.deepcopy(checks),
        "summary": {
            "steps_completed": counts["steps_completed"],
            "steps_total": counts["steps_total"],
            "criteria_checked": len({c["criterion_id"] for c in checks}),
            "criteria_passed": passed,
            "completion": session.state if session.state in TERMINAL_STATES
                          else session.derive_terminal_state(),
            "verification": derive_verification(criteria, checks),
        },
        "issued_at": issued_at,
    }
    subject = [{
        "name": f"session/{session.id}",
        "digest": {"sha256": _digest(session.doc).split(":", 1)[1]},
    }]
    for extra in subjects or []:
        subject.append(copy.deepcopy(extra))
    return {
        "_type": STATEMENT_TYPE,
        "subject": subject,
        "predicateType": PREDICATE_TYPE,
        "predicate": predicate,
    }


# ----------------------------------------------------------------------
# DSSE envelope (pre-auth encoding + HMAC-SHA256 demo profile)
# ----------------------------------------------------------------------

def _pae(payload_type: str, payload: bytes) -> bytes:
    """DSSE pre-auth encoding."""
    return (b"DSSEv1 " + str(len(payload_type)).encode() + b" "
            + payload_type.encode() + b" "
            + str(len(payload)).encode() + b" " + payload)


def sign_envelope(statement: dict, key: bytes, keyid: str) -> dict:
    """Wrap a statement in a signed DSSE envelope (demo profile)."""
    payload = canonical_bytes(statement)
    sig = hmac.new(key, _pae(PAYLOAD_TYPE, payload), hashlib.sha256).digest()
    return {
        "payloadType": PAYLOAD_TYPE,
        "payload": base64.b64encode(payload).decode("ascii"),
        "signatures": [{
            "keyid": keyid,
            "sig": base64.b64encode(sig).decode("ascii"),
            "profile": SIGNER_PROFILE,
        }],
    }


def envelope_statement(envelope: dict) -> dict:
    return json.loads(base64.b64decode(envelope["payload"]).decode("utf-8"))


def envelope_digest(envelope: dict) -> str:
    return _digest(envelope)


# ----------------------------------------------------------------------
# Consumer verification
# ----------------------------------------------------------------------

def verify_envelope(envelope: dict, key: bytes = None, session=None,
                    trace=None) -> dict:
    """Verify an attestation the way a relying party MUST:

    (a) the DSSE signature, (b) the criteria digest against the
    session, (c) the trace head hash against the presented trace, and
    (d) the verdict derivation against the checks. Failure of any one
    invalidates the attestation. ``key=None`` skips (a) and reports it
    as not performed — never as passed.
    """
    result = {"valid": False, "checks": {}, "problems": []}
    try:
        statement = envelope_statement(envelope)
    except Exception as exc:  # malformed envelope
        result["problems"].append(f"envelope payload undecodable: {exc}")
        return result
    predicate = statement.get("predicate") or {}
    if statement.get("predicateType") != PREDICATE_TYPE:
        result["problems"].append("predicateType is not the RunAttest type")
    payload = base64.b64decode(envelope["payload"])

    # (a) signature
    if key is not None:
        ok = False
        for entry in envelope.get("signatures", []):
            expected = hmac.new(key, _pae(envelope["payloadType"], payload),
                                hashlib.sha256).digest()
            if hmac.compare_digest(
                    expected, base64.b64decode(entry.get("sig", ""))):
                ok = True
        result["checks"]["signature"] = "pass" if ok else "fail"
        if not ok:
            result["problems"].append("DSSE signature does not verify")
    else:
        result["checks"]["signature"] = "not_performed"

    # (b) criteria digest
    if session is not None:
        match = predicate.get("criteria_digest") == session.criteria_digest()
        result["checks"]["criteria_digest"] = "pass" if match else "fail"
        if not match:
            result["problems"].append(
                "criteria_digest does not match the session's declared "
                "criteria — criteria may have been rewritten after the run")
    else:
        result["checks"]["criteria_digest"] = "not_performed"

    # (c) trace head hash. The head an attestation binds is the head at
    # issuance. A harness records the issuance itself as a trailing
    # `verification.attested` event; that event cannot be inside the
    # chain its own announcement binds (its prev_event_hash IS the
    # issuance head), so a trailing attestation event naming this
    # envelope is unwrapped before comparing.
    if trace is not None:
        effective_head = trace.head_hash()
        events = trace.events
        if events and events[-1].get("type") == "verification.attested":
            announced = (events[-1].get("payload") or {}).get(
                "attestation_digest")
            if announced == envelope_digest(envelope):
                effective_head = events[-1]["prev_event_hash"]
        match = predicate.get("trace_head_hash") == effective_head
        result["checks"]["trace_head"] = "pass" if match else "fail"
        if not match:
            result["problems"].append(
                "trace_head_hash does not match the presented trace")
        chain_ok, chain_problems = trace.verify_chain()
        result["checks"]["trace_chain"] = "pass" if chain_ok else "fail"
        if not chain_ok:
            result["problems"].append(
                "trace hash chain does not verify: " + "; ".join(chain_problems))
    else:
        result["checks"]["trace_head"] = "not_performed"
        result["checks"]["trace_chain"] = "not_performed"

    # (d) verdict derivation
    if session is not None:
        derived = derive_verification(session.success_criteria(),
                                      predicate.get("checks", []))
        claimed = (predicate.get("summary") or {}).get("verification")
        match = derived == claimed
        result["checks"]["verdict_derivation"] = "pass" if match else "fail"
        if not match:
            result["problems"].append(
                f"claimed verification {claimed!r} does not match the "
                f"derived verdict {derived!r}")
    else:
        result["checks"]["verdict_derivation"] = "not_performed"

    performed = [v for v in result["checks"].values() if v != "not_performed"]
    result["valid"] = bool(performed) and all(
        v == "pass" for v in performed) and not result["problems"]
    result["statement"] = statement
    return result
