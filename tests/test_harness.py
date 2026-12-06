import unittest

from runattest import Harness
from runattest.errors import (ApprovalDenied, BudgetExceeded, OutOfGrant,
                              UndeclaredTool)


def decl_doc():
    return {
        "runattest_version": "0.1", "kind": "AgentDeclaration",
        "id": "urn:runattest:agent:h", "version": "1.0.0", "name": "h",
        "role": "harness test agent",
        "tools": [
            {"name": "read", "side_effects": "none"},
            {"name": "publish", "side_effects": "external",
             "approval": "required"},
        ],
        "budget_defaults": {"max_cost": {"amount": 2.0, "currency": "USD"},
                            "max_tokens": 10000, "max_steps": 10},
    }


def task():
    return {"goal": "g", "success_criteria": [
        {"id": "sc-1", "statement": "s",
         "check": {"method": "static-check", "ref": "p"}}]}


def grant(session_id, tools=("read", "publish"), budget=None):
    doc = {
        "runattest_version": "0.1", "kind": "CapabilityGrant",
        "id": "urn:runattest:grant:h1", "session_id": session_id,
        "capabilities": [{"resource": f"tool:{t}", "actions": ["call"]}
                          for t in tools],
    }
    if budget is not None:
        doc["budget"] = budget
    return doc


def build(approver=None, **grant_kw):
    harness = Harness(approver=approver)
    decl = harness.register_declaration(decl_doc())
    session = harness.create_session(decl, task())
    harness.set_plan(session, [{"id": "s1", "tool": "read"},
                               {"id": "s2", "tool": "publish"}])
    harness.issue_grant(session, grant(session.id, **grant_kw))
    return harness, decl, session


class TestHarness(unittest.TestCase):
    def test_happy_path(self):
        harness, decl, session = build()
        harness.run_step(session, "s1", "read",
                         lambda: {"cost": {"amount": 0.01,
                                           "currency": "USD",
                                           "input_tokens": 3,
                                           "output_tokens": 2}})
        self.assertEqual(harness.end_session(session), "completed_partial")
        trace = harness.trace_of(session)
        self.assertTrue(trace.verify_chain()[0])
        self.assertEqual(trace.total_cost(), {"USD": 0.01})

    def test_undeclared_tool(self):
        harness, decl, session = build()
        with self.assertRaises(UndeclaredTool):
            harness.run_step(session, "s1", "rm_rf", lambda: {})

    def test_out_of_grant(self):
        harness, decl, session = build(tools=("read",))
        with self.assertRaises(OutOfGrant):
            harness.run_step(session, "s2", "publish", lambda: {})

    def test_approval_granted(self):
        harness, decl, session = build(
            approver=lambda req: {"decision": "approved",
                                  "decided_by": "tester"})
        harness.run_step(session, "s2", "publish", lambda: {})
        types = [e["type"] for e in harness.trace_of(session).events]
        self.assertIn("approval.requested", types)
        self.assertIn("approval.decided", types)

    def test_approval_denied_by_default_without_approver(self):
        harness, decl, session = build()
        with self.assertRaises(ApprovalDenied):
            harness.run_step(session, "s2", "publish", lambda: {})

    def test_retry_recovers_and_is_traced(self):
        harness, decl, session = build()
        calls = {"n": 0}

        def flaky():
            calls["n"] += 1
            if calls["n"] == 1:
                raise RuntimeError("transient")
            return {}

        harness.run_step(session, "s1", "read", flaky, attempts=2)
        types = [e["type"] for e in harness.trace_of(session).events]
        self.assertIn("recovery.retried", types)
        self.assertEqual(session.step_outcome("s1")["status"], "completed")

    def test_budget_reservation_refusal(self):
        harness, decl, session = build(budget={
            "max_cost": {"amount": 0.01, "currency": "USD"}})
        with self.assertRaises(BudgetExceeded):
            harness.run_step(session, "s1", "read", lambda: {},
                             est_cost=0.50)
        self.assertEqual(harness.end_session(session), "budget_exceeded")

    def test_grant_bound_to_session(self):
        harness = Harness()
        decl = harness.register_declaration(decl_doc())
        s1 = harness.create_session(decl, task())
        s2 = harness.create_session(decl, task())
        harness.set_plan(s1, [{"id": "s1", "tool": "read"}])
        with self.assertRaises(Exception):
            harness.issue_grant(s1, grant(s2.id))


if __name__ == "__main__":
    unittest.main()
