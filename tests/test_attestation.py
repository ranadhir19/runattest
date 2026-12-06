import unittest

from runattest import Harness, Verifier, verify_envelope
from runattest.attestation import (criterion_status, derive_verification,
                                   envelope_statement)

KEY = b"unit-test-key"
KEYID = "unit-1"


def run_session(checks):
    harness = Harness()
    decl = harness.register_declaration({
        "runattest_version": "0.1", "kind": "AgentDeclaration",
        "id": "urn:runattest:agent:a", "version": "1.0.0", "name": "a",
        "role": "attestation test agent",
        "tools": [{"name": "read", "side_effects": "none"}],
    })
    session = harness.create_session(decl, {
        "goal": "g", "success_criteria": [
            {"id": "sc-1", "statement": "one",
             "check": {"method": "replay", "ref": "r"}},
            {"id": "sc-2", "statement": "two",
             "check": {"method": "test-suite", "ref": "t"}},
        ]})
    harness.set_plan(session, [{"id": "s1", "tool": "read"}])
    harness.issue_grant(session, {
        "runattest_version": "0.1", "kind": "CapabilityGrant",
        "id": "urn:runattest:grant:a1", "session_id": session.id,
        "capabilities": [{"resource": "tool:read", "actions": ["call"]}],
        "budget": {"max_cost": {"amount": 1.0, "currency": "USD"}},
    })
    harness.run_step(session, "s1", "read", lambda: {})
    harness.end_session(session)
    trace = harness.trace_of(session)
    verifier = Verifier("verifier://unit", KEY, KEYID,
                        verifier_type="automated")
    envelope = verifier.attest(session, decl, trace, checks)
    return session, trace, envelope


def check(cid, result):
    return {"criterion_id": cid, "method": "replay", "result": result,
            "evidence": [{"type": "artifact", "digest": "sha256:" + "0" * 64}]}


class TestAttestation(unittest.TestCase):
    def test_verified_roundtrip(self):
        session, trace, envelope = run_session(
            [check("sc-1", "pass"), check("sc-2", "pass")])
        result = verify_envelope(envelope, key=KEY, session=session,
                                 trace=trace)
        self.assertTrue(result["valid"], result["problems"])
        summary = envelope_statement(envelope)["predicate"]["summary"]
        self.assertEqual(summary["verification"], "verified")
        self.assertEqual(summary["completion"], "completed")
        self.assertEqual(summary["criteria_passed"], 2)

    def test_partial(self):
        session, trace, envelope = run_session(
            [check("sc-1", "pass"), check("sc-2", "fail")])
        summary = envelope_statement(envelope)["predicate"]["summary"]
        self.assertEqual(summary["verification"], "partially_verified")
        self.assertTrue(verify_envelope(
            envelope, key=KEY, session=session, trace=trace)["valid"])

    def test_unverified_when_nothing_checked(self):
        session, trace, envelope = run_session([])
        summary = envelope_statement(envelope)["predicate"]["summary"]
        self.assertEqual(summary["verification"], "unverified")
        self.assertEqual(summary["criteria_checked"], 0)

    def test_undeclared_criterion_rejected(self):
        with self.assertRaises(Exception):
            run_session([check("sc-99", "pass")])

    def test_criterion_status_mix(self):
        self.assertEqual(criterion_status([{"result": "pass"},
                                           {"result": "not_checked"}]),
                         "not_checked")
        self.assertEqual(criterion_status([{"result": "pass"},
                                           {"result": "fail"}]), "failed")
        self.assertEqual(criterion_status([]), "not_checked")

    def test_derive_verification_edges(self):
        crit = [{"id": "a"}]
        self.assertEqual(derive_verification(crit, []), "unverified")
        self.assertEqual(
            derive_verification(crit, [{"criterion_id": "a",
                                        "result": "fail"}]),
            "failed_verification")


if __name__ == "__main__":
    unittest.main()
